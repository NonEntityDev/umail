"""How messages and what happens to them are shown."""

import contextlib
from collections.abc import Callable, Generator, Sequence
from datetime import date, datetime

from rich import box
from rich.panel import Panel
from rich.table import Column, Table
from rich.text import Text

from umail.infra.console import err, out
from umail.models import (
    MessageDeletionPlan,
    MessageLocation,
    MessageSummary,
    MoveResult,
)
from umail.views.panel import listing_panel

UID_STYLE = "bright_white"
DATE_STYLE = "yellow"
SUBJECT_STYLE = "green"
SENDER_STYLE = "dark_orange"
READ_ROW_STYLE = "bright_black"
HIGHLIGHT_STYLE = "purple"
MOVED_UID_STYLE = "cyan"

_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def _ordinal(day: int) -> str:
    if 11 <= day % 100 <= 13:
        return f"{day}th"
    return f"{day}{({1: 'st', 2: 'nd', 3: 'rd'}).get(day % 10, 'th')}"


def format_received(received: datetime) -> str:
    """``Dec, 5th of 2025 - 09:30am`` (English, whatever the locale)."""
    hour = received.hour % 12 or 12
    meridiem = "am" if received.hour < 12 else "pm"
    return (
        f"{_MONTHS[received.month - 1]}, {_ordinal(received.day)} of {received.year}"
        + f" - {hour:02d}:{received.minute:02d}{meridiem}"
    )


def render_summary(message: MessageSummary) -> Text:
    """One line each for date, subject, sender, attachments (if any) and folders."""
    lines = [
        (format_received(message.received), DATE_STYLE),
        (message.subject, SUBJECT_STYLE),
        (message.sender, SENDER_STYLE),
    ]
    if message.attachments:
        listed = ", ".join(f"{count} {mime}" for mime, count in message.attachments)
        lines.append((f"Attachments: {listed}", READ_ROW_STYLE))
    if message.locations is not None:
        lines.append((_where(message.locations), HIGHLIGHT_STYLE))
    text = Text()
    for number, (line, style) in enumerate(lines):
        if number:
            text.append("\n")
        text.append(line, style=style if message.unread else READ_ROW_STYLE)
    return text


def _where(locations: Sequence[MessageLocation]) -> str:
    """``On INBOX (UID 4), Archive (UID 9)``; the UID only when it is another one."""
    if not locations:
        return "On (not found)"
    places = [
        loc.folder if loc.uid is None else f"{loc.folder} (UID {loc.uid})"
        for loc in locations
    ]
    return "On " + ", ".join(places)


def render_messages(messages: Sequence[MessageSummary]) -> Table:
    """A table: the UID, the flags, then a summary of each message.

    The flag ``U`` marks a message that can be unsubscribed from.
    """
    table = Table(
        "UID",
        Column("Flags", justify="center"),
        "Message",
        box=box.SIMPLE_HEAD,
        show_edge=False,
        pad_edge=False,
        header_style="bold cyan",
        leading=1,
    )
    for message in messages:
        uid_style = UID_STYLE if message.unread else READ_ROW_STYLE
        table.add_row(
            Text(str(message.uid), style=uid_style),
            Text("U" if message.unsubscribable else "", style=uid_style),
            render_summary(message),
        )
    return table


def show_listing(
    folder: str,
    status: str,
    limit: int | None = None,
    after: date | None = None,
    before: date | None = None,
) -> None:
    """Announce what is about to be listed, with the filters in effect."""
    text = _emails_on("Listing", folder, limit)
    text.append(" with status ")
    text.append(status, style=HIGHLIGHT_STYLE)
    _announce(text, after, before)


def show_searching(
    folder: str,
    term: str,
    limit: int | None = None,
    after: date | None = None,
    before: date | None = None,
) -> None:
    """Announce what is about to be searched for, and where."""
    text = _emails_on("Searching", folder, limit)
    text.append(' for "')
    text.append(term, style=HIGHLIGHT_STYLE)
    text.append('"')
    _announce(text, after, before)


def _emails_on(verb: str, folder: str, limit: int | None) -> Text:
    text = Text(f"{verb} ")
    if limit is not None:
        text.append("up to ")
        text.append(str(limit), style=HIGHLIGHT_STYLE)
        text.append(" ")
    text.append("emails on ")
    text.append(folder, style=HIGHLIGHT_STYLE)
    return text


