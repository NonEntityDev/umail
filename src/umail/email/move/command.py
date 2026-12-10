"""``umail email move``: move messages to another folder."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.views import messages as view
from umail.views.mailbox import show_mailbox


@handled
def move(
    ctx: typer.Context,
    uids: Annotated[
        list[int],
        typer.Argument(min=1, help="UIDs of the messages (see `umail email list`)."),
    ],
    destination: Annotated[
        str,
        typer.Argument(
            help="Folder to move to, with / between levels, e.g. Folders/Receipts."
        ),
    ],
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the messages.")
    ] = "INBOX",
) -> None:
    """Move one or more messages to another (existing) folder.

    Write UIDs first and the destination last: `umail email move 12 13 Work`.
    Nothing is changed if the destination does not exist (create it with
    `umail folder create`) or if any UID does not exist. The messages get new
    UIDs in the destination.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    service = services.messages
    view.show_moved(service.move(folder, uids, destination))


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("move")(move)
