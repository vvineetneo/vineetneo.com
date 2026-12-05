"""python3 _tools/build.py [--drafts] [--check]"""

from __future__ import annotations

import argparse
import os
import shlex
import sys
from pathlib import Path, PurePosixPath
from typing import Collection, Dict, List, Optional, Tuple

from . import config
from .posts import BuildError, clutter, nfc
from .site import build, case_renames, exact_file, first_link, owned_files

ROOT = Path(__file__).resolve().parents[2]
ROOT_FILES = ("index.html", "404.html", "sitemap.xml", "robots.txt")  # what every build writes outside blog/


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")


def _remove_empty_dirs(folder: Path) -> None:
    """Remove folders under (and including) folder that hold nothing, or only Finder and Windows clutter. A linked
    folder is never entered."""
    if folder.is_symlink() or not folder.is_dir():
        return
    for here, _, _ in os.walk(folder, topdown=False):
        path = Path(here)
        children = list(path.iterdir())
        if all(clutter(child.name) and child.is_file() and not child.is_symlink() for child in children):
            for child in children:
                child.unlink(missing_ok=True)  # on exFAT a ._ sidecar goes with its file
            path.rmdir()


def _changed(root: Path, files: Dict[str, bytes], links: Collection[str]) -> List[str]:
    """The built files whose copy on disk is missing, differs, or sits at or under a symbolic link."""
    def linked(path: str) -> bool:
        return any(path == link or path.startswith(link + "/") for link in links)
    return sorted(path for path, data in files.items()
                  if linked(path) or not exact_file(root, path) or (root / path).read_bytes() != data)


def _moves_back(renames: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """The renames that give each file git's case again, a folder before what is in it, each said once."""
    moves: List[Tuple[str, str]] = []
    for old, new in renames:
        old_parts, new_parts = old.split("/"), new.split("/")
        for number, (was, now) in enumerate(zip(old_parts, new_parts)):
            move = ("/".join(old_parts[:number] + [now]), "/".join(old_parts[:number + 1]))
            if was != now and move not in moves:
                moves.append(move)
    return moves


def _report_case(renames: List[Tuple[str, str]], err, built: Optional[Collection[str]]) -> bool:
    """Say how to make git and the disk agree on each name's case. True when there was anything to say.

    `built` is the files this build writes, or None when it stopped. The build decides the names of what it writes
    (blog/, index.html, 404.html, sitemap.xml, robots.txt), and gives the disk its case when it writes: git is told
    to take the build's name when it has another. In _blog/ the disk's name is the one to commit, as the build read
    it (a name it refused is among its own problems, said above). When it stopped, those wait for a build that
    runs. Elsewhere either name may be the one meant, so both ways are offered."""
    ours: List[Tuple[str, str]] = []
    others: List[Tuple[str, str]] = []
    names = {nfc(path).lower(): path for path in (built if built is not None else ROOT_FILES)}
    for old, new in renames:
        right = names.get(new.lower())
        if right is not None or new.lower().startswith(config.OUTPUT_DIR + "/"):
            if built is not None and right is not None and old != right:
                ours.append((old, right))
        elif new.startswith(config.SOURCE_DIR + "/"):
            if built is not None:  # a build that ran accepted every file in _blog/ under its name on disk
                ours.append((old, new))
        else:
            others.append((old, new))
    if ours:
        print("git still has these files in their old case (on a Mac it misses a rename that changes only case), so "
              "the live site, which is case-sensitive, would not find them. Run, then commit:", file=err)
        for old, new in ours:
            print(f"  git mv -- {shlex.quote(old)} {shlex.quote(new)}", file=err)
    if others:
        print("git and the disk spell these names in a different case (on a Mac git misses a rename that changes "
              "only case), and the live site has git's. Either give them git's case again:", file=err)
        for now, was in _moves_back(others):
            print(f"  mv -- {shlex.quote(now)} {shlex.quote(was)}", file=err)
        print("or keep the new case: make every page that links them use it, then run, and commit:", file=err)
        for old, new in others:
            print(f"  git mv -- {shlex.quote(old)} {shlex.quote(new)}", file=err)
    return bool(ours or others)


def _give_case(root: Path, rel: str) -> None:
    """Rename each part of rel that the disk spells in another case to rel's spelling. Writing over a file keeps
    the case its name has on a Mac's disk, so a homepage renamed Index.html would stay so, and the case-sensitive
    live site would not serve it at /. On a case-sensitive disk another case is another file, and is left alone."""
    folder = root
    for part in PurePosixPath(rel).parts:
        try:
            names = os.listdir(folder)
        except OSError:
            return
        if nfc(part) not in {nfc(name) for name in names}:
            same = [name for name in names if nfc(name).lower() == nfc(part).lower()]
            if len(same) != 1 or not os.path.lexists(folder / part):
                return
            os.rename(folder / same[0], folder / part)
        folder = folder / part


def _write_teasers(folder: Path, teasers: Dict[str, bytes]) -> None:
    """Write the Substack teasers and remove the old ones. As in blog/, a link is removed, never written through
    (only the link: what it points at is left alone)."""
    if folder.is_symlink():
        folder.unlink()
    if not teasers and not folder.is_dir():
        return
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*-substack.html"):
        if clutter(old.name):
            continue  # a ._ sidecar is the Mac's, and on exFAT it goes with its file
        if old.is_symlink() or old.name not in teasers:
            old.unlink()
    for name, data in teasers.items():
        (folder / name).write_bytes(data)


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
        _report_case(case_renames(root), err, None)  # a name outside blog/ is often why a link points at nothing
        return 1

    owned = owned_files(root)
    # A link where the build writes is removed, never written through: git would commit the link, not the file.
    links = {link for link in (first_link(root, path) for path in owned | set(result.files)) if link}
    stale = sorted((owned - set(result.files)) | links)
    changed = _changed(root, result.files, links)

    if args.check:
        if changed or stale:
            print("Out of date; run python3 _tools/build.py:", file=err)
            for path in changed:
                print("  would write " + path, file=err)
            for path in stale:
                print(("  would remove the link " if path in links else "  would remove ") + path, file=err)
        renamed = _report_case(case_renames(root), err, result.files)
        if changed or stale or renamed:
            return 1
        print(f"Up to date ({_count(len(result.posts), 'post')}).", file=out)
        return 0

    # Remove before writing: on a Mac's case-insensitive disk, writing photo.jpg and then removing a stale
    # Photo.JPG would delete the new file.
    for path in stale:
        (root / path).unlink()
    _remove_empty_dirs(root / config.OUTPUT_DIR)
    changed = _changed(root, result.files, ())
    for path in changed:
        _give_case(root, path)
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(result.files[path])

    _write_teasers(root / config.TEASER_DIR, result.teasers)

    drafts = sum(1 for p in result.posts if p.draft)
    print(f"Built {_count(len(result.posts) - drafts, 'post')}" + (f" and {_count(drafts, 'draft')}" if drafts else "")
          + f": {_count(len(changed), 'file')} written, {len(stale)} removed.", file=out)
    if drafts:
        print("This build has drafts in it: do not commit it. Run python3 _tools/build.py before committing.", file=out)
    for post in result.posts:
        print(f"  {post.path}  teaser: {config.TEASER_DIR}/{post.slug}-substack.html", file=out)
    if _report_case(case_renames(root), err, result.files):  # after writing: the build may have changed a case
        return 1
    return 0
