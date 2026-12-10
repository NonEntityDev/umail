"""Keeping a message that could not be sent."""

import os
from datetime import datetime
from pathlib import Path


def save_draft(text: str) -> Path:
    """Keep the message after a failed send, readable only by the user."""
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    directory = cache / "umail"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = directory / f"draft-{stamp}.md"
    counter = 1
    while path.exists():
        counter += 1
        path = directory / f"draft-{stamp}-{counter}.md"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        _ = f.write(text)
    return path
