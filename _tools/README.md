# The blog's build

The homepage, `index.html`, and the things-I-like page, `likes/index.html`, are written by hand. The blog is built: you write Markdown in `_blog/`, and
`_tools/build.py` writes the HTML. It needs Python 3.9 or later and nothing installed.

GitHub Pages never publishes a folder whose name starts with `_`, so `_blog/`, `_tools/` and `_docs/` stay off
vineetneo.com, while the built files (`blog/`, `404.html`, `sitemap.xml`, `robots.txt` and the nav in the two hand-written pages)
are committed and go live. They are not secret, though: the repository is public on GitHub, so anything committed there, a draft
included, can be read by anyone who looks. Keep a draft you don't want seen out of commits until it's ready.
Don't add a `.nojekyll` file or a `_config.yml`: both change what GitHub publishes.

## Publish a post

1. Write `_blog/<slug>.md`. The file name is the address: `_blog/mint-clove.md` becomes
   `vineetneo.com/blog/mint-clove/`. Use lowercase letters, digits and hyphens, and `.md` in lower case. Save it
   as UTF-8 (any code editor does; in TextEdit, Format > Make Plain Text first). Only posts, their folders and
   `README.md` go in `_blog/`: anything else there stops the build. What editors and the Mac leave beside a file is
   skipped, here and in a post's folder (Emacs's `#x.md#`, `.#x.md` and `x.md~`, Office's `~$x`, Finder's
   `.DS_Store` and `._x`), and git ignores it, so `git add _blog/` leaves it out. No other name hides a file from
   git: a post named `.x.md`, `#x.md` or `~x.md` stops the build, since git would commit it to the public repository.
   Start it with front matter:

   ```
   ---
   title: Mint, clove, saunf, paan
   date: 2026-12-05
   description: One sentence for Google and for share cards, 155 characters at most.
   ---

   The first paragraph.
   ```

   Optional keys: `seo_title` (a shorter title for the browser tab and Google, when the title plus
   " · Vineet Maliakal" passes 60 characters; the same ending follows it, so it is 42 characters at most), `updated` (a later date, when you change a post), `image`
   (the share card's picture; by default the site's own card, `img/og-default.png`; under 300 KB, since WhatsApp
   drops a larger one, so save a phone photo about 1200 pixels wide: the build stops on a larger file) and
   `draft: true`.

2. Pictures go in `_blog/<slug>/` (`_blog/mint-clove/jars.jpg`, written `![Four jars of beads](jars.jpg)`), as
   JPEG, PNG, GIF, WebP or SVG. The build stops on an iPhone's HEIC or a TIFF, which only Safari shows, and on a
   file that is not a picture (a Finder alias): in Preview, File > Export, Format JPEG.
   Every picture needs its alt text, an `<img>` in raw HTML too: `alt="what it shows"`, or `alt=""` for one that is
   only decoration. A phone photo often holds the place it was taken (GPS), and the build stops on one, since
   `_blog/` is public too: remove it in Preview (Tools > Show Inspector, the GPS tab, Remove Location Info), or turn
   Location off under Options in the iPhone's share sheet before AirDrop. Site-wide pictures can be linked from `/img/`. Name files without a leading
   `_`, `.`, `#` or `~` (cameras write `_DSC0042.JPG`: rename it), since GitHub Pages won't publish those, and write
   names in their exact case: the live site is case-sensitive even though a Mac is not. A space ends a Markdown
   address, so rename a file with spaces in its name (a Mac's `Screenshot 2026-12-05 at 10.30.12.png` to
   `shed.png`), or write each space as `%20`: `![The shed](Screenshot%202026-12-05%20at%2010.30.12.png)`. Always
   rename a screenshot taken on a 12-hour clock: the space before its AM or PM is a narrow no-break space, which looks
   the same but is not `%20`. A title after an address (`"…"`) is not read either. The build stops on each of these.
   No file or folder at the top of
   the folder may be called `index.html`, in any case: that is the post's own page. Copy a picture in, never link it (`ln -s`): git
   commits only the link, so the build refuses one. If you change only the case of a name git already has
   (`Jars.jpg` to `jars.jpg`), git on a Mac does not notice: the build writes the site, then fails and prints the
   `git mv` to run. Run it before you commit.
   For a file outside the blog, such as one in `img/`, it prints both ways: the `mv` that puts the old case back,
   or, once every page links the new name, the `git mv`. What the build writes (`blog/`, `index.html`, `404.html`,
   `sitemap.xml`, `robots.txt`) keeps the build's names: renamed in another case, the build gives it its name back.

