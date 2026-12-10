"""``umail folder create``: create an IMAP folder, with its missing parents."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.views import folders as view
from umail.views.mailbox import show_mailbox


@handled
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
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    view.show_created(services.folders.create(path))


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("create")(create_folder)
