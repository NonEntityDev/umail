"""``umail attachment list``: show the attachments of a message."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.views import attachments as view
from umail.views.mailbox import show_mailbox


@handled
def list_attachments(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email list`)."),
    ],
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the message.")
    ] = "INBOX",
) -> None:
    """List the name, size and type of the attachments of a message.

    The message is read without marking it as read. Sizes are those of the
    decoded files, so they need the whole message to be downloaded.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    view.show_attachments(uid, services.attachments.list(folder, uid))


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("list")(list_attachments)
