"""Searching and reading message summaries."""

import imaplib
import logging
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from typing import cast

from umail.imap.client import ImapError, as_text, quote_mailbox

logger = logging.getLogger(__name__)

FETCH_CHUNK_SIZE = 200
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # fmt: skip
_UID_RE = re.compile(rb"\bUID (\d+)")
_FLAGS_RE = re.compile(rb"\bFLAGS \(([^)]*)\)")


@dataclass(frozen=True)
class Message:
    """Summary of a message. ``uid`` is unique within its folder."""

    uid: int
    received: datetime
    subject: str
    sender: str
    unread: bool = False


def imap_date(day: date) -> str:
    """Format a date for IMAP ``SINCE`` (always English month names)."""
    return f"{day.day:02d}-{MONTHS[day.month - 1]}-{day.year}"


def search_messages(
    conn: imaplib.IMAP4, folder: str, since: date, *, unread_only: bool = False
) -> list[Message]:
    """Return the messages received on or after ``since``, oldest first.

    With ``unread_only`` only messages without the ``\\Seen`` flag are returned.

    The folder is opened read-only, so nothing is marked as read.
    """
    typ, data = conn.select(quote_mailbox(folder), readonly=True)
    if typ != "OK":
        detail = as_text(data[0]) if data and data[0] else "unknown error"
        raise ImapError(f"Cannot open folder {folder!r}: {detail}")

    criteria = ["SINCE", imap_date(since)]
    if unread_only:
        criteria.insert(0, "UNSEEN")
    typ, data = conn.uid("SEARCH", *criteria)
    if typ != "OK":
        raise ImapError("Search failed")
    first = data[0] if data else None
    uids = [int(u) for u in as_text(cast(object, first)).split()] if first else []
    logger.debug("Found %d messages in %r since %s", len(uids), folder, since)

    messages: list[Message] = []
    for start in range(0, len(uids), FETCH_CHUNK_SIZE):
        chunk = uids[start : start + FETCH_CHUNK_SIZE]
        typ, fetched = conn.uid(
            "FETCH",
            ",".join(map(str, chunk)),
            "(UID FLAGS INTERNALDATE BODY.PEEK[HEADER.FIELDS (SUBJECT FROM)])",
        )
        if typ != "OK":
            raise ImapError("Fetching messages failed")
        messages.extend(_parse_fetch(fetched))
    return sorted(messages, key=lambda m: (m.received, m.uid))


def _parse_fetch(items: object) -> Iterator[Message]:
    """Parse a FETCH response.

    Servers may send the items in any order, so the UID and FLAGS can be in the
    part before the header literal or in the bytes that follow it. A message
    whose flags are not reported is treated as read.
    """
    if not isinstance(items, list):
        return
    entries = cast(list[object], items)
    for index, item in enumerate(entries):
        if not isinstance(item, tuple) or len(cast(tuple[object, ...], item)) != 2:
            continue
        prefix, header = cast(tuple[object, object], item)
        if not isinstance(prefix, bytes) or not isinstance(header, bytes):
            continue
        following = entries[index + 1] if index + 1 < len(entries) else b""
        trailing = following if isinstance(following, bytes) else b""
        uid = _UID_RE.search(prefix) or _UID_RE.search(trailing)
        stamp = imaplib.Internaldate2tuple(prefix)
        if uid is None or stamp is None:
            logger.warning("Ignoring unparseable FETCH response: %r", prefix)
            continue
        flags = _FLAGS_RE.search(prefix) or _FLAGS_RE.search(trailing)
        subject, sender = parse_header(header)
        yield Message(
            uid=int(uid[1]),
            received=datetime.fromtimestamp(time.mktime(stamp)),
            subject=subject,
            sender=sender,
            unread=flags is not None and b"\\seen" not in flags[1].lower().split(),
        )


def parse_header(raw: bytes) -> tuple[str, str]:
    """Return ``(subject, sender)`` from raw headers.

    Encoded words are decoded, whitespace is collapsed, and the sender is cut
    at the ``@`` of its address (``jane@example.com`` becomes ``jane``).
    """
    msg = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
    subject = " ".join(str(msg["Subject"] or "").split())
    name, address = parseaddr(str(msg["From"] or ""))
    sender = address.split("@", 1)[0] if address else " ".join(name.split())
    return subject, sender
