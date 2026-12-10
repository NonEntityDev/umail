import imaplib
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import cast, final

import pytest
from rich.console import Console
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client, messages
from umail.imap.client import ImapError
from umail.imap.messages import Message, Status
from umail.models import MessageSummary
from umail.views import messages as messages_view
from umail.views.messages import format_message, row_style

runner = CliRunner()


@final
class FakeConn:
    def __init__(self) -> None:
        self.logged_out: bool = False

    def logout(self) -> None:
        self.logged_out = True


@final
class Recorder:
    def __init__(self) -> None:
        self.args: list[tuple[str, Status, int | None]] = []
        self.conn = FakeConn()


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    rec = Recorder()

    def fake_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, rec.conn))

    def fake_search(
        _conn: imaplib.IMAP4,
        folder: str,
        status: Status = Status.UNREAD,
        limit: int | None = None,
    ) -> list[Message]:
        rec.args.append((folder, status, limit))
        return [
            Message(
                12,
                datetime(2026, 12, 9, 17, 30),
                "Hello [world]",
                "jane@example.com",
                True,
            ),
            Message(
                13, datetime(2026, 12, 10, 8, 5), "Second", "bob@example.com", False
            ),
        ]

    monkeypatch.setattr(client, "connect", fake_connect)
    monkeypatch.setattr(messages, "search_messages", fake_search)
    return rec


def run(tmp_path: Path, *args: str) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "email", "search", *args])
    return result.exit_code, result.output


def test_defaults_are_inbox_and_unread(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path)

    assert code == 0
    assert recorder.args == [("INBOX", Status.UNREAD, None)]
    assert recorder.conn.logged_out


@pytest.mark.parametrize(
    ("option", "status"),
    [
        ("read", Status.READ),
        ("unread", Status.UNREAD),
        ("all", Status.ALL),
    ],
)
def test_options_are_passed_through(
    tmp_path: Path, recorder: Recorder, option: str, status: Status
) -> None:
    code, _ = run(tmp_path, "--folder", "Work", "--status", option)

    assert code == 0
    assert recorder.args == [("Work", status, None)]


@pytest.mark.parametrize("option", ["--limit", "-n"])
def test_limit_is_passed_through(
    tmp_path: Path, recorder: Recorder, option: str
) -> None:
    code, _ = run(tmp_path, option, "5")

    assert code == 0
    assert recorder.args == [("INBOX", Status.UNREAD, 5)]


@pytest.mark.parametrize("value", ["0", "-1", "many"])
def test_limit_must_be_a_positive_integer(
    tmp_path: Path, recorder: Recorder, value: str
) -> None:
    code, _ = run(tmp_path, "--limit", value)

    assert code == 2
    assert recorder.args == []


def test_invalid_status_is_a_usage_error(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "--status", "unseen")

    assert code == 2
    assert recorder.args == []


def test_after_option_no_longer_exists(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "--after", "2026-12-01")

    assert code == 2
    assert recorder.args == []


def test_no_messages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    def empty(
        _conn: imaplib.IMAP4,
        _folder: str,
        _status: Status = Status.UNREAD,
        _limit: int | None = None,
    ) -> list[Message]:
        return []

    monkeypatch.setattr(client, "connect", fake_connect)
    monkeypatch.setattr(messages, "search_messages", empty)

    code, output = run(tmp_path)

    assert code == 0
    assert "No messages found." in output


def test_imap_error_is_a_clean_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    def boom(
        _conn: imaplib.IMAP4,
        folder: str,
        _status: Status = Status.UNREAD,
        _limit: int | None = None,
    ) -> list[Message]:
        raise ImapError(f"Cannot open folder {folder!r}: nope")

    monkeypatch.setattr(client, "connect", fake_connect)
    monkeypatch.setattr(messages, "search_messages", boom)

    code, output = run(tmp_path, "--folder", "Nope")

    assert code == 1
    assert "Cannot open folder 'Nope'" in output
    assert "Traceback" not in output


def test_row_style_is_green_for_unread_and_gray_for_read() -> None:
    when = datetime(2026, 12, 9, 17, 30)

    assert row_style(MessageSummary(1, when, "s", "a", unread=True)) == "green"
    assert row_style(MessageSummary(2, when, "s", "a", unread=False)) == "bright_black"


@pytest.mark.usefixtures("recorder")
def test_output_layout_has_no_blank_lines(tmp_path: Path) -> None:
    _, output = run(tmp_path)

    assert output == (
        "---\n"
        "UID: 12\n"
        "From: jane@example.com\n"
        "Subject: Hello [world]\n"
        "Received: 2026-12-09 17:30\n"
        "---\n"
        "UID: 13\n"
        "From: bob@example.com\n"
        "Subject: Second\n"
        "Received: 2026-12-10 08:05\n"
    )


def test_attachments_line_is_below_received_and_only_when_there_are_some() -> None:
    when = datetime(2026, 3, 5, 8, 0)
    with_files = MessageSummary(
        5,
        when,
        "Hi",
        "a@x.com",
        unread=True,
        attachments=(("application/pdf", 1), ("application/zip", 2)),
    )
    without = MessageSummary(6, when, "Hi", "a@x.com", unread=True)

    lines = format_message(with_files).plain.splitlines()
    assert lines[-2:] == [
        "Received: 2026-03-05 08:00",
        "Attachments: 1 application/pdf, 2 application/zip",
    ]
    assert "Attachments" not in format_message(without).plain


def test_attachments_line_has_the_same_color_as_the_other_fields() -> None:
    one = (("application/pdf", 1),)
    unread = MessageSummary(5, datetime(2026, 3, 5), "Hi", "a@x.com", True, one)
    read = MessageSummary(6, datetime(2026, 3, 5), "Hi", "a@x.com", False, one)

    for message, color in ((unread, "green"), (read, "bright_black")):
        text = format_message(message)
        field_span = text.spans[-1]
        assert str(field_span.style) == color
        assert (
            "Attachments: 1 application/pdf"
            in text.plain[field_span.start : field_span.end]
        )


def test_format_message() -> None:
    message = MessageSummary(5, datetime(2026, 3, 5, 8, 0), "Hi", "a@x.com")

    assert format_message(message).plain == (
        "---\nUID: 5\nFrom: a@x.com\nSubject: Hi\nReceived: 2026-03-05 08:00"
    )


@pytest.mark.usefixtures("recorder")
def test_separator_is_always_gray_and_fields_follow_read_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", width=100
    )
    monkeypatch.setattr(messages_view, "out", console)

    run(tmp_path)

    lines = buffer.getvalue().splitlines()
    assert len(lines) == 10
    green, gray = "\x1b[32m", "\x1b[90m"
    for separator in (lines[0], lines[5]):
        assert gray in separator
        assert green not in separator
    for field in lines[1:5]:  # first message is unread
        assert green in field
        assert gray not in field
    for field in lines[6:10]:  # second message is read
        assert gray in field
        assert green not in field
