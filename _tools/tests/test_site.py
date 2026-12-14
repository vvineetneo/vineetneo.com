import contextlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog import config  # noqa: E402
from blog.cli import ROOT_FILES, main  # noqa: E402
from blog.pages import ICON_LINKS  # noqa: E402
from blog.posts import BuildError  # noqa: E402
from blog.site import build, case_clashes  # noqa: E402
from test_images import jpeg, jpeg_with_gps, png  # noqa: E402

try:
    import xml.parsers.expat  # noqa: F401
    XML_ERROR = None
except ImportError as error:  # a broken Python build (Homebrew's 3.14 against an old system libexpat)
    XML_ERROR = str(error).splitlines()[0]


def parse_xml(data):
    if XML_ERROR:
        raise unittest.SkipTest("this Python cannot parse XML: " + XML_ERROR)
    return ET.fromstring(data)

HOME = """<!doctype html>
<html lang="en">
<head>
<title>Vineet Maliakal</title>
<style>body{margin:0}</style>
<!-- nav-css --><!-- /nav-css -->
</head>
<body>
<div id="page">
<h1>Vineet Maliakal</h1>
<!-- nav --><!-- /nav -->
<hr>
<p>Hello.</p>
<!-- posts --><!-- /posts -->
</div>
</body>
</html>
"""


LIKES = """<!doctype html>
<html lang="en">
<head>
<title>Things I like · Vineet Maliakal</title>
<!-- nav-css --><!-- /nav-css -->
</head>
<body>
<div id="page">
<header>
<p class="site"><a href="/">Vineet Maliakal</a></p>
<!-- nav --><!-- /nav -->
<hr>
</header>
<main><h1>Things I like</h1></main>
</div>
</body>
</html>
"""

def post(title="A post", date="2026-12-05", description="What the post is about.", extra="", body="Body text."):
    return f"---\ntitle: {title}\ndate: {date}\ndescription: {description}\n{extra}---\n\n{body}\n"


BUILT_ALWAYS = {"index.html", "404.html", "sitemap.xml", "robots.txt"}


def meta(page, key):
    """The content of <meta property|name="key">, unescaped."""
    found = re.search(r'<meta (?:property|name)="%s" content="([^"]*)">' % re.escape(key), page)
    return html.unescape(found.group(1)) if found else None


