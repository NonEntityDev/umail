"""``umail email list``: list the messages of a folder."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.services.messages import Status
from umail.views import messages as view


@handled
def list_emails(
    ctx: typer.Context,
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder to search.")
    ] = "INBOX",
    status: Annotated[
        Status,
        typer.Option("--status", "-s", help="Which messages to list."),
    ] = Status.UNREAD,
    sender: Annotated[
        str | None,
        typer.Option(
            "--from",
            metavar="TEXT",
            help="Only messages from this address or part of it, e.g. claro.com.br "
            + "(ignores case).",
            show_default="any sender",
        ),
    ] = None,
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
    shown_sender = " ".join(sender.split()) if sender is not None else None
    view.show_listing(folder, status.value, shown_sender)
    view.show_messages(services.messages.search(folder, status, limit, sender))


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("list")(list_emails)
