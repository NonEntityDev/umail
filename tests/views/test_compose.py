import contextlib
from collections.abc import Generator
from io import StringIO
from pathlib import Path
from typing import final

import pytest
from rich.console import Console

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


def coloured(monkeypatch: pytest.MonkeyPatch) -> StringIO:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)
    return buffer


def test_summary_is_a_table_in_the_order_from_to_cc_bcc_subject_attachments(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_send_summary(ME, DRAFT, [("report.pdf", 2048)])

    lines = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]
    assert lines[0] == "Field Value"
    assert set(lines[1]) == {"─"}
    assert lines[2:] == [
        "From Andre [x] <andre@example.com>",
        "To ana@x.com, Ben <ben@x.com>",
        "Cc carol@x.com",
        "Bcc eve@x.com",
        "Subject Hi [b]",
        "Attachments report.pdf (2.0 KB)",
        "",  # a blank line before the confirmation prompt
    ]


def test_summary_colours(monkeypatch: pytest.MonkeyPatch) -> None:
    buffer = coloured(monkeypatch)

    view.show_send_summary(ME, DRAFT, [("report.pdf", 2048)])

    shown = buffer.getvalue()
    assert "\x1b[35mFrom" in shown  # purple
    assert "\x1b[33mTo" in shown  # yellow
    assert "\x1b[36mCc" in shown  # cyan
    assert "\x1b[31mBcc" in shown  # red
    assert "\x1b[32mSubject" in shown  # green, as in the search
    assert "\x1b[90mAttachments" in shown  # gray
    assert "\x1b[31meve@x.com" in shown
    assert "\x1b[32mHi [b]" in shown


def test_summary_omits_empty_fields_and_marks_a_missing_subject(
    capsys: pytest.CaptureFixture[str],
) -> None:
    bare = Draft(to=("a@x.com",), cc=(), bcc=(), subject="", attach=(), body="x\n")

    view.show_send_summary(ME, bare, [])

    lines = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]
    assert lines[2:] == [
        "From Andre [x] <andre@example.com>",
        "To a@x.com",
        "Subject (no subject)",
        "",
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

    assert "Attachments m.eml (3 B)" in " ".join(capsys.readouterr().out.split())


def test_review_intro(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_review_intro()

    assert capsys.readouterr().out == "Sending email. Please review and confirm.\n\n"


def test_sending_without_a_terminal_prints_a_plain_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with view.sending():
        pass

    assert capsys.readouterr().out == "\nSending email...\n"


@final
class StubConsole:
    """A terminal whose status line is recorded instead of drawn."""

    is_terminal = True

    def __init__(self) -> None:
        self.events: list[str] = []

    def print(self, *args: object) -> None:
        self.events.append("blank" if not args else "print")

    @contextlib.contextmanager
    def status(self, message: str, *, spinner: str) -> Generator[None]:
        self.events.append(f"start {message} {spinner}")
        yield
        self.events.append("stop")


def test_sending_on_a_terminal_shows_a_spinner_after_a_blank_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StubConsole()
    monkeypatch.setattr(view, "out", stub)

    with view.sending():
        stub.events.append("sending")

    assert stub.events == ["blank", "start Sending email... dots", "sending", "stop"]


def test_sending_stops_the_spinner_when_the_send_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = coloured(monkeypatch)

    with pytest.raises(RuntimeError), view.sending():
        raise RuntimeError("boom")

    assert "\x1b[?25h" in buffer.getvalue()  # the cursor is shown again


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
