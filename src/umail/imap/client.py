"""Thin wrapper around :mod:`imaplib`: connecting and listing folders."""

import base64
import imaplib
import logging
import re
import ssl
from dataclasses import dataclass
from typing import cast

from umail.config import Security, ServerConfig

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30

_LIST_RE = re.compile(
    r"^\((?P<flags>[^)]*)\)\s+(?P<delimiter>\"(?:[^\"\\]|\\.)*\"|NIL)\s+(?P<name>.+)$",
    re.DOTALL,
)
_UTF7_RE = re.compile(r"&([^-]*)-")
_MESSAGES_RE = re.compile(r"MESSAGES\s+(\d+)")

# Special-use attributes (RFC 6154): folders the server or mail apps rely on.
SPECIAL_USE_FLAGS = frozenset(
    {
        "\\all",
        "\\archive",
        "\\drafts",
        "\\flagged",
        "\\important",
        "\\junk",
        "\\sent",
        "\\trash",
    }
)


class ImapError(Exception):
    """A connection, authentication or protocol failure."""


class NotFoundError(ImapError):
    """A folder or message does not exist."""


class AlreadyExistsError(ImapError):
    """The folder to create already exists."""


class RefusedError(ImapError):
    """A rule forbids the action."""


class InvalidNameError(ImapError):
    """A folder name is not valid."""


@dataclass(frozen=True)
class Folder:
    name: str
    delimiter: str | None
    flags: tuple[str, ...]


def connect(config: ServerConfig, password: str) -> imaplib.IMAP4:
    """Open an authenticated connection according to ``config.security``."""
    logger.debug(
        "Connecting to %s:%d (security=%s)", config.host, config.port, config.security
    )
    try:
        match config.security:
            case Security.SSL:
                conn: imaplib.IMAP4 = imaplib.IMAP4_SSL(
                    config.host,
                    config.port,
                    ssl_context=ssl.create_default_context(),
                    timeout=TIMEOUT_SECONDS,
                )
            case Security.STARTTLS:
                conn = imaplib.IMAP4(config.host, config.port, timeout=TIMEOUT_SECONDS)
                _ = conn.starttls(ssl_context=ssl.create_default_context())
            case Security.NONE:
                logger.warning(
                    "Connecting to %s without encryption (clear-text credentials)",
                    config.host,
                )
                conn = imaplib.IMAP4(config.host, config.port, timeout=TIMEOUT_SECONDS)
        _ = conn.login(config.username, password)
    except imaplib.IMAP4.error as e:
        raise ImapError(f"IMAP error: {e}") from e
    except (OSError, ssl.SSLError) as e:
        raise ImapError(f"Cannot connect to {config.host}:{config.port}: {e}") from e
    logger.debug("Logged in as %s", config.username)
    return conn


def list_folders(conn: imaplib.IMAP4) -> list[Folder]:
    """Return every folder of the account, in the order the server sent them."""
    try:
        _, data = conn.list()
    except imaplib.IMAP4.error as e:
        raise ImapError(f"IMAP error: {e}") from e

    folders: list[Folder] = []
    for item in data:
        if item is None:
            continue
        # A name sent as an IMAP literal arrives as a (header, name) tuple.
        if isinstance(item, tuple):
            line = f'{as_text(item[0]).rsplit(" {", 1)[0]} "{as_text(item[1])}"'
        else:
            line = as_text(item)
        folder = parse_list_line(line)
        if folder is not None:
            folders.append(folder)
    logger.debug("Found %d folders", len(folders))
    return folders


def create_folder(conn: imaplib.IMAP4, path: str) -> list[str]:
    """Create the folder ``path`` (segments separated by ``/``) and its parents.

    The path is always written with ``/``; the server's own hierarchy delimiter
    is used on the wire. Parents that exist are left alone, new folders are
    subscribed to, and the names of the folders that were created are returned
    (parents first, written with ``/``). Raises :class:`ImapError` if the
    folder already exists, the path is invalid or the server refuses.
    """
    segments = path.split("/")
    if any(_invalid_segment(segment) for segment in segments):
        raise InvalidNameError(f"Invalid folder name: {path!r}")

    folders = list_folders(conn)
    delimiter = next((f.delimiter for f in folders if f.delimiter), "/")
    for segment in segments:
        if delimiter in segment:
            raise InvalidNameError(
                f"Folder names cannot contain {delimiter!r} on this server: {segment!r}"
            )
    existing = {_canonical(f.name, delimiter) for f in folders}
    if _canonical(delimiter.join(segments), delimiter) in existing:
        raise AlreadyExistsError(f"Folder {path} already exists")

    created: list[str] = []
    for depth in range(1, len(segments) + 1):
        name = delimiter.join(segments[:depth])
        shown = "/".join(segments[:depth])
        if _canonical(name, delimiter) in existing:
            continue
        _create(conn, name, shown)
        created.append(shown)
    return created


