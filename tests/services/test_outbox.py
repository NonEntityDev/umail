import imaplib
from dataclasses import replace
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
from typing import cast, final

import pytest

from tests.helpers import VALID, write_config
from umail.compose.draft import Draft
from umail.config import ServerConfig
from umail.errors import (
    ConfigurationError,
    InvalidInput,
    NotFound,
    Refused,
    SendFailed,
)
from umail.imap import client, messages
from umail.models import Identity, SendReceipt
from umail.services import outbox as outbox_module
from umail.services.connection import Connections
from umail.services.credentials import Credentials
from umail.services.outbox import OutboxService
from umail.smtp import client as smtp_client
from umail.smtp.client import SendError

RAW = (
    b"From: Patricia <patricia@x.com>\r\n"
    + b"To: Andre <andre@example.com>, Bob <bob@x.com>\r\n"
    + b"Subject: Take a look\r\n"
    + b"Date: Thu, 10 Dec 2026 00:42:11 +0000\r\n"
    + b"Message-ID: <orig@x.com>\r\n\r\nPlease check\r\n"
)
DRAFT = Draft(
    to=("ana@x.com", "Ben <ben@x.com>"),
    cc=(),
    bcc=("eve@x.com",),
    subject="Hi",
    attach=(),
    body="Hello\n",
)


@final
class Conn:
    def __init__(self) -> None:
        self.logouts = 0

    def logout(self) -> None:
        self.logouts += 1


@final
class World:
    def __init__(self) -> None:
        self.conn = Conn()
        self.fetched: list[tuple[str, int]] = []
        self.sent: list[tuple[EmailMessage, list[str], str | None]] = []
        self.send_error: SendError | None = None
        self.folders = [client.Folder("Drafts", "/", ("\\Drafts",))]
        self.appended: list[tuple[str, bytes, str]] = []


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    state = World()

    def connect(_c: ServerConfig, _p: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, state.conn))

    def fetch(_c: imaplib.IMAP4, folder: str, uid: int) -> bytes:
        state.fetched.append((folder, uid))
        return RAW

    def send(
        _s: ServerConfig,
        message: EmailMessage,
        recipients: list[str],
        password: str | None = None,
    ) -> None:
        if state.send_error:
            raise state.send_error
        state.sent.append((message, list(recipients), password))

    def list_folders(_c: imaplib.IMAP4) -> list[client.Folder]:
        return state.folders

    def append(_c: imaplib.IMAP4, folder: str, data: bytes, flags: str) -> None:
        state.appended.append((folder, data, flags))

    monkeypatch.setattr(client, "connect", connect)
    monkeypatch.setattr(messages, "list_folders", list_folders)
    monkeypatch.setattr(messages, "append_message", append)
    monkeypatch.setattr(messages, "fetch_raw_message", fetch)
    monkeypatch.setattr(smtp_client, "send", send)
    return state


def outbox(tmp_path: Path, config: str = VALID) -> OutboxService:
    return OutboxService(Connections(Credentials(write_config(tmp_path, config))))


def test_identity_comes_from_the_smtp_section(tmp_path: Path) -> None:
    assert outbox(tmp_path).identity() == Identity("Andre Silva", "andre@example.com")


def test_the_placeholder_sender_is_refused(tmp_path: Path) -> None:
    config = VALID.replace("email: andre@example.com", "email: you@example.com")

    with pytest.raises(Refused, match="placeholder address you@example.com"):
        _ = outbox(tmp_path, config).identity()


def test_a_missing_config_is_a_configuration_error(tmp_path: Path) -> None:
    service = OutboxService(Connections(Credentials(tmp_path / "nope.yaml")))

    with pytest.raises(ConfigurationError):
        _ = service.identity()


def test_prepare_forward_returns_a_draft_and_the_skipped_names(
    tmp_path: Path, world: World
) -> None:
    result = outbox(tmp_path).prepare_forward(
        "Work", 5, as_attachment=False, keep_attachments=True
    )

    assert result.draft.subject == "Fwd: Take a look"
    assert result.draft.to == ()
    assert result.skipped == ()
    assert world.fetched == [("Work", 5)]
    assert world.conn.logouts == 1


def test_prepare_forward_as_attachment_keeps_the_raw_message(
    tmp_path: Path, world: World
) -> None:
    del world
    result = outbox(tmp_path).prepare_forward(
        "INBOX", 5, as_attachment=True, keep_attachments=True
    )

    assert [a.mime_type for a in result.draft.forwarded] == ["message/rfc822"]
    assert result.draft.forwarded[0].content == RAW


def test_prepare_reply_never_copies_me(tmp_path: Path, world: World) -> None:
    del world
    draft = outbox(tmp_path).prepare_reply("INBOX", 5, reply_all=True, quote=False)

    assert draft.to == ("Patricia <patricia@x.com>",)
    assert draft.cc == ("Bob <bob@x.com>",)
    assert draft.body == ""
    assert draft.in_reply_to == "<orig@x.com>"


