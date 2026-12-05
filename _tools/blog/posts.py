"""Load the posts in _blog/: their front matter, their checks and their Markdown."""

from __future__ import annotations

import datetime
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from . import config
from .markdown import MarkdownError, Rendered, render

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KEYS = ("title", "date", "description", "seo_title", "updated", "image", "draft")
REQUIRED = ("title", "date", "description")
IGNORED_FILES = {".DS_Store", "Thumbs.db", "desktop.ini", "Icon\r"}  # Icon<CR>: Finder's custom folder icon
LINKED = ("a symbolic link; git commits the link, not the file, so the live site would not have it: "
          "put the file itself here")
# Characters XML 1.0 forbids (the feed would break for every reader), often pasted from Word or PowerPoint.
CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def clutter(name: str) -> bool:
    """True for what Finder and Windows leave beside files, never the site's: .DS_Store and the like, and the
    ._<name> sidecar in which a Mac keeps a file's extended attributes on exFAT or a network drive."""
    return name in IGNORED_FILES or name.startswith("._")


def leftover(name: str) -> bool:
    """True for what an editor leaves beside a file, never the site's, and what .gitignore ignores: Emacs's x~
    backup, #x# auto-save and .#x lock, and Office's ~$x lock."""
    return name.endswith("~") or (len(name) > 1 and name[0] == name[-1] == "#") or name.startswith((".#", "~$"))


