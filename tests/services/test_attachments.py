import imaplib
from email.message import EmailMessage
from pathlib import Path
from typing import cast, final

import pytest

from tests.helpers import VALID, write_config
from umail.config import ServerConfig
from umail.errors import InvalidInput, NotFound, ServerError
from umail.imap import client, messages
from umail.imap.client import ImapError
from umail.models import AttachmentInfo
from umail.services.attachments import AttachmentService
from umail.services.connection import Connections
from umail.services.credentials import Credentials


def raw(*attachments: tuple[str, bytes]) -> bytes:
    msg = EmailMessage()
    msg["From"] = "a@x.com"
    msg.set_content("See attached")
    for name, data in attachments:
        msg.add_attachment(
            data, maintype="application", subtype="octet-stream", filename=name
        )
    return msg.as_bytes()


@final
class Conn:
    def __init__(self) -> None:
        self.logouts = 0

    def logout(self) -> None:
        self.logouts += 1


@final
class Server:
    def __init__(self) -> None:
        self.data: bytes = raw(("a.pdf", b"x" * 2048), ("notes.txt", b"hi"))
        self.fetched: list[tuple[str, int]] = []
        self.conn = Conn()


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    state = Server()

    def connect(_c: ServerConfig, _p: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, state.conn))

    def fetch(_c: imaplib.IMAP4, folder: str, uid: int) -> bytes:
        state.fetched.append((folder, uid))
        return state.data

    monkeypatch.setattr(client, "connect", connect)
    monkeypatch.setattr(messages, "fetch_raw_message", fetch)
    return state


@pytest.fixture
def service(tmp_path: Path) -> AttachmentService:
    return AttachmentService(Connections(Credentials(write_config(tmp_path, VALID))))


def test_list_numbers_the_attachments(
    service: AttachmentService, server: Server
) -> None:
    result = service.list("Work", 5)

    assert result == (
        AttachmentInfo(1, "a.pdf", "application/octet-stream", 2048),
        AttachmentInfo(2, "notes.txt", "application/octet-stream", 2),
    )
    assert server.fetched == [("Work", 5)]
    assert server.conn.logouts == 1


def test_list_without_attachments_is_empty(
    service: AttachmentService, server: Server
) -> None:
    server.data = raw()

    assert service.list("INBOX", 1) == ()


@pytest.mark.usefixtures("server")
def test_fetch_returns_the_decoded_bytes(service: AttachmentService) -> None:
    result = service.fetch("INBOX", 1, "notes.txt", None)

    assert result.data == b"hi"
    assert result.info.number == 2


@pytest.mark.usefixtures("server")
def test_fetch_normalises_whitespace_in_the_wanted_name(
    service: AttachmentService,
) -> None:
    assert service.fetch("INBOX", 1, "  notes.txt ", None).info.name == "notes.txt"


@pytest.mark.usefixtures("server")
def test_fetch_unknown_name_lists_the_available_ones(
    service: AttachmentService,
) -> None:
    with pytest.raises(NotFound) as info:
        _ = service.fetch("INBOX", 1, "nope", None)

    assert str(info.value) == (
        "No attachment named nope in message 1. It has: a.pdf, notes.txt"
    )


def test_fetch_message_without_attachments(
    service: AttachmentService, server: Server
) -> None:
    server.data = raw()

    with pytest.raises(NotFound, match="Message 1 has no attachments"):
        _ = service.fetch("INBOX", 1, "x", None)


def test_equal_names_need_an_index(service: AttachmentService, server: Server) -> None:
    server.data = raw(("a.txt", b"one"), ("a.txt", b"two"))

    with pytest.raises(
        InvalidInput, match=r"2 attachments are named a.txt \(numbers 1, 2\)"
    ):
        _ = service.fetch("INBOX", 1, "a.txt", None)

    assert service.fetch("INBOX", 1, "a.txt", 2).data == b"two"


@pytest.mark.usefixtures("server")
def test_index_must_exist_and_match_the_name(service: AttachmentService) -> None:
    with pytest.raises(NotFound, match=r"no attachment 5 \(it has 2\)"):
        _ = service.fetch("INBOX", 1, "a.pdf", 5)
    with pytest.raises(
        InvalidInput, match="Attachment 2 is named notes.txt, not a.pdf"
    ):
        _ = service.fetch("INBOX", 1, "a.pdf", 2)


def test_server_errors_are_translated(
    service: AttachmentService, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fetch(_c: imaplib.IMAP4, _f: str, _u: int) -> bytes:
        raise ImapError("Fetching message 1 failed")

    monkeypatch.setattr(messages, "fetch_raw_message", fetch)

    with pytest.raises(ServerError, match="Fetching message 1 failed"):
        _ = service.list("INBOX", 1)
    assert server.conn.logouts == 1
