"""How the workflow's header, menu and notices are shown."""

from collections.abc import Sequence

from rich.text import Text

from umail.infra.console import err, out
from umail.models import MessageSummary

POSITION_STYLE = "cyan"
MENU = "(r)eply  (f)orward  (m)ove  s(p)am  (d)elete  (u)nsubscribe  (s)kip  (q)uit"


def _plain(text: str) -> str:
    """``text`` on one line, without control characters (it comes from the mail)."""
    return "".join(c for c in " ".join(text.split()) if c.isprintable())


def show_header(position: int, total: int, message: MessageSummary) -> None:
    out.print()
    text = Text.assemble(
        (f"[{position}/{total}]", POSITION_STYLE),
        f" UID {message.uid} · {_plain(message.sender)} · {_plain(message.subject)}",
    )
    out.print(text, soft_wrap=True)


def show_menu() -> None:
    out.print(Text(MENU), soft_wrap=True)


def show_folders(folders: Sequence[str]) -> None:
    for name in folders:
        out.print(name, markup=False, soft_wrap=True)


def show_choices(folders: Sequence[str]) -> None:
    for number, name in enumerate(folders, start=1):
        out.print(f"{number}  {name}", markup=False, soft_wrap=True)


def show_no_match(typed: str) -> None:
    out.print(f"No folder matches {typed}.", markup=False, soft_wrap=True)


def show_attached(name: str, size: str) -> None:
    out.print(f"  Added {_plain(name)} ({size})", markup=False, soft_wrap=True)


def show_attachment_refused(reason: str) -> None:
    out.print(f"  {reason}", markup=False, soft_wrap=True)


def show_no_unread(folder: str) -> None:
    out.print(f"No unread messages in {folder}.", markup=False, soft_wrap=True)


def show_finished(*, limit_reached: bool) -> None:
    out.print()
    out.print("Limit reached." if limit_reached else "No more unread messages.")


def show_stopped() -> None:
    out.print("Stopped.")


def show_gone(uid: int, folder: str) -> None:
    out.print(f"Message {uid} is no longer in {folder}.", markup=False, soft_wrap=True)


def show_opening_raw(uid: int) -> None:
    err.print(
        f"Warning: message {uid} could not be converted to Markdown; "
        + "opening the original.",
        soft_wrap=True,
    )
