import contextlib
from collections.abc import Generator
from pathlib import Path
from typing import final

import pytest

from tests.helpers import content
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


def test_summary_lists_the_fields_in_the_order_from_to_cc_bcc_subject_attachments(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_send_summary(ME, DRAFT, [("report.pdf", 2048)])

    assert content(capsys.readouterr().out) == [
        "Review before sending",
        "Field Value",
        "From Andre [x] <andre@example.com>",
        "To ana@x.com, Ben <ben@x.com>",
        "Cc carol@x.com",
        "Bcc eve@x.com",
        "Subject Hi [b]",
        "Attachments report.pdf (2.0 KB)",
    ]


def test_summary_omits_empty_fields_and_marks_a_missing_subject(
    capsys: pytest.CaptureFixture[str],
) -> None:
    bare = Draft(to=("a@x.com",), cc=(), bcc=(), subject="", attach=(), body="x\n")

    view.show_send_summary(ME, bare, [])

    assert content(capsys.readouterr().out) == [
        "Review before sending",
        "Field Value",
        "From Andre [x] <andre@example.com>",
        "To a@x.com",
        "Subject (no subject)",
    ]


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

    assert "Attachments m.eml (3 B)" in content(capsys.readouterr().out)


def test_review_intro(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_review_intro()

    assert content(capsys.readouterr().out) == [
        "Sending email. Please review and confirm."
    ]


def test_sending_without_a_terminal_prints_a_plain_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with view.sending():
        pass

    assert content(capsys.readouterr().out) == ["Sending email..."]


@final
class StubConsole:
    """A terminal whose status line is recorded instead of drawn."""

    is_terminal = True

    def __init__(self) -> None:
        self.events: list[str] = []

    def print(self, *args: object) -> None:
        del args

    @contextlib.contextmanager
    def status(self, message: str, *, spinner: str) -> Generator[None]:
        del spinner
        self.events.append(f"start {message}")
        try:
            yield
        finally:
            self.events.append("stop")


def test_sending_on_a_terminal_shows_a_status_while_it_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StubConsole()
    monkeypatch.setattr(view, "out", stub)

    with view.sending():
        stub.events.append("sending")

    assert stub.events == ["start Sending email...", "sending", "stop"]


def test_sending_takes_the_status_down_when_the_send_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StubConsole()
    monkeypatch.setattr(view, "out", stub)

    with pytest.raises(RuntimeError), view.sending():
        raise RuntimeError("boom")

    assert stub.events[-1] == "stop"


def test_sent_counts_recipients(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_sent(SendReceipt(("a@x.com",)))
    view.show_sent(SendReceipt(("a@x.com", "b@x.com")))

    assert content(capsys.readouterr().out) == [
        "Message sent to 1 recipient.",
        "Message sent to 2 recipients.",
    ]


def test_simple_messages(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_saved_to_drafts("[bold]Drafts")
    view.show_nothing_changed()
    view.show_empty_message()
    view.show_marked_answered(7)

    assert content(capsys.readouterr().out) == [
        "Saved to [bold]Drafts. Not sent.",
        "Nothing to send: the message was not changed.",
        "Nothing to send: the message is empty.",
        "Marked message 7 as answered.",
    ]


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
