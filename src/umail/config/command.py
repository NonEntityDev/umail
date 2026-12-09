"""``umail config``: commands that manage the configuration file."""

import typer

from umail.config.init_config import command as init_config

app = typer.Typer(help="Manage the configuration file.", no_args_is_help=True)

init_config.register(app)


def register(parent: typer.Typer) -> None:
    """Attach the ``config`` group to ``parent``."""
    parent.add_typer(app, name="config")
