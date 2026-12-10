"""``umail email unsubscribe``: show a message's unsubscribe link."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.errors import InvalidInput
from umail.render.unsubscribe import find_unsubscribe
from umail.views import unsubscribe as view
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
    raw = services.messages.fetch(folder, uid).data
    try:
        found = find_unsubscribe(raw, uid=uid)
    except Exception as e:  # untrusted input must never crash the command
        raise InvalidInput(f"Could not read message {uid} ({e})") from e
    view.show_unsubscribe(found)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("unsubscribe")(unsubscribe)
