"""The searchable text of a raw message."""

from email import policy
from email.parser import BytesParser
from typing import cast

from umail.render.markdown import read_message
from umail.search.query import Haystack


def _line(value: object) -> str:
    return " ".join(str(value or "").split())


def haystack_of(raw: bytes, *, full: bool) -> Haystack:
    """The text of ``raw`` to search.

    With ``full`` false only the headers are read (``raw`` may then be just the
    headers), so the body and the attachments are empty.
    """
    msg = BytesParser(policy=policy.default).parsebytes(raw, headersonly=not full)
    sender = _line(cast(object, msg["From"]))
    to = _line(cast(object, msg["To"]))
    cc = _line(cast(object, msg["Cc"]))
    subject = _line(cast(object, msg["Subject"]))
    if not full:
        return Haystack(sender, to, cc, subject, "", ())
    read = read_message(raw)
    names: list[str] = []
    for attachment in read.attachments:
        names += [attachment.name, attachment.mime_type]
    return Haystack(sender, to, cc, subject, read.body, tuple(names))
