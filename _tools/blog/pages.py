"""Render the blog's pages and files from loaded posts. Every function is pure: same posts in, same bytes out."""

from __future__ import annotations

import datetime
import email.utils
import html
import json
import re
from pathlib import Path
from string import Template
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote, urljoin

from . import config
from .posts import Post

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
# A whole start tag, stepping over quoted attribute values. Escaped text (code, prose) never holds a literal "<".
TAG = re.compile(r"""<[A-Za-z][^\s/>]*(?:\s+[^\s"'>/=]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'>]+))?)*\s*/?>""")
TAG_NAME = re.compile(r"<([A-Za-z][^\s/>]*)")
# One attribute of a start tag, with or without a value; a value in double quotes, in single quotes or bare. A bare
# value runs to whitespace or ">", as a browser reads it ("href=p?a=b" is one value).
ATTRIBUTE = re.compile(r"""(\s+([^\s"'>/=]+)\s*=\s*)(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))|\s+[^\s"'>/=]+""")
URL_ATTRS = {"src", "href", "poster", "xlink:href"}
# Tags whose href may be a link to a section of the post ("#notes"): the feed and the teaser point it at the post.
# Anywhere else ("<use href=#icon>" in an SVG) a fragment names something in the same document, so it stays.
LINK_TAGS = {"a", "area"}
ABSOLUTE = re.compile(r"^([a-z][a-z0-9+.-]*:|//|#)", re.I)
LEAVES = re.compile(r"^([a-z][a-z0-9+.-]*:|//)", re.I)
# What quote() keeps in an address it encodes: the reserved characters and "%", so nothing is encoded twice.
URL_SAFE = "/:?#[]@!$&'()*+,;=%~"

NAV_CSS_START, NAV_CSS_END = "<!-- nav-css -->", "<!-- /nav-css -->"
NAV_START, NAV_END = "<!-- nav -->", "<!-- /nav -->"

HOME, BLOG = "home", "blog"
POST = "post"  # a post's page: blog stays a link, marked as the section the page is in

# The favicons, drawn by _tools/make_icons.py. The homepage's head carries the same three lines by hand.
ICON_LINKS = ('<link rel="icon" href="/favicon.ico" sizes="32x32">\n'
              '<link rel="icon" href="/favicon.svg" type="image/svg+xml">\n'
              '<link rel="apple-touch-icon" href="/apple-touch-icon.png">')


def _template(name: str) -> Template:
    return Template((TEMPLATES / name).read_text(encoding="utf-8"))


def _css(*names: str) -> str:
    return "".join((TEMPLATES / n).read_text(encoding="utf-8") for n in names)


def attr(text: str) -> str:
    return html.escape(text, quote=True)


def text(value: str) -> str:
    return html.escape(value, quote=False)


