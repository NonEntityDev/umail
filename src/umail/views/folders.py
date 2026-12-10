"""How folders and folder deletions are shown."""

from collections.abc import Sequence

from rich import box
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from umail.imap.client import SPECIAL_USE_FLAGS
from umail.infra.console import err, out
from umail.models import (
    FolderDeletionPlan,
    FolderInfo,
    FolderRenameResult,
    FolderToDelete,
)

SUMMARY_STYLE = "bright_black"
FOLDER_STYLE = "purple"


def render_flags(flags: tuple[str, ...]) -> Text:
    """Flags, green for special-use ones and dim for the rest."""
    text = Text()
    for i, flag in enumerate(flags):
        if i:
            text.append(" ")
        style = "green" if flag.casefold() in SPECIAL_USE_FLAGS else "dim"
        text.append(flag, style=style)
    return text


def render_folders(folders: Sequence[FolderInfo]) -> Table:
    table = Table(
        "Name",
        "Flags",
        box=box.SIMPLE_HEAD,
        show_edge=False,
        pad_edge=False,
        header_style="bold cyan",
    )
    for folder in folders:
        table.add_row(Text(folder.name), render_flags(folder.flags))
    return table


def show_folders(folders: Sequence[FolderInfo]) -> None:
    if not folders:
        out.print("No folders found.")
        return
    panel = Panel(
        render_folders(folders),
        title="Folders",
        title_align="left",
        subtitle=Text(count_line(len(folders)), style=SUMMARY_STYLE),
        subtitle_align="right",
        border_style="dim",
    )
    out.print()
    out.print(panel)


def count_line(count: int) -> str:
    return f"{count} folder{'' if count == 1 else 's'} found."


def render_created(name: str) -> Text:
    return Text.assemble("Created folder ", (name, FOLDER_STYLE))


def show_created(names: Sequence[str]) -> None:
    for name in names:
        out.print(render_created(name), soft_wrap=True)


def render_renamed(result: FolderRenameResult) -> Text:
    text = Text.assemble(
        "Renamed folder ",
        (result.source, FOLDER_STYLE),
        " to ",
        (result.target, FOLDER_STYLE),
    )
    if result.subfolders:
        noun = "subfolder" if result.subfolders == 1 else "subfolders"
        text.append(f" (with {result.subfolders} {noun})")
    text.append(".")
    return text


def show_renamed(result: FolderRenameResult) -> None:
    show_created(result.created)
    out.print(render_renamed(result), soft_wrap=True)


def _messages(count: int) -> str:
    return f"{count} message{'' if count == 1 else 's'}"


def show_deletion_plan(plan: FolderDeletionPlan) -> None:
    folders = plan.folders
    total = plan.total_messages
    if len(folders) == 1:
        out.print(Text(f"Folder:   {folders[0].shown}"), soft_wrap=True)
        out.print(Text(f"Messages: {total}"))
    else:
        out.print("Folders to delete, deepest first:")
        for folder in folders:
            line = Text(f"  {folder.shown} ({_messages(folder.messages)})")
            out.print(line, soft_wrap=True)
    if total:
        out.print(
            "These messages will be deleted permanently (they do not go to Trash).",
            style="bold red",
        )
    else:
        out.print(
            "The folder is empty." if len(folders) == 1 else "The folders are empty."
        )


def deletion_question(plan: FolderDeletionPlan) -> str:
    if len(plan.folders) == 1:
        return "Delete this folder?"
    return (
        f"Delete these {len(plan.folders)} folders and "
        + f"their {plan.total_messages} messages?"
    )


def show_deleted(folders: Sequence[FolderToDelete]) -> None:
    for folder in folders:
        out.print(
            Text(f"Deleted folder {folder.shown} ({_messages(folder.messages)})"),
            soft_wrap=True,
        )


def show_aborted() -> None:
    err.print("Aborted. Nothing was changed.")
