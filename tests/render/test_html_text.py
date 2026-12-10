import pytest

from umail.render.html_text import html_to_text, normalize_text


def test_paragraphs_lists_and_line_breaks() -> None:
    html = (
        "<p>Hello <b>Andre</b>,</p><p>Bye<br>Pat</p>"
        "<ul><li>First</li><li>Second <i>item</i></li></ul>"
        "<ol><li>One</li><li>Two</li></ol>"
    )

    assert html_to_text(html) == (
        "Hello Andre,\n\nBye\nPat\n\n- First\n- Second item\n\n1. One\n2. Two"
    )


def test_scripts_styles_comments_and_head_are_dropped() -> None:
    html = (
        "<html><head><title>T</title><style>p{}</style></head><body>"
        "<script>alert(1)</script><!-- note --><p>Text</p><noscript>js</noscript>"
        "</body></html>"
    )

    assert html_to_text(html) == "Text"


@pytest.mark.parametrize(
    "attribute",
    [
        'style="display:none"',
        'style="color:red; DISPLAY : NONE"',
        'style="visibility:hidden"',
        'style="mso-hide:all"',
        "hidden",
    ],
)
def test_hidden_elements_are_dropped(attribute: str) -> None:
    html = f"<div {attribute}>preheader junk</div><p>Visible</p>"

    assert html_to_text(html) == "Visible"


def test_links_show_their_target() -> None:
    html = (
        '<a href="https://pay.example.com/i/1">ready</a> '
        '<a href="https://example.com">https://example.com</a> '
        '<a href="mailto:me@x.com">write</a> '
        '<a href="javascript:alert(1)">bad</a> '
        '<a href="https://img.example.com/x"><img src="https://t/p.gif"></a>'
    )

    assert html_to_text(html) == (
        "ready (https://pay.example.com/i/1) https://example.com "
        "write (me@x.com) bad https://img.example.com/x"
    )


def test_images_are_ignored() -> None:
    assert html_to_text('<p>a<img src="https://tracker/p.gif">b</p>') == "ab"


def test_preformatted_text_keeps_its_layout() -> None:
    assert (
        html_to_text("<p>x</p><pre>  keep\n    this</pre>") == "x\n\n  keep\n    this"
    )


def test_table_cells_are_separated_and_rows_get_lines() -> None:
    html = (
        "<table><tr><td>Name</td><td>Qty</td></tr>"
        + "<tr><td>Pens</td><td>3</td></tr></table>"
    )

    assert html_to_text(html) == "Name Qty\nPens 3"


def test_whitespace_entities_and_invisible_characters() -> None:
    html = "<p>a&nbsp;&nbsp;b\n\n   c</p><p>&zwnj;&#8203;­</p><p>d</p>"

    assert html_to_text(html) == "a b c\n\nd"


def test_malformed_html_does_not_fail() -> None:
    assert html_to_text("<p>One<div>Two</p></span><b>Three") == "One\nTwo\n\nThree"


def test_deeply_nested_html_falls_back_to_a_flat_dump() -> None:
    html = "<div>" * 5000 + "deep" + "</div>" * 5000

    assert html_to_text(html) == "deep"


def test_normalize_text() -> None:
    raw = "a\r\nb  \r\n\r\n\r\n\r\nc\xa0d​\n"

    assert normalize_text(raw) == "a\nb\n\nc d"
