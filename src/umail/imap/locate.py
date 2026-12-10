"""Finding the real folders a message is stored in.

A server may have folders that only show the messages of others: Proton's
"All Mail" (``\\All``) and "Starred" (``\\Flagged``) hold no messages of their
own. A message listed there has the same ``Message-ID`` in the folder where it
really is, which is how it is found.
"""

import imaplib
import logging
import re
from dataclasses import dataclass

from umail.imap.client import Folder, ImapError, list_folders
from umail.imap.messages import chunks, fetch_literals, open_folder, search_uids

logger = logging.getLogger(__name__)

BATCH = 20
"""How many Message-IDs are looked for with one search."""
_VIEWS = frozenset({"\\all", "\\flagged"})
_MESSAGE_ID = re.compile(rb"^message-id:\s*(.*?)\s*$", re.IGNORECASE | re.DOTALL)
_ANGLES = re.compile(rb"<[^<>\s]*>")


@dataclass(frozen=True)
class Location:
    """A folder a message is in, and the message's UID there."""

    folder: str
    """Written with ``/`` between levels."""
    uid: int


def message_id_of(header: bytes) -> str | None:
    """The value of the ``Message-ID`` field in ``header`` (with its ``<>``)."""
    folded = b" ".join(header.split(b"\r\n\r\n")[0].replace(b"\r\n", b"\n").split())
    found = _MESSAGE_ID.match(folded)
    if found is None or not found[1]:
        return None
    angled = _ANGLES.search(found[1])
    return (angled[0] if angled else found[1]).decode("utf-8", errors="replace")


def locate_messages(
    conn: imaplib.IMAP4, folder: str, uids: list[int]
) -> dict[int, list[Location]] | None:
    """Where the messages ``uids`` of ``folder`` really are.

    Returns ``None`` when ``folder`` is a real folder (the messages are there, there
    is nothing to find). For a view such as All Mail, returns for each UID the
    folders (other than views) holding the message, the inbox first; the list is
    empty if the message is nowhere, or has no ``Message-ID`` to find it by.
    """
    folders = list_folders(conn)
    here = next((f for f in folders if f.name == folder), None)
    if here is None or not _flags(here) & _VIEWS:
        return None
    if not uids:
        return {}

    open_folder(conn, folder, readonly=True)
    ids = {uid: message_id_of(raw) for uid, raw in _headers(conn, uids).items()}
    wanted: dict[str, list[int]] = {}
    for uid, mid in ids.items():
        if mid is not None and mid.isascii() and mid.isprintable():
            wanted.setdefault(mid, []).append(uid)

    found: dict[int, list[Location]] = {uid: [] for uid in uids}
    for candidate in _real_folders(folders):
        shown = _shown(candidate)
        try:
            open_folder(conn, candidate.name, readonly=True)
        except ImapError as e:
            logger.warning("Could not look in %s: %s", shown, e)
            continue
        for batch in chunks(list(wanted), BATCH):
            for mid, uid in _present(conn, batch).items():
                for source in wanted[mid]:
                    found[source].append(Location(shown, uid))
    for places in found.values():
        places.sort(key=lambda p: (p.folder.casefold() != "inbox", p.folder.casefold()))
    return found


def _flags(folder: Folder) -> set[str]:
    return {flag.casefold() for flag in folder.flags}


def _real_folders(folders: list[Folder]) -> list[Folder]:
    skip = _VIEWS | {"\\noselect", "\\nonexistent"}
    return [f for f in folders if not _flags(f) & skip]


def _shown(folder: Folder) -> str:
    delimiter = folder.delimiter
    return folder.name.replace(delimiter, "/") if delimiter else folder.name


def _headers(conn: imaplib.IMAP4, uids: list[int]) -> dict[int, bytes]:
    """The ``Message-ID`` header of each of ``uids`` in the selected folder."""
    found: dict[int, bytes] = {}
    for chunk in chunks(uids):
        found |= fetch_literals(conn, chunk, "BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)]")
    return found


def _quoted(message_id: str) -> str:
    return '"' + message_id.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _any_of(ids: list[str]) -> list[str]:
    """Search criteria for a message with any of the Message-IDs ``ids``."""
    first = ["HEADER", "Message-ID", _quoted(ids[0])]
    return first if len(ids) == 1 else ["OR", *first, *_any_of(ids[1:])]


def _present(conn: imaplib.IMAP4, ids: list[str]) -> dict[str, int]:
    """Which of the Message-IDs ``ids`` are in the selected folder, and their UIDs."""
    hits = search_uids(conn, *_any_of(ids))
    if not hits:
        return {}
    # the server matches substrings: read the hits' ids to keep the exact ones
    found: dict[str, int] = {}
    for chunk in chunks(hits):
        for uid, raw in fetch_literals(
            conn, chunk, "BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)]"
        ).items():
            mid = message_id_of(raw)
            if mid is not None and mid in ids:
                found[mid] = uid
    return found
