"""``umail email read``: open a message in the editor, then mark it as read."""

import logging
from enum import StrEnum
from typing import Annotated, cast

import typer

from umail.context import AppContext, fail
from umail.imap import messages
from umail.infra import editor
from umail.infra.console import out
from umail.render import markdown

logger = logging.getLogger(__name__)


class Format(StrEnum):
    FRONTMATTER = "frontmatter"
    RAW = "raw"


def read(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email search`)."),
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
    app_ctx = cast(AppContext, ctx.obj)

    # The connection is closed while the editor is open, so a long reading
    # session cannot outlive the server's idle timeout.
    with app_ctx.imap_session() as conn:
        raw = messages.fetch_raw_message(conn, folder, uid)

    data, filename = raw, f"{uid}.eml"
    if output_format is Format.FRONTMATTER:
        try:
            rendered = markdown.render(raw, uid=uid, folder=folder)
        except Exception as e:  # untrusted input must never crash the viewer
            logger.debug("Could not render message %d", uid, exc_info=True)
            fail(f"Could not convert message {uid} to Markdown ({e}); try --format raw")
        data, filename = rendered.markdown.encode("utf-8"), rendered.filename

    try:
        editor.open_in_editor(data, filename)
    except editor.EditorError as e:
        fail(f"{e}. Message {uid} was not marked as read.")

    if keep_unread:
        out.print(f"Message {uid} was not marked as read.")
        return

    with app_ctx.imap_session() as conn:
        messages.mark_seen(conn, folder, uid)
    out.print(f"Marked message {uid} as read.")


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("read")(read)
