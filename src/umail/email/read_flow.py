"""Opening a message in the editor, shared by ``email read`` and ``workflow``."""

import logging
from enum import StrEnum

from umail.errors import InvalidInput, MailboxError
from umail.infra import editor
from umail.render import markdown

logger = logging.getLogger(__name__)


class Format(StrEnum):
    FRONTMATTER = "frontmatter"
    RAW = "raw"


def open_message(raw: bytes, uid: int, folder: str, output_format: Format) -> None:
    """Show the message read-only in the editor and wait until it closes.

    Raises :class:`InvalidInput` if it cannot be rendered in that format, and a
    plain :class:`MailboxError` if the editor fails. Nothing is marked as read.
    """
    data, filename = raw, f"{uid}.eml"
    if output_format is Format.FRONTMATTER:
        try:
            rendered = markdown.render(raw, uid=uid, folder=folder)
        except Exception as e:  # untrusted input must never crash the viewer
            logger.debug("Could not render message %d", uid, exc_info=True)
            raise InvalidInput(
                f"Could not convert message {uid} to Markdown ({e}); try --format raw"
            ) from e
        data, filename = rendered.markdown.encode("utf-8"), rendered.filename

    try:
        editor.open_in_editor(data, filename)
    except editor.EditorError as e:
        raise MailboxError(str(e)) from e
