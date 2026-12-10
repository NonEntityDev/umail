from pathlib import Path

import pytest

from umail.compose.draft import Draft, MemoryAttachment
from umail.models import Identity, SendReceipt
from umail.views import compose as view

ME = Identity("Andre [x]", "andre@example.com")
DRAFT = Draft(
    to=("ana@x.com", "Ben <ben@x.com>"),
    cc=("carol@x.com",),
    bcc=("eve@x.com",),
    subject="Hi [b]",
    attach=(Path("/a/report.pdf"),),
    body="Hello\n",
)


def test_summary_lists_every_field(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_send_summary(ME, DRAFT, [("report.pdf", 2048)])

    assert capsys.readouterr().out == (
        "From:        Andre [x] <andre@example.com>\n"
        + "To:          ana@x.com, Ben <ben@x.com>\n"
        + "Cc:          carol@x.com\n"
        + "Bcc:         eve@x.com\n"
        + "Subject:     Hi [b]\n"
        + "Attachments: report.pdf (2.0 KB)\n"
    )


def test_summary_omits_empty_fields_and_marks_a_missing_subject(
    capsys: pytest.CaptureFixture[str],
) -> None:
    bare = Draft(to=("a@x.com",), cc=(), bcc=(), subject="", attach=(), body="x\n")

    view.show_send_summary(ME, bare, [])

    assert capsys.readouterr().out == (
        "From:    Andre [x] <andre@example.com>\n"
        + "To:      a@x.com\n"
        + "Subject: (no subject)\n"
    )


def test_summary_shows_forwarded_attachments(
    capsys: pytest.CaptureFixture[str],
) -> None:
    forwarded = Draft(
        to=("a@x.com",),
        cc=(),
        bcc=(),
        subject="Fwd: x",
        attach=(),
        body="x\n",
        forwarded=(MemoryAttachment("m.eml", "message/rfc822", b"..."),),
    )

    view.show_send_summary(ME, forwarded, [("m.eml", 3)])

    assert "Attachments: m.eml (3 B)" in capsys.readouterr().out


def test_sent_counts_recipients(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_sent(SendReceipt(("a@x.com",)))
    view.show_sent(SendReceipt(("a@x.com", "b@x.com")))

    assert capsys.readouterr().out == (
        "Message sent to 1 recipient.\nMessage sent to 2 recipients.\n"
    )


def test_simple_messages(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_not_sent()
    view.show_nothing_changed()
    view.show_empty_message()
    view.show_marked_answered(7)

    assert capsys.readouterr().out == (
        "Message not sent.\n"
        + "Nothing to send: the message was not changed.\n"
        + "Nothing to send: the message is empty.\n"
        + "Marked message 7 as answered.\n"
    )


def test_warnings_go_to_stderr_and_are_literal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_skipped_attachments(["[bold]a.pdf"])
    view.show_answer_warning(7)

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "Warning: attachment [bold]a.pdf could not be decoded and is not forwarded.\n"
        + "Warning: the reply was sent, but message 7 "
        + "could not be marked as answered.\n"
    )
