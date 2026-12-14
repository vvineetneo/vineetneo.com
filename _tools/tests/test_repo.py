"""Checks on the real repository: the committed output is fresh, and nothing private would be published."""

import io
import json
import struct
import subprocess
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import make_icons  # noqa: E402
import make_share_image  # noqa: E402
from blog import config  # noqa: E402
from blog.cli import main  # noqa: E402
from blog.images import image_size  # noqa: E402
from blog.pages import ICON_LINKS, NAV_CSS_END, NAV_CSS_START, NAV_END, NAV_START, POSTS_END, POSTS_START  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def repo_files():
    listing = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [line for line in listing.splitlines() if line and (ROOT / line).exists()]


class Repository(unittest.TestCase):
    def test_built_files_are_up_to_date(self):
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["--check"], root=ROOT, out=out, err=err), 0, err.getvalue())

    def test_homepage_has_one_of_each_nav_region(self):
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        for marker in (NAV_CSS_START, NAV_CSS_END, NAV_START, NAV_END):
            self.assertEqual(page.count(marker), 1, marker)

    def test_homepage_lists_its_posts_inside_main(self):
        """The newest posts are the page's own content: one region, inside <main>, under his own lines."""
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        for marker in (POSTS_START, POSTS_END):
            self.assertEqual(page.count(marker), 1, marker)
            self.assertLess(page.index("<main>"), page.index(marker), marker)
            self.assertLess(page.index(marker), page.index("</main>"), marker)
        self.assertLess(page.index("I love Diet Coke."), page.index(POSTS_START))

    def test_the_likes_page_has_one_of_each_nav_region_outside_main(self):
        page = (ROOT / "likes" / "index.html").read_text(encoding="utf-8")
        for marker in (NAV_CSS_START, NAV_CSS_END, NAV_START, NAV_END):
            self.assertEqual(page.count(marker), 1, marker)
        self.assertLess(page.index(NAV_END), page.index("<main>"))

    def test_homepage_nav_regions_sit_outside_main(self):
        """The nav is a landmark of its own: the build fills its regions above <main>, never inside it."""
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertEqual((page.count("<main>"), page.count("</main>")), (1, 1))
        for marker in (NAV_CSS_START, NAV_CSS_END, NAV_START, NAV_END):
            self.assertLess(page.index(marker), page.index("<main>"), marker)

    def test_nothing_private_sits_where_jekyll_publishes(self):
        """GitHub Pages publishes everything except paths with a part starting with _ or ."""
        published = [f for f in repo_files() if not any(p.startswith(("_", ".")) for p in Path(f).parts)]
        for path in published:
            self.assertNotRegex(path, r"\.(md|markdown|py|pyc)$", f"{path} would be published by GitHub Pages")

    def test_no_jekyll_switches(self):
        for name in (".nojekyll", "_config.yml", "Gemfile"):
            self.assertFalse((ROOT / name).exists(), f"{name} changes how GitHub Pages builds the site")


class _Page(HTMLParser):
    """The tags, the visible text and the JSON-LD of a page."""

    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.tags, self.text, self.json_ld = [], [], []
        self._in = None
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag in ("script", "style"):
            self._in = "json_ld" if attrs.get("type") == "application/ld+json" else tag

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._in = None

    def handle_data(self, data):
        if self._in == "json_ld":
            self.json_ld.append(data)
        elif self._in is None:
            self.text.append(data)

    def links(self, rel):
        return [a["href"] for t, a in self.tags if t == "link" and a.get("rel") == rel]

    def meta(self, key):
        found = [a["content"] for t, a in self.tags if t == "meta" and key in (a.get("property"), a.get("name"))]
        return found[0] if len(found) == 1 else found


def _local(url):
    """The repository file behind one of the site's own addresses."""
    for prefix in (config.SITE + "/", "/"):
        if url.startswith(prefix):
            return url[len(prefix):]
    raise AssertionError(f"{url} is not on the site")


