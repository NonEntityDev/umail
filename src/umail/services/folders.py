"""Folder actions: list, create, delete."""

import builtins
from typing import final

from umail.errors import PartialFailure
from umail.imap import client
from umail.models import (
    FolderDeletionPlan,
    FolderInfo,
    FolderRenameResult,
    FolderToDelete,
)
from umail.services.connection import Connections
from umail.services.translate import translate, translated


@final
class FolderService:
    def __init__(self, connections: Connections) -> None:
        self._connections = connections

    def list(self) -> tuple[FolderInfo, ...]:
        """All folders, sorted by name (case-insensitive)."""
        with translated(), self._connections.open() as conn:
            found = client.list_folders(conn)
        ordered = sorted(found, key=lambda f: (f.name.casefold(), f.name))
        return tuple(FolderInfo(f.name, f.delimiter, tuple(f.flags)) for f in ordered)

    def create(self, path: str) -> tuple[str, ...]:
        """Create ``path`` and its missing parents; return the names created."""
        with translated(), self._connections.open() as conn:
            return tuple(client.create_folder(conn, path))

    def rename(self, source: str, target: str) -> FolderRenameResult:
        """Rename or move ``source`` to the new path ``target`` (both with ``/``).

        Subfolders and messages go along; missing parents of ``target`` are created.
        """
        with translated(), self._connections.open() as conn:
            done = client.rename_folder(conn, source, target)
        return FolderRenameResult(
            done.source, done.target, tuple(done.created), done.subfolders
        )

    def plan_deletion(self, path: str, *, recursive: bool) -> FolderDeletionPlan:
        """What deleting ``path`` would remove. Changes nothing."""
        with translated(), self._connections.open() as conn:
            planned = client.plan_folder_deletion(conn, path, recursive=recursive)
        return FolderDeletionPlan(
            tuple(FolderToDelete(f.name, f.shown, f.messages) for f in planned)
        )

    def delete(self, plan: FolderDeletionPlan) -> tuple[FolderToDelete, ...]:
        """Delete the planned folders in order.

        Raises :class:`PartialFailure` (``done`` = names deleted so far) if one fails.
        """
        done: builtins.list[FolderToDelete] = []
        with translated(), self._connections.open() as conn:
            for folder in plan.folders:
                try:
                    client.delete_folder(conn, folder.name, folder.shown)
                except client.ImapError as e:
                    names = ", ".join(f.shown for f in done)
                    after = (
                        f"Already deleted: {names}" if done else "Nothing was deleted"
                    )
                    raise PartialFailure(
                        f"{translate(e)}. {after}", tuple(f.shown for f in done)
                    ) from e
                done.append(folder)
        return tuple(done)
