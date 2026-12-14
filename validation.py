"""Validation for the admin: form fields, article links, uploads, og:image.

Every check returns plain values or error messages; nothing here touches articles.json.
"""
import os
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import requests

TITLE_LEN = (3, 120)
DESCRIPTION_LEN = (20, 300)
CATEGORY_MAX = 50
TAGS_MAX = 8
TAG_LEN_MAX = 30
STATUSES = ("draft", "published")

IMAGE_MAX_BYTES = 2 * 1024 * 1024
PREVIEW_MAX_BYTES = 5 * 1024 * 1024
IMAGE_EXTS = ("png", "jpg", "gif", "webp")
PREVIEW_EXTS = ("gif", "mp4", "webm")

HTTP_TIMEOUT = 10
USER_AGENT = "article-hub-admin/1.0"


# ---------- form fields ----------

def _length_error(label, value, lo, hi):
    if not value:
        return f"{label} is required."
    if not lo <= len(value) <= hi:
        return f"{label} must be {lo}–{hi} characters (now {len(value)})."
    return None


def parse_tags(raw):
    """'Transformers, attention, transformers' -> ['transformers', 'attention']."""
    tags = []
    for t in (raw or "").split(","):
        t = " ".join(t.split()).lower()
        if t and t not in tags:
            tags.append(t)
    return tags


def validate_fields(form):
    """Return (clean, errors). `clean` holds trimmed values for every text field."""
    clean = {
        "title": " ".join((form.get("title") or "").split()),
        "description": (form.get("description") or "").strip(),
        "github_url": (form.get("github_url") or "").strip(),
        "category": " ".join((form.get("category") or "").split()),
        "tags": parse_tags(form.get("tags")),
        "status": (form.get("status") or "").strip().lower(),
    }
    errors = {}

    for key, label, (lo, hi) in (("title", "Title", TITLE_LEN), ("description", "Description", DESCRIPTION_LEN)):
        msg = _length_error(label, clean[key], lo, hi)
        if msg:
            errors[key] = msg

    if not clean["category"]:
        errors["category"] = "Category is required."
    elif len(clean["category"]) > CATEGORY_MAX:
        errors["category"] = f"Category must be at most {CATEGORY_MAX} characters."

    if len(clean["tags"]) > TAGS_MAX:
        errors["tags"] = f"At most {TAGS_MAX} tags (now {len(clean['tags'])})."
    else:
        long_tags = [t for t in clean["tags"] if len(t) > TAG_LEN_MAX]
        if long_tags:
            errors["tags"] = f"Each tag must be at most {TAG_LEN_MAX} characters: {', '.join(long_tags)}"

    if clean["status"] not in STATUSES:
        errors["status"] = "Status must be draft or published."

    if not clean["github_url"]:
        errors["github_url"] = "GitHub Pages link is required."

    return clean, errors


# ---------- article link ----------

def pages_domain():
    """Accepts 'name.github.io', 'https://name.github.io' or 'https://name.github.io/'."""
    raw = (os.getenv("GITHUB_PAGES_DOMAIN") or "").strip().lower()
    if "://" in raw:
        raw = urlsplit(raw).hostname or ""
    return raw.strip("/")


def normalize_url(url):
    """Comparison key: ignores host case, trailing slash and #fragment."""
    p = urlsplit(url.strip())
    key = p.netloc.lower() + (p.path.rstrip("/") or "")
    return key + ("?" + p.query if p.query else "")


def check_link_format(url):
    """Cheap checks (no network). Returns an error message or None."""
    domain = pages_domain()
    if not domain:
        return "GITHUB_PAGES_DOMAIN is not set in .env (e.g. yourname.github.io)."
    p = urlsplit(url)
    if p.scheme != "https":
        return "Link must start with https://"
    if (p.hostname or "") != domain:
        return f"Link must be on {domain}"
    return None


def find_duplicate(articles, url, exclude_id=None):
    key = normalize_url(url)
    for a in articles:
        if a.get("id") != exclude_id and normalize_url(a.get("github_url", "")) == key:
            return a
    return None


def fetch_page(url):
    """GET the article page. Returns (html, final_url, error)."""
    try:
        resp = requests.get(url, timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}, allow_redirects=True)
    except requests.RequestException:
        return None, None, "Could not reach the page (network error or timeout)."
    if resp.status_code != 200:
        return None, None, f"Page returned HTTP {resp.status_code}, expected 200."
    if (urlsplit(resp.url).hostname or "") != pages_domain():
        return None, None, "Link redirects off your GitHub Pages domain."
    return resp.text, resp.url, None


# ---------- uploads ----------

def sniff(data):
    """Detect the real file type from its first bytes. Returns an extension or None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp":
        return "mp4"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return None


def _ext(filename):
    ext = os.path.splitext(filename or "")[1].lower().lstrip(".")
    return "jpg" if ext == "jpeg" else ext


def read_upload(file, allowed, max_bytes, label):
    """Returns (None, None) if no file was chosen, else ((bytes, ext), error)."""
    if file is None or not file.filename:
        return None, None
    data = file.read(max_bytes + 1)
    if len(data) > max_bytes:
        return None, f"{label} must be at most {max_bytes // (1024 * 1024)} MB."
    if not data:
        return None, f"{label} file is empty."
    ext = _ext(file.filename)
    if ext not in allowed:
        return None, f"{label} must be one of: {', '.join(allowed)}."
    real = sniff(data)
    if real != ext:
        return None, f"{label} content does not match its .{ext} extension."
    return (data, ext), None


# ---------- og:image ----------

class _OgImageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.url = None

    def handle_starttag(self, tag, attrs):
        if tag != "meta" or self.url:
            return
        a = dict(attrs)
        prop = (a.get("property") or a.get("name") or "").lower()
        if prop in ("og:image", "og:image:url", "og:image:secure_url") and a.get("content"):
            self.url = a["content"].strip()


def find_og_image(html, base_url):
    parser = _OgImageParser()
    try:
        parser.feed(html or "")
    except Exception:
        return None
    return urljoin(base_url, parser.url) if parser.url else None


def download_og_image(html, base_url):
    """Returns ((bytes, ext), None) or (None, warning)."""
    url = find_og_image(html, base_url)
    if not url:
        return None, "No og:image found on the page; placeholder used."
    if urlsplit(url).scheme not in ("http", "https"):
        return None, "og:image URL is not http(s); placeholder used."
    try:
        with requests.get(url, timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}, stream=True) as resp:
            if resp.status_code != 200:
                return None, f"og:image returned HTTP {resp.status_code}; placeholder used."
            data = b""
            for chunk in resp.iter_content(64 * 1024):
                data += chunk
                if len(data) > IMAGE_MAX_BYTES:
                    return None, "og:image is larger than 2 MB; placeholder used."
    except requests.RequestException:
        return None, "Could not download og:image; placeholder used."
    ext = sniff(data)
    if ext not in IMAGE_EXTS:
        return None, "og:image is not a png/jpg/gif/webp; placeholder used."
    return (data, ext), None
