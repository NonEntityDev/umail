"""Counting attachments from an IMAP ``BODYSTRUCTURE`` response item."""

import itertools
import logging
from collections import Counter

logger = logging.getLogger(__name__)

type Sexp = list[Sexp] | str | None
"""A parsed IMAP s-expression: list, string/atom, or ``None`` for ``NIL``."""

_MARKER = b"BODYSTRUCTURE"


def find_bodystructure(blob: bytes) -> bytes | None:
    """Return the parenthesized ``BODYSTRUCTURE`` value found in ``blob``."""
    start = blob.find(_MARKER)
    if start == -1:
        return None
    pos = start + len(_MARKER)
    while pos < len(blob) and blob[pos : pos + 1] == b" ":
        pos += 1
    if blob[pos : pos + 1] != b"(":
        return None
    depth = 0
    quoted = False
    index = pos
    while index < len(blob):
        char = blob[index : index + 1]
        if quoted:
            if char == b"\\":
                index += 1
            elif char == b'"':
                quoted = False
        elif char == b'"':
            quoted = True
        elif char == b"(":
            depth += 1
        elif char == b")":
            depth -= 1
            if depth == 0:
                return blob[pos : index + 1]
        index += 1
    return None


def parse(data: bytes) -> Sexp:
    """Parse an IMAP s-expression. Raises ``ValueError`` if it is malformed."""
    text = data.decode("utf-8", errors="replace")
    value, end = _parse_value(text, 0)
    if text[end:].strip():
        raise ValueError("trailing data after the expression")
    return value


def _parse_value(text: str, pos: int) -> tuple[Sexp, int]:
    while pos < len(text) and text[pos] == " ":
        pos += 1
    if pos >= len(text):
        raise ValueError("unexpected end of data")
    char = text[pos]
    if char == "(":
        items: list[Sexp] = []
        pos += 1
        while True:
            while pos < len(text) and text[pos] == " ":
                pos += 1
            if pos >= len(text):
                raise ValueError("unterminated list")
            if text[pos] == ")":
                return items, pos + 1
            item, pos = _parse_value(text, pos)
            items.append(item)
    if char == '"':
        chars: list[str] = []
        pos += 1
        while pos < len(text):
            if text[pos] == "\\" and pos + 1 < len(text):
                chars.append(text[pos + 1])
                pos += 2
            elif text[pos] == '"':
                return "".join(chars), pos + 1
            else:
                chars.append(text[pos])
                pos += 1
        raise ValueError("unterminated string")
    end = pos
    while end < len(text) and text[end] not in " ()":
        end += 1
    if end == pos:
        raise ValueError(f"unexpected character {char!r}")
    atom = text[pos:end]
    return (None if atom.upper() == "NIL" else atom), end


def attachment_types(structure: bytes | None) -> tuple[tuple[str, int], ...]:
    """Tally the attachments of a ``BODYSTRUCTURE`` value by MIME type.

    Returns ``(type, count)`` pairs, most frequent first and alphabetical among
    equals, with types in lower case, e.g. ``(("application/zip", 2),
    ("application/pdf", 1))``.

    A part is an attachment if its disposition is ``attachment``, or if it has
    no disposition but carries a name. Inline parts (such as images shown in
    an HTML body) are not counted, and neither are the inner parts of an
    attached ``message/rfc822``, which counts as a single attachment.
    Anything unparseable gives an empty tuple.
    """
    if structure is None:
        return ()
    tally: Counter[str] = Counter()
    try:
        _collect(parse(structure), tally)
    except ValueError as e:
        logger.debug("Ignoring unparseable BODYSTRUCTURE (%s): %r", e, structure)
        return ()
    return tuple(sorted(tally.items(), key=lambda pair: (-pair[1], pair[0])))


def _collect(part: Sexp, tally: Counter[str]) -> None:
    if not isinstance(part, list) or not part:
        return
    if isinstance(part[0], list):  # multipart: nested parts come first
        for child in itertools.takewhile(lambda p: isinstance(p, list), part):
            _collect(child, tally)
    elif _is_attachment(part):
        tally[_mime_type(part)] += 1


def _mime_type(part: list[Sexp]) -> str:
    main = str(part[0]).lower() if part and part[0] else "application"
    sub = str(part[1]).lower() if len(part) > 1 and part[1] else "octet-stream"
    return f"{main}/{sub}"


def _is_attachment(part: list[Sexp]) -> bool:
    main = str(part[0]).lower() if part else ""
    sub = str(part[1]).lower() if len(part) > 1 else ""
    if main == "text":
        disposition_index = 9
    elif (main, sub) == ("message", "rfc822"):
        disposition_index = 11
    else:
        disposition_index = 8

    disposition = part[disposition_index] if len(part) > disposition_index else None
    if isinstance(disposition, list) and disposition:
        return str(disposition[0]).lower() == "attachment"

    params = part[2] if len(part) > 2 else None
    if isinstance(params, list):
        names = [str(k).lower() for k in params[::2]]
        return "name" in names
    return False
