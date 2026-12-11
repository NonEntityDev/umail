import contextlib
from collections.abc import Generator
from datetime import date, datetime
from typing import final

import pytest

from tests.helpers import content
from tests.views.data import WHEN
from umail.models import (
    MessageDeletionPlan,
    MessageLocation,
    MessageSummary,
    MoveResult,
)
from umail.views import messages as view

ONE = MessageSummary(7, WHEN, "Hi", "a@x.com")
TWO = MessageSummary(8, WHEN, "Yo [b]", "b@x.com", True)


def shown(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return content(capsys.readouterr().out)


def test_no_messages(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_messages(())

    assert shown(capsys) == ["No messages found."]


def test_messages_are_listed_with_their_uid_and_summary(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_messages((ONE, TWO))

    assert shown(capsys) == [
        "Messages",
        "UID Flags Message",
        "7 Dec, 10th of 2026 - 09:30am",
        "Hi",
        "a@x.com",
        "8 Dec, 10th of 2026 - 09:30am",
        "Yo [b]",
        "b@x.com",
        "2 messages found.",
    ]


def test_one_message_is_counted_in_the_singular(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_messages((ONE,))

    assert shown(capsys)[-1] == "1 message found."


@pytest.mark.parametrize(
    ("plan", "question"),
    [
        (MessageDeletionPlan("INBOX", (ONE,), "Trash"), "Move this message to Trash?"),
        (
            MessageDeletionPlan("INBOX", (ONE, TWO), "Trash"),
            "Move these 2 messages to Trash?",
        ),
        (
            MessageDeletionPlan("INBOX", (ONE,), None),
            "Permanently delete this message?",
        ),
        (
            MessageDeletionPlan("INBOX", (ONE, TWO), None),
            "Permanently delete these 2 messages?",
        ),
    ],
)
def test_deletion_questions(plan: MessageDeletionPlan, question: str) -> None:
    assert view.deletion_question(plan) == question


def test_deletion_results(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_deleted(MessageDeletionPlan("INBOX", (ONE,), "Trash"))
    view.show_deleted(MessageDeletionPlan("INBOX", (ONE, TWO), None))

    assert shown(capsys) == [
        "Moved message 7 from INBOX to Trash.",
        "Permanently deleted 2 messages (7, 8) from INBOX.",
    ]


def test_moved_prints_names_literally(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_moved(MoveResult("INBOX", "A/[bold]B[/]", (7, 8)))

    assert shown(capsys) == ["Moved 2 messages (7, 8) from INBOX to A/[bold]B[/]."]


def test_moved_one_message(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_moved(MoveResult("INBOX", "Work", (7,)))

    assert shown(capsys) == ["Moved message 7 from INBOX to Work."]


def test_aborted_goes_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_aborted()

    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "Aborted. Nothing was changed.\n")


# ------------------------------------------------------------ announcements


def test_listing_announcement_prints_the_folder_literally(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_listing("Work/[bold]X[/]", "unread")

    assert shown(capsys) == ["Listing emails on Work/[bold]X[/] with status unread..."]


def test_listing_announcement_with_a_limit(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_listing("INBOX", "unread", 20)

    assert shown(capsys) == [
        "Listing up to 20 emails on INBOX with status unread...",
    ]


def test_listing_announcement_with_a_date_range(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_listing("INBOX", "all", None, date(2026, 12, 1), date(2026, 12, 10))

    assert shown(capsys) == [
        "Listing emails on INBOX with status all, "
        + "received from 2026-12-01 before 2026-12-10...",
    ]


def test_listing_announcement_with_only_one_end(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_listing("A", "all", None, date(2026, 12, 1), None)
    view.show_listing("A", "all", None, None, date(2026, 12, 1))

    assert shown(capsys) == [
        "Listing emails on A with status all, received from 2026-12-01...",
        "Listing emails on A with status all, received before 2026-12-01...",
    ]


def test_searching_announcement(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_searching("All Mail", "from:andre")

    assert shown(capsys) == ['Searching emails on All Mail for "from:andre"...']


def test_searching_announcement_with_a_limit_and_a_range(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_searching("INBOX", "x", 20, date(2026, 12, 1), date(2026, 12, 10))

    assert shown(capsys) == [
        'Searching up to 20 emails on INBOX for "x", '
        + "received from 2026-12-01 before 2026-12-10...",
    ]


def test_a_term_with_markup_is_shown_literally(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_searching("All Mail", "subject:[bold]x[/]")

    assert shown(capsys) == [
        'Searching emails on All Mail for "subject:[bold]x[/]"...',
    ]


def test_deleting_announcement(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_deleting("Work")

    assert shown(capsys) == ["Deleting emails from Work..."]


# ------------------------------------------------------------------ progress


def test_searching_without_a_terminal_prints_nothing_and_progress_is_a_no_op(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with view.searching() as progress:
        progress(1, 2)

    assert capsys.readouterr().out == ""


@final
class StubStatus:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def update(self, message: str) -> None:
        self.events.append(f"update {message}")


@final
class StubConsole:
    is_terminal = True

    def __init__(self) -> None:
        self.events: list[str] = []

    @contextlib.contextmanager
    def status(self, message: str, *, spinner: str) -> Generator[StubStatus]:
        del spinner
        self.events.append(f"start {message}")
        try:
            yield StubStatus(self.events)
        finally:
            self.events.append("stop")


def test_searching_on_a_terminal_shows_the_progress(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StubConsole()
    monkeypatch.setattr(view, "out", stub)

    with view.searching() as progress:
        progress(20, 413)

    assert stub.events == [
        "start Searching...",
        "update Searching... 20 of 413 messages",
        "stop",
    ]


def test_the_progress_is_taken_down_when_the_search_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StubConsole()
    monkeypatch.setattr(view, "out", stub)

    with pytest.raises(RuntimeError), view.searching():
        raise RuntimeError("boom")

    assert stub.events[-1] == "stop"


# ------------------------------------------------------------------- summary


@pytest.mark.parametrize(
    ("when", "text"),
    [
        (datetime(2025, 12, 5, 9, 30), "Dec, 5th of 2025 - 09:30am"),
        (datetime(2025, 1, 1, 0, 5), "Jan, 1st of 2025 - 12:05am"),
        (datetime(2025, 2, 2, 12, 0), "Feb, 2nd of 2025 - 12:00pm"),
        (datetime(2025, 3, 3, 13, 7), "Mar, 3rd of 2025 - 01:07pm"),
        (datetime(2025, 4, 11, 23, 59), "Apr, 11th of 2025 - 11:59pm"),
        (datetime(2025, 5, 12, 1, 0), "May, 12th of 2025 - 01:00am"),
        (datetime(2025, 6, 13, 1, 0), "Jun, 13th of 2025 - 01:00am"),
        (datetime(2025, 7, 21, 1, 0), "Jul, 21st of 2025 - 01:00am"),
        (datetime(2025, 8, 22, 1, 0), "Aug, 22nd of 2025 - 01:00am"),
        (datetime(2025, 9, 23, 1, 0), "Sep, 23rd of 2025 - 01:00am"),
        (datetime(2025, 10, 30, 1, 0), "Oct, 30th of 2025 - 01:00am"),
    ],
)
def test_received_format(when: datetime, text: str) -> None:
    assert view.format_received(when) == text


def lines_of(message: MessageSummary) -> list[str]:
    return view.render_summary(message).plain.splitlines()


def test_a_summary_is_date_subject_sender_attachments_then_where_it_is() -> None:
    message = MessageSummary(
        9,
        WHEN,
        "S",
        "a@x.com",
        True,
        (("application/pdf", 2),),
        (MessageLocation("All Mail"),),
    )

    assert lines_of(message) == [
        "Dec, 10th of 2026 - 09:30am",
        "S",
        "a@x.com",
        "Attachments: 2 application/pdf",
        "On All Mail",
    ]


def test_several_folders_come_with_their_uids() -> None:
    message = MessageSummary(
        9,
        WHEN,
        "S",
        "a@x.com",
        True,
        locations=(
            MessageLocation("INBOX", 42),
            MessageLocation("Folders/Receipts", 7),
        ),
    )

    assert lines_of(message)[-1] == "On INBOX (UID 42), Folders/Receipts (UID 7)"


def test_a_message_that_could_not_be_found_says_so() -> None:
    message = MessageSummary(9, WHEN, "S", "a@x.com", True, locations=())

    assert lines_of(message)[-1] == "On (not found)"


def test_no_locations_known_means_no_line() -> None:
    message = MessageSummary(9, WHEN, "S", "a@x.com", True)

    assert lines_of(message) == ["Dec, 10th of 2026 - 09:30am", "S", "a@x.com"]


def test_a_folder_with_markup_is_shown_literally() -> None:
    message = MessageSummary(
        9, WHEN, "S", "a@x.com", True, locations=(MessageLocation("[bold]X[/]"),)
    )

    assert lines_of(message)[-1] == "On [bold]X[/]"


def test_attachments_are_listed_by_type() -> None:
    message = MessageSummary(
        9, WHEN, "S", "a@x.com", True, (("application/pdf", 2), ("image/png", 1))
    )

    assert lines_of(message)[-1] == "Attachments: 2 application/pdf, 1 image/png"


def test_deletion_plan_shows_the_same_summaries_as_a_list(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_deletion_plan(MessageDeletionPlan("INBOX", (ONE, TWO), "Trash"))
    planned = shown(capsys)
    view.show_messages((ONE, TWO))

    assert planned == ["Messages to delete", *shown(capsys)[1:]]


def test_the_flags_column_follows_the_uid_and_is_centered() -> None:
    flagged = MessageSummary(9, WHEN, "S", "a@x.com", True, unsubscribable=True)

    table = view.render_messages([flagged, ONE])

    assert [c.header for c in table.columns] == ["UID", "Flags", "Message"]
    assert table.columns[1].justify == "center"
    assert [str(cell) for cell in table.columns[1].cells] == ["U", ""]
