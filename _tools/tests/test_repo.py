"""Checks on the real repository: the committed output is fresh, and nothing private would be published."""

import io
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog.cli import main  # noqa: E402
from blog.pages import NAV_CSS_END, NAV_CSS_START, NAV_END, NAV_START  # noqa: E402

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

    def test_nothing_private_sits_where_jekyll_publishes(self):
        """GitHub Pages publishes everything except paths with a part starting with _ or ."""
        published = [f for f in repo_files() if not any(p.startswith(("_", ".")) for p in Path(f).parts)]
        for path in published:
            self.assertNotRegex(path, r"\.(md|markdown|py|pyc)$", f"{path} would be published by GitHub Pages")

    def test_no_jekyll_switches(self):
        for name in (".nojekyll", "_config.yml", "Gemfile"):
            self.assertFalse((ROOT / name).exists(), f"{name} changes how GitHub Pages builds the site")


if __name__ == "__main__":
    unittest.main()
