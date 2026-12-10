"""Golden-output harness: runs the real CLI with only the lower layers faked.

The fakes replace functions of ``umail.imap.client``, ``umail.imap.messages``,
``umail.smtp.client`` and ``umail.infra.editor``. Commands (and, after the
service-layer refactor, services) reach the mailbox only through those, so the
same scenarios and expected files are valid before and after the refactor.

The expected files record what the program says (the text, in order), not how
it is laid out: colours never reach them, and runs of blanks, blank lines and
table rules are dropped, so a change of alignment or borders breaks nothing.
"""

import imaplib
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import SMTP, default
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, content, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client, content_search, locate, messages
from umail.imap.client import (
    Folder,
    FolderRename,
    FolderToDelete,
    ImapError,
    NotFoundError,
)
from umail.imap.locate import Location
from umail.imap.messages import Message, SortField, SortOrder, Status
from umail.infra import editor
from umail.search.query import Query
from umail.smtp import client as smtp_client

EXPECTED = Path(__file__).parent / "expected"
Edit = Callable[[str], str | bytes]


def make_raw(*, attachments: Sequence[tuple[str, bytes]] = ()) -> bytes:
    msg = EmailMessage(policy=SMTP)
    msg["From"] = '"Ludwig, Patricia" <patricia@x.com>'
    msg["To"] = "Andre <andre@example.com>, Bob <bob@x.com>"
    msg["Cc"] = "Carol <carol@x.com>"
    msg["Subject"] = "Take a look [now]"
    msg["Date"] = "Thu, 10 Dec 2026 00:42:11 +0000"
    msg["Message-ID"] = "<orig@x.com>"
    msg["References"] = "<root@x.com>"
    msg.set_content("Hi Andre,\nplease check\nthe numbers.\n\nPat")
    for name, data in attachments:
        msg.add_attachment(
            data, maintype="application", subtype="octet-stream", filename=name
        )
    return msg.as_bytes()


@final
@dataclass
class World:
    """What the faked mailbox contains and how it misbehaves."""

    folders: list[Folder] = field(
        default_factory=lambda: [
            Folder("INBOX", "/", ("\\HasNoChildren",)),
            Folder("Sent", "/", ("\\Sent",)),
            Folder("Trash", "/", ("\\Trash",)),
            Folder("Work", "/", ("\\HasChildren",)),
            Folder("Work/Clients", "/", ("\\HasNoChildren",)),
            Folder("Entrada ções", "/", ()),
        ]
    )
    found: list[Message] = field(
        default_factory=lambda: [
            Message(103, datetime(2026, 12, 10, 9, 30), "Newest", "a@x.com", True),
            Message(
                102,
                datetime(2026, 12, 9, 18, 5),
                "With files",
                "Bob <bob@x.com>",
                False,
                (("application/pdf", 2), ("application/zip", 1)),
                unsubscribable=True,
            ),
            Message(101, datetime(2026, 12, 8, 7, 0), "[bold]Old[/]", "c@x.com", False),
        ]
    )
    raw: bytes = field(default_factory=lambda: make_raw())
    create_result: list[str] | ImapError = field(default_factory=lambda: ["Work/New"])
    find_result: str | ImapError = "Work"
    plan: list[FolderToDelete] | ImapError = field(
        default_factory=lambda: [FolderToDelete("Old", "Old", 42)]
    )
    delete_fails_on: str | None = None
    rename_result: FolderRename | ImapError = field(
        default_factory=lambda: FolderRename("Work/Clients", "Archive/Clients", (), 0)
    )
    trash: str | ImapError = "Trash"
    all_folder: str | ImapError = "All Mail"
    where: dict[int, list[Location]] = field(default_factory=lambda: {})
    """Where the messages of All Mail really are (UID 10x: INBOX, UID x)."""
    mark_error: ImapError | None = None
    append_error: ImapError | None = None
    move_error: BaseException | None = None
    unmark_error: ImapError | None = None
    seen_error: ImapError | None = None
    gone: set[int] = field(default_factory=lambda: set[int]())
    """Messages that are listed but no longer there to be fetched."""
    editor_error: editor.EditorError | None = None
    send_error: smtp_client.SendError | None = None
    connect_error: ImapError | None = None
    edits: list[Edit] = field(default_factory=lambda: [])
    log: list[str] = field(default_factory=lambda: [])

    @property
    def known(self) -> set[int]:
        return {m.uid for m in self.found}


