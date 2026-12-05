"""A small Markdown converter for the blog: the subset in _docs/specs/2026-12-05-blog-design.md, and nothing more.

render(text) returns the HTML, the blocks it is made of (for the Substack teaser), where <!--more--> fell, and the
links and images it found (for the build's checks). Anything it cannot read as Markdown is escaped, never passed
through, except a raw HTML block: a line that opens a block-level tag or a comment, running to the next blank line
(or, for a comment, to the line that closes it).
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterator, List, Optional, Set, Tuple
from urllib.parse import quote

RESERVED_IDS = {"page", "nav"}

# CommonMark's block-level tags (its HTML block type 6), plus the media and graphics elements a post may need.
BLOCK_TAGS = (
    "address|article|aside|audio|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|dialog|dir|"
    "div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|legend|li|"
    "link|main|math|menu|menuitem|nav|noframes|ol|optgroup|option|p|param|picture|pre|search|section|source|summary|"
    "svg|table|tbody|td|tfoot|th|thead|title|tr|track|ul|video"
)
RAW_START = re.compile(r"^ {0,3}(<(?:" + BLOCK_TAGS + r")(?:[\s/>]|$)|</(?:" + BLOCK_TAGS + r")>|<!--)", re.I)
MORE = re.compile(r"^ {0,3}<!--\s*more\s*-->\s*$", re.I)
# HTML's inline tags a post might use. A line opening with one is not raw HTML (only a block tag opens that), so it
# would show on the page as typed: the build stops on it instead.
INLINE_TAGS = "a|abbr|b|bdi|bdo|br|cite|code|data|del|dfn|em|i|img|ins|kbd|mark|q|s|samp|small|span|strong|sub|sup|" \
              "time|u|var|wbr"
INLINE_START = re.compile(r"(</?(?:" + INLINE_TAGS + r"))(?:[\s/>]|$)", re.I)
HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
FENCE = re.compile(r"^ {0,3}(`{3,}(?=[^`]*$)|~{3,})[ \t]*(\S*)(?:[ \t].*)?$")
RULE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
QUOTE = re.compile(r"^ {0,3}> ?(.*)$")
BULLET = re.compile(r"^ {0,3}([-*+])[ \t]+(.*)$")
ORDERED = re.compile(r"^ {0,3}(\d{1,9})([.)])[ \t]+(.*)$")
INDENTED = re.compile(r"^(\s{2,}|\t)")
# Raw HTML is read as a browser reads it, so the build checks only what a page really loads, and the feed makes
# absolute exactly what the build checked (start_tags, below, serves both). Comments and tags are read in one pass
# from the left, as a browser's tokenizer meets them: a comment is stepped over whole, and a "<!--" inside a quoted
# value is part of its tag. A comment ends at the first --> or --!>, or at once as <!--> or <!--->; one never closed
# runs to the end, its group "open" set. What a browser reads as a bogus comment or a doctype (<?…>, <!…>, </ and no
# letter) ends at the first >, so a "<!--" inside one opens nothing. Each start or end tag runs from its name to the
# first > outside a quoted value, even a malformed one (no space between attributes, a quote inside an unquoted
# value), or to the end, as an unclosed tag runs on in a browser. So a tag always matches, and the scan stays linear
# however broken the tags are. Text, code shown as text included, has no "<" followed by a letter, so it is never
# read as a tag.
COMMENT = re.compile(r"<!--(?:-?>|.*?(?:--!?>|(?P<open>\Z)))", re.S)
COMMENT_END = re.compile(r"--!?>")  # inside a comment, the first of these closes it
BOGUS = re.compile(r"<(?:!(?!--)|\?|/(?![A-Za-z]))[^>]*(?:>|\Z)")
ATTR = re.compile(r"""([^\s/>][^\s/>=]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]*)))?""", re.A)
# Group 1 is the tag's name, an end tag's with its "/".
TAG = re.compile(r"<(/?[A-Za-z][^\s/>]*)((?:[\s/]|" + ATTR.pattern + r")*)(?:>|\Z)", re.A)
MARKUP = re.compile("|".join((TAG.pattern, COMMENT.pattern, BOGUS.pattern)), re.A | re.S)  # group 1 None: no tag
RAW_HEADING = re.compile(r"h[2-6]")
RAW_URL_KINDS = {"href": "link", "xlink:href": "link", "src": "image", "srcset": "image", "poster": "image"}
# Addresses a browser runs or loads that the build does not look for as a link or file (a form's, an embed's): their
# scheme is checked, nothing else.
RAW_URL_OTHER = {"action", "formaction", "data"}

# Why a name may hold a space that is not one: macOS names a screenshot taken on a 12-hour clock
# "Screenshot 2026-12-05 at 10.30.12\u202fAM.png", with a narrow no-break space before AM.
TWELVE_HOUR = "a Mac on a 12-hour clock puts one before AM or PM"


def odd_spaces(*texts: str) -> str:
    """The kinds of space in texts that look like a plain space but are not ("a narrow no-break space"), or ""."""
    kinds = sorted({unicodedata.name(c, "").lower() for text in texts for c in text if c.isspace() and c > "\x7f"})
    return " and ".join(("an " if kind[0] in "aeiou" else "a ") + kind for kind in kinds if kind)


URL = r"((?:[^()\s]|\([^()\s]*\))+)"
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
IMAGE = re.compile(r"!\[([^\]]*)\]\(\s*" + URL + r"\s*\)")
LINK = re.compile(r"\[([^\]]+)\]\(\s*" + URL + r"\s*\)")
# What is left of a picture or link that IMAGE and LINK could not read, its address holding a space: ![a](b c.png).
UNREAD = re.compile(r"(!?)\[[^\[\]]*\]\(([^()]*)\)")
UNREAD_TITLE = re.compile(r"""\s("[^"]*"|'[^']*')\Z""")
# A link's text in brackets may be prose ("[1](see p. 4)"); it is taken for an address when it has a "/", starts
# with "#" or ends in a file's extension (a dot, then a letter).
ADDRESS_LIKE = re.compile(r"/|^#|\.[A-Za-z][A-Za-z0-9]{0,4}(?:[?#]|$)")
STRONG_EM = re.compile(r"\*\*\*(?=\S)(.+?)(?<=\S)\*\*\*", re.S)
STRONG = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", re.S)
EM = re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])", re.S)
TOKEN = re.compile("\x00(\\d+)\x00")
BREAK = "\x01"
ID_SLOT = "\x02"  # stands in for a heading's id until every id in the raw HTML is known
SLOT = re.compile(ID_SLOT + r"(\d+)" + ID_SLOT)
HARD_BREAK = re.compile(r" {2,}\n|\\\n")
UNSAFE_SCHEME = re.compile(r"^\s*(javascript|vbscript|data)\s*:", re.I)
# What a browser's URL parser drops before it reads a scheme: C0 controls and spaces in front, then every tab, LF and
# CR wherever they are (so "java<tab>script:" is javascript:).
URL_FRONT = re.compile(r"^[\x00-\x20]+")
URL_DROPPED = re.compile(r"[\t\n\r]")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class MarkdownError(ValueError):
    def __init__(self, line: int, message: str):
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message


