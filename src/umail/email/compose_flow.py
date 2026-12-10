"""The compose flow shared by ``email new``, ``forward`` and ``reply``.

Edit a draft in the editor until it is valid, show a summary, ask for
confirmation (never skippable), then send. Declining saves a draft on the server;
if that or the sending fails, the text is kept in a local file.
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from enum import StrEnum
from pathlib import Path

from umail.compose.draft import (
    Draft,
    DraftError,
    add_error_banner,
    parse,
    render_template,
    split_addresses,
)
from umail.compose.message import attachment_summary
from umail.errors import InvalidInput, MailboxError, SendFailed
from umail.infra import editor
from umail.infra.drafts import save_draft
from umail.prompts import confirm
from umail.services.container import Services
from umail.views import compose as view

logger = logging.getLogger(__name__)

FILENAME = "new-message.md"


class Outcome(StrEnum):
    """What became of a message that was being written."""

    SENT = "sent"
    SAVED = "saved"
    """Not sent: stored in the server's Drafts folder."""
    ABANDONED = "abandoned"
    """The note was left unchanged or empty; nothing is kept."""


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
            to=(*base.to, *split_addresses(to or [])),
            cc=(*base.cc, *split_addresses(cc or [])),
            bcc=(*base.bcc, *split_addresses(bcc or [])),
            subject=" ".join(subject.split()) or base.subject,
            attach=(*base.attach, *(p.expanduser() for p in attach or [])),
        )
    except DraftError as e:
        raise InvalidInput(str(e)) from e


def compose_and_send(
    services: Services, initial: Draft, on_sent: Callable[[], None] | None = None
) -> Outcome:
    """Edit ``initial`` in the editor, ask for confirmation and send it.

    ``on_sent`` runs after a successful send (e.g. to flag the original).
    Declining the confirmation saves the message as a draft.
    """
    outbox = services.outbox
    identity = outbox.identity()

    text, draft = _edit(render_template(initial))
    if draft is None:
        return Outcome.ABANDONED
    # These are not part of the note, so they are carried over from the start.
    draft = replace(
        draft,
        forwarded=initial.forwarded,
        in_reply_to=initial.in_reply_to,
        references=initial.references,
    )

    view.show_review_intro()
    view.show_send_summary(identity, draft, attachment_summary(draft))
    try:
        confirmed = confirm("Send this message?")
    except (EOFError, KeyboardInterrupt) as e:  # no answer: keep what was written
        stopped = MailboxError("Not sent")
        raise MailboxError(_kept_locally(stopped, draft, text)) from e
    if not confirmed:
        _save_draft(services, draft, text)
        return Outcome.SAVED

    try:
        with view.sending():
            receipt = outbox.send(draft)
    except SendFailed as e:
        raise SendFailed(_kept_locally(e, draft, text)) from e
    view.show_sent(receipt)
    if on_sent is not None:
        on_sent()
    return Outcome.SENT


def _save_draft(services: Services, draft: Draft, text: str) -> None:
    """Store ``draft`` on the server, or ``text`` in a local file if that fails."""
    try:
        folder = services.outbox.save_to_drafts(draft)
    except MailboxError as e:
        raise type(e)(_kept_locally(e, draft, text)) from e
    view.show_saved_to_drafts(folder)


def _kept_locally(error: MailboxError, draft: Draft, text: str) -> str:
    """Write ``text`` to a local file; returns the error message saying where."""
    path = save_draft(text)
    note = (
        " (attachments of a forwarded message are not saved in it)"
        if draft.forwarded
        else ""
    )
    return f"{error}. Your message was saved to {path}{note}"


def _edit(template: str) -> tuple[str, Draft | None]:
    """Edit until the text is a valid draft; ``None`` means cancelled."""
    text = template
    while True:
        try:
            edited = editor.edit_in_editor(text.encode("utf-8"), FILENAME)
        except editor.EditorError as e:
            raise MailboxError(f"{e}. Nothing was sent.") from e
        try:
            edited_text = edited.decode("utf-8")
        except UnicodeDecodeError:  # keep what was written, marking the bad bytes
            text = add_error_banner(
                edited.decode("utf-8", errors="replace"),
                "The file must be saved as UTF-8",
            )
            continue

        if not edited_text.strip() or edited_text.strip() == text.strip():
            view.show_nothing_changed()
            return edited_text, None
        try:
            draft = parse(edited_text)
        except DraftError as e:
            logger.debug("Invalid draft: %s", e)
            text = add_error_banner(edited_text, str(e))
            continue
        if not draft.body:
            view.show_empty_message()
            return edited_text, None
        return edited_text, draft