@final
class FakeConn:
    def logout(self) -> None:
        pass


def install(monkeypatch: pytest.MonkeyPatch, world: World) -> None:
    """Replace the lower-layer functions with fakes backed by ``world``."""
    conn = cast(imaplib.IMAP4, cast(object, FakeConn()))

    def connect(config: ServerConfig, _password: str) -> imaplib.IMAP4:
        if config.host != "imap.example.com":  # another mailbox than the usual one
            world.log.append(f"connect {config.host}")
        if world.connect_error:
            raise world.connect_error
        return conn

    def list_folders(_conn: imaplib.IMAP4) -> list[Folder]:
        return list(world.folders)

    def create_folder(_conn: imaplib.IMAP4, path: str) -> list[str]:
        world.log.append(f"create_folder {path}")
        if isinstance(world.create_result, ImapError):
            raise world.create_result
        return list(world.create_result)

    def find_folder(_conn: imaplib.IMAP4, path: str, *, hint: bool = True) -> str:
        del hint
        world.log.append(f"find_folder {path}")
        if isinstance(world.find_result, ImapError):
            raise world.find_result
        return world.find_result

    def plan(
        _conn: imaplib.IMAP4, path: str, *, recursive: bool
    ) -> list[FolderToDelete]:
        world.log.append(f"plan_folder_deletion {path} recursive={recursive}")
        if isinstance(world.plan, ImapError):
            raise world.plan
        return list(world.plan)

    def delete_folder(
        _conn: imaplib.IMAP4, name: str, shown: str | None = None
    ) -> None:
        if world.delete_fails_on == name:
            raise ImapError(f"Cannot delete {shown or name}: [INUSE] Mailbox is in use")
        world.log.append(f"delete_folder {name}")

    def search_messages(
        _conn: imaplib.IMAP4,
        folder: str,
        status: Status,
        limit: int | None,
        sender: str | None = None,
        sort_by: SortField = SortField.DATE,
        order: SortOrder = SortOrder.DESC,
        after: date | None = None,
        before: date | None = None,
    ) -> list[Message]:
        origin = "" if sender is None else f" from={sender}"
        world.log.append(
            f"search {folder} {status.value} limit={limit} "
            + f"sort={sort_by.value} {order.value}{origin}"
            + ("" if after is None else f" after={after}")
            + ("" if before is None else f" before={before}")
        )
        return list(world.found)[:limit]

    def get_messages(
        _conn: imaplib.IMAP4, folder: str, uids: list[int]
    ) -> list[Message]:
        world.log.append(f"get {folder} {uids}")
        missing = [u for u in uids if u not in world.known]
        if missing:
            listed = ", ".join(map(str, missing))
            raise ImapError(f"No message with UID {listed} in folder {folder!r}")
        by_uid = {m.uid: m for m in world.found}
        return [by_uid[u] for u in uids]

    def open_folder(_conn: imaplib.IMAP4, _folder: str, *, readonly: bool) -> None:
        del readonly

    def rename_folder(_conn: imaplib.IMAP4, source: str, target: str) -> FolderRename:
        world.log.append(f"rename_folder {source} -> {target}")
        if isinstance(world.rename_result, ImapError):
            raise world.rename_result
        return world.rename_result

    def locating(
        _conn: imaplib.IMAP4, folder: str, uids: list[int]
    ) -> dict[int, list[Location]] | None:
        world.log.append(f"locate {folder} {uids}")
        if folder != world.all_folder:
            return None
        return {u: world.where.get(u, [Location("INBOX", u - 90)]) for u in uids}

    def find_all(_conn: imaplib.IMAP4) -> str:
        if isinstance(world.all_folder, ImapError):
            raise world.all_folder
        return world.all_folder

    def search_content(
        _conn: imaplib.IMAP4,
        folder: str,
        query: Query,
        limit: int | None = None,
        sort_by: SortField = SortField.DATE,
        order: SortOrder = SortOrder.DESC,
        after: date | None = None,
        before: date | None = None,
        progress: Callable[[int, int], None] | None = None,
    ) -> list[Message]:
        which = "any" if query.field is None else query.field.value
        world.log.append(
            f"search_content {folder} field={which} value={query.value!r} "
            + f"limit={limit} sort={sort_by.value} {order.value}"
            + ("" if after is None else f" after={after}")
            + ("" if before is None else f" before={before}")
        )
        if progress is not None:
            progress(len(world.found), len(world.found))
        return list(world.found)[:limit]

    def find_trash(_conn: imaplib.IMAP4) -> str:
        if isinstance(world.trash, ImapError):
            raise world.trash
        return world.trash

    def move(_conn: imaplib.IMAP4, uids: list[int], destination: str) -> None:
        if world.move_error:
            raise world.move_error
        world.log.append(f"move {uids} -> {destination}")

    def delete(_conn: imaplib.IMAP4, uids: list[int]) -> None:
        world.log.append(f"delete {uids}")

    def fetch(_conn: imaplib.IMAP4, folder: str, uid: int) -> bytes:
        world.log.append(f"fetch {folder} {uid}")
        if uid in world.gone:
            raise NotFoundError(f"No message with UID {uid} in folder {folder!r}")
        return world.raw

    def mark_seen(_conn: imaplib.IMAP4, folder: str, uid: int) -> None:
        if world.seen_error:
            raise world.seen_error
        world.log.append(f"mark_seen {folder} {uid}")

    def mark_unseen(_conn: imaplib.IMAP4, folder: str, uid: int) -> None:
        if world.unmark_error:
            raise world.unmark_error
        world.log.append(f"mark_unseen {folder} {uid}")

    def mark_answered(_conn: imaplib.IMAP4, folder: str, uid: int) -> None:
        if world.mark_error:
            raise world.mark_error
        world.log.append(f"mark_answered {folder} {uid}")

    def append_message(
        _conn: imaplib.IMAP4, folder: str, data: bytes, flags: str
    ) -> None:
        if world.append_error:
            raise world.append_error
        saved = BytesParser(policy=default).parsebytes(data)
        world.log.append(f"--- appended to {folder} {flags} ---")
        for name in ("To", "Cc", "Bcc", "Subject"):
            value = cast(object, saved[name])
            if value is not None:
                world.log.append(f"{name}: {value}")

    def open_in_editor(data: bytes, filename: str) -> None:
        world.log.append(
            f"--- viewed {filename} ---\n{data.decode('utf-8', 'replace')}"
        )
        if world.editor_error:
            raise world.editor_error

    def edit_in_editor(initial: bytes, filename: str) -> bytes:
        text = initial.decode("utf-8")
        world.log.append(f"--- editor opened {filename} ---\n{text}")
        if world.editor_error:
            raise world.editor_error
        step: Edit = world.edits.pop(0) if world.edits else (lambda t: t)
        result = step(text)
        return result if isinstance(result, bytes) else result.encode("utf-8")

    def send(
        _server: ServerConfig,
        message: EmailMessage,
        recipients: Sequence[str],
        password: str | None = None,
    ) -> None:
        del password
        if world.send_error:
            raise world.send_error
        world.log.append(describe_sent(message, recipients))

    patches: list[tuple[object, str, object]] = [
        (client, "connect", connect),
        (client, "list_folders", list_folders),
        (messages, "list_folders", list_folders),
        (client, "create_folder", create_folder),
        (client, "find_folder", find_folder),
        (client, "plan_folder_deletion", plan),
        (client, "delete_folder", delete_folder),
        (client, "rename_folder", rename_folder),
        (messages, "search_messages", search_messages),
        (messages, "get_messages", get_messages),
        (messages, "open_folder", open_folder),
        (messages, "find_trash_folder", find_trash),
        (messages, "find_all_folder", find_all),
        (locate, "locate_messages", locating),
        (content_search, "search_content", search_content),
        (messages, "move_messages", move),
        (messages, "delete_messages", delete),
        (messages, "fetch_raw_message", fetch),
        (messages, "mark_seen", mark_seen),
        (messages, "mark_unseen", mark_unseen),
        (messages, "append_message", append_message),
        (messages, "mark_answered", mark_answered),
        (editor, "open_in_editor", open_in_editor),
        (editor, "edit_in_editor", edit_in_editor),
        (smtp_client, "send", send),
    ]
    for target, name, value in patches:
        monkeypatch.setattr(target, name, value)


