# List pages for vineetneo.com: design

Date: 2026-12-05. Chosen by a design panel (three mockups, two judges; "slash pages" won 8 and 8 against 7/5 and
6/7) and left to Claude by Vineet ("upto you"). Mockups: the panel's `slash-pages` folder (not in the repository).

## Pages

Three kept pages, each a small page in the blog's look:

- `/now/`: what Vineet is doing this month, then `## Earlier`, a dated list of recent months.
- `/recs/`: things he recommends, in sections (Books, Music, Films and shows, Games, Food and drink, Go here,
  Coffee ranked, Places, Drives, Use, Worth a look, Things I miss), with a contents line at the top.
- `/someday/`: his list of things to do one day, as tick boxes; done items stay, ticked and grey.

No `/uses` (thin in the notes), no hub page, no page per list. Another kept page later is one more file in `_pages/`
with no code change.

## Content rules

Every entry comes from Vineet's own notes (`archive/vineet-maliakal-full-context.md`, `archive/forum.html`) in his
words, or from him directly. Nothing is invented: no years, no rankings he did not give (coffee ties stay ties).
Held off until he says otherwise: health and money (sobriety, debt, weight), "Fly a MiG-21" (a military aircraft),
"Testing the Duo" (unexplained), The Quiet Kings (unpublished), named people other than public figures, and any
line that runs down a business. He reads every page before he pushes.

## Source

One Markdown file per page in `_pages/` (kept off the site by the underscore, like `_blog/`):

```
---
title: Recs
description: Books, music, films, food, coffee, places and drives Vineet Maliakal would tell you to try.
updated: 2026-12-05
nav: 2
contents: true
---

## Books

- *The Constitution of Liberty*, Hayek: I'm reading it again.
```

Keys: `title`, `description` (155 characters or fewer), `updated` (YYYY-MM-DD) and `nav` (whole number, the
order in the nav) are required; `contents` (true: a contents line from the `##` headings) and `fresh_for` (days)
are optional. Unknown keys fail the build. The slug is the file name, under the blog's slug rule, and must not be
`blog`, `img` or any existing top-level name.

The body is the blog's Markdown subset plus task-list items: `- [ ] text` and `- [x] text` render as tick boxes
(`<li class="todo">`, the box drawn in CSS and hidden from screen readers, a done item announced as done).

## Output

`/<slug>/index.html` from a new `_tools/templates/page.html`: the site name, the nav, the pink rule, the h1,
"Updated <date>", the body, a rule and an 11px footer ("top" when the page has contents; "This is a now page"
linking nownownow.com/about on `/now/`; "Reply by email" with the page title as the subject). CSS: `page.css`,
`nav.css` and a new `list.css` (square pink bullets, the 1px table style, the tick boxes, `## ` headings at 1em).
Head: `<title> · Vineet Maliakal`, description, canonical, Open Graph (`website`), the default share image, and
WebPage JSON-LD (name, description, dateModified, author Person). In the sitemap with `lastmod` = `updated`. Not
in the feed. A page past its `fresh_for` makes the build print a warning (never an error: output must not depend
on the day it runs).

## Nav

One list, built from data: `home` always; `blog` when a published post exists; then the kept pages by `nav`.
With nothing but the homepage, no nav at all (the blog's "no posts, no nav" rule becomes "nothing else to link,
no nav"). From 800px wide the nav hangs in the left margin and a half-line gap separates the kept pages from
`home` and `blog`; below 800px it is one line under the name. Every page the build writes, and the homepage's
marked regions, carry the same nav.

## Tests

The page loader and its checks; the task-list syntax; the nav in every state (nothing; pages only; posts only;
both; current page on each); the pages' head tags, JSON-LD, sitemap entries and contents line; the freshness
warning; `--check` with pages.
