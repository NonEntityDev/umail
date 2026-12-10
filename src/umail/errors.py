"""Domain errors raised by the services.

They carry the user-facing message; one boundary (:mod:`umail.boundary`) turns
them into the ``Error:`` line and the exit code.
"""


class MailboxError(Exception):
    """Base class of every error a service can raise."""


class InvalidInput(MailboxError):
    """An argument or draft is not acceptable."""


class NotFound(MailboxError):
    """A folder, message or attachment does not exist."""


class AlreadyExists(MailboxError):
    """The thing to create already exists."""


class Refused(MailboxError):
    """A rule forbids the action (e.g. deleting INBOX)."""


class ConfigurationError(MailboxError):
    """The configuration or a password command is unusable."""


class ServerError(MailboxError):
    """The mail server failed or refused a request."""


class SendFailed(MailboxError):
    """A message could not be sent."""


class PartialFailure(MailboxError):
    """A multi-step action stopped half way; ``done`` lists what was completed."""

    def __init__(self, message: str, done: tuple[str, ...]) -> None:
        super().__init__(message)
        self.done: tuple[str, ...] = done
