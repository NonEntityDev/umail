import imaplib
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client, messages
from umail.imap.client import ImapError
from umail.infra import editor
from umail.infra.editor import EditorError
from umail.render import markdown

runner = CliRunner()
RAW = b"From: a@x.com\r\nSubject: Hi\r\n\r\nBody\r\n"


@final
class Recorder:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.fetched: list[tuple[str, int]] = []
        self.marked: list[tuple[str, int]] = []
        self.opened: list[tuple[bytes, str]] = []
        self.editor_error: EditorError | None = None
        self.fetch_error: ImapError | None = None
        self.mark_error: ImapError | None = None


@final
class FakeConn:
    def __init__(self, rec: Recorder) -> None:
        self.rec = rec

    def logout(self) -> None:
        self.rec.events.append("logout")


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    rec = Recorder()

    def fake_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        rec.events.append("connect")
        return cast(imaplib.IMAP4, cast(object, FakeConn(rec)))

    def fake_fetch(_conn: imaplib.IMAP4, folder: str, uid: int) -> bytes:
        rec.events.append("fetch")
        rec.fetched.append((folder, uid))
        if rec.fetch_error:
            raise rec.fetch_error
        return RAW

    def fake_mark(_conn: imaplib.IMAP4, folder: str, uid: int) -> None:
        rec.events.append("mark")
        rec.marked.append((folder, uid))
        if rec.mark_error:
            raise rec.mark_error

    def fake_open(data: bytes, filename: str) -> None:
        rec.events.append("editor")
        rec.opened.append((data, filename))
        if rec.editor_error:
            raise rec.editor_error

    monkeypatch.setattr(client, "connect", fake_connect)
    monkeypatch.setattr(messages, "fetch_raw_message", fake_fetch)
    monkeypatch.setattr(messages, "mark_seen", fake_mark)
    monkeypatch.setattr(editor, "open_in_editor", fake_open)
    return rec


def run(tmp_path: Path, *args: str) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "email", "read", *args])
    return result.exit_code, result.output


def test_opens_the_message_in_the_editor_then_marks_it_as_read(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, output = run(tmp_path, "123")

    assert code == 0
    assert "Marked message 123 as read." in output
    assert len(recorder.opened) == 1
    data, filename = recorder.opened[0]
    assert filename == "Hi.md"
    text = data.decode("utf-8")
    assert text.startswith("---\nfrom: a@x.com\nsubject: Hi\n")
    assert "uid: 123\nfolder: INBOX\n" in text
    assert text.endswith("---\n\nBody\n")
    assert recorder.fetched == [("INBOX", 123)]
    assert recorder.marked == [("INBOX", 123)]


def test_format_raw_opens_the_original_eml(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "123", "--format", "raw")

    assert code == 0
    assert recorder.opened == [(RAW, "123.eml")]
    assert recorder.marked == [("INBOX", 123)]


def test_format_frontmatter_can_be_given_explicitly(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, _ = run(tmp_path, "123", "--format", "frontmatter")

    assert code == 0
    assert recorder.opened[0][1] == "Hi.md"


def test_invalid_format_is_a_usage_error(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "123", "--format", "pdf")

    assert code == 2
    assert recorder.fetched == []


def test_unrenderable_message_suggests_raw_and_leaves_it_unread(
    tmp_path: Path, recorder: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_raw: bytes, *, uid: int, folder: str) -> object:
        raise ValueError(f"cannot render {uid} in {folder}")

    monkeypatch.setattr(markdown, "render", boom)

    code, output = run(tmp_path, "123")

    assert code == 1
    assert "Could not convert message 123 to Markdown" in output
    assert "--format raw" in output
    assert "Traceback" not in output
    assert recorder.opened == []
    assert recorder.marked == []


def test_the_connection_is_closed_while_the_editor_is_open(
    tmp_path: Path, recorder: Recorder
) -> None:
    run(tmp_path, "123")

    assert recorder.events == [
        "connect", "fetch", "logout",
        "editor",
        "connect", "mark", "logout",
    ]  # fmt: skip


def test_keep_unread_does_not_touch_the_flags(
    tmp_path: Path, recorder: Recorder
) -> None:
    code, output = run(tmp_path, "123", "--keep-unread")

    assert code == 0
    assert "was not marked as read" in output
    assert recorder.marked == []
    assert recorder.events.count("connect") == 1


def test_folder_option(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path, "123", "-f", "Work")

    assert code == 0
    assert recorder.fetched == [("Work", 123)]
    assert recorder.marked == [("Work", 123)]


def test_editor_failure_leaves_the_message_unread(
    tmp_path: Path, recorder: Recorder
) -> None:
    recorder.editor_error = EditorError("vim exited with status 1")

    code, output = run(tmp_path, "123")

    assert code == 1
    assert "vim exited with status 1" in output
    assert "not marked as read" in output
    assert "Traceback" not in output
    assert recorder.marked == []


def test_unknown_uid_never_opens_the_editor(tmp_path: Path, recorder: Recorder) -> None:
    recorder.fetch_error = ImapError("No message with UID 999 in folder 'INBOX'")

    code, output = run(tmp_path, "999")

    assert code == 1
    assert "No message with UID 999" in output
    assert recorder.opened == []
    assert recorder.marked == []


def test_failure_to_mark_is_a_clean_error(tmp_path: Path, recorder: Recorder) -> None:
    recorder.mark_error = ImapError("Could not mark message 123 as read")

    code, output = run(tmp_path, "123")

    assert code == 1
    assert "Could not mark message 123 as read" in output
    assert "Traceback" not in output


@pytest.mark.parametrize("bad", ["abc", "0", "-3"])
def test_uid_must_be_a_positive_integer(
    tmp_path: Path, recorder: Recorder, bad: str
) -> None:
    code, _ = run(tmp_path, bad)

    assert code == 2
    assert recorder.fetched == []


def test_a_uid_is_required(tmp_path: Path, recorder: Recorder) -> None:
    code, _ = run(tmp_path)

    assert code == 2
    assert recorder.fetched == []
