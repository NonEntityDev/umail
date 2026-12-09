"""Command line interface for umail."""

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, cast

import typer

from umail.config import DEFAULT_CONFIG_PATH, Config, ConfigError, load_config

app = typer.Typer(help="Read, reply and forward emails from IMAP accounts.")


@dataclass(frozen=True)
class AppContext:
    """State shared with the commands through ``ctx.obj``."""

    config: Config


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
) -> None:
    """Read, reply and forward emails from IMAP accounts."""
    try:
        config = load_config(config_path)
    except ConfigError as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=1) from None
    ctx.obj = AppContext(config=config)


@app.command("list")
def list_messages(ctx: typer.Context) -> None:
    """List messages (placeholder)."""
    app_ctx = cast(AppContext, ctx.obj)
    typer.echo(f"Not implemented yet. (imap: {app_ctx.config.imap.host})")
