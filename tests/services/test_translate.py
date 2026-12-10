import imaplib

import pytest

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
from umail.services.translate import translate, translated
from umail.smtp.client import SendError


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (NotFoundError("a"), NotFound),
        (AlreadyExistsError("a"), AlreadyExists),
        (RefusedError("a"), Refused),
        (InvalidNameError("a"), InvalidInput),
        (ImapError("a"), ServerError),
        (SendError("a"), SendFailed),
        (ConfigError("a"), ConfigurationError),
        (DraftError("a"), InvalidInput),
        (QueryError("a"), InvalidInput),
    ],
)
def test_translate_maps_the_type_and_keeps_the_message(
    source: Exception, expected: type[MailboxError]
) -> None:
    result = translate(source)

    assert type(result) is expected
    assert str(result) == "a"


def test_unknown_exceptions_are_not_translated() -> None:
    with pytest.raises(KeyError), translated():
        raise KeyError("boom")


def test_translated_converts_and_chains() -> None:
    with pytest.raises(NotFound, match="gone") as info, translated():
        raise NotFoundError("gone")

    assert isinstance(info.value.__cause__, NotFoundError)


def test_mailbox_errors_pass_through_unchanged() -> None:
    original = Refused("nope")

    with pytest.raises(Refused) as info, translated():
        raise original

    assert info.value is original


@pytest.mark.parametrize(
    "error",
    [
        imaplib.IMAP4.abort("gone"),
        imaplib.IMAP4.error("BAD"),
        ConnectionResetError("x"),
    ],
)
def test_connection_failures_in_the_middle_of_a_command(error: Exception) -> None:
    with pytest.raises(ServerError) as info, translated():
        raise error

    assert str(info.value) == f"Connection to the mail server failed: {error}"
