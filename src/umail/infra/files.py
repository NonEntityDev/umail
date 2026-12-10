"""Writing files the user asked for, safely."""

import os
from pathlib import Path


def write_private(path: Path, data: bytes, *, overwrite: bool) -> None:
    """Write ``data`` to ``path`` with mode 0600, never following a symlink.

    Without ``overwrite`` an existing file is an error. Raises
    ``FileExistsError`` or ``OSError``.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW
    flags |= os.O_TRUNC if overwrite else os.O_EXCL
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as f:
        _ = f.write(data)
