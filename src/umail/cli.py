"""Command line interface for umail."""

import logging
from pathlib import Path
from typing import Annotated

import typer

from umail import __version__
from umail.attachment import command as attachment
from umail.config import DEFAULT_CONFIG_PATH
from umail.config import command as config
from umail.context import AppContext
from umail.email import command as email
from umail.folder import command as folder
from umail.infra.console import out

logger = logging.getLogger(__name__)

app = typer.Typer(help="Read, reply and forward emails from IMAP accounts.")


@app.callback()
def main(
    ctx: typer.Context,
    config_path: Annotated[
        Path,
        typer.Option(
            "--config",
            "-c",
            help="Path to the YAML configuration file.",
            show_default=str(DEFAULT_CONFIG_PATH),
        ),
    ] = DEFAULT_CONFIG_PATH,
    mailbox: Annotated[
        str | None,
        typer.Option(
            "--mailbox",
            "-m",
            help="Mailbox of the configuration file to use.",
            show_default="the first one",
        ),
    ] = None,
) -> None:
    """Read, reply and forward emails from IMAP accounts."""
    logger.debug("Using configuration file %s", config_path)
    ctx.obj = AppContext(config_path=config_path, mailbox=mailbox)


@app.command()
def version() -> None:
    """Show the installed version of umail."""
    out.print(f"umail {__version__}", markup=False)


attachment.register(app)
config.register(app)
email.register(app)
folder.register(app)
