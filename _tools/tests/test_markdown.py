import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog.markdown import MarkdownError, render  # noqa: E402


def html(text):
    return render(text).html


class Paragraphs(unittest.TestCase):
    def test_paragraphs_split_on_blank_lines(self):
        self.assertEqual(html("One\ntwo.\n\nThree."), "<p>One\ntwo.</p>\n<p>Three.</p>")

    def test_text_is_escaped(self):
        self.assertEqual(html('a < b & "c" <script>x</script>'),
                         '<p>a &lt; b &amp; "c" &lt;script&gt;x&lt;/script&gt;</p>')

    def test_hard_breaks(self):
        self.assertEqual(html("one  \ntwo\\\nthree"), "<p>one<br>\ntwo<br>\nthree</p>")

    def test_empty_input(self):
        self.assertEqual(html(""), "")
        self.assertEqual(html("\n\n  \n"), "")

    def test_windows_line_endings(self):
        self.assertEqual(html("One\r\n\r\nTwo"), "<p>One</p>\n<p>Two</p>")


class Inline(unittest.TestCase):
    def test_bold_and_italic(self):
        self.assertEqual(html("**bold** and *italic* and ***both***"),
                         "<p><strong>bold</strong> and <em>italic</em> and <strong><em>both</em></strong></p>")

    def test_lone_asterisks_stay(self):
        self.assertEqual(html("2 * 3 * 4 and a*"), "<p>2 * 3 * 4 and a*</p>")

    def test_code_span_is_literal(self):
        self.assertEqual(html("Use `**not bold** <b>` here"),
                         "<p>Use <code>**not bold** &lt;b&gt;</code> here</p>")

    def test_link(self):
        self.assertEqual(html("See [the *note*](https://example.com/a?b=1&c=2)."),
                         '<p>See <a href="https://example.com/a?b=1&amp;c=2">the <em>note</em></a>.</p>')

    def test_link_with_parentheses_in_url(self):
        self.assertEqual(html("[w](https://en.wikipedia.org/wiki/Paan_(food))"),
                         '<p><a href="https://en.wikipedia.org/wiki/Paan_(food)">w</a></p>')

    def test_image(self):
        self.assertEqual(html('![A "jar" of beads](jar.jpg)'),
                         '<p><img src="jar.jpg" alt="A &quot;jar&quot; of beads"></p>')

    def test_image_needs_alt(self):
        with self.assertRaises(MarkdownError) as caught:
            render("Text\n\n![](jar.jpg)")
        self.assertEqual(caught.exception.line, 3)

    def test_javascript_urls_are_refused(self):
        for bad in ("[x](javascript:alert(1))", "[x]( JavaScript:alert(1))", "![x](vbscript:y)", "[x](data:text/html,1)"):
            with self.assertRaises(MarkdownError, msg=bad):
                render(bad)

    def test_links_and_images_are_reported(self):
        out = render("[a](/blog/x/) ![b](pic.png)\n\n[c](https://x.com)")
        self.assertEqual(out.links, [("/blog/x/", 1), ("https://x.com", 3)])
        self.assertEqual(out.images, [("pic.png", 1)])


class Headings(unittest.TestCase):
    def test_levels_two_to_four(self):
        self.assertEqual(html("## Two\n### Three\n#### Four"),
                         '<h2 id="two">Two</h2>\n<h3 id="three">Three</h3>\n<h4 id="four">Four</h4>')

    def test_ids_are_unique(self):
        self.assertEqual(html("## Mint, clove\n\n## Mint clove"),
                         '<h2 id="mint-clove">Mint, clove</h2>\n<h2 id="mint-clove-2">Mint clove</h2>')

    def test_reserved_ids_are_avoided(self):
        self.assertEqual(html("## Page\n\n## Nav"), '<h2 id="page-2">Page</h2>\n<h2 id="nav-2">Nav</h2>')

    def test_heading_with_inline_markup(self):
        self.assertEqual(html("## The *quiet* kings"), '<h2 id="the-quiet-kings">The <em>quiet</em> kings</h2>')

    def test_heading_without_letters_gets_an_id(self):
        self.assertEqual(html("## ₹"), '<h2 id="section">₹</h2>')

    def test_h1_is_refused(self):
        with self.assertRaises(MarkdownError) as caught:
            render("Intro\n\n# Title")
        self.assertEqual(caught.exception.line, 3)

    def test_h5_is_refused(self):
        with self.assertRaises(MarkdownError):
            render("##### Too deep")

    def test_hash_without_space_is_text(self):
        self.assertEqual(html("#hashtag"), "<p>#hashtag</p>")


