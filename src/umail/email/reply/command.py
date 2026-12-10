"""``umail email reply``: answer a message."""

from pathlib import Path
from typing import Annotated, cast

import typer

from umail.compose.reply import build_reply
from umail.context import AppContext
from umail.email.new.command import compose_and_send, with_options
from umail.imap import messages
from umail.infra.console import err, out


def reply(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email search`)."),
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
    app_ctx = cast(AppContext, ctx.obj)
    with app_ctx.imap_session() as conn:
        raw = messages.fetch_raw_message(conn, folder, uid)

    config = app_ctx.load_config()
    own = list(dict.fromkeys([config.smtp.email, config.imap.email]))
    base = build_reply(raw, reply_all=reply_all, quote=not no_quote, own=own)
    initial = with_options(base, to=to, cc=cc, bcc=bcc, subject=subject, attach=attach)

    def mark_answered() -> None:
        try:
            with app_ctx.imap_session() as conn:
                messages.mark_answered(conn, folder, uid)
        except typer.Exit:  # the reason was already printed by the session
            err.print(
                f"Warning: the reply was sent, but message {uid} "
                + "could not be marked as answered."
            )
        else:
            out.print(f"Marked message {uid} as answered.")

    compose_and_send(app_ctx, initial, on_sent=mark_answered)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("reply")(reply)
