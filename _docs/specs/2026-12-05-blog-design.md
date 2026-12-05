# Blog section for vineetneo.com: design

Date: 2026-12-05. Approved by Vineet in chat ("let's do then whatever you say").

## Goal

The infrastructure for a blog on vineetneo.com, with no posts. The site is the home of every post, so the posts
build authority for vineetneo.com; Substack is the email list and gets a teaser that links back (Substack cannot
point a canonical at another site, so a full copy there would compete with the site's own page).

Out of scope: any post (The Quiet Kings stays in `archive/`), ads (the right margin stays empty; an ad network is
its own decision later), comments, search, analytics, and changes to the homepage's existing content.

## What a reader sees

### Nav (left, 2003 style)

- One plain list of links, `home` and `blog`, shared by every page. The current page is plain text, not a link.
- From 800px wide: the list hangs in the left margin, right-aligned against the 520px column, its first line level
  with the name. The column does not move (`#page` becomes `position:relative`; the nav is absolutely positioned
  with `right:100%`).
- Below 800px: one line under the name, above the pink rule: `home · blog`.
- **No posts, no nav.** While no published post exists, the nav is not rendered anywhere, the homepage looks exactly
  as it does today, and `/blog/` is not built. The nav appears on every page, the homepage included, with the first
  published post.

### `/blog/`

A plain archive page in the homepage's look (Verdana, the pink rule, the 520px column): "Blog" as the h1, then the
posts grouped under year headings, newest first, each line its title (a link) and its date ("5 December 2026").
Under the list: "New posts by email on Substack" (link) and the RSS feed (link).

### A post, `/blog/<slug>/`

The nav; the title (h1); the date; the body; then a rule and "Get new posts by email on Substack" and "Reply by
email" (`mailto:vineetmaliakal@gmail.com?subject=<title>`). Body text 14px/1.75 (13px Verdana is the homepage's
size; posts are for reading), 15px below 560px wide as the homepage does. Images never wider than the column (a small
image keeps its own size), with `width` and `height` set from the file, as displayed (EXIF rotation applied). No drone cursor on blog pages.

## How a post is written

- Source: `_blog/<slug>.md`. The slug is the file name: lowercase letters, digits and hyphens.
- Front matter between `---` lines, `key: value` per line:
  - `title` (required), `date` (required, `YYYY-MM-DD`), `description` (required, 155 characters or fewer);
  - `seo_title` (optional: a shorter title for the head, which reads `<seo_title> · Vineet Maliakal`; for when
    `<title> · Vineet Maliakal` would pass 60 characters);
  - `updated` (optional, `YYYY-MM-DD`), `image` (optional share image, a path inside the post's folder or under
    `/img/`), `draft` (optional, `true`).
- Pictures and files for a post go in `_blog/<slug>/` and are copied to `blog/<slug>/`.
- Body: Markdown, the subset below, plus raw HTML blocks for anything else (a table, an exhibit).
- `<!--more-->` on its own line marks where the Substack teaser ends (default: the first three paragraphs).

### Markdown subset

Paragraphs; `##`–`####` headings (the h1 is the title; a `#` heading is a build error); `**bold**`, `*italic*`,
`` `code` ``; links `[text](url)` and images `![alt](src)` (alt required); `> ` blockquotes; `- ` and `1. ` lists,
one level; fenced code blocks; `---` rules; hard line breaks (a line ending in two spaces or `\`); a line that starts
a block-level HTML tag opens a raw HTML block that runs to the next blank line. All other text is HTML-escaped.
Headings get ids from their text, unique on the page.

## The build

`python3 _tools/build.py`, Python 3.9+, standard library only. It reads `_blog/`, validates every post, then writes:

| Output | Content |
| --- | --- |
| `blog/<slug>/index.html` | each published post |
| `blog/index.html` | the archive |
| `blog/feed.xml` | RSS 2.0, newest 20 posts, full content with absolute URLs |
| `404.html` | the not-found page, at the root (see Site basics) |
| `sitemap.xml` | the homepage, `/blog/` and every post (`lastmod` from `updated` or `date`) |
| `robots.txt` | allow all, and the sitemap's address |
| `index.html` | only the two marked nav regions (head CSS and body nav), regenerated |
| `_tools/out/<slug>-substack.html` | the teaser, for pasting into Substack (git-ignored) |

With no published post it writes `404.html` (without the nav), `sitemap.xml` (the homepage only) and `robots.txt`,
removes `blog/`, and empties the homepage's nav regions.

Each post page's head: `<title>` (60 characters or fewer: `<seo_title or title> · Vineet Maliakal`), meta
description, canonical `https://vineetneo.com/blog/<slug>/`, Open Graph (`article`, title, description, URL, image,
`article:published_time`), Twitter `summary_large_image`, the RSS `alternate` link, and BlogPosting JSON-LD
(headline, description, datePublished, dateModified, author Person "Vineet Maliakal" with url
`https://vineetneo.com/`, image, mainEntityOfPage). The default share image is `/img/og-default.png`, with its
width, height and alt text (see Site basics); the archive uses it too, as a `summary_large_image` card.

### Checks (the build fails and writes nothing)

A missing or malformed required field; a description over 155 characters; a head title over 60; a bad or duplicate
slug; a date that is not a real date; a `#` heading in the body; an image without alt text; a relative link or
image that points at nothing; front matter keys it does not know.

