from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
from typing import cast

from umail.compose.draft import Draft, MemoryAttachment
from umail.compose.message import (
    attachment_summary,
    build_message,
    envelope_recipients,
    markdown_to_html,
)
from umail.config import Security, ServerConfig

SENDER = ServerConfig(
    host="smtp.x.com",
    port=587,
    username="me",
    password_command="true",
    security=Security.STARTTLS,
    name="Andre Silva",
    email="andre@mail.example.org",
)


def make_draft(**changes: object) -> Draft:
    fields: dict[str, object] = {
        "to": ["ana@x.com", "Bob Jones <bob@x.com>"],
        "cc": ["carol@x.com"],
        "bcc": ["dave@x.com"],
        "subject": "Hello",
        "attach": [],
        "body": "Hi **there**\n",
    }
    fields.update(changes)
    return Draft(
        to=cast(tuple[str, ...], fields["to"]),
        cc=cast(tuple[str, ...], fields["cc"]),
        bcc=cast(tuple[str, ...], fields["bcc"]),
        subject=cast(str, fields["subject"]),
        attach=cast(tuple[Path, ...], fields["attach"]),
        body=cast(str, fields["body"]),
        forwarded=cast(tuple[MemoryAttachment, ...], fields.get("forwarded", ())),
    )


def html_part(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("html",))
    assert part is not None
    content = cast(object, cast(EmailMessage, part).get_content())
    return str(content)


def test_headers_and_structure() -> None:
    msg = build_message(make_draft(), SENDER)

    assert msg["From"] == "Andre Silva <andre@mail.example.org>"
    assert msg["To"] == "ana@x.com, Bob Jones <bob@x.com>"
    assert msg["Cc"] == "carol@x.com"
    assert msg["Subject"] == "Hello"
    assert msg["Date"] is not None
    message_id = cast(object, msg["Message-ID"])
    assert str(message_id).endswith("@mail.example.org>")
    assert msg.get_content_type() == "multipart/alternative"


def test_cc_header_is_omitted_when_empty() -> None:
    assert build_message(make_draft(cc=[]), SENDER)["Cc"] is None


def test_bcc_is_not_in_the_message_but_is_in_the_envelope() -> None:
    draft = make_draft()
    msg = build_message(draft, SENDER)

    assert msg["Bcc"] is None
    assert "dave@x.com" not in msg.as_string()
    assert envelope_recipients(draft) == [
        "ana@x.com",
        "bob@x.com",
        "carol@x.com",
        "dave@x.com",
    ]


def test_envelope_deduplicates_ignoring_case() -> None:
    draft = make_draft(to=["Ana@x.com"], cc=["ana@X.com"], bcc=["ANA@x.com"])

    assert envelope_recipients(draft) == ["Ana@x.com"]


def test_plain_part_is_the_markdown_text() -> None:
    msg = build_message(make_draft(), SENDER)
    plain = msg.get_body(preferencelist=("plain",))

    assert plain is not None
    assert cast(EmailMessage, plain).get_content() == "Hi **there**\n"


def test_markdown_formatting() -> None:
    assert "<strong>there</strong>" in html_part(build_message(make_draft(), SENDER))


def test_raw_html_is_escaped() -> None:
    html = markdown_to_html("<script>alert(1)</script> <img src=x onerror=y>")

    assert "<script" not in html
    assert "<img" not in html
    assert "&lt;script&gt;" in html


def test_javascript_links_are_not_links() -> None:
    html = markdown_to_html("[click](javascript:alert(1)) [ok](https://x.com)")

    assert 'href="javascript' not in html
    assert '<a href="https://x.com">ok</a>' in html


def test_attachments(tmp_path: Path) -> None:
    pdf = tmp_path / "Relatório final.pdf"
    pdf.write_bytes(b"%PDF-1")
    blob = tmp_path / "data.unknownext"
    blob.write_bytes(b"abc")
    draft = make_draft(attach=[pdf, blob])

    msg = build_message(draft, SENDER)
    attachments = list(msg.iter_attachments())

    assert msg.get_content_type() == "multipart/mixed"
    assert [a.get_filename() for a in attachments] == [
        "Relatório final.pdf",
        "data.unknownext",
    ]
    assert [a.get_content_type() for a in attachments] == [
        "application/pdf",
        "application/octet-stream",
    ]
    assert attachment_summary(draft) == [
        ("Relatório final.pdf", 6),
        ("data.unknownext", 3),
    ]


