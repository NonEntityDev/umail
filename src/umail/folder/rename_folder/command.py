"""``umail folder rename``: rename a folder, or move it to another parent."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.views import folders as view
from umail.views.mailbox import show_mailbox


@handled
def rename_folder(
    ctx: typer.Context,
    source: Annotated[
        str, typer.Argument(help="Folder to rename; use / between levels.")
    ],
    target: Annotated[
        str,
        typer.Argument(
            help="The new full path, e.g. Archive/Clients to move Work/Clients there."
        ),
    ],
) -> None:
    """Rename a folder or move it under another parent, with its subfolders.

    TARGET is the whole new path: changing only the last part renames the folder
    (`Work/Clients` to `Work/Customers`), changing the rest moves it (`Work/Clients`
    to `Archive/Clients`). Missing parents are created. INBOX and special folders
    (Trash, Sent, Drafts, ...) are refused, and so is a TARGET that already exists.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    folders = services.folders
    view.show_renamed(folders.rename(source, target))


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("rename")(rename_folder)
