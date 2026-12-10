"""``umail config init``: create a configuration file."""

from pathlib import Path
from typing import Annotated, cast

import typer
from rich.markup import escape

from umail.boundary import handled
from umail.config import DEFAULT_CONFIG_PATH, ConfigError, write_default_config
from umail.context import AppContext
from umail.errors import ConfigurationError
from umail.infra.console import out


@handled
def init_config(
    ctx: typer.Context,
    path: Annotated[
        Path | None,
        typer.Argument(
            help="Where to create the file.",
            show_default=f"--config, or {DEFAULT_CONFIG_PATH}",
        ),
    ] = None,
    force: Annotated[
        bool, typer.Option("--force", help="Overwrite an existing file.")
    ] = False,
) -> None:
    """Create a configuration file with all the expected attributes."""
    app_ctx = cast(AppContext, ctx.obj)
    try:
        written = write_default_config(path or app_ctx.config_path, force=force)
    except ConfigError as e:
        raise ConfigurationError(str(e)) from e
    out.print(
        f"[green]Created[/] {escape(str(written))}."
        + " Edit it to set your servers and password commands.",
        soft_wrap=True,
    )


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("init")(init_config)
