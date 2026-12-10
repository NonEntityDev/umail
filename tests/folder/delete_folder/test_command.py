import imaplib
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client
from umail.imap.client import FolderToDelete, ImapError

runner = CliRunner()
SINGLE = [FolderToDelete("Old", "Old", 42)]
TREE = [
    FolderToDelete("Work/Clients/Acme", "Work/Clients/Acme", 2),
    FolderToDelete("Work/Clients", "Work/Clients", 0),
    FolderToDelete("Work", "Work", 3),
]


@final
class Recorder:
    def __init__(self) -> None:
        self.plan: list[FolderToDelete] | ImapError = SINGLE
        self.planned: list[tuple[str, bool]] = []
        self.deleted: list[str] = []
        self.fail_on: str | None = None
        self.logged_out: bool = False


@final
class FakeConn:
    def __init__(self, rec: Recorder) -> None:
        self.rec = rec

    def logout(self) -> None:
        self.rec.logged_out = True


@pytest.fixture
def rec(monkeypatch: pytest.MonkeyPatch) -> Recorder:
    state = Recorder()

    def connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn(state)))

    def plan(
        _conn: imaplib.IMAP4, path: str, *, recursive: bool
    ) -> list[FolderToDelete]:
        state.planned.append((path, recursive))
        if isinstance(state.plan, ImapError):
            raise state.plan
        return state.plan

    def delete(_conn: imaplib.IMAP4, name: str, shown: str | None = None) -> None:
        if state.fail_on == name:
            raise ImapError(f"Cannot delete {shown}: [INUSE] Mailbox is in use")
        state.deleted.append(name)

    monkeypatch.setattr(client, "connect", connect)
    monkeypatch.setattr(client, "plan_folder_deletion", plan)
    monkeypatch.setattr(client, "delete_folder", delete)
    return state


def run(tmp_path: Path, *args: str, answer: str | None = "y\n") -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(
        app, ["--config", str(config), "folder", "delete", *args], input=answer
    )
    return result.exit_code, result.output


def test_deletes_after_confirmation_and_shows_what_is_lost(
    tmp_path: Path, rec: Recorder
) -> None:
    code, output = run(tmp_path, "Old")

    assert code == 0
    flat = " ".join(output.split())
    assert "Folder: Old Messages: 42" in flat
    assert "permanently" in flat and "do not go to Trash" in flat
    assert "Delete this folder?" in flat
    assert "Deleted folder Old (42 messages)" in flat
    assert rec.deleted == ["Old"]
    assert rec.planned == [("Old", False)]
    assert rec.logged_out


def test_declining_changes_nothing(tmp_path: Path, rec: Recorder) -> None:
    code, output = run(tmp_path, "Old", answer="n\n")

    assert code == 1
    assert "Aborted. Nothing was changed." in output
    assert rec.deleted == []


def test_the_default_answer_is_no(tmp_path: Path, rec: Recorder) -> None:
    code, _ = run(tmp_path, "Old", answer="\n")

    assert code == 1
    assert rec.deleted == []


def test_force_skips_the_question(tmp_path: Path, rec: Recorder) -> None:
    code, output = run(tmp_path, "Old", "--force", answer=None)

    assert code == 0
    assert "Delete this folder?" not in output
    assert rec.deleted == ["Old"]


def test_an_empty_folder_says_so(tmp_path: Path, rec: Recorder) -> None:
    rec.plan = [FolderToDelete("Empty", "Empty", 0)]

    _, output = run(tmp_path, "Empty")

    assert "The folder is empty." in output
    assert "Deleted folder Empty (0 messages)" in output


def test_a_single_message_is_not_pluralised(tmp_path: Path, rec: Recorder) -> None:
    rec.plan = [FolderToDelete("One", "One", 1)]

    _, output = run(tmp_path, "One")

    assert "Deleted folder One (1 message)" in output


def test_recursive_lists_every_folder_and_deletes_deepest_first(
    tmp_path: Path, rec: Recorder
) -> None:
    rec.plan = TREE

    code, output = run(tmp_path, "Work", "--recursive")

    assert code == 0
    flat = " ".join(output.split())
    assert "Work/Clients/Acme (2 messages)" in flat
    assert "Work/Clients (0 messages)" in flat
    assert "Delete these 3 folders and their 5 messages?" in flat
    assert rec.planned == [("Work", True)]
    assert rec.deleted == ["Work/Clients/Acme", "Work/Clients", "Work"]


def test_a_refused_plan_changes_nothing(tmp_path: Path, rec: Recorder) -> None:
    rec.plan = ImapError("INBOX cannot be deleted")

    code, output = run(tmp_path, "INBOX", "--force")

    assert code == 1
    assert "INBOX cannot be deleted" in output
    assert rec.deleted == []


def test_failure_midway_reports_what_was_deleted(tmp_path: Path, rec: Recorder) -> None:
    rec.plan = TREE
    rec.fail_on = "Work/Clients"

    code, output = run(tmp_path, "Work", "--recursive", "--force")

    assert code == 1
    flat = " ".join(output.split())
    assert "Cannot delete Work/Clients: [INUSE] Mailbox is in use" in flat
    assert "Already deleted: Work/Clients/Acme" in flat
    assert "Work" not in rec.deleted
    assert rec.logged_out


def test_failure_on_the_first_folder_says_nothing_was_deleted(
    tmp_path: Path, rec: Recorder
) -> None:
    rec.fail_on = "Old"

    code, output = run(tmp_path, "Old", "--force")

    assert code == 1
    assert "Nothing was deleted" in output


def test_markup_in_names_is_shown_literally(tmp_path: Path, rec: Recorder) -> None:
    rec.plan = [FolderToDelete("[bold]x[/]", "[bold]x[/]", 1)]

    _, output = run(tmp_path, "[bold]x[/]", "--force")

    assert "Deleted folder [bold]x[/] (1 message)" in output


def test_path_is_required(tmp_path: Path, rec: Recorder) -> None:
    code, _ = run(tmp_path)

    assert code == 2
    assert rec.planned == []
