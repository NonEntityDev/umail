"""``umail email``: commands that work with email messages."""

import typer

from umail.email.search import command as search

app = typer.Typer(help="Work with email messages.", no_args_is_help=True)

search.register(app)


def register(parent: typer.Typer) -> None:
    """Attach the ``email`` group to ``parent``."""
    parent.add_typer(app, name="email")
