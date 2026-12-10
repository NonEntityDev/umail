"""How messages and what happens to them are shown."""

from collections.abc import Sequence
from datetime import datetime

from rich import box
from rich.table import Table
from rich.text import Text

from umail.infra.console import err, out
from umail.models import MessageDeletionPlan, MessageSummary, MoveResult

DISPLAY_DATE_FORMAT = "%Y-%m-%d %H:%M"

UNREAD_STYLE = "green"
READ_STYLE = "bright_black"
SEPARATOR_STYLE = "bright_black"


def row_style(message: MessageSummary) -> str:
    """Field style: green for unread messages, gray for read ones."""
    return UNREAD_STYLE if message.unread else READ_STYLE


def format_message(message: MessageSummary) -> Text:
    """Render one message as a ``---``-separated block.

    The separator is always gray; the fields follow the unread/read colour.
    """
    received = message.received.strftime(DISPLAY_DATE_FORMAT)
    attachments = (
        "\nAttachments: "
        + ", ".join(f"{count} {mime}" for mime, count in message.attachments)
        if message.attachments
        else ""
    )
    return Text.assemble(
        ("---\n", SEPARATOR_STYLE),
        (
            f"UID: {message.uid}\n"
            + f"From: {message.sender}\n"
            + f"Subject: {message.subject}\n"
            + f"Received: {received}"
            + attachments,
            row_style(message),
        ),
    )


UID_STYLE = "bright_white"
DATE_STYLE = "yellow"
SUBJECT_STYLE = "green"
SENDER_STYLE = "dark_orange"
READ_ROW_STYLE = "bright_black"
HIGHLIGHT_STYLE = "purple"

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
    """Date, subject and sender, one per line (plus attachments when there are)."""
    lines = [
        (format_received(message.received), DATE_STYLE),
        (message.subject, SUBJECT_STYLE),
        (message.sender, SENDER_STYLE),
    ]
    if message.attachments:
        listed = ", ".join(f"{count} {mime}" for mime, count in message.attachments)
        lines.append((f"Attachments: {listed}", READ_ROW_STYLE))
    text = Text()
    for number, (line, style) in enumerate(lines):
        if number:
            text.append("\n")
        text.append(line, style=style if message.unread else READ_ROW_STYLE)
    return text


def render_messages(messages: Sequence[MessageSummary]) -> Table:
    """A table: the UID, then a summary of each message."""
    table = Table(
        "UID",
        "Message",
        box=box.SIMPLE_HEAD,
        show_edge=False,
        pad_edge=False,
        header_style="bold cyan",
        leading=1,
    )
    for message in messages:
        uid_style = UID_STYLE if message.unread else READ_ROW_STYLE
        table.add_row(Text(str(message.uid), style=uid_style), render_summary(message))
    return table


def show_listing(folder: str, status: str, sender: str | None = None) -> None:
    """Announce what is about to be listed, with the filters in effect."""
    text = Text.assemble(
        "Listing emails on ",
        (folder, HIGHLIGHT_STYLE),
        " with status ",
        (status, HIGHLIGHT_STYLE),
    )
    if sender is not None:
        text.append(" from ")
        text.append(sender, style=HIGHLIGHT_STYLE)
    text.append("...")
    out.print(text, soft_wrap=True)
    out.print()


def show_messages(messages: Sequence[MessageSummary]) -> None:
    if not messages:
        out.print("No messages found.")
        return
    out.print(render_messages(messages))


def show_deletion_plan(plan: MessageDeletionPlan) -> None:
    for message in plan.messages:
        out.print(format_message(message), soft_wrap=True)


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


def show_moved(result: MoveResult) -> None:
    out.print(
        f"Moved {_what(result.uids)} from {result.folder} to {result.destination}.",
        soft_wrap=True,
        markup=False,
    )


def show_aborted() -> None:
    err.print("Aborted. Nothing was changed.")


def show_marked_read(uid: int) -> None:
    out.print(f"Marked message {uid} as read.")


def show_kept_unread(uid: int) -> None:
    out.print(f"Message {uid} was not marked as read.")
