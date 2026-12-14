"""Assemble the whole blog in memory: {path relative to the site root: bytes}. Nothing here touches the disk but
reads, so the CLI can write the result or compare it (--check)."""

from __future__ import annotations

import html
import os
import re
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import unquote, urljoin, urlsplit

from . import config, pages
from .markdown import ATTR, TWELVE_HOUR, odd_spaces, start_tags
from .images import has_location, image_size
from .posts import BuildError, Post, clutter, load_posts, nfc, read_source

SKIP_SCHEMES = re.compile(r"^([a-z][a-z0-9+.-]*:|//)", re.I)
OUR_IMG = re.compile(r'<img src="([^"]*)" alt="([^"]*)">')
# Picture formats a Mac shows (an iPhone's HEIC, a scanner's TIFF) that Chrome and Firefox do not.
SAFARI_ONLY = {".heic": "an HEIC", ".heif": "an HEIF", ".tif": "a TIFF", ".tiff": "a TIFF"}
SPACE = re.compile(r"\s")


@dataclass
class Outputs:
    files: Dict[str, bytes]
    teasers: Dict[str, bytes] = field(default_factory=dict)
    posts: List[Post] = field(default_factory=list)


def _site_path(post: Post, url: str) -> Optional[str]:
    """The site path a link or image points at (no query or fragment), or None when it leaves the site."""
    if SKIP_SCHEMES.match(url.strip()) or url.startswith("#"):
        return None
    joined = urljoin(post.path, html.unescape(url.strip()))
    return unquote(urlsplit(joined).path)


def _fold(name: str) -> str:
    """A name as it reads: composed, in lower case, and each space a plain one (a narrow no-break space looks the
    same: TWELVE_HOUR)."""
    return SPACE.sub(" ", nfc(name).lower())


def publishable(rel: str) -> bool:
    """False for a path GitHub Pages' Jekyll never publishes: a part starting with _ . # or ~, or ending in ~."""
    return not any(part[:1] in "_.#~" or part.endswith("~") for part in PurePosixPath(rel).parts)


def exact_file(root: Path, rel: str) -> bool:
    """True when rel names a file with every part in its exact case (a Mac's disk ignores case; GitHub does not).
    Names are compared composed, as git commits them: the disk may keep an accented name decomposed."""
    folder = root
    for part in PurePosixPath(rel).parts:
        try:
            if nfc(part) not in {nfc(name) for name in os.listdir(folder)}:
                return False
        except OSError:
            return False
        folder = folder / part
    return folder.is_file()


def git_names(root: Path, *args: str) -> Optional[Set[str]]:
    """The paths `git ls-files` lists at root with these options; None without git or outside a repository."""
    try:
        done = subprocess.run(["git", "ls-files", "-z", *args], cwd=root, capture_output=True)
    except OSError:
        return None
    if done.returncode != 0:
        return None
    return {name for name in done.stdout.decode("utf-8", "surrogateescape").split("\0") if name}


class _Published:
    """Which files outside blog/ will be on the live site: those git would commit (tracked, or new and not
    ignored), in their exact case. Outside a git repository, every publishable file on disk counts."""

    def __init__(self, root: Path):
        self.root = root
        self.git = git_names(root, "--cached", "--others", "--exclude-standard")
        if self.git is not None:
            self.composed = {nfc(name) for name in self.git}
            self.folded = {name.lower() for name in self.composed}

    def __call__(self, rel: str) -> bool:
        if self.git is not None:
            return rel in self.git and (self.root / rel).is_file()
        return exact_file(self.root, rel)

    def spelled(self, rel: str) -> Optional[str]:
        """The file git (or, outside git, the disk) has under rel's name in another case, in its own case. Under
        git, a name with another kind of space in it is found too."""
        if self.git is None:
            return _name_on_disk(self.root, rel, {})
        if not hasattr(self, "by_folded"):
            self.by_folded = {_fold(name): name for name in self.composed}
        found = self.by_folded.get(_fold(rel))
        return found if found and (self.root / found).is_file() else None

    def ignores(self, rel: str) -> bool:
        """True when git would never commit the file at rel: it is ignored, and not tracked. (A file git tracks
        under another case is not ignored: the CLI says how to rename it in git.)"""
        if self.git is None:
            return False
        rel = nfc(rel)
        return rel not in self.composed and rel.lower() not in self.folded