`--drafts` builds draft posts too, for a local look (never commit that build). `--check` builds in memory and exits
non-zero when any generated file on disk differs, so a commit never carries stale pages.

### Hosting

GitHub Pages builds `main` with Jekyll (legacy build). Jekyll copies HTML without front matter as it is, never
publishes folders or files whose names start with `_`, `.`, `#` or `~` (or end in `~`), and turns loose Markdown
into pages. So every source and tool lives in `_blog/`, `_tools/` and `_docs/`, and nothing else in the repository
is Markdown. Those folders are kept off the site, not secret: the repository is public on GitHub. The built HTML,
XML and text files are committed. Local preview is the existing `python3 -m http.server 8765` (`.claude/launch.json`).

## Site basics (added 2026-12-05)

On the homepage and every page the build writes.

- **Favicons**, at the root: `favicon.svg`, `favicon.ico` (16 and 32 px, PNG inside) and `apple-touch-icon.png`
  (180 px, opaque, on white). The drawing is the homepage's drone cursor simplified to read at 16 px: the pink body,
  the black arms and four white-filled black rotors; no blades or camera dot; every edge on a whole pixel at 16 px; no
  dark-mode variant (a dark rule would also fire where the icon sits on white). `_tools/make_icons.py` (Pillow)
  draws all three from one set of numbers. Every page's head links them with absolute paths:
  `<link rel="icon" href="/favicon.ico" sizes="32x32">`, the SVG, and the touch icon (`ICON_LINKS`).
- **The share card**, `img/og-default.png`, 1200 x 630, drawn by `_tools/make_share_image.py` (Pillow and the Mac's
  Verdana): white, "Vineet Maliakal" in Verdana bold, the pink rule, the homepage's line "I've been flying drones
  since I was seven." and the shed photo (`img/garage-board.jpg`) in a thin black frame. It is `DEFAULT_IMAGE`, with
  `DEFAULT_IMAGE_ALT`, in `_tools/blog/config.py`. It is saved with 256 colours and stays under 300,000 bytes, the
  size over which WhatsApp is widely reported to drop a link preview's picture; a test checks the committed file.
- **The homepage's head**, by hand, outside the marked regions: a canonical `https://vineetneo.com/`; Open Graph
  (`website`, site name, title, the meta description, URL, the share card with its width, height and alt);
  Twitter `summary_large_image` with `twitter:creator` `@vineetneo`; and one JSON-LD `@graph` holding a WebSite
  (`name` "Vineet Maliakal", `url` the homepage, as Google's site-name documentation asks, on the home page only) and a
  ProfilePage (`isPartOf` the WebSite) whose `mainEntity` is a Person built only from what the homepage states: name,
  url, image (`img/me-now.jpg`), `sameAs` (the X, LinkedIn, Instagram and Substack links in "Say hello"), `alumniOf`
  (St. Xavier's College, Kolkata and IIM Kozhikode) and `worksFor` (AMOS Aerospace, `https://amosaerospace.com`). No
  dates, job title or description: the page states none for it.
- **The 404 page**, `404.html` at the root, built from `_tools/templates/404.html`: the site's look, the name
  linking home, the nav when there are posts (no current page), "Not found." as the h1 and a link to the homepage.
  `noindex`, no canonical, never in the sitemap. GitHub Pages serves it for a missing address at any depth, so it
  uses absolute paths only.

## Files

```
_blog/                      post sources (empty but for a README on the front matter)
_tools/build.py             the build (CLI)
_tools/make_icons.py        draws the favicons (Pillow)
_tools/make_share_image.py  draws the share card, img/og-default.png (Pillow, Verdana)
_tools/blog/markdown.py     the Markdown converter
_tools/blog/...             front matter, checks, templates, feeds, image sizes
_tools/templates/           post.html, archive.html, 404.html, nav.css, page.css, teaser.html
_tools/tests/               unittest suite and fixture posts
_tools/README.md            how to write, build, preview and publish a post
_docs/specs/                this file
```

## Testing

`python3 -m unittest discover _tools/tests` (stdlib). Covered: the converter (each construct, escaping, raw HTML,
heading ids, line breaks); front matter and every check; the outputs for zero posts (homepage byte-identical to the
committed one apart from the empty nav regions, no `blog/`) and for fixture posts (archive order and years, feed
validity as XML, sitemap entries, head tags and their lengths, JSON-LD parses, nav current-page state, the teaser
cut); `--check` on fresh and stale output. The 404 page (noindex, absolute paths only, the nav only with posts, not
in the sitemap); the icon links on every built page; and, on the real repository, the homepage's head (its JSON-LD
parses, each Person fact is on the page, the canonical, the share card's file, size, weight (under 300,000 bytes)
and alt, the icon files, and `favicon.svg` matching its script). Then a browser look at 1280, 1024, 768, 375 and
360px with a fixture post built into a temporary copy, never committed.

## Publishing a post (for the README)

1. Write `_blog/<slug>.md` (and `_blog/<slug>/` for pictures).
2. `python3 _tools/build.py`, then preview on `python3 -m http.server 8765`.
3. Commit `_blog/`, `blog/`, `index.html`, `404.html`, `sitemap.xml`, `robots.txt`; push.
4. Ask Google Search Console to index the post's URL.
5. A day or two later, paste `_tools/out/<slug>-substack.html` into Substack and send.
