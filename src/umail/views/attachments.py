"""How attachments are shown."""

from collections.abc import Sequence
from pathlib import Path

from rich.table import Table
from rich.text import Text

from umail.infra.console import out
from umail.models import AttachmentContent, AttachmentInfo
from umail.render import markdown
from umail.views.panel import listing_panel


def render_attachments(attachments: Sequence[AttachmentInfo]) -> Table:
    table = Table(box=None, pad_edge=False, header_style="bold")
    table.add_column("#", justify="right", style="dim")
    table.add_column("Name")
    table.add_column("Size", justify="right")
    table.add_column("Type")
    for attachment in attachments:
        size = "-" if attachment.size is None else markdown.format_size(attachment.size)
        table.add_row(
            str(attachment.number),
            Text(attachment.name),
            size,
            Text(attachment.mime_type, style="dim"),
        )
    return table


def show_attachments(uid: int, attachments: Sequence[AttachmentInfo]) -> None:
    if not attachments:
        out.print(f"Message {uid} has no attachments.")
        return
    count = len(attachments)
    found = f"{count} attachment{'' if count == 1 else 's'} found."
    out.print()
    out.print(listing_panel(render_attachments(attachments), "Attachments", found))


def show_saved(attachment: AttachmentContent, path: Path) -> None:
    size = markdown.format_size(len(attachment.data))
    out.print(f"Saved {attachment.info.name} ({size}) to {path}", soft_wrap=True)
