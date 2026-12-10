"""Saying which mailbox a command is working on."""

from rich.text import Text

from umail.infra.console import err, out

NAME_STYLE = "purple"


def show_mailbox(name: str, *, to_stderr: bool = False) -> None:
    """Announce the mailbox; ``to_stderr`` keeps stdout for output to be piped."""
    console = err if to_stderr else out
    console.print(Text.assemble("Using mailbox ", (name, NAME_STYLE), "."))
