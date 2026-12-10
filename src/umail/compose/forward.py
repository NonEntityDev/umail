"""Turning a received message into the draft of a forward."""

import re
from dataclasses import dataclass

from umail.compose.draft import Draft, MemoryAttachment
from umail.render import markdown

_FORWARD_PREFIX = re.compile(r"^\s*(?:fwd?)\s*:", re.IGNORECASE)
_UNSAFE_FILENAME_CHARS = re.compile(r'[\x00-\x1f/\\:*?"<>|]')
MAX_FILENAME_LENGTH = 80
ATTACHED_BODY = "See the attached message.\n"


@dataclass(frozen=True)
class ForwardDraft:
    draft: Draft
    skipped: list[str]
    """Names of attachments that could not be decoded and are not forwarded."""


def forward_subject(subject: str) -> str:
    """``Fwd: subject``, without stacking prefixes on a forwarded subject."""
    subject = subject.strip()
    if _FORWARD_PREFIX.match(subject):
        return subject
    return f"Fwd: {subject}".strip()


def build_forward(
    raw: bytes, *, as_attachment: bool, keep_attachments: bool
) -> ForwardDraft:
    """The draft that forwards ``raw``; the recipients are left empty.

    Inline (the default) quotes the original text under a header and, unless
    ``keep_attachments`` is false, re-attaches its attachments. With
    ``as_attachment`` the whole message is attached as ``.eml`` instead.
    """
    original = markdown.read_message(raw)
    subject = forward_subject(original.subject)
    if as_attachment:
        name = _safe_stem(original.subject) + ".eml"
        return ForwardDraft(
            Draft(
                to=(),
                cc=(),
                bcc=(),
                subject=subject,
                attach=(),
                body=ATTACHED_BODY,
                forwarded=(MemoryAttachment(name, "message/rfc822", raw),),
            ),
            skipped=[],
        )

    forwarded: list[MemoryAttachment] = []
    skipped: list[str] = []
    if keep_attachments:
        for attachment in original.attachments:
            if attachment.content is None:
                skipped.append(attachment.name)
            else:
                forwarded.append(
                    MemoryAttachment(
                        attachment.name, attachment.mime_type, attachment.content
                    )
                )
    return ForwardDraft(
        Draft(
            to=(),
            cc=(),
            bcc=(),
            subject=subject,
            attach=(),
            body="\n" + _quote(original),
            forwarded=tuple(forwarded),
        ),
        skipped,
    )


def _quote(original: markdown.ReadMessage) -> str:
    lines = ["---------- Forwarded message ----------"]
    if original.sender:
        lines.append(f"From: {original.sender}")
    if original.date is not None:
        lines.append(f"Date: {original.date:%Y-%m-%d %H:%M}")
    if original.subject:
        lines.append(f"Subject: {original.subject}")
    if original.to:
        lines.append(f"To: {', '.join(original.to)}")
    if original.cc:
        lines.append(f"Cc: {', '.join(original.cc)}")
    if original.body.strip():
        lines.append("")
        lines.extend(original.body.splitlines())
    return "".join(f"> {line}\n" if line else ">\n" for line in lines)


def _safe_stem(subject: str) -> str:
    stem = _UNSAFE_FILENAME_CHARS.sub("", subject)
    stem = " ".join(stem.split()).strip(". ")[:MAX_FILENAME_LENGTH].strip(". ")
    return stem or "message"
