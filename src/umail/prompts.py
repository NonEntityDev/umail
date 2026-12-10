"""Interactive questions, in one place so tests can answer them."""

from rich.prompt import Confirm
from rich.text import Text

from umail.infra.console import out


def confirm(question: str, *, default: bool = False) -> bool:
    """Ask a yes/no question on stdout; the default is *no*."""
    return Confirm.ask(question, console=out, default=default)


def ask(question: str) -> str | None:
    """The line typed after ``question``; ``None`` at end of input or on Ctrl-C."""
    try:
        return out.input(Text(f"{question} ")).strip()
    except EOFError, KeyboardInterrupt:
        out.print()
        return None
