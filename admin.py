"""Admin routes. Registered only when ADMIN_ENABLED=true (local laptop only)."""
import os
from urllib.parse import urlsplit

import requests
from flask import Blueprint, jsonify, render_template, request

import newsletter
import store
import validation as v
from siteconf import absolute_url, configured_site_url

admin_bp = Blueprint("admin", __name__)

LOCAL_THUMB_SOURCES = ("upload", "og_image")


# ---------- helpers ----------

def _bad(errors, status=400):
    return jsonify({"errors": errors}), status


def _not_found():
    return jsonify({"error": "Article not found."}), 404


def _write_media(folder, url_prefix, article_id, file):
    """Save (bytes, ext) as <id>.<ext>. Returns (url, path)."""
    data, ext = file
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{article_id}.{ext}"
    path.write_bytes(data)
    return url_prefix + path.name, path


def _media_path(url, folder, url_prefix):
    """Map a stored /static/... URL to a file inside `folder`, or None if it isn't ours."""
    if not url or not url.startswith(url_prefix):
        return None
    name = os.path.basename(url[len(url_prefix):])
    if not name or name == store.PLACEHOLDER_NAME:
        return None
    return folder / name


def _delete_thumbnail(article):
    if article.get("thumbnail_source") in LOCAL_THUMB_SOURCES:
        _unlink(_media_path(article.get("thumbnail"), store.THUMB_DIR, store.THUMB_URL_PREFIX))


def _delete_preview(url):
    _unlink(_media_path(url, store.PREVIEW_DIR, store.PREVIEW_URL_PREFIX))


def _unlink(path):
    if path is not None and path.is_file():
        path.unlink()


def _read_uploads(errors):
    image, err = v.read_upload(request.files.get("image"), v.IMAGE_EXTS, v.IMAGE_MAX_BYTES, "Image")
    if err:
        errors["image"] = err
    preview, err = v.read_upload(request.files.get("preview"), v.PREVIEW_EXTS, v.PREVIEW_MAX_BYTES, "Preview")
    if err:
        errors["preview"] = err
    return image, preview


def _check_link(clean, errors, articles, exclude_id=None):
    """Cheap checks first; the network check only if everything else passed.
    Returns (html, final_url) on success."""
    url = clean["github_url"]
    if "github_url" not in errors:
        msg = v.check_link_format(url)
        if not msg:
            dup = v.find_duplicate(articles, url, exclude_id)
            if dup:
                msg = f"This link is already used by \"{dup['title']}\"."
        if msg:
            errors["github_url"] = msg
    if errors:
        return None, None
    html, final_url, msg = v.fetch_page(url)
    if msg:
        errors["github_url"] = msg
    return html, final_url


# ---------- routes ----------

@admin_bp.errorhandler(413)
def too_large(_e):
    return _bad({"form": "Upload too large (image max 2 MB, preview max 5 MB)."}, 413)


@admin_bp.get("/admin")
def admin_page():
    return render_template("admin.html")


@admin_bp.get("/api/admin/articles")
def list_articles():
    data = store.load()
    return jsonify(sorted(data["articles"], key=lambda a: a["id"], reverse=True))


@admin_bp.get("/api/admin/articles/<int:article_id>")
def get_article(article_id):
    article = store.find(store.load(), article_id=article_id)
    return jsonify(article) if article else _not_found()


@admin_bp.post("/api/admin/articles")
def create_article():
    clean, errors = v.validate_fields(request.form)
    image, preview = _read_uploads(errors)
    html, final_url = _check_link(clean, errors, store.load()["articles"])
    if errors:
        return _bad(errors)

    warnings = []
    thumb_source = "upload"
    if image is None:
        image, warning = v.download_og_image(html, final_url)
        if warning:
            warnings.append(warning)
        thumb_source = "og_image" if image else "placeholder"

    with store.lock:
        data = store.load()
        # Re-check under the lock: the network calls above ran without it.
        if v.find_duplicate(data["articles"], clean["github_url"]):
            return _bad({"github_url": "This link was just added by another request."})

        article_id = data["next_id"]
        written = []
        try:
            thumbnail = store.PLACEHOLDER_URL
            if image:
                thumbnail, path = _write_media(store.THUMB_DIR, store.THUMB_URL_PREFIX, article_id, image)
                written.append(path)
            preview_url = None
            if preview:
                preview_url, path = _write_media(store.PREVIEW_DIR, store.PREVIEW_URL_PREFIX, article_id, preview)
                written.append(path)

            now = store.utc_now()
            article = {
                "id": article_id,
                "slug": store.unique_slug(data, clean["title"]),
                "title": clean["title"],
                "description": clean["description"],
                "github_url": clean["github_url"],
                "category": clean["category"],
                "tags": clean["tags"],
                "thumbnail": thumbnail,
                "thumbnail_source": thumb_source,
                "preview": preview_url,
                "status": clean["status"],
                "created_at": now,
                "updated_at": now,
                "published_at": now if clean["status"] == "published" else None,
                "newsletter_campaign_id": None,
                "newsletter_sent_at": None,
            }
            data["articles"].append(article)
            data["next_id"] = article_id + 1
            store.save(data)
        except Exception:
            for path in written:
                _unlink(path)
            raise

    return jsonify({"article": article, "warnings": warnings}), 201


