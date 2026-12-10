"""Attachment actions: list and fetch (not write: that is the command's job)."""

from typing import final

from umail.errors import InvalidInput, NotFound
from umail.imap import messages
from umail.models import AttachmentContent, AttachmentInfo
from umail.render import markdown
from umail.render.markdown import Attachment
from umail.services.connection import Connections
from umail.services.translate import translated


def _info(number: int, attachment: Attachment) -> AttachmentInfo:
    return AttachmentInfo(
        number, attachment.name, attachment.mime_type, attachment.size
    )


@final
class AttachmentService:
    def __init__(self, connections: Connections) -> None:
        self._connections = connections

    def _load(self, folder: str, uid: int) -> list[Attachment]:
        with translated(), self._connections.open() as conn:
            raw = messages.fetch_raw_message(conn, folder, uid)
        return markdown.list_attachments(raw)

    def list(self, folder: str, uid: int) -> tuple[AttachmentInfo, ...]:
        """The attachments of a message (read without marking it as read)."""
        found = self._load(folder, uid)
        return tuple(_info(n, a) for n, a in enumerate(found, start=1))

    def fetch(
        self, folder: str, uid: int, name: str, index: int | None
    ) -> AttachmentContent:
        """The attachment called ``name``; ``index`` tells equal names apart."""
        found = self._load(folder, uid)
        number = _choose(found, uid, name, index)
        attachment = found[number - 1]
        if attachment.content is None:
            raise InvalidInput(f"Attachment {attachment.name} could not be decoded")
        return AttachmentContent(_info(number, attachment), attachment.content)


def _choose(
    attachments: list[Attachment], uid: int, name: str, index: int | None
) -> int:
    """The 1-based number of the wanted attachment."""
    if not attachments:
        raise NotFound(f"Message {uid} has no attachments")
    wanted = " ".join(name.split())
    matches = [n for n, a in enumerate(attachments, 1) if a.name == wanted]

    if index is not None:
        if index > len(attachments):
            raise NotFound(
                f"Message {uid} has no attachment {index} (it has {len(attachments)})"
            )
        found = attachments[index - 1]
        if found.name != wanted:
            raise InvalidInput(
                f"Attachment {index} is named {found.name}, not {wanted}"
            )
        return index
    if not matches:
        names = ", ".join(a.name for a in attachments)
        raise NotFound(
            f"No attachment named {wanted} in message {uid}. It has: {names}"
        )
    if len(matches) > 1:
        numbers = ", ".join(str(n) for n in matches)
        raise InvalidInput(
            f"{len(matches)} attachments are named {wanted} (numbers {numbers}); "
            + "choose one with --index"
        )
    return matches[0]
