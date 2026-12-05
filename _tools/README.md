# The blog's build

The homepage, `index.html`, is written by hand. The blog is built: you write Markdown in `_blog/`, and
`_tools/build.py` writes the HTML. It needs Python 3.9 or later and nothing installed.

GitHub Pages never publishes a folder whose name starts with `_`, so `_blog/`, `_tools/` and `_docs/` stay off
vineetneo.com, while the built files (`blog/`, `sitemap.xml`, `robots.txt` and the nav in `index.html`) are committed
and go live. They are not secret, though: the repository is public on GitHub, so anything committed there, a draft
included, can be read by anyone who looks. Keep a draft you don't want seen out of commits until it's ready.
Don't add a `.nojekyll` file or a `_config.yml`: both change what GitHub publishes.

## Publish a post

1. Write `_blog/<slug>.md`. The file name is the address: `_blog/mint-clove.md` becomes
   `vineetneo.com/blog/mint-clove/`. Use lowercase letters, digits and hyphens. Start it with front matter:

   ```
   ---
   title: Mint, clove, saunf, paan
   date: 2026-12-05
   description: One sentence for Google and for share cards, 155 characters at most.
   ---

   The first paragraph.
   ```

   Optional keys: `seo_title` (a shorter title for the browser tab and Google, when the title plus
   " · Vineet Maliakal" passes 60 characters), `updated` (a later date, when you change a post), `image`
   (the share card's picture; by default the homepage's shed photo) and `draft: true`.

2. Pictures go in `_blog/<slug>/` (`_blog/mint-clove/jars.jpg`, written `![Four jars of beads](jars.jpg)`).
   Every picture needs its alt text. Site-wide pictures can be linked from `/img/`. Name files without a leading
   `_`, `.`, `#` or `~` (cameras write `_DSC0042.JPG`: rename it), since GitHub Pages won't publish those, and write
   names in their exact case: the live site is case-sensitive even though a Mac is not.

3. Build and look:

   ```bash
   python3 _tools/build.py
   python3 -m http.server 8765
   ```

   then open `http://localhost:8765/blog/`. The build stops, and writes nothing, if anything is wrong: a missing
   field, a description or title too long, a link or picture that points at nothing, a `#` heading.

4. Commit and push: `_blog/`, `blog/`, `index.html`, `sitemap.xml`, `robots.txt`, and any new picture in `img/`.
   The build only accepts links to files git will commit, so nothing in the git-ignored `archive/` folder.

5. In Google Search Console, ask Google to index the post's address.

6. A day or two later, open `_tools/out/<slug>-substack.html` in a browser, copy it into a new Substack post and
   send. It's the first three paragraphs (or everything above a `<!--more-->` line) and a link to the full post, so
   Google only ranks the copy on vineetneo.com.

## What you can write

| Write | Get |
| --- | --- |
| A blank line | a new paragraph |
| Two spaces or `\` at the end of a line | a line break |
| `## Heading` (to `####`) | a heading (the post's title is its only `#`) |
| `**bold**`, `*italic*`, `` `code` `` | bold, italic, code |
| `[text](https://…)`, `[text](/blog/other-post/)` | a link |
| `![what it shows](picture.jpg)` | a picture, sized from the file |
| `> quote` | a quote |
| `- item`, `1. item` | lists |
| ```` ``` ```` on the lines around code | a code block |
| `---` | a thin rule |
| A line starting with `<table>`, `<figure>`, `<div>`… | raw HTML, up to the next blank line |
| `<!--more-->` | where the Substack teaser ends |

Anything else is shown as typed.

## Other commands

- `python3 _tools/build.py --drafts` builds `draft: true` posts too, marked noindex, to preview them. Don't
  commit that build: run the plain build again first.
- `python3 _tools/build.py --check` changes nothing and fails if the built files are out of date.
- `python3 -m unittest discover -s _tools/tests` runs the tests.

## With no posts

The build writes `sitemap.xml` and `robots.txt`, removes `blog/` and leaves the homepage as it is: the nav (`home`,
`blog`) appears on every page, the homepage included, with the first published post. The build owns `blog/`
entirely: anything put there by hand is removed.

## The homepage's pictures

`index.html` and its pictures in `img/` are hand-made, not built. A picture that only ever shows small (the second
grid row) is saved at 384 pixels wide: more than twice its 168px cell (336), and enough for 3x phones up to 430px wide,
whose 127px cell needs 382 pixels. One that opens big when clicked keeps its full size, since the enlarged view shows
every pixel.

The large photos and the tweets also have a `.webp` copy beside them, served through `<picture>` with the JPEG or PNG
as the fallback. The photos' copies are made with `cwebp -q 82 -m 6 -sharp_yuv -metadata none` (`brew install webp`;
it is only for this, the build needs nothing installed), at the lowest quality that looks the same as the JPEG: 82 for
most, 84 for the concert, 88 for the grainy airframe. A photo whose copy would save little (`me-now.jpg`) has none.
The tweets' copies are lossless (`cwebp -lossless -z 9 -metadata none`), the same pixels as the PNG. Replace a picture
and its copy together: `_tools/tests/test_homepage.py` fails when a copy's pixel size differs from its fallback's, or
when it is no lighter.