class Blocks(unittest.TestCase):
    def test_lists(self):
        self.assertEqual(html("- one\n- two\n  continued\n\n1. first\n2. second"),
                         "<ul>\n<li>one</li>\n<li>two\ncontinued</li>\n</ul>\n<ol>\n<li>first</li>\n<li>second</li>\n</ol>")

    def test_ordered_list_keeps_its_start(self):
        self.assertEqual(html("3. three\n4. four"), '<ol start="3">\n<li>three</li>\n<li>four</li>\n</ol>')

    def test_list_after_paragraph(self):
        self.assertEqual(html("Intro:\n- a\n- b"), "<p>Intro:</p>\n<ul>\n<li>a</li>\n<li>b</li>\n</ul>")

    def test_blockquote(self):
        self.assertEqual(html("> **Exhibit 1.** Three levers.\n> Second line.\n>\n> New paragraph."),
                         "<blockquote>\n<p><strong>Exhibit 1.</strong> Three levers.\nSecond line.</p>\n"
                         "<p>New paragraph.</p>\n</blockquote>")

    def test_fenced_code_is_escaped(self):
        self.assertEqual(html("```python\nif a < b:\n    print('**x**')\n```"),
                         "<pre tabindex=\"0\"><code class=\"language-python\">if a &lt; b:\n    print('**x**')</code></pre>")

    def test_unclosed_fence_is_refused(self):
        with self.assertRaises(MarkdownError):
            render("```\ncode")
        with self.assertRaises(MarkdownError) as caught:
            render("`" * 500 + "\ncode")
        self.assertLess(len(str(caught.exception)), 120)

    def test_rule(self):
        self.assertEqual(html("One\n\n---\n\nTwo"), "<p>One</p>\n<hr>\n<p>Two</p>")

    def test_raw_html_block_passes_through(self):
        table = '<table>\n<tr><td>a & b</td></tr>\n</table>'
        self.assertEqual(html("Before\n\n" + table + "\n\nAfter"), "<p>Before</p>\n" + table + "\n<p>After</p>")

    def test_raw_html_urls_are_reported(self):
        out = render('<figure><img src="a.png" alt="a"><a href="/x/">x</a></figure>')
        self.assertEqual(out.images, [("a.png", 1)])
        self.assertEqual(out.links, [("/x/", 1)])

    def test_inline_html_is_escaped(self):
        self.assertEqual(html("A <span>span</span>"), "<p>A &lt;span&gt;span&lt;/span&gt;</p>")


class More(unittest.TestCase):
    def test_more_marker_sets_the_cut(self):
        out = render("One\n\nTwo\n\n<!--more-->\n\nThree")
        self.assertEqual(out.more, 2)
        self.assertEqual(out.html, "<p>One</p>\n<p>Two</p>\n<p>Three</p>")
        self.assertEqual(len(out.blocks), 3)

    def test_no_marker(self):
        self.assertIsNone(render("One").more)



class ReviewFixes(unittest.TestCase):
    """Defects found by the review of 2026-12-05, each pinned by a test."""

    def test_comment_spanning_a_blank_line_stays_one_block(self):
        self.assertEqual(html("Intro.\n\n<!--\nOld paragraph.\n\nAnother old paragraph.\n-->\n\nReal paragraph."),
                         "<p>Intro.</p>\n<!--\nOld paragraph.\n\nAnother old paragraph.\n-->\n<p>Real paragraph.</p>")

    def test_comment_inside_a_tag_block_spanning_a_blank_line(self):
        self.assertEqual(html("<div>\n<!--\n\nx\n-->\n</div>\n\nAfter."), "<div>\n<!--\n\nx\n-->\n</div>\n<p>After.</p>")

    def test_one_line_comment_is_unchanged(self):
        self.assertEqual(html("<!-- note -->\n\nText"), "<!-- note -->\n<p>Text</p>")

    def test_unclosed_comment_is_refused(self):
        with self.assertRaises(MarkdownError) as caught:
            render("A\n\n<!--\n\nnever")
        self.assertEqual(caught.exception.line, 3)

    def test_more_right_under_a_raw_block(self):
        out = render("One.\n\n<figure>x</figure>\n<!--more-->\n\nTwo.")
        self.assertEqual(out.more, 2)
        self.assertEqual(out.html, "<p>One.</p>\n<figure>x</figure>\n<p>Two.</p>")

    def test_more_inside_a_raw_block_is_refused(self):
        with self.assertRaises(MarkdownError):
            render("<div>\n<!--more-->\n</div>")

    def test_more_inside_an_open_comment_is_refused(self):
        """A browser closes the comment at the marker's -->, but the marker is not written: the comment would run on."""
        for text in ("<!--\nold\n<!--more-->\n\nText.", "Intro.\n\n<div><!-- old\n\n<!--more-->\n\nText."):
            with self.subTest(text=text):
                with self.assertRaises(MarkdownError) as caught:
                    render(text)
                self.assertIn("inside a comment", caught.exception.message)

    def test_fence_with_any_info_string(self):
        self.assertEqual(html("```c#\nvar a = 1;\n```\n\nProse.\n\n```js title=app.js\nlet b;\n```"),
                         '<pre tabindex="0"><code class="language-c#">var a = 1;</code></pre>\n<p>Prose.</p>\n'
                         '<pre tabindex="0"><code class="language-js">let b;</code></pre>')

    def test_backtick_fence_info_cannot_hold_backticks(self):
        self.assertEqual(html("```a`b```"), "<p><code>a`b</code></p>")

    def test_emphasis_across_a_soft_line_break(self):
        self.assertEqual(html("This is **a very important\npoint** and *an aside\nthat wraps*."),
                         "<p>This is <strong>a very important\npoint</strong> and <em>an aside\nthat wraps</em>.</p>")

    def test_code_span_in_alt_and_url_stays_plain_text(self):
        self.assertEqual(html('![The `"quiet"` setting](a.jpg)'),
                         '<p><img src="a.jpg" alt="The `&quot;quiet&quot;` setting"></p>')
        out = render("[a](/blog/`x`/)")
        self.assertEqual(out.html, '<p><a href="/blog/`x`/">a</a></p>')
        self.assertEqual(out.links, [("/blog/`x`/", 1)])

    def test_heading_ending_in_an_attached_hash(self):
        self.assertEqual(html("## Learning C#"), '<h2 id="learning-c">Learning C#</h2>')
        self.assertEqual(html("## Closed ##"), '<h2 id="closed">Closed</h2>')

    def test_indented_continuation_starting_with_a_number(self):
        self.assertEqual(html("- The year was\n  1984. It was cold.\n- Next item"),
                         "<ul>\n<li>The year was\n1984. It was cold.</li>\n<li>Next item</li>\n</ul>")

    def test_code_spans_use_whole_backtick_runs(self):
        self.assertEqual(html("Type ``` on its own line, then `code`."),
                         "<p>Type ``` on its own line, then <code>code</code>.</p>")
        self.assertEqual(html("`a``b`"), "<p><code>a``b</code></p>")

    def test_long_backtick_run_is_fast(self):
        import time
        start = time.perf_counter()
        render("Text " + "`" * 10000 + " x")
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_errors_and_links_report_their_own_line(self):
        out = render("First line\nsecond [x](missing.html) line")
        self.assertEqual(out.links, [("missing.html", 2)])
        with self.assertRaises(MarkdownError) as caught:
            render("Words\nmore words\n![](a.jpg)")
        self.assertEqual(caught.exception.line, 3)

    def test_more_block_tags(self):
        for tag in ("figcaption", "li", "tr", "tbody", "summary", "dt"):
            self.assertEqual(html(f"<{tag}>x</{tag}>"), f"<{tag}>x</{tag}>", tag)

    def test_heading_ids_skip_ids_written_in_raw_html(self):
        self.assertEqual(html('## Results\n\n<div id="results">x</div>'),
                         '<h2 id="results-2">Results</h2>\n<div id="results">x</div>')

    def test_raw_html_urls_unquoted_and_srcset(self):
        self.assertEqual(render('<figure><img src=a.png alt="a"></figure>').images, [("a.png", 1)])
        out = render('<picture><source srcset="a.webp 1x, b.webp 2x"><img src="c.png" alt="c"></picture>')
        self.assertEqual(out.images, [("a.webp", 1), ("b.webp", 1), ("c.png", 1)])