class Site(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        (self.root / "index.html").write_text(HOME, encoding="utf-8")
        (self.root / "img").mkdir()
        (self.root / "img" / "garage-board.jpg").write_bytes(png(1040, 780))
        (self.root / "img" / "og-default.png").write_bytes(png(1200, 630))
        (self.root / "img" / "kid.png").write_bytes(png(217, 150))
        (self.root / "_blog").mkdir()

    def tearDown(self):
        self.dir.cleanup()

    def write(self, slug, text):
        (self.root / "_blog" / f"{slug}.md").write_text(text, encoding="utf-8")

    def asset(self, slug, name, data):
        folder = self.root / "_blog" / slug
        folder.mkdir(exist_ok=True)
        (folder / name).write_bytes(data)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        code = main(list(args), root=self.root, out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    def problems(self):
        with self.assertRaises(BuildError) as caught:
            build(self.root)
        return "\n".join(caught.exception.problems)

    def three_posts(self):
        self.write("older", post("An older post", "2025-03-04"))
        self.write("newer", post("A newer post & more", "2026-12-05",
                                 body="One with ![a kid](kid-flying.png) in it.\n\nTwo.\n\nThree.\n\nFour."))
        self.asset("newer", "kid-flying.png", png(400, 300))
        self.write("wip", post("Work in progress", "2026-12-06", extra="draft: true\n"))


class NoPosts(Site):
    def test_only_the_404_sitemap_and_robots_change(self):
        result = build(self.root)
        self.assertEqual(set(result.files), BUILT_ALWAYS)
        self.assertEqual(set(ROOT_FILES), BUILT_ALWAYS)
        self.assertEqual(result.files["index.html"].decode(), HOME)
        self.assertEqual(result.teasers, {})

    def test_sitemap_lists_the_homepage_alone(self):
        sitemap = parse_xml(build(self.root).files["sitemap.xml"])
        locs = [e.text for e in sitemap.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertEqual(locs, ["https://vineetneo.com/"])

    def test_robots_points_at_the_sitemap(self):
        self.assertEqual(build(self.root).files["robots.txt"].decode(),
                         "User-agent: *\nAllow: /\n\nSitemap: https://vineetneo.com/sitemap.xml\n")

    def test_drafts_alone_publish_nothing(self):
        self.write("wip", post(extra="draft: true\n"))
        self.assertEqual(set(build(self.root).files), BUILT_ALWAYS)

    def test_missing_source_folder(self):
        shutil.rmtree(self.root / "_blog")
        self.assertEqual(set(build(self.root).files), BUILT_ALWAYS)

    def test_homepage_without_markers_is_an_error(self):
        (self.root / "index.html").write_text(HOME.replace("<!-- nav --><!-- /nav -->", ""), encoding="utf-8")
        self.assertIn("<!-- nav -->", self.problems())

    def test_homepage_without_the_posts_markers_is_an_error(self):
        (self.root / "index.html").write_text(HOME.replace("<!-- posts --><!-- /posts -->", ""), encoding="utf-8")
        self.assertIn("<!-- posts -->", self.problems())


    def test_404_page(self):
        page = build(self.root).files["404.html"].decode()
        self.assertIn('<meta name="robots" content="noindex">', page)
        self.assertIn("<title>Not found · Vineet Maliakal</title>", page)
        self.assertIn('<p class="site"><a href="/">Vineet Maliakal</a></p>', page)
        self.assertIn("<h1>Not found.</h1>", page)
        self.assertIn('<p><a href="/">Go to the homepage</a></p>', page)
        self.assertIn(ICON_LINKS, page)
        self.assertNotIn('id="nav"', page)
        self.assertNotIn("#nav{", page)
        self.assertNotIn("canonical", page)

    def test_404_page_uses_absolute_paths_only(self):
        """GitHub Pages serves 404.html for a missing address at any depth, so a relative path would break."""
        page = build(self.root).files["404.html"].decode()
        urls = re.findall(r'(?:href|src)="([^"]*)"', page)
        self.assertTrue(urls)
        for url in urls:
            self.assertRegex(url, r"^(/|https://)", url)


class WithPosts(Site):
    def setUp(self):
        super().setUp()
        self.three_posts()
        self.files = build(self.root).files

    def page(self, path):
        return self.files[path].decode()

    def test_outputs(self):
        self.assertEqual(set(self.files), BUILT_ALWAYS | {
            "blog/index.html", "blog/feed.xml",
            "blog/older/index.html", "blog/newer/index.html", "blog/newer/kid-flying.png"})

    def homepage_posts(self, files=None):
        home = (files or self.files)["index.html"].decode()
        return home.split("<!-- posts -->", 1)[1].split("<!-- /posts -->", 1)[0]

    def test_homepage_lists_the_newest_posts(self):
        """Under the homepage's own lines, its writing as the blog lists it: newest first, the title linked, then the
        day; a draft stays off it."""
        region = self.homepage_posts()
        self.assertIn("<p>Writing:</p>", region)
        self.assertEqual(re.findall(r'<li><a href="([^"]+)">', region), ["/blog/newer/", "/blog/older/"])
        self.assertIn('<li><a href="/blog/newer/">A newer post &amp; more</a> <span class="when">5 December 2026</span>'
                      '</li>', region)

    def test_homepage_lists_three_posts_at_most(self):
        """The blog lists them all; the homepage, the newest three."""
        for day in ("2026-01-01", "2026-02-01", "2026-03-01"):
            self.write(f"p-{day}", post(f"Post {day}", day))
        region = self.homepage_posts(build(self.root).files)
        self.assertEqual(re.findall(r'<li><a href="([^"]+)">', region),
                         ["/blog/newer/", "/blog/p-2026-03-01/", "/blog/p-2026-02-01/"])

    def test_archive_groups_by_year_newest_first(self):
        archive = self.page("blog/index.html")
        self.assertLess(archive.index("<h2>2026</h2>"), archive.index("<h2>2025</h2>"))
        self.assertLess(archive.index("A newer post"), archive.index("An older post"))
        self.assertIn('<a href="/blog/newer/">A newer post &amp; more</a> <span class="when">5 December 2026</span>',
                      archive)
        self.assertNotIn("Work in progress", archive)

    def test_post_head(self):
        page = self.page("blog/newer/index.html")
        title = re.search(r"<title>(.*?)</title>", page).group(1)
        self.assertEqual(title, "A newer post &amp; more · Vineet Maliakal")
        self.assertIn('<link rel="canonical" href="https://vineetneo.com/blog/newer/">', page)
        self.assertIn('<meta property="og:image" content="https://vineetneo.com/img/og-default.png">', page)
        self.assertIn('<meta property="og:image:width" content="1200">', page)
        self.assertIn('<meta property="og:image:height" content="630">', page)
        self.assertEqual(meta(page, "og:image:alt"), config.DEFAULT_IMAGE_ALT)
        self.assertIn('<meta property="article:published_time" content="2026-12-05T00:00:00+05:30">', page)
        self.assertNotIn("noindex", page)

    def test_json_ld(self):
        page = self.page("blog/newer/index.html")
        data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S).group(1))
        self.assertEqual(data["@type"], "BlogPosting")
        self.assertEqual(data["headline"], "A newer post & more")
        self.assertEqual(data["author"]["name"], "Vineet Maliakal")
        self.assertEqual(data["mainEntityOfPage"]["@id"], "https://vineetneo.com/blog/newer/")

    def test_post_body(self):
        page = self.page("blog/newer/index.html")
        self.assertIn('<img src="kid-flying.png" alt="a kid" width="400" height="300">', page)
        self.assertIn('<time datetime="2026-12-05">5 December 2026</time>', page)
        reply = re.search(r'<a href="([^"]+)">Reply by email</a>', page).group(1)
        self.assertEqual(reply, "mailto:" + config.AUTHOR_EMAIL + "?subject=A%20newer%20post%20%26%20more")

    def test_nav_states(self):
        home = self.page("index.html")
        self.assertIn('<strong aria-current="page">home</strong>', home)
        self.assertIn('<a href="/blog/">blog</a>', home)
        self.assertIn("#nav{", home)
        self.assertTrue(home.startswith(HOME.split("<!-- nav-css -->")[0]))
        self.assertIn('<strong aria-current="page">blog</strong>', self.page("blog/index.html"))
        post_page = self.page("blog/newer/index.html")
        self.assertIn('<a href="/">home</a>', post_page)
        self.assertIn('<a href="/blog/" aria-current="true">blog</a>', post_page)
        self.assertNotIn('aria-current="page"', post_page)

    def test_404_page_has_the_nav(self):
        page = self.page("404.html")
        self.assertIn('<a href="/">home</a>', page)
        self.assertIn('<a href="/blog/">blog</a>', page)
        self.assertNotIn('aria-current="page"', page)
        self.assertIn("#nav{", page)
        self.assertIn('<meta name="robots" content="noindex">', page)

    def test_404_page_is_not_in_the_sitemap(self):
        self.assertNotIn(b"404", self.files["sitemap.xml"])

    def test_every_built_page_has_the_icons(self):
        for path in ("404.html", "blog/index.html", "blog/newer/index.html", "blog/older/index.html"):
            with self.subTest(path=path):
                self.assertEqual(self.page(path).count(ICON_LINKS), 1)

    def test_archive_share_card(self):
        archive = self.page("blog/index.html")
        self.assertEqual(meta(archive, "og:image"), "https://vineetneo.com/img/og-default.png")
        self.assertEqual(meta(archive, "og:image:width"), "1200")
        self.assertEqual(meta(archive, "og:image:height"), "630")
        self.assertEqual(meta(archive, "og:image:alt"), config.DEFAULT_IMAGE_ALT)
        self.assertEqual(meta(archive, "twitter:card"), "summary_large_image")

    def test_feed(self):
        feed = parse_xml(self.files["blog/feed.xml"])
        items = feed.findall("./channel/item")
        self.assertEqual([i.find("link").text for i in items],
                         ["https://vineetneo.com/blog/newer/", "https://vineetneo.com/blog/older/"])
        content = items[0].find("{http://purl.org/rss/1.0/modules/content/}encoded").text
        self.assertIn('src="https://vineetneo.com/blog/newer/kid-flying.png"', content)
        self.assertEqual(items[0].find("pubDate").text, "Sat, 05 Dec 2026 00:00:00 +0530")

    def test_sitemap(self):
        sitemap = parse_xml(self.files["sitemap.xml"])
        locs = [e.text for e in sitemap.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertEqual(locs, ["https://vineetneo.com/", "https://vineetneo.com/blog/",
                                "https://vineetneo.com/blog/newer/", "https://vineetneo.com/blog/older/"])

    def test_asset_bytes_are_copied(self):
        self.assertEqual(self.files["blog/newer/kid-flying.png"], png(400, 300))

    def test_build_is_deterministic(self):
        self.assertEqual(build(self.root).files, self.files)


class Likes(Site):
    """The things-I-like page, likes/index.html, is written by hand as the homepage is: the build fills its nav, and
    once it is there every page's nav and the sitemap name it."""

    LINK = '<a href="/likes/">things I like</a>'

    def add_likes(self, page=LIKES):
        (self.root / "likes").mkdir()
        (self.root / "likes" / "index.html").write_text(page, encoding="utf-8")

    def test_every_page_links_to_it_last(self):
        self.add_likes()
        self.three_posts()
        files = build(self.root).files
        for path in ("index.html", "blog/index.html", "blog/newer/index.html", "404.html"):
            page = files[path].decode()
            self.assertIn(self.LINK, page, path)
            nav = page[page.index('<nav id="nav"'):page.index("</nav>")]
            self.assertLess(nav.index(">home<"), nav.index(">blog<"), path)
            self.assertLess(nav.index(">blog<"), nav.index(">things I like<"), path)
        likes = files["likes/index.html"].decode()
        self.assertIn('<strong aria-current="page">things I like</strong>', likes)
        self.assertIn('<a href="/">home</a>', likes)
        self.assertIn('<a href="/blog/">blog</a>', likes)
        self.assertIn("#nav{", likes)

    def test_without_posts_the_nav_is_home_and_it(self):
        self.add_likes()
        files = build(self.root).files
        home = files["index.html"].decode()
        self.assertIn('<strong aria-current="page">home</strong>', home)
        self.assertIn(self.LINK, home)
        self.assertNotIn("/blog/", home)
        self.assertIn(self.LINK, files["404.html"].decode())
        self.assertNotIn("/blog/", files["likes/index.html"].decode())

    def test_it_is_in_the_sitemap_after_the_homepage(self):
        self.add_likes()
        self.three_posts()
        sitemap = parse_xml(build(self.root).files["sitemap.xml"])
        locs = [e.text for e in sitemap.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertEqual(locs[:2], ["https://vineetneo.com/", "https://vineetneo.com/likes/"])

    def test_without_its_markers_it_is_an_error_named_for_it(self):
        self.add_likes(LIKES.replace("<!-- nav --><!-- /nav -->", ""))
        self.assertIn("likes/index.html needs exactly one <!-- nav -->", self.problems())

    def test_the_cli_writes_its_nav_and_then_has_nothing_to_do(self):
        self.add_likes()
        self.assertEqual(self.run_cli()[0], 0)
        written = (self.root / "likes" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<strong aria-current="page">things I like</strong>', written)
        self.assertIn("Up to date", self.run_cli("--check")[1])

class Drafts(Site):
    def test_drafts_are_built_on_request_and_kept_out_of_search(self):
        self.three_posts()
        files = build(self.root, drafts=True).files
        page = files["blog/wip/index.html"].decode()
        self.assertIn('<meta name="robots" content="noindex">', page)
        self.assertIn("Work in progress</a> <span class=\"when\">6 December 2026 (draft)</span>",
                      files["blog/index.html"].decode())
        self.assertNotIn(b"/blog/wip/", files["sitemap.xml"])
        self.assertNotIn(b"/blog/wip/", files["blog/feed.xml"])


class Links(Site):
    def test_broken_relative_link(self):
        self.write("a", post(body="Text.\n\nSee [this](/blog/missing/)."))
        self.assertIn("a.md: line 9: the link /blog/missing/ points at nothing", self.problems())

    def test_good_internal_links(self):
        self.write("a", post(body="[b](/blog/b/) [b2](../b/) [home](/) [kid](/img/kid.png) [x](https://x.com) "
                                  "[top](#top) [mail](mailto:someone@example.com)"))
        self.write("b", post())
        build(self.root)

    def test_link_to_a_draft_is_broken(self):
        self.write("a", post(body="[b](/blog/b/)"))
        self.write("b", post(extra="draft: true\n"))
        self.assertIn("/blog/b/", self.problems())

    def test_stale_blog_folder_on_disk_does_not_count(self):
        (self.root / "blog" / "gone").mkdir(parents=True)
        (self.root / "blog" / "gone" / "index.html").write_text("old")
        self.write("a", post(body="[gone](/blog/gone/)"))
        self.assertIn("/blog/gone/", self.problems())

    def test_hidden_folders_do_not_count(self):
        self.write("a", post(body="[tools](/_tools/build.py)"))
        (self.root / "_tools").mkdir()
        (self.root / "_tools" / "build.py").write_text("x")
        self.assertIn("/_tools/build.py", self.problems())

    def test_broken_image(self):
        self.write("a", post(body="![a cat](cat.jpg)"))
        self.assertIn("the image cat.jpg", self.problems())

    def test_broken_raw_html_image(self):
        self.write("a", post(body='<figure><img src="/img/nope.jpg" alt="x"></figure>'))
        self.assertIn("/img/nope.jpg", self.problems())

    def test_share_image(self):
        self.write("a", post(extra="image: cover.png\n"))
        self.asset("a", "cover.png", png(1200, 630))
        page = build(self.root).files["blog/a/index.html"].decode()
        self.assertIn('content="https://vineetneo.com/blog/a/cover.png"', page)
        self.assertIn('<meta property="og:image:height" content="630">', page)

    def test_a_share_image_too_large_for_whatsapp_stops_the_build(self):
        self.write("a", post(extra="image: IMG_4520.JPG\n"))
        self.asset("a", "IMG_4520.JPG", jpeg(4032, 3024) + b"\x00" * (300_000 - len(jpeg(4032, 3024))))
        self.assertEqual(self.problems(), "a.md: image: IMG_4520.JPG is 300,000 bytes; WhatsApp drops a link "
                                          "preview's picture over about 300 KB: save it smaller, about 1200 pixels "
                                          "wide (in Preview, Tools > Adjust Size, then File > Export, Format JPEG)")
        self.asset("a", "IMG_4520.JPG", jpeg(1200, 900) + b"\x00" * (299_999 - len(jpeg(1200, 900))))
        self.assertIn("blog/a/IMG_4520.JPG", build(self.root).files)

    def test_a_share_image_only_safari_shows_stops_the_build(self):
        self.write("a", post(extra="image: IMG_4514.HEIC\n"))
        self.asset("a", "IMG_4514.HEIC", PictureFormats.HEIC)
        self.assertIn("a.md: image: IMG_4514.HEIC is an HEIC file, which only Safari shows", self.problems())

    def test_missing_share_image(self):
        self.write("a", post(extra="image: cover.png\n"))
        self.assertIn("image: cover.png", self.problems())

    def test_asset_named_index(self):
        self.write("a", post())
        self.asset("a", "index.html", b"x")
        self.assertIn("index.html", self.problems())


class Teasers(Site):
    def test_first_three_paragraphs(self):
        self.write("a", post(body="## Start\n\nOne [link](/blog/a/).\n\nTwo.\n\nThree.\n\nFour."))
        teaser = build(self.root).teasers["a-substack.html"].decode()
        self.assertIn("<p>Three.</p>", teaser)
        self.assertNotIn("Four", teaser)
        self.assertIn('href="https://vineetneo.com/blog/a/"', teaser)
        self.assertIn('<a href="https://vineetneo.com/blog/a/">Read the rest on vineetneo.com</a>', teaser)

    def test_more_marker(self):
        self.write("a", post(body="One.\n\n<!--more-->\n\nTwo."))
        teaser = build(self.root).teasers["a-substack.html"].decode()
        self.assertIn("<p>One.</p>", teaser)
        self.assertNotIn("Two.", teaser)

    def test_a_photo_fits_the_column(self):
        """A phone photo is 3024 pixels wide: shown at that size, it ran the teaser sideways past the window (measured
        in Chrome at 1280px, the page was 4368px wide), so copying everything under the box meant a long sideways
        drag. The picture keeps its file; only the page shows it at the column's width."""
        self.write("a", post(body="One.\n\n![A shed](shed.png)\n\nTwo."))
        self.asset("a", "shed.png", png(3024, 4032))
        teaser = build(self.root).teasers["a-substack.html"].decode()
        style = re.search(r"<style>(.*?)</style>", teaser, re.S).group(1)
        self.assertIn("img{max-width:100%;height:auto}", style)


class Cli(Site):
    def test_build_then_check(self):
        self.three_posts()
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("Built 2 posts", out)
        self.assertTrue((self.root / "blog" / "newer" / "index.html").is_file())
        self.assertIn('id="nav"', (self.root / "404.html").read_text(encoding="utf-8"))
        self.assertTrue((self.root / "_tools" / "out" / "newer-substack.html").is_file())
        self.assertEqual(self.run_cli("--check")[0], 0)

    def test_check_finds_stale_files(self):
        self.three_posts()
        self.run_cli()
        (self.root / "blog" / "index.html").write_text("edited by hand")
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 1)
        self.assertIn("would write blog/index.html", err)
        self.assertEqual((self.root / "blog" / "index.html").read_text(), "edited by hand")

    def test_check_before_any_build(self):
        self.three_posts()
        self.assertEqual(self.run_cli("--check")[0], 1)

    def test_removed_post_is_removed(self):
        self.three_posts()
        self.run_cli()
        (self.root / "_blog" / "older.md").unlink()
        self.run_cli()
        self.assertFalse((self.root / "blog" / "older").exists())
        self.assertTrue((self.root / "blog" / "newer" / "index.html").is_file())

    def test_no_posts_removes_the_blog_and_the_nav(self):
        self.three_posts()
        self.run_cli()
        for name in ("older.md", "newer.md", "wip.md"):
            (self.root / "_blog" / name).unlink()
        shutil.rmtree(self.root / "_blog" / "newer")
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertFalse((self.root / "blog").exists())
        self.assertEqual((self.root / "index.html").read_text(encoding="utf-8"), HOME)
        self.assertNotIn('id="nav"', (self.root / "404.html").read_text(encoding="utf-8"))
        self.assertEqual(list((self.root / "_tools" / "out").glob("*")), [])

    def test_errors_write_nothing(self):
        self.write("a", post(body="# Not allowed"))
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("nothing was written", err)
        self.assertIn("a.md: line 7", err)
        self.assertFalse((self.root / "sitemap.xml").exists())

    def test_drafts_build_warns(self):
        self.three_posts()
        code, out, _ = self.run_cli("--drafts")
        self.assertEqual(code, 0)
        self.assertIn("do not commit", out)


class Escaping(Site):
    def test_title_and_description_are_escaped_everywhere(self):
        self.write("a", post(title='Tags like <b> & "quotes"', description='Less < more & "so on".'))
        files = build(self.root).files
        page = files["blog/a/index.html"].decode()
        self.assertIn('<title>Tags like &lt;b&gt; &amp; "quotes" · Vineet Maliakal</title>', page)
        self.assertIn('<meta name="description" content="Less &lt; more &amp; &quot;so on&quot;.">', page)
        self.assertIn('<h1>Tags like &lt;b&gt; &amp; "quotes"</h1>', page)
        parse_xml(files["blog/feed.xml"])
        data = json.loads(re.search(r'ld\+json">(.*?)</script>', page, re.S).group(1))
        self.assertEqual(data["headline"], 'Tags like <b> & "quotes"')

    def test_script_close_in_json_ld(self):
        self.write("a", post(title="x</script><script>alert(1)"))
        page = build(self.root).files["blog/a/index.html"].decode()
        self.assertEqual(page.count("</script>"), 1)



class ReviewFixes(Site):
    def test_og_title_with_double_quotes(self):
        self.write("a", post(title='The "quiet" kings'))
        page = build(self.root).files["blog/a/index.html"].decode()
        self.assertIn('<meta property="og:title" content="The &quot;quiet&quot; kings">', page)

    def test_json_ld_escapes_every_angle_bracket(self):
        self.write("a", post(title="Why <!--<script> breaks a page & more"))
        page = build(self.root).files["blog/a/index.html"].decode()
        script = re.search(r'ld\+json">(.*?)</script>', page, re.S).group(1)
        self.assertNotIn("<", script)
        self.assertEqual(json.loads(script)["headline"], "Why <!--<script> breaks a page & more")
        self.assertEqual(page.count("</script>"), 1)

    def test_feed_leaves_code_and_prose_alone(self):
        self.write("a", post(body='Use `<a href="about">` here and write src="x.png" in prose.\n\n'
                                  '```html\n<img src="pic.png">\n```\n\n'
                                  '<figure><img src="/img/kid.png" alt="k" srcset="/img/kid.png 1x, /img/kid.png 2x">'
                                  '</figure>'))
        feed = build(self.root).files["blog/feed.xml"].decode()
        self.assertIn('&lt;a href="about"&gt;', feed)
        self.assertIn('src="x.png" in prose', feed)
        self.assertIn('&lt;img src="pic.png"&gt;', feed)
        self.assertIn('<img src="https://vineetneo.com/img/kid.png"', feed)
        self.assertIn('srcset="https://vineetneo.com/img/kid.png 1x, https://vineetneo.com/img/kid.png 2x"', feed)

    def test_picture_from_another_post_is_sized_from_its_source(self):
        self.write("first", post())
        self.asset("first", "chart.png", png(800, 600))
        self.write("second", post(body="![the chart](/blog/first/chart.png) and ![again](../first/chart.png)"))
        files = build(self.root).files
        page = files["blog/second/index.html"].decode()
        self.assertEqual(page.count('width="800" height="600"'), 2)

    def test_names_github_pages_will_not_publish(self):
        for name in ("_DSC0042.JPG", "#draft.png", "~draft.png"):  # copy.png~ is an editor's backup: skipped
            with self.subTest(name=name):
                self.write("a", post())
                shutil.rmtree(self.root / "_blog" / "a", ignore_errors=True)
                self.asset("a", name, png(10, 10))
                self.assertIn("rename it", self.problems())

    def test_hidden_subfolder_in_a_post_folder(self):
        self.write("a", post())
        folder = self.root / "_blog" / "a" / "_raw"
        folder.mkdir(parents=True)
        (folder / "x.png").write_bytes(png(10, 10))
        self.assertIn("rename it", self.problems())

    def test_wrong_case_paths_fail(self):
        self.write("a", post(body="![the shed](/img/Garage-Board.JPG)"))
        self.assertIn("/img/Garage-Board.JPG", self.problems())
        self.write("a", post(body="[x](/IMG/kid.png)"))
        self.assertIn("/IMG/kid.png", self.problems())
        self.write("a", post(extra="image: /img/KID.png\n"))
        self.assertIn("/img/KID.png", self.problems())

    def git(self, *args):
        import subprocess
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def test_git_ignored_files_do_not_count(self):
        self.git("init", "-q")
        (self.root / ".gitignore").write_text("/archive/\n")
        (self.root / "archive").mkdir()
        (self.root / "archive" / "old.png").write_bytes(png(10, 10))
        self.write("a", post(body="![old](/archive/old.png)"))
        self.assertIn("/archive/old.png", self.problems())

    def test_untracked_files_count_in_a_git_repository(self):
        self.git("init", "-q")
        self.write("a", post(body="![kid](/img/kid.png)"))
        build(self.root)

    def test_finder_files_in_blog_are_left_alone(self):
        self.three_posts()
        self.run_cli()
        (self.root / "blog" / ".DS_Store").write_bytes(b"x")
        (self.root / "blog" / "newer" / ".DS_Store").write_bytes(b"x")
        self.assertEqual(self.run_cli("--check")[0], 0)
        self.run_cli()
        self.assertTrue((self.root / "blog" / ".DS_Store").exists())

    def test_folder_left_with_only_finder_files_is_removed(self):
        self.three_posts()
        self.run_cli()
        (self.root / "blog" / "older" / ".DS_Store").write_bytes(b"x")
        (self.root / "_blog" / "older.md").unlink()
        self.run_cli()
        self.assertFalse((self.root / "blog" / "older").exists())

    def test_case_only_rename_of_a_picture_keeps_it(self):
        self.write("jars", post(body="![four jars](Jars.PNG)"))
        self.asset("jars", "Jars.PNG", png(40, 30))
        self.run_cli()
        (self.root / "_blog" / "jars" / "Jars.PNG").rename(self.root / "_blog" / "jars" / "jars.png")
        self.write("jars", post(body="![four jars](jars.png)"))
        code, out, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(p.name for p in (self.root / "blog" / "jars").iterdir()), ["index.html", "jars.png"])
        self.assertEqual(self.run_cli("--check")[0], 0)


NFC_NAME = "caf\u00e9.png"  # as typed, and as git on a Mac commits it
NFD_NAME = "cafe\u0301.png"  # as Finder and other Mac apps often save it


class FileNames(Site):
    """Accented names: a Mac's disk often keeps them decomposed, git commits them composed, and the live site
    matches a path byte for byte."""

    def decomposed(self, folder, data):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / NFD_NAME).write_bytes(data)
        if NFD_NAME not in os.listdir(folder):
            self.skipTest("this disk composes names itself")

    def test_decomposed_picture_with_a_typed_link(self):
        self.write("chai", post(body=f"![A cup]({NFC_NAME})"))
        self.decomposed(self.root / "_blog" / "chai", png(40, 30))
        files = build(self.root).files
        self.assertIn(f"blog/chai/{NFC_NAME}", files)
        self.assertIn(f'<img src="{NFC_NAME}" alt="A cup" width="40" height="30">'.encode(),
                      files["blog/chai/index.html"])

    def test_decomposed_link_is_written_composed(self):
        self.write("chai", post(body=f"![A cup]({NFD_NAME})"))
        self.decomposed(self.root / "_blog" / "chai", png(40, 30))
        page = build(self.root).files["blog/chai/index.html"]
        self.assertIn(f'src="{NFC_NAME}"'.encode(), page)
        self.assertNotIn(NFD_NAME.encode(), page)

    def test_decomposed_site_picture(self):
        self.write("chai", post(body=f"![A cup](/img/{NFC_NAME})"))
        self.decomposed(self.root / "img", png(40, 30))
        self.assertIn(b'width="40" height="30"', build(self.root).files["blog/chai/index.html"])

    def test_a_decomposed_output_on_disk_is_up_to_date(self):
        self.write("chai", post(body=f"![A cup]({NFC_NAME})"))
        self.decomposed(self.root / "_blog" / "chai", png(40, 30))
        self.assertEqual(self.run_cli()[0], 0)
        out = self.root / "blog" / "chai"
        (out / NFC_NAME).unlink()
        self.decomposed(out, png(40, 30))
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 0, err)
        code, text, _ = self.run_cli()
        self.assertIn("0 files written, 0 removed", text)

    def test_a_post_saved_as_md_in_capitals_is_not_unpublished(self):
        self.three_posts()
        self.assertEqual(self.run_cli()[0], 0)
        (self.root / "_blog" / "older.md").rename(self.root / "_blog" / "older.MD")
        for args in ((), ("--check",)):
            code, _, err = self.run_cli(*args)
            self.assertEqual(code, 1)
            self.assertIn("_blog/older.MD: name it older.md", err)
        self.assertTrue((self.root / "blog" / "older" / "index.html").is_file())
        self.assertIn(b"/blog/older/", (self.root / "sitemap.xml").read_bytes())


