"""Showing data in the user's editor."""

import logging
import os
import shlex
import shutil
import subprocess  # nosec B404
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


class EditorError(Exception):
    """The editor could not be found, started, or did not exit cleanly."""


def editor_command() -> list[str]:
    """Return the editor as an argument list: ``$EDITOR``, ``$VISUAL`` or ``vi``.

    The value is split with shell quoting rules (so ``code --wait`` works) but is
    never run through a shell.
    """
    for variable in ("EDITOR", "VISUAL"):
        value = os.environ.get(variable, "").strip()
        if not value:
            continue
        try:
            argv = shlex.split(value)
        except ValueError as e:
            raise EditorError(f"Invalid {variable}: {e}") from e
        if argv:
            return argv
    return ["vi"]


def open_in_editor(data: bytes, filename: str) -> None:
    """Write ``data`` to a private temporary file and open it in the editor.

    Waits until the editor exits. The file is created in a new directory only
    the current user can access, is read-only, and is always removed again.
    """
    argv = editor_command()
    directory = Path(tempfile.mkdtemp(prefix="umail-"))  # mode 0700
    try:
        path = directory / Path(filename).name
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
        with os.fdopen(fd, "wb") as f:
            _ = f.write(data)

        logger.debug("Opening %s with %s", path, argv[0])
        try:
            result = subprocess.run(  # noqa: S603  # nosec B603
                [*argv, str(path)], check=False
            )
        except FileNotFoundError:
            raise EditorError(f"Editor not found: {argv[0]}") from None
        except OSError as e:
            raise EditorError(f"Cannot run {argv[0]}: {e.strerror}") from e
        if result.returncode != 0:
            raise EditorError(f"{argv[0]} exited with status {result.returncode}")
    finally:
        shutil.rmtree(directory, ignore_errors=True)
