"""The folder commands only validate, orchestrate and show: no IMAP involved."""

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, content, fake_credentials, write_config
from umail.cli import app
from umail.errors import NotFound, PartialFailure
from umail.models import (
    FolderDeletionPlan,
    FolderInfo,
    FolderRenameResult,
    FolderToDelete,
)
from umail.services import container
from umail.services.container import Services

runner = CliRunner()
PLAN = FolderDeletionPlan(
    (FolderToDelete("W/C", "W/C", 2), FolderToDelete("W", "W", 3))
)


@final
@dataclass
class FakeFolders:
    calls: list[str] = field(default_factory=lambda: [])
    plan_error: Exception | None = None
    delete_error: Exception | None = None

    def list(self) -> tuple[FolderInfo, ...]:
        self.calls.append("list")
        return (FolderInfo("INBOX", "/", ()),)

    def create(self, path: str) -> tuple[str, ...]:
        self.calls.append(f"create {path}")
        return (path,)

    def rename(self, source: str, target: str) -> FolderRenameResult:
        self.calls.append(f"rename {source} {target}")
        if self.plan_error:
            raise self.plan_error
        return FolderRenameResult(source, target, (), 0)

    def plan_deletion(self, path: str, *, recursive: bool) -> FolderDeletionPlan:
        self.calls.append(f"plan {path} {recursive}")
        if self.plan_error:
            raise self.plan_error
        return PLAN

    def delete(self, plan: FolderDeletionPlan) -> tuple[FolderToDelete, ...]:
        self.calls.append("delete")
        if self.delete_error:
            raise self.delete_error
        return plan.folders


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeFolders:
    folders = FakeFolders()
    services = cast(
        Services,
        cast(object, SimpleNamespace(folders=folders, credentials=fake_credentials())),
    )

    def build(_path: Path, _mailbox: str | None = None) -> Services:
        return services

    monkeypatch.setattr(container, "build_services", build)
    return folders


def invoke(tmp_path: Path, *args: str, stdin: str = "") -> tuple[int, str, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), *args], input=stdin)
    return result.exit_code, result.stdout, result.stderr


def test_list(tmp_path: Path, fake: FakeFolders) -> None:
    code, stdout, _ = invoke(tmp_path, "folder", "list")

    assert code == 0
    assert "INBOX" in stdout
    assert fake.calls == ["list"]


def test_create(tmp_path: Path, fake: FakeFolders) -> None:
    code, stdout, _ = invoke(tmp_path, "folder", "create", "A/B")

    assert code == 0
    assert content(stdout) == ["Using mailbox work.", "Created folder A/B"]
    assert fake.calls == ["create A/B"]


def test_errors_become_the_error_line(tmp_path: Path, fake: FakeFolders) -> None:
    fake.plan_error = NotFound("Folder Nope does not exist")

    code, _, stderr = invoke(tmp_path, "folder", "delete", "Nope")

    assert (code, stderr) == (1, "Error: Folder Nope does not exist\n")
    assert fake.calls == ["plan Nope False"]


def test_declining_deletes_nothing(tmp_path: Path, fake: FakeFolders) -> None:
    code, _, stderr = invoke(tmp_path, "folder", "delete", "W", stdin="n\n")

    assert (code, stderr) == (1, "Aborted. Nothing was changed.\n")
    assert fake.calls == ["plan W False"]


def test_confirming_deletes_the_plan(tmp_path: Path, fake: FakeFolders) -> None:
    code, stdout, _ = invoke(
        tmp_path, "folder", "delete", "W", "--recursive", stdin="y\n"
    )

    assert code == 0
    assert "Deleted folder W (3 messages)" in stdout
    assert fake.calls == ["plan W True", "delete"]


def test_force_skips_the_question(tmp_path: Path, fake: FakeFolders) -> None:
    code, stdout, _ = invoke(tmp_path, "folder", "delete", "W", "--force")

    assert code == 0
    assert "[y/n]" not in stdout
    assert fake.calls == ["plan W False", "delete"]


def test_partial_failure_shows_what_was_deleted_then_the_error(
    tmp_path: Path, fake: FakeFolders
) -> None:
    fake.delete_error = PartialFailure(
        "Cannot delete W. Already deleted: W/C", ("W/C",)
    )

    code, stdout, stderr = invoke(tmp_path, "folder", "delete", "W", "--force")

    assert code == 1
    assert "Deleted folder W/C (2 messages)" in stdout
    assert "Deleted folder W (" not in stdout
    assert stderr == "Error: Cannot delete W. Already deleted: W/C\n"


def test_rename(tmp_path: Path, fake: FakeFolders) -> None:
    code, stdout, _ = invoke(tmp_path, "folder", "rename", "Work/A", "Archive/A")

    assert code == 0
    assert content(stdout) == [
        "Using mailbox work.",
        "Renamed folder Work/A to Archive/A.",
    ]
    assert fake.calls == ["rename Work/A Archive/A"]


def test_rename_errors_are_the_error_line(tmp_path: Path, fake: FakeFolders) -> None:
    fake.plan_error = NotFound("Folder Nope does not exist")

    code, stdout, stderr = invoke(tmp_path, "folder", "rename", "Nope", "X")

    assert (code, content(stdout)) == (1, ["Using mailbox work."])
    assert stderr == "Error: Folder Nope does not exist\n"