class OutputNames(Site):
    """Two outputs whose names differ only in case are one file on a Mac and two on the live site."""

    def test_a_post_file_named_index_html_in_any_case(self):
        for name in ("index.html", "Index.html", "INDEX.HTML"):
            with self.subTest(name=name):
                self.write("exhibit", post(body=f"[the table]({name})"))
                shutil.rmtree(self.root / "_blog" / "exhibit", ignore_errors=True)
                self.asset("exhibit", name, b"<!doctype html><p>exhibit</p>")
                self.assertIn(f"_blog/exhibit/{name}: that name is the post's own page", self.problems())

    def test_a_folder_named_index_html_in_any_case(self):
        for name in ("index.html", "Index.html"):
            with self.subTest(name=name):
                self.write("exhibit", post(body=f"![a table]({name}/x.png)"))
                shutil.rmtree(self.root / "_blog" / "exhibit", ignore_errors=True)
                (self.root / "_blog" / "exhibit" / name).mkdir(parents=True)
                (self.root / "_blog" / "exhibit" / name / "x.png").write_bytes(png(10, 10))
                (self.root / "_blog" / "exhibit" / name / "y.png").write_bytes(png(10, 10))
                found = self.problems()
                self.assertEqual(found.count("that name is the post's own page"), 1, found)
                self.assertIn(f"_blog/exhibit/{name}: that name is the post's own page", found)
                code, _, err = self.run_cli()
                self.assertEqual(code, 1, err)
                self.assertFalse((self.root / "blog").exists())

    def test_the_build_writes_nothing_and_check_fails_for_it(self):
        self.write("exhibit", post(body="[the table](Index.html)"))
        self.asset("exhibit", "Index.html", b"<!doctype html><p>exhibit</p>")
        self.assertEqual(self.run_cli()[0], 1)
        self.assertFalse((self.root / "blog").exists())
        self.assertEqual(self.run_cli("--check")[0], 1)

    def test_names_that_differ_only_in_case(self):
        self.assertEqual(case_clashes(["blog/a/x.png", "blog/a/X.png", "blog/b/x.png", "blog/a/sub/Y.png",
                                       "blog/a/Sub/y.png"]),
                         [["blog/a/Sub/y.png", "blog/a/sub/Y.png"], ["blog/a/X.png", "blog/a/x.png"]])
        self.assertEqual(case_clashes(["blog/a/x.png", "blog/b/x.png"]), [])


