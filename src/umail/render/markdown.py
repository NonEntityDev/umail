"""Rendering an email as a Markdown note with YAML frontmatter (for Obsidian)."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from email import policy
from email.message import EmailMessage, Message
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from typing import cast, final, override

import yaml

from umail.render.addresses import format_address
from umail.render.html_text import html_to_text, normalize_text

_NO_TEXT = "*(no text content)*"
_UNSAFE_FILENAME_CHARS = re.compile(r'[\x00-\x1f*"\\/<>:|?#^\[\]]')
_TAG_START = re.compile(r"(?<![\w&])#(?=[\w/\-])")
MAX_FILENAME_LENGTH = 80


@dataclass(frozen=True)
class Attachment:
    name: str
    mime_type: str
    size: int | None
    content: bytes | None = field(default=None, repr=False, compare=False)
    """The decoded bytes (``None`` if the part could not be decoded)."""


@dataclass(frozen=True)
class RenderedMessage:
    markdown: str
    filename: str
    """A good file name for the note, e.g. ``2026-12-10 Subject.md``."""


def render(raw: bytes, *, uid: int, folder: str) -> RenderedMessage:
    """Convert a raw RFC 822 message into a Markdown note."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    subject = _header(msg, "Subject")
    sent = _date(msg)

    properties: dict[str, object] = {}
    _put(properties, "from", ", ".join(_addresses(msg, "From")))
    _put(properties, "to", _addresses(msg, "To"))
    _put(properties, "cc", _addresses(msg, "Cc"))
    _put(properties, "reply-to", _addresses(msg, "Reply-To"))
    _put(properties, "subject", subject)
    _put(
        properties,
        "date",
        _Timestamp(sent.strftime("%Y-%m-%dT%H:%M:%S")) if sent else None,
    )
    _put(properties, "message-id", _header(msg, "Message-ID"))
    _put(properties, "in-reply-to", _header(msg, "In-Reply-To"))
    properties["uid"] = uid
    properties["folder"] = folder
    properties["tags"] = ["email"]

    body = escape_markdown(_body_text(msg)) or _NO_TEXT
    parts = ["---\n", _dump_yaml(properties), "---\n\n", body, "\n"]
    attachments = list(_attachments(msg))
    if attachments:
        parts.append("\n## Attachments\n\n")
        parts.extend(_attachment_line(a) for a in attachments)
    return RenderedMessage("".join(parts), _filename(subject, sent))


@dataclass(frozen=True)
class ReadMessage:
    """The parts of a message that are needed to show or forward it."""

    subject: str
    sender: str
    to: list[str]
    cc: list[str]
    date: datetime | None
    """In local time."""
    body: str
    """The text body (``text/plain``, else the HTML converted to text)."""
    attachments: list[Attachment]
    reply_to: list[str] = field(default_factory=list[str])
    message_id: str = ""
    references: str = ""
    """The ``References`` header, or ``In-Reply-To`` if there is none."""


def read_message(raw: bytes) -> ReadMessage:
    """Parse a raw RFC 822 message."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    return ReadMessage(
        subject=_header(msg, "Subject"),
        sender=", ".join(_addresses(msg, "From")),
        to=_addresses(msg, "To"),
        cc=_addresses(msg, "Cc"),
        date=_date(msg),
        body=_body_text(msg).strip("\n"),
        attachments=list(_attachments(msg)),
        reply_to=_addresses(msg, "Reply-To"),
        message_id=_header(msg, "Message-ID"),
        references=_header(msg, "References") or _header(msg, "In-Reply-To"),
    )


def list_attachments(raw: bytes) -> list[Attachment]:
    """The attachments of a raw message (same rule as ``email search``)."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    return list(_attachments(msg))


def escape_markdown(text: str) -> str:
    r"""Neutralize what Obsidian could act on, while keeping the text readable.

    Email is untrusted. In a vault, backticks and ``~~~`` can open code blocks
    that plugins such as Dataview JS execute, ``<`` starts raw HTML (including
    remote images), ``[[ ]]`` makes links and embeds, ``#word`` creates tags,
    and ``%%`` hides text as a comment. Each is escaped with a backslash.
    """
    text = text.replace("`", r"\`").replace("<", r"\<")
    text = text.replace("[[", r"\[\[").replace("]]", r"\]\]")
    text = text.replace("%%", r"\%\%").replace("~~", r"\~\~")
    return _TAG_START.sub(r"\\#", text)


def format_size(size: int) -> str:
    """Format a byte count like ``812 B`` or ``1.2 MB`` (powers of 1024)."""
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in ("KB", "MB", "GB"):
        value /= 1024
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
    raise AssertionError("unreachable")  # pragma: no cover


