"""``umail email read``: open a message in the editor, then mark it as read."""

from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.email.read_flow import Format, open_message
from umail.errors import InvalidInput, MailboxError
from umail.views import messages as view
from umail.views.mailbox import show_mailbox


@handled
def read(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email list`)."),
    ],
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the message.")
    ] = "INBOX",
    output_format: Annotated[
        Format,
        typer.Option(
            "--format",
            help="frontmatter: a Markdown note with YAML properties; raw: the .eml.",
        ),
    ] = Format.FRONTMATTER,
    keep_unread: Annotated[
        bool,
        typer.Option("--keep-unread", help="Do not mark the message as read."),
    ] = False,
) -> None:
    """Open a message in $EDITOR, then mark it as read.

    By default the message is shown as a Markdown note with YAML frontmatter
    (from, to, subject, date, ...), the body as text and a list of the
    attachments; use --format raw for the original .eml. The editor is
    $EDITOR (or $VISUAL, or vi). The file is a private, read-only temporary
    copy that is removed when the editor closes: save it elsewhere from the
    editor (for example :w path in Vim) to keep it. The message is marked as
    read only if the editor exits successfully.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)

    # No connection is open while the editor is, so a long reading session
    # cannot outlive the server's idle timeout.
    raw = services.messages.fetch(folder, uid).data

    try:
        open_message(raw, uid, folder, output_format)
    except InvalidInput:
        raise
    except MailboxError as e:
        raise MailboxError(f"{e}. Message {uid} was not marked as read.") from e

    if keep_unread:
        view.show_kept_unread(uid)
        return

    services.messages.mark_read(folder, uid)
    view.show_marked_read(uid)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("read")(read)