def _check_ignore(rel: str) -> str:
    """The hint that names the rule git ignores a file by."""
    return f"git check-ignore -v {shlex.quote(rel)} names the rule"


def _candidates(site_path: str) -> List[str]:
    """The files a site path may reach, in the order a server tries them."""
    rel = site_path.lstrip("/")
    if not rel:
        candidates = ["index.html"]
    elif site_path.endswith("/"):
        candidates = [rel + "index.html"]
    else:
        candidates = [rel, rel + "/index.html"]
    return [str(PurePosixPath(candidate)) for candidate in candidates]


def _target(site_path: str, files: Dict[str, bytes], published) -> Optional[str]:
    """The file a site path reaches: one this build writes, or one git will publish. None when there is none."""
    owned = config.OUTPUT_DIR + "/"
    for candidate in _candidates(site_path):
        if not publishable(candidate):
            continue
        if candidate in files:
            return candidate
        if (candidate.lower() + "/").startswith(owned):
            continue  # blog/ on disk may be stale; only this build's output counts
        if published(candidate):
            return candidate
    return None


def _spelled(site_path: str, files: Dict[str, bytes], published) -> Optional[str]:
    """The file a site path would reach if its case (or a kind of space) were right, as the live site has it, or
    None."""
    built = {_fold(path): path for path in files}
    for candidate in _candidates(site_path):
        folded = _fold(candidate)
        if folded in built:
            return built[folded]
        if not (folded + "/").startswith(config.OUTPUT_DIR + "/"):
            found = published.spelled(candidate)
            if found:
                return found
    return None


def _ids(text: str) -> List[str]:
    """The id of every start tag in HTML, as written."""
    found = []
    for tag in start_tags(text):
        for a in ATTR.finditer(tag.group(2)):
            value = next((g for g in a.groups()[1:] if g is not None), None)
            if a.group(1).lower() == "id" and value is not None:
                found.append(value)
    return found


def first_link(root: Path, rel: str) -> Optional[str]:
    """The first part of rel, from the root down, that is a symbolic link (as a path from the root), or None."""
    path = Path(root)
    parts = PurePosixPath(rel).parts
    for number, part in enumerate(parts, start=1):
        path = path / part
        if path.is_symlink():
            return "/".join(parts[:number])
    return None


def _local_file(post: Post, root: Path, src: str) -> Optional[Path]:
    """The file on disk behind an image: a post's pictures are read from _blog/, never from the built blog/."""
    site_path = _site_path(post, src)
    if site_path is None or ".." in PurePosixPath(site_path).parts:
        return None  # an encoded "%2e%2e" survives urljoin, and would lead out of the folder, even the repository
    prefix = f"/{config.OUTPUT_DIR}/"
    if site_path.startswith(prefix):
        slug, _, rest = site_path[len(prefix):].partition("/")
        return root / config.SOURCE_DIR / slug / rest if rest else None
    return root / site_path.lstrip("/")


def _sized(body: str, post: Post, root: Path, unsized: Set[str]) -> str:
    """Add width and height to the converter's own <img> tags, read from the files. The address of a local picture
    that cannot be sized, an SVG aside, goes in `unsized`: no browser but Safari may show it."""
    def add(m):
        src = html.unescape(m.group(1))
        path = _local_file(post, root, src)
        size = image_size(path) if path else None
        if not size:
            if path and path.suffix.lower() != ".svg":
                unsized.add(src)
            return m.group(0)
        return f'<img src="{m.group(1)}" alt="{m.group(2)}" width="{size[0]}" height="{size[1]}">'
    return OUR_IMG.sub(add, body)


