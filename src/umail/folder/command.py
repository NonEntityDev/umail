"""``umail folder``: commands that work with IMAP folders."""

import typer

from umail.folder.create_folder import command as create_folder
from umail.folder.delete_folder import command as delete_folder
from umail.folder.list_folders import command as list_folders
from umail.folder.rename_folder import command as rename_folder

app = typer.Typer(help="Work with IMAP folders.", no_args_is_help=True)

list_folders.register(app)
create_folder.register(app)
delete_folder.register(app)
rename_folder.register(app)


def register(parent: typer.Typer) -> None:
    """Attach the ``folder`` group to ``parent``."""
    parent.add_typer(app, name="folder")
