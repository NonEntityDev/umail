"""Immutable data transfer objects returned by the services."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from umail.compose.draft import Draft
from umail.search.query import Query


@dataclass(frozen=True)
class FolderInfo:
    """A mailbox folder as the server lists it."""

    name: str
    delimiter: str | None
    flags: tuple[str, ...]


@dataclass(frozen=True)
class FolderToDelete:
    """A folder that a deletion plan would remove."""

    name: str
    """The server's name for the folder."""
    shown: str
    """The name written with ``/`` between levels."""
    messages: int


@dataclass(frozen=True)
class FolderRenameResult:
    """A folder renamed or moved; names are written with ``/`` between levels."""

    source: str
    target: str
    created: tuple[str, ...]
    """Missing parents of the target that were created, outermost first."""
    subfolders: int
    """How many subfolders moved along with the folder."""


@dataclass(frozen=True)
class FolderDeletionPlan:
    """What deleting a folder would remove, deepest folders first."""

    folders: tuple[FolderToDelete, ...]

    @property
    def total_messages(self) -> int:
        return sum(f.messages for f in self.folders)


@dataclass(frozen=True)
class MessageLocation:
    """A folder a message is stored in (written with ``/`` between levels)."""

    folder: str
    uid: int | None = None
    """The message's UID in that folder, when it differs from the one listed."""


@dataclass(frozen=True)
class MessageSummary:
    """The headline facts of a message. ``uid`` is unique within its folder."""

    uid: int
    received: datetime
    subject: str
    sender: str
    unread: bool = False
    attachments: tuple[tuple[str, int], ...] = ()
    """Attachments as ``(mime type, count)`` pairs, most frequent first."""
    locations: tuple[MessageLocation, ...] | None = None
    """The folders the message is stored in, which may be none that could be
    found; ``None`` if that was not looked into."""
    unsubscribable: bool = False
    """Whether it has a ``List-Unsubscribe`` header."""


@dataclass(frozen=True)
class SearchPlan:
    """What is about to be searched: where, and for what."""

    folder: str
    term: str
    """The search term as typed (trimmed)."""
    query: Query = field(repr=False, compare=False)


@dataclass(frozen=True)
class MessageDeletionPlan:
    """Messages about to be deleted; ``destination`` is ``None`` for permanent."""

    folder: str
    messages: tuple[MessageSummary, ...]
    destination: str | None

    @property
    def uids(self) -> tuple[int, ...]:
        return tuple(m.uid for m in self.messages)


@dataclass(frozen=True)
class MoveResult:
    """Messages moved to ``destination`` (the folder as the user wrote it)."""

    folder: str
    destination: str
    uids: tuple[int, ...]


@dataclass(frozen=True)
class AttachmentInfo:
    """An attachment as listed: ``number`` counts from 1 in the message."""

    number: int
    name: str
    mime_type: str
    size: int | None


@dataclass(frozen=True)
class AttachmentContent:
    """A decoded attachment."""

    info: AttachmentInfo
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class RawMessage:
    """A message exactly as the server stores it."""

    folder: str
    uid: int
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class Identity:
    """Who the messages are sent as (``From``), from the configuration."""

    name: str
    email: str


@dataclass(frozen=True)
class SendReceipt:
    """A message accepted by the SMTP server."""

    recipients: tuple[str, ...]


@dataclass(frozen=True)
class ForwardPreparation:
    """A draft for forwarding a message, and the attachments left out of it."""

    draft: Draft
    skipped: tuple[str, ...]


class LinkSource(StrEnum):
    """Where unsubscribe links were found."""

    HEADER = "header"
    BODY = "body"


@dataclass(frozen=True)
class UnsubscribeInfo:
    """The unsubscribe links of one message."""

    uid: int
    sender: str
    subject: str
    links: tuple[str, ...] = ()
    source: LinkSource | None = None
    """``None`` exactly when there are no links."""