def build(root: Path, drafts: bool = False) -> Outputs:
    """Every generated file for the site at `root`. Raises BuildError with every problem found."""
    root = Path(root)
    everything = load_posts(root, drafts=True)
    posts = [post for post in everything if drafts or not post.draft]
    held = {post.slug: post.source.name for post in everything if post not in posts}  # drafts left out
    files: Dict[str, bytes] = {}
    problems: List[str] = []

    published = _Published(root)
    sources: Dict[str, str] = {}
    for post in posts:
        own = f"{config.SOURCE_DIR}/{post.source.name}"
        if not post.draft and published.ignores(own):  # a draft is only ever previewed
            problems.append(f"{own}: git ignores this file, so it would not be committed, and a build from a fresh "
                            f"clone would unpublish the post; {_check_ignore(own)}")
        pages_named = set()
        for asset in post.assets:
            source = f"{config.SOURCE_DIR}/{post.slug}/{asset}"
            first = PurePosixPath(asset).parts[0]
            # A file or a folder named index.html, in any case: a Mac keeps Index.html and index.html as one name,
            # and the post's page could not be written beside a folder of its name.
            if first.lower() == "index.html":
                if first not in pages_named:
                    pages_named.add(first)
                    problems.append(f"{config.SOURCE_DIR}/{post.slug}/{first}: that name is the post's own page")
                continue
            if not publishable(asset):
                problems.append(f"{source}: GitHub Pages will not publish a name starting with _ . # or ~; rename it")
                continue
            if not post.draft and published.ignores(source):
                problems.append(f"{source}: git ignores this file, so it would not be published; "
                                f"{_check_ignore(source)}")
                continue
            output = f"{config.OUTPUT_DIR}/{post.slug}/{asset}"
            try:
                files[output] = (root / source).read_bytes()
            except OSError as error:
                problems.append(f"{source}: cannot be read ({error.strerror})")
                continue
            if has_location(files[output]):
                problems.append(f"{source}: the photo holds the place it was taken (GPS), which anyone could read "
                                f"from the site or the repository; open it in Preview, Tools > Show Inspector, the "
                                f"GPS tab, Remove Location Info, and save")
            sources[output] = source

    bodies: Dict[str, str] = {}
    unsized: Dict[str, Set[str]] = {}
    for post in posts:
        bodies[post.slug] = _sized(post.rendered.html, post, root, unsized.setdefault(post.slug, set()))
    default_size = image_size(root / config.DEFAULT_IMAGE.lstrip("/"))
    has_likes = (root / pages.LIKES_PAGE).is_file()
    if posts:
        files[f"{config.OUTPUT_DIR}/index.html"] = pages.archive_page(posts, default_size, has_likes).encode()
        files[f"{config.OUTPUT_DIR}/feed.xml"] = pages.feed([p for p in posts if not p.draft], bodies).encode()
    for post in posts:
        share = _local_file(post, root, post.image) if post.image else root / config.DEFAULT_IMAGE.lstrip("/")
        files[f"{config.OUTPUT_DIR}/{post.slug}/index.html"] = pages.post_page(
            post, bodies[post.slug], image_size(share) if share else None, has_likes).encode()

    for group in case_clashes(files):
        problems.append(" and ".join(sources.get(path, path) for path in group) +
                        ": the names differ only in case, and a Mac keeps them as one file; rename one")

    def wrong(post: Post, url: str) -> Optional[str]:
        """What is wrong with a link or image's target, or None when it will be on the live site."""
        site_path = _site_path(post, url)
        if site_path is None:
            return None
        target = _target(site_path, files, published)
        if target is None:
            prefix = f"/{config.OUTPUT_DIR}/"
            slug = site_path[len(prefix):].split("/")[0] if site_path.startswith(prefix) else None
            if slug in held:
                return f"points at a draft, {held[slug]} (draft: true): publish it first, or remove the link"
            spelled = _spelled(site_path, files, published)
            if spelled is None:
                return "points at nothing on the site"
            shown = "/" + spelled
            if shown.endswith("/index.html") and not site_path.lower().endswith("index.html"):
                shown = shown[:-len("index.html")]
            own = f"{prefix}{post.slug}/"
            if not url.strip().startswith("/") and shown.startswith(own):
                shown = shown[len(own):]
            odd = SPACE.findall(spelled) != SPACE.findall(site_path) and odd_spaces(spelled, site_path)
            if odd:
                return (f"points at nothing on the site; {shown} is there, but one of the spaces is {odd}, which "
                        f"looks the same ({TWELVE_HOUR}): rename the file, and link the new name")
            return f"points at nothing on the site; {shown} is there: write the name in its exact case"
        link = None if target in files else first_link(root, target)
        if link:
            return (f"is a symbolic link; git commits the link, not the file, so the live site would not have it: "
                    f"put the file itself at {link}")
        return None

    def unshown(url: str, unsized: bool) -> Optional[str]:
        """What keeps a picture that is there from showing in most browsers, or None."""
        kind = SAFARI_ONLY.get(PurePosixPath(urlsplit(url).path).suffix.lower())
        if kind:
            return (f"is {kind} file, which only Safari shows; open it in Preview, File > Export, Format JPEG, and "
                    f"link the .jpg")
        if unsized:
            return ("is not a JPEG, PNG, GIF or WebP picture (a Finder alias, or a picture renamed, perhaps), so "
                    "browsers show it broken; open it in Preview, File > Export, Format JPEG")
        return None

    def too_large(post: Post) -> Optional[str]:
        """Why a post's share picture is too large for a link preview, or None."""
        share = _local_file(post, root, post.image)
        try:
            size = share.stat().st_size if share else 0
        except OSError:
            return None
        if size < config.MAX_SHARE_IMAGE_BYTES:
            return None
        return (f"is {size:,} bytes; WhatsApp drops a link preview's picture over about 300 KB: save it smaller, "
                f"about 1200 pixels wide (in Preview, Tools > Adjust Size, then File > Export, Format JPEG)")

    by_slug = {post.slug: post for post in posts}
    homepage_ids: List[Set[str]] = []

    def section(post: Post, url: str) -> Optional[str]:
        """What is wrong with a link to a section ("#the-roof") of a post or of the homepage, or None."""
        address = html.unescape(url.strip())
        fragment = urlsplit(address).fragment
        if SKIP_SCHEMES.match(address) or not fragment or fragment.lower() == "top":
            return None  # "#" and "#top" are the top of any page
        page = post if address.startswith("#") else None
        if page is None:
            target = _target(_site_path(post, url), files, published)
            if target == "index.html":
                if not homepage_ids:
                    text = (root / "index.html").read_bytes().decode("utf-8", "replace")
                    homepage_ids.append({html.unescape(value) for value in _ids(text)})
                if fragment in homepage_ids[0] or unquote(fragment) in homepage_ids[0]:
                    return None
                return "points at a section the homepage does not have"
            parts = (target or "").split("/")
            if len(parts) != 3 or parts[0] != config.OUTPUT_DIR or parts[2] != "index.html":
                return None
            page = by_slug.get(parts[1])
            if page is None:
                return None
        if fragment in page.rendered.ids or unquote(fragment) in page.rendered.ids:
            return None
        whose = "this post" if page is post else "that post"
        return (f"points at a section {whose} does not have (its sections: "
                f"{', '.join(page.rendered.sections) or 'none'})")

    for post in posts:
        name = post.source.name
        refs: List[Tuple[str, int, str]] = [(u, n, "link") for u, n in post.rendered.links]
        refs += [(u, n, "image") for u, n in post.rendered.images]
        refs += [(u, n, "file") for u, n in post.rendered.files]
        for url, line, kind in refs:
            problem = wrong(post, url)
            if not problem and kind == "image":
                problem = unshown(url, url in unsized[post.slug])
            if not problem and kind == "link":
                problem = section(post, url)
            if problem:
                problems.append(f"{name}: line {post.body_line + line - 1}: the {kind} {url} {problem}")
        if post.image:
            problem = wrong(post, post.image) or unshown(post.image, False) or too_large(post)
            if problem:
                problems.append(f"{name}: image: {post.image} {problem}")

    if problems:
        raise BuildError(problems)

    public = [p for p in posts if not p.draft]
    homepage = _hand_written(root, "index.html")
    try:
        files["index.html"] = pages.inject_posts(
            pages.inject_nav(homepage, has_posts=bool(posts), has_likes=has_likes), posts).encode()
        if has_likes:
            files[pages.LIKES_PAGE] = pages.inject_nav(
                _hand_written(root, pages.LIKES_PAGE), has_posts=bool(posts), has_likes=True, current=pages.LIKES,
                file=pages.LIKES_PAGE).encode()
    except ValueError as error:
        raise BuildError([str(error)])
    files["404.html"] = pages.not_found_page(has_posts=bool(posts), has_likes=has_likes).encode()
    files["sitemap.xml"] = pages.sitemap(public, has_likes).encode()
    files["robots.txt"] = pages.robots().encode()

    teasers = {f"{post.slug}-substack.html": pages.teaser(post).encode() for post in posts}
    return Outputs(files=files, teasers=teasers, posts=posts)