def format_date(day: datetime.date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def iso_datetime(day: datetime.date) -> str:
    return f"{day.isoformat()}T00:00:00{config.TIME_ZONE}"


def rfc822(day: datetime.date) -> str:
    hours, minutes = config.TIME_ZONE[1:].split(":")
    sign = 1 if config.TIME_ZONE[0] == "+" else -1
    zone = datetime.timezone(sign * datetime.timedelta(hours=int(hours), minutes=int(minutes)))
    return email.utils.format_datetime(datetime.datetime(day.year, day.month, day.day, tzinfo=zone))


def json_ld(data: dict) -> str:
    """JSON for a <script> element: no <, > or & at all, so nothing in a title can end or derail the element."""
    text = json.dumps(data, ensure_ascii=False, indent=1)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def absolutize(fragment: str, base: str) -> str:
    """Make every relative src, href, poster and srcset inside the fragment's tags absolute, for the feed and the
    teaser, quoted or not; a link to a section ("#notes") becomes the post's address with it. Each tag is read
    attribute by attribute, so a value ("alt='src=x'") is never taken for an attribute. Text, code samples
    included, is left exactly as written."""
    def absolute(url: str, link: bool) -> Optional[str]:
        """The absolute address, or None when the value is left as written."""
        url = url.strip()
        if LEAVES.match(url) or (url.startswith("#") and not link):
            return None
        return urljoin(base, url)

    def source_set(value: str) -> str:
        candidates = []
        for part in value.split(","):
            bits = part.strip().split(None, 1)
            if bits:
                candidates.append(" ".join([absolute(bits[0], False) or bits[0]] + bits[1:]))
        return ", ".join(candidates)

    def fix(tag: str) -> str:
        name = TAG_NAME.match(tag)
        link = name.group(1).lower() in LINK_TAGS
        out, pos = [tag[:name.end()]], name.end()
        while True:
            a = ATTRIBUTE.match(tag, pos)
            if not a:
                break
            pos = a.end()
            key = (a.group(2) or "").lower()
            raw = next((v for v in a.group(3, 4, 5) if v is not None), None)
            if raw is None or (key not in URL_ATTRS and key != "srcset"):
                out.append(a.group(0))
                continue
            value = html.unescape(raw)
            fixed = source_set(value) if key == "srcset" else absolute(value, link and key == "href")
            if fixed is None:
                out.append(a.group(0))
                continue
            quote = "'" if a.group(4) is not None else '"'
            out.append(a.group(1) + quote + attr(fixed) + quote)
        return "".join(out) + tag[pos:]

    return TAG.sub(lambda t: fix(t.group(0)), fragment)


def image_url(post: Post) -> str:
    """The share image's absolute address: the post's own image, else the site's default. A name as a Mac saves a
    screenshot ("Screenshot 2026-12-05 at 10.30.12.png") is percent-encoded, since a space is not allowed in an
    address; one already encoded (%20) is kept."""
    if not post.image:
        return config.SITE + config.DEFAULT_IMAGE
    image = quote(post.image.strip(), safe=URL_SAFE)
    return image if ABSOLUTE.match(image) else urljoin(post.url, image)


# ----- nav -----

def nav(current: Optional[str]) -> str:
    """The site nav. `current` is HOME or BLOG (that item is plain text, the current page), POST (blog stays a
    link, marked current: the post is in it) or None (the 404 page: nothing is current)."""
    items = []
    for key, href in ((HOME, "/"), (BLOG, f"/{config.OUTPUT_DIR}/")):
        if key == current:
            items.append(f'<strong aria-current="page">{key}</strong>')
        elif current == POST and key == BLOG:
            items.append(f'<a href="{href}" aria-current="true">{key}</a>')
        else:
            items.append(f'<a href="{href}">{key}</a>')
    return '<nav id="nav" aria-label="Site">' + '<span class="sep" aria-hidden="true"> · </span>'.join(items) + "</nav>"


def _replace_region(page: str, start: str, end: str, content: str, name: str) -> str:
    if page.count(start) != 1 or page.count(end) != 1 or page.index(start) > page.index(end):
        raise ValueError(f"index.html needs exactly one {start} … {end} region (the {name})")
    before, rest = page.split(start, 1)
    _, after = rest.split(end, 1)
    return before + start + content + end + after


def inject_nav(homepage: str, has_posts: bool) -> str:
    """The homepage with its two nav regions filled (posts exist) or emptied (none)."""
    css = "\n<style>\n" + _css("nav.css") + "</style>\n" if has_posts else ""
    bar = "\n" + nav(HOME) + "\n" if has_posts else ""
    homepage = _replace_region(homepage, NAV_CSS_START, NAV_CSS_END, css, "nav's stylesheet")
    return _replace_region(homepage, NAV_START, NAV_END, bar, "nav")


# ----- pages -----

def _image_size(size: Optional[Tuple[int, int]]) -> str:
    if not size:
        return ""
    return (f'<meta property="og:image:width" content="{size[0]}">\n'
            f'<meta property="og:image:height" content="{size[1]}">\n')


def post_page(post: Post, body: str, share_size: Optional[Tuple[int, int]]) -> str:
    image = image_url(post)
    data = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": post.title,
        "description": post.description,
        "datePublished": iso_datetime(post.date),
        "dateModified": iso_datetime(post.updated),
        "url": post.url,
        "mainEntityOfPage": {"@type": "WebPage", "@id": post.url},
        "image": image,
        "inLanguage": "en",
        "author": {"@type": "Person", "name": config.AUTHOR, "url": config.SITE + "/", "sameAs": config.SAME_AS},
        "publisher": {"@type": "Person", "name": config.AUTHOR, "url": config.SITE + "/"},
    }
    updated = (f' · updated <time datetime="{post.updated.isoformat()}">{format_date(post.updated)}</time>'
               if post.updated != post.date else "")
    return _template("post.html").substitute(
        head_title=text(post.head_title),
        icons=ICON_LINKS,
        description=attr(post.description),
        author=text(config.AUTHOR),
        robots='<meta name="robots" content="noindex">\n' if post.draft else "",
        url=attr(post.url),
        feed_url=attr(feed_url()),
        title=text(post.title),
        og_title=attr(post.title),
        author_attr=attr(config.AUTHOR),
        image_url=attr(image),
        image_size=_image_size(share_size),
        image_alt=attr(post.title if post.image else config.DEFAULT_IMAGE_ALT),
        published=iso_datetime(post.date),
        modified=iso_datetime(post.updated),
        json_ld=json_ld(data),
        css=_css("page.css", "nav.css"),
        nav=nav(POST),
        date_iso=post.date.isoformat(),
        date_text=format_date(post.date),
        updated_text=updated,
        body=body,
        substack=attr(config.SUBSTACK),
        reply=attr(f"mailto:{config.AUTHOR_EMAIL}?subject=" + _mail_subject(post.title)),
    )


def _mail_subject(subject: str) -> str:
    return quote(subject, safe="")


def archive_url() -> str:
    return f"{config.SITE}/{config.OUTPUT_DIR}/"


def feed_path() -> str:
    return f"/{config.OUTPUT_DIR}/feed.xml"


def feed_url() -> str:
    return config.SITE + feed_path()


