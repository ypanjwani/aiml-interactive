"""Read/write articles.json safely, plus small helpers (slugs, UTC times).

All writes go through `save()`, which writes a temp file and then replaces
articles.json, so a crash mid-write never leaves a broken file.
"""
import json
import os
import re
import tempfile
import threading
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
# Module-level paths are read at call time, so tests can point them at a temp dir.
ARTICLES_PATH = BASE_DIR / "articles.json"
THUMB_DIR = BASE_DIR / "static" / "thumbnails"
PREVIEW_DIR = BASE_DIR / "static" / "previews"

THUMB_URL_PREFIX = "/static/thumbnails/"
PREVIEW_URL_PREFIX = "/static/previews/"
PLACEHOLDER_NAME = "placeholder.png"
PLACEHOLDER_URL = THUMB_URL_PREFIX + PLACEHOLDER_NAME

SLUG_MAX_LEN = 100

# The dev server is threaded; hold this around every load-modify-save.
lock = threading.RLock()


def _empty():
    return {"next_id": 1, "articles": []}


def load(path=None):
    """Return the whole file as a dict: {"next_id": int, "articles": [...]}."""
    path = path or ARTICLES_PATH
    if not path.exists():
        return _empty()
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data.get("next_id"), int) or not isinstance(data.get("articles"), list):
        raise ValueError(f"{path.name} is malformed: expected next_id (int) and articles (list)")
    return data


def save(data, path=None):
    """Atomically write `data` to articles.json."""
    path = path or ARTICLES_PATH
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        # On Windows, OneDrive or an editor can briefly lock the target; retry a few times.
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.1 * (attempt + 1))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def published(data):
    """Published articles only, newest first."""
    items = [a for a in data["articles"] if a.get("status") == "published"]
    return sorted(items, key=lambda a: a.get("published_at") or "", reverse=True)


PUBLIC_FIELDS = ("id", "slug", "title", "description", "github_url", "category",
                 "tags", "thumbnail", "preview", "published_at")


def public_view(article):
    """Only the fields readers may see (no status, source or edit times)."""
    return {k: article.get(k) for k in PUBLIC_FIELDS}


def find(data, *, article_id=None, slug=None):
    for a in data["articles"]:
        if article_id is not None and a.get("id") == article_id:
            return a
        if slug is not None and a.get("slug") == slug:
            return a
    return None


def utc_now():
    """Current time as ISO 8601 UTC, e.g. 2026-12-13T10:30:00Z."""
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify(text):
    """'Attention Is All You Need' -> 'attention-is-all-you-need'."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(text) > SLUG_MAX_LEN:
        text = text[:SLUG_MAX_LEN].rsplit("-", 1)[0]
    return text or "article"


def unique_slug(data, title, exclude_id=None):
    """slugify(title), with -2, -3... appended if another article already uses it."""
    base = slugify(title)
    taken = {a["slug"] for a in data["articles"] if a.get("id") != exclude_id}
    slug, n = base, 2
    while slug in taken:
        slug = f"{base}-{n}"
        n += 1
    return slug
