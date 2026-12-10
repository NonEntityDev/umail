"""The searchable text of a raw message."""

from email import policy
from email.parser import BytesParser

from umail.headers import header_text
from umail.render.markdown import read_message
from umail.search.query import Haystack


def haystack_of(raw: bytes, *, full: bool) -> Haystack:
    """The text of ``raw`` to search.

    With ``full`` false only the headers are read (``raw`` may then be just the
    headers), so the body and the attachments are empty.
    """
    msg = BytesParser(policy=policy.default).parsebytes(raw, headersonly=not full)
    sender = header_text(msg, "From")
    to = header_text(msg, "To")
    cc = header_text(msg, "Cc")
    subject = header_text(msg, "Subject")
    if not full:
        return Haystack(sender, to, cc, subject, "", ())
    read = read_message(raw)
    names: list[str] = []
    for attachment in read.attachments:
        names += [attachment.name, attachment.mime_type]
    return Haystack(sender, to, cc, subject, read.body, tuple(names))