class SecondReview(unittest.TestCase):
    """Defects confirmed by the second review, each pinned by a test."""

    def test_paragraph_right_under_a_one_line_comment_is_markdown(self):
        out = render("Intro.\n\n<!-- TODO: check the figure -->\nPrices are < 5 & rising **fast**, "
                     "see [the post](missing/).\n\nEnd.")
        self.assertEqual(out.html, "<p>Intro.</p>\n<!-- TODO: check the figure -->\n"
                                   "<p>Prices are &lt; 5 &amp; rising <strong>fast</strong>, see "
                                   '<a href="missing/">the post</a>.</p>\n<p>End.</p>')
        self.assertEqual(out.links, [("missing/", 4)])

    def test_heading_right_under_a_comment_is_a_heading(self):
        self.assertEqual(html("<!-- section two -->\n## Results\n\nText."),
                         '<!-- section two -->\n<h2 id="results">Results</h2>\n<p>Text.</p>')

    def test_comment_over_several_lines_then_text(self):
        self.assertEqual(html("<!--\nold\n-->\nNew **text**."), "<!--\nold\n-->\n<p>New <strong>text</strong>.</p>")

    def test_tag_after_a_comment_on_its_line_stays_one_block(self):
        self.assertEqual(html("<!-- a --> <div>\nx **y**\n</div>"), "<!-- a --> <div>\nx **y**\n</div>")

    def test_list_item_wrapped_onto_an_unindented_line(self):
        self.assertEqual(html("- a long item that\nwraps here\n- b"),
                         "<ul>\n<li>a long item that\nwraps here</li>\n<li>b</li>\n</ul>")
        self.assertEqual(html("1. a long item that\nwraps here\n2. b"),
                         "<ol>\n<li>a long item that\nwraps here</li>\n<li>b</li>\n</ol>")

    def test_a_block_still_ends_a_list(self):
        for block, out in (("## Next", '<h2 id="next">Next</h2>'), ("---", "<hr>"), ("<div>x</div>", "<div>x</div>"),
                           ("> q", "<blockquote>\n<p>q</p>\n</blockquote>")):
            with self.subTest(block=block):
                self.assertEqual(html("- a\n" + block), "<ul>\n<li>a</li>\n</ul>\n" + out)
        self.assertEqual(render("- a\n<!--more-->\n\nb").more, 1)
        self.assertEqual(html("- a\n2. b"), '<ul>\n<li>a</li>\n</ul>\n<ol start="2">\n<li>b</li>\n</ol>')

    def test_hard_break_inside_a_code_span_stays_code(self):
        self.assertEqual(html("Path `C:\\\nfoo` here"), "<p>Path <code>C:\\\nfoo</code> here</p>")
        self.assertEqual(html("Run `make  \nall` now."), "<p>Run <code>make  \nall</code> now.</p>")

    def test_hard_breaks_outside_code_still_work(self):
        self.assertEqual(html("`a`  \nb\\\nc"), "<p><code>a</code><br>\nb<br>\nc</p>")
        self.assertEqual(html("- one  \ntwo"), "<ul>\n<li>one<br>\ntwo</li>\n</ul>")
        self.assertEqual(html("Ends in a backslash\\"), "<p>Ends in a backslash\\</p>")


