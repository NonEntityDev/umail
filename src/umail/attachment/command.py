"""``umail attachment``: commands that work with message attachments."""

import typer

from umail.attachment.list_attachments import command as list_attachments

app = typer.Typer(help="Work with message attachments.", no_args_is_help=True)

list_attachments.register(app)


def register(parent: typer.Typer) -> None:
    """Attach the ``attachment`` group to ``parent``."""
    parent.add_typer(app, name="attachment")