@admin_bp.put("/api/admin/articles/<int:article_id>")
def update_article(article_id):
    current = store.find(store.load(), article_id=article_id)
    if not current:
        return _not_found()

    clean, errors = v.validate_fields(request.form)
    image, preview = _read_uploads(errors)
    remove_preview = request.form.get("remove_preview") == "true"

    url_changed = v.normalize_url(clean["github_url"]) != v.normalize_url(current["github_url"])
    html = final_url = None
    if url_changed:
        html, final_url = _check_link(clean, errors, store.load()["articles"], exclude_id=article_id)
    if errors:
        return _bad(errors)

    warnings = []
    new_thumb = None  # (file, source) when the thumbnail changes
    if image:
        new_thumb = (image, "upload")
    elif url_changed and current["thumbnail_source"] != "upload":
        og, warning = v.download_og_image(html, final_url)
        if warning:
            warnings.append(warning)
        new_thumb = (og, "og_image" if og else "placeholder")

    with store.lock:
        data = store.load()
        article = store.find(data, article_id=article_id)
        if not article:
            return _not_found()
        if url_changed and v.find_duplicate(data["articles"], clean["github_url"], exclude_id=article_id):
            return _bad({"github_url": "This link was just added by another request."})

        old = dict(article)
        written = []
        try:
            if new_thumb:
                file, source = new_thumb
                if file:
                    url, path = _write_media(store.THUMB_DIR, store.THUMB_URL_PREFIX, article_id, file)
                    written.append(path)
                else:
                    url = store.PLACEHOLDER_URL
                article["thumbnail"], article["thumbnail_source"] = url, source

            if preview:
                article["preview"], path = _write_media(store.PREVIEW_DIR, store.PREVIEW_URL_PREFIX, article_id, preview)
                written.append(path)
            elif remove_preview:
                article["preview"] = None

            # Slug follows the title only until the article is first published.
            if article["published_at"] is None and clean["title"] != article["title"]:
                article["slug"] = store.unique_slug(data, clean["title"], exclude_id=article_id)

            for key in ("title", "description", "github_url", "category", "tags", "status"):
                article[key] = clean[key]
            if article["status"] == "published" and article["published_at"] is None:
                article["published_at"] = store.utc_now()
            article["updated_at"] = store.utc_now()

            store.save(data)
        except Exception:
            # Only remove new files whose name differs from the old ones (same name = overwritten).
            keep = {old.get("thumbnail"), old.get("preview")}
            for path in written:
                if store.THUMB_URL_PREFIX + path.name not in keep and store.PREVIEW_URL_PREFIX + path.name not in keep:
                    _unlink(path)
            raise

    # Saved: now remove old files that were replaced by a file with a different name.
    if old["thumbnail"] != article["thumbnail"]:
        _delete_thumbnail(old)
    if old["preview"] and old["preview"] != article["preview"]:
        _delete_preview(old["preview"])

    return jsonify({"article": article, "warnings": warnings})


@admin_bp.delete("/api/admin/articles/<int:article_id>")
def delete_article(article_id):
    with store.lock:
        data = store.load()
        article = store.find(data, article_id=article_id)
        if not article:
            return _not_found()
        data["articles"] = [a for a in data["articles"] if a["id"] != article_id]
        store.save(data)  # next_id is left unchanged on purpose

    _delete_thumbnail(article)
    _delete_preview(article.get("preview"))
    return jsonify({"deleted": article_id})


# ---------- newsletter ----------

LIVE_CHECK_TIMEOUT = 60  # Render's free tier can take ~50s to wake up


