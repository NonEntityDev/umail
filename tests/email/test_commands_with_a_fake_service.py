"""list, delete and move only validate, orchestrate and show."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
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
from umail.services.messages import SortField, SortOrder, Status

runner = CliRunner()
ONE = MessageSummary(7, datetime(2026, 12, 10, 9, 30), "Hi", "a@x.com", True)


@final
@dataclass
class FakeMessages:
    calls: list[str] = field(default_factory=lambda: [])
    error: Exception | None = None

    def list(
        self,
        folder: str,
        status: Status,
        limit: int | None,
        sort_by: SortField,
        order: SortOrder,
        after: date | None,
        before: date | None,
    ) -> tuple[MessageSummary, ...]:
        self.calls.append(
            f"list {folder} {status.value} {limit} {sort_by.value} {order.value}"
            + ("" if after is None else f" after={after}")
            + ("" if before is None else f" before={before}")
        )
        return (ONE,)

    def plan_deletion(
        self, folder: str, uids: Sequence[int], *, hard: bool
    ) -> MessageDeletionPlan:
        self.calls.append(f"plan {folder} {uids} hard={hard}")
        if self.error:
            raise self.error
        return MessageDeletionPlan(folder, (ONE,), None if hard else "Trash")

    def delete(self, plan: MessageDeletionPlan) -> None:
        self.calls.append(f"delete {plan.destination}")

    def move(self, folder: str, uids: Sequence[int], destination: str) -> MoveResult:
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


def test_list_passes_the_options(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "list", "-f", "Work", "-s", "all", "-n", "3")

    assert code == 0
    assert stdout.startswith("Listing up to 3 emails on Work with status all...\n")
    assert "Dec, 10th of 2026 - 09:30am" in stdout
    assert fake.calls == ["list Work all 3 date desc"]


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), "date desc"),
        (("--sort-by", "from"), "from desc"),
        (("--sort_by", "subject"), "subject desc"),
        (("--sort-by=SUBJECT",), "subject desc"),
        (("--order", "asc"), "date asc"),
        (("--order=ASC", "--sort_by=from"), "from asc"),
    ],
)
def test_list_sort_options(
    tmp_path: Path, fake: FakeMessages, args: tuple[str, ...], expected: str
) -> None:
    code, _, _ = invoke(tmp_path, "list", *args)

    assert code == 0
    assert fake.calls == [f"list INBOX unread None {expected}"]


def test_list_date_range_is_passed_and_announced(
    tmp_path: Path, fake: FakeMessages
) -> None:
    code, stdout, _ = invoke(
        tmp_path, "list", "-n", "5", "--after", "2026-12-01", "--before", "2026-12-10"
    )

    assert code == 0
    assert stdout.startswith(
        "Listing up to 5 emails on INBOX with status unread, "
        + "received from 2026-12-01 before 2026-12-10...\n\n"
    )
    assert fake.calls == [
        "list INBOX unread 5 date desc after=2026-12-01 before=2026-12-10"
    ]


@pytest.mark.parametrize("before", ["2026-12-10", "2026-12-09"])
def test_list_refuses_an_empty_range_before_announcing(
    tmp_path: Path, fake: FakeMessages, before: str
) -> None:
    code, stdout, stderr = invoke(
        tmp_path, "list", "--after", "2026-12-10", "--before", before
    )

    assert (code, stdout) == (1, "")
    assert stderr == f"Error: Empty date range: 2026-12-10 is not before {before}\n"
    assert fake.calls == []


def test_list_one_sided_range(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "list", "--before", "2026-12-10")

    assert code == 0
    assert stdout.startswith(
        "Listing emails on INBOX with status unread, received before 2026-12-10...\n"
    )
    assert fake.calls == ["list INBOX unread None date desc before=2026-12-10"]


@pytest.mark.parametrize("args", [("--sort-by", "size"), ("--order", "up")])
def test_list_refuses_unknown_sort_values(
    tmp_path: Path, fake: FakeMessages, args: tuple[str, ...]
) -> None:
    code, _, stderr = invoke(tmp_path, "list", *args)

    assert code == 2
    assert fake.calls == []
    assert args[1] in stderr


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


def test_from_is_not_an_option_of_list(tmp_path: Path, fake: FakeMessages) -> None:
    code, _, _ = invoke(tmp_path, "list", "--from", "claro.com.br")

    assert code == 2
    assert fake.calls == []


def test_list_announces_folder_and_status(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "list")

    assert code == 0
    assert " from " not in stdout.splitlines()[0]
    assert fake.calls == ["list INBOX unread None date desc"]
