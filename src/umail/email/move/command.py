"""``umail email move``: move messages to another folder."""

from typing import Annotated, cast

import typer

from umail.context import AppContext, fail
from umail.imap import client, messages
from umail.infra.console import out


def move(
    ctx: typer.Context,
    uids: Annotated[
        list[int],
        typer.Argument(min=1, help="UIDs of the messages (see `umail email search`)."),
    ],
    destination: Annotated[
        str,
        typer.Argument(
            help="Folder to move to, with / between levels, e.g. Folders/Receipts."
        ),
    ],
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the messages.")
    ] = "INBOX",
) -> None:
    """Move one or more messages to another (existing) folder.

    Write UIDs first and the destination last: `umail email move 12 13 Work`.
    Nothing is changed if the destination does not exist (create it with
    `umail folder create`) or if any UID does not exist. The messages get new
    UIDs in the destination.
    """
    wanted = list(dict.fromkeys(uids))  # drop duplicates, keep the given order
    with cast(AppContext, ctx.obj).imap_session() as conn:
        try:
            target = client.find_folder(conn, destination)
            _ = messages.get_messages(conn, folder, wanted)  # checks every UID
            if target.casefold() == folder.casefold():
                fail(f"The messages are already in {target}")
            messages.move_messages(conn, wanted, target)
        except client.ImapError as e:
            fail(str(e))

    what = (
        f"{len(wanted)} messages ({', '.join(map(str, wanted))})"
        if len(wanted) > 1
        else f"message {wanted[0]}"
    )
    out.print(
        f"Moved {what} from {folder} to {destination}.", soft_wrap=True, markup=False
    )


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("move")(move)