class SymbolicLinks(Site):
    """git commits a link, not the file it points at, so the build never follows one: it refuses a linked source
    and removes a link where it writes."""

    def outside(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def built(self):
        self.three_posts()
        self.assertEqual(self.run_cli()[0], 0)
        return self.root / "blog"

    def test_an_output_that_is_a_link_is_replaced_never_written_through(self):
        notes = self.outside() / "notes.txt"
        notes.write_text("my own notes")
        feed = self.built() / "feed.xml"
        feed.unlink()
        feed.symlink_to(notes)
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 1)
        self.assertIn("would remove the link blog/feed.xml", err)
        self.assertEqual(self.run_cli()[0], 0)
        self.assertEqual(notes.read_text(), "my own notes")
        self.assertFalse(feed.is_symlink())
        self.assertIn(b"<rss", feed.read_bytes())
        self.assertEqual(self.run_cli("--check")[0], 0)

    def test_a_link_to_a_copy_of_the_right_bytes_still_fails_the_check(self):
        feed = self.built() / "feed.xml"
        copy = self.outside() / "feed.xml"
        copy.write_bytes(feed.read_bytes())
        feed.unlink()
        feed.symlink_to(copy)
        self.assertEqual(self.run_cli("--check")[0], 1)
        self.assertEqual(self.run_cli()[0], 0)
        self.assertFalse(feed.is_symlink())

    def test_a_linked_folder_in_blog_is_removed_and_what_it_points_at_kept(self):
        outside = self.outside()
        (outside / ".DS_Store").write_bytes(b"x")
        blog = self.built()
        (blog / "extra").symlink_to(outside)
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 1)
        self.assertIn("would remove the link blog/extra", err)
        code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.lexists(blog / "extra"))
        self.assertTrue((outside / ".DS_Store").exists())

    def test_a_linked_post_folder_is_written_as_a_folder(self):
        outside = self.outside()
        blog = self.built()
        shutil.rmtree(blog / "older")
        (blog / "older").symlink_to(outside)
        self.assertEqual(self.run_cli("--check")[0], 1)
        self.assertEqual(self.run_cli()[0], 0)
        self.assertFalse((blog / "older").is_symlink())
        self.assertTrue((blog / "older" / "index.html").is_file())
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(self.run_cli("--check")[0], 0)

    def test_blog_itself_a_link(self):
        outside = self.outside()
        blog = self.built()
        shutil.copytree(blog, outside / "blog")
        shutil.rmtree(blog)
        blog.symlink_to(outside / "blog")
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 1)
        self.assertIn("would remove the link blog\n", err)
        self.assertEqual(self.run_cli()[0], 0)
        self.assertFalse(blog.is_symlink())
        self.assertTrue((blog / "index.html").is_file())
        self.assertTrue((outside / "blog" / "index.html").is_file())

    def test_a_built_file_at_the_root_that_is_a_link(self):
        notes = self.outside() / "notes.txt"
        notes.write_text("my own notes")
        self.built()
        sitemap = self.root / "sitemap.xml"
        sitemap.unlink()
        sitemap.symlink_to(notes)
        self.assertEqual(self.run_cli("--check")[0], 1)
        self.assertEqual(self.run_cli()[0], 0)
        self.assertEqual(notes.read_text(), "my own notes")
        self.assertFalse(sitemap.is_symlink())

    def test_a_site_picture_that_is_a_link_is_refused(self):
        outside = self.outside()
        (outside / "holiday.jpg").write_bytes(png(48, 60))
        (self.root / "img" / "holiday.jpg").symlink_to(outside / "holiday.jpg")
        self.write("hol", post(body="![Beach](/img/holiday.jpg)", extra="image: /img/holiday.jpg\n"))
        found = self.problems()
        self.assertIn("hol.md: line 8: the image /img/holiday.jpg is a symbolic link", found)
        self.assertIn("hol.md: image: /img/holiday.jpg is a symbolic link", found)

    def test_a_link_to_a_picture_in_the_repository_is_refused_too(self):
        (self.root / "img" / "alias.png").symlink_to("kid.png")
        self.write("a", post(body="![k](/img/alias.png)"))
        self.assertIn("the image /img/alias.png is a symbolic link", self.problems())

    def test_a_picture_in_a_linked_folder_is_refused(self):
        outside = self.outside()
        (outside / "a.png").write_bytes(png(10, 10))
        (self.root / "img" / "trip").symlink_to(outside)
        self.write("a", post(body="[a picture](/img/trip/a.png)"))
        self.assertIn("the link /img/trip/a.png is a symbolic link", self.problems())

    def test_a_linked_site_picture_is_refused_in_a_git_repository(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True, capture_output=True)
        outside = self.outside()
        (outside / "holiday.jpg").write_bytes(png(48, 60))
        (self.root / "img" / "holiday.jpg").symlink_to(outside / "holiday.jpg")
        self.write("hol", post(body="![Beach](/img/holiday.jpg)"))
        self.assertIn("is a symbolic link", self.problems())


class WhatGitCommits(Site):
    """The live site is what git commits, in git's spelling, so the build checks a post's files against git."""

    def setUp(self):
        super().setUp()
        self.git("init", "-q")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
                               "-c", "commit.gpgsign=false", *args],
                              cwd=self.root, check=True, capture_output=True, text=True).stdout

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "A commit")

    def tracked(self):
        return set(self.git("ls-files", "-z").split("\0")) - {""}

    def case_insensitive(self):
        if not (self.root / "IMG" / "KID.PNG").exists():
            self.skipTest("this disk is case-sensitive")

    def run_printed(self, err):
        """Run the git commands the build printed, as the writer would paste them."""
        commands = [line.strip() for line in err.splitlines() if line.strip().startswith("git mv")]
        self.assertTrue(commands, err)
        for command in commands:
            subprocess.run(command, shell=True, cwd=self.root, check=True, capture_output=True)

    def test_a_post_file_git_ignores_is_refused(self):
        (self.root / ".git" / "info" / "exclude").write_text("*.zip\n")
        self.write("kit-post", post(body="[Download the kit](kit.zip)"))
        self.asset("kit-post", "kit.zip", b"PK")
        found = self.problems()
        self.assertIn("_blog/kit-post/kit.zip: git ignores this file", found)
        self.assertIn("git check-ignore -v _blog/kit-post/kit.zip", found)

    def test_an_ignored_file_git_already_tracks_is_fine(self):
        self.write("kit-post", post(body="[Download the kit](kit.zip)"))
        self.asset("kit-post", "kit.zip", b"PK")
        self.commit()
        (self.root / ".git" / "info" / "exclude").write_text("*.zip\n")
        build(self.root)

    def test_an_ignored_file_in_a_draft_does_not_stop_a_preview(self):
        (self.root / ".git" / "info" / "exclude").write_text("*.zip\n")
        self.write("wip", post(body="[Download the kit](kit.zip)", extra="draft: true\n"))
        self.asset("wip", "kit.zip", b"PK")
        build(self.root)
        self.assertIn("blog/wip/kit.zip", build(self.root, drafts=True).files)

    def test_a_decomposed_name_git_commits_composed_is_fine(self):
        self.write("chai", post(body=f"![A cup]({NFC_NAME})"))
        folder = self.root / "_blog" / "chai"
        folder.mkdir()
        (folder / NFD_NAME).write_bytes(png(40, 30))
        self.assertIn(f"blog/chai/{NFC_NAME}", build(self.root).files)

    def test_a_narrow_space_in_a_name_git_has_is_named(self):
        (self.root / "img" / "Shot 10.30\u202fPM.png").write_bytes(png(40, 30))
        self.write("shed", post(body="![The shed](/img/shot%2010.30%20pm.png)"))
        self.assertIn("/img/Shot 10.30\u202fPM.png is there, but one of the spaces is a narrow no-break space",
                      self.problems())

    def test_a_case_only_rename_with_git_mv(self):
        self.case_insensitive()
        self.write("jars", post(body="![four jars](Jars.png)"))
        self.asset("jars", "Jars.png", png(40, 30))
        self.assertEqual(self.run_cli()[0], 0)
        self.commit()
        self.git("mv", "_blog/jars/Jars.png", "_blog/jars/jars.png")
        self.write("jars", post(body="![four jars](jars.png)"))
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("git mv -- blog/jars/Jars.png blog/jars/jars.png", err)
        self.assertNotIn("_blog/jars/Jars.png", err)
        self.assertIn(b'src="jars.png"', (self.root / "blog" / "jars" / "index.html").read_bytes())
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 1)
        self.run_printed(err)
        self.assertEqual(self.run_cli("--check")[0], 0)
        self.commit()
        self.assertLessEqual({"_blog/jars/jars.png", "blog/jars/jars.png"}, self.tracked())
        self.assertFalse({"_blog/jars/Jars.png", "blog/jars/Jars.png"} & self.tracked())

    def test_a_case_only_rename_in_finder(self):
        self.case_insensitive()
        self.write("jars", post(body="![four jars](Jars.png)"))
        self.asset("jars", "Jars.png", png(40, 30))
        self.assertEqual(self.run_cli()[0], 0)
        self.commit()
        (self.root / "_blog" / "jars" / "Jars.png").rename(self.root / "_blog" / "jars" / "jars.png")
        self.write("jars", post(body="![four jars](jars.png)"))
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("git mv -- _blog/jars/Jars.png _blog/jars/jars.png", err)
        self.assertIn("git mv -- blog/jars/Jars.png blog/jars/jars.png", err)
        self.run_printed(err)
        self.assertEqual(self.run_cli("--check")[0], 0)
        self.commit()
        self.assertLessEqual({"_blog/jars/jars.png", "blog/jars/jars.png"}, self.tracked())
        self.assertFalse({"_blog/jars/Jars.png", "blog/jars/Jars.png"} & self.tracked())

    def test_a_case_only_rename_in_img_is_named_when_a_link_fails(self):
        self.case_insensitive()
        self.commit()
        (self.root / "img" / "kid.png").rename(self.root / "img" / "Kid.png")
        self.write("a", post(body="![a kid](/img/Kid.png)"))
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("/img/Kid.png points at nothing", err)
        self.assertIn("git mv -- img/kid.png img/Kid.png", err)

    def run_moves_back(self, err):
        """Run the mv commands the build printed, as the writer would paste them."""
        commands = [line.strip() for line in err.splitlines() if line.strip().startswith("mv ")]
        self.assertTrue(commands, err)
        for command in commands:
            subprocess.run(command, shell=True, cwd=self.root, check=True, capture_output=True)
        return commands

    def test_a_post_saved_as_md_in_capitals_is_not_told_to_git_mv(self):
        self.case_insensitive()
        self.write("x-post", post())
        self.assertEqual(self.run_cli()[0], 0)
        self.commit()
        (self.root / "_blog" / "x-post.md").rename(self.root / "_blog" / "x-post.MD")
        for args in ((), ("--check",)):
            code, _, err = self.run_cli(*args)
            self.assertEqual(code, 1)
            self.assertIn("_blog/x-post.MD: name it x-post.md", err)
            self.assertNotIn("git mv", err)

    def test_a_site_picture_renamed_in_case_on_disk_is_renamed_back_first(self):
        self.case_insensitive()
        self.commit()
        (self.root / "img" / "kid.png").rename(self.root / "img" / "Kid.png")
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("mv -- img/Kid.png img/kid.png", err)
        self.assertIn("git mv -- img/kid.png img/Kid.png", err)
        self.assertLess(err.index("mv -- img/Kid.png"), err.index("git mv"))
        self.run_moves_back(err)
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 0, err)
        self.assertIn("kid.png", os.listdir(self.root / "img"))
        self.assertIn("img/kid.png", self.tracked())

    def test_a_folder_renamed_in_case_is_renamed_back_once(self):
        self.case_insensitive()
        self.commit()
        (self.root / "img").rename(self.root / "IMG")
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertEqual(self.run_moves_back(err), ["mv -- IMG img"])
        self.assertEqual(self.run_cli("--check")[0], 0)
        self.assertIn("img", os.listdir(self.root))

    def test_a_built_file_renamed_by_hand_is_rebuilt_not_git_moved(self):
        self.case_insensitive()
        self.write("jars", post(body="![four jars](Jars.png)"))
        self.asset("jars", "Jars.png", png(40, 30))
        self.assertEqual(self.run_cli()[0], 0)
        self.commit()
        (self.root / "blog" / "jars" / "Jars.png").rename(self.root / "blog" / "jars" / "jars.png")
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 1)
        self.assertIn("would write blog/jars/Jars.png", err)
        self.assertNotIn("git mv", err)
        code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.run_cli("--check")[0], 0)

    def test_a_built_file_renamed_in_case_is_given_its_name_back(self):
        """The build writes index.html, 404.html, sitemap.xml, robots.txt and blog/ under fixed names. A Mac's disk
        keeps a name's case when a file is written over it, so the build renames the file itself; it never offers
        to keep the new case, which would move the homepage off / on the case-sensitive live site."""
        self.case_insensitive()
        self.write("x-post", post())
        self.assertEqual(self.run_cli()[0], 0)
        self.commit()
        (self.root / "index.html").rename(self.root / "Index.html")
        (self.root / "404.html").rename(self.root / "404.HTML")
        (self.root / "blog").rename(self.root / "Blog")
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 1)
        self.assertIn("would write index.html", err)
        self.assertNotIn("git mv", err)
        code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertNotIn("mv --", err)
        self.assertLessEqual({"index.html", "404.html", "blog"}, set(os.listdir(self.root)))
        self.assertEqual(self.run_cli("--check")[0], 0)

    def test_a_built_file_git_has_in_another_case_is_git_moved_to_the_builds_name(self):
        self.case_insensitive()
        self.write("x-post", post())
        self.assertEqual(self.run_cli()[0], 0)
        self.commit()
        self.git("mv", "index.html", "Index.html")
        self.commit()
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("git mv -- Index.html index.html", err)
        self.assertNotIn("git mv -- index.html Index.html", err)
        self.run_printed(err)
        self.assertEqual(self.run_cli("--check")[0], 0)
        self.commit()
        self.assertIn("index.html", self.tracked())

    def test_a_stopped_build_never_offers_a_built_name_in_another_case(self):
        self.case_insensitive()
        self.commit()
        (self.root / "index.html").rename(self.root / "Index.html")
        self.write("x-post", post(body="[x](/nowhere/)"))
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertNotIn("Index.html", err)

    def test_names_with_spaces_and_quotes_are_quoted_for_the_shell(self):
        self.case_insensitive()
        self.asset("jars", "Four jar's.png", png(40, 30))
        self.write("jars", post(body="![four jars](Four%20jar's.png)"))
        self.assertEqual(self.run_cli()[0], 0)
        self.commit()
        self.git("mv", "_blog/jars/Four jar's.png", "_blog/jars/four jar's.png")
        self.write("jars", post(body="![four jars](four%20jar's.png)"))
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.run_printed(err)
        self.assertEqual(self.run_cli("--check")[0], 0)


