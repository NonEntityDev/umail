"""How messages and what happens to them are shown."""

from collections.abc import Sequence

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


def show_messages(messages: Sequence[MessageSummary]) -> None:
    if not messages:
        out.print("No messages found.")
        return
    for message in messages:
        out.print(format_message(message), soft_wrap=True)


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
