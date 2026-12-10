"""``umail email search``: list the messages of a folder."""

from typing import Annotated, cast

import typer
from rich.text import Text

from umail.context import AppContext
from umail.imap import messages
from umail.imap.messages import Status
from umail.infra.console import out

DISPLAY_DATE_FORMAT = "%Y-%m-%d %H:%M"

UNREAD_STYLE = "green"
READ_STYLE = "bright_black"
SEPARATOR_STYLE = "bright_black"


def row_style(message: messages.Message) -> str:
    """Field style: green for unread messages, gray for read ones."""
    return UNREAD_STYLE if message.unread else READ_STYLE


def format_message(message: messages.Message) -> Text:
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


def search(
    ctx: typer.Context,
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder to search.")
    ] = "INBOX",
    status: Annotated[
        Status,
        typer.Option("--status", "-s", help="Which messages to list."),
    ] = Status.UNREAD,
    limit: Annotated[
        int | None,
        typer.Option(
            "--limit",
            "-n",
            min=1,
            help="Show at most this many messages (the newest ones).",
            show_default="no limit",
        ),
    ] = None,
) -> None:
    """List the messages of a folder, newest first.

    Unread messages are shown in green and read messages in gray.
    """
    with cast(AppContext, ctx.obj).imap_session() as conn:
        found = messages.search_messages(conn, folder, status, limit)

    if not found:
        out.print("No messages found.")
        return

    for message in found:
        out.print(format_message(message), soft_wrap=True)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("search")(search)
