"""Plain-text extraction from the HTML (or text) body of an email."""

import re
from typing import final

from bs4 import BeautifulSoup
from bs4.element import NavigableString, PageElement, Tag

# Whole subtrees that never contain readable text.
_SKIPPED = frozenset(
    {"script", "style", "head", "title", "template", "noscript", "svg",
     "iframe", "object", "embed", "canvas", "audio", "video", "map"}
)  # fmt: skip
# Paragraph-like elements: blank line before and after.
_PARAGRAPHS = frozenset(
    {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "dl", "table",
     "blockquote", "pre", "hr", "figure", "address", "details"}
)  # fmt: skip
# Line-like elements: just start a new line.
_LINES = frozenset(
    {"div", "section", "article", "header", "footer", "main", "aside", "nav",
     "form", "fieldset", "center", "tr", "li", "dt", "dd", "figcaption",
     "thead", "tbody", "tfoot", "summary", "br"}
)  # fmt: skip
_HIDDEN_STYLE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|mso-hide\s*:\s*all", re.IGNORECASE
)
_HTML_SPACE = re.compile(r"[ \t\r\n\f\xa0]+")
_INVISIBLE = re.compile(r"[\u00ad\u034f\u200b-\u200f\u2060-\u2064\ufeff]")
_TRAILING_SPACE = re.compile(r"[ \t]+\n")
_BLANK_RUNS = re.compile(r"\n{3,}")


def normalize_text(text: str) -> str:
    """Tidy plain text: line endings, invisible characters, blank-line runs."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = _INVISIBLE.sub("", text)
    text = _TRAILING_SPACE.sub("\n", text)
    text = _BLANK_RUNS.sub("\n\n", text)
    return text.strip()


def html_to_text(html: str) -> str:
    """Extract readable text from HTML.

    Scripts, styles and hidden elements (such as the invisible "preheader" of
    newsletters) are dropped, block elements become lines or paragraphs, lists
    get bullets, and links are written as ``text (url)``. Nothing is fetched.
    """
    soup = BeautifulSoup(html, "html.parser")
    out = _Output()
    try:
        _walk(soup, out)
    except RecursionError:  # absurdly nested HTML: fall back to a flat dump
        return normalize_text(soup.get_text("\n"))
    return normalize_text(out.text())


@final
class _Output:
    """Collects text while keeping track of the line breaks still owed."""

    def __init__(self) -> None:
        self._chunks: list[str] = []
        self._owed = 0  # newlines to emit before the next text
        self._tail = ""

    def newlines(self, count: int) -> None:
        self._owed = max(self._owed, count)

    def write(self, text: str, *, preformatted: bool = False) -> None:
        if not preformatted:
            text = _HTML_SPACE.sub(" ", text)
            if self._owed or not self._chunks or self._tail == " ":
                text = text.lstrip(" ")
        if not text:
            return
        if self._owed and self._chunks:
            self._chunks.append("\n" * self._owed)
        self._owed = 0
        self._chunks.append(text)
        self._tail = text[-1]

    def text(self) -> str:
        return "".join(self._chunks)


def _is_hidden(tag: Tag) -> bool:
    style = tag.get("style")
    return tag.has_attr("hidden") or (
        isinstance(style, str) and _HIDDEN_STYLE.search(style) is not None
    )


def _walk(
    node: PageElement, out: _Output, list_stack: list[list[int]] | None = None
) -> None:
    stack = list_stack if list_stack is not None else []
    if isinstance(node, NavigableString):
        if type(node) is NavigableString:  # not a comment, doctype, CDATA...
            out.write(str(node))
        return
    if not isinstance(node, Tag):  # the BeautifulSoup object itself is a Tag
        return
    name = node.name.lower()
    if name in _SKIPPED or _is_hidden(node):
        return

    if name in _PARAGRAPHS:
        out.newlines(2)
    elif name in _LINES:
        out.newlines(1)

    if name == "br":
        return
    if name in ("ul", "ol"):
        stack.append([0 if name == "ul" else 1])
    elif name == "li":
        marker = stack[-1] if stack else [0]
        out.write("- " if marker[0] == 0 else f"{marker[0]}. ")
        if marker[0]:
            marker[0] += 1
    if name == "pre":
        out.write(node.get_text(), preformatted=True)
    else:
        for child in node.children:
            _walk(child, out, stack)

    if name == "a":
        _write_link_target(node, out)
    elif name in ("td", "th"):
        out.write(" ")
    elif name in ("ul", "ol"):
        _ = stack.pop()

    if name in _PARAGRAPHS:
        out.newlines(2)
    elif name in _LINES:
        out.newlines(1)


def _write_link_target(tag: Tag, out: _Output) -> None:
    href = tag.get("href")
    if not isinstance(href, str):
        return
    href = href.strip()
    if href.lower().startswith("mailto:"):
        href = href[len("mailto:") :]
    elif not href.lower().startswith(("http://", "https://")):
        return
    label = " ".join(tag.get_text(" ").split())
    if not label:
        out.write(href)
    elif href not in label:
        out.write(f" ({href})")
