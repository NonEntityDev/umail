import contextlib
from collections.abc import Generator
from datetime import date, datetime
from io import StringIO
from typing import cast, final

import pytest
from rich.console import Console
from rich.text import Text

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


def test_no_messages(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_messages(())

    assert capsys.readouterr().out == "No messages found.\n"


def test_messages_are_shown_as_a_table(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_messages((ONE, TWO))

    lines = [line.rstrip() for line in capsys.readouterr().out.splitlines()]
    assert lines[0].split() == ["UID", "Message"]
    assert set(lines[1]) == {"─"}
    assert lines[2:] == [
        "7     Dec, 10th of 2026 - 09:30am",
        "      Hi",
        "      a@x.com",
        "",
        "8     Dec, 10th of 2026 - 09:30am",
        "      Yo [b]",
        "      b@x.com",
    ]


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

    assert capsys.readouterr().out == (
        "Moved message 7 from INBOX to Trash.\n"
        + "Permanently deleted 2 messages (7, 8) from INBOX.\n"
    )


def test_moved_prints_names_literally(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_moved(MoveResult("INBOX", "A/[bold]B[/]", (7, 8)))

    assert capsys.readouterr().out == (
        "Moved 2 messages (7, 8) from INBOX to A/[bold]B[/].\n"
    )


def test_aborted_goes_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    view.show_aborted()

    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "Aborted. Nothing was changed.\n")


def test_listing_announcement_prints_the_folder_literally(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_listing("Work/[bold]X[/]", "unread")

    assert capsys.readouterr().out == (
        "Listing emails on Work/[bold]X[/] with status unread...\n\n"
    )


def test_listing_announcement_highlights_the_folder_and_status_in_purple(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)

    view.show_listing("Work", "all")

    assert buffer.getvalue() == (
        "Listing emails on \x1b[35mWork\x1b[0m with status \x1b[35mall\x1b[0m...\n\n"
    )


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


def colours(text: Text) -> list[tuple[str, str]]:
    """(line, style) of each line of a summary."""
    return [(text.plain[span.start : span.end], str(span.style)) for span in text.spans]


def test_unread_summary_uses_a_colour_per_line() -> None:
    summary = view.render_summary(TWO)

    assert colours(summary) == [
        ("Dec, 10th of 2026 - 09:30am", "yellow"),
        ("Yo [b]", "green"),
        ("b@x.com", "dark_orange"),
    ]


def test_the_folder_is_the_last_line_in_purple_when_unread() -> None:
    message = MessageSummary(
        9,
        WHEN,
        "S",
        "a@x.com",
        True,
        (("application/pdf", 2),),
        (MessageLocation("All Mail"),),
    )

    summary = view.render_summary(message)

    assert summary.plain.splitlines() == [
        "Dec, 10th of 2026 - 09:30am",
        "S",
        "a@x.com",
        "Attachments: 2 application/pdf",
        "On All Mail",
    ]
    assert colours(summary)[-1] == ("On All Mail", "purple")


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

    last = view.render_summary(message).plain.splitlines()[-1]

    assert last == "On INBOX (UID 42), Folders/Receipts (UID 7)"


def test_a_message_that_could_not_be_found_says_so() -> None:
    message = MessageSummary(9, WHEN, "S", "a@x.com", True, locations=())

    assert view.render_summary(message).plain.splitlines()[-1] == "On (not found)"


def test_no_locations_known_means_no_line() -> None:
    message = MessageSummary(9, WHEN, "S", "a@x.com", True)

    assert len(view.render_summary(message).plain.splitlines()) == 3


def test_the_folder_of_a_read_message_is_gray_like_the_rest() -> None:
    message = MessageSummary(
        9, WHEN, "S", "a@x.com", False, locations=(MessageLocation("Work"),)
    )

    summary = view.render_summary(message)

    assert {style for _, style in colours(summary)} == {"bright_black"}
    assert summary.plain.splitlines()[-1] == "On Work"


def test_a_folder_with_markup_is_shown_literally() -> None:
    message = MessageSummary(
        9, WHEN, "S", "a@x.com", True, locations=(MessageLocation("[bold]X[/]"),)
    )

    assert view.render_summary(message).plain.splitlines()[-1] == "On [bold]X[/]"


def test_read_summary_is_all_gray() -> None:
    summary = view.render_summary(ONE)

    assert {style for _, style in colours(summary)} == {"bright_black"}


def test_attachments_are_a_fourth_gray_line() -> None:
    message = MessageSummary(9, WHEN, "S", "a@x.com", True, (("application/pdf", 2),))

    summary = view.render_summary(message)

    assert summary.plain.splitlines()[-1] == "Attachments: 2 application/pdf"
    assert colours(summary)[-1][1] == "bright_black"


def test_uid_is_white_when_unread_and_gray_when_read() -> None:
    table = view.render_messages((ONE, TWO))

    styles = [str(cast(Text, cell).style) for cell in table.columns[0].cells]
    assert styles == ["bright_black", "bright_white"]


def test_header_is_cyan() -> None:
    assert str(view.render_messages(()).header_style) == "bold cyan"


def test_listing_announcement_colours_folder_and_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)

    view.show_listing("INBOX", "unread")

    assert buffer.getvalue() == (
        "Listing emails on \x1b[35mINBOX\x1b[0m with status \x1b[35munread\x1b[0m"
        + "...\n\n"
    )


def listing_text(
    monkeypatch: pytest.MonkeyPatch,
    folder: str,
    status: str,
    limit: int | None = None,
    after: date | None = None,
    before: date | None = None,
) -> str:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)

    view.show_listing(folder, status, limit, after, before)

    return buffer.getvalue()


def test_listing_announcement_with_a_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    shown = listing_text(monkeypatch, "INBOX", "unread", 20)

    assert shown == (
        "Listing up to \x1b[35m20\x1b[0m emails on \x1b[35mINBOX\x1b[0m"
        + " with status \x1b[35munread\x1b[0m...\n\n"
    )


def test_listing_announcement_with_a_date_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown = listing_text(
        monkeypatch, "INBOX", "all", None, date(2026, 12, 1), date(2026, 12, 10)
    )

    assert shown == (
        "Listing emails on \x1b[35mINBOX\x1b[0m with status \x1b[35mall\x1b[0m"
        + ", received from \x1b[35m2026-12-01\x1b[0m"
        + " before \x1b[35m2026-12-10\x1b[0m...\n\n"
    )


def test_listing_announcement_with_only_one_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    only_after = listing_text(monkeypatch, "A", "all", None, date(2026, 12, 1), None)
    only_before = listing_text(monkeypatch, "A", "all", None, None, date(2026, 12, 1))

    assert ", received from \x1b[35m2026-12-01\x1b[0m..." in only_after
    assert "before" not in only_after
    assert ", received before \x1b[35m2026-12-01\x1b[0m..." in only_before
    assert "from" not in only_before


def searching_text(
    monkeypatch: pytest.MonkeyPatch,
    folder: str,
    term: str,
    limit: int | None = None,
    after: date | None = None,
    before: date | None = None,
) -> str:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)

    view.show_searching(folder, term, limit, after, before)

    return buffer.getvalue()