def describe_sent(message: EmailMessage, recipients: Sequence[str]) -> str:
    """A stable description of a sent message (no Date, Message-ID or boundaries)."""
    lines = ["--- sent ---", f"envelope: {', '.join(recipients)}"]
    for name in ("From", "To", "Cc", "Subject", "In-Reply-To", "References"):
        value = cast(object, message[name])
        if value is not None:
            lines.append(f"{name}: {value}")
    plain = message.get_body(preferencelist=("plain",))
    html = message.get_body(preferencelist=("html",))
    if plain is not None:
        content = cast(object, cast(EmailMessage, plain).get_content())
        lines.append(f"plain:\n{content}")
    if html is not None:
        content = cast(object, cast(EmailMessage, html).get_content())
        lines.append(f"html:\n{content}")
    for part in message.iter_attachments():
        size = len(cast(bytes, part.get_payload(decode=True) or b""))
        lines.append(
            f"attachment: {part.get_filename()} {part.get_content_type()} {size}"
        )
    return "\n".join(lines)


_STAMP = re.compile(r"draft-\d{8}-\d{6}(-\d+)?\.md")


def normalise(text: str, tmp_path: Path) -> str:
    return _STAMP.sub("draft-<STAMP>.md", text.replace(str(tmp_path), "<TMP>"))


