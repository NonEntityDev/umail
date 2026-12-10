"""Searching and reading message summaries."""

import imaplib
import logging
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from enum import StrEnum
from typing import cast

from umail.headers import header_text
from umail.imap.bodystructure import attachment_types, find_bodystructure
from umail.imap.client import (
    Folder,
    ImapError,
    NotFoundError,
    as_text,
    list_folders,
    quote_mailbox,
)

logger = logging.getLogger(__name__)

FETCH_CHUNK_SIZE = 200
_SUMMARY_ITEMS = (
    "(UID FLAGS INTERNALDATE BODYSTRUCTURE "
    + "BODY.PEEK[HEADER.FIELDS (SUBJECT FROM LIST-UNSUBSCRIBE)])"
)
UID_RE = re.compile(rb"\bUID (\d+)")
_FLAGS_RE = re.compile(rb"\bFLAGS \(([^)]*)\)")


@dataclass(frozen=True)
class Message:
    """Summary of a message. ``uid`` is unique within its folder."""

    uid: int
    received: datetime
    subject: str
    sender: str
    unread: bool = False
    attachments: tuple[tuple[str, int], ...] = ()
    """Attachments as ``(mime type, count)`` pairs, most frequent first."""
    unsubscribable: bool = False
    """Whether it has a ``List-Unsubscribe`` header."""


class Status(StrEnum):
    """Which messages to list, by their ``\\Seen`` flag."""

    READ = "read"
    UNREAD = "unread"
    ALL = "all"


class SortField(StrEnum):
    """What the messages are ordered by."""

    DATE = "date"
    FROM = "from"
    SUBJECT = "subject"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"


_STATUS_CRITERIA = {
    Status.READ: "SEEN",
    Status.UNREAD: "UNSEEN",
    Status.ALL: "ALL",
}


def open_folder(conn: imaplib.IMAP4, folder: str, *, readonly: bool) -> None:
    """Select ``folder``; read-only folders never change message flags."""
    typ, data = conn.select(quote_mailbox(folder), readonly=readonly)
    if typ != "OK":
        detail = as_text(data[0]) if data and data[0] else "unknown error"
        raise ImapError(f"Cannot open folder {folder!r}: {detail}")


def _quote_search_text(text: str) -> str:
    """``text`` as one IMAP quoted string; only plain printable ASCII is allowed."""
    if not text.isascii() or not text.isprintable():
        raise ImapError("Search text must be plain printable ASCII characters")
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)  # fmt: skip


def imap_date(day: date) -> str:
    """``day`` as an IMAP date (``01-Dec-2026``), always with English months."""
    return f"{day.day:02d}-{_MONTHS[day.month - 1]}-{day.year}"


def search_uids(conn: imaplib.IMAP4, *criteria: str) -> list[int]:
    typ, data = conn.uid("SEARCH", *criteria)
    if typ != "OK":
        raise ImapError("Search failed")
    first = data[0] if data else None
    return [int(u) for u in as_text(cast(object, first)).split()] if first else []


def search_messages(
    conn: imaplib.IMAP4,
    folder: str,
    status: Status = Status.UNREAD,
    limit: int | None = None,
    sender: str | None = None,
    sort_by: SortField = SortField.DATE,
    order: SortOrder = SortOrder.DESC,
    after: date | None = None,
    before: date | None = None,
) -> list[Message]:
    """Return the messages of ``folder`` with the given status, sorted.

    By default the newest come first. ``sort_by`` picks the field (the received
    date, the sender's address or the subject; text ignores case) and ``order``
    the direction. Messages with an equal value are ordered by date, then UID,
    in the same direction.

    With ``after`` only messages received on that day or later are returned, with
    ``before`` only those received earlier than that day (so the two make a
    half-open range). The server compares the date of the message's received
    time, ignoring the time of day. The filters apply before sorting and limiting.

    With ``sender`` only messages whose ``From`` header contains that text are
    returned (the server matches substrings, ignoring case).

    With ``limit`` only the first that many of the sorted messages are returned.
    When sorting by date, the received dates of all matches are fetched first
    and the headers only of the ones that stay, so a large folder stays fast.
    Sorting by sender or subject needs the headers of every match.

    The folder is opened read-only, so nothing is marked as read.
    """
    open_folder(conn, folder, readonly=True)
    criteria = [_STATUS_CRITERIA[status]]
    if sender is not None:
        criteria += ["FROM", _quote_search_text(sender)]
    if after is not None:
        criteria += ["SINCE", imap_date(after)]
    if before is not None:
        criteria += ["BEFORE", imap_date(before)]
    uids = search_uids(conn, *criteria)
    logger.debug("Found %d %s messages in %r", len(uids), status, folder)
    descending = order is SortOrder.DESC
    if limit is not None and len(uids) > limit and sort_by is SortField.DATE:
        uids = _edge_uids(conn, uids, limit, newest=descending)
    found = fetch_messages(conn, uids)
    return sorted(found, key=sort_key(sort_by), reverse=descending)[:limit]


