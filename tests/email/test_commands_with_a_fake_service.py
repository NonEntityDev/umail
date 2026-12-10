"""list, delete and move only validate, orchestrate and show."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, content, fake_credentials, write_config
from umail.cli import app
from umail.errors import InvalidInput, NotFound, Refused
from umail.models import (
    MessageDeletionPlan,
    MessageSummary,
    MoveResult,
    SearchPlan,
)
from umail.search.query import parse_query
from umail.services import container
from umail.services.container import Services
from umail.services.messages import SortField, SortOrder, Status

runner = CliRunner()
ONE = MessageSummary(7, datetime(2026, 12, 10, 9, 30), "Hi", "a@x.com", True)
TWO = MessageSummary(8, datetime(2026, 12, 9, 9, 30), "Yo", "b@x.com")


@final
@dataclass
class FakeMessages:
    calls: list[str] = field(default_factory=lambda: [])
    error: Exception | None = None
    results: tuple[MessageSummary, ...] = (ONE,)
    listed: tuple[MessageSummary, ...] = (ONE,)

    def list(
        self,
        folder: str,
        status: Status,
        limit: int | None,
        sort_by: SortField,
        order: SortOrder,
        after: date | None,
        before: date | None,
        *,
        with_locations: bool = True,
    ) -> tuple[MessageSummary, ...]:
        self.calls.append(
            f"list {folder} {status.value} {limit} {sort_by.value} {order.value}"
            + ("" if after is None else f" after={after}")
            + ("" if before is None else f" before={before}")
            + ("" if with_locations else " no-locations")
        )
        return self.listed

    def check_term(self, term: str) -> None:
        del term
        if isinstance(self.error, InvalidInput):
            raise self.error

    def prepare_search(self, term: str, folder: str | None) -> SearchPlan:
        self.calls.append(f"prepare {term!r} {folder}")
        if self.error:
            raise self.error
        return SearchPlan(folder or "All Mail", term.strip(), parse_query("x"))

    def search(
        self,
        plan: SearchPlan,
        limit: int | None,
        sort_by: SortField,
        order: SortOrder,
        after: date | None,
        before: date | None,
        progress: Callable[[int, int], None] | None,
        *,
        with_locations: bool = True,
    ) -> tuple[MessageSummary, ...]:
        self.calls.append(
            f"search {plan.folder} {plan.term!r} {limit} {sort_by.value} "
            + order.value
            + ("" if after is None else f" after={after}")
            + ("" if before is None else f" before={before}")
            + ("" if with_locations else " no-locations")
        )
        if progress is not None:
            progress(1, 1)
        return self.results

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
    services = cast(
        Services,
        cast(object, SimpleNamespace(messages=service, credentials=fake_credentials())),
    )

    def build(_path: Path, _mailbox: str | None = None) -> Services:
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
    assert content(stdout)[1] == "Listing up to 3 emails on Work with status all..."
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
    assert content(stdout)[1] == (
        "Listing up to 5 emails on INBOX with status unread, "
        + "received from 2026-12-01 before 2026-12-10..."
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
    assert content(stdout)[1] == (
        "Listing emails on INBOX with status unread, received before 2026-12-10..."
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
    assert "Moved message 7 from INBOX to Trash." in " ".join(content(stdout))
    assert fake.calls == ["plan INBOX [7] hard=False", "delete Trash"]


def test_delete_hard_force(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "delete", "7", "--hard", "--force")

    assert code == 0
    assert "[y/n]" not in stdout
    assert fake.calls == ["plan INBOX [7] hard=True", "delete None"]


def test_delete_refusal_is_the_error_line(tmp_path: Path, fake: FakeMessages) -> None:
    fake.error = Refused("The messages are already in 'Trash'")

    code, stdout, stderr = invoke(tmp_path, "delete", "7", "--force")

    assert (code, content(stdout)) == (
        1,
        ["Using mailbox work.", "Deleting emails from INBOX..."],
    )
    assert stderr == "Error: The messages are already in 'Trash'\n"
    assert fake.calls == ["plan INBOX [7] hard=False"]


def test_move(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(tmp_path, "move", "7", "8", "Work")

    assert code == 0
    assert content(stdout) == [
        "Using mailbox work.",
        "Moved 2 messages (7, 8) from INBOX to Work.",
    ]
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


def test_search_announces_the_folder_and_term_then_shows_the_table(
    tmp_path: Path, fake: FakeMessages
) -> None:
    code, stdout, _ = invoke(tmp_path, "search", "  netflix ")

    assert code == 0
    assert content(stdout)[1] == 'Searching emails on All Mail for "netflix"...'
    assert "Dec, 10th of 2026 - 09:30am" in stdout
    assert fake.calls == [
        "prepare '  netflix ' None",
        "search All Mail 'netflix' None date desc",
    ]


def test_search_passes_every_option(tmp_path: Path, fake: FakeMessages) -> None:
    code, stdout, _ = invoke(
        tmp_path,
        "search", "from:andre", "-f", "Work/Clients", "-n", "5",
        "--sort-by", "from", "--order", "asc",
        "--after", "2026-12-01", "--before", "2026-12-10",
    )  # fmt: skip

    assert code == 0
    assert content(stdout)[1] == (
        'Searching up to 5 emails on Work/Clients for "from:andre", '
        + "received from 2026-12-01 before 2026-12-10..."
    )
    assert fake.calls == [
        "prepare 'from:andre' Work/Clients",
        "search Work/Clients 'from:andre' 5 from asc"
        + " after=2026-12-01 before=2026-12-10",
    ]


def test_search_with_nothing_found(tmp_path: Path, fake: FakeMessages) -> None:
    fake.results = ()

    code, stdout, _ = invoke(tmp_path, "search", "zzz")

    assert code == 0
    assert content(stdout)[-1] == "No messages found."


def test_search_needs_a_term(tmp_path: Path, fake: FakeMessages) -> None:
    code, _, _ = invoke(tmp_path, "search")

    assert code == 2
    assert fake.calls == []


def test_search_errors_are_the_error_line_and_nothing_is_announced(
    tmp_path: Path, fake: FakeMessages
) -> None:
    fake.error = InvalidInput("The search term is empty")

    code, stdout, stderr = invoke(tmp_path, "search", " ")

    assert (code, stdout) == (1, "")
    assert stderr == "Error: The search term is empty\n"
    assert fake.calls == []  # refused before anything that could connect


def test_search_refuses_an_empty_date_range_first(
    tmp_path: Path, fake: FakeMessages
) -> None:
    code, stdout, stderr = invoke(
        tmp_path, "search", "x", "--after", "2026-12-10", "--before", "2026-12-10"
    )

    assert (code, stdout) == (1, "")
    assert "Empty date range" in stderr
    assert fake.calls == []


@pytest.mark.parametrize("args", [("--sort-by", "size"), ("--order", "up")])
def test_search_refuses_unknown_sort_values(
    tmp_path: Path, fake: FakeMessages, args: tuple[str, ...]
) -> None:
    code, _, _ = invoke(tmp_path, "search", "x", *args)

    assert code == 2
    assert fake.calls == []


# --------------------------------------------------------------- --output uid


def test_list_output_uid_prints_only_the_uids(
    tmp_path: Path, fake: FakeMessages
) -> None:
    code, stdout, stderr = invoke(tmp_path, "list", "--output", "uid")

    assert (code, stdout) == (0, "7\n")  # exact: it is meant to be piped
    assert content(stderr) == ["Using mailbox work."]
    assert fake.calls == ["list INBOX unread None date desc no-locations"]


def test_search_output_uid_prints_only_the_uids(
    tmp_path: Path, fake: FakeMessages
) -> None:
    fake.results = (ONE, TWO)

    code, stdout, stderr = invoke(tmp_path, "search", "x", "--output", "uid")

    assert (code, stdout) == (0, "7\n8\n")
    assert content(stderr) == ["Using mailbox work."]
    assert fake.calls[-1] == "search All Mail 'x' None date desc no-locations"


@pytest.mark.parametrize("command", [("list",), ("search", "x")])
def test_output_uid_prints_nothing_when_nothing_is_found(
    tmp_path: Path, fake: FakeMessages, command: tuple[str, ...]
) -> None:
    fake.results = ()
    fake.listed = ()

    code, stdout, _ = invoke(tmp_path, *command, "--output", "uid")

    assert (code, stdout) == (0, "")


def test_output_summary_is_the_default_and_unknown_outputs_are_refused(
    tmp_path: Path, fake: FakeMessages
) -> None:
    code, stdout, _ = invoke(tmp_path, "list", "--output", "summary")
    assert code == 0
    assert content(stdout)[1].startswith("Listing emails")

    code, _, stderr = invoke(tmp_path, "list", "--output", "json")
    assert code != 0
    assert "json" in stderr
    assert len(fake.calls) == 1  # only the first, valid, run reached the service
