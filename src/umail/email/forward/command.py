"""``umail email forward``: forward a message, inline or as an attachment."""

from pathlib import Path
from typing import Annotated, cast

import typer

from umail.compose.forward import build_forward
from umail.context import AppContext, fail
from umail.email.new.command import compose_and_send, with_options
from umail.imap import messages
from umail.infra.console import err


def forward(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email search`)."),
    ],
    to: Annotated[
        list[str] | None,
        typer.Option("--to", help="Recipient; repeat it or separate with commas."),
    ] = None,
    cc: Annotated[
        list[str] | None, typer.Option("--cc", help="Copy recipient; repeatable.")
    ] = None,
    bcc: Annotated[
        list[str] | None,
        typer.Option("--bcc", help="Hidden copy recipient; repeatable."),
    ] = None,
    subject: Annotated[
        str, typer.Option("--subject", help="Subject (default: Fwd: original).")
    ] = "",
    attach: Annotated[
        list[Path] | None,
        typer.Option("--attach", help="Extra file to attach; repeatable."),
    ] = None,
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the message.")
    ] = "INBOX",
    as_attachment: Annotated[
        bool,
        typer.Option(
            "--as-attachment", help="Attach the whole message as .eml, not inline."
        ),
    ] = False,
    no_attachments: Annotated[
        bool,
        typer.Option(
            "--no-attachments", help="Do not re-attach the original's attachments."
        ),
    ] = False,
) -> None:
    """Forward a message: edit it in $EDITOR, confirm, send.

    Like `email new`, but the note starts with the original message quoted under
    a "Forwarded message" header, the subject is "Fwd: ..." and the original's
    attachments are re-attached. Write your recipients in `to` and your comment
    above the quoted text. The original is read without marking it as read.
    """
    if as_attachment and no_attachments:
        fail("--no-attachments cannot be used with --as-attachment")
    app_ctx = cast(AppContext, ctx.obj)
    with app_ctx.imap_session() as conn:
        raw = messages.fetch_raw_message(conn, folder, uid)

    result = build_forward(
        raw, as_attachment=as_attachment, keep_attachments=not no_attachments
    )
    for name in result.skipped:
        err.print(
            f"Warning: attachment {name} could not be decoded and is not forwarded.",
            markup=False,
            soft_wrap=True,
        )
    initial = with_options(
        result.draft, to=to, cc=cc, bcc=bcc, subject=subject, attach=attach
    )
    compose_and_send(app_ctx, initial)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("forward")(forward)