@dataclass
class Rendered:
    html: str
    blocks: List[str]
    more: Optional[int] = None
    links: List[Tuple[str, int]] = field(default_factory=list)
    images: List[Tuple[str, int]] = field(default_factory=list)
    files: List[Tuple[str, int]] = field(default_factory=list)  # what a raw tag other than <img> loads: a video
    ids: Set[str] = field(default_factory=set)  # every id on the post's page: its headings', its raw HTML's
    sections: List[str] = field(default_factory=list)  # the headings' ids, in order


def start_tags(text: str) -> Iterator[re.Match]:
    """The start tags in HTML, comments and end tags stepped over. Group 1 is a tag's name, group 2 its attributes,
    which ATTR reads one by one: its groups are the name, then the value in double quotes, in single quotes or bare."""
    return (m for m in MARKUP.finditer(text) if m.group(1) is not None and m.group(1)[0] != "/")


def source_set(value: str) -> List[str]:
    """The addresses in a srcset: each comma-separated candidate's first word."""
    return [c.split()[0] for c in value.split(",") if c.strip()]


def escape(text: str) -> str:
    return html.escape(text, quote=False)


def attr(text: str) -> str:
    return html.escape(text, quote=True)


class _Renderer:
    def __init__(self):
        self.ids = set(RESERVED_IDS)
        self.headings: List[str] = []
        self.level = 1  # the last heading's level, Markdown's or raw HTML's; the post's title is its h1
        self.above = "the post's title (its #)"
        self.links: List[Tuple[str, int]] = []
        self.images: List[Tuple[str, int]] = []
        self.files: List[Tuple[str, int]] = []

    # ----- inline -----

    def inline(self, text: str, line: int) -> str:
        """Inline Markdown for one block's text, whose first line is `line` (1-based)."""
        stash: List[str] = []
        source: List[str] = []

        def keep(fragment: str, src: str) -> str:
            stash.append(fragment)
            source.append(src)
            return f"\x00{len(stash) - 1}\x00"

        def plain(s: str) -> str:
            """The text as written, for an attribute: stashed fragments back to their source, no breaks."""
            while TOKEN.search(s):
                s = TOKEN.sub(lambda m: source[int(m.group(1))], s)
            return s.replace(BREAK, "")

        def line_of(m) -> int:
            return line + plain(m.string[:m.start()]).count("\n")

        text = CODE_SPAN.sub(lambda m: keep(f"<code>{escape(m.group(2).strip())}</code>", m.group(0)), text)
        # A hard break (two spaces or a backslash at a line's end), now that code spans, which have none, are kept.
        text = HARD_BREAK.sub(BREAK + "\n", text)

        def image(m):
            n = line_of(m)
            alt, src = plain(m.group(1)).strip(), plain(m.group(2))
            if not alt:
                raise MarkdownError(n, f"the image {src} needs alt text: ![what it shows]({src})")
            self.check_url(src, n)
            self.images.append((src, n))
            return keep(f'<img src="{attr(src)}" alt="{attr(alt)}">', m.group(0))

        text = IMAGE.sub(image, text)

        def link(m):
            n = line_of(m)
            label, href = m.group(1), plain(m.group(2))
            self.check_url(href, n)
            self.links.append((href, n))
            return keep(f'<a href="{attr(href)}">{self.emphasis(label)}</a>', m.group(0))

        text = LINK.sub(link, text)
        for m in UNREAD.finditer(text):
            self.check_unread("picture" if m.group(1) else "link", plain(m.group(2)).strip(), line_of(m))
        text = self.emphasis(text)
        while TOKEN.search(text):
            text = TOKEN.sub(lambda m: stash[int(m.group(1))], text)
        return text.replace(BREAK, "<br>")

    @staticmethod
    def emphasis(text: str) -> str:
        text = escape(text)
        text = STRONG_EM.sub(r"<strong><em>\1</em></strong>", text)
        text = STRONG.sub(r"<strong>\1</strong>", text)
        return EM.sub(r"<em>\1</em>", text)

    @staticmethod
    def check_url(url: str, line: int, written: Optional[str] = None) -> None:
        """Refuse an address a browser would run (javascript:, vbscript:) or read as inline data (data:). `url` is
        the address as the browser has it: a raw attribute's character references already decoded (&#106; is a j),
        a Markdown address as written (the converter escapes it, and the browser decodes it back). Its scheme is
        read as the browser's URL parser reads it. `written` is the address as the post spells it, for the message."""
        unsafe = UNSAFE_SCHEME.match(URL_DROPPED.sub("", URL_FRONT.sub("", url)))
        if unsafe:
            shown = CONTROL.sub(lambda c: repr(c.group(0))[1:-1], url if written is None else written)
            raise MarkdownError(line, f"a {unsafe.group(1).lower()}: address is not allowed: {shown}")

    @staticmethod
    def check_unread(kind: str, address: str, line: int) -> None:
        """Refuse a picture or link that would show as typed because of a space in its address (a Mac names a
        screenshot "Screenshot 2026-12-05 at 10.30.12.png"), or a title after it, which the converter does not
        read. Text in brackets that is not an address is prose, and stays text."""
        title = UNREAD_TITLE.search(address)
        if title and (kind == "picture" or ADDRESS_LIKE.search(address[:title.start()].rstrip())):
            raise MarkdownError(line, f"this {kind} is not read: the build reads no title after an address; "
                                      f"remove {title.group(1)}")
        if not re.search(r"\s", address) or not (kind == "picture" or ADDRESS_LIKE.search(address)):
            return
        if address.startswith("<") and address.endswith(">"):
            address = address[1:-1].strip()
        # A line break inside the address is the editor's wrap: a space in the name.
        address = " ".join(part.strip() for part in address.split("\n"))
        fixed = re.sub(r"\s", lambda s: quote(s.group(0)), address)
        odd = odd_spaces(address)
        if odd:  # %20 would not reach the file: it has another character there
            raise MarkdownError(line, f"this {kind} is not read, since a space ends its address, and one of its "
                                      f"spaces is {odd}, which looks the same ({TWELVE_HOUR}): rename the file, or "
                                      f"write the address exactly as {fixed}")
        raise MarkdownError(line, f"this {kind} is not read, since a space ends its address: write each space as "
                                  f"%20 ({fixed}), or rename the file")

    # ----- blocks -----

    def heading_id(self, inner_html: str) -> str:
        plain = html.unescape(re.sub(r"<[^>]+>", "", inner_html)).lower()
        base = re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or "section"
        candidate, n = base, 1
        while candidate in self.ids:
            n += 1
            candidate = f"{base}-{n}"
        self.ids.add(candidate)
        return candidate

    def paragraph(self, lines: List[Tuple[int, str]]) -> str:
        """A paragraph's lines. A line's trailing two spaces or backslash stay for inline(), which makes them
        breaks only outside code spans."""
        parts = []
        for i, (number, text) in enumerate(lines):
            last = i == len(lines) - 1
            text = text.strip() if last else text.lstrip()
            tag = INLINE_START.match(text)
            if tag:
                raise MarkdownError(number, f"this {tag.group(1)}> would show on the page as typed, since raw HTML "
                                            f"must open with a block tag: put it inside <p> or <figure>, or write it "
                                            f"in Markdown")
            if not (text.endswith("  ") or text.endswith("\\")):
                text = text.rstrip()
            parts.append(text)
        return "<p>" + self.inline("\n".join(parts), lines[0][0]) + "</p>"

    def step(self, level: int, line: int, raw: bool) -> None:
        """Follow the page's outline: a heading, Markdown's or raw HTML's, may go one level deeper than the one
        above it, and back up any number of levels."""
        if level > self.level + 1:
            use = f"<h{self.level + 1}>" if raw else "#" * (self.level + 1)
            raise MarkdownError(line, f"this heading skips a level: under {self.above}, use {use} here")
        self.level = level
        self.above = f"the <h{level}> above" if raw else f"the {'#' * level} heading above"

    def raw_tags(self, block: str, line: int) -> None:
        """Read a raw HTML block's start tags, comments and text skipped: check their pictures' alt text, their
        addresses and their headings' levels, and keep their ids from headings. `line` is the block's first line."""
        for tag in MARKUP.finditer(block):
            if tag.group(1) is None:
                continue  # a comment
            # A value the scanner read as bare though it opens with a quote has no closing quote in the block: a
            # browser runs it on into the next blocks, hiding them or reading their text as attributes.
            for a in ATTR.finditer(tag.group(2)):
                if (a.group(4) or "")[:1] in ('"', "'"):
                    raise MarkdownError(line + block.count("\n", 0, tag.start(2) + a.start()),
                                        f"the quote after {a.group(1)}= never closes: add the closing {a.group(4)[0]}")
            if tag.group(1)[0] == "/":
                continue  # an end tag
            attrs = [(a.group(1).lower(), next((g for g in a.groups()[1:] if g is not None), None),
                      tag.start(2) + a.start()) for a in ATTR.finditer(tag.group(2))]
            element = tag.group(1).lower()
            if element == "h1":
                raise MarkdownError(line + block.count("\n", 0, tag.start()),
                                    "a post's <h1> is its title, set in the front matter; use <h2> here")
            if RAW_HEADING.fullmatch(element):
                self.step(int(element[1]), line + block.count("\n", 0, tag.start()), raw=True)
            if element == "img" and "alt" not in (name for name, _, _ in attrs):
                src = next((value for name, value, _ in attrs if name == "src" and value), None)
                what = f"the image {src}" if src else "this <img>"
                raise MarkdownError(line + block.count("\n", 0, tag.start()),
                                    f'{what} needs alt text: add alt="what it shows" to its <img>, '
                                    f'or alt="" if it is only decoration')
            for name, value, start in attrs:
                if value is None:
                    continue
                if name == "id":
                    self.ids.add(html.unescape(value))
                kind = RAW_URL_KINDS.get(name)
                if kind is None and name not in RAW_URL_OTHER:
                    continue
                n = line + block.count("\n", 0, start)
                # Checked as the browser reads the value, character references decoded (where Python's decoding
                # differs from a browser's in an attribute, it may refuse more, never less); reported as written,
                # since the build decodes it when it looks for the file.
                for url in (source_set(html.unescape(value)) if name == "srcset" else [html.unescape(value)]):
                    self.check_url(url, n, value)
                if kind is None:
                    continue
                if kind == "link":
                    found = self.links
                elif name == "src" and element != "img":
                    found = self.files  # a <video>, <audio>, <source> or <iframe>: not a picture
                else:
                    found = self.images
                for url in (source_set(value) if name == "srcset" else [value]):
                    found.append((url, n))

    def raw_block(self, lines: List[Tuple[int, str]], i: int) -> Tuple[str, int]:
        """A raw HTML block from line i: to the next blank line, or past it while a comment is open. A block that
        opens with a comment ends at the line that closes it, so a paragraph or heading right under a one-line
        note to self is still Markdown."""
        number = lines[i][0]
        comment = lines[i][1].lstrip().startswith("<!--")
        raw: List[str] = []
        while i < len(lines) and lines[i][1].strip():
            if MORE.match(lines[i][1]):
                if i + 1 < len(lines) and lines[i + 1][1].strip():
                    raise MarkdownError(lines[i][0], "<!--more--> goes on its own line, after an HTML block, "
                                                     "not inside one")
                break
            raw.append(lines[i][1])
            i += 1
            # The block's last comment or tag, read by the scanner, so a "<!--" in a quoted value opens nothing.
            joined, last = "\n".join(raw), None
            if "<!--" in joined:
                for last in MARKUP.finditer(joined):
                    pass
            if last is not None and last.group("open") is not None:
                while i < len(lines) and not COMMENT_END.search(lines[i][1]):
                    raw.append(lines[i][1])
                    i += 1
                if i >= len(lines):
                    raise MarkdownError(number, "this comment never closes: add --> after it")
                if MORE.match(lines[i][1]):
                    raise MarkdownError(lines[i][0], "this <!--more--> is inside a comment: close the comment "
                                                     "above it with --> first")
                continue
            if comment and last.group(0).startswith("<!--") and last.end() == len(joined.rstrip()):
                break
        block = "\n".join(raw)
        self.raw_tags(block, number)
        return block, i

    def blocks(self, lines: List[Tuple[int, str]], top: bool) -> Tuple[List[str], Optional[int]]:
        out: List[str] = []
        more: Optional[int] = None
        para: List[Tuple[int, str]] = []
        i = 0

        def flush():
            if para:
                out.append(self.paragraph(para))
                para.clear()

        while i < len(lines):
            number, line = lines[i]
            if not line.strip():
                flush()
                i += 1
                continue

            if MORE.match(line):
                flush()
                if not top:
                    raise MarkdownError(number, "<!--more--> goes on its own line, outside quotes and lists")
                if more is not None:
                    raise MarkdownError(number, "<!--more--> appears twice")
                more = len(out)
                i += 1
                continue

            fence = FENCE.match(line)
            if fence:
                flush()
                marker, lang = fence.group(1), fence.group(2)
                closing = re.compile(r"^ {0,3}" + re.escape(marker[0]) + "{" + str(len(marker)) + r",}[ \t]*$")
                body, i = [], i + 1
                while i < len(lines) and not closing.match(lines[i][1]):
                    body.append(lines[i][1])
                    i += 1
                if i >= len(lines):
                    close = marker if len(marker) <= 5 else f"a line of {len(marker)} {marker[0]} characters"
                    raise MarkdownError(number, f"this code block never closes: add {close} on a line of its own")
                cls = f' class="language-{attr(lang)}"' if lang else ""
                # tabindex: a wide block scrolls sideways, and Safari lets a keyboard scroll it only when it can
                # take focus (Chrome and Firefox make such a block focusable by themselves).
                out.append(f'<pre tabindex="0"><code{cls}>' + escape("\n".join(body)) + "</code></pre>")
                i += 1
                continue

            heading = HEADING.match(line)
            if heading:
                flush()
                level = len(heading.group(1))
                if level == 1:
                    raise MarkdownError(number, "a post's # heading is its title, set in the front matter; use ## here")
                if level > 4:
                    raise MarkdownError(number, "headings go to #### at most")
                self.step(level, number, raw=False)
                inner = self.inline((heading.group(2) or "").strip(), number)
                if not inner:
                    raise MarkdownError(number, "this heading is empty")
                out.append(f'<h{level} id="{ID_SLOT}{len(self.headings)}{ID_SLOT}">{inner}</h{level}>')
                self.headings.append(inner)
                i += 1
                continue

            if RULE.match(line):
                flush()
                out.append("<hr>")
                i += 1
                continue

            if QUOTE.match(line):
                flush()
                inner = []
                while i < len(lines) and QUOTE.match(lines[i][1]):
                    inner.append((lines[i][0], QUOTE.match(lines[i][1]).group(1)))
                    i += 1
                inner_blocks, _ = self.blocks(inner, top=False)
                out.append("<blockquote>\n" + "\n".join(inner_blocks) + "\n</blockquote>")
                continue

            bullet, ordered = BULLET.match(line), ORDERED.match(line)
            if bullet or (ordered and (not para or ordered.group(1) == "1")):
                flush()
                block, i = self.list_block(lines, i)
                out.append(block)
                continue

            if RAW_START.match(line):
                flush()
                block, i = self.raw_block(lines, i)
                out.append(block)
                continue

            para.append((number, line))
            i += 1

        flush()
        return out, more

    def list_block(self, lines: List[Tuple[int, str]], i: int) -> Tuple[str, int]:
        def kind(text):
            if BULLET.match(text):
                return "ul"
            m = ORDERED.match(text)
            return ("ol", m.group(2)) if m else None

        def interrupts(text):
            """An indented line that opens a new item rather than continuing this one (CommonMark's rule)."""
            m = ORDERED.match(text)
            return bool(BULLET.match(text)) or bool(m and m.group(1) == "1")

        def nested(number, text):
            """Refuse a list item or code block indented as far as the item's text: lists here are one level, and
            either would be read as part of the list above it, or of its text."""
            body = text.lstrip()
            if len(text[:len(text) - len(body)].expandtabs(4)) < offset:
                return
            if FENCE.match(body):
                raise MarkdownError(number, "a code block can't go inside a list item: end the list, then put the "
                                            "code block at the left edge")
            if interrupts(body):
                raise MarkdownError(number, "lists don't nest: move this item to the left edge, or put the "
                                            "sub-items in a list of their own")

        first = lines[i][1]
        this = kind(first)
        items: List[List[Tuple[int, str]]] = []
        start = ORDERED.match(first).group(1) if this != "ul" else None
        offset = 0  # where the current item's text starts, tabs to four columns
        while i < len(lines):
            number, text = lines[i]
            if not text.strip():
                j = i + 1
                while j < len(lines) and not lines[j][1].strip():
                    j += 1
                if j < len(lines):
                    nested(*lines[j])
                if j < len(lines) and kind(lines[j][1]) == this and not INDENTED.match(lines[j][1]):
                    i = j
                    continue
                break
            if items:
                nested(number, text)
            if items and INDENTED.match(text) and not interrupts(text):
                items[-1].append((number, text))
            elif kind(text) == this:
                m = BULLET.match(text) or ORDERED.match(text)
                items.append([(number, m.group(m.lastindex))])
                offset = len(text[:m.start(m.lastindex)].expandtabs(4))
            elif items and not (kind(text) or MORE.match(text) or FENCE.match(text) or HEADING.match(text)
                                or RULE.match(text) or QUOTE.match(text) or RAW_START.match(text)):
                items[-1].append((number, text))  # a wrapped line, unindented: CommonMark's lazy continuation
            else:
                break
            i += 1
        tag = "ul" if this == "ul" else "ol"
        opening = f'<ol start="{int(start)}">' if tag == "ol" and int(start) != 1 else f"<{tag}>"
        rendered = [opening]
        for item in items:
            rendered.append("<li>" + self.paragraph(item)[3:-4] + "</li>")
        rendered.append(f"</{tag}>")
        return "\n".join(rendered), i


def render(text: str) -> Rendered:
    """Turn a post's Markdown body into HTML. Raises MarkdownError with a 1-based line number."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for control in ("\x00", BREAK, ID_SLOT):
        text = text.replace(control, "")
    lines = list(enumerate(text.split("\n"), start=1))
    renderer = _Renderer()
    blocks, more = renderer.blocks(lines, top=True)
    # Headings take their ids last, so they avoid every id in the post's raw HTML, above them or below.
    ids = [renderer.heading_id(inner) for inner in renderer.headings]
    blocks = [SLOT.sub(lambda m: ids[int(m.group(1))], block) for block in blocks]
    return Rendered("\n".join(blocks), blocks, more, renderer.links, renderer.images, renderer.files,
                    set(renderer.ids), ids)