def find_folder(conn: imaplib.IMAP4, path: str, *, hint: bool = True) -> str:
    """Return the server's name for the existing folder ``path`` (written with ``/``).

    Raises :class:`ImapError` if the path is invalid or the folder does not exist
    (the error suggests creating it unless ``hint`` is false).
    """
    segments = path.split("/")
    if any(_invalid_segment(segment) for segment in segments):
        raise InvalidNameError(f"Invalid folder name: {path!r}")
    folders = list_folders(conn)
    delimiter = next((f.delimiter for f in folders if f.delimiter), "/")
    wanted = _canonical(delimiter.join(segments), delimiter)
    for folder in folders:
        if _canonical(folder.name, delimiter) == wanted:
            return folder.name
    suffix = f"; create it with `umail folder create {path}`" if hint else ""
    raise NotFoundError(f"Folder {path} does not exist{suffix}")


@dataclass(frozen=True)
class FolderToDelete:
    name: str
    """The server's name for the folder."""
    shown: str
    """The name written with ``/`` between levels."""
    messages: int


def plan_folder_deletion(
    conn: imaplib.IMAP4, path: str, *, recursive: bool
) -> list[FolderToDelete]:
    """What deleting ``path`` would remove, deepest folders first, ``path`` last.

    Nothing is changed. Raises :class:`ImapError` for ``INBOX``, special-use
    folders, folders that do not exist and (without ``recursive``) folders that
    have subfolders.
    """
    target = find_folder(conn, path, hint=False)
    if target.casefold() == "inbox":
        raise RefusedError("INBOX cannot be deleted")

    folders = list_folders(conn)
    delimiter = next((f.delimiter for f in folders if f.delimiter), "/")
    below = [f for f in folders if f.name.startswith(target + delimiter)]
    below.sort(key=lambda f: (-f.name.count(delimiter), f.name))
    chosen = [f for f in folders if f.name == target]
    involved = [*(below if recursive else []), *chosen]

    for folder in involved:
        special = [x for x in folder.flags if x.casefold() in SPECIAL_USE_FLAGS]
        if special:
            raise RefusedError(
                f"Folder {_shown(folder.name, delimiter)} is a special folder "
                + f"({special[0]}) and cannot be deleted"
            )
    if below and not recursive:
        names = ", ".join(sorted(_shown(f.name, delimiter) for f in below))
        raise RefusedError(
            f"Folder {path} has subfolders: {names}; "
            + "use --recursive to delete them too"
        )
    return [
        FolderToDelete(
            name=f.name,
            shown=_shown(f.name, delimiter),
            messages=_count_messages(conn, f, _shown(f.name, delimiter)),
        )
        for f in involved
    ]


def delete_folder(conn: imaplib.IMAP4, name: str, shown: str | None = None) -> None:
    """Delete the folder ``name`` (the server's name) with all its messages."""
    shown = shown or name
    mailbox = quote_mailbox(name)
    try:
        typ, data = conn.unsubscribe(mailbox)
    except imaplib.IMAP4.error as e:
        typ, data = "NO", [str(e).encode()]
    if typ != "OK":
        logger.warning("Could not unsubscribe from %s", shown)
    try:
        typ, data = conn.delete(mailbox)
    except imaplib.IMAP4.error as e:
        raise ImapError(f"Cannot delete {shown}: {e}") from e
    if typ != "OK":
        first = cast(object, data[0]) if data else None
        raise ImapError(
            f"Cannot delete {shown}: {as_text(first) if first else 'unknown'}"
        )
    logger.debug("Deleted folder %s", name)


