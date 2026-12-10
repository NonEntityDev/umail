"""Finding the unsubscribe links of a message. Nothing is opened or fetched.

The message is untrusted: only web and ``mailto:`` addresses without whitespace
or control characters are returned, and the sender and subject are cleaned.
"""

import re
import unicodedata
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
from typing import cast
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from bs4.element import NavigableString, PageElement, Tag

from umail.models import LinkSource, UnsubscribeInfo
from umail.render.html_text import is_hidden
from umail.render.markdown import part_text

_WORDING = re.compile(
    r"unsubscri|opt[\s_-]?out|descadastr"
    + r"|(cancelar|anular|remover)\b.{0,30}?(subscri|inscri|assinatura)"
    + r"|n[ãa]o (quer|quero|deseja|desejo) (mais )?receber",
    re.IGNORECASE,
)
_ADDRESS_WORDING = re.compile(r"unsubscri|opt[_-]?out|descadastr", re.IGNORECASE)
_BRACKETED = re.compile(r"<([^<>]*)>")
_PLAIN_URL = re.compile(r"(?:https?://|mailto:)[^\s<>\"]+", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.!?|•]")
_INLINE = frozenset({"span", "b", "strong", "i", "em", "u", "font"})

_IN_LABEL = 3
_NEAR = 2
_IN_ADDRESS = 1


def find_unsubscribe(raw: bytes, *, uid: int) -> UnsubscribeInfo:
    """The unsubscribe links of a raw message.

    The ``List-Unsubscribe`` header wins. Without a usable link there, the one
    link of the body that looks most like unsubscribing is returned.
    """
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    links = _header_links(msg)
    source = LinkSource.HEADER
    if not links:
        found = _html_link(_body(msg, "html")) or _plain_link(_body(msg, "plain"))
        links = (found,) if found else ()
        source = LinkSource.BODY
    name, address = parseaddr(str(msg["From"] or ""))
    return UnsubscribeInfo(
        uid,
        _clean(address or name),
        _clean(str(msg["Subject"] or "")),
        links,
        source if links else None,
    )


def _clean(text: str) -> str:
    return "".join(
        c for c in " ".join(text.split()) if not unicodedata.category(c).startswith("C")
    )


def _usable(url: str) -> bool:
    if any(c.isspace() or unicodedata.category(c).startswith("C") for c in url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme in ("http", "https"):
        return bool(parts.netloc)
    return parts.scheme == "mailto" and bool(parts.path)


def _header_links(msg: EmailMessage) -> tuple[str, ...]:
    found: list[str] = []
    for header in cast(list[object], msg.get_all("List-Unsubscribe", [])):
        for bracketed in cast(list[str], _BRACKETED.findall(str(header))):
            url = "".join(bracketed.split(" "))  # folding inside <...> (RFC 2369)
            url = url.replace("\t", "")
            if _usable(url):
                found.append(url)
    return tuple(dict.fromkeys(found))


def _body(msg: EmailMessage, kind: str) -> str:
    part = msg.get_body(preferencelist=(kind,))
    return "" if part is None else part_text(part)


def _html_link(html: str) -> str | None:
    best: tuple[int, str] | None = None
    for anchor in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        url = str(anchor["href"]).strip()
        if not _usable(url) or any(is_hidden(t) for t in (anchor, *anchor.parents)):
            continue
        score = _score(anchor, url)
        if score and (best is None or score >= best[0]):  # a later one wins a tie
            best = (score, url)
    return best[1] if best else None


def _score(anchor: Tag, url: str) -> int:
    labels = [anchor.get_text(" "), str(anchor.get("title") or "")]
    labels.append(str(anchor.get("aria-label") or ""))
    labels += [str(img.get("alt") or "") for img in anchor.find_all("img")]
    label = " ".join(" ".join(labels).split())
    if _WORDING.search(label):
        return _IN_LABEL
    if _WORDING.search(_sentence(anchor, label)):
        return _NEAR
    return _IN_ADDRESS if _ADDRESS_WORDING.search(url) else 0


def _sentence(anchor: Tag, label: str) -> str:
    """The sentence the link is in, without reaching into other links."""
    node = anchor
    while (
        node.parent is not None
        and node.parent.name in _INLINE
        and not _beside(node, forward=False).strip()
        and not _beside(node, forward=True).strip()
    ):
        node = node.parent
    before = _SENTENCE_END.split(_beside(node, forward=False))[-1]
    after = _SENTENCE_END.split(_beside(node, forward=True))[0]
    return " ".join(f"{before} {label} {after}".split())


def _beside(node: Tag, *, forward: bool) -> str:
    """The text of the siblings on one side, up to the nearest other link."""
    siblings = node.next_siblings if forward else node.previous_siblings
    texts: list[str] = []
    for sibling in siblings:
        if _is_link(sibling):
            break
        if isinstance(sibling, Tag):
            texts.append(sibling.get_text(" "))
        elif type(sibling) is NavigableString:  # not a comment
            texts.append(str(sibling))
    if not forward:
        texts.reverse()
    return " ".join(texts)


def _is_link(node: PageElement) -> bool:
    return isinstance(node, Tag) and (node.name == "a" or node.find("a") is not None)


def _plain_link(text: str) -> str | None:
    best: tuple[int, str] | None = None
    previous = ""
    for line in text.splitlines():
        if not line.strip():
            continue
        for match in cast(list[str], _PLAIN_URL.findall(line)):
            url = match.rstrip(".,;:)]")
            if not _usable(url):
                continue
            if _WORDING.search(_PLAIN_URL.sub("", line)):
                score = _IN_LABEL
            elif not _PLAIN_URL.search(previous) and _WORDING.search(previous):
                score = _NEAR
            else:
                score = _IN_ADDRESS if _ADDRESS_WORDING.search(url) else 0
            if score and (best is None or score >= best[0]):
                best = (score, url)
        previous = line
    return best[1] if best else None