def _announce(text: Text, after: date | None, before: date | None) -> None:
    """Finish an announcement with the date range, print it and a blank line."""
    if after is not None or before is not None:
        text.append(", received")
    if after is not None:
        text.append(" from ")
        text.append(after.isoformat(), style=HIGHLIGHT_STYLE)
    if before is not None:
        text.append(" before ")
        text.append(before.isoformat(), style=HIGHLIGHT_STYLE)
    text.append("...")
    out.print(text, soft_wrap=True)
    out.print()


@contextlib.contextmanager
def searching() -> Generator[Callable[[int, int], None]]:
    """Show a spinner with the progress while searching (on a terminal only).

    Yields the function to call with ``(messages looked at, messages in all)``.
    """
    if not out.is_terminal:
        yield lambda done, total: None
        return
    with out.status("Searching...", spinner="dots") as status:
        yield lambda done, total: status.update(
            f"Searching... {done} of {total} messages"
        )


def show_messages(messages: Sequence[MessageSummary]) -> None:
    if not messages:
        out.print("No messages found.")
        return
    out.print(_panel(messages, "Messages"))


def _panel(messages: Sequence[MessageSummary], title: str) -> Panel:
    """The message table in its box, with how many messages it holds."""
    count = len(messages)
    found = f"{count} message{'' if count == 1 else 's'} found."
    return listing_panel(render_messages(messages), title, found)


def show_uids(messages: Sequence[MessageSummary]) -> None:
    """Only the UIDs, one per line (nothing at all when there are none)."""
    for message in messages:
        out.print(message.uid, markup=False, highlight=False)


def show_deleting(folder: str) -> None:
    """Announce which folder the messages are deleted from."""
    text = Text.assemble("Deleting emails from ", (folder, HIGHLIGHT_STYLE), "...")
    out.print(text, soft_wrap=True)
    out.print()


def show_deletion_plan(plan: MessageDeletionPlan) -> None:
    """The messages about to be deleted, laid out like a search result."""
    out.print(_panel(plan.messages, "Messages to delete"))
    out.print()


def _these(count: int) -> str:
    return f"these {count} messages" if count > 1 else "this message"


def deletion_question(plan: MessageDeletionPlan) -> str:
    these = _these(len(plan.messages))
    if plan.destination is None:
        return f"Permanently delete {these}?"
    return f"Move {these} to {plan.destination}?"


def _what(uids: Sequence[int]) -> str:
    if len(uids) > 1:
        return f"{len(uids)} messages ({', '.join(map(str, uids))})"
    return f"message {uids[0]}"


def show_deleted(plan: MessageDeletionPlan) -> None:
    what = _what(plan.uids)
    if plan.destination is None:
        text = f"Permanently deleted {what} from {plan.folder}."
    else:
        text = f"Moved {what} from {plan.folder} to {plan.destination}."
    out.print(text, soft_wrap=True)


def render_moved(result: MoveResult) -> Text:
    """``Moved message 7 from INBOX to Work.``: UIDs cyan, folders purple."""
    text = Text("Moved ")
    uids = result.uids
    if len(uids) == 1:
        text.append("message ")
        text.append(str(uids[0]), style=MOVED_UID_STYLE)
    else:
        text.append(f"{len(uids)} messages (")
        for number, uid in enumerate(uids):
            if number:
                text.append(", ")
            text.append(str(uid), style=MOVED_UID_STYLE)
        text.append(")")
    text.append(" from ")
    text.append(result.folder, style=HIGHLIGHT_STYLE)
    text.append(" to ")
    text.append(result.destination, style=HIGHLIGHT_STYLE)
    text.append(".")
    return text


def show_moved(result: MoveResult) -> None:
    out.print(render_moved(result), soft_wrap=True)


def show_aborted() -> None:
    err.print("Aborted. Nothing was changed.")


def show_marked_read(uid: int) -> None:
    out.print(f"Marked message {uid} as read.")


def show_kept_unread(uid: int) -> None:
    out.print(f"Message {uid} was not marked as read.")