class OneLevelLists(unittest.TestCase):
    """Lists are one level: a list item or code block indented under an item would be flattened into the list or its
    text, so the build stops on it instead."""

    def error(self, text):
        with self.assertRaises(MarkdownError) as caught:
            render(text)
        return caught.exception

    def test_an_item_indented_under_another_is_refused(self):
        for text, line in (("- Spices\n  - mint\n  - clove\n- Paan", 2), ("1. One\n   - a\n2. Two", 2),
                           ("1. One\n   1. a\n2. Two", 2), ("- a\n\n  - b", 3), ("- a\n    - b", 2), ("- a\n\t- b", 2),
                           ("Intro.\n\n> - a\n>   - b", 4), ("* a\n  + b", 2)):
            with self.subTest(text=text):
                error = self.error(text)
                self.assertEqual(error.line, line)
                self.assertIn("lists don't nest", error.message)

    def test_a_code_block_indented_under_an_item_is_refused(self):
        for text, line in (("1. Install the logger:\n   ```\n   pip install pyserial\n   python log.py\n   ```\n2. Run",
                            2),
                           ("1. Install:\n\n   ```\n   pip install pyserial\n   ```\n2. Run", 3),
                           ("- a\n  ~~~\n  x\n  ~~~", 2)):
            with self.subTest(text=text):
                error = self.error(text)
                self.assertEqual(error.line, line)
                self.assertIn("code block", error.message)

    def test_items_short_of_the_text_above_them_are_still_siblings(self):
        self.assertEqual(html("- a\n - b"), "<ul>\n<li>a</li>\n<li>b</li>\n</ul>")
        self.assertEqual(html("-   a\n  - b"), "<ul>\n<li>a</li>\n<li>b</li>\n</ul>")
        self.assertEqual(html("1. a\n  - b"), "<ol>\n<li>a</li>\n</ol>\n<ul>\n<li>b</li>\n</ul>")
        self.assertEqual(html("- The year was\n  1984. It was cold."),
                         "<ul>\n<li>The year was\n1984. It was cold.</li>\n</ul>")

    def test_code_after_a_list_still_builds(self):
        self.assertEqual(html("1. Install:\n\n```\npip install pyserial\n```\n\n2. Run"),
                         '<ol>\n<li>Install:</li>\n</ol>\n<pre tabindex="0"><code>pip install pyserial</code></pre>\n'
                         '<ol start="2">\n<li>Run</li>\n</ol>')


class LinesOpeningWithAnInlineTag(unittest.TestCase):
    """Raw HTML opens only with a block tag. A line that opens with <img>, <a> or another inline tag would show on
    the page as typed, with no picture and none of a picture's checks, so the build stops on it."""

    def error(self, text):
        with self.assertRaises(MarkdownError) as caught:
            render(text)
        return caught.exception

    def test_a_lone_picture_tag_stops_the_build(self):
        error = self.error('Intro.\n\n<img src="jars.jpg" alt="Four jars of beads" width="384" height="216">')
        self.assertEqual(error.line, 3)
        self.assertEqual(error.message, "this <img> would show on the page as typed, since raw HTML must open with "
                                        "a block tag: put it inside <p> or <figure>, or write it in Markdown")

    def test_other_inline_tags_stop_it_too(self):
        for text, line in (('<a href="/blog/x/">x</a>', 1), ("<span>s</span>", 1), ("</a>", 1), ("<BR>", 1),
                           ("   <strong>Note:</strong> this.", 1), ("Text\n<em>more</em>", 2),
                           ('> <img src="a.png" alt="a">', 1), ('- one\n- <img src="a.png" alt="a">', 2),
                           ("- one\n<b>two</b>", 2)):
            with self.subTest(text=text):
                self.assertEqual(self.error(text).line, line)

    def test_block_tags_text_and_code_are_unchanged(self):
        for text, out in (('<figure><img src="a.png" alt="a"></figure>', '<figure><img src="a.png" alt="a"></figure>'),
                          ('<p><a href="/x/">x</a></p>', '<p><a href="/x/">x</a></p>'),
                          ("A <span>span</span>", "<p>A &lt;span&gt;span&lt;/span&gt;</p>"),
                          ("<slug>.md is the file", "<p>&lt;slug&gt;.md is the file</p>"),
                          ("<https://example.com>", "<p>&lt;https://example.com&gt;</p>"),
                          ("<a@b.com> and <3", "<p>&lt;a@b.com&gt; and &lt;3</p>"),
                          ('`<img src="a.png">` is a tag', '<p><code>&lt;img src="a.png"&gt;</code> is a tag</p>'),
                          ('```html\n<img src="a.png">\n```', '<pre tabindex="0"><code class="language-html">'
                                                                  '&lt;img src="a.png"&gt;</code></pre>')):
            with self.subTest(text=text):
                self.assertEqual(html(text), out)


