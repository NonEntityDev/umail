"""``umail email new``: write a Markdown message in the editor and send it."""

import logging
import os
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Annotated, cast

import typer
from rich.prompt import Confirm
from rich.text import Text

from umail.compose.draft import (
    Draft,
    DraftError,
    add_error_banner,
    parse,
    render_template,
    split_addresses,
)
from umail.compose.message import (
    attachment_summary,
    build_message,
    envelope_recipients,
)
from umail.context import AppContext, fail
from umail.infra import editor
from umail.infra.console import out
from umail.render.markdown import format_size
from umail.smtp import client

logger = logging.getLogger(__name__)

FILENAME = "new-message.md"
PLACEHOLDER_EMAIL = "you@example.com"  # from the `config init` template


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
    compose_and_send(cast(AppContext, ctx.obj), initial)


_BLANK = Draft(to=[], cc=[], bcc=[], subject="", attach=[], body="")


def with_options(
    base: Draft,
    *,
    to: list[str] | None,
    cc: list[str] | None,
    bcc: list[str] | None,
    subject: str,
    attach: list[Path] | None,
) -> Draft:
    """``base`` with the command line options applied (an invalid one fails)."""
    try:
        return replace(
            base,
            to=[*base.to, *split_addresses(to or [])],
            cc=[*base.cc, *split_addresses(cc or [])],
            bcc=[*base.bcc, *split_addresses(bcc or [])],
            subject=" ".join(subject.split()) or base.subject,
            attach=[*base.attach, *(p.expanduser() for p in attach or [])],
        )
    except DraftError as e:
        fail(str(e))


def compose_and_send(
    app_ctx: AppContext, initial: Draft, on_sent: Callable[[], None] | None = None
) -> None:
    """Edit ``initial`` in the editor, ask for confirmation and send it.

    ``on_sent`` runs after a successful send (e.g. to flag the original).
    """
    config = app_ctx.load_config()
    if config.smtp.email == PLACEHOLDER_EMAIL:
        fail(
            "The smtp section of the configuration still has the placeholder "
            + f"address {PLACEHOLDER_EMAIL}. Set smtp.name and smtp.email to your own."
        )

    text, draft = _edit(render_template(initial))
    if draft is None:
        return
    # These are not part of the note, so they are carried over from the start.
    draft = replace(
        draft,
        forwarded=initial.forwarded,
        in_reply_to=initial.in_reply_to,
        references=initial.references,
    )

    _print_summary(config.smtp.name, config.smtp.email, draft)
    if not Confirm.ask("Send this message?", console=out, default=False):
        out.print("Message not sent.")
        return

    message = build_message(draft, config.smtp)
    recipients = envelope_recipients(draft)
    try:
        client.send(config.smtp, message, recipients)
    except client.SendError as e:
        path = _save_draft(text)
        note = (
            " (attachments of a forwarded message are not saved in it)"
            if draft.forwarded
            else ""
        )
        fail(f"{e}. Your message was saved to {path}{note}")
    count = len(recipients)
    out.print(f"Message sent to {count} recipient{'' if count == 1 else 's'}.")
    if on_sent is not None:
        on_sent()


def _edit(template: str) -> tuple[str, Draft | None]:
    """Edit until the text is a valid draft; ``None`` means cancelled."""
    text = template
    while True:
        try:
            edited = editor.edit_in_editor(text.encode("utf-8"), FILENAME)
        except editor.EditorError as e:
            fail(f"{e}. Nothing was sent.")
        try:
            edited_text = edited.decode("utf-8")
        except UnicodeDecodeError:  # keep what was written, marking the bad bytes
            text = add_error_banner(
                edited.decode("utf-8", errors="replace"),
                "The file must be saved as UTF-8",
            )
            continue

        if not edited_text.strip() or edited_text.strip() == text.strip():
            out.print("Nothing to send: the message was not changed.")
            return edited_text, None
        try:
            draft = parse(edited_text)
        except DraftError as e:
            logger.debug("Invalid draft: %s", e)
            text = add_error_banner(edited_text, str(e))
            continue
        if not draft.body:
            out.print("Nothing to send: the message is empty.")
            return edited_text, None
        return edited_text, draft


def _print_summary(name: str, email: str, draft: Draft) -> None:
    rows: list[tuple[str, str]] = [("From", f"{name} <{email}>")]
    rows.append(("To", ", ".join(draft.to)))
    if draft.cc:
        rows.append(("Cc", ", ".join(draft.cc)))
    if draft.bcc:
        rows.append(("Bcc", ", ".join(draft.bcc)))
    rows.append(("Subject", draft.subject or "(no subject)"))
    if draft.attach or draft.forwarded:
        files = [f"{n} ({format_size(s)})" for n, s in attachment_summary(draft)]
        rows.append(("Attachments", ", ".join(files)))
    width = max(len(label) for label, _ in rows) + 1
    for label, value in rows:
        line = Text(f"{label + ':':<{width}} ", style="bold")
        line.append(value, style="")  # a Text, so [markup] in values is literal
        out.print(line)


def _save_draft(text: str) -> Path:
    """Keep the message after a failed send, readable only by the user."""
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    directory = cache / "umail"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = directory / f"draft-{stamp}.md"
    counter = 1
    while path.exists():
        counter += 1
        path = directory / f"draft-{stamp}-{counter}.md"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        _ = f.write(text)
    return path


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("new")(new)