def _preview_text(article):
    text = " ".join(article["description"].split())
    return text if len(text) <= 140 else text[:137].rsplit(" ", 1)[0] + "..."


def _email_html(article):
    preview = _preview_text(article)
    html = render_template("email/article.html", article=article,
                           image_url=absolute_url(article["thumbnail"]), preview_text=preview)
    return html, preview


def _public_site_problem():
    """Why links in an email would not work for readers, or None."""
    url = configured_site_url()
    if not url:
        return "SITE_URL is not set in .env, so images and links would point at your laptop."
    p = urlsplit(url)
    if p.scheme != "https" or p.hostname in ("localhost", "127.0.0.1", "::1"):
        return "SITE_URL must be your public https address (the Render URL)."
    return None


def _thumbnail_is_live(article):
    try:
        r = requests.get(absolute_url(article["thumbnail"]), timeout=LIVE_CHECK_TIMEOUT, stream=True)
        r.close()
        return r.status_code == 200
    except requests.RequestException:
        return False


def _save_campaign(article_id, article):
    """Create/refresh the article's Brevo campaign and remember its id."""
    html, preview = _email_html(article)
    campaign = newsletter.save_campaign(article, html, preview)
    with store.lock:
        data = store.load()
        stored = store.find(data, article_id=article_id)
        if stored and stored.get("newsletter_campaign_id") != campaign["id"]:
            stored["newsletter_campaign_id"] = campaign["id"]
            store.save(data)
    return campaign


def _newsletter_article(article_id):
    article = store.find(store.load(), article_id=article_id)
    if not article:
        return None, _not_found()
    if article.get("status") != "published":
        return None, (jsonify({"error": "Publish the article before emailing it."}), 400)
    return article, None


@admin_bp.post("/api/admin/articles/<int:article_id>/newsletter/test")
def newsletter_test(article_id):
    article, err = _newsletter_article(article_id)
    if err:
        return err
    missing = newsletter.missing_settings("api_key", "list_id", "sender_email", "test_email")
    if missing:
        return jsonify({"error": f"Set {', '.join(missing)} in .env and restart the app."}), 400

    warnings = []
    problem = _public_site_problem()
    if problem:
        warnings.append(problem + " The test email's image and site links won't load.")
    try:
        campaign = _save_campaign(article_id, article)
        newsletter.send_test(campaign["id"], newsletter.config()["test_email"])
    except newsletter.NewsletterError as e:
        return jsonify({"error": f"Brevo refused the test: {e.reason}"}), 502
    return jsonify({"sent_to": newsletter.config()["test_email"], "warnings": warnings})


@admin_bp.post("/api/admin/articles/<int:article_id>/newsletter/send")
def newsletter_send(article_id):
    article, err = _newsletter_article(article_id)
    if err:
        return err
    if article.get("newsletter_sent_at"):
        return jsonify({"error": "This article was already emailed to subscribers."}), 409
    missing = newsletter.missing_settings("api_key", "list_id", "sender_email")
    if missing:
        return jsonify({"error": f"Set {', '.join(missing)} in .env and restart the app."}), 400
    problem = _public_site_problem()
    if problem:
        return jsonify({"error": problem}), 400
    if not _thumbnail_is_live(article):
        return jsonify({"error": "The article's image isn't live on your site yet. "
                                 "Commit, push and wait for Render to deploy, then send."}), 400

    try:
        campaign = _save_campaign(article_id, article)
        if campaign.get("status") != "draft":
            # Already sent (or sending) in Brevo, e.g. articles.json wasn't pushed after an earlier send.
            sent_at = campaign.get("sentDate") or store.utc_now()
            _mark_sent(article_id, campaign["id"], sent_at)
            return jsonify({"error": "Brevo says this campaign was already sent. Marked it as emailed."}), 409
        newsletter.send_now(campaign["id"])
    except newsletter.NewsletterError as e:
        return jsonify({"error": f"Brevo refused to send: {e.reason}"}), 502

    article = _mark_sent(article_id, campaign["id"], store.utc_now())
    return jsonify({"article": article,
                    "warnings": ["Commit and push articles.json so the live copy records this send."]})


def _mark_sent(article_id, campaign_id, when):
    with store.lock:
        data = store.load()
        article = store.find(data, article_id=article_id)
        article["newsletter_campaign_id"] = campaign_id
        article["newsletter_sent_at"] = when
        store.save(data)
    return article
