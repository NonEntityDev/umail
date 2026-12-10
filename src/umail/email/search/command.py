"""``umail email search``: list messages received since a date."""

from datetime import date, datetime, timedelta
from typing import Annotated, cast

import typer
from rich.text import Text

from umail.context import AppContext
from umail.imap import messages
from umail.infra.console import out

DATE_FORMAT = "%Y-%m-%d"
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
    return Text.assemble(
        ("---\n", SEPARATOR_STYLE),
        (
            f"UID: {message.uid}\n"
            + f"From: {message.sender}\n"
            + f"Subject: {message.subject}\n"
            + f"Received: {received}",
            row_style(message),
        ),
    )


def search(
    ctx: typer.Context,
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder to search.")
    ] = "INBOX",
    after: Annotated[
        datetime | None,
        typer.Option(
            "--after",
            "-a",
            formats=[DATE_FORMAT],
            help="Only messages received on or after this date (YYYY-MM-DD).",
            show_default="yesterday",
        ),
    ] = None,
    unread: Annotated[
        bool, typer.Option("--unread", "-u", help="Only unread messages.")
    ] = False,
) -> None:
    """List messages in a folder received on or after a date.

    Unread messages are shown in green and read messages in gray.
    """
    since: date = after.date() if after else date.today() - timedelta(days=1)

    with cast(AppContext, ctx.obj).imap_session() as conn:
        found = messages.search_messages(conn, folder, since, unread_only=unread)

    if not found:
        out.print("No messages found.")
        return

    for message in found:
        out.print(format_message(message), soft_wrap=True)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("search")(search)