def test_searching_announcement_colours_the_folder_and_the_term(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown = searching_text(monkeypatch, "All Mail", "from:andre")

    assert shown == (
        "Searching emails on \x1b[35mAll Mail\x1b[0m"
        + ' for "\x1b[35mfrom:andre\x1b[0m"...\n\n'
    )


def test_searching_announcement_with_a_limit_and_a_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown = searching_text(
        monkeypatch, "INBOX", "x", 20, date(2026, 12, 1), date(2026, 12, 10)
    )

    assert shown == (
        "Searching up to \x1b[35m20\x1b[0m emails on \x1b[35mINBOX\x1b[0m"
        + ' for "\x1b[35mx\x1b[0m", received from \x1b[35m2026-12-01\x1b[0m'
        + " before \x1b[35m2026-12-10\x1b[0m...\n\n"
    )


def test_a_term_with_markup_is_shown_literally(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_searching("All Mail", "subject:[bold]x[/]")

    assert capsys.readouterr().out == (
        'Searching emails on All Mail for "subject:[bold]x[/]"...\n\n'
    )


def test_searching_without_a_terminal_is_silent_and_progress_is_a_no_op(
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
        self.events.append(f"start {message} {spinner}")
        yield StubStatus(self.events)
        self.events.append("stop")


def test_searching_on_a_terminal_shows_a_spinner_with_the_progress(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StubConsole()
    monkeypatch.setattr(view, "out", stub)

    with view.searching() as progress:
        progress(20, 413)

    assert stub.events == [
        "start Searching... dots",
        "update Searching... 20 of 413 messages",
        "stop",
    ]


def moved_console(monkeypatch: pytest.MonkeyPatch) -> StringIO:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)
    return buffer


def test_moved_one_message_colours_the_uid_and_both_folders(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = moved_console(monkeypatch)

    view.show_moved(MoveResult("INBOX", "Work", (7,)))

    assert buffer.getvalue() == (
        "Moved message \x1b[36m7\x1b[0m from \x1b[35mINBOX\x1b[0m"
        + " to \x1b[35mWork\x1b[0m.\n"
    )


def test_moved_several_messages_colours_every_uid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = moved_console(monkeypatch)

    view.show_moved(MoveResult("INBOX", "Work/Clients", (7, 8)))

    assert buffer.getvalue() == (
        "Moved 2 messages (\x1b[36m7\x1b[0m, \x1b[36m8\x1b[0m) from "
        + "\x1b[35mINBOX\x1b[0m to \x1b[35mWork/Clients\x1b[0m.\n"
    )


def test_deletion_plan_is_laid_out_like_a_search(
    capsys: pytest.CaptureFixture[str],
) -> None:
    view.show_deletion_plan(MessageDeletionPlan("INBOX", (ONE, TWO), "Trash"))

    shown = capsys.readouterr().out
    search = view.render_messages((ONE, TWO))
    buffer = StringIO()
    Console(file=buffer, width=80, highlight=False).print(search)
    assert shown == buffer.getvalue() + "\n"  # then a blank line before the prompt


def test_deleting_announcement_has_a_purple_folder_and_a_blank_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = StringIO()
    console = Console(
        file=buffer, force_terminal=True, color_system="standard", highlight=False
    )
    monkeypatch.setattr(view, "out", console)

    view.show_deleting("Work")

    assert buffer.getvalue() == "Deleting emails from \x1b[35mWork\x1b[0m...\n\n"
