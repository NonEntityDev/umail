"""Translation of lower-layer exceptions into domain errors."""

import contextlib
import imaplib
from collections.abc import Generator

from umail.compose.draft import DraftError
from umail.config import ConfigError
from umail.errors import (
    AlreadyExists,
    ConfigurationError,
    InvalidInput,
    MailboxError,
    NotFound,
    Refused,
    SendFailed,
    ServerError,
)
from umail.imap.client import (
    AlreadyExistsError,
    ImapError,
    InvalidNameError,
    NotFoundError,
    RefusedError,
)
from umail.search.query import QueryError
from umail.smtp.client import SendError


def translate(error: Exception) -> MailboxError:
    """Map a lower-layer exception to the matching domain error (same message)."""
    message = str(error)
    if isinstance(error, NotFoundError):
        return NotFound(message)
    if isinstance(error, AlreadyExistsError):
        return AlreadyExists(message)
    if isinstance(error, RefusedError):
        return Refused(message)
    if isinstance(error, InvalidNameError | DraftError | QueryError):
        return InvalidInput(message)
    if isinstance(error, ImapError):
        return ServerError(message)
    if isinstance(error, SendError):
        return SendFailed(message)
    if isinstance(error, ConfigError):
        return ConfigurationError(message)
    raise error


@contextlib.contextmanager
def translated() -> Generator[None]:
    """Re-raise lower-layer exceptions as domain errors."""
    try:
        yield
    except MailboxError:
        raise
    except (ImapError, SendError, ConfigError, DraftError, QueryError) as e:
        raise translate(e) from e
    except (imaplib.IMAP4.error, OSError) as e:  # in the middle of a command
        raise ServerError(f"Connection to the mail server failed: {e}") from e
