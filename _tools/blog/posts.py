"""Load the posts in _blog/: their front matter, their checks and their Markdown."""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from . import config
from .markdown import MarkdownError, Rendered, render

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KEYS = ("title", "date", "description", "seo_title", "updated", "image", "draft")
REQUIRED = ("title", "date", "description")
IGNORED_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
# Characters XML 1.0 forbids (the feed would break for every reader), often pasted from Word or PowerPoint.
CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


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


def _value(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'" and raw[0] not in raw[1:-1]:
        return raw[1:-1]
    return raw


def _date(name: str, raw: str, problems: List[str]) -> Optional[datetime.date]:
    if not DATE.match(raw):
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
    if not SLUG.match(slug):
        problems.append("the file name is the post's address: use lowercase letters, digits and single hyphens, "
                        "as mint-clove-saunf.md")

    text = path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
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
        problems.append(f"the head's title, {head!r}, is {len(head)} characters; keep it to "
                        f"{config.MAX_HEAD_TITLE}: add a shorter seo_title")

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


def _assets(folder: Path) -> List[str]:
    if not folder.is_dir():
        return []
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                  if p.is_file() and p.name not in IGNORED_FILES and not p.name.startswith("."))


def load_posts(root: Path, drafts: bool = False) -> List[Post]:
    """Every post in <root>/_blog, newest first. Drafts only when asked for."""
    source = Path(root) / config.SOURCE_DIR
    if not source.is_dir():
        return []
    posts: List[Post] = []
    problems: List[str] = []
    for path in sorted(source.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        try:
            post = load_post(path)
        except BuildError as error:
            problems.extend(error.problems)
            continue
        post.assets = _assets(source / post.slug)
        posts.append(post)
    names = {p.stem for p in source.glob("*.md")}
    for folder in sorted(p for p in source.iterdir() if p.is_dir()):
        if folder.name not in names:
            problems.append(f"{config.SOURCE_DIR}/{folder.name}/: a folder with no post {folder.name}.md")
    if problems:
        raise BuildError(problems)
    posts = [p for p in posts if drafts or not p.draft]
    return sorted(posts, key=lambda p: (-p.date.toordinal(), p.slug))
