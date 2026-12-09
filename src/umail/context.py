"""State and helpers shared by the commands."""

from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

import typer
from rich.markup import escape

from umail.config import Config, ConfigError, load_config
from umail.infra.console import err


def fail(message: str) -> NoReturn:
    """Print an error and exit with code 1."""
    err.print(f"[bold red]Error:[/] {escape(message)}", soft_wrap=True)
    raise typer.Exit(code=1)


@dataclass(frozen=True)
class AppContext:
    """State shared with the commands through ``ctx.obj``."""

    config_path: Path

    def load_config(self) -> Config:
        """Load the configuration, exiting with a clean error if it is bad."""
        try:
            return load_config(self.config_path)
        except ConfigError as e:
            fail(str(e))
