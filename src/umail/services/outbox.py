"""Composing and sending: identity, forward/reply drafts, sending."""

import contextlib
import logging
from collections.abc import Generator
from typing import final

from umail.compose.draft import Draft
from umail.compose.forward import build_forward
from umail.compose.message import build_message, envelope_recipients
from umail.compose.reply import build_reply
from umail.errors import (
    ConfigurationError,
    InvalidInput,
    MailboxError,
    NotFound,
    Refused,
    SendFailed,
)
from umail.imap import client, messages
from umail.models import ForwardPreparation, Identity, SendReceipt
from umail.services.connection import Connections
from umail.services.translate import translated
from umail.smtp import client as smtp_client

logger = logging.getLogger(__name__)

PLACEHOLDER_EMAIL = "you@example.com"  # from the `config init` template


@contextlib.contextmanager
def _reading(uid: int) -> Generator[None]:
    """Domain errors for anything that goes wrong turning a message into a draft."""
    try:
        with translated():
            yield
    except MailboxError:
        raise
    except Exception as e:  # untrusted input must never crash a command
        logger.debug("Could not read message %d", uid, exc_info=True)
        raise InvalidInput(f"Could not read message {uid} ({e})") from e


@final
class OutboxService:
    def __init__(self, connections: Connections) -> None:
        self._connections = connections
        self._credentials = connections.credentials

    def identity(self) -> Identity:
        """Who messages are sent as. Refuses the placeholder from `config init`."""
        with translated():
            smtp = self._credentials.config().smtp
        if smtp.email == PLACEHOLDER_EMAIL:
            raise Refused(
                "The smtp section of the configuration still has the placeholder "
                + f"address {PLACEHOLDER_EMAIL}. "
                + "Set smtp.name and smtp.email to your own."
            )
        return Identity(smtp.name, smtp.email)

    def _fetch(self, folder: str, uid: int) -> bytes:
        with translated(), self._connections.open() as conn:
            return messages.fetch_raw_message(conn, folder, uid)

    def prepare_forward(
        self, folder: str, uid: int, *, as_attachment: bool, keep_attachments: bool
    ) -> ForwardPreparation:
        """A draft that forwards a message (read without marking it as read)."""
        raw = self._fetch(folder, uid)
        with _reading(uid):
            result = build_forward(
                raw, as_attachment=as_attachment, keep_attachments=keep_attachments
            )
        return ForwardPreparation(result.draft, tuple(result.skipped))

    def prepare_reply(
        self, folder: str, uid: int, *, reply_all: bool, quote: bool
    ) -> Draft:
        """A draft that answers a message (read without marking it as read)."""
        raw = self._fetch(folder, uid)
        return self._reply(uid, raw, reply_all=reply_all, quote=quote)

    def prepare_replies(self, folder: str, uid: int) -> tuple[Draft, Draft]:
        """The reply to the sender only and the reply to all, each quoting."""
        raw = self._fetch(folder, uid)
        return (
            self._reply(uid, raw, reply_all=False, quote=True),
            self._reply(uid, raw, reply_all=True, quote=True),
        )

    def _reply(
        self, uid: int, raw: bytes, *, reply_all: bool, quote: bool
    ) -> Draft:
        with _reading(uid):
            config = self._credentials.config()
            own = list(dict.fromkeys([config.smtp.email, config.imap.email]))
            return build_reply(raw, reply_all=reply_all, quote=quote, own=own)

    def send(self, draft: Draft) -> SendReceipt:
        """Send ``draft``; raises ``SendFailed`` if it could not be sent."""
        with translated():
            smtp = self._credentials.config().smtp
        message = build_message(draft, smtp)
        recipients = envelope_recipients(draft)
        try:
            password = self._credentials.smtp_password()
        except ConfigurationError as e:
            raise SendFailed(str(e)) from e
        with translated():
            smtp_client.send(smtp, message, recipients, password)
        return SendReceipt(tuple(recipients))

    def save_to_drafts(self, draft: Draft) -> str:
        """Store ``draft`` in the server's Drafts folder; returns its name."""
        with translated():
            smtp = self._credentials.config().smtp
        data = build_message(draft, smtp, keep_bcc=True).as_bytes()
        with translated(), self._connections.open() as conn:
            folder = messages.find_special_folder(conn, "\\Drafts")
            if folder is None:
                raise NotFound("No folder is marked as Drafts on this server")
            messages.append_message(conn, folder.name, data, "(\\Draft \\Seen)")
        return client.shown_path(folder)
