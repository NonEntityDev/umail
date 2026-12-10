"""``umail folder delete``: delete a folder and the messages in it."""

from typing import Annotated, cast

import typer
from rich.prompt import Confirm
from rich.text import Text

from umail.context import AppContext, fail
from umail.imap import client
from umail.infra.console import err, out


def delete_folder(
    ctx: typer.Context,
    path: Annotated[
        str, typer.Argument(help="Folder to delete; use / between levels.")
    ],
    recursive: Annotated[
        bool,
        typer.Option("--recursive", help="Also delete the subfolders of the folder."),
    ] = False,
    force: Annotated[
        bool, typer.Option("--force", help="Do not ask for confirmation.")
    ] = False,
) -> None:
    """Delete a folder, with every message in it, permanently.

    The messages do not go to Trash. Use `umail email move` first to keep any of
    them. INBOX and special folders (Trash, Sent, Drafts, ...) are refused, and
    so is a folder with subfolders unless --recursive is given.
    """
    with cast(AppContext, ctx.obj).imap_session() as conn:
        try:
            plan = client.plan_folder_deletion(conn, path, recursive=recursive)
        except client.ImapError as e:
            fail(str(e))

        _print_plan(plan)
        total = sum(f.messages for f in plan)
        question = (
            "Delete this folder?"
            if len(plan) == 1
            else f"Delete these {len(plan)} folders and their {total} messages?"
        )
        if not force and not Confirm.ask(question, console=out, default=False):
            err.print("Aborted. Nothing was changed.")
            raise typer.Exit(code=1)

        done: list[str] = []
        for folder in plan:
            try:
                client.delete_folder(conn, folder.name, folder.shown)
            except client.ImapError as e:
                after = (
                    f"Already deleted: {', '.join(done)}"
                    if done
                    else ("Nothing was deleted")
                )
                fail(f"{e}. {after}")
            done.append(folder.shown)
            out.print(
                Text(f"Deleted folder {folder.shown} ({_messages(folder.messages)})"),
                soft_wrap=True,
            )


def _messages(count: int) -> str:
    return f"{count} message{'' if count == 1 else 's'}"


def _print_plan(plan: list[client.FolderToDelete]) -> None:
    total = sum(f.messages for f in plan)
    if len(plan) == 1:
        out.print(Text(f"Folder:   {plan[0].shown}"), soft_wrap=True)
        out.print(Text(f"Messages: {total}"))
    else:
        out.print("Folders to delete, deepest first:")
        for folder in plan:
            line = Text(f"  {folder.shown} ({_messages(folder.messages)})")
            out.print(line, soft_wrap=True)
    if total:
        out.print(
            "These messages will be deleted permanently (they do not go to Trash).",
            style="bold red",
        )
    else:
        out.print(
            "The folder is empty." if len(plan) == 1 else "The folders are empty."
        )


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("delete")(delete_folder)
