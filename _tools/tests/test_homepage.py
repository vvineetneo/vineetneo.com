"""The homepage, which is written by hand: its pictures (every file is there, every <img> carries its size, the load
hints stay where they belong), the drone that stands in for the pointer, and the landmarks, targets and focus a visitor
on a keyboard, a screen reader or a high-contrast theme relies on."""

import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog.images import image_size  # noqa: E402
from blog.pages import NAV_END, NAV_START, inject_nav, inject_posts  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


class Pictures(HTMLParser):
    """Each <img> with its attributes, the <source> elements of its <picture> and the zoom link around it; and the
    <img> elements inside a photo grid (a <div class="grid">)."""

    def __init__(self):
        super().__init__()
        self.images, self.zooms, self.grid_images, self.picture_links = [], [], [], set()
        self._sources, self._picture, self._divs, self._links = [], False, [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "div":
            self._divs.append((a.get("class") or "").split())
        if tag == "a":
            self._links.append(tuple((a.get("class") or "").split()))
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
            if self._links:
                self.picture_links.add(self._links[-1])

    def handle_endtag(self, tag):
        if tag == "picture":
            self._picture, self._sources = False, []
        elif tag == "div" and self._divs:
            self._divs.pop()
        elif tag == "a" and self._links:
            self._links.pop()


def homepage():
    parser = Pictures()
    parser.feed(source())
    return parser


def source():
    return (ROOT / "index.html").read_text(encoding="utf-8")


def stylesheet():
    """The homepage's own <style> (the build's nav styles come after it, in their own region)."""
    return re.search(r"<style>(.*?)</style>", source(), re.S).group(1)


def script():
    """The inline script: the zoom and the drone (the JSON-LD script has a type and is not matched)."""
    return re.search(r"<script>(.*?)</script>", source(), re.S).group(1)


def css_rules(css):
    """(media, selectors, declarations) for each rule, in order: media is the enclosing @media prelude, or None; the
    declarations are a dict with spaces taken out of each value ("none!important")."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules, preludes, start = [], [], 0
    for i, ch in enumerate(css):
        if ch == "{":
            preludes.append(" ".join(css[start:i].split()))
        elif ch == "}" and preludes:
            prelude = preludes.pop()
            if not prelude.startswith("@"):
                declarations = {}
                for declaration in css[start:i].split(";"):
                    if ":" in declaration:
                        name, value = declaration.split(":", 1)
                        declarations[name.strip()] = "".join(value.split())
                media = preludes[-1].replace(" ", "") if preludes else None
                rules.append((media, [" ".join(s.split()) for s in prelude.split(",")], declarations))
        else:
            continue
        start = i + 1
    return rules


def rule(selector, media=None):
    """The declarations of the one rule that lists this selector, outside any @media unless one is given."""
    found = [d for m, selectors, d in css_rules(stylesheet()) if m == media and selector in selectors]
    if len(found) != 1:
        raise AssertionError(f"{len(found)} rules for {selector} ({media})")
    return found[0]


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


class Pointer(unittest.TestCase):
    """The drone stands in for the system's pointer only where it can: a mouse or a pen, a canvas to draw on, and
    neither forced colours nor reduced motion. Its behaviour in a browser was measured over CDP; these check the code
    that gives it."""

    def test_forced_colours_and_reduced_motion_put_the_system_pointer_back(self):
        """In forced colours (Windows High Contrast) the dot loses its fill and its ring, and on a dark theme the
        drone's black lines vanish too, so a mouse user is left with no pointer at all. The stylesheet itself puts the
        pointer back and hides the drone, for forced colours and for reduced motion, the moment either is switched
        on."""
        for feature in ("forced-colors:active", "prefers-reduced-motion:reduce"):
            hidden = reverted = False
            for media, selectors, declarations in css_rules(stylesheet()):
                if media is None or feature not in media:
                    continue
                if {"#drone", "#dot", "#trail"} <= set(selectors) and declarations.get("display") == "none!important":
                    hidden = True
                if {"html.drone-on", "html.drone-on *"} <= set(selectors) \
                        and declarations.get("cursor") == "revert!important":
                    reverted = True
            self.assertTrue(hidden, f"#drone, #dot and #trail are not hidden under {feature}")
            self.assertTrue(reverted, f"the system pointer is not put back under {feature}")

    def test_the_script_follows_each_preference_as_it_changes(self):
        """The script, not only the stylesheet, stands the drone down: it reads forced colours as well as reduced
        motion and the kind of pointer, and follows each as it changes, never a value read once at load."""
        code = script()
        for query in ("(hover: hover) and (pointer: fine)", "(prefers-reduced-motion: reduce)",
                      "(forced-colors: active)"):
            self.assertIn(f"matchMedia('{query}')", code)
        self.assertNotRegex(code, r"matchMedia\('[^']*'\)\.matches", "a preference read once at load")
        self.assertIn("'change'", code)

    def test_a_pen_moves_the_drone_and_only_touch_is_ignored(self):
        """With the system pointer hidden, a pen that the drone ignores leaves no pointer at all. A finger has no
        hovering pointer to replace, so touch is the one kind left out."""
        self.assertEqual(re.findall(r"pointerType\s*([!=]==?)\s*'(\w+)'", script()), [("===", "touch")])


class Targets(unittest.TestCase):
    def test_a_caption_link_clears_the_picture_link_above_it(self):
        """WCAG 2.5.8: a 24px circle centred on the caption link "ROUN 1015 drone" (13px tall at 11px Verdana) must
        not reach the picture link above it, which opens the zoom rather than going where the caption goes. Measured
        in Chrome at 1280 and 375px: with a 4px margin the link's centre sat 11.5px below the picture; at 6px it is
        13.5px. A larger caption or a smaller margin needs measuring again."""
        caption = rule("figcaption")
        self.assertEqual((caption["font-size"], caption["line-height"]), ("11px", "1.5"))
        self.assertGreaterEqual(int(caption["margin-top"].rstrip("px")), 6)


class Landmarks(unittest.TestCase):
    def test_main_holds_the_content(self):
        """Screen readers jump to the content by its landmark. <main> sits inside #page, so the layout is the same, and
        holds every paragraph and picture; the name and the build's nav stay above it (test_repo checks the nav)."""
        class Main(HTMLParser):
            def __init__(self):
                super().__init__()
                self.depth, self.mains, self.outside, self.parents = 0, 0, [], []

            def handle_starttag(self, tag, attrs):
                if tag == "main":
                    self.mains += 1
                    self.parents.append(self.page)
                if tag == "div" and dict(attrs).get("id") == "page":
                    self.page = True
                if tag == "main" or self.depth:
                    self.depth += tag not in ("img", "source", "br", "hr")
                elif tag in ("p", "img", "figure"):
                    self.outside.append(tag)

            def handle_endtag(self, tag):
                if self.depth and tag not in ("img", "source", "br", "hr"):
                    self.depth -= 1

        parser = Main()
        parser.page = False
        parser.feed(source())
        self.assertEqual(parser.mains, 1)
        self.assertEqual(parser.parents, [True], "<main> is not inside #page")
        self.assertEqual(parser.outside, [], "paragraphs or pictures outside <main>")

    def test_the_name_nav_and_rule_are_the_header(self):
        """The name, the build's nav region and the pink rule sit in one <header> above <main>, the rule closing it, as
        on the blog's pages (test_site): on the page as it is, and with the nav the build adds once there are posts."""
        for state, page in (("no posts", inject_posts(inject_nav(source(), has_posts=False), [])), ("with posts", inject_nav(source(), has_posts=True))):
            with self.subTest(state):
                body = page[page.index("<body>"):]
                self.assertEqual((body.count("<header>"), body.count("</header>")), (1, 1))
                header = body[body.index("<header>"):body.index("</header>")]
                self.assertIn("<h1>Vineet Maliakal</h1>", header)
                self.assertEqual((header.count(NAV_START), header.count(NAV_END)), (1, 1))
                self.assertEqual(header.count('id="nav"'), int(state == "with posts"))
                self.assertTrue(header.rstrip().endswith("<hr>"), "the pink rule closes the header")
                self.assertLess(body.index("</header>"), body.index("<main>"))
                self.assertNotIn("<h1", body[body.index("</header>"):])

    def test_every_word_sits_in_a_landmark(self):
        """A screen reader that moves by landmark skips whatever sits outside one, and axe's 'region' rule reports it.
        The name sits in a <header> (a banner) with the nav and the rule, and the rest in <main>: on the page as it is,
        and with the nav the build adds once there are posts. Hidden things are skipped: the closed dialog and the
        drone."""
        void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
        sectioning = {"article", "aside", "main", "nav", "section"}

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
                hidden = tag in ("script", "style", "dialog") or a.get("aria-hidden") == "true"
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

        for state, page in (("no posts", inject_posts(inject_nav(source(), has_posts=False), [])), ("with posts", inject_nav(source(), has_posts=True))):
            parser = Outside()
            parser.feed(page)
            self.assertEqual(parser.found, [], f"outside every landmark ({state})")

    def test_zoom_links_say_they_open_a_dialog(self):
        """A zoom link opens a dialog only when the script has given it one (showModal), so the script, not the markup,
        says so: without the script the link simply goes to the picture."""
        code = script()
        branch = code[code.index("d.showModal) {"):code.index("/* the pointer")]
        self.assertIn("a.setAttribute('aria-haspopup', 'dialog')", branch)
        self.assertNotIn("aria-haspopup", source().replace(code, ""))


class Focus(unittest.TestCase):
    def test_keyboard_focus_looks_like_hover(self):
        """A link focused from the keyboard takes the pink hover look, with a dotted ring as browsers drew it, so
        keyboard and mouse users see the same page (Safari draws no ring of its own on links by default)."""
        hover, focus = rule("a:hover"), rule("a:focus-visible")
        self.assertEqual({k: focus.get(k) for k in hover}, hover)
        self.assertEqual(focus["outline"], "1pxdotted#111")
        order = [s for _, selectors, _ in css_rules(stylesheet()) for s in selectors]
        self.assertGreater(order.index("a:focus-visible"), order.index("a:visited"), "a:visited's colour would win")

    def test_forced_colours_keep_a_solid_ring_and_the_underline(self):
        """In forced colours (Windows High Contrast) the pink fill becomes the system background, which left a focused
        text link only the 1px dotted ring, and no underline: weaker than the browser's own ring (measured in Chrome,
        'AMOS Aerospace' changed 242 pixels on focus, against 530 with the browser's ring). There the ring is 2px solid,
        in the system's colour, and the underline stays."""
        forced = "@media(forced-colors:active)"
        self.assertEqual(rule("a:focus-visible", forced), {"outline": "2pxsolid", "text-decoration": "underline"})
        order = [(m, s) for m, selectors, _ in css_rules(stylesheet()) for s in selectors]
        self.assertGreater(order.index((forced, "a:focus-visible")), order.index((None, "a:focus-visible")),
                           "the plain rule would win")

    def test_a_picture_link_gets_a_ring_not_a_fill(self):
        """Links that hold a picture drop the pink fill on hover; under keyboard focus they drop it too and get a solid
        ring around the picture. Every class of link that holds a picture is in both rules, a new one too."""
        classes = {c for link in homepage().picture_links for c in link}
        self.assertTrue(classes, "no picture links found")
        for c in classes:
            self.assertEqual(rule(f"a.{c}:hover"), {"background": "none"})
            self.assertEqual(rule(f"a.{c}:focus-visible"),
                             {"background": "none", "outline": "2pxsolid#111", "outline-offset": "2px"})
        self.assertTrue(all(link for link in homepage().picture_links), "a picture link with no class")


class WhatHeBelieves(unittest.TestCase):
    def test_the_page_opens_on_what_he_believes(self):
        """Under the pink rule, before anything about his work: one line he believes, in his own words."""
        main = source().split("<main>", 1)[1]
        self.assertEqual(re.search(r"<p>(.*?)</p>", main, re.S).group(1), "<i>Half-baked is better than a recipe.</i>")


if __name__ == "__main__":
    unittest.main()
