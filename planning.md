## Agenda
A website that keeps all my AI/ML interactive articles in one place. Visitors can browse and preview every article on the site, and subscribe to a newsletter with their email so new articles reach them directly in their inbox.

Everything is free: no sign-in, no login, no payment gateway.

## Where things live
- **Articles** — already built as static HTML/CSS/JS explainers, hosted on **GitHub Pages** (`username.github.io/...`). No change to them.
- **Website (this project)** — a **Flask** app hosted on a Python host (Render recommended). GitHub Pages can only serve static files, so it cannot run the Flask site.
- The site's "Read complete article" button links out to the article's GitHub Pages URL (not the github.com repo URL, which shows source code instead of the running explainer).

## User Management
There will be two users:
1. **Reader** — sees and reads published articles, can subscribe. No sign-in/login needed.
2. **Admin** — creates and manages articles (me only).

- The admin interface runs **only locally on my laptop**, never on the live site
- Admin routes are enabled only when `ADMIN_ENABLED=true` is set in my local `.env`; this flag is never set on Render, so `/admin` returns 404 there
- Since admin is never online, no admin login is needed
- Publishing = admin form writes to local `articles.json` → I review with `git diff` → I push to GitHub → Render redeploys from GitHub

## Frontend
- Plain HTML, CSS, JS (served by Flask via templates/static); can change later
- Smooth and catchy design — should not look like another SaaS product. Chosen look: dark "lab notebook" (dot-grid background, Instrument Serif headlines, mono labels, acid-lime accent)
- Site name is a placeholder for now ("AI/ML, Interactive"), set in `SITE` in `app.py`
- Home page shows all articles directly
- Filter articles by category/tags
- Clicking an article opens a detail panel on the same page: description, preview (GIF/short video), and a "Read complete article" button linking to GitHub Pages
- Detail panel updates the URL (e.g. `#transformers`) so an article can be shared directly; Back closes the panel
- "Copy link" in the panel copies `/a/<slug>`: the same page with that article's Open Graph tags (crawlers ignore `#...`, so `#slug` links can't show the article's thumbnail)
- Category/tag filters are kept in the query string (`?category=NLP&tag=attention`)
- Subscribe box inline on the home page (or a small modal) — no separate page, fewer clicks
- Open Graph tags so shared links show a thumbnail

### Admin page (local only)
- Form fields: title, description, GitHub Pages link, category/tags, image (optional), preview GIF (optional), status (draft / published)
- If no image is given, use the article page's `og:image`; if that is missing too, use a default placeholder
- Submit button sends the form data as JSON to the backend
- List of existing articles with edit and delete

## Backend (Flask)
- Article info stored in `articles.json` (no database for now; move to PostgreSQL later if needed — see `DatabaseSchema.md`)
- Newsletter service: **Brevo** (free plan: API included, 300 emails/day). Brevo stores the subscriber list ("AI/ML Interactive – subscribers") and sends the emails; Flask talks to it through `newsletter.py`
- Only `published` articles appear on the site and in `/feed.xml`; drafts stay hidden
- Admin (local only, behind `ADMIN_ENABLED`):
  - Receives the article JSON from the admin form
  - Validates the link: https, on my `github.io` domain, page loads, not already in `articles.json`
  - Validates uploaded images: allowed types (png/jpg/gif/webp) and size limit; saves them to `static/thumbnails/`
  - Fetches `og:image` from the link when no image is given
  - Auto-fills `slug` and `published_at`
  - Writes the article to local `articles.json`; supports edit and delete

### Routes
**Public (live on Render + local)**

| Route | Purpose |
|---|---|
| `GET /` | Home page rendered from published articles in `articles.json` |
| `GET /a/<slug>` | Share link: home page with that article's Open Graph tags, panel opens on load; 404 for drafts |
| `GET /api/articles` | List of published articles as JSON |
| `GET /api/articles/<article_id>` | One published article; 404 if it is a draft or doesn't exist |
| `POST /api/subscribe` | JSON only. Validate email, then start Brevo's double opt-in (or answer "already subscribed"). Rate limited |
| `GET /feed.xml` | RSS feed of published articles |