3. Build and look:

   ```bash
   python3 _tools/build.py
   python3 -m http.server 8765
   ```

   then open `http://localhost:8765/blog/`. The build stops, and writes nothing, on any of these: a missing
   field, a description or title too long, a link or picture that points at nothing, a link to a section a post or
   the homepage does not have, a picture without alt text, a space in a link or picture's address, a `javascript:`
   or `data:` address (however it is spelled), a `#` heading or an `<h1>`, a heading that skips a level, a quote
   in an HTML tag (`alt="…`) or a comment (`<!--`) that never closes.

4. Commit and push: `_blog/`, `blog/`, `index.html`, `404.html`, `sitemap.xml`, `robots.txt`, and any new picture
   in `img/`. (The first post changes `404.html` and `index.html` too: both get the nav. Every post changes `index.html`,
   which lists the newest three under "Writing:".)
   The build only accepts links to files git will commit, so nothing in the git-ignored `archive/` folder. A post,
   or a file in its folder, that git ignores stops the build, a draft's aside (`git check-ignore -v <file>` names the
   rule): git would not commit it, so a build from a fresh clone would drop it from the site.

5. In Google Search Console, ask Google to index the post's address.

6. A day or two later, open `_tools/out/<slug>-substack.html` in a browser, copy it into a new Substack post and
   send. It's the first three paragraphs (or everything above a `<!--more-->` line) and a link to the full post, so
   Google only ranks the copy on vineetneo.com.

## What you can write