def test_non_ascii_subject_and_names_round_trip() -> None:
    draft = make_draft(subject="Reunião às 15h", to=["José <jose@x.com>"])

    msg = build_message(draft, SENDER)
    again = BytesParser(policy=policy.SMTP).parsebytes(msg.as_bytes())

    assert again["Subject"] == "Reunião às 15h"
    recipients = cast(object, again["To"])
    assert "José" in str(recipients)


def test_sender_name_with_specials_is_quoted() -> None:
    sender = ServerConfig(
        host=SENDER.host,
        port=SENDER.port,
        username=SENDER.username,
        password_command=SENDER.password_command,
        security=SENDER.security,
        name='Silva, "Andre"',
        email=SENDER.email,
    )

    assert build_message(make_draft(), sender)["From"] == (
        '"Silva, \\"Andre\\"" <andre@mail.example.org>'
    )


def test_single_newlines_become_line_breaks_in_the_html() -> None:
    html = markdown_to_html("line one\nline two\n\nnew paragraph")

    assert "line one<br />\nline two" in html
    assert "<p>new paragraph</p>" in html


def test_forwarded_attachments_are_added_before_the_files() -> None:
    draft = make_draft(
        forwarded=[
            MemoryAttachment("report.pdf", "application/pdf", b"%PDF-data"),
            MemoryAttachment("blob", "application/x-unknown", b"abc"),
        ]
    )

    msg = build_message(draft, SENDER)
    attachments = list(msg.iter_attachments())

    assert msg.get_content_type() == "multipart/mixed"
    assert [a.get_filename() for a in attachments] == ["report.pdf", "blob"]
    assert [a.get_content_type() for a in attachments] == [
        "application/pdf",
        "application/x-unknown",
    ]
    assert attachments[0].get_payload(decode=True) == b"%PDF-data"


def test_forwarded_message_is_attached_as_message_rfc822() -> None:
    original = (
        b"From: a@x.com\r\nTo: b@x.com\r\nSubject: Original\r\n"
        + b"Content-Type: text/plain; charset=utf-8\r\n\r\nHello \xc3\xa9\r\n"
    )
    draft = make_draft(
        forwarded=[MemoryAttachment("Original.eml", "message/rfc822", original)]
    )

    msg = build_message(draft, SENDER)
    [attached] = list(msg.iter_attachments())

    assert attached.get_content_type() == "message/rfc822"
    assert attached.get_filename() == "Original.eml"
    inner = cast("list[EmailMessage]", attached.get_payload())[0]
    assert inner["Subject"] == "Original"
    text = cast(object, inner.get_content())
    assert "Hello é" in str(text)


def test_attachment_summary_includes_forwarded_attachments(tmp_path: Path) -> None:
    pdf = tmp_path / "mine.pdf"
    pdf.write_bytes(b"123456")
    draft = make_draft(
        attach=[pdf],
        forwarded=[MemoryAttachment("theirs.zip", "application/zip", b"x" * 10)],
    )

    assert attachment_summary(draft) == [("theirs.zip", 10), ("mine.pdf", 6)]


def test_threading_headers_are_set_for_replies() -> None:
    draft = Draft(
        to=("ana@x.com",), cc=(), bcc=(), subject="Re: Hi", attach=(), body="ok\n",
        in_reply_to="<orig@x.com>", references="<a@x.com> <orig@x.com>",
    )  # fmt: skip

    msg = build_message(draft, SENDER)

    assert msg["In-Reply-To"] == "<orig@x.com>"
    assert msg["References"] == "<a@x.com> <orig@x.com>"


def test_threading_headers_are_omitted_otherwise() -> None:
    msg = build_message(make_draft(), SENDER)

    assert msg["In-Reply-To"] is None
    assert msg["References"] is None


def test_keep_bcc_adds_the_header() -> None:
    assert build_message(make_draft(), SENDER, keep_bcc=True)["Bcc"] == "dave@x.com"
    assert build_message(make_draft(), SENDER)["Bcc"] is None


def test_keep_bcc_without_hidden_recipients_adds_nothing() -> None:
    msg = build_message(make_draft(bcc=[]), SENDER, keep_bcc=True)

    assert msg["Bcc"] is None
