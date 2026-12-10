import imaplib
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path
from typing import cast, final

import pytest
from rich.console import Console
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.email.search import command as search_command
from umail.email.search.command import format_received, row_style
from umail.imap import client, messages
from umail.imap.client import ImapError
from umail.imap.messages import Message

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
        self.args: list[tuple[str, date, bool]] = []
        self.conn = FakeConn()


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    rec = Recorder()

    def fake_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, rec.conn))

    def fake_search(
        _conn: imaplib.IMAP4, folder: str, since: date, *, unread_only: bool = False
    ) -> list[Message]:
        rec.args.append((folder, since, unread_only))
        return [
            Message(12, datetime(2026, 12, 9, 17, 30), "Hello [world]", "jane", True),
            Message(13, datetime(2026, 12, 10, 8, 5), "Second", "bob", False),
        ]

    monkeypatch.setattr(client, "connect", fake_connect)
    monkeypatch.setattr(messages, "search_messages", fake_search)
    return rec


def run(tmp_path: Path, *args: str) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "email", "search", *args])
    return result.exit_code, result.output


def test_defaults_are_inbox_and_yesterday(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path)

    assert code == 0
    assert recorder.args == [("INBOX", date.today() - timedelta(days=1), False)]
    assert recorder.conn.logged_out


def test_options_are_passed_through(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "--folder", "Work", "--after", "2026-03-05")

    assert code == 0
    assert recorder.args == [("Work", date(2026, 3, 5), False)]


@pytest.mark.usefixtures("recorder")
def test_output_columns(tmp_path: Path) -> None:
    _, output = run(tmp_path)

    assert "Dec 9" in output
    assert "Dec 10" in output
    assert "17:30" not in output
    assert "Hello [world]" in output
    assert "jane" in output
    assert (
        output.index("Received")
        < output.index("UID")
        < output.index("Subject")
        < output.index("From")
    )


def test_invalid_date_is_a_usage_error(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "--after", "yesterday")

    assert code == 2
    assert recorder.args == []


def test_no_messages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    def empty(
        _conn: imaplib.IMAP4, _folder: str, _since: date, **_options: bool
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
        _conn: imaplib.IMAP4, folder: str, _since: date, **_options: bool
    ) -> list[Message]:
        raise ImapError(f"Cannot open folder {folder!r}: nope")

    monkeypatch.setattr(client, "connect", fake_connect)
    monkeypatch.setattr(messages, "search_messages", boom)

    code, output = run(tmp_path, "--folder", "Nope")

    assert code == 1
    assert "Cannot open folder 'Nope'" in output
    assert "Traceback" not in output


@pytest.mark.usefixtures("recorder")
def test_uid_is_in_its_own_column_before_the_subject(tmp_path: Path) -> None:
    _, output = run(tmp_path)
    line = next(line for line in output.splitlines() if "Hello [world]" in line)

    assert line.split()[:4] == ["Dec", "9", "12", "Hello"]


def test_format_received_has_no_padding_and_english_months() -> None:
    assert format_received(datetime(2026, 12, 5, 8, 0)) == "Dec 5"
    assert format_received(datetime(2026, 3, 25, 23, 59)) == "Mar 25"


def test_unread_option_is_passed_through(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "--unread")

    assert code == 0
    assert recorder.args[0][2] is True


def test_row_style_is_green_for_unread_and_gray_for_read() -> None:
    when = datetime(2026, 12, 9, 17, 30)

    assert row_style(Message(1, when, "s", "a", unread=True)) == "green"
    assert row_style(Message(2, when, "s", "a", unread=False)) == "bright_black"


@pytest.mark.usefixtures("recorder")
def test_whole_line_is_colored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", width=100
    )
    monkeypatch.setattr(search_command, "out", console)

    run(tmp_path)

    lines = buffer.getvalue().splitlines()
    unread = next(line for line in lines if "Hello" in line)
    read = next(line for line in lines if "Second" in line)
    assert unread.count("\x1b[32m") >= 1  # green
    assert read.count("\x1b[90m") >= 1  # bright black (gray)
    assert "\x1b[32m" not in read
    assert "\x1b[90m" not in unread