@final
class _Timestamp(str):
    """A date that is written as a plain (unquoted) YAML timestamp."""


@final
class _Dumper(yaml.SafeDumper):
    @override
    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        return super().increase_indent(flow, False)  # indent list items


def _represent_timestamp(dumper: yaml.SafeDumper, value: _Timestamp) -> yaml.ScalarNode:
    # PyYAML's stubs leave represent_scalar partly untyped
    return dumper.represent_scalar(  # pyright: ignore[reportUnknownMemberType]
        "tag:yaml.org,2002:timestamp", str(value)
    )


_Dumper.add_representer(_Timestamp, _represent_timestamp)


def _dump_yaml(properties: dict[str, object]) -> str:
    return yaml.dump(  # pyright: ignore[reportUnknownMemberType]
        properties,
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=1_000_000,
    )


def _put(properties: dict[str, object], key: str, value: object) -> None:
    if value:  # skip missing and empty values
        properties[key] = value


def _header(msg: EmailMessage, name: str) -> str:
    return " ".join(str(msg.get(name, "") or "").split())


def _addresses(msg: EmailMessage, name: str) -> list[str]:
    result: list[str] = []
    for display_name, address in getaddresses(
        [str(h) for h in cast(list[object], msg.get_all(name, []))]
    ):
        display_name = " ".join(display_name.split())
        if display_name and address:
            result.append(format_address(display_name, address))
        elif address or display_name:
            result.append(address or display_name)
    return result


def _date(msg: EmailMessage) -> datetime | None:
    header = _header(msg, "Date")
    if not header:
        return None
    try:
        return parsedate_to_datetime(header).astimezone()  # to local time
    except TypeError, ValueError, OverflowError:
        return None


def _body_text(msg: EmailMessage) -> str:
    """The text body: ``text/plain`` if it has content, else the HTML as text."""
    for kind in ("plain", "html"):
        part = msg.get_body(preferencelist=(kind,))
        if part is None:
            continue
        content = _content(part)
        text = html_to_text(content) if kind == "html" else normalize_text(content)
        if text.strip():
            return text
    return ""


def _content(part: Message[str, str]) -> str:
    try:
        content = cast(object, cast(EmailMessage, part).get_content())
        return content if isinstance(content, str) else ""
    except LookupError, ValueError, KeyError:  # unknown or broken charset
        payload = part.get_payload(decode=True)
        charset = part.get_content_charset() or "utf-8"
        if not isinstance(payload, bytes):
            return ""
        return payload.decode(charset if _known(charset) else "utf-8", errors="replace")


def _known(charset: str) -> bool:
    try:
        "".encode(charset)
    except LookupError:
        return False
    return True


def _attachments(part: Message[str, str]) -> Iterator[Attachment]:
    """Yield the attachments, using the same rule as ``email search``.

    A part is an attachment if its disposition is ``attachment``, or if it
    has a file name and no disposition. Inline parts are not counted, and an
    attached ``message/rfc822`` is a single attachment.
    """
    if part.get_content_type() != "message/rfc822" and part.is_multipart():
        for child in cast("list[Message[str, str]]", part.get_payload()):
            yield from _attachments(child)
        return
    disposition = part.get_content_disposition()
    filename = part.get_filename()
    if disposition == "attachment" or (disposition is None and filename):
        name = " ".join((filename or "").split()) or "(unnamed)"
        content = _payload(part)
        size = None if content is None else len(content)
        yield Attachment(name, part.get_content_type(), size, content)


def _payload(part: Message[str, str]) -> bytes | None:
    try:
        if part.is_multipart():  # message/rfc822
            inner = cast("list[Message[str, str]]", part.get_payload())
            return inner[0].as_bytes() if inner else None
        payload = part.get_payload(decode=True)
    except ValueError, KeyError, LookupError, UnicodeError:
        return None
    return payload if isinstance(payload, bytes) else None


def _attachment_line(attachment: Attachment) -> str:
    details = attachment.mime_type
    if attachment.size is not None:
        details += f", {format_size(attachment.size)}"
    return f"- {escape_markdown(attachment.name)} ({details})\n"


def _filename(subject: str, sent: datetime | None) -> str:
    """``YYYY-MM-DD Subject.md`` without characters Obsidian rejects."""
    title = _UNSAFE_FILENAME_CHARS.sub("", subject)
    title = " ".join(title.split()).strip(". ")[:MAX_FILENAME_LENGTH].strip(". ")
    title = title or "(no subject)"
    prefix = f"{sent:%Y-%m-%d} " if sent else ""
    return f"{prefix}{title}.md"