**Admin (local only — registered only when `ADMIN_ENABLED=true`, otherwise 404)**

| Route | Purpose |
|---|---|
| `GET /admin` | Admin page: article form + list of all articles |
| `GET /api/admin/articles` | List of all articles, drafts included |
| `GET /api/admin/articles/<article_id>` | One article (any status), to fill the edit form |
| `POST /api/admin/articles` | Create an article: validate, write to `articles.json`. Accepts `multipart/form-data` (fields + optional image + optional preview GIF) |
| `PUT /api/admin/articles/<article_id>` | Update an article. Accepts `multipart/form-data` (fields + optional new image + optional new preview GIF); a replaced file is deleted |
| `POST /api/admin/articles/<article_id>/newsletter/test` | Create/refresh the article's Brevo campaign and send a test to `NEWSLETTER_TEST_EMAIL` |
| `POST /api/admin/articles/<article_id>/newsletter/send` | Email the article to all subscribers (once). Refuses if already sent, `SITE_URL` isn't the public https URL, or the thumbnail isn't live on the site yet |
| `DELETE /api/admin/articles/<article_id>` | Remove an article from `articles.json` and delete its uploaded image and preview files (never `placeholder.png`) |

### Subscribe rules
- Validate email properly: format check on the frontend + `email-validator` on the backend (the backend check is the one that counts; frontend checks can be bypassed)
- All calls to the newsletter service go through Flask — the browser never talks to the provider directly
- Newsletter service sends a confirmation email (double opt-in) — the real proof the address exists
- Clear messages for each case:
  - New email → "Check your inbox to confirm"
  - Already subscribed → "You're already subscribed" (map the provider's "already exists" response)
  - Signed up but not confirmed yet → "Check your inbox to confirm" (resend if the provider supports it)
  - Provider down / error → "Something went wrong, try again later" (never show raw provider errors)
- Bot protection:
  - Hidden honeypot field — if filled, return a fake success and do nothing
  - Rate limiting with `Flask-Limiter` (e.g. 5 requests/minute per IP)
  - Render sits behind a proxy, so use Werkzeug's `ProxyFix` — otherwise every visitor looks like the same IP and the limit blocks everyone
- Unsubscribe link in every email (handled by the newsletter service)
- Request must be `Content-Type: application/json` (plain cross-site form posts are rejected)
- Brevo redirects to `/?subscribed=1` after confirmation; the page shows "You're in"

### Secrets
- Newsletter API key lives in `.env`, loaded with `python-dotenv`
- `.env` is in `.gitignore` — never committed to GitHub; `.env.example` (empty values) is committed as a reference
- Add `.gitignore` **before** the first commit, so `.env` is never accidentally pushed
- The key is used only in Flask — never sent to the frontend, never printed in logs or error messages
- On Render: set the API key and `SITE_URL` (public base URL, used for absolute links) in the dashboard's Environment settings
- `ADMIN_ENABLED` is not a secret, but it lives in local `.env` only — never set it on Render
- If the key ever gets pushed by mistake: revoke it in the provider's dashboard and create a new one (deleting the commit is not enough)

## Flow

### Reader
1. Visitor lands on the home page and sees all published articles
2. Clicks an article → detail panel opens on the same page (description, preview, "Read complete article")
3. Clicks "Read complete article" → redirected to the article on GitHub Pages
4. Or enters email in the subscribe box → Flask validates → sends JSON to the newsletter service
5. Newsletter service stores the email and sends a confirmation

### Admin (publishing a new article)
1. Run Flask locally with `ADMIN_ENABLED=true` and open `/admin`
2. Fill the form (title, description, GitHub Pages link, tags, image, preview, status) → submit
3. Flask validates the link and image, then writes the article to local `articles.json` (and the image to `static/thumbnails/`)
4. Review the change with `git diff`
5. `git push` to GitHub → Render redeploys from GitHub
6. If status is `published`: the article appears on the live site and in `/feed.xml`
7. If status is `draft`: it is deployed but stays hidden from the site and feed
8. Once the published article is live on Render: in local `/admin`, click **Send test** (email to myself) → check it → **Email subscribers** (two-step confirm, only once per article)
9. Commit and push `articles.json` again so the live copy records `newsletter_sent_at`

## Email content
Gmail does not run JS, so the interactive article can't live inside the email.
Each email contains: title, description, thumbnail (static image/GIF), and a "Read complete article" button linking to the GitHub Pages article — the same link as on the site.

- The email is built by Flask from `templates/email/article.html` and sent as a Brevo campaign (one campaign per article, named `article-<id>: <title>`)
- Image URLs in emails and the feed must be **absolute** (`https://<site>.onrender.com/static/thumbnails/...`), so `SITE_URL` must be set in the **local** `.env` too when sending
- GIFs animate in Gmail, but Outlook shows only the first frame — make sure the first frame looks good
- Render's free tier sleeps when idle, so images may load slowly when the email is first opened
- Sending is a manual button, so editing a published article never emails anyone again; `newsletter_sent_at` blocks a second send
- Each feed item still has a stable ID (the article's `id`) for RSS readers
- Unsubscribe link in the footer uses Brevo's `{{ unsubscribe }}` tag

## Architecture
```
  MY LAPTOP (local only)
  Flask + ADMIN_ENABLED=true
  /admin form ──> articles.json + static/thumbnails/
                        |
                   git diff → git push
                        |
                        v
                     GitHub repo
                        |
                  Render redeploys
                        |
                        v
                Flask site (Render) ── /admin = 404
                        |
          +-------------+---------------------+
          |                                   |
   Explore Articles                     Subscribe box
   (published only)                           |
          |                          POST /api/subscribe
   Detail panel: desc,                        |
   preview, button                   Brevo (subscriber list,
          |                          double opt-in, campaigns) <── local /admin
          |                                   |                   "Email subscribers"
          |                                   |
          +-------> GitHub Pages <------------+
                  (interactive article)
```

## Folder structure
```
app.py                     public routes + /api/subscribe; registers admin only if ADMIN_ENABLED=true
admin.py                   admin routes (Flask Blueprint, local only), incl. newsletter test/send
store.py                   load/save articles.json, slugs, public fields
validation.py              admin form, link and upload checks, og:image
newsletter.py              Brevo client (contacts, double opt-in, campaigns)
siteconf.py                site name/tagline, SITE_URL and absolute URLs
articles.json              all article data
templates/
  index.html               home page + detail panel + subscribe box
  admin.html               admin form + article list (local only)
  feed.xml                 RSS feed template
  404.html                 not-found page
  email/article.html       newsletter email
static/
  css/
    style.css
    admin.css
  js/
    main.js                detail panel, filters, #slug routing
    subscribe.js           subscribe box
    admin.js               admin form, edit, delete, newsletter buttons
  thumbnails/              article images (uploaded or default)
    placeholder.png        fallback when no image and no og:image
  previews/                preview GIFs/videos (keep small, they go into git)
.env                       secrets + ADMIN_ENABLED (never committed)
.env.example               same keys with empty values (committed, as a reference)
.gitignore                 includes .env
requirements.txt           flask, python-dotenv, email-validator, Flask-Limiter, requests, gunicorn
planning.md
DatabaseSchema.md
```

## Build order
1. Project setup: Flask skeleton, `.gitignore`, `.env` / `.env.example`, `requirements.txt`, `articles.json` with its fields defined
2. Admin (local): form, create / edit / delete, link + image validation, `og:image` fallback
3. Home page: article cards (published only), filters by category/tags
4. Article detail panel + `#slug` sharing
5. Decide the newsletter provider → Brevo
6. `/api/subscribe` with validation, honeypot, rate limiting, clear messages; "Send test" / "Email subscribers" in admin
7. `/feed.xml` (absolute image URLs, stable item IDs)
8. Deploy to Render: set env vars, check that `/admin` returns 404
9. End-to-end test: publish a test article → push → check it appears on the site → Send test → Email subscribers → the email arrives

## Open decisions
- Newsletter: decided, Brevo (see above)
- Host: Render (recommended; free tier sleeps → first request after idle can take ~30–50s)
