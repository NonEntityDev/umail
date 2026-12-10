"""``umail email search``: list messages received since a date."""

from datetime import date, datetime, timedelta
from typing import Annotated, cast

import typer
from rich.table import Table
from rich.text import Text

from umail.context import AppContext
from umail.imap import messages
from umail.imap.messages import MONTHS
from umail.infra.console import out

DATE_FORMAT = "%Y-%m-%d"


def format_received(received: datetime) -> str:
    """Format a date like ``Dec 5`` (English month, day without padding)."""
    return f"{MONTHS[received.month - 1]} {received.day}"


UNREAD_STYLE = "green"
READ_STYLE = "bright_black"


def row_style(message: messages.Message) -> str:
    """Whole-line style: green for unread messages, gray for read ones."""
    return UNREAD_STYLE if message.unread else READ_STYLE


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

    table = Table(
        "Received",
        "UID",
        "Subject",
        "From",
        box=None,
        pad_edge=False,
        header_style="bold",
    )
    for message in found:
        table.add_row(
            format_received(message.received),
            Text(str(message.uid)),
            Text(message.subject),
            Text(message.sender),
            style=row_style(message),
        )
    out.print(table)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("search")(search)
