"""``umail folder``: commands that work with IMAP folders."""

import typer

from umail.folder.list_folders import command as list_folders

app = typer.Typer(help="Work with IMAP folders.", no_args_is_help=True)

list_folders.register(app)


def register(parent: typer.Typer) -> None:
    """Attach the ``folder`` group to ``parent``."""
    parent.add_typer(app, name="folder")
