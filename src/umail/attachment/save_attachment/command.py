"""``umail attachment save``: write one attachment of a message to disk."""

from pathlib import Path
from typing import Annotated, cast

import typer

from umail.boundary import handled
from umail.context import AppContext
from umail.errors import InvalidInput
from umail.infra.files import write_private
from umail.views import attachments as view
from umail.views.mailbox import show_mailbox


@handled
def save_attachment(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email list`)."),
    ],
    name: Annotated[
        str, typer.Argument(help="Name of the attachment (see `attachment list`).")
    ],
    target: Annotated[
        Path,
        typer.Argument(
            help="A directory (the file keeps its name) or the path of the new file."
        ),
    ],
    folder: Annotated[
        str, typer.Option("--folder", "-f", help="Folder that holds the message.")
    ] = "INBOX",
    index: Annotated[
        int | None,
        typer.Option(
            "--index",
            min=1,
            help="Number from `attachment list`, to choose between equal names.",
        ),
    ] = None,
    force: Annotated[
        bool, typer.Option("--force", help="Overwrite an existing file.")
    ] = False,
) -> None:
    """Save the attachment called NAME of message UID to TARGET.

    A file is never overwritten unless --force is given, and is created readable
    only by you. The message is read without marking it as read.
    """
    services = cast(AppContext, ctx.obj).services()
    show_mailbox(services.credentials.config().mailbox)
    attachment = services.attachments.fetch(folder, uid, name, index)

    path = resolve_destination(target.expanduser(), attachment.info.name)
    _write(path, attachment.data, force)
    view.show_saved(attachment, path)


def resolve_destination(target: Path, attachment_name: str) -> Path:
    """Where to write: inside ``target`` if it is a directory, else ``target``."""
    if target.is_dir():
        # The name comes from the email, so keep only its last path component.
        safe = Path(attachment_name.replace("\\", "/")).name
        if safe in ("", ".", ".."):
            raise InvalidInput(
                f"The attachment has no usable file name ({attachment_name}); "
                + "give the path of the new file as target"
            )
        return target / safe
    parent = target.parent
    if not parent.is_dir():
        raise InvalidInput(f"The directory {parent} does not exist")
    return target


def _write(path: Path, content: bytes, force: bool) -> None:
    try:
        write_private(path, content, overwrite=force)
    except FileExistsError:
        raise InvalidInput(
            f"{path} already exists; use --force to overwrite it"
        ) from None
    except OSError as e:
        reason = "it is a symbolic link" if path.is_symlink() else e.strerror
        raise InvalidInput(f"Cannot write {path}: {reason}") from e


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("save")(save_attachment)
