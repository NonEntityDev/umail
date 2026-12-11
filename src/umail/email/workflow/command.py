"""``umail email workflow``: go through the unread messages, one action each."""

from typing import Annotated, cast

import typer

from umail.boundary import handled, show_error
from umail.context import AppContext
from umail.email.read_flow import Format, open_message
from umail.email.workflow import actions
from umail.errors import InvalidInput, MailboxError, NotFound
from umail.models import MessageSummary
from umail.prompts import ask
from umail.services.messages import Status
from umail.views import workflow as view
from umail.views.mailbox import show_mailbox

ACTIONS: dict[str, actions.Action] = {
    "r": actions.reply,
    "f": actions.forward,
    "m": actions.move,
    "d": actions.delete,
    "p": actions.spam,
    "u": actions.unsubscribe,
}


@handled
def workflow(
    ctx: typer.Context,
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder to go through.")
    ] = "INBOX",
    limit: Annotated[
        int | None,
        typer.Option(
            "--limit",
            "-n",
            min=1,
            help="Show at most this many messages, skipped ones included.",
            show_default="no limit",
        ),
    ] = None,
) -> None:
    """Go through the unread messages of a folder, newest first.

    Each message opens in $EDITOR. When you close it, choose what to do with it:
    (r)eply, (f)orward, (m)ove to a folder, s(p)am, (d)elete (to Trash),
    (u)nsubscribe, (s)kip or (q)uit. After an action the next message opens. A
    message you act on is marked as read; one you skip, or quit on, stays unread.
    (u)nsubscribe only shows the link and returns to the choices.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)

    listed = services.messages.list(folder, Status.UNREAD, limit, with_locations=False)
    if not listed:
        view.show_no_unread(folder)
        return

    session = actions.Session(services, folder)
    for position, message in enumerate(listed, start=1):
        if not _handle(session, message, position, len(listed)):
            view.show_stopped()
            return
    view.show_finished(limit_reached=limit == len(listed))


def _handle(
    session: actions.Session, message: MessageSummary, position: int, total: int
) -> bool:
    """Show one message and act on it; ``False`` to end the run."""
    view.show_header(position, total, message)
    if not _open(session, message.uid):
        return True

    while True:
        view.show_header(position, total, message)
        view.show_menu()
        choice = ask(">")
        if choice is None or choice.lower() == "q":
            return False
        if choice.lower() == "s":
            return True
        action = ACTIONS.get(choice.lower())
        if action is None:
            continue
        try:
            if action(session, message):
                return True
        except MailboxError as e:
            show_error(str(e))


def _open(session: actions.Session, uid: int) -> bool:
    """Open the message in the editor; ``False`` if it is no longer there."""
    # not marked as read here: that is for the action to do
    try:
        raw = session.services.messages.fetch(session.folder, uid).data
    except NotFound:
        view.show_gone(uid, session.folder)
        return False
    try:
        open_message(raw, uid, session.folder, Format.FRONTMATTER)
    except InvalidInput:
        view.show_opening_raw(uid)
        open_message(raw, uid, session.folder, Format.RAW)
    return True


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("workflow")(workflow)