class BuildError(Exception):
    def __init__(self, problems: List[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class Post:
    slug: str
    title: str
    date: datetime.date
    description: str
    source: Path
    rendered: Rendered
    seo_title: Optional[str] = None
    updated: Optional[datetime.date] = None
    image: Optional[str] = None
    draft: bool = False
    body_line: int = 1
    assets: List[str] = field(default_factory=list)

    def __post_init__(self):
        if self.updated is None:
            self.updated = self.date

    @property
    def head_title(self) -> str:
        return (self.seo_title or self.title) + config.TITLE_SUFFIX

    @property
    def path(self) -> str:
        return f"/{config.OUTPUT_DIR}/{self.slug}/"

    @property
    def url(self) -> str:
        return config.SITE + self.path


def nfc(text: str) -> str:
    """Text and names composed, as git on a Mac commits names (core.precomposeunicode): Finder and other Mac apps
    often save an accented name decomposed (e + a combining accent), while a typed link is composed."""
    return unicodedata.normalize("NFC", text)


def read_source(path: Path, name: str) -> str:
    """A source file's text, with its newlines made plain and composed. Raises BuildError naming the file when it
    cannot be read or is not UTF-8."""
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise BuildError([f"{name}: cannot be read ({error.strerror})"])
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        before = data[:error.start]
        line = before.count(b"\n") + before.count(b"\r") - before.count(b"\r\n") + 1
        raise BuildError([f"{name}: line {line}: the file is not saved as UTF-8; save it again as UTF-8"])
    return nfc(text.replace("\r\n", "\n").replace("\r", "\n"))


def _value(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'" and raw[0] not in raw[1:-1]:
        return raw[1:-1]
    return raw


def _date(name: str, raw: str, problems: List[str]) -> Optional[datetime.date]:
    if not DATE.fullmatch(raw):
        problems.append(f"{name} must be written YYYY-MM-DD, as 2026-12-05 (it is {raw!r})")
        return None
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        problems.append(f"{name} {raw} is not a real date")
        return None


def load_post(path: Path) -> Post:
    """Read and check one post. Raises BuildError listing everything wrong with it."""
    path = Path(path)
    name = path.name
    problems: List[str] = []
    slug = path.stem
    if not SLUG.fullmatch(slug):  # match() would let a name end in a newline: $ matches before one
        problems.append("the file name is the post's address: use lowercase letters, digits and single hyphens, "
                        "as mint-clove-saunf.md")

    try:
        text = read_source(path, name)
    except BuildError as error:
        raise BuildError(error.problems + [f"{name}: {p}" for p in problems])
    if text.startswith("﻿"):
        text = text[1:]
    lines = text.split("\n")
    for number, line in enumerate(lines, start=1):
        if CONTROL.search(line):
            problems.append(f"line {number}: a control character (often pasted from Word or PowerPoint); "
                            f"retype the line")
    if not lines or lines[0].strip() != "---":
        raise BuildError([f"{name}: start with front matter: a line of ---, then title, date and description, "
                          f"then another line of ---"] + [f"{name}: {p}" for p in problems])
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise BuildError([f"{name}: the front matter never closes: add a line of --- after it"])

    fields = {}
    for number in range(1, end):
        line = lines[number]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            problems.append(f"line {number + 1}: front matter lines read key: value")
            continue
        key, raw = line.split(":", 1)
        key = key.strip()
        if key not in KEYS:
            problems.append(f"line {number + 1}: unknown key {key!r} (known: {', '.join(KEYS)})")
            continue
        if key in fields:
            problems.append(f"line {number + 1}: {key} is set twice")
            continue
        fields[key] = _value(raw)

    for key in REQUIRED:
        if not fields.get(key):
            problems.append(f"{key} is required in the front matter")

    date = _date("date", fields["date"], problems) if fields.get("date") else None
    updated = _date("updated", fields["updated"], problems) if fields.get("updated") else None
    if date and updated and updated < date:
        problems.append("updated is earlier than date")

    description = fields.get("description", "")
    if len(description) > config.MAX_DESCRIPTION:
        problems.append(f"description is {len(description)} characters; keep it to {config.MAX_DESCRIPTION}")

    draft_raw = fields.get("draft", "false").lower()
    if draft_raw not in ("true", "false"):
        problems.append("draft is true or false")

    title = fields.get("title", "")
    seo_title = fields.get("seo_title") or None
    head = (seo_title or title) + config.TITLE_SUFFIX
    if title and len(head) > config.MAX_HEAD_TITLE:
        most = config.MAX_HEAD_TITLE - len(config.TITLE_SUFFIX)
        fix = f"shorten seo_title to {most}" if seo_title else f"add a seo_title of {most}"
        problems.append(f"the head's title, {head!r}, is {len(head)} characters; keep it to "
                        f"{config.MAX_HEAD_TITLE}: {fix} characters or fewer")

    body_line = end + 2
    rendered = None
    try:
        rendered = render("\n".join(lines[end + 1:]))
    except MarkdownError as error:
        problems.append(f"line {body_line + error.line - 1}: {error.message}")

    if problems:
        raise BuildError([f"{name}: {p}" for p in problems])

    return Post(slug=slug, title=title, date=date, description=description, source=path, rendered=rendered,
                seo_title=seo_title, updated=updated, image=fields.get("image") or None,
                draft=draft_raw == "true", body_line=body_line)


def _assets(folder: Path, problems: List[str]) -> List[str]:
    """The files in a post's folder, as composed paths inside it. A link is reported, never followed."""
    if folder.is_symlink() or not folder.is_dir():
        return []
    found = []
    for here, dirs, names in os.walk(folder):
        base = Path(here)
        linked = [d for d in dirs if (base / d).is_symlink()]
        for name in linked:
            dirs.remove(name)  # os.walk lists a linked folder; never enter it
        for name in linked + names:
            path = base / name
            if clutter(name) or leftover(name) or name.startswith("."):
                continue
            rel = nfc(path.relative_to(folder).as_posix())
            if path.is_symlink():
                problems.append(f"{config.SOURCE_DIR}/{folder.name}/{rel}: {LINKED}")
            elif path.is_file():
                found.append(rel)
    return sorted(found)


def load_posts(root: Path, drafts: bool = False) -> List[Post]:
    """Every post in <root>/_blog, newest first. Drafts only when asked for."""
    source = Path(root) / config.SOURCE_DIR
    if source.is_symlink():
        raise BuildError([f"{config.SOURCE_DIR}: {LINKED}"])
    if not source.is_dir():
        return []
    posts: List[Post] = []
    problems: List[str] = []
    files: List[Path] = []
    folders: List[Path] = []
    stems = set()
    for path in sorted(source.iterdir()):
        name = path.name
        if clutter(name) or leftover(name):
            # What editors and the Mac leave beside a file, never a post, and git ignores: Finder's ._x.md and
            # .DS_Store, Emacs's .#x.md lock, #x.md# auto-save and x.md~ backup, Office's ~$x.
            continue
        if name.startswith("."):
            if name.lower().endswith(".md"):
                problems.append(f"{config.SOURCE_DIR}/{name}: a name starting with . is hidden only in Finder: git "
                                f"commits it like any other, and the repository is public; rename it, or move it "
                                f"out of the repository")
            continue  # a folder or a setting of the writer's own: .gitignore, .obsidian
        is_dir = path.is_dir() and not path.is_symlink()
        if not is_dir and path.suffix.lower() == ".md":
            stems.add(path.stem)
        if path.is_symlink():
            problems.append(f"{config.SOURCE_DIR}/{name}: {LINKED}")
        elif is_dir:
            folders.append(path)
        elif name.lower() == "readme.md":
            continue
        elif not path.is_file():
            problems.append(f"{config.SOURCE_DIR}/{name}: not a file")
        elif path.suffix == ".md":
            files.append(path)
        elif path.suffix.lower() == ".md":
            problems.append(f"{config.SOURCE_DIR}/{name}: name it {path.stem}.md, with .md in lower case")
        else:
            problems.append(f"{config.SOURCE_DIR}/{name}: only posts go here, each named <slug>.md (.md in lower "
                            f"case), with its pictures in <slug>/; rename it, or move it out of {config.SOURCE_DIR}/")
    for path in files:
        try:
            post = load_post(path)
        except BuildError as error:
            problems.extend(error.problems)
            continue
        post.assets = _assets(source / post.slug, problems)
        posts.append(post)
    for folder in folders:
        if folder.name not in stems:
            problems.append(f"{config.SOURCE_DIR}/{folder.name}/: a folder with no post {folder.name}.md")
    if problems:
        raise BuildError(problems)
    posts = [p for p in posts if drafts or not p.draft]
    return sorted(posts, key=lambda p: (-p.date.toordinal(), p.slug))