from blog.pages import absolutize  # noqa: E402


class FeedAddresses(Site):
    """The feed and the Substack teaser are read away from the site, so every address in them is absolute."""

    BASE = "https://vineetneo.com/blog/a/"

    def built(self, body):
        self.write("a", post(body=body))
        out = build(self.root)
        return (out.files["blog/a/index.html"].decode(), out.files["blog/feed.xml"].decode(),
                out.teasers["a-substack.html"].decode())

    def test_unquoted_addresses_become_absolute(self):
        self.asset("a", "pic.jpg", png(10, 10))
        page, feed, teaser = self.built(
            '<figure><img src=pic.jpg alt="unquoted" srcset=pic.jpg></figure>\n\n'
            '<figure><a href=pic.jpg?v=2 title=x>full size</a></figure>\n\n'
            '<video poster=pic.jpg src=pic.jpg></video>')
        pic = self.BASE + "pic.jpg"
        for name, text in (("feed", feed), ("teaser", teaser)):
            with self.subTest(name):
                self.assertIn(f'<img src="{pic}" alt="unquoted" srcset="{pic}">', text)
                self.assertIn(f'<a href="{pic}?v=2" title=x>full size</a>', text)
                self.assertIn(f'<video poster="{pic}" src="{pic}"></video>', text)
                self.assertNotIn("=pic.jpg", text)
        self.assertIn("<img src=pic.jpg alt=", page)

    def test_a_picture_after_a_comment_a_browser_closes_becomes_absolute(self):
        self.asset("a", "pic.jpg", png(10, 10))
        page, feed, teaser = self.built('<div><!-- a --!><img src="pic.jpg" alt="p"><!-- b --></div>\n\n'
                                        '<div><? <!-- ?><img src="pic.jpg" alt="q"><!-- --></div>')
        for name, text in (("feed", feed), ("teaser", teaser)):
            with self.subTest(name):
                self.assertEqual(text.count(f'<img src="{self.BASE}pic.jpg"'), 2)
                self.assertNotIn('src="pic.jpg"', text)

    def test_absolutize_reads_unquoted_values_whole(self):
        self.assertEqual(absolutize('<img src=chart.png alt=x><a href=p?a=b&amp;c=d>y</a>', self.BASE),
                         f'<img src="{self.BASE}chart.png" alt=x><a href="{self.BASE}p?a=b&amp;c=d">y</a>')
        self.assertEqual(absolutize("<img src=chart.png/>", self.BASE), f'<img src="{self.BASE}chart.png/">')

    def test_attribute_values_are_not_read_as_attributes(self):
        for tag in ('<img alt="set src=x here" src="pic.png">', "<img alt='say src=\"x\"' src=pic.png>",
                    '<a title="href=x" href=p.html>'):
            with self.subTest(tag):
                fixed = absolutize(tag, self.BASE)
                self.assertEqual(fixed.count(self.BASE), 1, fixed)
                self.assertEqual(fixed.replace(self.BASE, ""), tag.replace("=pic.png", '="pic.png"')
                                 .replace("=p.html", '="p.html"'))

    def test_absolute_addresses_are_left_alone(self):
        for tag in ('<a href=https://x.com/a>', '<img src="//cdn.example/p.png">', "<a href='mailto:a@b.c'>"):
            with self.subTest(tag):
                self.assertEqual(absolutize(tag, self.BASE), tag)

    def test_section_links_point_at_the_post(self):
        page, feed, teaser = self.built("See [the notes](#notes) below.\n\nTwo.\n\nThree.\n\nFour.\n\n## Notes\n\nText.")
        self.assertNotIn('id="notes"', teaser)
        for name, text in (("feed", feed), ("teaser", teaser)):
            with self.subTest(name):
                self.assertIn(f'<a href="{self.BASE}#notes">the notes</a>', text)
        self.assertIn('<a href="#notes">the notes</a>', page)

    def test_a_character_xml_forbids_is_percent_encoded_as_a_browser_would(self):
        """An address is decoded to be made absolute, so a form feed written as &#12; would reach the feed as the
        character itself, which XML forbids: the feed would not parse for any reader. A browser percent-encodes it in
        any address, so %0C means the same."""
        page, feed, teaser = self.built('<p>See <a href="#no&#12;tes">the notes</a> and '
                                        '<a href="?v=a&#xc;b">this</a>.</p>\n\n<div id="no&#12;tes">Notes.</div>')
        for name, text in (("feed", feed), ("teaser", teaser)):
            with self.subTest(name):
                self.assertNotIn("\x0c", text)
                self.assertIn(f'<a href="{self.BASE}#no%0Ctes">the notes</a>', text)
                self.assertIn(f'<a href="{self.BASE}?v=a%0Cb">this</a>', text)
        parse_xml(feed.encode())
        self.assertIn('<a href="#no&#12;tes">', page)

    def test_fragments_outside_links_stay_in_the_document(self):
        svg = '<svg><use href="#icon"></use><use xlink:href="#icon"></use></svg>'
        self.assertEqual(absolutize(svg, self.BASE), svg)
        self.assertEqual(absolutize('<area href="#x">', self.BASE), f'<area href="{self.BASE}#x">')


class ShareImageAddress(Site):
    BASE = "https://vineetneo.com/blog/a/"
    URL = BASE + "Screenshot%202026-12-05%20at%2010.30.12.png"

    def share(self, value, name="Screenshot 2026-12-05 at 10.30.12.png"):
        self.write("a", post(extra=f"image: {value}\n"))
        self.asset("a", name, png(1200, 630))
        page = build(self.root).files["blog/a/index.html"].decode()
        data = json.loads(re.search(r'ld\+json">(.*?)</script>', page, re.S).group(1))
        return meta(page, "og:image"), data["image"]

    def test_a_name_with_spaces_is_percent_encoded(self):
        self.assertEqual(self.share("Screenshot 2026-12-05 at 10.30.12.png"), (self.URL, self.URL))

    def test_an_encoded_name_is_kept(self):
        self.assertEqual(self.share("Screenshot%202026-12-05%20at%2010.30.12.png"), (self.URL, self.URL))

    def test_a_plain_name_is_unchanged(self):
        self.assertEqual(self.share("cover.png", "cover.png"), (self.BASE + "cover.png",) * 2)

    def test_an_address_elsewhere_is_encoded_too(self):
        url = "https://example.com/My pic.png?w=1200&h=630"
        self.assertEqual(self.share(url), ("https://example.com/My%20pic.png?w=1200&h=630",) * 2)


