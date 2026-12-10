import imaplib
from datetime import date, datetime
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client, locate, messages
from umail.imap.client import ImapError
from umail.imap.messages import Message, SortField, SortOrder, Status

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
        self.sorts: list[tuple[SortField, SortOrder]] = []
        self.ranges: list[tuple[date | None, date | None]] = []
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
        _sender: str | None = None,
        sort_by: SortField = SortField.DATE,
        order: SortOrder = SortOrder.DESC,
        after: date | None = None,
        before: date | None = None,
    ) -> list[Message]:
        rec.args.append((folder, status, limit))
        rec.sorts.append((sort_by, order))
        rec.ranges.append((after, before))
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

    def real_folder(_conn: imaplib.IMAP4, _folder: str, _uids: list[int]) -> None:
        return None  # the messages are where they were looked for

    monkeypatch.setattr(client, "connect", fake_connect)
    monkeypatch.setattr(messages, "search_messages", fake_search)
    monkeypatch.setattr(locate, "locate_messages", real_folder)
    return rec


def run(tmp_path: Path, *args: str) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "email", "list", *args])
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


def test_sorting_defaults_to_newest_first(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path)

    assert code == 0
    assert recorder.sorts == [(SortField.DATE, SortOrder.DESC)]


def test_sorting_options_reach_the_imap_layer(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, _ = run(tmp_path, "--sort-by", "from", "--order", "asc", "-n", "2")

    assert code == 0
    assert recorder.sorts == [(SortField.FROM, SortOrder.ASC)]
    assert recorder.args == [("INBOX", Status.UNREAD, 2)]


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


def test_there_is_no_date_range_by_default(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path)

    assert code == 0
    assert recorder.ranges == [(None, None)]


def test_after_and_before_reach_the_imap_layer_as_dates(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, _ = run(tmp_path, "--after", "2026-12-01", "--before", "2026-12-10")

    assert code == 0
    assert recorder.ranges == [(date(2026, 12, 1), date(2026, 12, 10))]


@pytest.mark.parametrize("value", ["01/12/2026", "2026-12", "2026-02-30", "x", ""])
@pytest.mark.parametrize("option", ["--after", "--before"])
def test_dates_must_be_yyyy_mm_dd(
    tmp_path: Path, recorder: Recorder, option: str, value: str
) -> None:
    code, _ = run(tmp_path, option, value)

    assert code == 2
    assert recorder.args == []


def test_an_empty_range_is_refused(tmp_path: Path, recorder: Recorder) -> None:
    code, output = run(tmp_path, "--after", "2026-12-10", "--before", "2026-12-10")

    assert code == 1
    assert "Empty date range" in output
    assert recorder.args == []


def test_no_messages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    def empty(
        _conn: imaplib.IMAP4,
        _folder: str,
        _status: Status = Status.UNREAD,
        _limit: int | None = None,
        _sender: str | None = None,
        sort_by: SortField = SortField.DATE,
        order: SortOrder = SortOrder.DESC,
        after: date | None = None,
        before: date | None = None,
    ) -> list[Message]:
        del sort_by, order, after, before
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
        _sender: str | None = None,
        sort_by: SortField = SortField.DATE,
        order: SortOrder = SortOrder.DESC,
        after: date | None = None,
        before: date | None = None,
    ) -> list[Message]:
        del sort_by, order, after, before
        raise ImapError(f"Cannot open folder {folder!r}: nope")

    monkeypatch.setattr(client, "connect", fake_connect)
    monkeypatch.setattr(messages, "search_messages", boom)

    code, output = run(tmp_path, "--folder", "Nope")

    assert code == 1
    assert "Cannot open folder 'Nope'" in output
    assert "Traceback" not in output


@pytest.mark.usefixtures("recorder")
def test_output_is_a_table_of_uid_and_summary(tmp_path: Path) -> None:
    _, output = run(tmp_path)

    lines = [line.rstrip() for line in output.splitlines()]
    assert lines[0] == "Listing emails on INBOX with status unread..."
    assert lines[1] == ""
    assert lines[2].split() == ["UID", "Message"]
    assert set(lines[3]) == {"─"}
    assert lines[4].split(None, 1) == ["12", "Dec, 9th of 2026 - 05:30pm"]
    assert lines[5].strip() == "Hello [world]"
    assert lines[6].strip() == "jane@example.com"
    assert lines[7].strip() == "On INBOX"
    assert lines[8] == ""
    assert lines[9].split(None, 1) == ["13", "Dec, 10th of 2026 - 08:05am"]
