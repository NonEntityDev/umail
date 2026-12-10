"""State and helpers shared by the commands."""

import contextlib
import imaplib
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

import typer
from rich.markup import escape

from umail.config import Config, ConfigError, load_config, resolve_password
from umail.imap import client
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

    @contextlib.contextmanager
    def imap_session(self) -> Generator[imaplib.IMAP4]:
        """Yield a logged-in IMAP connection and always log out afterwards.

        Configuration, password command and IMAP failures end the command with
        a clean error message instead of a traceback.
        """
        config = self.load_config()
        try:
            password = resolve_password(config.imap)
        except ConfigError as e:
            fail(str(e))
        try:
            conn = client.connect(config.imap, password)
        except client.ImapError as e:
            fail(str(e))
        try:
            yield conn
        except client.ImapError as e:
            fail(str(e))
        finally:
            with contextlib.suppress(Exception):
                _ = conn.logout()
