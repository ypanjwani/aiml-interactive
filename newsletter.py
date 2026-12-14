"""Thin Brevo client. All newsletter calls go through Flask, never the browser.

Errors are raised as NewsletterError carrying only an HTTP status and a short
reason: never the API key or Brevo's raw response.
"""
import logging
import os
from urllib.parse import quote

import requests

API = "https://api.brevo.com/v3"
TIMEOUT = 10
log = logging.getLogger(__name__)


class NewsletterError(Exception):
    def __init__(self, reason, status=None):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def _env(name):
    return (os.getenv(name) or "").strip()


def config():
    """Current settings (read at call time, so .env edits apply after a restart)."""
    list_id = _env("BREVO_LIST_ID")
    template_id = _env("BREVO_DOI_TEMPLATE_ID")
    return {
        "api_key": _env("NEWSLETTER_API_KEY"),
        "list_id": int(list_id) if list_id.isdigit() else None,
        "doi_template_id": int(template_id) if template_id.isdigit() else None,
        "sender_email": _env("NEWSLETTER_SENDER_EMAIL"),
        "sender_name": _env("NEWSLETTER_SENDER_NAME") or "AI/ML, Interactive",
        "test_email": _env("NEWSLETTER_TEST_EMAIL"),
    }


def missing_settings(*names):
    """Names of required settings that are empty, for clear admin messages."""
    env_names = {"api_key": "NEWSLETTER_API_KEY", "list_id": "BREVO_LIST_ID",
                 "doi_template_id": "BREVO_DOI_TEMPLATE_ID", "sender_email": "NEWSLETTER_SENDER_EMAIL",
                 "test_email": "NEWSLETTER_TEST_EMAIL"}
    cfg = config()
    return [env_names[n] for n in names if not cfg[n]]


def _request(method, path, json=None, ok=(200, 201, 204), allow=()):
    key = config()["api_key"]
    if not key:
        raise NewsletterError("NEWSLETTER_API_KEY is not set")
    try:
        resp = requests.request(method, API + path, json=json, timeout=TIMEOUT,
                                headers={"api-key": key, "accept": "application/json"})
    except requests.RequestException as e:
        log.warning("Brevo %s %s failed: %s", method, path.split("?")[0], type(e).__name__)
        raise NewsletterError("network error") from None
    if resp.status_code in ok or resp.status_code in allow:
        return resp
    # Brevo's error messages are short and contain no secrets; keep only the code/message.
    try:
        body = resp.json()
        reason = body.get("message") or body.get("code") or "error"
    except ValueError:
        reason = "error"
    log.warning("Brevo %s %s -> %s", method, path.split("?")[0], resp.status_code)
    raise NewsletterError(str(reason)[:200], resp.status_code)


# ---------- subscribers ----------

def get_contact(email):
    """The contact as a dict, or None if Brevo doesn't know this email."""
    resp = _request("GET", f"/contacts/{quote(email, safe='')}?identifierType=email_id", allow=(404,))
    return None if resp.status_code == 404 else resp.json()


def is_subscribed(contact, list_id):
    return bool(contact) and list_id in (contact.get("listIds") or []) and not contact.get("emailBlacklisted")


def start_double_optin(email, redirect_url):
    """Sends Brevo's confirmation email; the contact joins the list only after clicking it.
    Calling it again for a pending contact sends the email again."""
    cfg = config()
    _request("POST", "/contacts/doubleOptinConfirmation", json={
        "email": email,
        "includeListIds": [cfg["list_id"]],
        "templateId": cfg["doi_template_id"],
        "redirectionUrl": redirect_url,
    })


# ---------- campaigns ----------

def campaign_name(article):
    return f"article-{article['id']}: {article['title']}"[:255]


def get_campaign(campaign_id):
    resp = _request("GET", f"/emailCampaigns/{int(campaign_id)}", allow=(404,))
    return None if resp.status_code == 404 else resp.json()


def save_campaign(article, html, preview_text):
    """Create the article's campaign, or update it if it exists and isn't sent yet.
    Returns the campaign dict (id, status...)."""
    cfg = config()
    payload = {
        "name": campaign_name(article),
        "subject": article["title"],
        "previewText": preview_text,
        "sender": {"name": cfg["sender_name"], "email": cfg["sender_email"]},
        "htmlContent": html,
        "recipients": {"listIds": [cfg["list_id"]]},
        "inlineImageActivation": False,
    }
    existing = get_campaign(article["newsletter_campaign_id"]) if article.get("newsletter_campaign_id") else None
    if existing:
        if existing.get("status") == "draft":
            _request("PUT", f"/emailCampaigns/{existing['id']}", json=payload)
        return get_campaign(existing["id"])
    resp = _request("POST", "/emailCampaigns", json=payload)
    return get_campaign(resp.json()["id"])


def send_test(campaign_id, email):
    _request("POST", f"/emailCampaigns/{int(campaign_id)}/sendTest", json={"emailTo": [email]})


def send_now(campaign_id):
    _request("POST", f"/emailCampaigns/{int(campaign_id)}/sendNow")
