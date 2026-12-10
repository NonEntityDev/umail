"""search, delete and move only validate, orchestrate and show."""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.errors import NotFound, Refused
from umail.models import MessageDeletionPlan, MessageSummary, MoveResult
from umail.services import container
from umail.services.container import Services
from umail.services.messages import Status

runner = CliRunner()
ONE = MessageSummary(7, datetime(2026, 12, 10, 9, 30), "Hi", "a@x.com", True)


@final
@dataclass
class FakeMessages:
    calls: list[str] = field(default_factory=lambda: [])
    error: Exception | None = None

    def search(
        self,
        folder: str,
        status: Status,
        limit: int | None,
        sender: str | None = None,
    ) -> tuple[MessageSummary, ...]:
        origin = "" if sender is None else f" from {sender}"
        self.calls.append(f"search {folder} {status.value} {limit}{origin}")
        return (ONE,)

    def plan_deletion(
        self, folder: str, uids: list[int], *, hard: bool
    ) -> MessageDeletionPlan:
        self.calls.append(f"plan {folder} {uids} hard={hard}")
        if self.error:
            raise self.error
        return MessageDeletionPlan(folder, (ONE,), None if hard else "Trash")

    def delete(self, plan: MessageDeletionPlan) -> None:
        self.calls.append(f"delete {plan.destination}")

    def move(self, folder: str, uids: list[int], destination: str) -> MoveResult:
        self.calls.append(f"move {folder} {uids} {destination}")
        if self.error:
            raise self.error
        return MoveResult(folder, destination, tuple(uids))


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeMessages:
    service = FakeMessages()
    services = cast(Services, cast(object, SimpleNamespace(messages=service)))

    def build(_path: Path) -> Services:
        return services

    monkeypatch.setattr(container, "build_services", build)
    return service


def invoke(tmp_path: Path, *args: str, stdin: str = "") -> tuple[int, str, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "email", *args], input=stdin)
    return result.exit_code, result.stdout, result.stderr


def test_search_passes_the_options(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "search", "-f", "Work", "-s", "all", "-n", "3")

    assert code == 0
    assert stdout.startswith("Listing emails on Work with status all...\n")
    assert "Dec, 10th of 2026 - 09:30am" in stdout
    assert fake.calls == ["search Work all 3"]


def test_delete_declined_changes_nothing(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, stderr = invoke(tmp_path, "delete", "7", stdin="n\n")

    assert code == 1
    assert "Move this message to Trash?" in stdout
    assert stderr == "Aborted. Nothing was changed.\n"
    assert fake.calls == ["plan INBOX [7] hard=False"]


def test_delete_confirmed(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "delete", "7", stdin="y\n")

    assert code == 0
    assert stdout.endswith("Moved message 7 from INBOX to Trash.\n")
    assert fake.calls == ["plan INBOX [7] hard=False", "delete Trash"]


def test_delete_hard_force(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "delete", "7", "--hard", "--force")

    assert code == 0
    assert "[y/n]" not in stdout
    assert fake.calls == ["plan INBOX [7] hard=True", "delete None"]


def test_delete_refusal_is_the_error_line(tmp_path: Path, fake: FakeMessages) -> None:
    fake.error = Refused("The messages are already in 'Trash'")

    code, stdout, stderr = invoke(tmp_path, "delete", "7", "--force")

    assert (code, stdout) == (1, "Deleting emails from INBOX...\n\n")
    assert stderr == "Error: The messages are already in 'Trash'\n"
    assert fake.calls == ["plan INBOX [7] hard=False"]


def test_move(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "move", "7", "8", "Work")

    assert (code, stdout) == (0, "Moved 2 messages (7, 8) from INBOX to Work.\n")
    assert fake.calls == ["move INBOX [7, 8] Work"]


def test_move_error(tmp_path: Path, fake: FakeMessages) -> None:
    fake.error = NotFound("Folder Nope does not exist")

    code, _, stderr = invoke(tmp_path, "move", "7", "Nope")

    assert (code, stderr) == (1, "Error: Folder Nope does not exist\n")


def test_search_from_filters_and_is_announced(
    tmp_path: Path, fake: FakeMessages
) -> None:
    code, stdout, _ = invoke(tmp_path, "search", "--from", " Claro.com.br ")

    assert code == 0
    assert stdout.startswith(
        "Listing emails on INBOX with status unread from Claro.com.br...\n\n"
    )
    assert fake.calls == ["search INBOX unread None from  Claro.com.br "]


def test_search_without_from_has_no_filter(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "search")

    assert code == 0
    assert " from " not in stdout.splitlines()[0]
    assert fake.calls == ["search INBOX unread None"]
