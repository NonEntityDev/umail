"""``umail folder list``: list the IMAP folders of the account."""

from typing import cast

import typer
from rich.table import Table
from rich.text import Text

from umail.context import AppContext
from umail.imap import client
from umail.infra.console import out

# Special-use attributes (RFC 6154) are highlighted; other flags are dimmed.
SPECIAL_USE_FLAGS = frozenset(
    {
        "\\all",
        "\\archive",
        "\\drafts",
        "\\flagged",
        "\\important",
        "\\junk",
        "\\sent",
        "\\trash",
    }
)


def style_flags(flags: tuple[str, ...]) -> Text:
    """Render flags, green for special-use ones and dim for the rest."""
    text = Text()
    for i, flag in enumerate(flags):
        if i:
            text.append(" ")
        style = "green" if flag.casefold() in SPECIAL_USE_FLAGS else "dim"
        text.append(flag, style=style)
    return text


def list_folders(ctx: typer.Context) -> None:
    """List the folders of the IMAP account."""
    with cast(AppContext, ctx.obj).imap_session() as conn:
        folders = client.list_folders(conn)

    if not folders:
        out.print("No folders found.")
        return

    table = Table("Folder", "Flags", box=None, pad_edge=False, header_style="bold")
    for folder in sorted(folders, key=lambda f: (f.name.casefold(), f.name)):
        table.add_row(Text(folder.name), style_flags(folder.flags))
    out.print(table)


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("list")(list_folders)
