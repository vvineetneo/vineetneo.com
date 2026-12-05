import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog.posts import BuildError, load_post, load_posts  # noqa: E402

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
        for name in ("Mint.md", "mint_clove.md", "-mint.md", "mint--clove.md"):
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


if __name__ == "__main__":
    unittest.main()
