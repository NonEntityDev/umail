import os
import re
import time
from datetime import datetime
from email.message import EmailMessage
from email.policy import SMTP
from typing import cast

import pytest
import yaml

from umail.render.markdown import (
    MAX_FILENAME_LENGTH,
    escape_markdown,
    format_size,
    read_message,
    render,
)


def make_message(**headers: str) -> EmailMessage:
    msg = EmailMessage(policy=SMTP)
    defaults = {
        "From": "Patricia Ludwig <patricia@protonmail.com>",
        "To": "Andre <andre@x.com>, bob@x.com",
        "Subject": "Hello",
        "Date": "Thu, 10 Dec 2026 00:42:11 +0000",
        "Message-ID": "<abc123@mail.x.com>",
    }
    for name, value in {**defaults, **headers}.items():
        if value:
            msg[name.replace("_", "-")] = value
    return msg


def split(markdown: str) -> tuple[dict[str, object], str]:
    """Parse the frontmatter like Obsidian would, and return it with the rest."""
    assert markdown.startswith("---\n")
    head, _, rest = markdown[4:].partition("\n---\n")
    properties = cast(object, yaml.safe_load(head))
    assert isinstance(properties, dict)
    return cast(dict[str, object], properties), rest


pytestmark = pytest.mark.usefixtures("utc")


def test_all_properties() -> None:
    msg = make_message(
        Cc="Carol <carol@x.com>",
        Reply_To="support@x.com",
        In_Reply_To="<prev@mail.x.com>",
    )
    msg.set_content("Hi there")

    result = render(msg.as_bytes(), uid=123, folder="INBOX")
    properties, body = split(result.markdown)

    assert properties == {
        "from": "Patricia Ludwig <patricia@protonmail.com>",
        "to": ["Andre <andre@x.com>", "bob@x.com"],
        "cc": ["Carol <carol@x.com>"],
        "reply-to": ["support@x.com"],
        "subject": "Hello",
        "date": datetime(2026, 12, 10, 0, 42, 11),
        "message-id": "<abc123@mail.x.com>",
        "in-reply-to": "<prev@mail.x.com>",
        "uid": 123,
        "folder": "INBOX",
        "tags": ["email"],
    }
    assert body == "\nHi there\n"
    assert result.filename == "2026-12-10 Hello.md"


def test_the_date_is_written_as_an_unquoted_timestamp() -> None:
    msg = make_message()
    msg.set_content("x")

    text = render(msg.as_bytes(), uid=1, folder="INBOX").markdown

    assert "\ndate: 2026-12-10T00:42:11\n" in text


def test_date_is_converted_to_local_time() -> None:
    os.environ["TZ"] = "America/Sao_Paulo"  # the utc fixture restores it afterwards
    time.tzset()
    msg = make_message(Date="Thu, 10 Dec 2026 00:42:11 +0000")
    msg.set_content("x")

    result = render(msg.as_bytes(), uid=1, folder="INBOX")

    assert "date: 2026-12-09T21:42:11" in result.markdown
    assert result.filename == "2026-12-09 Hello.md"


@pytest.mark.parametrize(
    "subject",
    [
        'Re: Contract: draft #2 [final] "urgent"',
        "yes",
        "123",
        "- starts with a dash",
        "'single' and \"double\"",
        "emoji \U0001f600 and accents ção",
        "ends with colon:",
    ],
)
def test_awkward_subjects_survive_the_yaml_round_trip(subject: str) -> None:
    msg = make_message(Subject=subject)
    msg.set_content("x")

    properties, _ = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    assert properties["subject"] == subject


def test_a_subject_cannot_break_out_of_the_frontmatter() -> None:
    raw = b"From: a@x.com\r\nSubject: Hi\r\n ---\r\n evil: true\r\n\r\nbody\r\n"

    properties, body = split(render(raw, uid=1, folder="INBOX").markdown)

    assert "evil" not in properties
    assert properties["subject"] == "Hi --- evil: true"
    assert body == "\nbody\n"


def test_encoded_words_and_non_ascii_names_are_decoded() -> None:
    raw = (
        b"From: =?UTF-8?Q?Jos=C3=A9_Silva?= <jose@x.com>\r\n"
        b"Subject: =?UTF-8?B?Q2Fmw6kgbWVudQ==?=\r\n"
        b"Content-Type: text/plain; charset=iso-8859-1\r\n"
        b"Content-Transfer-Encoding: 8bit\r\n\r\n"
        b"caf\xe9\r\n"
    )

    result = render(raw, uid=1, folder="INBOX")
    properties, body = split(result.markdown)

    assert properties["from"] == "José Silva <jose@x.com>"
    assert properties["subject"] == "Café menu"
    assert body == "\ncafé\n"