def archive_page(posts: Sequence[Post], share_size: Optional[Tuple[int, int]] = None) -> str:
    years: Dict[int, List[Post]] = {}
    for post in posts:
        years.setdefault(post.date.year, []).append(post)
    parts = []
    for year in sorted(years, reverse=True):
        rows = "\n".join(
            f'<li><a href="{attr(p.path)}">{text(p.title)}</a> '
            f'<span class="when">{format_date(p.date)}{" (draft)" if p.draft else ""}</span></li>'
            for p in years[year])
        parts.append(f"<h2>{year}</h2>\n<ul>\n{rows}\n</ul>")
    data = {
        "@context": "https://schema.org",
        "@type": "Blog",
        "name": f"{config.AUTHOR}'s blog",
        "url": archive_url(),
        "inLanguage": "en",
        "author": {"@type": "Person", "name": config.AUTHOR, "url": config.SITE + "/", "sameAs": config.SAME_AS},
    }
    return _template("archive.html").substitute(
        head_title=text("Blog" + config.TITLE_SUFFIX),
        icons=ICON_LINKS,
        og_title=attr("Blog" + config.TITLE_SUFFIX),
        description=attr(f"Posts by {config.AUTHOR}."),
        author=text(config.AUTHOR),
        author_attr=attr(config.AUTHOR),
        url=attr(archive_url()),
        feed_url=attr(feed_url()),
        feed_path=attr(feed_path()),
        image_url=attr(config.SITE + config.DEFAULT_IMAGE),
        image_size=_image_size(share_size),
        image_alt=attr(config.DEFAULT_IMAGE_ALT),
        json_ld=json_ld(data),
        css=_css("page.css", "nav.css"),
        nav=nav(BLOG),
        years="\n".join(parts),
        substack=attr(config.SUBSTACK),
    )


def not_found_page(has_posts: bool) -> str:
    """404.html, which GitHub Pages serves at any depth for an address with nothing behind it: every link and
    file in it is an absolute path. The nav shows on it as on the blog's pages, once there are posts."""
    return _template("404.html").substitute(
        head_title=text("Not found" + config.TITLE_SUFFIX),
        icons=ICON_LINKS,
        css=_css("page.css", "nav.css") if has_posts else _css("page.css"),
        author=text(config.AUTHOR),
        nav=nav(None) + "\n" if has_posts else "",
    )


# ----- files -----

def _cdata(value: str) -> str:
    return "<![CDATA[" + value.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def feed(posts: Sequence[Post], bodies: Dict[str, str]) -> str:
    """RSS 2.0: the newest posts, full text, every address absolute."""
    items = []
    for post in posts[:config.FEED_SIZE]:
        items.append(
            "<item>\n"
            f"<title>{attr(post.title)}</title>\n"
            f"<link>{attr(post.url)}</link>\n"
            f'<guid isPermaLink="true">{attr(post.url)}</guid>\n'
            f"<pubDate>{rfc822(post.date)}</pubDate>\n"
            f"<description>{attr(post.description)}</description>\n"
            f"<content:encoded>{_cdata(absolutize(bodies[post.slug], post.url))}</content:encoded>\n"
            "</item>")
    newest = max((p.updated for p in posts), default=None)
    built = f"<lastBuildDate>{rfc822(newest)}</lastBuildDate>\n" if newest else ""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" '
            'xmlns:content="http://purl.org/rss/1.0/modules/content/">\n'
            "<channel>\n"
            f"<title>{attr(config.AUTHOR)}</title>\n"
            f"<link>{attr(archive_url())}</link>\n"
            f"<description>{attr('Posts by ' + config.AUTHOR + '.')}</description>\n"
            "<language>en</language>\n"
            f'<atom:link href="{attr(feed_url())}" rel="self" type="application/rss+xml"/>\n'
            f"{built}"
            + "\n".join(items) + ("\n" if items else "") +
            "</channel>\n</rss>\n")


def sitemap(posts: Sequence[Post]) -> str:
    entries = [f"<url><loc>{config.SITE}/</loc></url>"]
    public = [p for p in posts if not p.draft]
    if public:
        newest = max(p.updated for p in public)
        entries.append(f"<url><loc>{attr(archive_url())}</loc><lastmod>{newest.isoformat()}</lastmod></url>")
        entries += [f"<url><loc>{attr(p.url)}</loc><lastmod>{p.updated.isoformat()}</lastmod></url>" for p in public]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(entries) + "\n</urlset>\n")


def robots() -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {config.SITE}/sitemap.xml\n"


def teaser_blocks(post: Post) -> List[str]:
    blocks = post.rendered.blocks
    if post.rendered.more is not None:
        return blocks[:post.rendered.more]
    cut, paragraphs = [], 0
    for block in blocks:
        cut.append(block)
        if block.startswith("<p>"):
            paragraphs += 1
            if paragraphs == config.TEASER_PARAGRAPHS:
                break
    return cut


def teaser(post: Post) -> str:
    blocks = "\n".join(teaser_blocks(post))
    return _template("teaser.html").substitute(
        title=text(post.title),
        description=text(post.description),
        blocks=absolutize(blocks, post.url),
        url=attr(post.url),
    )
