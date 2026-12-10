"""What can be done with the message the workflow is on.

An action takes the session and the message and returns whether the workflow
moves on to the next one. A failure is raised as a :class:`MailboxError`.
"""

from collections.abc import Callable
from dataclasses import dataclass

from umail.boundary import show_error
from umail.errors import MailboxError, Refused
from umail.models import MessageSummary
from umail.services.container import Services
from umail.views import messages as view


@dataclass(frozen=True)
class Session:
    services: Services
    folder: str
    """The folder whose unread messages are being gone through."""


type Action = Callable[[Session, MessageSummary], bool]


def move_to(session: Session, uid: int, destination: str) -> bool:
    """Mark the message as read and move it; unread again if the move fails."""
    service = session.services.messages
    # before the move: it keeps the flags and gives the message a new UID
    service.mark_read(session.folder, uid)
    try:
        result = service.move(session.folder, [uid], destination)
    except MailboxError:
        try:
            service.mark_unread(session.folder, uid)
        except MailboxError as e:
            show_error(str(e))
        raise
    view.show_moved(result)
    return True


def _move_to_special(session: Session, uid: int, flag: str, label: str) -> bool:
    destination = session.services.messages.special_folder(flag, label)
    if destination.casefold() == session.folder.casefold():
        raise Refused(f"The message is already in {destination}")
    return move_to(session, uid, destination)


def delete(session: Session, message: MessageSummary) -> bool:
    return _move_to_special(session, message.uid, "\\Trash", "Trash")


def spam(session: Session, message: MessageSummary) -> bool:
    return _move_to_special(session, message.uid, "\\Junk", "Junk")