def sort_key(sort_by: SortField) -> Callable[[Message], tuple[object, ...]]:
    def key(message: Message) -> tuple[object, ...]:
        tail = (message.received, message.uid)
        match sort_by:
            case SortField.DATE:
                return tail
            case SortField.FROM:
                return (message.sender.casefold(), *tail)
            case SortField.SUBJECT:
                return (message.subject.casefold(), *tail)

    return key


def _edge_uids(
    conn: imaplib.IMAP4, uids: list[int], limit: int, *, newest: bool
) -> list[int]:
    """Pick the ``limit`` newest (or oldest) UIDs, fetching only dates."""
    stamped = received_stamps(conn, uids)
    stamped.sort(reverse=newest)
    logger.debug(
        "Keeping the %s %d of %d messages",
        "newest" if newest else "oldest",
        limit,
        len(stamped),
    )
    return [uid for _, uid in stamped[:limit]]


def received_stamps(conn: imaplib.IMAP4, uids: list[int]) -> list[tuple[float, int]]:
    """``(received time, uid)`` of each of ``uids``, fetching only the dates."""
    stamped: list[tuple[float, int]] = []
    for chunk in chunks(uids):
        typ, data = conn.uid("FETCH", uid_set(chunk), "(UID INTERNALDATE)")
        if typ != "OK":
            raise ImapError("Fetching message dates failed")
        for item in cast(list[object], data):
            line: object = (
                cast(tuple[object, ...], item)[0] if isinstance(item, tuple) else item
            )
            if not isinstance(line, bytes):
                continue
            uid = UID_RE.search(line)
            stamp = imaplib.Internaldate2tuple(line)
            if uid is not None and stamp is not None:
                stamped.append((time.mktime(stamp), int(uid[1])))
    return stamped


def get_messages(conn: imaplib.IMAP4, folder: str, uids: list[int]) -> list[Message]:
    """Return the summaries of ``uids``, in the given order.

    ``folder`` is left open for writing. If any UID does not exist an
    :class:`ImapError` naming all the missing ones is raised.
    """
    open_folder(conn, folder, readonly=False)
    by_uid = {m.uid: m for m in fetch_messages(conn, uids)}
    missing = [uid for uid in uids if uid not in by_uid]
    if missing:
        noun = "UID" if len(missing) == 1 else "UIDs"
        listed = ", ".join(map(str, missing))
        raise NotFoundError(f"No message with {noun} {listed} in folder {folder!r}")
    return [by_uid[uid] for uid in uids]


def fetch_raw_message(conn: imaplib.IMAP4, folder: str, uid: int) -> bytes:
    """Return the complete RFC 822 message, without marking it as read.

    The folder is opened read-only and ``BODY.PEEK[]`` is used, so the
    ``\\Seen`` flag is not touched.
    """
    open_folder(conn, folder, readonly=True)
    typ, data = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
    if typ != "OK":
        raise ImapError(f"Fetching message {uid} failed")
    for item in cast(list[object], data):
        if isinstance(item, tuple):
            literal = cast(tuple[object, ...], item)[1]
            if isinstance(literal, bytes):
                return literal
    raise NotFoundError(f"No message with UID {uid} in folder {folder!r}")


def mark_seen(conn: imaplib.IMAP4, folder: str, uid: int) -> None:
    """Set the ``\\Seen`` flag, i.e. mark the message as read."""
    open_folder(conn, folder, readonly=False)
    typ, _ = conn.uid("STORE", str(uid), "+FLAGS.SILENT", "(\\Seen)")
    if typ != "OK":
        raise ImapError(f"Could not mark message {uid} as read")
    logger.debug("Marked message %d as read", uid)


