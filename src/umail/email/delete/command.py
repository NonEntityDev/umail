"""``umail email delete``: move a message to Trash, or delete it for good."""

from typing import Annotated, cast

import typer
from rich.prompt import Confirm

from umail.context import AppContext, fail
from umail.email.search.command import format_message
from umail.imap import messages
from umail.infra.console import err, out


def delete(
    ctx: typer.Context,
    uids: Annotated[
        list[int],
        typer.Argument(min=1, help="UIDs of the messages (see `umail email search`)."),
    ],
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the messages.")
    ] = "INBOX",
    hard: Annotated[
        bool,
        typer.Option("--hard", help="Delete permanently instead of moving to Trash."),
    ] = False,
    force: Annotated[
        bool, typer.Option("--force", help="Do not ask for confirmation.")
    ] = False,
) -> None:
    """Move messages to Trash (or delete them with --hard), after confirming.

    Every message is shown first and you are asked once to confirm, unless
    --force is given. If any UID does not exist, nothing is changed.
    """
    wanted = list(dict.fromkeys(uids))  # drop duplicates, keep the given order
    with cast(AppContext, ctx.obj).imap_session() as conn:
        found = messages.get_messages(conn, folder, wanted)

        trash: str | None = None
        if not hard:
            trash = messages.find_trash_folder(conn)
            if trash == folder:
                fail(
                    f"The messages are already in {trash!r}; "
                    + "use --hard to delete them permanently"
                )

        for message in found:
            out.print(format_message(message), soft_wrap=True)

        many = len(wanted) > 1
        these = f"these {len(wanted)} messages" if many else "this message"
        question = (
            f"Permanently delete {these}?"
            if trash is None
            else f"Move {these} to {trash}?"
        )
        if not force and not Confirm.ask(question, console=out, default=False):
            err.print("Aborted. Nothing was changed.")
            raise typer.Exit(code=1)

        what = (
            f"{len(wanted)} messages ({_join(wanted)})"
            if many
            else f"message {wanted[0]}"
        )
        if trash is None:
            messages.delete_messages(conn, wanted)
            result = f"Permanently deleted {what} from {folder}."
        else:
            messages.move_messages(conn, wanted, trash)
            result = f"Moved {what} from {folder} to {trash}."
    out.print(result, soft_wrap=True)


def _join(uids: list[int]) -> str:
    return ", ".join(map(str, uids))


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("delete")(delete)
