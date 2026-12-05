"""python3 _tools/build.py [--drafts] [--check]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import config
from .posts import IGNORED_FILES, BuildError
from .site import build, exact_file, owned_files

ROOT = Path(__file__).resolve().parents[2]


def _remove_empty_dirs(folder: Path) -> None:
    """Remove folders under (and including) folder that hold nothing, or only Finder and Windows clutter."""
    if not folder.is_dir():
        return
    for path in sorted([*folder.rglob("*"), folder], key=lambda p: len(p.parts), reverse=True):
        if not path.is_dir():
            continue
        children = list(path.iterdir())
        if all(child.is_file() and child.name in IGNORED_FILES for child in children):
            for child in children:
                child.unlink()
            path.rmdir()


def main(argv: Optional[List[str]] = None, root: Optional[Path] = None, out=None, err=None) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    parser = argparse.ArgumentParser(prog="build.py", description="Build the blog on vineetneo.com.")
    parser.add_argument("--drafts", action="store_true", help="also build draft posts, to preview them (never commit)")
    parser.add_argument("--check", action="store_true", help="change nothing; fail if the built files are out of date")
    args = parser.parse_args(argv)
    root = Path(root or ROOT)

    try:
        result = build(root, drafts=args.drafts)
    except BuildError as error:
        print("The build stopped; nothing was written:", file=err)
        for problem in error.problems:
            print("  " + problem, file=err)
        return 1

    stale = sorted(owned_files(root) - set(result.files))
    changed = sorted(path for path, data in result.files.items()
                     if not exact_file(root, path) or (root / path).read_bytes() != data)

    if args.check:
        if changed or stale:
            print("Out of date; run python3 _tools/build.py:", file=err)
            for path in changed:
                print("  would write " + path, file=err)
            for path in stale:
                print("  would remove " + path, file=err)
            return 1
        print(f"Up to date ({len(result.posts)} posts).", file=out)
        return 0

    # Remove before writing: on a Mac's case-insensitive disk, writing photo.jpg and then removing a stale
    # Photo.JPG would delete the new file.
    for path in stale:
        (root / path).unlink()
    _remove_empty_dirs(root / config.OUTPUT_DIR)
    changed = sorted(path for path, data in result.files.items()
                     if not exact_file(root, path) or (root / path).read_bytes() != data)
    for path in changed:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(result.files[path])

    teasers = root / config.TEASER_DIR
    if result.teasers or teasers.is_dir():
        teasers.mkdir(parents=True, exist_ok=True)
        for old in teasers.glob("*-substack.html"):
            if old.name not in result.teasers:
                old.unlink()
        for name, data in result.teasers.items():
            (teasers / name).write_bytes(data)

    drafts = sum(1 for p in result.posts if p.draft)
    print(f"Built {len(result.posts) - drafts} posts" + (f" and {drafts} drafts" if drafts else "") +
          f": {len(changed)} files written, {len(stale)} removed.", file=out)
    if drafts:
        print("This build has drafts in it: do not commit it. Run python3 _tools/build.py before committing.", file=out)
    for post in result.posts:
        print(f"  {post.path}  teaser: {config.TEASER_DIR}/{post.slug}-substack.html", file=out)
    return 0
