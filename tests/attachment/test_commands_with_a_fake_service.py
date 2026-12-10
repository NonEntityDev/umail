"""attachment list/save and email read only orchestrate and show."""

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, content, fake_credentials, write_config
from umail.cli import app
from umail.errors import NotFound
from umail.infra import editor
from umail.models import AttachmentContent, AttachmentInfo, RawMessage
from umail.services import container
from umail.services.container import Services

runner = CliRunner()
INFO = AttachmentInfo(1, "a.txt", "text/plain", 5)


@final
@dataclass
class Log:
    calls: list[str] = field(default_factory=lambda: [])


@final
class FakeAttachments:
    def __init__(self, log: Log) -> None:
        self.log = log
        self.error: Exception | None = None

    def list(self, folder: str, uid: int) -> tuple[AttachmentInfo, ...]:
        self.log.calls.append(f"list {folder} {uid}")
        return (INFO,)

    def fetch(
        self, folder: str, uid: int, name: str, index: int | None
    ) -> AttachmentContent:
        self.log.calls.append(f"fetch {folder} {uid} {name} {index}")
        if self.error:
            raise self.error
        return AttachmentContent(INFO, b"hello")


@final
class FakeMessages:
    def __init__(self, log: Log) -> None:
        self.log = log

    def fetch(self, folder: str, uid: int) -> RawMessage:
        self.log.calls.append(f"fetch {folder} {uid}")
        return RawMessage(folder, uid, b"From: a@x.com\r\nSubject: S\r\n\r\nBody\r\n")

    def mark_read(self, folder: str, uid: int) -> None:
        self.log.calls.append(f"mark_read {folder} {uid}")


@pytest.fixture
def log(monkeypatch: pytest.MonkeyPatch) -> Log:
    state = Log()
    services = cast(
        Services,
        cast(
            object,
            SimpleNamespace(
                attachments=FakeAttachments(state),
                messages=FakeMessages(state),
                credentials=fake_credentials(),
            ),
        ),
    )

    def build(_path: Path, _mailbox: str | None = None) -> Services:
        return services

    def open_in_editor(_data: bytes, filename: str) -> None:
        state.calls.append(f"editor {filename[-3:]}")

    monkeypatch.setattr(container, "build_services", build)
    monkeypatch.setattr(editor, "open_in_editor", open_in_editor)
    return state


def invoke(tmp_path: Path, *args: str) -> tuple[int, str, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), *args])
    return result.exit_code, result.stdout, result.stderr


def test_list(tmp_path: Path, log: Log) -> None:
    code, stdout, _ = invoke(tmp_path, "attachment", "list", "4", "-f", "Work")

    assert code == 0
    assert "a.txt" in stdout
    assert log.calls == ["list Work 4"]


def test_save_writes_what_the_service_returned(tmp_path: Path, log: Log) -> None:
    code, stdout, _ = invoke(
        tmp_path, "attachment", "save", "4", "a.txt", str(tmp_path), "--index", "1"
    )

    assert code == 0
    assert (tmp_path / "a.txt").read_bytes() == b"hello"
    assert content(stdout) == [
        "Using mailbox work.",
        f"Saved a.txt (5 B) to {tmp_path / 'a.txt'}",
    ]
    assert log.calls == ["fetch INBOX 4 a.txt 1"]


def test_save_never_overwrites_without_force(tmp_path: Path, log: Log) -> None:
    _ = (tmp_path / "a.txt").write_bytes(b"old")

    code, _, stderr = invoke(
        tmp_path, "attachment", "save", "4", "a.txt", str(tmp_path)
    )

    assert code == 1
    assert "already exists; use --force" in stderr
    assert (tmp_path / "a.txt").read_bytes() == b"old"
    assert log.calls == ["fetch INBOX 4 a.txt None"]


def test_save_to_a_missing_directory_is_the_error_line(
    tmp_path: Path, log: Log
) -> None:
    code, _, stderr = invoke(
        tmp_path, "attachment", "save", "4", "a.txt", "/nonexistent/dir/x"
    )

    assert code == 1
    assert stderr == "Error: The directory /nonexistent/dir does not exist\n"
    assert log.calls == ["fetch INBOX 4 a.txt None"]


def test_save_service_errors_are_the_error_line(
    tmp_path: Path, log: Log, monkeypatch: pytest.MonkeyPatch
) -> None:
    def build(_path: Path, _mailbox: str | None = None) -> Services:
        fake = FakeAttachments(log)
        fake.error = NotFound("No attachment named a.txt in message 4. It has: b")
        return cast(
            Services,
            cast(
                object,
                SimpleNamespace(attachments=fake, credentials=fake_credentials()),
            ),
        )

    monkeypatch.setattr(container, "build_services", build)

    code, _, stderr = invoke(
        tmp_path, "attachment", "save", "4", "a.txt", str(tmp_path)
    )

    assert code == 1
    assert stderr == "Error: No attachment named a.txt in message 4. It has: b\n"


def test_read_fetches_then_edits_then_marks_read(tmp_path: Path, log: Log) -> None:
    code, stdout, _ = invoke(tmp_path, "email", "read", "4")

    assert code == 0
    assert content(stdout) == ["Using mailbox work.", "Marked message 4 as read."]
    assert log.calls == ["fetch INBOX 4", "editor .md", "mark_read INBOX 4"]


def test_read_keep_unread_does_not_mark(tmp_path: Path, log: Log) -> None:
    code, stdout, _ = invoke(tmp_path, "email", "read", "4", "--keep-unread")

    assert code == 0
    assert content(stdout) == [
        "Using mailbox work.",
        "Message 4 was not marked as read.",
    ]
    assert log.calls == ["fetch INBOX 4", "editor .md"]


def test_read_editor_failure_leaves_the_message_unread(
    tmp_path: Path, log: Log, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_data: bytes, _filename: str) -> None:
        raise editor.EditorError("vim exited with status 1")

    monkeypatch.setattr(editor, "open_in_editor", broken)

    code, _, stderr = invoke(tmp_path, "email", "read", "4")

    assert code == 1
    assert (
        stderr == "Error: vim exited with status 1. Message 4 was not marked as read.\n"
    )
    assert log.calls == ["fetch INBOX 4"]
