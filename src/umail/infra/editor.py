"""Showing data in the user's editor."""

import logging
import os
import shlex
import shutil
import signal
import subprocess  # nosec B404
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import FrameType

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


type _Handler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None

_TERMINATING_SIGNALS = ("SIGHUP", "SIGTERM")


def _exit_on_signal(signum: int, _frame: FrameType | None) -> None:
    """Turn a termination signal into a normal exit, so ``finally`` blocks run."""
    raise SystemExit(128 + signum)


def _catch_termination() -> dict[int, _Handler]:
    """Install handlers for SIGHUP and SIGTERM; return the previous ones."""
    previous: dict[int, _Handler] = {}
    for name in _TERMINATING_SIGNALS:
        number = signal.Signals.__members__.get(name)  # no SIGHUP on Windows
        if number is None:
            continue
        try:
            previous[number] = signal.signal(number, _exit_on_signal)
        except ValueError:  # not the main thread: signals cannot be handled here
            break
    return previous


def _restore(previous: dict[int, _Handler]) -> None:
    for number, handler in previous.items():
        _ = signal.signal(number, handler if handler is not None else signal.SIG_DFL)


def open_in_editor(data: bytes, filename: str) -> None:
    """Write ``data`` to a private temporary file and open it in the editor.

    Waits until the editor exits. The file is created in a new directory only
    the current user can access, is read-only, and is removed again when the
    editor closes, after an error, on Ctrl-C and when the process receives
    SIGHUP (terminal closed) or SIGTERM, in which case the editor is stopped
    too and the process exits with status 128 + the signal number. Only
    SIGKILL, which cannot be caught, leaves the file behind.
    """
    _ = _run_editor(data, filename, mode=0o400, read_back=False)


def edit_in_editor(initial: bytes, filename: str) -> bytes:
    """Like :func:`open_in_editor`, but the file is writable and is read back.

    Returns the content of the file after the editor exits successfully. The
    same private directory, cleanup and error rules apply.
    """
    return _run_editor(initial, filename, mode=0o600, read_back=True)


def _run_editor(data: bytes, filename: str, *, mode: int, read_back: bool) -> bytes:
    argv = editor_command()
    previous_handlers = _catch_termination()
    directory: Path | None = None
    try:
        directory = Path(tempfile.mkdtemp(prefix="umail-"))  # mode 0700
        path = directory / Path(filename).name
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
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
        return path.read_bytes() if read_back else b""
    finally:
        if directory is not None:
            shutil.rmtree(directory, ignore_errors=True)
        _restore(previous_handlers)
