"""The single place where domain errors become output and an exit code."""

import functools
from collections.abc import Callable

import typer
from rich.markup import escape

from umail.errors import MailboxError
from umail.infra.console import err


def show_error(message: str) -> None:
    """Print the ``Error: ...`` line (on stderr)."""
    err.print(f"[bold red]Error:[/] {escape(message)}", soft_wrap=True)


def handled[**P](func: Callable[P, None]) -> Callable[P, None]:
    """Wrap a command so a :class:`MailboxError` prints ``Error: ...`` and exits 1."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            func(*args, **kwargs)
        except MailboxError as e:
            show_error(str(e))
            raise typer.Exit(code=1) from e

    return wrapper
