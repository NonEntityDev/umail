"""``umail email search``: list the messages of a folder."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.services.messages import Status
from umail.views import messages as view


@handled
def search(
    ctx: typer.Context,
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder to search.")
    ] = "INBOX",
    status: Annotated[
        Status,
        typer.Option("--status", "-s", help="Which messages to list."),
    ] = Status.UNREAD,
    limit: Annotated[
        int | None,
        typer.Option(
            "--limit",
            "-n",
            min=1,
            help="Show at most this many messages (the newest ones).",
            show_default="no limit",
        ),
    ] = None,
) -> None:
    """List the messages of a folder, newest first.

    Unread messages are shown in green and read messages in gray.
    """
    services = cast(AppContext, ctx.obj).services()
    view.show_listing(folder, status.value)
    view.show_messages(services.messages.search(folder, status, limit))


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("search")(search)
