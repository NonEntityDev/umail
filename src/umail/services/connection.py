"""Short-lived IMAP connections for the services."""

import contextlib
import imaplib
from collections.abc import Generator
from typing import final

from umail.imap import client
from umail.services.credentials import Credentials
from umail.services.translate import translated


@final
class Connections:
    """Opens logged-in IMAP connections using the cached credentials."""

    def __init__(self, credentials: Credentials) -> None:
        self.credentials = credentials

    @contextlib.contextmanager
    def open(self) -> Generator[imaplib.IMAP4]:
        """Yield a logged-in connection; always log out; raise domain errors."""
        with translated():
            config = self.credentials.config()
            password = self.credentials.imap_password()
            conn = client.connect(config.imap, password)
            try:
                yield conn
            finally:
                with contextlib.suppress(Exception):
                    _ = conn.logout()
