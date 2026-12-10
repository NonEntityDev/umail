import imaplib
from datetime import datetime
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client, messages
from umail.imap.client import ImapError
from umail.imap.messages import Message

runner = CliRunner()
KNOWN = {
    uid: Message(uid, datetime(2026, 12, 10, 0, uid % 60), f"S{uid}", "a@x.com", True)
    for uid in (123, 124, 130)
}


@final
class Recorder:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.got: list[tuple[str, list[int]]] = []
        self.found: list[str] = []
        self.moved: list[tuple[list[int], str]] = []
        self.server_name: str | ImapError = "Folders/Receipts"
        self.logged_out: bool = False


@final
class FakeConn:
    def __init__(self, rec: Recorder) -> None:
        self.rec = rec

    def logout(self) -> None:
        self.rec.logged_out = True


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    rec = Recorder()

    def connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn(rec)))

    def find_folder(_conn: imaplib.IMAP4, path: str) -> str:
        rec.events.append("find")
        rec.found.append(path)
        if isinstance(rec.server_name, ImapError):
            raise rec.server_name
        return rec.server_name

    def get(_conn: imaplib.IMAP4, folder: str, uids: list[int]) -> list[Message]:
        rec.events.append("get")
        rec.got.append((folder, list(uids)))
        missing = [u for u in uids if u not in KNOWN]
        if missing:
            listed = ", ".join(map(str, missing))
            raise ImapError(f"No message with UID {listed} in folder {folder!r}")
        return [KNOWN[u] for u in uids]

    def move(_conn: imaplib.IMAP4, uids: list[int], destination: str) -> None:
        rec.events.append("move")
        rec.moved.append((list(uids), destination))

    monkeypatch.setattr(client, "connect", connect)
    monkeypatch.setattr(client, "find_folder", find_folder)
    monkeypatch.setattr(messages, "get_messages", get)
    monkeypatch.setattr(messages, "move_messages", move)
    return rec


def run(tmp_path: Path, *args: str) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "email", "move", *args])
    return result.exit_code, " ".join(result.output.split())


def test_moves_one_message(tmp_path: Path, recorder: Recorder) -> None:
    code, output = run(tmp_path, "123", "Folders/Receipts")

    assert code == 0
    assert output == (
        "Using mailbox mailbox. Moved message 123 from INBOX to Folders/Receipts."
    )
    assert recorder.found == ["Folders/Receipts"]
    assert recorder.got == [("INBOX", [123])]
    assert recorder.moved == [([123], "Folders/Receipts")]
    assert recorder.logged_out


def test_moves_several_messages_in_the_given_order(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, output = run(tmp_path, "130", "123", "124", "Folders/Receipts")

    assert code == 0
    assert output == (
        "Using mailbox mailbox. "
        + "Moved 3 messages (130, 123, 124) from INBOX to Folders/Receipts."
    )
    assert recorder.moved == [([130, 123, 124], "Folders/Receipts")]


def test_duplicate_uids_are_moved_once(tmp_path: Path, recorder: Recorder) -> None:
    _ = run(tmp_path, "123", "123", "Folders/Receipts")

    assert recorder.moved == [([123], "Folders/Receipts")]


def test_the_server_name_of_the_destination_is_used(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.server_name = "Folders.Receipts"

    code, output = run(tmp_path, "123", "Folders/Receipts")

    assert code == 0
    assert recorder.moved == [([123], "Folders.Receipts")]
    assert "to Folders/Receipts." in output  # shown the way it was typed


def test_source_folder_option(tmp_path: Path, recorder: Recorder) -> None:
    code, output = run(tmp_path, "123", "Folders/Receipts", "--folder", "Work")

    assert code == 0
    assert recorder.got == [("Work", [123])]
    assert "from Work to" in output


def test_missing_destination_changes_nothing(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.server_name = ImapError("Folder Nope does not exist; create it ...")

    code, output = run(tmp_path, "123", "Nope")

    assert code == 1
    assert "Folder Nope does not exist" in output
    assert recorder.moved == []


def test_unknown_uid_changes_nothing(tmp_path: Path, recorder: Recorder) -> None:
    code, output = run(tmp_path, "123", "999", "Folders/Receipts")

    assert code == 1
    assert "No message with UID 999" in output
    assert recorder.moved == []


def test_moving_to_the_same_folder_is_refused(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.server_name = "INBOX"

    code, output = run(tmp_path, "123", "inbox")

    assert code == 1
    assert "already in INBOX" in output
    assert recorder.moved == []


def test_the_destination_is_checked_before_the_messages_are_touched(
    tmp_path: Path, recorder: Recorder
) -> None:
    _ = run(tmp_path, "123", "Folders/Receipts")

    assert recorder.events == ["find", "get", "move"]


def test_move_failure_is_reported(
    tmp_path: Path, recorder: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_conn: imaplib.IMAP4, _uids: list[int], _destination: str) -> None:
        raise ImapError("Could not copy message 123 to 'Folders/Receipts'")

    monkeypatch.setattr(messages, "move_messages", boom)

    code, output = run(tmp_path, "123", "Folders/Receipts")

    assert code == 1
    assert "Could not copy message 123" in output
    assert recorder.logged_out


def test_markup_in_names_is_shown_literally(tmp_path: Path, recorder: Recorder) -> None:
    recorder.server_name = "[bold]x[/]"

    _, output = run(tmp_path, "123", "[bold]x[/]")

    assert "to [bold]x[/]." in output


@pytest.mark.parametrize(
    "args", [[], ["123"], ["0", "Folders/x"], ["abc", "Folders/x"]]
)
def test_usage_errors(tmp_path: Path, recorder: Recorder, args: list[str]) -> None:
    code, _ = run(tmp_path, *args)

    assert code == 2
    assert recorder.moved == []