@dataclass(frozen=True)
class FolderRename:
    """What :func:`rename_folder` did; all names are written with ``/``."""

    source: str
    target: str
    created: tuple[str, ...]
    """Missing parents of the target that had to be created, outermost first."""
    subfolders: int
    """How many subfolders moved along with the folder."""


def rename_folder(conn: imaplib.IMAP4, source: str, target: str) -> FolderRename:
    """Rename (or move) the folder ``source`` to the new path ``target``.

    Both are written with ``/``. Changing the last segment renames the folder,
    changing the others moves it; its subfolders and messages go with it. Missing
    parents of ``target`` are created. Subscriptions follow the folders.

    Raises :class:`ImapError` for an invalid name, a missing source, ``INBOX``,
    special-use folders (also as subfolders), an existing target, the same name,
    a target inside the source, or a refusal from the server.
    """
    segments = target.split("/")
    if any(_invalid_segment(segment) for segment in segments):
        raise InvalidNameError(f"Invalid folder name: {target!r}")
    source_name = find_folder(conn, source, hint=False)

    folders = list_folders(conn)
    delimiter = next((f.delimiter for f in folders if f.delimiter), "/")
    for segment in segments:
        if delimiter in segment:
            raise InvalidNameError(
                f"Folder names cannot contain {delimiter!r} on this server: {segment!r}"
            )
    target_name = delimiter.join(segments)

    if source_name.casefold() == "inbox":
        raise RefusedError("INBOX cannot be renamed")
    below = [f for f in folders if f.name.startswith(source_name + delimiter)]
    for folder in [*below, *(f for f in folders if f.name == source_name)]:
        special = [x for x in folder.flags if x.casefold() in SPECIAL_USE_FLAGS]
        if special:
            raise RefusedError(
                f"Folder {_shown(folder.name, delimiter)} is a special folder "
                + f"({special[0]}) and cannot be renamed"
            )

    wanted = _canonical(target_name, delimiter)
    if wanted == _canonical(source_name, delimiter):
        raise RefusedError(f"Folder {source} is already named {target}")
    if wanted.startswith(source_name + delimiter):
        raise RefusedError(f"Folder {source} cannot be moved into itself")
    existing = {_canonical(f.name, delimiter) for f in folders}
    if wanted in existing:
        raise AlreadyExistsError(f"Folder {target} already exists")

    created: list[str] = []
    for depth in range(1, len(segments)):
        name = delimiter.join(segments[:depth])
        if _canonical(name, delimiter) in existing:
            continue
        shown = "/".join(segments[:depth])
        _create(conn, name, shown)
        created.append(shown)

    _rename(conn, source_name, target_name, source, target)
    moved = [(source_name, target_name)] + [
        (f.name, target_name + f.name[len(source_name) :]) for f in below
    ]
    for old, new in moved:
        _move_subscription(
            conn, old, new, _shown(old, delimiter), _shown(new, delimiter)
        )
    return FolderRename(source, target, tuple(created), len(below))


def _rename(
    conn: imaplib.IMAP4, old: str, new: str, shown_old: str, shown_new: str
) -> None:
    try:
        typ, data = conn.rename(quote_mailbox(old), quote_mailbox(new))
    except imaplib.IMAP4.error as e:
        raise ImapError(f"Cannot rename {shown_old} to {shown_new}: {e}") from e
    if typ != "OK":
        first = cast(object, data[0]) if data else None
        detail = as_text(first) if first else "unknown error"
        raise ImapError(f"Cannot rename {shown_old} to {shown_new}: {detail}")
    logger.debug("Renamed folder %s to %s", old, new)


def _move_subscription(
    conn: imaplib.IMAP4, old: str, new: str, shown_old: str, shown_new: str
) -> None:
    """RENAME leaves subscriptions on the old name: move them to the new one."""
    for command, name, shown in (
        (conn.unsubscribe, old, shown_old),
        (conn.subscribe, new, shown_new),
    ):
        try:
            typ, _ = command(quote_mailbox(name))
        except imaplib.IMAP4.error:
            typ = "NO"
        if typ != "OK":
            verb = "unsubscribe from" if name == old else "subscribe to"
            logger.warning("Could not %s %s", verb, shown)


def shown_path(folder: Folder) -> str:
    """The folder's name with ``/`` between levels."""
    return _shown(folder.name, folder.delimiter or "/")


