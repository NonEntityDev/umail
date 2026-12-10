from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
from typing import cast

from umail.compose.draft import Draft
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
        to=cast(list[str], fields["to"]),
        cc=cast(list[str], fields["cc"]),
        bcc=cast(list[str], fields["bcc"]),
        subject=cast(str, fields["subject"]),
        attach=cast(list[Path], fields["attach"]),
        body=cast(str, fields["body"]),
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
