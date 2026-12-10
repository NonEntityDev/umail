"""``umail attachment list``: show the attachments of a message."""

from typing import Annotated, cast

import typer
from rich.table import Table
from rich.text import Text

from umail.context import AppContext
from umail.imap import messages
from umail.infra.console import out
from umail.render import markdown


def list_attachments(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email search`)."),
    ],
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the message.")
    ] = "INBOX",
) -> None:
    """List the name, size and type of the attachments of a message.

    The message is read without marking it as read. Sizes are those of the
    decoded files, so they need the whole message to be downloaded.
    """
    with cast(AppContext, ctx.obj).imap_session() as conn:
        raw = messages.fetch_raw_message(conn, folder, uid)

    attachments = markdown.list_attachments(raw)
    if not attachments:
        out.print(f"Message {uid} has no attachments.")
        return

    table = Table(box=None, pad_edge=False, header_style="bold")
    table.add_column("#", justify="right", style="dim")
    table.add_column("Name")
    table.add_column("Size", justify="right")
    table.add_column("Type")
    for number, attachment in enumerate(attachments, start=1):
        size = "-" if attachment.size is None else markdown.format_size(attachment.size)
        table.add_row(
            str(number),
            Text(attachment.name),
            size,
            Text(attachment.mime_type, style="dim"),
        )
    out.print(table)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("list")(list_attachments)
