"""``umail email unsubscribe``: show a message's unsubscribe link."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.email.unsubscribe_flow import show_unsubscribe_link
from umail.views.mailbox import show_mailbox


@handled
def unsubscribe(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email list`)."),
    ],
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the message.")
    ] = "INBOX",
) -> None:
    """Show the unsubscribe link of a message.

    The List-Unsubscribe header is looked at first, then the body. Nothing is
    opened or sent, and the message stays unread.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    show_unsubscribe_link(services, folder, uid)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("unsubscribe")(unsubscribe)
