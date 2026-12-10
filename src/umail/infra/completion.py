"""Tab completion of file paths at a prompt."""

import contextlib
import os
from collections.abc import Generator
from pathlib import Path


def path_matches(typed: str) -> list[str]:
    """The paths that start with ``typed``, written the way it was typed.

    A directory ends with ``/``. Hidden files are offered only once a ``.`` is
    typed.
    """
    if typed == "~":
        return ["~/"]
    head, start = os.path.split(typed)
    directory = Path(head or ".").expanduser()
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return []
    return [
        os.path.join(head, name) + ("/" if (directory / name).is_dir() else "")
        for name in names
        if name.startswith(start) and (start.startswith(".") or name[0] != ".")
    ]


def _complete(typed: str, state: int) -> str | None:
    matches = path_matches(typed)
    return matches[state] if state < len(matches) else None


@contextlib.contextmanager
def completing_paths() -> Generator[None]:
    """Complete file paths with Tab while the block reads input."""
    # imported here: loading it changes how every later input() behaves
    import readline

    completer = readline.get_completer()
    delimiters = readline.get_completer_delims()
    readline.set_completer(_complete)
    readline.set_completer_delims("")  # the whole line is the path, spaces and all
    readline.parse_and_bind(
        "bind ^I rl_complete" if readline.backend == "editline" else "tab: complete"
    )
    try:
        yield
    finally:
        readline.set_completer(completer)
        readline.set_completer_delims(delimiters)
