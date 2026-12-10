"""Interactive questions, in one place so tests can answer them."""

from rich.prompt import Confirm

from umail.infra.console import out


def confirm(question: str, *, default: bool = False) -> bool:
    """Ask a yes/no question on stdout; the default is *no*."""
    return Confirm.ask(question, console=out, default=default)
