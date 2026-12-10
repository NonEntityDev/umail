"""Thin wrapper around :mod:`imaplib`: connecting and listing folders."""

import base64
import imaplib
import logging
import re
import ssl
from dataclasses import dataclass

from umail.config import Security, ServerConfig

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30

_LIST_RE = re.compile(
    r"^\((?P<flags>[^)]*)\)\s+(?P<delimiter>\"(?:[^\"\\]|\\.)*\"|NIL)\s+(?P<name>.+)$",
    re.DOTALL,
)
_UTF7_RE = re.compile(r"&([^-]*)-")


class ImapError(Exception):
    """A connection, authentication or protocol failure."""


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