class Accessibility(Site):
    TEMPLATES = Path(__file__).resolve().parents[1] / "templates"

    def css(self, name):
        return (self.TEMPLATES / name).read_text(encoding="utf-8")

    def pages(self):
        """Every page the build writes from a template, with posts, and the 404 page without any."""
        built = {"404.html (no posts)": build(self.root).files["404.html"].decode()}
        self.three_posts()
        files = build(self.root).files
        for path in ("404.html", "blog/index.html", "blog/newer/index.html"):
            built[path] = files[path].decode()
        return built

    def test_stacked_nav_links_are_24px_apart(self):
        """From 800px the two links stand one above the other: each line 24px tall (WCAG 2.5.8)."""
        wide = re.search(r"@media\(min-width:800px\)\{(.*)\}\s*$", self.css("nav.css"), re.S).group(1)
        rule = re.search(r"#nav\{([^}]*)\}", wide).group(1)
        self.assertIn("line-height:24px", rule.split(";"))

    def test_every_page_has_one_main_holding_the_h1(self):
        for path, page in self.pages().items():
            with self.subTest(path):
                self.assertEqual(page.count("<main"), 1)
                self.assertEqual(page.count("</main>"), 1)
                main = page[page.index("<main"):page.index("</main>")]
                self.assertIn("<h1>", main)
                self.assertNotIn('id="nav"', main)
                self.assertNotIn('class="site"', main)

    def test_keyboard_focus_looks_like_hover_with_a_dotted_ring(self):
        css = self.css("page.css")
        focus = "a:focus-visible{background:#ff91a4;color:#111;text-decoration:none;outline:1px dotted #111}"
        # A link's own outline does not go around a block picture inside it (.post img is
        # display:block), so the same dotted ring is drawn on the picture.
        picture = ".post a:focus-visible img{outline:1px dotted #111;outline-offset:2px}"
        lines = css.splitlines()
        self.assertIn(focus, lines)
        self.assertIn(picture, lines)
        self.assertLess(css.index("a:hover{"), css.index(focus))
        for path, page in self.pages().items():
            with self.subTest(path):
                self.assertIn(focus, page)
                self.assertIn(picture, page)

    def test_forced_colours_keep_a_solid_ring_and_the_underline(self):
        """In forced colours (Windows High Contrast) the pink fill becomes the system background, which left a focused
        link, a linked picture or a code block only a 1px dotted ring, and a link no underline: weaker than the
        browser's own ring (measured in Chrome on a post, the site name changed 178 pixels on focus, against 712 with
        the browser's ring). There every ring is 2px solid, in the system's colour, and a link keeps its underline."""
        css = self.css("page.css")
        forced = ("@media(forced-colors:active){a:focus-visible{outline:2px solid;text-decoration:underline}"
                  ".post a:focus-visible img,.post pre:focus-visible{outline:2px solid}}")
        self.assertIn(forced, css.splitlines())
        for ring in ("a:focus-visible{", ".post a:focus-visible img{", ".post pre:focus-visible{"):
            self.assertLess(css.index(ring), css.index(forced), f"{ring} comes later and would win")
        for path, page in self.pages().items():
            with self.subTest(path):
                self.assertIn(forced, page)

    def test_a_linked_picture_in_a_post_is_a_block_image_inside_the_link(self):
        """The case the picture's ring is for: Markdown's [![alt](pic)](url) gives <a><img></a>."""
        self.write("linked", post(body="[![A drone](pic.png)](https://example.com/)"))
        self.asset("linked", "pic.png", png(384, 216))
        page = build(self.root).files["blog/linked/index.html"].decode()
        self.assertIn('<a href="https://example.com/"><img src="pic.png" alt="A drone" width="384" height="216"></a>',
                      page)
        self.assertIn(".post img{display:block;", self.css("page.css"))

    def test_a_post_marks_the_blog_link_current(self):
        pages = self.pages()
        self.assertIn('<a href="/blog/" aria-current="true">blog</a>', pages["blog/newer/index.html"])
        self.assertIn('<a href="/">home</a>', pages["blog/newer/index.html"])
        self.assertIn('<a href="/blog/">blog</a>', pages["404.html"])
        self.assertNotIn("aria-current", re.search(r"<nav .*?</nav>", pages["404.html"]).group(0))

    def test_only_the_plain_text_current_item_is_black(self):
        css = self.css("nav.css")
        self.assertIn("#nav strong[aria-current]{color:#111}", css)
        self.assertNotIn("#nav [aria-current]{color", css)


class LocalFiles(Site):
    """What git leaves out of the public repository, and the build's local files: a post's own .md that git
    ignores, editors' leftovers, the teasers in _tools/out/ and the Mac's AppleDouble sidecars."""

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
                               "-c", "commit.gpgsign=false", *args],
                              cwd=self.root, check=True, capture_output=True, text=True).stdout

    def test_a_published_post_git_ignores_is_refused(self):
        self.git("init", "-q")
        (self.root / ".git" / "info" / "exclude").write_text("/_blog/secret-*.md\n")
        self.write("secret-plan", post())
        found = self.problems()
        self.assertIn("_blog/secret-plan.md: git ignores this file", found)
        self.assertIn("git check-ignore -v _blog/secret-plan.md", found)
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertFalse((self.root / "blog").exists())

    def test_a_draft_git_ignores_still_previews(self):
        self.git("init", "-q")
        (self.root / ".git" / "info" / "exclude").write_text("/_blog/secret-*.md\n")
        self.write("secret-plan", post(extra="draft: true\n"))
        build(self.root)
        self.assertIn("blog/secret-plan/index.html", build(self.root, drafts=True).files)

    def test_an_ignored_post_git_already_tracks_is_fine(self):
        self.git("init", "-q")
        self.write("tracked", post())
        self.git("add", "_blog/tracked.md")
        (self.root / ".git" / "info" / "exclude").write_text("*.md\n")
        self.assertIn("blog/tracked/index.html", build(self.root).files)

    REPOSITORY = Path(__file__).resolve().parents[2]
    LEFTOVERS = ("x-post.md~", "#x-post.md#", ".#x-post.md", "~$x-post.md")  # Emacs's three, Office's lock

    def with_the_repositorys_gitignore(self):
        self.git("init", "-q")
        shutil.copyfile(self.REPOSITORY / ".gitignore", self.root / ".gitignore")
        self.write("x-post", post())
        for name in self.LEFTOVERS:
            path = self.root / "_blog" / name
            if name.startswith(".#"):
                path.symlink_to("writer@mac.local.4242:1764900000")  # Emacs's lock is a dangling link
            else:
                path.write_text(post(), encoding="utf-8")

    def test_git_add_leaves_editors_leftovers_out(self):
        self.with_the_repositorys_gitignore()
        added = self.git("add", "--dry-run", "--", "_blog/").splitlines()
        self.assertEqual(added, ["add '_blog/x-post.md'"])

    def test_the_build_still_publishes_the_post_beside_its_leftovers(self):
        self.with_the_repositorys_gitignore()
        code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertTrue((self.root / "blog" / "x-post" / "index.html").is_file())
        self.assertEqual(self.run_cli("--check")[0], 0)

    def test_leftovers_in_a_post_folder_are_skipped_as_git_skips_them(self):
        """An editor leaves its backup, auto-save or lock beside a picture too; git ignores them, so the build skips
        them there as it does at the top of _blog/, rather than asking for a rename."""
        self.git("init", "-q")
        shutil.copyfile(self.REPOSITORY / ".gitignore", self.root / ".gitignore")
        self.write("x-post", post(body="![A card](card.png)"))
        self.asset("x-post", "card.png", png(40, 30))
        for name in ("card.png~", "#diagram.svg#", "~$notes.docx", "caption.html~"):
            self.asset("x-post", name, b"x")
        added = self.git("add", "--dry-run", "--", "_blog/").splitlines()
        self.assertEqual(added, ["add '_blog/x-post.md'", "add '_blog/x-post/card.png'"])
        code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(os.listdir(self.root / "blog" / "x-post")), ["card.png", "index.html"])

    def test_a_name_the_build_would_skip_but_git_would_commit_stops_the_build(self):
        """Only editors' own leftovers are git-ignored: a private draft named #idea.md, ~idea.md or .idea.md would
        be committed to the public repository by git add _blog/, so the build stops on it rather than skip it."""
        self.git("init", "-q")
        shutil.copyfile(self.REPOSITORY / ".gitignore", self.root / ".gitignore")
        self.write("x-post", post())
        for name in ("#private-idea.md", "~private-idea.md", ".private-idea.md"):
            with self.subTest(name=name):
                self.write(name[:-3], post(title="Not for anyone yet"))
                self.assertIn(f"_blog/{name}", self.git("add", "--dry-run", "--", "_blog/"))
                found = self.problems()
                self.assertIn(name, found)
                (self.root / "_blog" / name).unlink()
        (self.root / "_blog" / ".gitignore").write_text("scratch-*.md\n")
        (self.root / "_blog" / ".obsidian").mkdir()
        build(self.root)

    def test_finder_and_windows_files_the_build_leaves_are_git_ignored(self):
        """The build leaves Finder's and Windows's files in blog/ and skips them in a post's folder, so git must
        leave them out too: .DS_Store, Thumbs.db, desktop.ini, and Finder's Icon<CR> (a folder's custom icon)."""
        self.git("init", "-q")
        shutil.copyfile(self.REPOSITORY / ".gitignore", self.root / ".gitignore")
        self.write("x-post", post())
        self.assertEqual(self.run_cli()[0], 0)
        names = (".DS_Store", "Thumbs.db", "desktop.ini", "Icon\r")
        for folder in ("blog", "blog/x-post", "_blog", "_blog/x-post"):
            (self.root / folder).mkdir(exist_ok=True)
            for name in names:
                (self.root / folder / name).write_bytes(b"x")
        code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.run_cli("--check")[0], 0)
        self.assertTrue((self.root / "blog" / "x-post" / "Icon\r").exists())
        added = self.git("add", "--dry-run", "--", "blog/", "_blog/")
        self.assertEqual([name for name in names if name in added], [])
        self.assertIn("add 'blog/x-post/index.html'", added)
        (self.root / "Icons").write_bytes(b"x")
        self.assertIn("Icons", self.git("add", "--dry-run", "--", "Icons"))

    def test_nothing_the_repository_tracks_is_ignored(self):
        ignored = subprocess.run(["git", "ls-files", "-ci", "--exclude-standard"], cwd=self.REPOSITORY,
                                 capture_output=True, text=True, check=True).stdout
        self.assertEqual(ignored, "")

    def outside(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def teasers(self):
        return self.root / config.TEASER_DIR

    def test_a_teaser_that_is_a_link_is_replaced_never_written_through(self):
        notes = self.outside() / "notes.html"
        notes.write_text("my own notes")
        stale = self.outside() / "kept.html"
        stale.write_text("kept")
        self.three_posts()
        self.teasers().mkdir(parents=True)
        (self.teasers() / "newer-substack.html").symlink_to(notes)
        (self.teasers() / "gone-substack.html").symlink_to(stale)
        nowhere = self.outside() / "nowhere.html"
        (self.teasers() / "older-substack.html").symlink_to(nowhere)  # a dangling link: writing would create it
        code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.lexists(nowhere))
        self.assertTrue((self.teasers() / "older-substack.html").is_file())
        self.assertEqual(notes.read_text(), "my own notes")
        self.assertEqual(stale.read_text(), "kept")
        teaser = self.teasers() / "newer-substack.html"
        self.assertFalse(teaser.is_symlink())
        self.assertIn(b"A newer post", teaser.read_bytes())
        self.assertFalse(os.path.lexists(self.teasers() / "gone-substack.html"))

    def test_a_teaser_folder_that_is_a_link_is_replaced_and_what_it_points_at_kept(self):
        outside = self.outside()
        (outside / "old-substack.html").write_text("an old teaser of mine")
        self.three_posts()
        self.teasers().parent.mkdir()
        self.teasers().symlink_to(outside)
        code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertFalse(self.teasers().is_symlink())
        self.assertTrue((self.teasers() / "newer-substack.html").is_file())
        self.assertEqual(sorted(p.name for p in outside.iterdir()), ["old-substack.html"])

    def test_with_no_posts_a_linked_teaser_folder_is_removed_and_nothing_it_holds(self):
        outside = self.outside()
        (outside / "old-substack.html").write_text("an old teaser of mine")
        self.teasers().parent.mkdir()
        self.teasers().symlink_to(outside)
        code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.lexists(self.teasers()))
        self.assertTrue((outside / "old-substack.html").is_file())

    APPLE_DOUBLE = b"\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        "  # what a Mac writes beside a file on exFAT

    def sidecars(self, *paths):
        for path in paths:
            (self.root / path).write_bytes(self.APPLE_DOUBLE)

    def test_appledouble_sidecars_in_blog_are_left_alone(self):
        """On exFAT a Mac keeps a written file's extended attributes in ._<name> beside it."""
        self.three_posts()
        self.assertEqual(self.run_cli()[0], 0)
        self.sidecars("blog/._index.html", "blog/._feed.xml", "blog/._newer", "blog/newer/._index.html")
        code, _, err = self.run_cli("--check")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.run_cli()[0], 0)
        self.assertTrue((self.root / "blog" / "newer" / "._index.html").exists())

    def test_a_folder_left_with_only_sidecars_is_removed(self):
        self.three_posts()
        self.assertEqual(self.run_cli()[0], 0)
        self.sidecars("blog/older/._index.html")
        (self.root / "_blog" / "older.md").unlink()
        self.assertEqual(self.run_cli()[0], 0)
        self.assertFalse((self.root / "blog" / "older").exists())
        self.assertEqual(self.run_cli("--check")[0], 0)

    def test_git_add_leaves_sidecars_out(self):
        self.git("init", "-q")
        shutil.copyfile(self.REPOSITORY / ".gitignore", self.root / ".gitignore")
        self.three_posts()
        self.assertEqual(self.run_cli()[0], 0)
        self.sidecars("._index.html", "._404.html", "blog/._index.html", "blog/newer/._index.html",
                      "_blog/._newer.md", "img/._kid.png")
        added = self.git("add", "--dry-run", "--", ".").splitlines()
        self.assertTrue(added)
        self.assertEqual([line for line in added if "/._" in line or "'._" in line], [])

    @contextlib.contextmanager
    def exfat(self):
        """A Mac on exFAT, as measured on a disk image: removing a file removes its ._ sidecar too, and a folder
        lists a sidecar after its file."""
        real_unlink, real_iterdir, real_glob = Path.unlink, Path.iterdir, Path.glob

        def unlink(path, missing_ok=False):
            real_unlink(path, missing_ok=missing_ok)
            sidecar = path.with_name("._" + path.name)
            if os.path.lexists(sidecar):
                real_unlink(sidecar)

        def listed(paths):
            return iter(sorted(paths, key=lambda path: (path.name.startswith("._"), path.name)))

        with mock.patch.object(Path, "unlink", unlink), \
                mock.patch.object(Path, "iterdir", lambda path: listed(real_iterdir(path))), \
                mock.patch.object(Path, "glob", lambda path, pattern: listed(real_glob(path, pattern))):
            yield

    def every_file_with_a_sidecar(self, *folders):
        for folder in folders:
            for here, _, names in os.walk(self.root / folder):
                for name in names:
                    (Path(here) / ("._" + name)).write_bytes(self.APPLE_DOUBLE)

    def test_on_exfat_removing_a_post_removes_its_page_and_teaser(self):
        self.three_posts()
        self.assertEqual(self.run_cli()[0], 0)
        self.every_file_with_a_sidecar(config.OUTPUT_DIR, config.TEASER_DIR)
        (self.root / "_blog" / "older.md").unlink()
        with self.exfat():
            code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertFalse((self.root / "blog" / "older").exists())
        self.assertFalse(os.path.lexists(self.teasers() / "older-substack.html"))
        self.assertEqual(self.run_cli("--check")[0], 0)

    def test_on_exfat_a_folder_of_finder_files_and_their_sidecars_is_removed(self):
        self.three_posts()
        self.assertEqual(self.run_cli()[0], 0)
        self.sidecars("blog/older/.DS_Store", "blog/older/._.DS_Store")
        (self.root / "_blog" / "older.md").unlink()
        with self.exfat():
            code, _, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertFalse((self.root / "blog" / "older").exists())

    def test_a_teasers_sidecar_is_left_alone(self):
        self.three_posts()
        self.assertEqual(self.run_cli()[0], 0)
        self.every_file_with_a_sidecar(config.TEASER_DIR)
        (self.root / "_blog" / "older.md").unlink()
        self.assertEqual(self.run_cli()[0], 0)
        self.assertEqual(sorted(p.name for p in self.teasers().iterdir()),
                         ["._newer-substack.html", "._older-substack.html", "newer-substack.html"])


