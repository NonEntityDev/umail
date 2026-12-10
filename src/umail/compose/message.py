"""Building the outgoing message from a draft."""

import mimetypes
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formataddr, getaddresses, localtime, make_msgid
from typing import cast

from markdown_it import MarkdownIt

from umail.compose.draft import Draft, MemoryAttachment
from umail.config import ServerConfig

_MARKDOWN = MarkdownIt(
    "commonmark", {"html": False, "breaks": True}
)  # raw HTML is shown as text


def markdown_to_html(markdown: str) -> str:
    """Render Markdown as HTML; raw HTML and ``javascript:`` links are neutralized."""
    rendered = cast(object, _MARKDOWN.render(markdown))
    return str(rendered)


def build_message(
    draft: Draft, sender: ServerConfig, *, keep_bcc: bool = False
) -> EmailMessage:
    """The message as sent: plain Markdown text and HTML, plus attachments.

    There is no ``Bcc`` header; use :func:`envelope_recipients` for delivery.
    ``keep_bcc`` adds it, for a draft that is stored rather than sent.
    """
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = formataddr((sender.name, sender.email))
    msg["To"] = ", ".join(draft.to)
    if draft.cc:
        msg["Cc"] = ", ".join(draft.cc)
    if keep_bcc and draft.bcc:
        msg["Bcc"] = ", ".join(draft.bcc)
    msg["Subject"] = draft.subject
    if draft.in_reply_to:
        msg["In-Reply-To"] = draft.in_reply_to
    if draft.references:
        msg["References"] = draft.references
    msg["Date"] = localtime()
    msg["Message-ID"] = make_msgid(domain=sender.email.rpartition("@")[2])

    msg.set_content(draft.body)
    html = markdown_to_html(draft.body)
    msg.add_alternative(f"<html><body>\n{html}</body></html>\n", subtype="html")
    for item in draft.forwarded:
        _add_memory_attachment(msg, item)
    for path in draft.attach:
        content_type, encoding = mimetypes.guess_type(path.name)
        if content_type is None or encoding is not None:
            content_type = "application/octet-stream"
        maintype, _, subtype = content_type.partition("/")
        msg.add_attachment(
            path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name
        )
    return msg


def _add_memory_attachment(msg: EmailMessage, item: MemoryAttachment) -> None:
    if item.mime_type == "message/rfc822":  # an attached email, kept as a message
        inner = BytesParser(policy=policy.SMTP).parsebytes(item.content)
        msg.add_attachment(inner, filename=item.name)
        return
    maintype, _, subtype = item.mime_type.partition("/")
    msg.add_attachment(
        item.content, maintype=maintype, subtype=subtype or "octet-stream",
        filename=item.name,
    )  # fmt: skip


def envelope_recipients(draft: Draft) -> list[str]:
    """Bare addresses of to, cc and bcc, each once (case-insensitive)."""
    seen: set[str] = set()
    result: list[str] = []
    for _, address in getaddresses([*draft.to, *draft.cc, *draft.bcc]):
        if address and address.lower() not in seen:
            seen.add(address.lower())
            result.append(address)
    return result


def attachment_summary(draft: Draft) -> list[tuple[str, int]]:
    """``(file name, size in bytes)`` of each attachment."""
    files = [(item.name, len(item.content)) for item in draft.forwarded]
    return files + [(path.name, path.stat().st_size) for path in draft.attach]
