"""python3 _tools/build.py [--drafts] [--check]"""

from __future__ import annotations

import argparse
import os
import shlex
import sys
from pathlib import Path
from typing import Collection, Dict, List, Optional, Tuple

from . import config
from .posts import IGNORED_FILES, BuildError
from .site import build, case_renames, exact_file, first_link, owned_files

ROOT = Path(__file__).resolve().parents[2]


def _remove_empty_dirs(folder: Path) -> None:
    """Remove folders under (and including) folder that hold nothing, or only Finder and Windows clutter. A linked
    folder is never entered."""
    if folder.is_symlink() or not folder.is_dir():
        return
    for here, _, _ in os.walk(folder, topdown=False):
        path = Path(here)
        children = list(path.iterdir())
        if all(child.name in IGNORED_FILES and child.is_file() and not child.is_symlink() for child in children):
            for child in children:
                child.unlink()
            path.rmdir()


def _changed(root: Path, files: Dict[str, bytes], links: Collection[str]) -> List[str]:
    """The built files whose copy on disk is missing, differs, or sits at or under a symbolic link."""
    def linked(path: str) -> bool:
        return any(path == link or path.startswith(link + "/") for link in links)
    return sorted(path for path, data in files.items()
                  if linked(path) or not exact_file(root, path) or (root / path).read_bytes() != data)


def _report_case(renames: List[Tuple[str, str]], err) -> None:
    print("git still has these files in their old case (on a Mac it misses a rename that changes only case), so the "
          "live site, which is case-sensitive, would not find them. Run, then commit:", file=err)
    for old, new in renames:
        print(f"  git mv -- {shlex.quote(old)} {shlex.quote(new)}", file=err)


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
        renames = case_renames(root)  # often the reason a link points at nothing
        if renames:
            _report_case(renames, err)
        return 1

    owned = owned_files(root)
    # A link where the build writes is removed, never written through: git would commit the link, not the file.
    links = {link for link in (first_link(root, path) for path in owned | set(result.files)) if link}
    stale = sorted((owned - set(result.files)) | links)
    changed = _changed(root, result.files, links)

    if args.check:
        renames = case_renames(root)
        if changed or stale:
            print("Out of date; run python3 _tools/build.py:", file=err)
            for path in changed:
                print("  would write " + path, file=err)
            for path in stale:
                print(("  would remove the link " if path in links else "  would remove ") + path, file=err)
        if renames:
            _report_case(renames, err)
        if changed or stale or renames:
            return 1
        print(f"Up to date ({len(result.posts)} posts).", file=out)
        return 0

    # Remove before writing: on a Mac's case-insensitive disk, writing photo.jpg and then removing a stale
    # Photo.JPG would delete the new file.
    for path in stale:
        (root / path).unlink()
    _remove_empty_dirs(root / config.OUTPUT_DIR)
    changed = _changed(root, result.files, ())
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
    renames = case_renames(root)  # after writing: the build itself may have changed a name's case
    if renames:
        _report_case(renames, err)
        return 1
    return 0