class ReadAsABrowserReadsIt(Site):
    """A post's addresses and tags are read as a browser reads them, by the build's checks and by the feed alike."""

    def test_an_encoded_script_address_is_named_on_its_line(self):
        self.write("a", post(body='Intro.\n\n<p><a href="java&#9;script:alert(1)">x</a></p>'))
        self.assertEqual(self.problems(),
                         "a.md: line 9: a javascript: address is not allowed: java&#9;script:alert(1)")

    def test_a_picture_named_with_spaces_says_how_to_write_it(self):
        name = "Screenshot 2026-12-05 at 10.30.12.png"
        self.asset("a", name, png(400, 300))
        self.write("a", post(body=f"Intro.\n\n![The shed at dusk]({name})"))
        self.assertEqual(self.problems(),
                         "a.md: line 9: this picture is not read, since a space ends its address: write each space "
                         "as %20 (Screenshot%202026-12-05%20at%2010.30.12.png), or rename the file")
        self.write("a", post(body="Intro.\n\n![The shed at dusk](Screenshot%202026-12-05%20at%2010.30.12.png)"))
        page = build(self.root).files["blog/a/index.html"].decode()
        self.assertIn('<img src="Screenshot%202026-12-05%20at%2010.30.12.png" alt="The shed at dusk" '
                      'width="400" height="300">', page)

    def test_the_feed_makes_absolute_every_address_the_build_checked(self):
        """The feed and the teaser read tags with the build's own scanner, so a tag a browser follows is never
        checked as a link and left relative in the feed (or the reverse)."""
        for name in ("m.png", "n.png", "w.png", "v.png"):
            self.asset("a", name, png(10, 10))
        self.write("a", post(body='<div><img src="m.png"alt="m"></div>\n\n'
                                  "<div><a title=it's href=\"n.png\">n</a></div>\n\n"
                                  '<p><img alt="<!--" src="w.png"><span title="-->">x</span></p>\n\n'
                                  '<!-- <img src="old.png" alt="old"> -->\n\n'
                                  '<figure><img src="v.png" alt="v"\n\nNext.'))
        out = build(self.root)
        rendered = out.posts[0].rendered
        checked = [url for url, _ in rendered.images + rendered.links]
        self.assertEqual(sorted(checked), ["m.png", "n.png", "v.png", "w.png"])
        base = "https://vineetneo.com/blog/a/"
        for name, text in (("feed", out.files["blog/feed.xml"].decode()), ("teaser", out.teasers["a-substack.html"].decode())):
            for url in checked:
                with self.subTest(name, url=url):
                    self.assertIn(f'="{base}{url}"', text)
                    self.assertNotIn(f'"{url}"', text)
            with self.subTest(name, comment=True):
                self.assertIn('<!-- <img src="old.png" alt="old"> -->', text)


class PageLandmarks(Site):
    """The blog's pages, as the homepage: the name, the nav and the pink rule in a <header>, the page in <main>, the
    closing line in a <footer>. A screen reader that moves by landmark skips whatever sits outside one, and axe's
    'region' rule reports it."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
    SECTIONING = {"article", "aside", "main", "nav", "section"}

    def pages(self):
        """Every page the build writes from a template: the 404 page without posts, and with posts the 404 page, the
        archive, each post and a draft built for preview."""
        built = {"404.html (no posts)": build(self.root).files["404.html"].decode()}
        self.three_posts()
        self.write("code", post("Code", body="```\nprint(1)\n```"))
        files = build(self.root, drafts=True).files
        for path in ("404.html", "blog/index.html", "blog/newer/index.html", "blog/older/index.html",
                     "blog/code/index.html", "blog/wip/index.html"):
            built[path] = files[path].decode()
        return built

    def outside(self, page):
        """The words and the pictures' alt text that sit outside every landmark of the page's body. A <header> or
        <footer> is a landmark (banner, contentinfo) only when no article, aside, main, nav or section holds it."""
        from html.parser import HTMLParser
        void, sectioning = self.VOID, self.SECTIONING

        class Outside(HTMLParser):
            def __init__(self):
                super().__init__(convert_charrefs=True)
                self.stack, self.body, self.found = [], False, []

            def handle_starttag(self, tag, attrs):
                a = dict(attrs)
                if tag == "body":
                    self.body = True
                    return
                if tag in void:
                    if self.body and tag == "img" and a.get("alt") and not self.held():
                        self.found.append(f"<img alt={a['alt'][:30]!r}>")
                    return
                within = {t for t, _ in self.stack}
                landmark = tag in ("main", "nav", "aside") or (tag in ("header", "footer") and not within & sectioning)
                hidden = tag in ("script", "style", "template") or a.get("aria-hidden") == "true"
                self.stack.append((tag, "hidden" if hidden else "landmark" if landmark else None))

            def handle_endtag(self, tag):
                for i in range(len(self.stack) - 1, -1, -1):
                    if self.stack[i][0] == tag:
                        del self.stack[i:]
                        break

            def held(self):
                return any(kind for _, kind in self.stack)

            def handle_data(self, data):
                if self.body and data.strip() and not self.held():
                    self.found.append(data.strip())

        parser = Outside()
        parser.feed(page)
        return parser.found

    def test_every_word_sits_in_a_landmark(self):
        for path, page in self.pages().items():
            with self.subTest(path):
                self.assertEqual(self.outside(page), [])

    def test_the_parser_finds_words_outside(self):
        """The check above would pass on a page it could not read: show it catches the old layout."""
        page = ('<body><div id="page"><p class="site"><a href="/">Name</a></p><header><hr></header><main><h1>T</h1>'
                '<img src="a.png" alt=""></main><p><img src="b.png" alt="A drone"></p><article><footer>By me'
                '</footer></article><p class="foot">Bye</p></div></body>')
        self.assertEqual(self.outside(page), ["Name", "<img alt='A drone'>", "By me", "Bye"])

    def test_the_name_nav_and_rule_are_the_header_and_the_closing_line_the_footer(self):
        for path, page in self.pages().items():
            with self.subTest(path):
                body = page[page.index("<body>"):]
                self.assertEqual(body.count("<header>"), 1)
                self.assertEqual(body.count("</header>"), 1)
                header = body[body.index("<header>"):body.index("</header>")]
                self.assertIn('<p class="site"><a href="/">Vineet Maliakal</a></p>', header)
                self.assertEqual(header.count('id="nav"'), 0 if path == "404.html (no posts)" else 1)
                self.assertTrue(header.rstrip().endswith("<hr>"), "the pink rule closes the header")
                self.assertLess(body.index("</header>"), body.index("<main"))
                rest = body[body.index("</header>"):]
                self.assertNotIn('class="site"', rest)
                self.assertNotIn('id="nav"', rest)
                if 'class="foot"' in body:
                    self.assertEqual(body.count("<footer>"), 1)
                    footer = body[body.index("<footer>"):body.index("</footer>")]
                    self.assertIn('<p class="foot">', footer)
                    self.assertLess(body.index("</main>"), body.index("<footer>"))
                else:
                    self.assertNotIn("<footer>", body)


class CodeBlockFocus(Site):
    def test_a_focused_code_block_has_the_dotted_ring(self):
        """A code block takes keyboard focus (tabindex, so a keyboard can scroll it sideways). Its ring is the site's
        dotted one, as on a linked picture, 2px out from the block's own border, never the browser's blue."""
        ring = ".post pre:focus-visible{outline:1px dotted #111;outline-offset:2px}"
        css = (Path(__file__).resolve().parents[1] / "templates" / "page.css").read_text(encoding="utf-8")
        self.assertIn(ring, css.splitlines())
        self.assertLess(css.index(".post pre{"), css.index(ring))
        self.write("code", post(body="```\nprint(1)\n```"))
        page = build(self.root).files["blog/code/index.html"].decode()
        self.assertIn('<pre tabindex="0"><code>print(1)</code></pre>', page)
        self.assertIn(ring, page)



class Unreadable(Site):
    """A file the build cannot read is named, as a post that cannot be read is, never a traceback."""

    def test_a_picture_that_cannot_be_read_is_named(self):
        self.write("perm", post(body="![A jar](jar.png)"))
        self.asset("perm", "jar.png", png(40, 30))
        path = self.root / "_blog" / "perm" / "jar.png"
        path.chmod(0)
        if os.access(path, os.R_OK):
            self.skipTest("this user can read any file")
        self.assertIn("_blog/perm/jar.png: cannot be read (Permission denied)", self.problems())
        code, _, err = self.run_cli()
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)

    def test_a_homepage_not_saved_as_utf8_names_its_line(self):
        (self.root / "index.html").write_bytes(HOME.replace("<p>Hello.</p>", "<p>Caf\xe9.</p>").encode("latin-1"))
        self.assertEqual(self.problems(), "index.html: line 13: the file is not saved as UTF-8; save it again as UTF-8")


    def test_a_pipe_or_a_device_named_as_a_picture_is_never_read(self):
        """The build measures a picture before it checks the address; a pipe would block it for good, and a device
        such as /dev/zero would be read without end. Run in a child process, so a hang fails rather than blocks."""
        os.mkfifo(self.root / "img" / "pipe.png")
        (self.root / "img" / "zero.png").symlink_to("/dev/zero")
        self.write("a", post(extra="image: /img/pipe.png\n",
                             body="![A](/img/pipe.png) ![B](/img/zero.png) ![C](/img/%2e%2e/img/pipe.png)"))
        script = ("import sys; sys.path.insert(0, sys.argv[1]); from blog.cli import main; "
                  "sys.exit(main([], root=sys.argv[2]))")
        tools = str(Path(__file__).resolve().parents[1])
        try:
            done = subprocess.run([sys.executable, "-c", script, tools, str(self.root)], capture_output=True,
                                  text=True, timeout=15)
        except subprocess.TimeoutExpired:
            self.fail("the build blocked reading a pipe or a device")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("the image /img/pipe.png points at nothing", done.stderr)
        self.assertIn("the image /img/%2e%2e/img/pipe.png points at nothing", done.stderr)
        self.assertNotIn("Traceback", done.stderr)



class Location(Site):
    def test_a_photo_that_holds_where_it_was_taken_stops_the_build(self):
        """The build copies a post's pictures byte for byte, and _blog/ is committed to a public repository too, so
        a phone photo's GPS position would be public twice over: the build names the file and how to remove it."""
        self.write("the-tin-shed", post(body="![The shed](IMG_4512.JPG)"))
        self.asset("the-tin-shed", "IMG_4512.JPG", jpeg_with_gps(400, 300))
        found = self.problems()
        self.assertIn("_blog/the-tin-shed/IMG_4512.JPG: the photo holds the place it was taken (GPS)", found)
        self.assertIn("Remove Location Info", found)
        self.asset("the-tin-shed", "IMG_4512.JPG", jpeg_with_gps(400, 300, latitude=(0, 0, 0), longitude=(0, 0, 0)))
        self.assertIn("blog/the-tin-shed/IMG_4512.JPG", build(self.root).files)



