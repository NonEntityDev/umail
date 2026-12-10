import pytest

from umail.errors import (
    AlreadyExists,
    ConfigurationError,
    InvalidInput,
    MailboxError,
    NotFound,
    PartialFailure,
    Refused,
    SendFailed,
    ServerError,
)


@pytest.mark.parametrize(
    "error",
    [
        InvalidInput,
        NotFound,
        AlreadyExists,
        Refused,
        ConfigurationError,
        ServerError,
        SendFailed,
    ],
)
def test_all_errors_are_mailbox_errors_with_their_message(
    error: type[MailboxError],
) -> None:
    assert issubclass(error, MailboxError)
    assert str(error("something happened")) == "something happened"


def test_partial_failure_keeps_what_was_done() -> None:
    error = PartialFailure("Cannot delete B. Already deleted: A", ("A",))

    assert isinstance(error, MailboxError)
    assert str(error) == "Cannot delete B. Already deleted: A"
    assert error.done == ("A",)
