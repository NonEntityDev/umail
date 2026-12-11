import imaplib
from datetime import datetime
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, content, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client, locate, messages
from umail.imap.client import ImapError
from umail.imap.messages import Message
from umail.models import MessageSummary
from umail.views.messages import format_received


def assert_shown(output: str, uid: int) -> None:
    """The message is in the table: its UID, date and subject."""
    shown = summary(KNOWN[uid])
    assert format_received(shown.received) in output
    assert shown.subject in output
    assert any(line.startswith(f"{uid} ") for line in content(output))


def summary(m: Message) -> MessageSummary:
    return MessageSummary(
        m.uid, m.received, m.subject, m.sender, m.unread, tuple(m.attachments)
    )


runner = CliRunner()
KNOWN = {
    uid: Message(
        uid, datetime(2026, 12, 10, 0, uid % 60), f"Subject {uid}", "a@x.com", True
    )
    for uid in (123, 124, 130)
}


@final
class Recorder:
    def __init__(self) -> None:
        self.got: list[tuple[str, list[int]]] = []
        self.deleted: list[list[int]] = []
        self.moved: list[tuple[list[int], str]] = []
        self.trash: str | ImapError = "Trash"
        self.logged_out: bool = False

    @property
    def changed(self) -> bool:
        return bool(self.deleted or self.moved)


@final
class FakeConn:
    def __init__(self, rec: Recorder) -> None:
        self.rec = rec

    def logout(self) -> None:
        self.rec.logged_out = True


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    rec = Recorder()

    def fake_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn(rec)))

    def fake_get(_conn: imaplib.IMAP4, folder: str, uids: list[int]) -> list[Message]:
        rec.got.append((folder, list(uids)))
        missing = [u for u in uids if u not in KNOWN]
        if missing:
            listed = ", ".join(map(str, missing))
            raise ImapError(f"No message with UID {listed} in folder {folder!r}")
        return [KNOWN[u] for u in uids]

    def fake_trash(_conn: imaplib.IMAP4) -> str:
        if isinstance(rec.trash, ImapError):
            raise rec.trash
        return rec.trash

    def fake_move(_conn: imaplib.IMAP4, uids: list[int], destination: str) -> None:
        rec.moved.append((list(uids), destination))

    def fake_delete(_conn: imaplib.IMAP4, uids: list[int]) -> None:
        rec.deleted.append(list(uids))

    def fake_open(_conn: imaplib.IMAP4, _folder: str, *, readonly: bool) -> None:
        del readonly

    def real_folder(_conn: imaplib.IMAP4, _folder: str, _uids: list[int]) -> None:
        return None  # the messages are where they were looked for

    monkeypatch.setattr(client, "connect", fake_connect)
    monkeypatch.setattr(locate, "locate_messages", real_folder)
    monkeypatch.setattr(messages, "open_folder", fake_open)
    monkeypatch.setattr(messages, "get_messages", fake_get)
    monkeypatch.setattr(messages, "find_trash_folder", fake_trash)
    monkeypatch.setattr(messages, "move_messages", fake_move)
    monkeypatch.setattr(messages, "delete_messages", fake_delete)
    return rec


def run(tmp_path: Path, *args: str, answer: str | None = None) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(
        app, ["--config", str(config), "email", "delete", *args], input=answer
    )
    return result.exit_code, result.output


