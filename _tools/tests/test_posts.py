import datetime
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog.posts import BuildError, clutter, load_post, load_posts  # noqa: E402

GOOD = """---
title: Mint, clove, saunf, paan
date: 2026-12-05
description: How a cigarette filter rebuilt the paan counter.
---

First paragraph.

## A heading

Second paragraph.
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        (self.root / "_blog").mkdir()

    def tearDown(self):
        self.dir.cleanup()

    def write(self, name, text):
        path = self.root / "_blog" / name
        path.write_text(text, encoding="utf-8")
        return path

    def problems(self, name, text):
        path = self.write(name, text)
        with self.assertRaises(BuildError) as caught:
            load_post(path)
        return "\n".join(caught.exception.problems)


class Loading(Base):
    def test_good_post(self):
        post = load_post(self.write("mint-clove.md", GOOD))
        self.assertEqual(post.slug, "mint-clove")
        self.assertEqual(post.title, "Mint, clove, saunf, paan")
        self.assertEqual(post.date, datetime.date(2026, 12, 5))
        self.assertEqual(post.updated, post.date)
        self.assertFalse(post.draft)
        self.assertEqual(post.head_title, "Mint, clove, saunf, paan · Vineet Maliakal")
        self.assertEqual(post.url, "https://vineetneo.com/blog/mint-clove/")
        self.assertIn('<h2 id="a-heading">A heading</h2>', post.rendered.html)

    def test_optional_fields(self):
        text = GOOD.replace("---\n\n", "seo_title: Paan flavours\nupdated: 2026-12-07\nimage: cover.jpg\n"
                                      "draft: true\n---\n\n", 1)
        post = load_post(self.write("x.md", text))
        self.assertEqual(post.head_title, "Paan flavours · Vineet Maliakal")
        self.assertEqual(post.updated, datetime.date(2026, 12, 7))
        self.assertEqual(post.image, "cover.jpg")
        self.assertTrue(post.draft)

    def test_quoted_values(self):
        text = GOOD.replace("title: Mint, clove, saunf, paan", 'title: "Mint: a story"')
        self.assertEqual(load_post(self.write("x.md", text)).title, "Mint: a story")


class Checks(Base):
    def test_missing_front_matter(self):
        self.assertIn("front matter", self.problems("x.md", "Just text"))

    def test_unclosed_front_matter(self):
        self.assertIn("never closes", self.problems("x.md", "---\ntitle: x\n"))

    def test_required_fields(self):
        found = self.problems("x.md", "---\ntitle: x\n---\n\nBody")
        self.assertIn("date", found)
        self.assertIn("description", found)

    def test_unknown_key(self):
        self.assertIn("tags", self.problems("x.md", GOOD.replace("---\n\n", "tags: a\n---\n\n", 1)))

    def test_duplicate_key(self):
        self.assertIn("twice", self.problems("x.md", GOOD.replace("---\n\n", "title: again\n---\n\n", 1)))

    def test_bad_dates(self):
        for date in ("2026-13-01", "2026-02-30", "5 Dec 2026", "2026-1-5"):
            self.assertIn("date", self.problems("x.md", GOOD.replace("2026-12-05", date)), date)

    def test_updated_before_date(self):
        self.assertIn("updated", self.problems("x.md", GOOD.replace("---\n\n", "updated: 2026-12-01\n---\n\n", 1)))

    def test_long_description(self):
        self.assertIn("155", self.problems("x.md", GOOD.replace("How a cigarette", "x" * 150 + " How")))

    def test_description_at_the_limit_passes(self):
        load_post(self.write("x.md", GOOD.replace("How a cigarette filter rebuilt the paan counter.", "x" * 155)))

    def test_long_head_title(self):
        title = "A title that is long enough to push the head past sixty"
        found = self.problems("x.md", GOOD.replace("Mint, clove, saunf, paan", title))
        self.assertIn("seo_title", found)

    def test_head_title_at_the_limit_passes(self):
        title = "x" * (60 - len(" · Vineet Maliakal"))
        load_post(self.write("x.md", GOOD.replace("Mint, clove, saunf, paan", title)))

    def test_bad_slug(self):
        for name in ("Mint.md", "mint_clove.md", "-mint.md", "mint--clove.md", "mint\n.md"):
            self.assertIn("file name", self.problems(name, GOOD), name)

    def test_bad_draft_value(self):
        self.assertIn("draft", self.problems("x.md", GOOD.replace("---\n\n", "draft: yes\n---\n\n", 1)))

    def test_markdown_errors_carry_the_file_line(self):
        found = self.problems("x.md", GOOD + "\n# Second title\n")
        self.assertIn("x.md: line 13", found)


class Folder(Base):
    def test_published_only_newest_first(self):
        self.write("older.md", GOOD.replace("2026-12-05", "2025-01-02"))
        self.write("newer.md", GOOD)
        self.write("wip.md", GOOD.replace("---\n\n", "draft: true\n---\n\n", 1))
        self.write("README.md", "# How to write a post")
        self.assertEqual([p.slug for p in load_posts(self.root)], ["newer", "older"])
        self.assertEqual([p.slug for p in load_posts(self.root, drafts=True)], ["newer", "wip", "older"])

    def test_problems_from_every_post_are_reported_together(self):
        self.write("a.md", "no front matter")
        self.write("b.md", "no front matter either")
        with self.assertRaises(BuildError) as caught:
            load_posts(self.root)
        self.assertEqual(len(caught.exception.problems), 2)

    def test_asset_folder_without_a_post(self):
        (self.root / "_blog" / "orphan").mkdir()
        with self.assertRaises(BuildError) as caught:
            load_posts(self.root)
        self.assertIn("orphan", caught.exception.problems[0])

    def test_assets_are_listed(self):
        self.write("mint.md", GOOD)
        folder = self.root / "_blog" / "mint"
        (folder / "sub").mkdir(parents=True)
        (folder / "a.jpg").write_bytes(b"x")
        (folder / "sub" / "b.png").write_bytes(b"x")
        (folder / ".DS_Store").write_bytes(b"x")
        post = load_posts(self.root)[0]
        self.assertEqual(sorted(post.assets), ["a.jpg", "sub/b.png"])

    def test_no_folder_at_all(self):
        self.assertEqual(load_posts(self.root / "missing"), [])



class ReviewFixes(Base):
    def test_values_that_only_start_and_end_with_quotes_stay_whole(self):
        for title in ('"Done" is better than "perfect"', "'Kept' is not 'sold'"):
            post = load_post(self.write("x.md", GOOD.replace("Mint, clove, saunf, paan", title)))
            self.assertEqual(post.title, title)

    def test_control_characters_are_refused_with_their_line(self):
        found = self.problems("x.md", GOOD.replace("Second paragraph.", "Second\x0bparagraph."))
        self.assertIn("x.md: line 11", found)
        self.assertIn("control character", found)
        found = self.problems("x.md", GOOD.replace("Mint, clove", "Mint,\x0c clove"))
        self.assertIn("line 2", found)


NFC_NAME = "caf\u00e9.jpg"  # as typed, and as git on a Mac commits it
NFD_NAME = "cafe\u0301.jpg"  # as Finder and other Mac apps often save it


class SourceFiles(Base):
    """What sits in _blog/ on a Mac: dot-files, other encodings, odd extensions, links, decomposed names."""

    def load_problems(self):
        with self.assertRaises(BuildError) as caught:
            load_posts(self.root)
        return "\n".join(caught.exception.problems)

    def test_dot_files_are_not_posts(self):
        self.write("x.md", GOOD)
        (self.root / "_blog" / "._x.md").write_bytes(b"\x00\x05\x16\x07\x00\x02\x00\x00\xb0")  # AppleDouble
        (self.root / "_blog" / "._README.md").write_bytes(b"\x00\x05\x16\x07\xb0")
        (self.root / "_blog" / ".#x.md").symlink_to("someone@mac.local.4242:1764900000")  # Emacs's lock
        (self.root / "_blog" / ".obsidian").mkdir()
        self.assertEqual([p.slug for p in load_posts(self.root)], ["x"])

    def test_a_post_not_saved_as_utf8_names_its_file_and_line(self):
        path = self.root / "_blog" / "cafe-notes.md"
        path.write_bytes(GOOD.replace("Second paragraph.", "Café “notes”.").encode("cp1252"))
        with self.assertRaises(BuildError) as caught:
            load_post(path)
        found = "\n".join(caught.exception.problems)
        self.assertIn("cafe-notes.md: line 11", found)
        self.assertIn("UTF-8", found)

    def test_an_unreadable_post_names_its_file(self):
        path = self.write("x.md", GOOD)
        path.chmod(0)
        if os.access(path, os.R_OK):
            self.skipTest("this user can read any file")
        with self.assertRaises(BuildError) as caught:
            load_post(path)
        self.assertIn("x.md: cannot be read", "\n".join(caught.exception.problems))

    def test_an_extension_that_is_not_lower_case_md_stops_the_build(self):
        self.write("x.md", GOOD)
        for name in ("y-post.MD", "z-post.Md", "w-post.md.txt", "v-post.markdown"):
            with self.subTest(name=name):
                path = self.write(name, GOOD)
                found = self.load_problems()
                self.assertIn(f"_blog/{name}:", found)
                self.assertIn(".md", found)
                path.unlink()

    def test_editor_leftovers_are_not_posts(self):
        self.write("x.md", GOOD)
        for name in ("x.md~", "#x.md#", "~$x.md", "#notes#"):  # Emacs's backup and auto-save, Office's lock
            self.write(name, GOOD)
        self.assertEqual([p.slug for p in load_posts(self.root)], ["x"])

    def test_a_merge_tools_leftover_is_refused(self):
        self.write("x.md", GOOD)
        self.write("x.md.orig", GOOD)  # git mergetool's backup: git add _blog/ would commit it
        self.assertIn("_blog/x.md.orig: only posts go here", self.load_problems())

    def test_clutter_and_the_readme_are_left_alone(self):
        self.write("x.md", GOOD)
        self.write("README.md", "# How to write a post")
        for name in (".DS_Store", "Thumbs.db", "desktop.ini"):
            (self.root / "_blog" / name).write_bytes(b"x")
        self.assertEqual([p.slug for p in load_posts(self.root)], ["x"])

    def test_clutter_is_what_finder_and_windows_leave(self):
        for name in (".DS_Store", "Thumbs.db", "desktop.ini", "Icon\r", "._index.html", "._.DS_Store", "._newer"):
            self.assertTrue(clutter(name), name)
        for name in ("index.html", ".gitignore", "_x.md", "#x.md#", "x.md~", "~$x.md", ".#x.md"):
            self.assertFalse(clutter(name), name)

    def test_a_post_that_is_a_link_is_refused(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        target = Path(outside.name) / "x.md"
        target.write_text(GOOD, encoding="utf-8")
        (self.root / "_blog" / "x.md").symlink_to(target)
        found = self.load_problems()
        self.assertIn("_blog/x.md: a symbolic link", found)

    def test_links_in_a_post_folder_are_refused(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        (Path(outside.name) / "pic.jpg").write_bytes(b"x")
        self.write("x.md", GOOD)
        folder = self.root / "_blog" / "x"
        folder.mkdir()
        (folder / "pic.jpg").symlink_to(Path(outside.name) / "pic.jpg")
        (folder / "more").symlink_to(outside.name)
        found = self.load_problems()
        self.assertIn("_blog/x/pic.jpg: a symbolic link", found)
        self.assertIn("_blog/x/more: a symbolic link", found)
        self.assertNotIn("more/pic.jpg", found)

    def test_a_post_folder_that_is_a_link_is_refused(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        (Path(outside.name) / "pic.jpg").write_bytes(b"x")
        self.write("x.md", GOOD)
        (self.root / "_blog" / "x").symlink_to(outside.name)
        self.assertIn("_blog/x: a symbolic link", self.load_problems())

    def test_decomposed_asset_names_are_listed_composed(self):
        self.write("x.md", GOOD)
        folder = self.root / "_blog" / "x"
        folder.mkdir()
        (folder / NFD_NAME).write_bytes(b"x")
        if NFD_NAME not in os.listdir(folder):
            self.skipTest("this disk composes names itself")
        self.assertEqual(load_posts(self.root)[0].assets, [NFC_NAME])

    def test_post_text_is_composed(self):
        post = load_post(self.write("x.md", GOOD.replace("Second paragraph.", f"![A cup]({NFD_NAME})")))
        self.assertIn(f'src="{NFC_NAME}"', post.rendered.html)
        self.assertEqual(post.rendered.images[0][0], NFC_NAME)


if __name__ == "__main__":
    unittest.main()