class RawTags(unittest.TestCase):
    """Raw HTML's addresses are read from its real tags only: never from comments or text (third review)."""

    def test_commented_out_tag_is_not_checked(self):
        for text in ('<!-- <img src="old-chart.png" alt="Old chart"> -->',
                     '<!--\nold note\n<img src="old-chart.png" alt="Old chart"> -->',
                     '<!-- <a href="javascript:alert(1)">x</a> -->'):
            with self.subTest(text=text):
                out = render(text)
                self.assertEqual((out.images, out.links), ([], []))

    def test_code_shown_as_text_in_a_table_is_not_checked(self):
        out = render('<table>\n<tr><td>src</td><td><code>src="logo.png"</code></td></tr>\n'
                     '<tr><td><code>&lt;img src="logo.png"&gt;</code></td><td><code>href=/old-page</code></td></tr>\n'
                     '</table>')
        self.assertEqual((out.images, out.links), ([], []))

    def test_words_inside_an_attribute_value_are_not_checked(self):
        out = render('<figure><img src="a.png" alt="write src=b.png here" data-src="lazy.png"></figure>')
        self.assertEqual(out.images, [("a.png", 1)])

    def test_malformed_tags_a_browser_follows_are_still_checked(self):
        self.assertEqual(render('<div><img src="m.png"alt="x"></div>').images, [("m.png", 1)])
        self.assertEqual(render("<div><a href=\"q/\" title=it's>q</a></div>").links, [("q/", 1)])
        self.assertEqual(render('<div><a title="a > b" href="r/">r</a></div>').links, [("r/", 1)])
        self.assertEqual(render('<DIV><IMG SRC="u.png" ALT="u"></DIV>').images, [("u.png", 1)])
        self.assertEqual(render('<figure><img src="v.png" alt="v"\n\nNext.').images, [("v.png", 1)])

    def test_a_tag_over_several_lines_is_checked_on_its_attribute_line(self):
        self.assertEqual(render('<figure>\n<img\n  src="chart.png"\n  alt="A chart">\n</figure>').images,
                         [("chart.png", 3)])
        with self.assertRaises(MarkdownError) as caught:
            render('Intro.\n\n<p><a\n  href="javascript:alert(1)">x</a></p>')
        self.assertEqual(caught.exception.line, 4)

    def test_addresses_report_their_own_line(self):
        self.assertEqual(render('<div>\n<p>x</p>\n<a href="b/">b</a>\n</div>').links, [("b/", 3)])
        self.assertEqual(render('<div>\n<!--\n\nx\n-->\n<a href="c/">c</a> <img src="d.png" alt="d">\n</div>').links,
                         [("c/", 6)])
        self.assertEqual(render('Intro.\n\n> <div>\n> <a href="e/">e</a>\n> </div>').links, [("e/", 4)])

    def test_a_tag_with_no_closing_bracket_is_fast(self):
        import time
        start = time.perf_counter()
        render("<div " + 'a="x" b = y ' * 3000)
        render("<div>" + "<x a=b " * 3000)
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_heading_ids_ignore_ids_written_only_as_code_or_text(self):
        for text in ('Jump to [the setup](#setup).\n\n## Setup\n\n```html\n<section id="setup">\n```',
                     '## Setup\n\nUse `<a id="setup">` for it.',
                     '## Setup\n\nWrite id="setup" in prose.',
                     '## Setup\n\n<div data-id="setup">x</div>',
                     '## Setup\n\n<!-- <div id="setup"> -->'):
            with self.subTest(text=text):
                self.assertIn('<h2 id="setup">Setup</h2>', html(text))

    def test_heading_ids_skip_every_id_in_raw_tags(self):
        self.assertTrue(html('## Results\n\n<div id=results>x</div>').startswith('<h2 id="results-2">'))
        self.assertTrue(html("## Note\n\n> <div id='note'>x</div>").startswith('<h2 id="note-2">'))
        self.assertTrue(html('<p id="intro">x</p>\n\n## Intro').endswith('<h2 id="intro-2">Intro</h2>'))


class Accessibility(unittest.TestCase):
    """Rules from the accessibility review, each pinned by a test."""

    def test_raw_img_needs_alt_text(self):
        with self.assertRaises(MarkdownError) as caught:
            render('Intro.\n\n<figure>\n<img src="/img/airframe.jpg">\n<figcaption>The airframe</figcaption>\n</figure>')
        self.assertEqual(caught.exception.line, 4)
        self.assertIn('/img/airframe.jpg', caught.exception.message)
        self.assertIn('alt="what it shows"', caught.exception.message)
        for text in ('<p><img src="a.png" data-alt="x"></p>', '<p><img src="a.png" title="alt=x"></p>',
                     '<P><IMG SRC="a.png"></P>', '<picture><source srcset="a.webp"><img srcset="a.png"></picture>'):
            with self.subTest(text=text), self.assertRaises(MarkdownError):
                render(text)

    def test_raw_img_with_alt_or_marked_as_decoration_builds(self):
        for text in ('<figure><img src="a.png" alt="A chart"></figure>', '<figure><img src="a.png" ALT=""></figure>',
                     '<figure><img src="a.png" alt></figure>', '<!-- <img src="a.png"> -->',
                     '<p>Write <code>&lt;img src="a.png"&gt;</code> with alt text.</p>'):
            with self.subTest(text=text):
                render(text)

    def test_a_heading_may_not_skip_a_level(self):
        with self.assertRaises(MarkdownError) as caught:
            render("Intro.\n\n### Straight to three")
        self.assertEqual(caught.exception.line, 3)
        self.assertIn("use ## here", caught.exception.message)
        with self.assertRaises(MarkdownError) as caught:
            render("## Two\n\nText.\n\n#### Four")
        self.assertEqual(caught.exception.line, 5)
        self.assertIn("use ### here", caught.exception.message)
        with self.assertRaises(MarkdownError):
            render("## Two\n\n> #### Quoted four")

    def test_a_code_block_takes_keyboard_focus(self):
        """A wide block scrolls sideways; Safari lets a keyboard reach it only when it can take focus."""
        self.assertEqual(html("```\nx\n```"), '<pre tabindex="0"><code>x</code></pre>')
        self.assertEqual(html("> ~~~\n> y\n> ~~~"), '<blockquote>\n<pre tabindex="0"><code>y</code></pre>\n</blockquote>')

    def test_headings_may_step_back_up_any_number_of_levels(self):
        self.assertEqual(html("## A\n### B\n#### C\n## D\n### E"),
                         '<h2 id="a">A</h2>\n<h3 id="b">B</h3>\n<h4 id="c">C</h4>\n<h2 id="d">D</h2>\n<h3 id="e">E</h3>')

    def test_a_markdown_heading_may_go_one_level_under_a_raw_one(self):
        """A raw <h2> is a real heading on the page, so a ### under it is in order."""
        for text in ('<h2 id="setup-steps">Setup</h2>\n\n### Details\n\nText.',
                     '<H2>Setup</H2>\n\n### Details',
                     '<section>\n<h2>Setup</h2>\n<p>x</p>\n</section>\n\n### Details',
                     '## A\n\n<div><h3>B</h3><h4>C</h4></div>\n\n## D\n\n### E',
                     '> <h2>Quoted</h2>\n\n### Details'):
            with self.subTest(text=text):
                render(text)

    def test_a_heading_may_not_skip_a_level_under_a_raw_one(self):
        with self.assertRaises(MarkdownError) as caught:
            render("<h2>A</h2>\n\n#### B")
        self.assertEqual(caught.exception.line, 3)
        self.assertIn("under the <h2> above, use ### here", caught.exception.message)

    def test_a_raw_heading_may_not_skip_a_level(self):
        with self.assertRaises(MarkdownError) as caught:
            render("Intro.\n\n<h4>Four</h4>")
        self.assertEqual(caught.exception.line, 3)
        self.assertIn("under the post's title (its #), use <h2> here", caught.exception.message)
        with self.assertRaises(MarkdownError) as caught:
            render("## Two\n\n<div>\n<p>x</p>\n<h4>Four</h4>\n</div>")
        self.assertEqual(caught.exception.line, 5)
        self.assertIn("under the ## heading above, use <h3> here", caught.exception.message)
        with self.assertRaises(MarkdownError):
            render("<section><h2>A</h2><h4>B</h4></section>")

    def test_a_commented_out_raw_heading_does_not_count(self):
        render("<!-- <h4>Later</h4> -->\n\n## Two")
        render('<p>Write <code>&lt;h4&gt;</code> for a small heading.</p>\n\n## Two')


