"""The homepage's pictures: every file is there, every <img> carries its size, and the load hints stay where they belong."""

import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog.images import image_size  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


class Pictures(HTMLParser):
    """Each <img> with its attributes, the <source> elements of its <picture> and the zoom link around it; and the
    <img> elements inside a photo grid (a <div class="grid">)."""

    def __init__(self):
        super().__init__()
        self.images, self.zooms, self.grid_images = [], [], []
        self._sources, self._picture, self._divs = [], False, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "div":
            self._divs.append((a.get("class") or "").split())
        if tag == "a" and "zoom" in (a.get("class") or "").split():
            self.zooms.append(a["href"])
        elif tag == "picture":
            self._picture, self._sources = True, []
        elif tag == "source" and self._picture:
            self._sources.append(a)
        elif tag == "img":
            self.images.append((a, self._sources if self._picture else []))
            if any("grid" in classes for classes in self._divs):
                self.grid_images.append(a)

    def handle_endtag(self, tag):
        if tag == "picture":
            self._picture, self._sources = False, []
        elif tag == "div" and self._divs:
            self._divs.pop()


def homepage():
    parser = Pictures()
    parser.feed((ROOT / "index.html").read_text(encoding="utf-8"))
    return parser


def local(src):
    """The file behind a page-relative address, or None when no file of that exact name (case included) exists."""
    path = ROOT / src
    return path if path.is_file() and path.name in {p.name for p in path.parent.iterdir()} else None


class Homepage(unittest.TestCase):
    def setUp(self):
        self.page = homepage()
        self.assertTrue(self.page.images)

    def test_every_picture_and_zoom_target_exists(self):
        for img, sources in self.page.images:
            self.assertIsNotNone(local(img["src"]), img["src"])
            for source in sources:
                self.assertIsNotNone(local(source["srcset"]), source["srcset"])
        for href in self.page.zooms:
            self.assertIsNotNone(local(href), href)

    def test_width_and_height_keep_the_files_shape(self):
        for img, _ in self.page.images:
            width, height = int(img["width"]), int(img["height"])
            file_width, file_height = image_size(local(img["src"]))
            self.assertAlmostEqual(width / height, file_width / file_height, delta=0.01 * file_width / file_height,
                                   msg=img["src"])

    def test_a_webp_copy_matches_its_fallback_and_is_lighter(self):
        for img, sources in self.page.images:
            for source in sources:
                self.assertEqual(source.get("type"), "image/webp", source)
                self.assertNotIn(",", source["srcset"], "one file per <source>")
                copy, fallback = local(source["srcset"]), local(img["src"])
                self.assertEqual(copy.read_bytes()[8:12], b"WEBP", copy.name)
                self.assertEqual(image_size(copy), image_size(fallback), copy.name)
                self.assertLess(copy.stat().st_size, fallback.stat().st_size, copy.name)

    def test_the_first_photo_loads_first(self):
        first, rest = self.page.images[0][0], [img for img, _ in self.page.images[1:]]
        self.assertEqual(first.get("fetchpriority"), "high")
        self.assertNotIn("loading", first)
        self.assertNotIn("decoding", first)
        for img in rest:
            self.assertNotIn("fetchpriority", img, img["src"])

    def test_the_photo_grids_load_at_once(self):
        """Both grids can show on the first screen: the second row's top, 881px down on a desktop, is inside a 1080p
        window and a portrait tablet's, so neither row waits to be scrolled to."""
        self.assertEqual(len(self.page.grid_images), 6)
        for img in self.page.grid_images:
            self.assertNotIn("loading", img, img["src"])
            self.assertNotIn("decoding", img, img["src"])

    def test_lazy_pictures_also_decode_off_the_main_thread(self):
        lazy = [img for img, _ in self.page.images if img.get("loading") == "lazy"]
        self.assertTrue(lazy)
        for img, _ in self.page.images:
            self.assertEqual(img.get("loading") == "lazy", img.get("decoding") == "async", img["src"])


if __name__ == "__main__":
    unittest.main()
