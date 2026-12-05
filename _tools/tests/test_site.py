import html
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog import config  # noqa: E402
from blog.cli import main  # noqa: E402
from blog.pages import ICON_LINKS  # noqa: E402
from blog.posts import BuildError  # noqa: E402
from blog.site import build  # noqa: E402
from test_images import png  # noqa: E402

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
        for name in ("_DSC0042.JPG", "#draft.png", "copy.png~"):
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


if __name__ == "__main__":
    unittest.main()