def _shown(name: str, delimiter: str) -> str:
    return name.replace(delimiter, "/") if delimiter != "/" else name


def _count_messages(conn: imaplib.IMAP4, folder: Folder, shown: str) -> int:
    flags = {flag.casefold() for flag in folder.flags}
    if "\\noselect" in flags or "\\nonexistent" in flags:
        return 0  # holds no messages and cannot be asked
    try:
        typ, data = conn.status(quote_mailbox(folder.name), "(MESSAGES)")
    except imaplib.IMAP4.error as e:
        raise ImapError(f"Cannot read the size of {shown}: {e}") from e
    first = cast(object, data[0]) if data else None
    found = _MESSAGES_RE.search(as_text(first)) if first else None
    if typ != "OK" or found is None:
        detail = as_text(first) if first else "unknown error"
        raise ImapError(f"Cannot read the size of {shown}: {detail}")
    return int(found[1])


def _invalid_segment(segment: str) -> bool:
    return (
        not segment.strip()
        or segment in (".", "..")
        or any(ord(c) < 0x20 or ord(c) == 0x7F or c in "*%" for c in segment)
    )


def _canonical(name: str, delimiter: str) -> str:
    """INBOX is case-insensitive; every other name is compared exactly."""
    head, sep, rest = name.partition(delimiter)
    return ("INBOX" if head.casefold() == "inbox" else head) + sep + rest


def _create(conn: imaplib.IMAP4, name: str, shown: str) -> None:
    mailbox = quote_mailbox(name)
    try:
        typ, data = conn.create(mailbox)
    except imaplib.IMAP4.error as e:
        raise ImapError(f"Cannot create {shown}: {e}") from e
    if typ != "OK":
        first = cast(object, data[0]) if data else None
        detail = as_text(first) if first else "unknown error"
        raise ImapError(f"Cannot create {shown}: {detail}")
    logger.debug("Created folder %s", name)
    try:
        typ, data = conn.subscribe(mailbox)
    except imaplib.IMAP4.error as e:
        typ, data = "NO", [str(e).encode()]
    if typ != "OK":
        logger.warning("Could not subscribe to %s: %s", shown, as_text(data[0]))


def parse_list_line(line: str) -> Folder | None:
    """Parse one untagged ``LIST`` response, e.g. ``(\\HasNoChildren) "/" INBOX``."""
    match = _LIST_RE.match(line.strip())
    if match is None:
        logger.warning("Ignoring unparseable LIST response: %r", line)
        return None
    delimiter = match["delimiter"]
    name = match["name"].strip()
    if name.startswith('"') and name.endswith('"'):
        name = re.sub(r"\\(.)", r"\1", name[1:-1])
    return Folder(
        name=decode_modified_utf7(name),
        delimiter=None if delimiter == "NIL" else delimiter[1:-1],
        flags=tuple(match["flags"].split()),
    )


def decode_modified_utf7(value: str) -> str:
    """Decode an IMAP mailbox name (RFC 3501 modified UTF-7)."""

    def replace(m: re.Match[str]) -> str:
        encoded = m[1]
        if not encoded:
            return "&"
        encoded = encoded.replace(",", "/")
        encoded += "=" * (-len(encoded) % 4)
        return base64.b64decode(encoded).decode("utf-16-be")

    return _UTF7_RE.sub(replace, value)


def encode_modified_utf7(value: str) -> str:
    """Encode a mailbox name as IMAP modified UTF-7 (RFC 3501)."""
    out: list[str] = []
    pending: list[str] = []

    def flush() -> None:
        if pending:
            raw = "".join(pending).encode("utf-16-be")
            encoded = base64.b64encode(raw).decode("ascii").rstrip("=")
            out.append("&" + encoded.replace("/", ",") + "-")
            pending.clear()

    for char in value:
        if 0x20 <= ord(char) <= 0x7E:
            flush()
            out.append("&-" if char == "&" else char)
        else:
            pending.append(char)
    flush()
    return "".join(out)


def quote_mailbox(name: str) -> str:
    """Encode and quote a folder name for use as an IMAP command argument."""
    encoded = encode_modified_utf7(name)
    return '"' + encoded.replace("\\", "\\\\").replace('"', '\\"') + '"'


def as_text(value: object) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)
