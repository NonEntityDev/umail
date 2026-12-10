from email.message import EmailMessage
from email.policy import SMTP

import pytest

from umail.compose.draft import MemoryAttachment
from umail.compose.forward import build_forward, forward_subject

pytestmark = pytest.mark.usefixtures("utc")


def make_raw(*, with_attachment: bool = False, html_only: bool = False) -> bytes:
    msg = EmailMessage(policy=SMTP)
    msg["From"] = "Patricia Ludwig <patricia@protonmail.com>"
    msg["To"] = "Andre <andre@x.com>, bob@x.com"
    msg["Cc"] = "Carol <carol@x.com>"
    msg["Subject"] = "Take a look on that"
    msg["Date"] = "Thu, 10 Dec 2026 00:42:11 +0000"
    if html_only:
        msg.set_content("<p>Hi <b>Andre</b></p>", subtype="html")
    else:
        msg.set_content("Hi Andre,\n\nPlease check.\n\nPat")
    if with_attachment:
        msg.add_attachment(
            b"%PDF-data", maintype="application", subtype="pdf", filename="Q4 [x].pdf"
        )
    return msg.as_bytes()


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("Hello", "Fwd: Hello"),
        ("Fwd: Hello", "Fwd: Hello"),
        ("FW: Hello", "FW: Hello"),
        ("fwd : Hello", "fwd : Hello"),
        ("Re: Hello", "Fwd: Re: Hello"),
        ("Forward plans", "Fwd: Forward plans"),
        ("", "Fwd:"),
    ],
)
def test_forward_subject(subject: str, expected: str) -> None:
    assert forward_subject(subject) == expected


def test_inline_forward_quotes_the_original() -> None:
    result = build_forward(make_raw(), as_attachment=False, keep_attachments=True)
    draft = result.draft

    assert draft.to == draft.cc == draft.bcc == ()
    assert draft.subject == "Fwd: Take a look on that"
    assert draft.body == (
        "\n"
        + "> ---------- Forwarded message ----------\n"
        + "> From: Patricia Ludwig <patricia@protonmail.com>\n"
        + "> Date: 2026-12-10 00:42\n"
        + "> Subject: Take a look on that\n"
        + "> To: Andre <andre@x.com>, bob@x.com\n"
        + "> Cc: Carol <carol@x.com>\n"
        + ">\n"
        + "> Hi Andre,\n"
        + ">\n"
        + "> Please check.\n"
        + ">\n"
        + "> Pat\n"
    )
    assert draft.forwarded == ()
    assert result.skipped == []


def test_headers_that_are_missing_are_left_out() -> None:
    raw = b"From: a@x.com\r\n\r\nText\r\n"

    body = build_forward(raw, as_attachment=False, keep_attachments=True).draft.body

    assert body == (
        "\n> ---------- Forwarded message ----------\n> From: a@x.com\n>\n> Text\n"
    )


def test_message_without_text_has_no_empty_quote_tail() -> None:
    raw = b"From: a@x.com\r\nSubject: S\r\n\r\n"

    body = build_forward(raw, as_attachment=False, keep_attachments=True).draft.body

    assert body.endswith("> Subject: S\n")


def test_html_only_original_is_converted_to_text() -> None:
    raw = make_raw(html_only=True)

    body = build_forward(raw, as_attachment=False, keep_attachments=True).draft.body

    assert body.endswith(">\n> Hi Andre\n")


def test_original_attachments_are_forwarded() -> None:
    result = build_forward(
        make_raw(with_attachment=True), as_attachment=False, keep_attachments=True
    )

    assert result.draft.forwarded == (
        MemoryAttachment("Q4 [x].pdf", "application/pdf", b"%PDF-data"),
    )


def test_attachments_can_be_dropped() -> None:
    result = build_forward(
        make_raw(with_attachment=True), as_attachment=False, keep_attachments=False
    )

    assert result.draft.forwarded == ()


def test_undecodable_attachments_are_reported_not_forwarded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from umail.render import markdown
    from umail.render.markdown import Attachment, ReadMessage

    original = markdown.read_message(make_raw())
    broken = ReadMessage(
        subject=original.subject,
        sender=original.sender,
        to=original.to,
        cc=original.cc,
        date=original.date,
        body=original.body,
        attachments=[Attachment("bad.bin", "application/x-bad", None, None)],
    )

    def fake_read(_raw: bytes) -> ReadMessage:
        return broken

    monkeypatch.setattr(markdown, "read_message", fake_read)

    result = build_forward(make_raw(), as_attachment=False, keep_attachments=True)

    assert result.draft.forwarded == ()
    assert result.skipped == ["bad.bin"]


def test_as_attachment_attaches_the_whole_message() -> None:
    raw = make_raw(with_attachment=True)

    result = build_forward(raw, as_attachment=True, keep_attachments=True)
    draft = result.draft

    assert draft.subject == "Fwd: Take a look on that"
    assert draft.body == "See the attached message.\n"
    assert draft.forwarded == (
        MemoryAttachment("Take a look on that.eml", "message/rfc822", raw),
    )


@pytest.mark.parametrize(
    ("subject", "name"),
    [
        ('a/b\\c:d*e?f"g<h>i|j', "abcdefghij.eml"),
        ("", "message.eml"),
        ("..", "message.eml"),
        ("x" * 200, "x" * 80 + ".eml"),
    ],
)
def test_attached_message_file_name_is_safe(subject: str, name: str) -> None:
    raw = f"From: a@x.com\r\nSubject: {subject}\r\n\r\nx".encode()

    draft = build_forward(raw, as_attachment=True, keep_attachments=True).draft

    assert [a.name for a in draft.forwarded] == [name]


def test_text_that_looks_like_markdown_or_html_stays_quoted() -> None:
    raw = b"From: a@x.com\r\n\r\n# not a heading\r\n<script>x</script>\r\n"

    body = build_forward(raw, as_attachment=False, keep_attachments=True).draft.body

    assert "> # not a heading\n> <script>x</script>\n" in body
