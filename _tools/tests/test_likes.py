"""The things-I-like page, likes/index.html, written by hand as the homepage is: its head and its pictures. The
build fills its nav (test_site.Likes)."""

import json
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog import config  # noqa: E402
from blog.images import image_size  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "likes" / "index.html"
URL = config.SITE + "/likes/"


class Tags(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class Likes(unittest.TestCase):
    def setUp(self):
        self.source = PAGE.read_text(encoding="utf-8")
        parser = Tags()
        parser.feed(self.source)
        self.tags = parser.tags

    def meta(self, key):
        found = [a.get("content") for t, a in self.tags
                 if t == "meta" and key in (a.get("name"), a.get("property"))]
        self.assertEqual(len(found), 1, key)
        return found[0]

    def test_head(self):
        title = re.search(r"<title>(.*?)</title>", self.source).group(1)
        self.assertLessEqual(len(title), 60)
        self.assertTrue(title.endswith(config.TITLE_SUFFIX), title)
        self.assertLessEqual(len(self.meta("description")), 155)
        self.assertEqual(self.meta("og:description"), self.meta("description"))
        self.assertEqual(self.meta("og:title"), title)
        self.assertEqual(self.meta("og:url"), URL)
        self.assertEqual([a["href"] for t, a in self.tags if t == "link" and a.get("rel") == "canonical"], [URL])
        data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', self.source, re.S).group(1))
        self.assertEqual((data["@type"], data["url"]), ("WebPage", URL))

    def test_it_links_to_no_shop_that_has_closed(self):
        """psyphi.art's store showed "This store is currently unavailable" on 2026-12-15: the name stays, unlinked."""
        self.assertNotIn('href="https://psyphi.art"', self.source)
        self.assertIn("psyphi.art", self.source)

    def test_pictures(self):
        """Each photo has its WebP copy, lighter and the same size, keeps its file's shape, says what it shows and
        waits to be scrolled to."""
        images = [a for t, a in self.tags if t == "img"]
        sources = [a for t, a in self.tags if t == "source"]
        self.assertTrue(images)
        self.assertEqual(len(sources), len(images))
        for img, source in zip(images, sources):
            fallback, copy = ROOT / img["src"].lstrip("/"), ROOT / source["srcset"].lstrip("/")
            self.assertTrue(fallback.is_file(), img["src"])
            self.assertTrue(copy.is_file(), source["srcset"])
            width, height = image_size(fallback)
            self.assertAlmostEqual(int(img["width"]) / int(img["height"]), width / height,
                                   delta=0.01 * width / height, msg=img["src"])
            self.assertEqual(image_size(copy), (width, height), source["srcset"])
            self.assertLess(copy.stat().st_size, fallback.stat().st_size, source["srcset"])
            self.assertEqual(source.get("type"), "image/webp")
            self.assertTrue(img.get("alt"), img["src"])
            self.assertEqual((img.get("loading"), img.get("decoding")), ("lazy", "async"), img["src"])


if __name__ == "__main__":
    unittest.main()
