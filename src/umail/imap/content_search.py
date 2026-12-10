"""Searching the content of messages: headers, body and attachments.

IMAP's own SEARCH only matches substrings and knows nothing about attachment
names, so the messages are downloaded and matched here. The date range is the
only thing the server narrows down first.
"""

import imaplib
import logging
from collections.abc import Callable
from datetime import date
from typing import cast

from umail.imap.client import ImapError
from umail.imap.messages import (
    UID_RE,
    Message,
    SortField,
    SortOrder,
    chunks,
    fetch_messages,
    imap_date,
    open_folder,
    received_stamps,
    search_uids,
    sort_key,
    uid_set,
)
from umail.search.haystack import haystack_of
from umail.search.query import Query, matches

logger = logging.getLogger(__name__)

HEADER_CHUNK = 100
"""How many message headers are downloaded at a time."""
MESSAGE_CHUNK = 20
"""How many whole messages are downloaded at a time."""

Progress = Callable[[int, int], None]
"""Called with ``(messages looked at, messages to look at)`` after each batch."""


def search_content(
    conn: imaplib.IMAP4,
    folder: str,
    query: Query,
    limit: int | None = None,
    sort_by: SortField = SortField.DATE,
    order: SortOrder = SortOrder.DESC,
    after: date | None = None,
    before: date | None = None,
    progress: Progress | None = None,
) -> list[Message]:
    """The messages of ``folder`` that match ``query``, sorted.

    ``after`` (inclusive) and ``before`` (exclusive) limit the messages looked at,
    by received day. Only the headers are downloaded when the term needs nothing
    else. When sorting by date, the messages are looked at in that order and the
    search stops as soon as ``limit`` matches are found. Any other sort has to
    look at every message before it knows which come first.

    The folder is opened read-only, so nothing is marked as read.
    """
    open_folder(conn, folder, readonly=True)
    criteria = ["ALL"]
    if after is not None:
        criteria += ["SINCE", imap_date(after)]
    if before is not None:
        criteria += ["BEFORE", imap_date(before)]
    uids = search_uids(conn, *criteria)
    if not uids:
        return []

    descending = order is SortOrder.DESC
    by_date = sort_by is SortField.DATE
    if by_date:
        scan = [
            uid for _, uid in sorted(received_stamps(conn, uids), reverse=descending)
        ]
    else:
        scan = uids
    whole = query.needs_message
    matched: list[int] = []
    looked_at = 0
    for batch in chunks(scan, MESSAGE_CHUNK if whole else HEADER_CHUNK):
        raws = _fetch_raw(conn, batch, whole=whole)
        matched += [
            uid
            for uid in batch
            if uid in raws and matches(query, haystack_of(raws[uid], full=whole))
        ]
        looked_at += len(batch)
        if progress is not None:
            progress(looked_at, len(scan))
        if by_date and limit is not None and len(matched) >= limit:
            matched = matched[:limit]
            break
    logger.debug("%d of %d messages in %r match", len(matched), len(scan), folder)
    found = fetch_messages(conn, matched)
    return sorted(found, key=sort_key(sort_by), reverse=descending)[:limit]


def _fetch_raw(
    conn: imaplib.IMAP4, uids: list[int], *, whole: bool
) -> dict[int, bytes]:
    """The raw messages (or just their headers) of ``uids``, without marking them."""
    section = "BODY.PEEK[]" if whole else "BODY.PEEK[HEADER]"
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
