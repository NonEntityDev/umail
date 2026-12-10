"""``umail email list``: list the messages of a folder."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.services.messages import SortField, SortOrder, Status
from umail.views import messages as view


@handled
def list_emails(
    ctx: typer.Context,
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder to list.")
    ] = "INBOX",
    status: Annotated[
        Status,
        typer.Option("--status", "-s", help="Which messages to list."),
    ] = Status.UNREAD,
    sort_by: Annotated[
        SortField,
        typer.Option(
            "--sort-by",
            "--sort_by",
            case_sensitive=False,
            help="Field to sort by.",
        ),
    ] = SortField.DATE,
    order: Annotated[
        SortOrder,
        typer.Option(
            "--order",
            case_sensitive=False,
            help="asc: oldest, A-Z first. desc: newest, Z-A first.",
        ),
    ] = SortOrder.DESC,
    limit: Annotated[
        int | None,
        typer.Option(
            "--limit",
            "-n",
            min=1,
            help="Show at most this many messages (the first ones in the sort order).",
            show_default="no limit",
        ),
    ] = None,
) -> None:
    """List the messages of a folder, newest first unless sorted otherwise.

    Unread messages are shown in green and read messages in gray.
    """
    services = cast(AppContext, ctx.obj).services()
    view.show_listing(folder, status.value)
    view.show_messages(services.messages.list(folder, status, limit, sort_by, order))


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("list")(list_emails)