def mark_unseen(conn: imaplib.IMAP4, folder: str, uid: int) -> None:
    """Remove the ``\\Seen`` flag, i.e. mark the message as unread."""
    open_folder(conn, folder, readonly=False)
    typ, _ = conn.uid("STORE", str(uid), "-FLAGS.SILENT", "(\\Seen)")
    if typ != "OK":
        raise ImapError(f"Could not mark message {uid} as unread")
    logger.debug("Marked message %d as unread", uid)


def mark_answered(conn: imaplib.IMAP4, folder: str, uid: int) -> None:
    """Set ``\\Answered`` (and ``\\Seen``): the message was replied to."""
    open_folder(conn, folder, readonly=False)
    typ, _ = conn.uid("STORE", str(uid), "+FLAGS.SILENT", "(\\Seen \\Answered)")
    if typ != "OK":
        raise ImapError(f"Could not mark message {uid} as answered")
    logger.debug("Marked message %d as answered", uid)


def find_special_folder(conn: imaplib.IMAP4, flag: str) -> Folder | None:
    """The first folder the server marks with ``flag`` (e.g. ``\\Drafts``)."""
    wanted = flag.lower()
    for folder in list_folders(conn):
        if wanted in (f.lower() for f in folder.flags):
            return folder
    return None


def append_message(conn: imaplib.IMAP4, folder: str, data: bytes, flags: str) -> None:
    """Store the message ``data`` in ``folder`` with ``flags``."""
    mailbox = quote_mailbox(folder)
    try:
        # no date: the server stamps the time it received the message
        typ, answer = conn.append(mailbox, flags, None, data)
    except imaplib.IMAP4.error as e:
        raise ImapError(f"Cannot save to {folder!r}: {e}") from e
    if typ != "OK":
        detail = as_text(answer[0]) if answer and answer[0] else "unknown error"
        raise ImapError(f"Cannot save to {folder!r}: {detail}")
    logger.debug("Saved a message to %r", folder)


def find_all_folder(conn: imaplib.IMAP4) -> str:
    """Return the name of the folder the server marks with ``\\All``."""
    for folder in list_folders(conn):
        if "\\all" in (flag.lower() for flag in folder.flags):
            return folder.name
    raise NotFoundError(
        "Could not find the All Mail folder (no folder has the \\All attribute); "
        + "use --folder to say which folder to search"
    )


def find_trash_folder(conn: imaplib.IMAP4) -> str:
    """Return the name of the folder the server marks with ``\\Trash``."""
    for folder in list_folders(conn):
        if "\\trash" in (flag.lower() for flag in folder.flags):
            return folder.name
    raise NotFoundError(
        "Could not find the Trash folder (no folder has the \\Trash attribute); "
        + "use --hard to delete the messages permanently"
    )


def move_messages(conn: imaplib.IMAP4, uids: list[int], destination: str) -> None:
    """Move messages of the selected folder to ``destination``.

    Each batch is copied first and removed from the source only if the copy
    worked, so a failure can leave duplicates but never loses a message.
    """
    for chunk in chunks(uids):
        typ, _ = conn.uid("COPY", uid_set(chunk), quote_mailbox(destination))
        if typ != "OK":
            raise ImapError(f"Could not copy {_describe(chunk)} to {destination!r}")
        delete_messages(conn, chunk)
    logger.debug("Moved %d message(s) to %r", len(uids), destination)


def delete_messages(conn: imaplib.IMAP4, uids: list[int]) -> None:
    """Permanently delete messages of the currently selected folder.

    They are flagged ``\\Deleted`` and then expunged. ``UID EXPUNGE``
    (UIDPLUS) removes only those messages. Without UIDPLUS the only option is a
    plain ``EXPUNGE``, which would also remove every other message flagged
    ``\\Deleted`` in the folder, so that is refused if there are any.
    """
    for chunk in chunks(uids):
        _delete_chunk(conn, chunk)
    logger.debug("Deleted %d message(s)", len(uids))


