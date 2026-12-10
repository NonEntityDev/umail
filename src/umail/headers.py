"""Reading the headers of received mail, which cannot be trusted to be valid.

The standard parser raises on some headers that are common in spam (an encoded
line break inside a display name, for one). Those are read by hand instead, so
one message cannot stop a listing or a whole session.
"""

from email.header import decode_header, make_header
from email.message import Message
from typing import cast


def header_values(msg: Message[str, str], name: str) -> list[str]:
    """Every value of the header ``name``, decoded, each on one line."""
    try:
        values = [str(v) for v in cast(list[object], msg.get_all(name, []))]
    except Exception:  # the parser fails in many ways on malformed input
        wanted = name.lower()
        values = [_decoded(v) for key, v in msg.raw_items() if key.lower() == wanted]
    return [" ".join(value.split()) for value in values]


def header_text(msg: Message[str, str], name: str) -> str:
    """The first value of the header ``name``, or ``""``."""
    return next(iter(header_values(msg, name)), "")


def _decoded(value: object) -> str:
    """``value`` with its encoded words decoded, as far as that is possible."""
    try:
        return str(make_header(decode_header(str(value))))
    except Exception:  # e.g. an unknown charset: the text as it came
        return str(value)