def test_missing_headers_are_left_out() -> None:
    result = render(b"Subject: Only a subject\r\n\r\nbody\r\n", uid=7, folder="Work")
    properties, _ = split(result.markdown)

    assert properties == {
        "subject": "Only a subject",
        "uid": 7,
        "folder": "Work",
        "tags": ["email"],
    }
    assert result.filename == "Only a subject.md"


def test_unparseable_date_is_left_out() -> None:
    msg = make_message(Date="not a date")
    msg.set_content("x")

    result = render(msg.as_bytes(), uid=1, folder="INBOX")

    assert "date" not in split(result.markdown)[0]
    assert result.filename == "Hello.md"


def test_plain_text_is_preferred_over_html() -> None:
    msg = make_message()
    msg.set_content("The plain version")
    msg.add_alternative("<p>The <b>HTML</b> version</p>", subtype="html")

    _, body = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    assert body == "\nThe plain version\n"


def test_html_only_messages_are_converted_to_text() -> None:
    msg = make_message()
    msg.set_content(
        '<div style="display:none">hidden preheader</div>'
        + '<p>Hello <a href="https://x.com/a">link</a></p><ul><li>one</li></ul>',
        subtype="html",
    )

    _, body = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    assert body == "\nHello link (https://x.com/a)\n\n- one\n"


def test_empty_plain_part_falls_back_to_html() -> None:
    msg = make_message()
    msg.set_content("   \n")
    msg.add_alternative("<p>Real content</p>", subtype="html")

    _, body = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    assert body == "\nReal content\n"


def test_message_without_text() -> None:
    msg = make_message()
    msg.set_content(b"data", maintype="application", subtype="pdf", filename="a.pdf")

    _, body = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    assert body.startswith("\n*(no text content)*\n")


def test_unknown_charset_does_not_fail() -> None:
    raw = (
        b"Subject: x\r\n"
        b"Content-Type: text/plain; charset=made-up-charset\r\n\r\n"
        b"still readable\r\n"
    )

    _, body = split(render(raw, uid=1, folder="INBOX").markdown)

    assert body == "\nstill readable\n"


def test_attachments_are_listed_with_name_type_and_size() -> None:
    msg = make_message()
    msg.set_content("See attached")
    msg.add_attachment(
        b"%PDF" * 400,
        maintype="application",
        subtype="pdf",
        filename="Contract [v2].pdf",
    )
    msg.add_attachment(
        b"x" * 3_000_000, maintype="application", subtype="zip", filename="photos.zip"
    )
    msg.add_attachment(b"abc", maintype="image", subtype="png")  # no file name

    _, rest = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    assert rest.endswith(
        "\n## Attachments\n\n"
        + "- Contract [v2].pdf (application/pdf, 1.6 KB)\n"
        + "- photos.zip (application/zip, 2.9 MB)\n"
        + "- (unnamed) (image/png, 3 B)\n"
    )


def test_inline_images_are_not_attachments() -> None:
    msg = make_message()
    msg.set_content("<p>Hi <img src='cid:logo'></p>", subtype="html")
    msg.add_related(
        b"PNGDATA", maintype="image", subtype="png", cid="<logo>", disposition="inline",
        filename="logo.png",
    )  # fmt: skip

    _, rest = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    assert "Attachments" not in rest


def test_attached_message_counts_once_and_inner_parts_do_not() -> None:
    inner = make_message(Subject="Inner")
    inner.set_content("inner body")
    inner.add_attachment(
        b"zz", maintype="application", subtype="zip", filename="in.zip"
    )
    msg = make_message()
    msg.set_content("forwarded")
    msg.add_attachment(inner, filename="fwd.eml")

    _, rest = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    lines = [ln for ln in rest.splitlines() if ln.startswith("- ")]
    assert len(lines) == 1
    assert lines[0].startswith("- fwd.eml (message/rfc822, ")
    assert "in.zip" not in rest


def test_attachment_names_are_escaped() -> None:
    msg = make_message()
    msg.set_content("x")
    msg.add_attachment(
        b"x", maintype="text", subtype="plain", filename="[[Secret]] `x` #tag.txt"
    )

    _, rest = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    assert r"- \[\[Secret\]\] \`x\` \#tag.txt (text/plain, 1 B)" in rest


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("`code`", r"\`code\`"),
        (
            "```dataviewjs\ndv.span(1)\n```",
            "\\`\\`\\`dataviewjs\ndv.span(1)\n\\`\\`\\`",
        ),
        ("~~~dataviewjs\nx\n~~~", "\\~\\~~dataviewjs\nx\n\\~\\~~"),
        ("<img src=x> <% tp.x %> <!-- c -->", r"\<img src=x> \<% tp.x %> \<!-- c -->"),
        ("[[Note]] ![[Embed]]", r"\[\[Note\]\] !\[\[Embed\]\]"),
        ("a %% hidden %% b", r"a \%\% hidden \%\% b"),
        ("#tag at start, and #123 and a/#b", r"\#tag at start, and \#123 and a/\#b"),
        ("#1234", r"\#1234"),
        (
            "C# is fine, issue&#35; too, # heading",
            "C# is fine, issue&#35; too, # heading",
        ),
        ("> quoted reply\n> more", "> quoted reply\n> more"),
        ("plain text", "plain text"),
    ],
)
def test_escape_markdown(raw: str, expected: str) -> None:
    assert escape_markdown(raw) == expected


