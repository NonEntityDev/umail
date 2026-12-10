"""``umail folder create``: create an IMAP folder, with its missing parents."""

from typing import Annotated, cast

import typer

from umail.context import AppContext, fail
from umail.imap import client
from umail.infra.console import out


def create_folder(
    ctx: typer.Context,
    path: Annotated[
        str,
        typer.Argument(
            help="Folder to create; use / between levels, e.g. Work/Clients/Acme."
        ),
    ],
) -> None:
    """Create a folder, and any missing parent folders, and subscribe to it.

    Always write the path with /, whatever separator the server uses. Names with
    accents and spaces are fine. Nothing is created if the folder already exists.
    """
    with cast(AppContext, ctx.obj).imap_session() as conn:
        try:
            created = client.create_folder(conn, path)
        except client.ImapError as e:
            fail(str(e))

    for name in created:
        out.print(f"Created folder {name}", soft_wrap=True, markup=False)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("create")(create_folder)
