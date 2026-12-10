"""``umail folder delete``: delete a folder and the messages in it."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.errors import PartialFailure
from umail.prompts import confirm
from umail.views import folders as view
from umail.views.mailbox import show_mailbox


@handled
def delete_folder(
    ctx: typer.Context,
    path: Annotated[
        str, typer.Argument(help="Folder to delete; use / between levels.")
    ],
    recursive: Annotated[
        bool,
        typer.Option("--recursive", help="Also delete the subfolders of the folder."),
    ] = False,
    force: Annotated[
        bool, typer.Option("--force", help="Do not ask for confirmation.")
    ] = False,
) -> None:
    """Delete a folder, with every message in it, permanently.

    The messages do not go to Trash. Use `umail email move` first to keep any of
    them. INBOX and special folders (Trash, Sent, Drafts, ...) are refused, and
    so is a folder with subfolders unless --recursive is given.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    folders = services.folders
    plan = folders.plan_deletion(path, recursive=recursive)

    view.show_deletion_plan(plan)
    if not force and not confirm(view.deletion_question(plan)):
        view.show_aborted()
        raise typer.Exit(code=1)

    try:
        deleted = folders.delete(plan)
    except PartialFailure as e:
        view.show_deleted([f for f in plan.folders if f.shown in e.done])
        raise
    view.show_deleted(deleted)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("delete")(delete_folder)
