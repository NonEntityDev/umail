"""``umail email delete``: move a message to Trash, or delete it for good."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.prompts import confirm
from umail.views import messages as view
from umail.views.mailbox import show_mailbox


@handled
def delete(
    ctx: typer.Context,
    uids: Annotated[
        list[int],
        typer.Argument(min=1, help="UIDs of the messages (see `umail email list`)."),
    ],
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the messages.")
    ] = "INBOX",
    hard: Annotated[
        bool,
        typer.Option("--hard", help="Delete permanently instead of moving to Trash."),
    ] = False,
    force: Annotated[
        bool, typer.Option("--force", help="Do not ask for confirmation.")
    ] = False,
) -> None:
    """Move messages to Trash (or delete them with --hard), after confirming.

    Every message is shown first and you are asked once to confirm, unless
    --force is given. If any UID does not exist, nothing is changed.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    service = services.messages
    view.show_deleting(folder)
    plan = service.plan_deletion(folder, uids, hard=hard)

    view.show_deletion_plan(plan)
    if not force and not confirm(view.deletion_question(plan)):
        view.show_aborted()
        raise typer.Exit(code=1)

    service.delete(plan)
    view.show_deleted(plan)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("delete")(delete)