class RawH1(unittest.TestCase):
    """The post's title is its only h1: a raw <h1> is refused as a # is."""

    def test_a_raw_h1_is_refused(self):
        for text, line in (("Intro.\n\n<h1>A second title</h1>", 3),
                           ("## Two\n\n<div>\n<p>x</p>\n<H1 class=big>Big</H1>\n</div>", 5),
                           ("Intro.\n\n> <h1>Quoted</h1>", 3),
                           ("<section><h2>A</h2><h1>B</h1></section>", 1)):
            with self.subTest(text=text):
                with self.assertRaises(MarkdownError) as caught:
                    render(text)
                self.assertEqual(caught.exception.line, line)
                self.assertIn("title", caught.exception.message)
                self.assertIn("use <h2> here", caught.exception.message)

    def test_an_h1_written_as_code_or_commented_out_is_not_a_heading(self):
        for text in ("<!-- <h1>Old title</h1> -->\n\nText.", "<p>Write <code>&lt;h1&gt;</code> for a title.</p>",
                     "```html\n<h1>x</h1>\n```", "Use `<h1>` once.", "A <h1> in prose is text.",
                     '<p><span title="<h1>">x</span></p>'):
            with self.subTest(text=text):
                render(text)


class AddressesAsABrowserReadsThem(unittest.TestCase):
    """A raw HTML address is checked as a browser reads it: character references decoded, then tab, LF and CR
    removed anywhere and C0 controls and spaces in front, as its URL parser does."""

    SPELLINGS = ("&#106;avascript:alert(1)", "&#x6A;avascript:alert(1)", "&#0000106;avascript:alert(1)",
                 "java&#9;script:alert(1)", "java&Tab;script:alert(1)", "java&NewLine;script:alert(1)",
                 "java\tscript:alert(1)", "java\nscript:alert(1)", "javascript&colon;alert(1)",
                 "&#32;javascript:alert(1)", "\x1f javascript:alert(1)", " \t\njavascript:alert(1)",
                 "JaVa&#83;cript:alert(1)", "&#118;bscript:x", "&#100;ata:text/html,x")

    def test_an_encoded_or_split_scheme_is_refused(self):
        for value in self.SPELLINGS:
            for tag in (f'<p><a href="{value}">x</a></p>', f"<p><a href='{value}'>x</a></p>",
                        f'<figure><img src="{value}" alt="x"></figure>', f'<video poster="{value}"></video>'):
                with self.subTest(tag=tag), self.assertRaises(MarkdownError):
                    render(tag)

    def test_a_form_or_embed_address_is_refused(self):
        """A form's action, a button's formaction and an object's data run or load an address too."""
        for value in ("javascript:alert(1)", "&#106;avascript:alert(1)", "data:text/html,hi", "vbscript:x"):
            for tag in (f'<form action="{value}"><button>Subscribe</button></form>',
                        f'<div><button formaction="{value}" form="f">Go</button></div>',
                        f'<div><input type="submit" formaction={value}></div>',
                        f'<div><object data="{value}" width="10" height="10"></object></div>'):
                with self.subTest(tag=tag), self.assertRaises(MarkdownError):
                    render(tag)

    def test_a_form_or_embed_address_is_not_taken_for_a_link_or_picture(self):
        out = render('<form action="https://example.com/subscribe"><button formaction="/send">Go</button></form>\n\n'
                     '<div><object data="chart.svg" width="10" height="10"></object></div>')
        self.assertEqual((out.links, out.images, out.files), ([], [], []))

    def test_an_encoded_scheme_in_a_srcset_is_refused(self):
        for value in ('a.png 1x, &#100;ata:image/png,x 2x', 'a.png 1x&#44; data:image/png,x 2x'):
            with self.subTest(value=value), self.assertRaises(MarkdownError):
                render(f'<picture><source srcset="{value}"><img src="a.png" alt="a"></picture>')

    def test_the_error_names_the_address_as_written_on_its_line(self):
        with self.assertRaises(MarkdownError) as caught:
            render('Intro.\n\n<p>\n<a href="&#106;avascript:alert(1)">x</a>\n</p>')
        self.assertEqual(caught.exception.line, 4)
        self.assertIn("&#106;avascript:alert(1)", caught.exception.message)
        self.assertIn("javascript:", caught.exception.message)
        with self.assertRaises(MarkdownError) as caught:
            render('<p><a href="java\nscript:alert(1)">x</a></p>')
        self.assertNotIn("\n", str(caught.exception))

    def test_markdown_addresses_go_through_the_same_check(self):
        for text in ("[x](\x03javascript:alert(1))", "![x](\x1fdata:image/png,x)", "[x](\x0e\x0fvbscript:y)"):
            with self.subTest(text=text), self.assertRaises(MarkdownError):
                render(text)

    def test_ordinary_addresses_still_build(self):
        out = render('<p><a href="https://example.com/?q=java&amp;script=1">a</a> <a href="javascript-tips/">b</a> '
                     '<a href="notes/javascript:x">c</a> <a href="&#47;blog&#47;">d</a></p>\n\n'
                     '<figure><img src="data-chart.png" alt="x" srcset="data-chart.png 1x, data-2x.png 2x"></figure>'
                     "\n\n[e](javascript-tips/) ![f](data-chart.png)")
        self.assertEqual(out.links, [("https://example.com/?q=java&amp;script=1", 1), ("javascript-tips/", 1),
                                     ("notes/javascript:x", 1), ("&#47;blog&#47;", 1), ("javascript-tips/", 5)])
        self.assertEqual(out.images, [("data-chart.png", 3), ("data-chart.png", 3), ("data-2x.png", 3),
                                      ("data-chart.png", 5)])