class PictureFormats(Site):
    """Chrome and Firefox show no HEIC or TIFF, and a file that is not a picture at all shows as broken, though
    Safari on the writer's Mac may show it: the build stops on each, as it stops on a picture that is missing."""

    HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 40
    ALIAS = b"book\x00\x00\x00\x00mark\x00\x00\x00\x00" + b"\x00" * 40  # a Finder alias's bookmark data

    def test_a_picture_browsers_cannot_show_stops_the_build(self):
        self.write("shed", post(body="![The bench at night](IMG_4514.HEIC)\n\n![A jar](jar.png)\n\n"
                                     '<figure><img src="scan.tif" alt="A scan"></figure>'))
        self.asset("shed", "IMG_4514.HEIC", self.HEIC)
        self.asset("shed", "jar.png", self.ALIAS)
        self.asset("shed", "scan.tif", b"MM\x00*" + b"\x00" * 40)
        found = self.problems().splitlines()
        self.assertEqual(found, [
            "shed.md: line 7: the image IMG_4514.HEIC is an HEIC file, which only Safari shows; open it in "
            "Preview, File > Export, Format JPEG, and link the .jpg",
            "shed.md: line 9: the image jar.png is not a JPEG, PNG, GIF or WebP picture (a Finder alias, or a "
            "picture renamed, perhaps), so browsers show it broken; open it in Preview, File > Export, Format JPEG",
            "shed.md: line 11: the image scan.tif is a TIFF file, which only Safari shows; open it in Preview, "
            "File > Export, Format JPEG, and link the .jpg"])

    def test_svg_video_and_sized_pictures_still_build(self):
        self.write("shed", post(body="![A plan](plan.svg) ![A jar](jar.png)\n\n"
                                     '<video src="flight.mp4" controls></video>'))
        self.asset("shed", "plan.svg", b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        self.asset("shed", "jar.png", png(40, 30))
        self.asset("shed", "flight.mp4", b"\x00\x00\x00\x18ftypmp42")
        build(self.root)



class Messages(Site):
    """Each message says what is wrong and what to do, so it never sends the writer the wrong way."""

    def test_a_picture_named_in_the_wrong_case_says_which_name_is_there(self):
        self.write("shed", post(body="![The shed](img_4512.jpg)\n\n![A kid](/img/KID.png) [x](/blog/Other/)"))
        self.write("other", post())
        self.asset("shed", "IMG_4512.JPG", png(40, 30))
        self.assertEqual(self.problems().splitlines(), [
            "shed.md: line 9: the link /blog/Other/ points at nothing on the site; /blog/other/ is there: write "
            "the name in its exact case",
            "shed.md: line 7: the image img_4512.jpg points at nothing on the site; IMG_4512.JPG is there: write "
            "the name in its exact case",
            "shed.md: line 9: the image /img/KID.png points at nothing on the site; /img/kid.png is there: write "
            "the name in its exact case"])

    def test_a_screenshot_named_on_a_12_hour_clock_says_to_rename_it(self):
        """macOS puts a narrow no-break space before AM or PM in a screenshot's name: written as %20, the address
        reaches no file, so the build says which file is there and why the address misses it."""
        self.asset("shed", "Screenshot 2026-12-05 at 10.30.12\u202fAM.png", png(40, 30))
        self.write("shed", post(body="![The shed](Screenshot%202026-12-05%20at%2010.30.12%20AM.png)"))
        self.assertEqual(self.problems(),
                         "shed.md: line 7: the image Screenshot%202026-12-05%20at%2010.30.12%20AM.png points at "
                         "nothing on the site; Screenshot 2026-12-05 at 10.30.12\u202fAM.png is there, but one of "
                         "the spaces is a narrow no-break space, which looks the same (a Mac on a 12-hour clock puts "
                         "one before AM or PM): rename the file, and link the new name")
        self.write("shed", post(body="![The shed](screenshot%202026-12-05%20at%2010.30.12%E2%80%AFAM.png)"))
        self.assertTrue(self.problems().endswith("is there: write the name in its exact case"))

    def test_a_link_to_a_draft_says_it_is_a_draft(self):
        self.write("a", post(body="[half](/blog/half-written-idea/) ![x](/blog/half-written-idea/pic.png)"))
        self.write("half-written-idea", post(extra="draft: true\n"))
        self.asset("half-written-idea", "pic.png", png(4, 3))
        found = self.problems().splitlines()
        self.assertEqual(found, [
            "a.md: line 7: the link /blog/half-written-idea/ points at a draft, half-written-idea.md (draft: true): "
            "publish it first, or remove the link",
            "a.md: line 7: the image /blog/half-written-idea/pic.png points at a draft, half-written-idea.md "
            "(draft: true): publish it first, or remove the link"])
        build(self.root, drafts=True)

    def test_a_video_is_a_file_not_an_image(self):
        self.write("a", post(body='<video src="flight.mp4" poster="flight.jpg" controls></video>'))
        self.assertEqual(self.problems().splitlines(), [
            "a.md: line 7: the image flight.jpg points at nothing on the site",
            "a.md: line 7: the file flight.mp4 points at nothing on the site"])

    def test_a_seo_title_too_long_says_how_long_it_may_be(self):
        self.write("a", post(extra="seo_title: Tether tips: the questions about AWG cable, answered\n"))
        self.assertIn("shorten seo_title to 42 characters or fewer", self.problems())
        self.write("a", post(title="A title that is long enough to push the head past sixty"))
        self.assertIn("add a seo_title of 42 characters or fewer", self.problems())

    def test_the_counts_are_plural_only_when_they_should_be(self):
        self.write("a", post())
        self.write("wip", post(extra="draft: true\n"))
        self.assertIn("Built 1 post and 1 draft: ", self.run_cli("--drafts")[1])
        self.assertIn("Built 1 post: ", self.run_cli()[1])
        (self.root / "robots.txt").unlink()
        self.assertIn("Built 1 post: 1 file written, 0 removed.", self.run_cli()[1])
        self.assertIn("Up to date (1 post).", self.run_cli("--check")[1])
        self.write("b", post())
        self.assertIn("Built 2 posts: 5 files written, 0 removed.", self.run_cli()[1])  # the homepage lists it



class Sections(Site):
    """A link to a section of a post, or of the homepage, is checked against the ids that page has."""

    SHED = "## The roof\n\nText.\n\n## What we fixed first\n\n## The fuse\n\n## The parts list\n"

    def test_a_link_to_a_section_that_is_not_there_names_the_sections(self):
        self.write("the-tin-shed", post(body=self.SHED))
        self.write("paan", post(body="[the fuse](/blog/the-tin-shed/#fuse), [the roof](../the-tin-shed/#the-roof), "
                                     "[below](#qa-whats-next) and [home](/#say-hello).\n\n## Q&A: what's next?"))
        self.assertEqual(self.problems().splitlines(), [
            "paan.md: line 7: the link /blog/the-tin-shed/#fuse points at a section that post does not have (its "
            "sections: the-roof, what-we-fixed-first, the-fuse, the-parts-list)",
            "paan.md: line 7: the link #qa-whats-next points at a section this post does not have (its sections: "
            "q-a-what-s-next)",
            "paan.md: line 7: the link /#say-hello points at a section the homepage does not have"])

    def test_links_to_sections_that_are_there_build(self):
        self.write("the-tin-shed", post(body=self.SHED + '\n<div id="wiring">x</div>'))
        self.write("paan", post(body="[a](/blog/the-tin-shed/#the-fuse) [b](../the-tin-shed/#wiring) [c](#notes) "
                                     "[d](#top) [e](/#page) [f](/blog/the-tin-shed/#) [g](#Caf%C3%A9)\n\n"
                                     "## Notes\n\n<p id=\"Café\">x</p>"))
        build(self.root)


if __name__ == "__main__":
    unittest.main()
