"""Message actions: list, delete (to Trash or for good), move."""

import imaplib
from collections.abc import Callable, Sequence
from datetime import date
from typing import final

from umail.errors import NotFound, Refused
from umail.imap import client, content_search, locate, messages
from umail.imap.messages import Message, SortField, SortOrder, Status
from umail.models import (
    MessageDeletionPlan,
    MessageLocation,
    MessageSummary,
    MoveResult,
    RawMessage,
    SearchPlan,
)
from umail.search.query import parse_query
from umail.services.connection import Connections
from umail.services.translate import translated

__all__ = ["MessageService", "SortField", "SortOrder", "Status"]


def _summaries(
    conn: imaplib.IMAP4,
    folder: str,
    found: Sequence[Message],
    *,
    with_locations: bool = True,
) -> tuple[MessageSummary, ...]:
    """Summaries of ``found``, each with the real folders it is in.

    With ``with_locations`` false the folders are not looked up (that takes extra
    IMAP requests) and the summaries do not say where the messages are.

    In a real folder, that is the folder itself. In a view such as All Mail, the
    folders are looked up by Message-ID (see :mod:`umail.imap.locate`).
    """
    if not found:
        return ()
    located = (
        locate.locate_messages(conn, folder, [m.uid for m in found])
        if with_locations
        else None
    )
    summaries: list[MessageSummary] = []
    for message in found:
        places: tuple[MessageLocation, ...] | None
        if not with_locations:
            places = None
        elif located is None:
            places = (MessageLocation(folder),)
        else:
            places = tuple(
                MessageLocation(loc.folder, loc.uid) for loc in located[message.uid]
            )
        summaries.append(
            MessageSummary(
                message.uid,
                message.received,
                message.subject,
                message.sender,
                message.unread,
                tuple(message.attachments),
                places,
                message.unsubscribable,
            )
        )
    return tuple(summaries)


def _unique(uids: Sequence[int]) -> list[int]:
    return list(dict.fromkeys(uids))  # drop duplicates, keep the given order


@final
class MessageService:
    def __init__(self, connections: Connections) -> None:
        self._connections = connections

    def list(
        self,
        folder: str,
        status: Status,
        limit: int | None,
        sort_by: SortField = SortField.DATE,
        order: SortOrder = SortOrder.DESC,
        after: date | None = None,
        before: date | None = None,
        *,
        with_locations: bool = True,
    ) -> tuple[MessageSummary, ...]:
        """Messages of ``folder`` with the given status, sorted (newest first by
        default); ``limit`` keeps the first that many of the sorted messages.

        ``after`` (inclusive) and ``before`` (exclusive) keep the messages received
        in that range of days; they apply before sorting and limiting. Without
        ``with_locations`` the folders of the messages are not looked up.
        """
        with translated(), self._connections.open() as conn:
            found = messages.search_messages(
                conn,
                folder,
                status,
                limit,
                sort_by=sort_by,
                order=order,
                after=after,
                before=before,
            )
            return _summaries(conn, folder, found, with_locations=with_locations)

    def check_term(self, term: str) -> None:
        """Refuse a term that makes no sense (``InvalidInput``), without connecting."""
        with translated():
            parse_query(term)

    def prepare_search(self, term: str, folder: str | None) -> SearchPlan:
        """Understand ``term`` and decide where to search.

        Without ``folder`` that is the one the server marks ``\\All``. Raises
        ``InvalidInput`` for a term that makes no sense, and ``NotFound`` if there is
        no such folder, before anything is searched.
        """
        with translated():
            query = parse_query(term)
        if folder is None:
            with translated(), self._connections.open() as conn:
                folder = messages.find_all_folder(conn)
        return SearchPlan(folder, query.text, query)

    def search(
        self,
        plan: SearchPlan,
        limit: int | None,
        sort_by: SortField = SortField.DATE,
        order: SortOrder = SortOrder.DESC,
        after: date | None = None,
        before: date | None = None,
        progress: Callable[[int, int], None] | None = None,
        *,
        with_locations: bool = True,
    ) -> tuple[MessageSummary, ...]:
        """The messages of the planned folder that match the planned term.

        Sorted like :meth:`list`, with the same ``limit`` and date range.
        ``progress(done, total)`` is called as the messages are looked at. Without
        ``with_locations`` the folders of the messages are not looked up.
        """
        with translated(), self._connections.open() as conn:
            found = content_search.search_content(
                conn,
                plan.folder,
                plan.query,
                limit,
                sort_by=sort_by,
                order=order,
                after=after,
                before=before,
                progress=progress,
            )
            return _summaries(conn, plan.folder, found, with_locations=with_locations)

    def plan_deletion(
        self, folder: str, uids: Sequence[int], *, hard: bool
    ) -> MessageDeletionPlan:
        """What deleting ``uids`` would do. Changes nothing.

        Raises ``NotFound`` for a missing UID and ``Refused`` when the messages
        are already in Trash and ``hard`` is not set.
        """
        wanted = _unique(uids)
        with translated(), self._connections.open() as conn:
            found = messages.get_messages(conn, folder, wanted)
            trash: str | None = None
            if not hard:
                trash = messages.find_trash_folder(conn)
                if trash == folder:
                    raise Refused(
                        f"The messages are already in {trash!r}; "
                        + "use --hard to delete them permanently"
                    )
            summaries = _summaries(conn, folder, found)
        return MessageDeletionPlan(folder, summaries, trash)

    def delete(self, plan: MessageDeletionPlan) -> None:
        """Carry out ``plan``: move to Trash, or expunge when permanent."""
        uids = list(plan.uids)
        with translated(), self._connections.open() as conn:
            messages.open_folder(conn, plan.folder, readonly=False)
            if plan.destination is None:
                messages.delete_messages(conn, uids)
            else:
                messages.move_messages(conn, uids, plan.destination)

    def move(self, folder: str, uids: Sequence[int], destination: str) -> MoveResult:
        """Move ``uids`` to the existing folder ``destination`` (``/`` path)."""
        wanted = _unique(uids)
        with translated(), self._connections.open() as conn:
            target = client.find_folder(conn, destination)
            _ = messages.get_messages(conn, folder, wanted)  # checks every UID
            if target.casefold() == folder.casefold():
                raise Refused(f"The messages are already in {target}")
            messages.move_messages(conn, wanted, target)
        return MoveResult(folder, destination, tuple(wanted))

    def fetch(self, folder: str, uid: int) -> RawMessage:
        """The message as stored; it is not marked as read."""
        with translated(), self._connections.open() as conn:
            data = messages.fetch_raw_message(conn, folder, uid)
        return RawMessage(folder, uid, data)

    def mark_answered(self, folder: str, uid: int) -> None:
        with translated(), self._connections.open() as conn:
            messages.mark_answered(conn, folder, uid)

    def mark_unread(self, folder: str, uid: int) -> None:
        with translated(), self._connections.open() as conn:
            messages.mark_unseen(conn, folder, uid)

    def special_folder(self, flag: str, label: str) -> str:
        """The folder the server marks with ``flag``, written with ``/``.

        ``label`` names it in the error raised when there is none.
        """
        with translated(), self._connections.open() as conn:
            found = messages.find_special_folder(conn, flag)
        if found is None:
            raise NotFound(f"No folder is marked as {label} on this server")
        return client.shown_path(found)

    def mark_read(self, folder: str, uid: int) -> None:
        with translated(), self._connections.open() as conn:
            messages.mark_seen(conn, folder, uid)
