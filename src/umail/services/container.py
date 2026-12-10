"""The services a command works with, built lazily per command."""

from dataclasses import dataclass
from pathlib import Path

from umail.services.attachments import AttachmentService
from umail.services.connection import Connections
from umail.services.credentials import Credentials
from umail.services.folders import FolderService
from umail.services.messages import MessageService
from umail.services.outbox import OutboxService


@dataclass(frozen=True)
class Services:
    """Everything a command can ask for; nothing is loaded until it is used."""

    credentials: Credentials
    connections: Connections
    folders: FolderService
    messages: MessageService
    attachments: AttachmentService
    outbox: OutboxService


def build_services(config_path: Path, mailbox: str | None = None) -> Services:
    """Build the services; does not read the configuration."""
    credentials = Credentials(config_path, mailbox)
    connections = Connections(credentials)
    return Services(
        credentials,
        connections,
        FolderService(connections),
        MessageService(connections),
        AttachmentService(connections),
        OutboxService(connections),
    )
