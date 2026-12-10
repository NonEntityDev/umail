"""``umail email reply``: answer a message."""

from pathlib import Path
from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.email.compose_flow import with_options
from umail.email.reply_flow import send_reply
from umail.views.mailbox import show_mailbox


@handled
def reply(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email list`)."),
    ],
    reply_all: Annotated[
        bool,
        typer.Option("--all", help="Also copy everyone else on the message."),
    ] = False,
    no_quote: Annotated[
        bool, typer.Option("--no-quote", help="Do not include the original text.")
    ] = False,
    to: Annotated[
        list[str] | None,
        typer.Option(
            "--to", help="Extra recipient; repeat it or separate with commas."
        ),
    ] = None,
    cc: Annotated[
        list[str] | None, typer.Option("--cc", help="Copy recipient; repeatable.")
    ] = None,
    bcc: Annotated[
        list[str] | None,
        typer.Option("--bcc", help="Hidden copy recipient; repeatable."),
    ] = None,
    subject: Annotated[
        str, typer.Option("--subject", help="Subject (default: Re: original).")
    ] = "",
    attach: Annotated[
        list[Path] | None,
        typer.Option("--attach", help="File to attach; repeatable."),
    ] = None,
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the message.")
    ] = "INBOX",
) -> None:
    """Reply to a message: edit it in $EDITOR, confirm, send.

    Like `email new`, but the note starts with the recipient and subject taken
    from the message and the original quoted below your cursor. With --all
    everyone else on the message is copied too (never yourself). The reply is
    threaded with the original (In-Reply-To and References), and after a
    successful send the original is marked as answered and read.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    base = services.outbox.prepare_reply(
        folder, uid, reply_all=reply_all, quote=not no_quote
    )
    initial = with_options(base, to=to, cc=cc, bcc=bcc, subject=subject, attach=attach)

    _ = send_reply(services, folder, uid, initial)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("reply")(reply)
