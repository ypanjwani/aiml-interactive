import os
from datetime import datetime, timezone
from email.utils import format_datetime

from dotenv import load_dotenv
from email_validator import EmailNotValidError, validate_email
from flask import Flask, current_app, jsonify, make_response, render_template, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix

import newsletter
import store
from siteconf import SITE, absolute_url, site_url

load_dotenv()

def admin_enabled():
    return os.getenv("ADMIN_ENABLED", "").strip().lower() == "true"


def published_articles():
    return [store.public_view(a) for a in store.published(store.load())]


# ---------- RSS ----------

FEED_LIMIT = 50
# Prefix of every feed item's guid. Never change it: readers and email tools use the
# guid to recognise items they have already seen.
FEED_GUID_PREFIX = "aiml-interactive:article:"
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


def rfc822(iso):
    """'2026-12-14T03:40:17Z' -> 'Mon, 14 Dec 2026 03:40:17 +0000'."""
    dt = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return format_datetime(dt)


def feed_item(a):
    thumb = a["thumbnail"]
    ext = thumb.rsplit(".", 1)[-1].lower()
    length = None
    if thumb.startswith(store.THUMB_URL_PREFIX):
        path = store.THUMB_DIR / os.path.basename(thumb)
        length = path.stat().st_size if path.is_file() else None
    return {
        **a,
        "guid": f"{FEED_GUID_PREFIX}{a['id']}",
        "pub_date": rfc822(a["published_at"]),
        "image": absolute_url(thumb),
        "image_type": IMAGE_TYPES.get(ext, "image/png"),
        "enclosure_length": length,
    }


# ---------- Subscribe ----------

SUBSCRIBE_LIMIT = "5 per minute;30 per day"
MSG = {
    "confirm": "Check your inbox to confirm.",
    "already": "You're already subscribed.",
    "invalid": "Please enter a valid email address.",
    "error": "Something went wrong, try again later.",
    "limited": "Too many attempts, try again in a minute.",
}


def subscribe():
    if not request.is_json:
        return jsonify({"ok": False, "message": MSG["invalid"]}), 415
    body = request.get_json(silent=True) or {}

    # Honeypot: humans never see this field. Pretend it worked and do nothing.
    if str(body.get("website") or "").strip():
        return jsonify({"ok": True, "status": "confirm", "message": MSG["confirm"]})

    raw = str(body.get("email") or "").strip()
    if not raw or len(raw) > 254:
        return jsonify({"ok": False, "status": "invalid", "message": MSG["invalid"]}), 400
    try:
        # Brevo matches contacts case-insensitively; lowercase so lookups agree.
        email = validate_email(raw, check_deliverability=True).normalized.lower()
    except EmailNotValidError:
        return jsonify({"ok": False, "status": "invalid", "message": MSG["invalid"]}), 400

    if newsletter.missing_settings("api_key", "list_id", "doi_template_id"):
        current_app.logger.error("Subscribe is not configured (missing newsletter settings)")
        return jsonify({"ok": False, "status": "error", "message": MSG["error"]}), 503
    try:
        contact = newsletter.get_contact(email)
        if newsletter.is_subscribed(contact, newsletter.config()["list_id"]):
            return jsonify({"ok": True, "status": "already", "message": MSG["already"]})
        newsletter.start_double_optin(email, redirect_url=site_url() + "/?subscribed=1")
    except newsletter.NewsletterError:
        return jsonify({"ok": False, "status": "error", "message": MSG["error"]}), 502
    return jsonify({"ok": True, "status": "confirm", "message": MSG["confirm"]})


def create_app():
    app = Flask(__name__)
    # Render sits behind one proxy: trust its X-Forwarded-For/Proto, so each visitor
    # gets their own rate limit and URLs are built with https.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    limiter = Limiter(get_remote_address, app=app, storage_uri="memory://", default_limits=[])

    # Uploads: 5 MB preview + 2 MB image + form fields (per-file limits are checked in admin)
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

    @app.context_processor
    def inject_site():
        return {"site": SITE, "site_url": site_url(), "absolute_url": absolute_url}

    @app.get("/")
    def home():
        return render_template("index.html", articles=published_articles(), share=None)

    @app.get("/a/<slug>")
    def share(slug):
        """Same page, but with this article's link-preview tags; the JS opens its panel."""
        articles = published_articles()
        article = next((a for a in articles if a["slug"] == slug), None)
        if article is None:
            return render_template("404.html"), 404
        return render_template("index.html", articles=articles, share=article)

    @app.get("/feed.xml")
    def feed():
        items = [feed_item(a) for a in published_articles()[:FEED_LIMIT]]
        last_build = items[0]["pub_date"] if items else None
        resp = make_response(render_template("feed.xml", items=items, last_build=last_build))
        resp.headers["Content-Type"] = "application/rss+xml; charset=utf-8"
        resp.headers["Cache-Control"] = "public, max-age=600"
        return resp

    @app.get("/api/articles")
    def api_articles():
        return jsonify(published_articles())

    @app.get("/api/articles/<int:article_id>")
    def api_article(article_id):
        article = next((a for a in published_articles() if a["id"] == article_id), None)
        if article is None:
            return jsonify({"error": "Article not found."}), 404
        return jsonify(article)

    app.add_url_rule("/api/subscribe", "subscribe", limiter.limit(SUBSCRIBE_LIMIT)(subscribe), methods=["POST"])

    @app.errorhandler(429)
    def too_many(_e):
        return jsonify({"ok": False, "status": "limited", "message": MSG["limited"]}), 429

    @app.errorhandler(404)
    def not_found(_e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Not found."}), 404
        return render_template("404.html"), 404

    if admin_enabled():
        from admin import admin_bp

        app.register_blueprint(admin_bp)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=admin_enabled(), port=5000)