def test_default_moves_to_trash_after_confirmation(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, output = run(tmp_path, "123", answer="y\n")

    assert code == 0
    assert_shown(output, 123)
    assert "Move this message to Trash?" in output
    assert "Moved message 123 from INBOX to Trash." in output
    assert recorder.got == [("INBOX", [123])]
    assert recorder.moved == [([123], "Trash")]
    assert recorder.deleted == []
    assert recorder.logged_out


def test_hard_deletes_permanently_after_confirmation(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, output = run(tmp_path, "123", "--hard", answer="y\n")

    assert code == 0
    assert "Permanently delete this message?" in output
    assert "Permanently deleted message 123 from INBOX." in output
    assert recorder.deleted == [[123]]
    assert recorder.moved == []


def test_several_uids_are_shown_and_confirmed_once(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, output = run(tmp_path, "130", "123", "124", answer="y\n")

    assert code == 0
    for uid in (130, 123, 124):
        assert_shown(output, uid)
    assert output.index("Subject 130") < output.index("Subject 123")
    assert output.count("?") == 1  # a single question for the whole batch
    assert "Move these 3 messages to Trash?" in output
    assert "Moved 3 messages (130, 123, 124) from INBOX to Trash." in output
    assert recorder.moved == [([130, 123, 124], "Trash")]


def test_several_uids_hard(tmp_path: Path, recorder: Recorder) -> None:
    code, output = run(tmp_path, "123", "124", "--hard", answer="y\n")

    assert code == 0
    assert "Permanently delete these 2 messages?" in output
    assert "Permanently deleted 2 messages (123, 124) from INBOX." in output
    assert recorder.deleted == [[123, 124]]


def test_duplicate_uids_are_removed(tmp_path: Path, recorder: Recorder) -> None:
    code, output = run(tmp_path, "123", "124", "123", "--force")

    assert code == 0
    assert output.count("Subject 123") == 1
    assert recorder.got == [("INBOX", [123, 124])]
    assert recorder.moved == [([123, 124], "Trash")]


def test_one_missing_uid_changes_nothing_and_is_named(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, output = run(tmp_path, "123", "999", "998", "--force")

    assert code == 1
    assert "No message with UID 999, 998" in output
    assert "Traceback" not in output
    assert "Subject 123" not in output  # nothing was shown or asked
    assert not recorder.changed


@pytest.mark.parametrize("flags", [[], ["--hard"]])
@pytest.mark.parametrize("answer", ["n\n", "\n"])
def test_declining_changes_nothing(
    tmp_path: Path, recorder: Recorder, flags: list[str], answer: str
) -> None:
    code, output = run(tmp_path, "123", "124", *flags, answer=answer)

    assert code == 1
    assert "Aborted" in output
    assert not recorder.changed
    assert recorder.logged_out


@pytest.mark.parametrize("flags", [[], ["--hard"]])
def test_force_skips_the_confirmation(
    tmp_path: Path, recorder: Recorder, flags: list[str]
) -> None:
    code, output = run(tmp_path, "123", "--force", *flags)

    assert code == 0
    assert "?" not in output
    assert_shown(output, 123)
    assert recorder.changed


def test_folder_option(tmp_path: Path, recorder: Recorder) -> None:
    code, output = run(tmp_path, "123", "-f", "Work", "--force")

    assert code == 0
    assert recorder.got == [("Work", [123])]
    assert "from Work to Trash" in output


def test_messages_already_in_trash_need_hard(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, output = run(tmp_path, "123", "124", "-f", "Trash", "--force")

    assert code == 1
    assert "already in 'Trash'" in output
    assert not recorder.changed

    code, _ = run(tmp_path, "123", "124", "-f", "Trash", "--force", "--hard")
    assert code == 0
    assert recorder.deleted == [[123, 124]]


def test_missing_trash_folder_is_a_clean_error(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.trash = ImapError("Could not find the Trash folder; use --hard")

    code, output = run(tmp_path, "123", "--force")

    assert code == 1
    assert "Could not find the Trash folder" in output
    assert not recorder.changed


def test_missing_trash_folder_does_not_matter_with_hard(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.trash = ImapError("Could not find the Trash folder")

    code, _ = run(tmp_path, "123", "--force", "--hard")

    assert code == 0
    assert recorder.deleted == [[123]]


def test_a_uid_is_required(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "--force")

    assert code == 2
    assert recorder.got == []


def test_yes_option_no_longer_exists(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "123", "--yes")

    assert code == 2
    assert not recorder.changed


@pytest.mark.parametrize("bad", ["abc", "0", "-3"])
def test_every_uid_must_be_a_positive_integer(
    tmp_path: Path, recorder: Recorder, bad: str
) -> None:
    code, _ = run(tmp_path, "123", bad)

    assert code == 2
    assert recorder.got == []
