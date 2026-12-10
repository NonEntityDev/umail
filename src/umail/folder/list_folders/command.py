"""``umail folder list``: list the IMAP folders of the account."""

from typing import cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.views import folders as view
from umail.views.mailbox import show_mailbox


@handled
def list_folders(ctx: typer.Context) -> None:
    """List the folders of the IMAP account."""
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    view.show_folders(services.folders.list())


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("list")(list_folders)
