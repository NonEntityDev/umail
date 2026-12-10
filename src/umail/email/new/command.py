"""``umail email new``: write a Markdown message in the editor and send it."""

from pathlib import Path
from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.compose.draft import Draft
from umail.context import AppContext
from umail.email.compose_flow import compose_and_send, with_options
from umail.views.mailbox import show_mailbox

_BLANK = Draft(to=(), cc=(), bcc=(), subject="", attach=(), body="")


@handled
def new(
    ctx: typer.Context,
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
    subject: Annotated[str, typer.Option("--subject", help="Subject line.")] = "",
    attach: Annotated[
        list[Path] | None,
        typer.Option("--attach", help="File to attach; repeatable."),
    ] = None,
) -> None:
    """Write a new message in $EDITOR and send it after you confirm.

    The editor opens a Markdown note whose frontmatter holds to, cc, bcc,
    subject and attach (each a list, except subject), filled from the
    options; write the message below it in Markdown. It is sent as plain text
    (the Markdown) plus HTML. When the editor closes you see a summary and
    must confirm; there is no way to skip that. Close the editor without
    changes, or with an empty message, to cancel.
    """
    initial = with_options(
        _BLANK, to=to, cc=cc, bcc=bcc, subject=subject, attach=attach
    )
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    compose_and_send(services, initial)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("new")(new)
