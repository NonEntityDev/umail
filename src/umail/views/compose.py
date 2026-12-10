"""How composing and sending are shown."""

from collections.abc import Sequence

from rich.text import Text

from umail.compose.draft import Draft
from umail.infra.console import err, out
from umail.models import Identity, SendReceipt
from umail.render.markdown import format_size


def show_nothing_changed() -> None:
    out.print("Nothing to send: the message was not changed.")


def show_empty_message() -> None:
    out.print("Nothing to send: the message is empty.")


def summary_rows(
    identity: Identity, draft: Draft, attachments: Sequence[tuple[str, int]]
) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = [("From", f"{identity.name} <{identity.email}>")]
    rows.append(("To", ", ".join(draft.to)))
    if draft.cc:
        rows.append(("Cc", ", ".join(draft.cc)))
    if draft.bcc:
        rows.append(("Bcc", ", ".join(draft.bcc)))
    rows.append(("Subject", draft.subject or "(no subject)"))
    if draft.attach or draft.forwarded:
        files = [f"{n} ({format_size(s)})" for n, s in attachments]
        rows.append(("Attachments", ", ".join(files)))
    return rows


def show_send_summary(
    identity: Identity, draft: Draft, attachments: Sequence[tuple[str, int]]
) -> None:
    rows = summary_rows(identity, draft, attachments)
    width = max(len(label) for label, _ in rows) + 1
    for label, value in rows:
        line = Text(f"{label + ':':<{width}} ", style="bold")
        line.append(value, style="")  # a Text, so [markup] in values is literal
        out.print(line)


def show_not_sent() -> None:
    out.print("Message not sent.")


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
