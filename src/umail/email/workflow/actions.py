"""What can be done with the message the workflow is on.

An action takes the session and the message and returns whether the workflow
moves on to the next one. A failure is raised as a :class:`MailboxError`.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from umail.boundary import show_error
from umail.compose.draft import Draft, DraftError, check_attachment
from umail.email.compose_flow import Outcome, with_options
from umail.email.forward_flow import send_forward
from umail.email.reply_flow import send_reply
from umail.email.unsubscribe_flow import show_unsubscribe_link
from umail.errors import MailboxError, Refused
from umail.models import MessageSummary
from umail.prompts import ask, ask_path
from umail.render.markdown import format_size
from umail.services.container import Services
from umail.services.folders import match_folders
from umail.views import messages as view
from umail.views import workflow as workflow_view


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
    except BaseException:  # also Ctrl-C: the next run lists unread mail only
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


def unsubscribe(session: Session, message: MessageSummary) -> bool:
    """Show the unsubscribe link; the message stays, for another action."""
    show_unsubscribe_link(session.services, session.folder, message.uid)
    return False


def move(session: Session, message: MessageSummary) -> bool:
    targets = session.services.folders.move_targets(session.folder)
    chosen = _choose(targets)
    if chosen is None:
        return False
    return move_to(session, message.uid, chosen)


def _choose(targets: tuple[str, ...]) -> str | None:
    """The folder picked by typing part of its name; ``None`` to go back."""
    while True:
        typed = ask("Move to:")
        if not typed:
            return None
        if typed == "?":
            workflow_view.show_folders(targets)
            continue
        found = match_folders(typed, targets)
        if len(found) == 1:
            return found[0]
        if found:
            return _pick(found)
        workflow_view.show_no_match(typed)


def _pick(found: tuple[str, ...]) -> str | None:
    workflow_view.show_choices(found)
    while True:
        typed = ask(f"Folder [1-{len(found)}]:")
        if not typed:
            return None
        if typed.isdecimal() and 1 <= int(typed) <= len(found):
            return found[int(typed) - 1]


def reply(session: Session, message: MessageSummary) -> bool:
    uid = message.uid
    to_sender, to_all = session.services.outbox.prepare_replies(session.folder, uid)
    initial: Draft | None = to_sender
    if (to_sender.to, to_sender.cc) != (to_all.to, to_all.cc):
        initial = _sender_or_all(to_sender, to_all)
    if initial is None:
        return False
    files = _ask_attachments()
    if files is None:
        return False
    initial = with_options(
        initial, to=None, cc=None, bcc=None, subject="", attach=files
    )
    outcome = send_reply(session.services, session.folder, uid, initial)
    return _after_writing(session, uid, outcome)


def _sender_or_all(to_sender: Draft, to_all: Draft) -> Draft | None:
    """The draft the user picks; ``None`` to go back."""
    while True:
        choice = ask("Reply to (s)ender or (a)ll? [s]")
        if choice is None:
            return None
        if choice.lower() in ("", "s"):
            return to_sender
        if choice.lower() == "a":
            return to_all


def forward(session: Session, message: MessageSummary) -> bool:
    preparation = session.services.outbox.prepare_forward(
        session.folder, message.uid, as_attachment=False, keep_attachments=True
    )
    files = _ask_attachments()
    if files is None:
        return False
    outcome = send_forward(session.services, preparation, attach=files)
    return _after_writing(session, message.uid, outcome)


def _ask_attachments() -> list[Path] | None:
    """The files to attach, typed one per line; ``None`` to go back."""
    files: list[Path] = []
    while True:
        typed = ask_path("Attach file (Enter to continue):")
        if typed is None:
            return None
        if not typed:
            return files
        try:
            path = check_attachment(_unquoted(typed))
        except DraftError as e:
            workflow_view.show_attachment_refused(str(e))
            continue
        files.append(path)
        workflow_view.show_attached(path.name, format_size(path.stat().st_size))


def _unquoted(typed: str) -> str:
    """``typed`` without the quotes a terminal puts around a dropped file."""
    for quote in ("'", '"'):
        if len(typed) > 1 and typed.startswith(quote) and typed.endswith(quote):
            return typed[1:-1]
    return typed


def _after_writing(session: Session, uid: int, outcome: Outcome) -> bool:
    """Mark the original as read once something was sent or saved, and move on."""
    if outcome is Outcome.ABANDONED:
        return False
    try:
        session.services.messages.mark_read(session.folder, uid)
    except MailboxError as e:
        show_error(str(e))  # the message is out: going back could send it twice
    return True