def _hand_written(root: Path, name: str) -> str:
    """A page written by hand (the homepage, the things-I-like page), read as the build fills its regions."""
    try:
        return (root / name).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        read_source(root / name, name)  # raises BuildError naming the line
        raise
    except OSError as error:
        raise BuildError([f"{name}: cannot be read ({error.strerror})"])


def case_clashes(paths: Iterable[str]) -> List[List[str]]:
    """Groups of paths that differ only in case: two files on the live site, one on a Mac's disk."""
    groups: Dict[str, List[str]] = {}
    for path in paths:
        groups.setdefault(nfc(path).lower(), []).append(path)
    return sorted(sorted(group) for group in groups.values() if len(group) > 1)


def case_renames(root: Path) -> List[Tuple[str, str]]:
    """(git's name, the name on disk) for each file git tracks under a name whose case differs from the file's.
    git on a Mac (core.ignorecase) does not see a rename that changes only case, so a commit keeps the old name,
    and the live site, which is case-sensitive, would not find the new one."""
    tracked = git_names(root, "--cached")
    if not tracked:
        return []
    listings: Dict[Path, Tuple[Set[str], Dict[str, str]]] = {}
    renames = []
    for name in sorted(tracked):
        on_disk = _name_on_disk(Path(root), name, listings)
        if on_disk is not None and on_disk != nfc(name):
            renames.append((name, on_disk))
    return renames


