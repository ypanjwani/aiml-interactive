## Data Schema
For now, all article data is stored in `articles.json` (no database).
The same structure is designed so it can move to a PostgreSQL table later without changes — see the end of this file.

---

## `articles.json` — file layout

```json
{
  "next_id": 3,
  "articles": [
    { ...article... },
    { ...article... }
  ]
}
```

| Key | Type | Detail |
|---|---|---|
| `next_id` | integer | The id the next new article will get. Increases by 1 on every create and **never goes down**, even after a delete — so an id is never reused (a reused id would make RSS-to-email think an old article is the same as a new one) |
| `articles` | array | List of article objects (fields below) |

---

## Article — fields

| # | Field | Type | Required | Filled by | Detail |
|---|---|---|---|---|---|
| 1 | `id` | integer | yes | backend (auto) | Unique, permanent. Taken from `next_id`. Used in admin routes (`/api/admin/articles/<article_id>`) and as the RSS item ID |
| 2 | `slug` | string | yes | backend (auto) | URL-friendly version of the title, e.g. `"Attention Is All You Need"` → `attention-is-all-you-need`. Unique. Used for sharing (`#slug`). Lowercase letters, numbers, hyphens only. If the slug already exists, add `-2`, `-3`... **Fixed once the article is first published** (once `published_at` is set — even if it goes back to draft — changing it would break shared links) |
| 3 | `title` | string | yes | admin form | Article title. 3–120 characters |
| 4 | `description` | string | yes | admin form | Short summary shown on the card, detail panel and email. 20–300 characters |
| 5 | `github_url` | string | yes | admin form | Link to the article on GitHub Pages. Must be `https`, on my `github.io` domain, page must load (HTTP 200), and must be unique across all articles |
| 6 | `category` | string | yes | admin form | One main category, e.g. `"Deep Learning"`, `"NLP"`, `"Probability"`. Used for filtering |
| 7 | `tags` | array of strings | no | admin form | Extra keywords, e.g. `["transformers", "attention"]`. Lowercase, max 8 tags, each max 30 characters. Empty array `[]` if none |
| 8 | `thumbnail` | string | yes | backend | Image shown on the card, detail panel and email. Always a local path: `/static/thumbnails/7.png` (uploaded, or the page's `og:image` downloaded locally) or `/static/thumbnails/placeholder.png` |
| 9 | `thumbnail_source` | string | yes | backend | Where the thumbnail came from: `"upload"`, `"og_image"` or `"placeholder"`. Needed so delete/edit removes **only** the article's own files (`upload` and `og_image`) — never the placeholder |
| 10 | `preview` | string or null | no | admin form | Path to the preview GIF/video, e.g. `/static/previews/7.gif`. `null` if none |
| 11 | `status` | string | yes | admin form | `"draft"` or `"published"`. Only `published` articles appear on the site and in `/feed.xml` |
| 12 | `created_at` | string (ISO 8601, UTC) | yes | backend (auto) | When the article was first saved, e.g. `"2026-12-13T10:30:00Z"`. Never changes |
| 13 | `updated_at` | string (ISO 8601, UTC) | yes | backend (auto) | Last time the article was edited. Updated on every save |
| 14 | `published_at` | string (ISO 8601, UTC) or null | no | backend (auto) | Set **the first time** status becomes `published`. `null` while still a draft. Does not change on later edits. Used to sort articles (newest first) and as the RSS publish date |
| 15 | `newsletter_campaign_id` | integer or null | no | backend (auto) | Id of the article's Brevo email campaign, created by "Send test" or "Email subscribers". Reused so edits refresh the same campaign. `null` until then |
| 16 | `newsletter_sent_at` | string (ISO 8601, UTC) or null | no | backend (auto) | When the article was emailed to subscribers. Once set, "Email subscribers" refuses to send again. `null` if never emailed |

---

## Example article

```json
{
  "id": 2,
  "slug": "attention-is-all-you-need",
  "title": "Attention Is All You Need",
  "description": "An interactive walkthrough of the transformer's attention mechanism, from queries and keys to multi-head attention.",
  "github_url": "https://username.github.io/attention-explainer/",
  "category": "Deep Learning",
  "tags": ["transformers", "attention"],
  "thumbnail": "/static/thumbnails/2.png",
  "thumbnail_source": "upload",
  "preview": "/static/previews/2.gif",
  "status": "published",
  "created_at": "2026-12-10T09:00:00Z",
  "updated_at": "2026-12-12T14:20:00Z",
  "published_at": "2026-12-12T14:20:00Z",
  "newsletter_campaign_id": 12,
  "newsletter_sent_at": "2026-12-12T15:05:00Z"
}
```

---

## Rules

- **Files are named by id:** uploaded image → `static/thumbnails/<id>.<ext>`, preview → `static/previews/<id>.<ext>`. No name clashes, easy to delete.
- **Thumbnail fallback order:** uploaded image → `og:image` from `github_url` (downloaded to `static/thumbnails/<id>.<ext>`, same type/size limits as uploads) → `/static/thumbnails/placeholder.png`.
- **Uploads:** image types `png / jpg / gif / webp`, max 2 MB. Preview `gif / mp4 / webm`, max 5 MB (they go into git).
- **Status changes:**
  - draft → published: set `published_at` (only if it is still `null`)
  - published → draft: article is hidden again; `published_at` is kept
- **Edit:** duplicate `github_url` check skips the article being edited. `slug` follows the title only while `published_at` is `null`.
- **Delete:** remove the article from `articles.json` and delete its thumbnail file only if `thumbnail_source` is `"upload"` or `"og_image"` (and its preview, if any). `next_id` is not changed.
- **Newsletter:** an article is emailed at most once; `newsletter_sent_at` is set right after Brevo accepts the send. Older articles without these two keys count as `null`.
- **Times:** always stored in UTC.
- **Writing the file:** write to a temporary file first, then replace `articles.json` — so a crash in the middle never leaves a broken file.

---

## Later: PostgreSQL table

When moving to PostgreSQL, each article becomes one row in an `articles` table. `next_id` is no longer needed — PostgreSQL's identity column does the same job.

```sql
CREATE TABLE articles (
    id               INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug             VARCHAR(140) NOT NULL UNIQUE,
    title            VARCHAR(120) NOT NULL,
    description      VARCHAR(300) NOT NULL,
    github_url       TEXT         NOT NULL UNIQUE,
    category         VARCHAR(50)  NOT NULL,
    tags             TEXT[]       NOT NULL DEFAULT '{}',
    thumbnail        TEXT         NOT NULL,
    thumbnail_source VARCHAR(20)  NOT NULL
                     CHECK (thumbnail_source IN ('upload', 'og_image', 'placeholder')),
    preview          TEXT,
    status           VARCHAR(10)  NOT NULL DEFAULT 'draft'
                     CHECK (status IN ('draft', 'published')),
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    published_at     TIMESTAMPTZ,
    newsletter_campaign_id INTEGER,
    newsletter_sent_at     TIMESTAMPTZ
);

-- Fast listing of published articles, newest first
CREATE INDEX idx_articles_published ON articles (status, published_at DESC);
```

| JSON | PostgreSQL |
|---|---|
| integer | `INTEGER` |
| string | `VARCHAR(n)` / `TEXT` |
| array of strings | `TEXT[]` |
| ISO 8601 string | `TIMESTAMPTZ` |
| `null` | `NULL` |