def run_scenario(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    world: World,
    args: Sequence[str],
    *,
    stdin: str = "",
    config: str = "valid",
) -> str:
    """Run ``umail <args>`` and return its canonical, comparable output."""
    install(monkeypatch, world)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("TZ", "UTC")
    if os.name == "posix":
        import time

        time.tzset()
    text = VALID
    if config == "two-mailboxes":
        text = VALID + VALID.replace("mailbox:", "work:", 1).replace(
            "imap.example.com", "imap.work.test"
        )
    if config == "bad-password-command":
        text = VALID.replace("echo secret", "/nonexistent/command")
    path = write_config(tmp_path, text)
    if config == "missing":
        path = tmp_path / "missing.yaml"
    formatted = [a.replace("{tmp}", str(tmp_path)) for a in args]
    result = CliRunner().invoke(app, ["--config", str(path), *formatted], input=stdin)
    parts = [
        f"exit: {result.exit_code}",
        "--- stdout ---",
        *content(result.stdout),  # what is said, not how it is laid out
        "--- stderr ---",
        *content(result.stderr),
    ]
    if world.log:
        parts += ["--- lower layers ---", *world.log]
    drafts = sorted((tmp_path / "cache" / "umail").glob("draft-*.md"))
    parts += [f"--- saved draft ---\n{d.read_text(encoding='utf-8')}" for d in drafts]
    return normalise("\n".join(parts) + "\n", tmp_path)


def assert_golden(name: str, text: str) -> None:
    path = EXPECTED / f"{name}.txt"
    if os.environ.get("UMAIL_UPDATE_GOLDEN"):
        _ = path.write_bytes(text.encode("utf-8"))  # bytes: keep \r\n of raw emails
    assert path.exists(), f"missing golden file {path}; run with UMAIL_UPDATE_GOLDEN=1"
    assert text == path.read_bytes().decode("utf-8")
