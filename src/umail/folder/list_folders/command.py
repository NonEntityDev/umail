"""``umail folder list``: list the IMAP folders of the account."""

import contextlib
from typing import cast

import typer
from rich.markup import escape
from rich.table import Table

from umail.config import ConfigError, resolve_password
from umail.context import AppContext, fail
from umail.imap import client
from umail.infra.console import out


def list_folders(ctx: typer.Context) -> None:
    """List the folders of the IMAP account."""
    config = cast(AppContext, ctx.obj).load_config()
    try:
        password = resolve_password(config.imap)
    except ConfigError as e:
        fail(str(e))

    try:
        conn = client.connect(config.imap, password)
        try:
            folders = client.list_folders(conn)
        finally:
            with contextlib.suppress(Exception):
                _ = conn.logout()
    except client.ImapError as e:
        fail(str(e))

    if not folders:
        out.print("No folders found.")
        return

    table = Table("Folder", "Flags", header_style="bold")
    for folder in folders:
        table.add_row(
            escape(folder.name),
            escape(" ".join(folder.flags)),
        )
    out.print(table)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("list")(list_folders)
