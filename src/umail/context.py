"""State shared with the commands."""

from dataclasses import dataclass
from pathlib import Path

from umail.services import container


@dataclass(frozen=True)
class AppContext:
    """State shared with the commands through ``ctx.obj``."""

    config_path: Path
    mailbox: str | None = None  # None: the first one in the file

    def services(self) -> container.Services:
        """Build the services for this command."""
        return container.build_services(self.config_path, self.mailbox)