def _name_on_disk(root: Path, rel: str, listings) -> Optional[str]:
    """rel as the disk spells it, composed: each part matched exactly, or else ignoring case. None when there is
    no such file."""
    folder = root
    found = []
    for part in PurePosixPath(rel).parts:
        if folder not in listings:
            try:
                names = [nfc(name) for name in os.listdir(folder)]
            except OSError:
                return None
            listings[folder] = (set(names), {name.lower(): name for name in names})
        exact, folded = listings[folder]
        part = nfc(part)
        actual = part if part in exact else folded.get(part.lower())
        if actual is None:
            return None
        found.append(actual)
        folder = folder / actual
    return "/".join(found) if folder.is_file() else None


def owned_files(root: Path) -> Set[str]:
    """Files on disk the build owns and may remove: everything under blog/ but Finder's clutter, and every symbolic
    link there (a link is listed, never followed, so the build removes it rather than writing through it)."""
    folder = Path(root) / config.OUTPUT_DIR
    if folder.is_symlink():
        return {config.OUTPUT_DIR}
    if not folder.is_dir():
        return set()
    found = set()
    for here, dirs, names in os.walk(folder):  # never enters a linked folder
        base = Path(here)
        for name in dirs + names:
            path = base / name
            if path.is_symlink() or (name in names and not clutter(name) and path.is_file()):
                found.add(nfc(path.relative_to(root).as_posix()))
    return found