class Homepage(unittest.TestCase):
    """The homepage's head is written by hand: its canonical, share card, icons and structured data."""

    @classmethod
    def setUpClass(cls):
        cls.page = _Page((ROOT / "index.html").read_text(encoding="utf-8"))
        cls.files = set(repo_files())
        cls.hrefs = {a.get("href") for t, a in cls.page.tags if t == "a"}
        cls.words = "".join(cls.page.text)

    def graph(self):
        self.assertEqual(len(self.page.json_ld), 1)
        data = json.loads("".join(self.page.json_ld))
        self.assertEqual(data["@context"], "https://schema.org")
        return {node["@type"]: node for node in data["@graph"]}

    def test_json_ld_parses(self):
        nodes = self.graph()
        self.assertEqual(set(nodes), {"WebSite", "ProfilePage"})
        self.assertEqual(nodes["WebSite"]["name"], config.AUTHOR)
        self.assertEqual(nodes["WebSite"]["url"], config.SITE + "/")
        self.assertEqual(nodes["ProfilePage"]["url"], config.SITE + "/")
        self.assertEqual(nodes["ProfilePage"]["isPartOf"]["@id"], nodes["WebSite"]["@id"])
        person = nodes["ProfilePage"]["mainEntity"]
        self.assertEqual(person["@type"], "Person")
        self.assertEqual(person["name"], config.AUTHOR)
        self.assertEqual(person["url"], config.SITE + "/")

    def test_person_says_only_what_the_page_says(self):
        person = self.graph()["ProfilePage"]["mainEntity"]
        self.assertEqual(set(person), {"@type", "@id", "name", "url", "image", "sameAs", "alumniOf", "worksFor"})
        self.assertIn(person["name"], self.words)
        self.assertEqual(person["sameAs"], config.SAME_AS)
        for url in person["sameAs"]:
            self.assertIn(url, self.hrefs, f"{url} is not linked from the homepage")
        image = _local(person["image"])
        self.assertIn(image, {a.get("src") for t, a in self.page.tags if t == "img"})
        self.assertIn(image, self.files)
        for school in person["alumniOf"]:
            self.assertIn(school["name"], self.words)
        self.assertIn(person["worksFor"]["name"], self.words)
        self.assertIn(person["worksFor"]["url"], self.hrefs)

    def test_canonical(self):
        self.assertEqual(self.page.links("canonical"), [config.SITE + "/"])
        self.assertEqual(self.page.meta("og:url"), config.SITE + "/")

    def test_share_card(self):
        self.assertEqual(self.page.meta("og:image"), config.SITE + config.DEFAULT_IMAGE)
        image = _local(self.page.meta("og:image"))
        self.assertIn(image, self.files)
        size = image_size(ROOT / image)
        self.assertEqual(size, (1200, 630))
        self.assertEqual((self.page.meta("og:image:width"), self.page.meta("og:image:height")), tuple(map(str, size)))
        self.assertEqual(self.page.meta("og:image:alt"), config.DEFAULT_IMAGE_ALT)
        self.assertEqual(self.page.meta("og:description"), self.page.meta("description"))
        self.assertEqual(self.page.meta("og:title"), config.AUTHOR)
        self.assertEqual(self.page.meta("og:site_name"), config.AUTHOR)
        self.assertEqual(self.page.meta("twitter:card"), "summary_large_image")
        self.assertEqual(self.page.meta("twitter:creator"), "@vineetneo")

    def test_share_card_is_small_enough_for_whatsapp(self):
        """WhatsApp is widely reported to drop a link preview's picture over roughly 300 KB."""
        self.assertEqual(make_share_image.MAX_BYTES, 300_000)
        self.assertEqual(config.MAX_SHARE_IMAGE_BYTES, make_share_image.MAX_BYTES)
        size = (ROOT / config.DEFAULT_IMAGE.lstrip("/")).stat().st_size
        self.assertLess(size, make_share_image.MAX_BYTES,
                        "the share card is too large: run /usr/bin/python3 _tools/make_share_image.py")

    def test_share_card_line_is_the_homepage_s_own(self):
        self.assertIn(make_share_image.LINE, self.words)
        self.assertIn(make_share_image.LINE, config.DEFAULT_IMAGE_ALT)

    def test_icons(self):
        source = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertEqual(source.count(ICON_LINKS), 1, "the homepage's icon links differ from the blog's")
        icons = self.page.links("icon") + self.page.links("apple-touch-icon")
        self.assertEqual(icons, ["/favicon.ico", "/favicon.svg", "/apple-touch-icon.png"])
        for href in icons:
            self.assertIn(_local(href), self.files)

    def test_icon_files(self):
        self.assertEqual((ROOT / "favicon.svg").read_text(encoding="utf-8"), make_icons.svg(),
                         "favicon.svg is out of date: run /usr/bin/python3 _tools/make_icons.py")
        ico = (ROOT / "favicon.ico").read_bytes()
        self.assertEqual(struct.unpack("<HHH", ico[:6]), (0, 1, 2))
        self.assertEqual([ico[6 + 16 * k] for k in range(2)], [16, 32])
        touch = ROOT / "apple-touch-icon.png"
        self.assertEqual(image_size(touch), (180, 180))
        self.assertEqual(touch.read_bytes()[25], 2, "the touch icon must be opaque RGB: iOS turns transparency black")

    def test_404_page_is_at_the_root(self):
        self.assertIn("404.html", self.files)


if __name__ == "__main__":
    unittest.main()