class SpacesInAddresses(unittest.TestCase):
    """A Markdown address ends at a space, so a picture or link with one is not read; the build says so, and how
    to write it, rather than show the text as typed."""

    SHOT = "Screenshot%202026-12-05%20at%2010.30.12.png"

    def error(self, text):
        with self.assertRaises(MarkdownError) as caught:
            render(text)
        return caught.exception

    def test_a_picture_with_a_space_in_its_address_is_an_error(self):
        error = self.error("Intro.\n\n![The shed at dusk](Screenshot 2026-12-05 at 10.30.12.png)")
        self.assertEqual(error.line, 3)
        self.assertIn("%20", error.message)
        self.assertIn(self.SHOT, error.message)
        self.assertIn("rename", error.message)

    def test_a_link_with_a_space_in_its_address_is_an_error(self):
        for text, fixed in (("See [the report](My Report.pdf).", "My%20Report.pdf"),
                            ("See [the post](/blog/my post/).", "/blog/my%20post/"),
                            ("See [the site](https://example.com/a page).", "https://example.com/a%20page"),
                            ("[![A shot](my shot.png)](https://example.com/)", "my%20shot.png")):
            with self.subTest(text=text):
                self.assertIn(fixed, self.error(text).message)
        self.assertIn("link", self.error("See [the report](My Report.pdf).").message)
        self.assertIn("picture", self.error("[![A shot](my shot.png)](https://example.com/)").message)

    def test_the_error_is_on_the_line_the_picture_starts(self):
        self.assertEqual(self.error("Words\nand ![a shot](my shot.png) here.").line, 2)
        error = self.error("Words.\n\n![a shot](Screenshot 2026-12-05\nat 10.30.12.png)")
        self.assertEqual(error.line, 3)
        self.assertIn(self.SHOT, error.message)

    def test_a_narrow_space_is_encoded_as_itself(self):
        """macOS writes a narrow no-break space before AM or PM in a screenshot's name."""
        self.assertIn("10.30.12%E2%80%AFAM.png", self.error("![a shot](Screenshot at 10.30.12 AM.png)").message)

    def test_a_narrow_space_is_named_and_the_file_renamed(self):
        """%20 would not reach a file whose space is a narrow no-break space, so the message names that space and
        says to rename the file, or to write the address exactly as shown, never to write each space as %20."""
        message = self.error("![The shed](Screenshot 2026-12-05 at 10.30.12\u202fAM.png)").message
        self.assertIn("narrow no-break space", message)
        self.assertIn("12-hour clock", message)
        self.assertIn("rename the file", message)
        self.assertIn("Screenshot%202026-12-05%20at%2010.30.12%E2%80%AFAM.png", message)
        self.assertNotIn("write each space as %20", message)

    def test_a_title_after_the_address_is_named(self):
        for text in ('![The shed](shed.png "At dusk")', "[the site](https://example.com/ 'Example')"):
            with self.subTest(text=text):
                message = self.error(text).message
                self.assertIn("title", message)
                self.assertNotIn("%20", message)

    def test_an_address_written_with_percent_20_is_read(self):
        self.assertEqual(html(f"![The shed]({self.SHOT})"), f'<p><img src="{self.SHOT}" alt="The shed"></p>')

    def test_prose_with_brackets_is_text(self):
        for text in ("He wrote [sic] (twice).", "[1](see p. 4)", "a [b](c d) e", "Prices [in INR](approx, 2026).",
                     "Use [brackets](like this) for asides.", "[x](i.e. this one)", "[a](see fig. 3.2)",
                     "Write `![a shot](my shot.png)` for a picture.", "[x]( )", "[a] (b c.png)"):
            with self.subTest(text=text):
                self.assertNotIn("<a", html(text))
                self.assertNotIn("<img", html(text))

    def test_a_long_or_unclosed_address_is_fast(self):
        import time
        start = time.perf_counter()
        render("[a](" + "word " * 20000)
        render("![a](" * 3000 + "x y")
        for text in ("![a](a" + " " * 20000 + "b)", "![a](a" + " " * 20000 + '"t")'):
            with self.assertRaises(MarkdownError):
                render(text)
        self.assertLess(time.perf_counter() - start, 1.0)


