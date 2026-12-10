"""``umail attachment save``: write one attachment of a message to disk."""

import os
from pathlib import Path
from typing import Annotated, cast

import typer

from umail.context import AppContext, fail
from umail.imap import messages
from umail.infra.console import out
from umail.render import markdown
from umail.render.markdown import Attachment


def save_attachment(
    ctx: typer.Context,
    uid: Annotated[
        int,
        typer.Argument(min=1, help="UID of the message (see `umail email search`)."),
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
    with cast(AppContext, ctx.obj).imap_session() as conn:
        raw = messages.fetch_raw_message(conn, folder, uid)

    attachment = _choose(markdown.list_attachments(raw), uid, name, index)
    if attachment.content is None:
        fail(f"Attachment {attachment.name} could not be decoded")

    path = _destination(target.expanduser(), attachment.name)
    _write(path, attachment.content, force)
    size = markdown.format_size(len(attachment.content))
    out.print(f"Saved {attachment.name} ({size}) to {path}", soft_wrap=True)


def _choose(
    attachments: list[Attachment], uid: int, name: str, index: int | None
) -> Attachment:
    if not attachments:
        fail(f"Message {uid} has no attachments")
    wanted = " ".join(name.split())
    matches = [n for n, a in enumerate(attachments, 1) if a.name == wanted]

    if index is not None:
        if index > len(attachments):
            fail(f"Message {uid} has no attachment {index} (it has {len(attachments)})")
        found = attachments[index - 1]
        if found.name != wanted:
            fail(f"Attachment {index} is named {found.name}, not {wanted}")
        return found
    if not matches:
        names = ", ".join(a.name for a in attachments)
        fail(f"No attachment named {wanted} in message {uid}. It has: {names}")
    if len(matches) > 1:
        numbers = ", ".join(str(n) for n in matches)
        fail(
            f"{len(matches)} attachments are named {wanted} (numbers {numbers}); "
            + "choose one with --index"
        )
    return attachments[matches[0] - 1]


def _destination(target: Path, attachment_name: str) -> Path:
    """Where to write: inside ``target`` if it is a directory, else ``target``."""
    if target.is_dir():
        # The name comes from the email, so keep only its last path component.
        safe = Path(attachment_name.replace("\\", "/")).name
        if safe in ("", ".", ".."):
            fail(
                f"The attachment has no usable file name ({attachment_name}); "
                + "give the path of the new file as target"
            )
        return target / safe
    parent = target.parent
    if not parent.is_dir():
        fail(f"The directory {parent} does not exist")
    return target


def _write(path: Path, content: bytes, force: bool) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW
    flags |= os.O_TRUNC if force else os.O_EXCL
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError:
        fail(f"{path} already exists; use --force to overwrite it")
    except OSError as e:
        reason = "it is a symbolic link" if path.is_symlink() else e.strerror
        fail(f"Cannot write {path}: {reason}")
    try:
        with os.fdopen(fd, "wb") as f:
            _ = f.write(content)
    except OSError as e:
        fail(f"Cannot write {path}: {e.strerror}")


def register(app: typer.Typer) -> None:
    """Attach the command to ``app``."""
    app.command("save")(save_attachment)
