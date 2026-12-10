"""``umail email list``: list the messages of a folder."""

from datetime import datetime
from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.errors import InvalidInput
from umail.services.messages import SortField, SortOrder, Status
from umail.views import messages as view

DATE_FORMAT = "%Y-%m-%d"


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
    after: Annotated[
        datetime | None,
        typer.Option(
            "--after",
            formats=[DATE_FORMAT],
            metavar="YYYY-MM-DD",
            help="Only messages received on this day or later.",
            show_default="no start",
        ),
    ] = None,
    before: Annotated[
        datetime | None,
        typer.Option(
            "--before",
            formats=[DATE_FORMAT],
            metavar="YYYY-MM-DD",
            help="Only messages received before this day (the day itself is out).",
            show_default="no end",
        ),
    ] = None,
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
    start = after.date() if after is not None else None
    end = before.date() if before is not None else None
    if start is not None and end is not None and start >= end:
        raise InvalidInput(
            f"Empty date range: {start.isoformat()} is not before {end.isoformat()}"
        )
    view.show_listing(folder, status.value, limit, start, end)
    view.show_messages(
        services.messages.list(folder, status, limit, sort_by, order, start, end)
    )


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("list")(list_emails)