| Write | Get |
| --- | --- |
| A blank line | a new paragraph |
| Two spaces or `\` at the end of a line | a line break |
| `## Heading` (to `####`) | a heading (the post's title is its only `#`, and its only `<h1>` in raw HTML too, so the first is `##`; go one level deeper at a time, counting any `<h2>` to `<h6>` in raw HTML) |
| `**bold**`, `*italic*`, `` `code` `` | bold, italic, code |
| `[text](https://…)`, `[text](/blog/other-post/)` | a link |
| `[text](#the-roof)`, `[text](/blog/other-post/#the-roof)` | a link to a section: `## The roof` is `#the-roof`, the heading in lower case with each run of other characters (an accent too) a hyphen, so `## Q&A: what's next?` is `#q-a-what-s-next`, and a second `## The roof` is `#the-roof-2` |
| `![what it shows](picture.jpg)` | a picture, sized from the file |
| `> quote` | a quote |
| `- item`, `1. item` | lists, one level: an item or code block indented under an item stops the build, so put sub-items in a list of their own, and code after the list |
| ```` ``` ```` on the lines around code | a code block |
| `---` | a thin rule |
| A line starting with a block tag (`<p>`, `<figure>`, `<div>`, `<table>`, `<picture>`, `<video>`…) | raw HTML, up to the next blank line |
| A line starting with `<!--` | a comment, up to its `-->`, blank lines included |
| `<!--more-->` | where the Substack teaser ends |

Anything else is shown as typed. A line starting with `<img>`, `<a>`, `<span>` or another inline tag would be too,
so the build stops on it: put the tag inside `<p>` or `<figure>`.

## Other commands

- `python3 _tools/build.py --drafts` builds `draft: true` posts too, marked noindex, to preview them. Don't
  commit that build: run the plain build again first.
- `python3 _tools/build.py --check` changes nothing and fails if the built files are out of date.
- `/usr/bin/python3 -m unittest discover -s _tools/tests` runs the tests. Use the Mac's own Python for them:
  Homebrew's `python3` may fail to load its XML parser, and then skips the feed and sitemap tests and still
  ends `OK (skipped=…)`. A skipped test checked nothing.
- `/usr/bin/python3 _tools/make_icons.py` redraws the favicons, and `/usr/bin/python3 _tools/make_share_image.py`
  the share card (below). Unlike the build, these two need Pillow, which the Mac's own `/usr/bin/python3` has.

## With no posts

The build writes `404.html`, `sitemap.xml` and `robots.txt`, removes `blog/` and leaves the homepage as it is: the
nav (`home`, `blog`) appears on every page, the homepage and the 404 page included, with the first published post.
The build owns `blog/` entirely: anything put there by hand is removed, except what the Mac and Windows leave there
themselves (`.DS_Store`, Finder's `Icon` file for a custom folder icon, on an exFAT drive a `._` file beside each
file, and Windows's `Thumbs.db` and `desktop.ini`), which git ignores. A symbolic link there, or
where it writes a file such as `sitemap.xml`, is removed too and replaced by the file: the build never writes
through a link. The same goes for `_tools/out/` and the teasers in it; what a link points at is left alone.

## The icons, the share card and the 404 page

- **Favicons.** `favicon.svg`, `favicon.ico` (16 and 32 px) and `apple-touch-icon.png` (180 px, on white) sit at the
  site's root. They are a small drone, drawn to read at 16 px: the pink body, the black arms and
  four rotors, no blades. `_tools/make_icons.py` draws all three from one set of numbers; change the drawing there
  and run it again, never edit the files. A test fails if `favicon.svg` no longer matches the script.
- **The share card.** `img/og-default.png`, 1200 x 630: the name in Verdana bold, the pink rule, "I've been flying
  drones since I was seven." and the shed photo. `_tools/make_share_image.py` draws it with the Mac's Verdana. It is
  the homepage's share picture and every blog page's, unless a post sets `image`. Its address and its alt text are
  `DEFAULT_IMAGE` and `DEFAULT_IMAGE_ALT` in `_tools/blog/config.py`; the homepage's head repeats both by hand, and
  a test checks they agree and that the card's line is still on the homepage. Change the line, change the alt text.
  The card is saved with 256 colours, about 104 KB: WhatsApp is widely reported to drop a link preview's picture
  over roughly 300 KB (not documented, seen in practice). The script won't write a card of 300,000 bytes or more,
  and a test fails if the committed one is that large.
- **The homepage's head** is written by hand, outside the build's two nav regions: the canonical address, Open
  Graph and Twitter tags, the three icon links, and the structured data (a WebSite named "Vineet Maliakal", and a
  ProfilePage whose Person says only what the page says: the name, the address, the photo, the X, LinkedIn,
  Instagram and Substack links on the page, and AMOS Aerospace). If one of those changes on
  the page (a new link, a new job), change the structured data with it; the tests check each fact is on the page.
- **404.html** is built at the root from `_tools/templates/404.html`: the name linking home, the nav once there are
  posts, "Not found." and a link to the homepage. GitHub Pages serves it for any address with nothing behind it, at
  any depth, so every link and file in it is an absolute path (`/`, `/favicon.svg`). It is marked noindex and is not
  in the sitemap.

## The homepage's pictures

`index.html` and its pictures in `img/` are hand-made, not built. A picture that only ever shows small (the second
grid row) is saved at 384 pixels wide: more than twice its 168px cell (336), and enough for 3x phones up to 430px wide,
whose 127px cell needs 382 pixels. One that opens big when clicked keeps its full size, since the enlarged view shows
every pixel.

The large photos also have a `.webp` copy beside them, served through `<picture>` with the JPEG or PNG
as the fallback. The photos' copies are made with `cwebp -q 82 -m 6 -sharp_yuv -metadata none` (`brew install webp`;
it is only for this, the build needs nothing installed), at the lowest quality that looks the same as the JPEG: 82 for
most, 84 for the concert, 88 for the grainy airframe. A photo whose copy would save little (`me-now.jpg`) has none.
Replace a picture
and its copy together: `_tools/tests/test_homepage.py` fails when a copy's pixel size differs from its fallback's, or
when it is no lighter.

## Editing the homepage by hand

- Everything under the pink rule sits inside `<main>`, so screen readers can jump to it. Put a new paragraph or
  picture inside it. The name, the nav (where the build puts it) and the pink rule sit in the `<header>` above it,
  and the `<footer>` closes the page as the blog's pages do: a second pink rule and "Say hello" (the two emails,
  WhatsApp, LinkedIn and Instagram), one kind a line, so nothing wraps on a phone. Put nothing outside those three:
  a screen reader moving by landmark would skip it.
- A link around a picture uses the class `zoom` (opens it big) or `shot`. These links drop the pink hover fill,
  and keyboard focus draws a ring around the picture instead. A new kind of picture link needs its class in the
  stylesheet's `:hover` and `:focus-visible` rules for them.
- The script tells screen readers that a `zoom` link opens a dialog. Don't add `aria-haspopup` by hand.
- The pointer is the system's own. The drone that once stood in for it went on 2026-12-15, at his word.
- The tweets are text in a `<blockquote class="tweet">`, linked to X by their date, not screenshots. Links open in
  the same tab. They end on "More on X", and "Writing" ends on "New posts by email on Substack", the blog's own
  words: each outside link stands with what it is for.

`_tools/tests/test_homepage.py` checks each of these.

## The things-I-like page

`likes/index.html` follows the homepage's rules ("minimal and no reasoning no boast", his words): one plain line per
kind of thing, names only, no reason given and nothing that boasts, and one row of three photos. The build fills its
nav and lists it in the sitemap after the homepage; while the page exists, every page's nav ends on "things I like".
The homepage leads to it twice: the nav, and the line "More things I like" under its photos.
Its photos follow the homepage's: a lighter WebP copy of the same size, the file's shape, and lazy loading.
`_tools/tests/test_likes.py` checks its head and its photos.
