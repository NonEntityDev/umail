"""How composing and sending are shown."""

import contextlib
from collections.abc import Generator, Sequence

from rich import box
from rich.table import Table
from rich.text import Text

from umail.compose.draft import Draft
from umail.infra.console import err, out
from umail.models import Identity, SendReceipt
from umail.render.markdown import format_size
from umail.views.panel import listing_panel


def show_nothing_changed() -> None:
    out.print("Nothing to send: the message was not changed.")


def show_empty_message() -> None:
    out.print("Nothing to send: the message is empty.")


FROM_STYLE = "purple"
TO_STYLE = "yellow"
CC_STYLE = "cyan"
BCC_STYLE = "red"
SUBJECT_STYLE = "green"
ATTACHMENTS_STYLE = "bright_black"


def summary_rows(
    identity: Identity, draft: Draft, attachments: Sequence[tuple[str, int]]
) -> list[tuple[str, str, str]]:
    """``(label, value, style)`` of each line of the summary, in display order."""
    rows = [
        ("From", f"{identity.name} <{identity.email}>", FROM_STYLE),
        ("To", ", ".join(draft.to), TO_STYLE),
    ]
    if draft.cc:
        rows.append(("Cc", ", ".join(draft.cc), CC_STYLE))
    if draft.bcc:
        rows.append(("Bcc", ", ".join(draft.bcc), BCC_STYLE))
    rows.append(("Subject", draft.subject or "(no subject)", SUBJECT_STYLE))
    if draft.attach or draft.forwarded:
        files = [f"{n} ({format_size(s)})" for n, s in attachments]
        rows.append(("Attachments", ", ".join(files), ATTACHMENTS_STYLE))
    return rows


def render_send_summary(
    identity: Identity, draft: Draft, attachments: Sequence[tuple[str, int]]
) -> Table:
    """The message about to be sent, laid out like a search result."""
    table = Table(
        "Field",
        "Value",
        box=box.SIMPLE_HEAD,
        show_edge=False,
        pad_edge=False,
        header_style="bold cyan",
    )
    for label, value, style in summary_rows(identity, draft, attachments):
        # Text objects, so [markup] in names and subjects is shown literally
        table.add_row(Text(label, style=style), Text(value, style=style))
    return table


def show_review_intro() -> None:
    out.print("Sending email. Please review and confirm.")
    out.print()


def show_send_summary(
    identity: Identity, draft: Draft, attachments: Sequence[tuple[str, int]]
) -> None:
    table = render_send_summary(identity, draft, attachments)
    out.print(listing_panel(table, "Review before sending"))
    out.print()


@contextlib.contextmanager
def sending() -> Generator[None]:
    """Show ``Sending email...`` (with a spinner on a terminal) while it runs."""
    out.print()
    if out.is_terminal:
        with out.status("Sending email...", spinner="dots"):
            yield
    else:
        out.print("Sending email...")
        yield


def show_saved_to_drafts(folder: str) -> None:
    out.print(f"Saved to {folder}. Not sent.", markup=False)


def show_sent(receipt: SendReceipt) -> None:
    count = len(receipt.recipients)
    out.print(f"Message sent to {count} recipient{'' if count == 1 else 's'}.")


def show_skipped_attachments(names: Sequence[str]) -> None:
    for name in names:
        err.print(
            f"Warning: attachment {name} could not be decoded and is not forwarded.",
            markup=False,
            soft_wrap=True,
        )


def show_marked_answered(uid: int) -> None:
    out.print(f"Marked message {uid} as answered.")


def show_answer_warning(uid: int) -> None:
    err.print(
        f"Warning: the reply was sent, but message {uid} "
        + "could not be marked as answered."
    )
