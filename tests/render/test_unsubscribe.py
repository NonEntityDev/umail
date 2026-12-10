import pytest

from umail.models import LinkSource
from umail.render.unsubscribe import find_unsubscribe


def message(*headers: str, body: str = "hello", kind: str = "html") -> bytes:
    head = ["Subject: Sale", "From: Shop <deals@shop.example>", *headers]
    head.append(f"Content-Type: text/{kind}; charset=utf-8")
    return "\r\n".join([*head, "", body]).encode()


def links(raw: bytes) -> tuple[str, ...]:
    return find_unsubscribe(raw, uid=1).links


def test_the_header_gives_every_web_and_mailto_link() -> None:
    raw = message(
        "List-Unsubscribe: <mailto:u@x.com?subject=a>,\r\n <https://x.com/u/\r\n 1>",
        body='<a href="https://body.example/unsubscribe">Unsubscribe</a>',
    )
    info = find_unsubscribe(raw, uid=1)
    assert info.links == ("mailto:u@x.com?subject=a", "https://x.com/u/1")
    assert info.source is LinkSource.HEADER
    assert (info.uid, info.sender, info.subject) == (1, "deals@shop.example", "Sale")


def test_a_second_header_counts_when_the_first_is_empty() -> None:
    raw = message("List-Unsubscribe:", "List-Unsubscribe: <https://x.com/u>")
    assert links(raw) == ("https://x.com/u",)


@pytest.mark.parametrize(
    "body",
    [
        '<a href="https://x.com/z">Unsubscribe</a>',
        '<a href="https://x.com/z">Opt-out</a>',
        '<a href="https://x.com/z">Descadastrar</a>',
        '<a href="https://x.com/z">Cancelar subscrição</a>',
        '<a href="https://x.com/z">Cancelar inscrição</a>',
        '<a href="https://x.com/z"><img alt="unsubscribe"></a>',
        '<p>To unsubscribe, <a href="https://x.com/z">click here</a>.</p>',
        '<p>Click <a href="https://x.com/z">here</a> to unsubscribe.</p>',
        '<p>To unsubscribe, <span><a href="https://x.com/z">click</a></span>.</p>',
    ],
)
def test_html_wording_finds_the_link(body: str) -> None:
    info = find_unsubscribe(message(body=body), uid=1)
    assert info.links == ("https://x.com/z",)
    assert info.source is LinkSource.BODY


PIPED = (
    '<a href="https://x.com/z">Unsubscribe</a> | '
    + '<a href="https://x.com/privacy">Privacy</a>'
)
SENTENCES = (
    '<p>To unsubscribe <a href="https://x.com/z">click here</a>. '
    + 'Read our <a href="https://x.com/privacy">privacy policy</a>.</p>'
)
FAQ = (
    '<a href="https://x.com/z">Unsubscribe</a>'
    + '<a href="https://x.com/unsubscribe-faq">Help</a>'
)


@pytest.mark.parametrize("body", [PIPED, SENTENCES, FAQ])
def test_the_unsubscribe_link_beats_its_neighbours(body: str) -> None:
    assert links(message(body=body)) == ("https://x.com/z",)


def test_the_address_alone_is_a_last_resort() -> None:
    body = '<a href="https://x.com/optout?id=1">Preferences</a>'
    assert links(message(body=body)) == ("https://x.com/optout?id=1",)


def test_a_hidden_link_is_ignored() -> None:
    body = '<div style="display:none"><a href="https://x.com/z">Unsubscribe</a></div>'
    assert links(message(body=body)) == ()


@pytest.mark.parametrize(
    "body",
    [
        "To unsubscribe visit https://x.com/z.",
        "Unsubscribe:\r\n<https://x.com/z>\r\n",
        "Unsubscribe: https://x.com/z\r\nPrivacy: https://x.com/privacy",
    ],
)
def test_plain_text_wording_finds_the_address(body: str) -> None:
    assert links(message(body=body, kind="plain")) == ("https://x.com/z",)


@pytest.mark.parametrize(
    "href",
    [
        "javascript:alert(1)",
        "data:text/html,x",
        "/unsubscribe",
        "#unsubscribe",
        "https://",
        "mailto:",
        "https://x.com/\x1b]8;;u",
        "https://x.com/a b",
    ],
)
def test_unusable_addresses_are_not_shown(href: str) -> None:
    header = href.replace(" ", "\x01")  # real spaces are folding, and removed
    raw = message(
        f"List-Unsubscribe: <{header}>", body=f'<a href="{href}">Unsubscribe</a>'
    )
    info = find_unsubscribe(raw, uid=1)
    assert info.links == () and info.source is None


def test_control_characters_are_removed_from_sender_and_subject() -> None:
    raw = b'Subject: a\x1b[31mb\r\nFrom: "x\x07y" <>\r\n\r\n'
    info = find_unsubscribe(raw, uid=1)
    assert info.subject == "a[31mb"
    assert "\x07" not in info.sender


@pytest.mark.parametrize(
    "raw",
    [b"", b"Content-Type: text/html; charset=nope\r\n\r\n<a href='x'>\xff</a>"],
)
def test_a_broken_message_has_no_links(raw: bytes) -> None:
    assert links(raw) == ()


U = '<a href="https://x.com/z">'
P = '<a href="https://x.com/prefs">'


@pytest.mark.parametrize(
    "body",
    [
        f"<p>Click {U}here</a> to unsubscribe or {P}here</a> "
        + "to update your preferences.</p>",
        f"<p>To unsubscribe or {P}manage preferences</a>, {U}click here</a></p>",
        f"<p>To unsubscribe <strong>click {U}here</a></strong>.</p>",
        f"<p>Caso não queira mais receber, {U}clique aqui</a>.</p>",
        f"<p>Se não quiser mais receber, {U}clique aqui</a>.</p>",
        f"<p>Para deixar de receber, {U}clique aqui</a>.</p>",
        f"{U}Sair da lista</a>",
        f"{U}Remover meu e-mail da lista</a>",
        f"<p>If you no longer wish to receive these, {U}click here</a>.</p>",
        f"<p>To stop receiving these, {U}click here</a>.</p>",
    ],
)
def test_common_footers_give_the_unsubscribe_link(body: str) -> None:
    assert links(message(body=body)) == ("https://x.com/z",)


@pytest.mark.parametrize(
    "body",
    [
        "Unsubscribe: https://x.com/z | View online: https://x.com/web",
        "View online: https://x.com/web | Unsubscribe: https://x.com/z",
    ],
)
def test_each_address_on_a_line_has_its_own_wording(body: str) -> None:
    assert links(message(body=body, kind="plain")) == ("https://x.com/z",)