def test_send_uses_the_cached_smtp_password_and_includes_bcc(
    tmp_path: Path, world: World
) -> None:
    service = outbox(tmp_path)

    receipt = service.send(DRAFT)
    _ = service.send(DRAFT)

    assert receipt == SendReceipt(("ana@x.com", "ben@x.com", "eve@x.com"))
    message, recipients, password = world.sent[0]
    assert recipients == ["ana@x.com", "ben@x.com", "eve@x.com"]
    assert password == "smtp-secret"  # noqa: S105
    assert message["Bcc"] is None
    assert message["From"] == "Andre Silva <andre@example.com>"


def test_send_failures_are_send_failed(tmp_path: Path, world: World) -> None:
    world.send_error = SendError("Cannot connect to smtp.example.com:587: refused")

    with pytest.raises(SendFailed, match="Cannot connect to smtp.example.com"):
        _ = outbox(tmp_path).send(DRAFT)


def test_a_failing_smtp_password_command_is_a_send_failure(
    tmp_path: Path, world: World
) -> None:
    del world
    config = VALID.replace("echo smtp-secret", "/nonexistent/command")

    with pytest.raises(SendFailed, match="Password command not found"):
        _ = outbox(tmp_path, config).send(DRAFT)


def test_save_to_drafts_appends_the_built_message(
    tmp_path: Path, world: World
) -> None:
    attached = tmp_path / "notes.txt"
    _ = attached.write_text("numbers", encoding="utf-8")
    draft = replace(DRAFT, attach=(attached,), in_reply_to="<orig@x.com>")

    assert outbox(tmp_path).save_to_drafts(draft) == "Drafts"

    folder, data, flags = world.appended[0]
    saved = BytesParser(policy=policy.default).parsebytes(data)
    assert (folder, flags) == ("Drafts", "(\\Draft \\Seen)")
    assert saved["Subject"] == "Hi"
    assert saved["Bcc"] == "eve@x.com"
    assert saved["In-Reply-To"] == "<orig@x.com>"
    assert [p.get_filename() for p in saved.iter_attachments()] == ["notes.txt"]
    assert world.sent == []


def test_save_to_drafts_shows_the_folder_with_slashes(
    tmp_path: Path, world: World
) -> None:
    world.folders = [client.Folder("Mail.Drafts", ".", ("\\Drafts",))]

    assert outbox(tmp_path).save_to_drafts(DRAFT) == "Mail/Drafts"


def test_save_to_drafts_without_a_drafts_folder(tmp_path: Path, world: World) -> None:
    world.folders = []

    with pytest.raises(NotFound, match="No folder is marked as Drafts"):
        _ = outbox(tmp_path).save_to_drafts(DRAFT)

    assert world.appended == []


def test_prepare_replies_gives_both_drafts_from_one_fetch(
    tmp_path: Path, world: World
) -> None:
    sender, everyone = outbox(tmp_path).prepare_replies("INBOX", 5)

    assert (sender.to, sender.cc) == (("Patricia <patricia@x.com>",), ())
    assert everyone.cc == ("Bob <bob@x.com>",)
    assert "> Please check" in sender.body
    assert world.fetched == [("INBOX", 5)]


@pytest.mark.parametrize("both", [True, False])
def test_replying_to_an_unreadable_sender_is_invalid_input(
    both: bool, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    del world

    def fetch(_c: imaplib.IMAP4, _folder: str, _uid: int) -> bytes:
        return b"From: nobody\r\nSubject: x\r\n\r\nhi\r\n"

    monkeypatch.setattr(messages, "fetch_raw_message", fetch)

    with pytest.raises(InvalidInput, match="Invalid address"):
        if both:
            _ = outbox(tmp_path).prepare_replies("INBOX", 5)
        else:
            _ = outbox(tmp_path).prepare_reply(
                "INBOX", 5, reply_all=False, quote=True
            )


@pytest.mark.parametrize("forward", [True, False])
def test_a_message_that_cannot_be_read_is_invalid_input(
    forward: bool, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    del world

    def broken(*_args: object, **_kwargs: object) -> None:
        raise ValueError("odd header")

    monkeypatch.setattr(outbox_module, "build_forward", broken)
    monkeypatch.setattr(outbox_module, "build_reply", broken)

    with pytest.raises(InvalidInput, match="Could not read message 5 .odd header"):
        if forward:
            _ = outbox(tmp_path).prepare_forward(
                "INBOX", 5, as_attachment=False, keep_attachments=True
            )
        else:
            _ = outbox(tmp_path).prepare_replies("INBOX", 5)