def _delete_chunk(conn: imaplib.IMAP4, uids: list[int]) -> None:
    wanted = uid_set(uids)
    typ, _ = conn.uid("STORE", wanted, "+FLAGS.SILENT", "(\\Deleted)")
    if typ != "OK":
        raise ImapError(f"Could not mark {_describe(uids)} as deleted")

    if "UIDPLUS" in conn.capabilities:
        typ, _ = conn.uid("EXPUNGE", wanted)
    else:
        others = [u for u in search_uids(conn, "DELETED") if u not in uids]
        if others:
            _ = conn.uid("STORE", wanted, "-FLAGS.SILENT", "(\\Deleted)")
            raise ImapError(
                f"The server does not support UID EXPUNGE and {len(others)} other "
                + "message(s) in the folder are already marked as deleted; "
                + "refusing to expunge them too"
            )
        typ, _ = conn.expunge()
    if typ != "OK":
        raise ImapError(f"Could not expunge {_describe(uids)}")


def chunks[T](items: list[T], size: int = FETCH_CHUNK_SIZE) -> Iterator[list[T]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def fetch_literals(
    conn: imaplib.IMAP4, uids: list[int], section: str
) -> dict[int, bytes]:
    """One FETCH of ``section`` (e.g. ``BODY.PEEK[]``) for ``uids``: UID -> bytes.

    UIDs the server does not return (expunged meanwhile) are left out.
    """
    typ, data = conn.uid("FETCH", uid_set(uids), f"({section})")
    if typ != "OK":
        raise ImapError("Fetching messages failed")
    entries = cast(list[object], data)
    found: dict[int, bytes] = {}
    for index, item in enumerate(entries):
        if not isinstance(item, tuple) or len(cast(tuple[object, ...], item)) != 2:
            continue
        prefix, content = cast(tuple[object, object], item)
        if not isinstance(prefix, bytes) or not isinstance(content, bytes):
            continue
        following = entries[index + 1] if index + 1 < len(entries) else b""
        trailing = following if isinstance(following, bytes) else b""
        uid = UID_RE.search(prefix) or UID_RE.search(trailing)
        if uid is not None:
            found[int(uid[1])] = content
    return found


def uid_set(uids: list[int]) -> str:
    return ",".join(map(str, uids))


def _describe(uids: list[int]) -> str:
    if len(uids) == 1:
        return f"message {uids[0]}"
    return f"messages {uid_set(uids)}"


def fetch_messages(conn: imaplib.IMAP4, uids: list[int]) -> list[Message]:
    messages: list[Message] = []
    for chunk in chunks(uids):
        typ, fetched = conn.uid(
            "FETCH",
            uid_set(chunk),
            _SUMMARY_ITEMS,
        )
        if typ != "OK":
            raise ImapError("Fetching messages failed")
        messages.extend(_parse_fetch(fetched))
    return messages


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
        uid = UID_RE.search(prefix) or UID_RE.search(trailing)
        stamp = imaplib.Internaldate2tuple(prefix)
        if uid is None or stamp is None:
            logger.warning("Ignoring unparseable FETCH response: %r", prefix)
            continue
        flags = _FLAGS_RE.search(prefix) or _FLAGS_RE.search(trailing)
        structure = find_bodystructure(prefix) or find_bodystructure(trailing)
        subject, sender = parse_header(header)
        yield Message(
            uid=int(uid[1]),
            received=datetime.fromtimestamp(time.mktime(stamp)),
            subject=subject,
            sender=sender,
            unread=flags is not None and b"\\seen" not in flags[1].lower().split(),
            attachments=attachment_types(structure),
            unsubscribable=has_unsubscribe_header(header),
        )


def parse_header(raw: bytes) -> tuple[str, str]:
    """Return ``(subject, sender)`` from raw headers.

    Encoded words are decoded and whitespace is collapsed. The sender is the
    bare address (``jane@example.com``), or the display name if there is none.
    """
    msg = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
    subject = header_text(msg, "Subject")
    name, address = parseaddr(header_text(msg, "From"))
    sender = address or " ".join(name.split())
    return subject, sender


def has_unsubscribe_header(raw: bytes) -> bool:
    """Whether raw headers have a ``List-Unsubscribe`` that is not blank."""
    msg = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
    return bool(str(msg["List-Unsubscribe"] or "").strip())