class TagsInOnePass(unittest.TestCase):
    """Comments and tags are read in one pass from the left, as a browser's tokenizer reads them."""

    def test_a_comment_opener_inside_a_quoted_value_hides_nothing(self):
        out = render('<p><img alt="<!--" src="w.png"><span title="-->">x</span></p>')
        self.assertEqual(out.images, [("w.png", 1)])
        with self.assertRaises(MarkdownError):
            render('<p><a title="<!--" href="javascript:alert(1)">x</a><span title="-->">y</span></p>')

    def test_a_tag_after_a_comment_holding_a_tag_is_read(self):
        out = render('<div><!-- <a href="old/"> --><a href="new/">n</a><!-- x > y --><img src="a.png" alt="a"></div>')
        self.assertEqual((out.links, out.images), ([("new/", 1)], [("a.png", 1)]))

    def test_a_quote_left_open_in_a_raw_block_is_refused(self):
        """A browser runs an unclosed quoted value on into the next blocks, hiding them or reading their text as
        attributes, so the build stops on one, on the attribute's line."""
        for text, line, name, mark in (
                ('<figure><img src="jar.png" alt="A jar of beads></figure>\n\nThe second paragraph.', 1, "alt", '"'),
                ('<div><a title="\n\nx" href="javascript:alert(document.domain)" class="', 1, "title", '"'),
                ("Intro.\n\n<p><img src='a.png'\n  alt='it></p>", 4, "alt", "'"),
                ('<div>x</div class="y>\n\nText.', 1, "class", '"')):
            with self.subTest(text=text):
                with self.assertRaises(MarkdownError) as caught:
                    render(text)
                self.assertEqual(caught.exception.line, line)
                self.assertIn(f"{name}=", caught.exception.message)
                self.assertIn(f"closing {mark}", caught.exception.message)

    def test_quotes_a_browser_closes_still_build(self):
        for text in ("<div><a href=\"q/\" title=it's>q</a></div>", '<p>It\'s a "fine" day.</p>',
                     '<figure><img src="a.png" alt="over\ntwo lines"></figure>', "<p><img src=a.png alt='\"'></p>"):
            with self.subTest(text=text):
                render(text)

    def test_a_comment_opener_inside_a_quoted_value_does_not_hold_the_block_open(self):
        for tag in ('<figure><img src="/img/og-default.png" alt="An arrow, <!-- in HTML"><figcaption>Card</figcaption>'
                    '</figure>', '<div title="How to write <!-- in HTML">A note.</div>'):
            for after in ("\n\n<!-- todo: check -->", ""):
                with self.subTest(tag=tag, after=after):
                    out = render(tag + "\n\n## Notes\n\nSome **bold** text, and a [link](/nowhere/)." + after)
                    self.assertIn('<h2 id="notes">Notes</h2>', out.html)
                    self.assertIn("<strong>bold</strong>", out.html)
                    self.assertEqual(out.links, [("/nowhere/", 5)])

    def test_a_block_that_opens_with_a_comment_ends_where_the_browser_closes_it(self):
        self.assertEqual(html("<!-- note --!>\n## Results\n\nText."),
                         '<!-- note --!>\n<h2 id="results">Results</h2>\n<p>Text.</p>')
        self.assertEqual(html("<!--\nold --!>\nNew **text**."), "<!--\nold --!>\n<p>New <strong>text</strong>.</p>")
        self.assertEqual(html("<!-- a --> <img src=x.png alt=-->\nb **c**"), "<!-- a --> <img src=x.png alt=-->\nb **c**")

    def test_a_comment_ends_where_a_browser_ends_it(self):
        """A browser ends a comment at --> or --!>, and <!--> and <!---> are whole (empty) comments."""
        for opener, closer in (("<!-- a ", "--!>"), ("<!-- a ", "--->"), ("<!--", ">"), ("<!--", "->"),
                               ("<!-- a ", "--!-->")):
            text = f'<div>{opener}{closer}<img src="w.png" alt="w"><!-- b --></div>'
            with self.subTest(text=text):
                self.assertEqual(render(text).images, [("w.png", 1)])
        for text in ('<!-- note to self --!>\n<p><a href="javascript:alert(document.domain)">click</a></p>\n'
                     '<!-- end -->',
                     '<div><!-- a --!><a href="vbscript:x">two</a><!-- b --></div>',
                     '<div><!-- a --!><h4>Skipped a level</h4><!-- b --></div>',
                     '<div><!-- a --!><img src="gone.png"><!-- b --></div>',
                     '<div><!-- a --!><h1>A second title</h1><!-- b --></div>'):
            with self.subTest(text=text), self.assertRaises(MarkdownError):
                render(text)

    def test_a_comment_opener_inside_a_bogus_comment_or_end_tag_opens_nothing(self):
        """<? …>, <! …>, <!DOCTYPE …> and </ followed by no letter end at the first >, and an end tag at the first
        > outside a quoted value, so a "<!--" inside one hides nothing from the checks."""
        for skipped in ("<? <!-- ?>", "<! <!-- >", "<!- <!-- >", "<!DOCTYPE <!-- >", "</ <!-- >", "</1 <!-- >",
                        '</span title="<!-- > -->">', "</span <!-- >"):
            text = f'<div>{skipped}<img src="w.png" alt="w"><!-- --></div>'
            with self.subTest(text=text):
                self.assertEqual(render(text).images, [("w.png", 1)])
        with self.assertRaises(MarkdownError):
            render('<div><? <!-- ?><a href="javascript:alert(1)">one</a><!-- --></div>')
        self.assertEqual(render('<div><span title="a">x</span></div>\n\n<p>y</p>').html,
                         '<div><span title="a">x</span></div>\n<p>y</p>')


if __name__ == "__main__":
    unittest.main()