def test_dangerous_body_is_neutralized_in_the_note() -> None:
    msg = make_message()
    msg.set_content(
        "```dataviewjs\ndv.span('x')\n```\n<script>alert(1)</script>\n[[Secret]] #tag"
    )

    _, body = split(render(msg.as_bytes(), uid=1, folder="INBOX").markdown)

    assert "```" not in body
    assert re.search(r"(?<!\\)<", body) is None  # every < is escaped
    assert "[[" not in body
    assert "\n#" not in body
    assert r"\#tag" in body


@pytest.mark.parametrize(
    ("size", "text"),
    [
        (0, "0 B"),
        (1023, "1023 B"),
        (1024, "1.0 KB"),
        (1536, "1.5 KB"),
        (1024 * 1024, "1.0 MB"),
        (5 * 1024**3, "5.0 GB"),
        (5000 * 1024**3, "5000.0 GB"),
    ],
)
def test_format_size(size: int, text: str) -> None:
    assert format_size(size) == text


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        ("FWD: Take a look on that", "2026-12-10 FWD Take a look on that.md"),
        ('a/b\\c*d?e"f<g>h|i#j^k[l]m', "2026-12-10 abcdefghijklm.md"),
        ("   ...  ", "2026-12-10 (no subject).md"),
        ("", "2026-12-10 (no subject).md"),
        ("x" * 200, f"2026-12-10 {'x' * MAX_FILENAME_LENGTH}.md"),
        ("tabs\tand\r\n newlines", "2026-12-10 tabs and newlines.md"),
    ],
)
def test_suggested_filename(subject: str, expected: str) -> None:
    raw = (
        f"Subject: {subject}\r\nDate: Thu, 10 Dec 2026 00:42:11 +0000\r\n\r\nx".encode()
    )

    assert render(raw, uid=1, folder="INBOX").filename == expected


def test_read_message_gives_the_headers_body_and_attachments() -> None:
    msg = make_message(Cc="Carol <carol@x.com>", Subject="Take a look")
    msg.set_content("The body\nsecond line")
    msg.add_attachment(
        b"%PDF" * 10, maintype="application", subtype="pdf", filename="a.pdf"
    )
    msg.add_attachment(b"x", maintype="text", subtype="plain")  # no name

    original = read_message(msg.as_bytes())

    assert original.subject == "Take a look"
    assert original.sender == "Patricia Ludwig <patricia@protonmail.com>"
    assert original.to == ["Andre <andre@x.com>", "bob@x.com"]
    assert original.cc == ["Carol <carol@x.com>"]
    assert original.date is not None
    assert original.date.replace(tzinfo=None) == datetime(2026, 12, 10, 0, 42, 11)
    assert original.body == "The body\nsecond line"
    assert [(a.name, a.mime_type, a.content) for a in original.attachments] == [
        ("a.pdf", "application/pdf", b"%PDF" * 10),
        ("(unnamed)", "text/plain", b"x"),
    ]


def test_read_message_without_headers_or_text() -> None:
    original = read_message(b"X-Other: 1\r\n\r\n")

    assert (original.subject, original.sender, original.to) == ("", "", [])
    assert original.date is None
    assert original.body == ""
    assert original.attachments == []


def test_read_message_converts_html_only_bodies() -> None:
    msg = make_message()
    msg.set_content("<p>Hello <b>there</b></p>", subtype="html")

    assert read_message(msg.as_bytes()).body == "Hello there"


def test_read_message_threading_headers() -> None:
    msg = make_message(Reply_To="Support <support@x.com>", References="<a@x> <b@x>")
    msg.set_content("x")

    original = read_message(msg.as_bytes())

    assert original.reply_to == ["Support <support@x.com>"]
    assert original.message_id == "<abc123@mail.x.com>"
    assert original.references == "<a@x> <b@x>"


def test_read_message_falls_back_to_in_reply_to_for_references() -> None:
    msg = make_message(In_Reply_To="<prev@x>")
    msg.set_content("x")

    assert read_message(msg.as_bytes()).references == "<prev@x>"
