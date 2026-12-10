"""``umail email list``: list the messages of a folder."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.email.options import (
    AfterOption,
    BeforeOption,
    LimitOption,
    OrderOption,
    SortByOption,
    date_range,
)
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
    sort_by: SortByOption = SortField.DATE,
    order: OrderOption = SortOrder.DESC,
    after: AfterOption = None,
    before: BeforeOption = None,
    limit: LimitOption = None,
) -> None:
    """List the messages of a folder, newest first unless sorted otherwise.

    Unread messages are shown in green and read messages in gray.
    """
    services = cast(AppContext, ctx.obj).services()
    start, end = date_range(after, before)
    view.show_listing(folder, status.value, limit, start, end)
    view.show_messages(
        services.messages.list(folder, status, limit, sort_by, order, start, end)
    )


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("list")(list_emails)
