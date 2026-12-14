"""Site identity and URL helpers, shared by the public app, the admin and emails."""
import os

from flask import request

# Shown in the header, browser tab, link previews, the feed and emails.
SITE = {
    "name": "AI/ML, Interactive",
    "tagline": "Explainers you can play with",
    "description": "Interactive, visual explainers on machine learning and AI. "
                   "Drag, tweak and break the ideas until they click.",
}


def configured_site_url():
    """SITE_URL from the environment (no trailing slash), or '' if unset."""
    return (os.getenv("SITE_URL") or "").strip().rstrip("/")


def site_url():
    """Public base URL without trailing slash: SITE_URL on Render, the request host locally."""
    return configured_site_url() or request.host_url.rstrip("/")


def absolute_url(path):
    if not path or path.startswith(("http://", "https://")):
        return path
    return site_url() + "/" + path.lstrip("/")
