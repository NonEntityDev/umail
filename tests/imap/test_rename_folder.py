import builtins
import imaplib
import logging
from typing import cast, final

import pytest

from umail.imap.client import (
    AlreadyExistsError,
    FolderRename,
    ImapError,
    InvalidNameError,
    NotFoundError,
    RefusedError,
    rename_folder,
)


@final
class FakeConn:
    """Knows folders (name -> flags) and records the commands it receives."""

    def __init__(self, folders: dict[str, str], delimiter: str = "/") -> None:
        self.delimiter = delimiter
        self.folders = folders
        self.commands: builtins.list[str] = []
        self.rename_reason: str | None = None
        self.refuse_unsubscribe = False
        self.refuse_subscribe = False

    def list(self) -> tuple[str, builtins.list[bytes]]:
        return "OK", [
            f'({flags}) "{self.delimiter}" "{name}"'.encode()
            for name, flags in self.folders.items()
        ]

    def create(self, mailbox: str) -> tuple[str, builtins.list[bytes]]:
        self.commands.append(f"CREATE {mailbox}")
        return "OK", [b"done"]

    def rename(self, old: str, new: str) -> tuple[str, builtins.list[bytes]]:
        self.commands.append(f"RENAME {old} {new}")
        if self.rename_reason:
            return "NO", [self.rename_reason.encode()]
        return "OK", [b"Rename completed"]

    def unsubscribe(self, mailbox: str) -> tuple[str, builtins.list[bytes]]:
        self.commands.append(f"UNSUBSCRIBE {mailbox}")
        return ("NO", [b"nope"]) if self.refuse_unsubscribe else ("OK", [b"done"])

    def subscribe(self, mailbox: str) -> tuple[str, builtins.list[bytes]]:
        self.commands.append(f"SUBSCRIBE {mailbox}")
        return ("NO", [b"nope"]) if self.refuse_subscribe else ("OK", [b"done"])


def run(conn: FakeConn, source: str, target: str) -> FolderRename:
    return rename_folder(cast(imaplib.IMAP4, cast(object, conn)), source, target)


def tree(**extra: str) -> FakeConn:
    folders = {
        "INBOX": "\\HasNoChildren",
        "Sent": "\\Sent",
        "Work": "\\HasChildren",
        "Work/Clients": "\\HasChildren",
        "Work/Clients/Acme": "\\HasNoChildren",
        "Work2": "\\HasNoChildren",
    }
    folders.update({k.replace("__", "/"): v for k, v in extra.items()})
    return FakeConn(folders)


def test_renames_a_folder_and_moves_its_subscription() -> None:
    conn = FakeConn({"INBOX": "", "Old": ""})

    result = run(conn, "Old", "New")

    assert result == FolderRename("Old", "New", (), 0)
    assert conn.commands == [
        'RENAME "Old" "New"',
        'UNSUBSCRIBE "Old"',
        'SUBSCRIBE "New"',
    ]


def test_moving_to_another_parent_is_a_rename_of_the_whole_path() -> None:
    conn = tree(Archive="\\HasNoChildren")

    result = run(conn, "Work/Clients/Acme", "Archive/Acme")

    assert result.source == "Work/Clients/Acme"
    assert result.target == "Archive/Acme"
    assert 'RENAME "Work/Clients/Acme" "Archive/Acme"' in conn.commands


def test_missing_parents_of_the_target_are_created_first() -> None:
    conn = tree()

    result = run(conn, "Work2", "Archive/2026/Work")

    assert result.created == ("Archive", "Archive/2026")
    assert conn.commands[:5] == [
        'CREATE "Archive"',
        'SUBSCRIBE "Archive"',
        'CREATE "Archive/2026"',
        'SUBSCRIBE "Archive/2026"',
        'RENAME "Work2" "Archive/2026/Work"',
    ]


def test_subfolders_travel_along_and_their_subscriptions_follow() -> None:
    conn = tree()

    result = run(conn, "Work/Clients", "Customers")

    assert result.subfolders == 1
    assert conn.commands == [
        'RENAME "Work/Clients" "Customers"',
        'UNSUBSCRIBE "Work/Clients"',
        'SUBSCRIBE "Customers"',
        'UNSUBSCRIBE "Work/Clients/Acme"',
        'SUBSCRIBE "Customers/Acme"',
    ]


def test_a_similarly_named_folder_is_not_a_subfolder() -> None:
    conn = tree()

    result = run(conn, "Work", "Jobs")

    assert result.subfolders == 2  # Work/Clients and Work/Clients/Acme, not Work2


def test_uses_the_server_delimiter() -> None:
    conn = FakeConn({"INBOX": "", "Work": "", "Work.Clients": ""}, delimiter=".")

    result = run(conn, "Work/Clients", "Archive/Clients")

    assert result.created == ("Archive",)
    assert 'RENAME "Work.Clients" "Archive.Clients"' in conn.commands


def test_non_ascii_names_are_encoded_on_the_wire() -> None:
    conn = FakeConn({"INBOX": "", "Faturação": ""})

    _ = run(conn, "Faturação", "Contas")

    assert conn.commands[0] == 'RENAME "Fatura&AOcA4w-o" "Contas"'


@pytest.mark.parametrize("source", ["INBOX", "inbox"])
def test_inbox_cannot_be_renamed(source: str) -> None:
    with pytest.raises(RefusedError, match="INBOX cannot be renamed"):
        _ = run(tree(), source, "Mail")


def test_special_folders_cannot_be_renamed() -> None:
    with pytest.raises(RefusedError, match=r"special folder \(\\Sent\)"):
        _ = run(tree(), "Sent", "Outbox")


def test_a_special_subfolder_blocks_the_rename_of_its_parent() -> None:
    conn = tree(Work__Trash="\\Trash")

    with pytest.raises(RefusedError, match="Work/Trash is a special folder"):
        _ = run(conn, "Work", "Jobs")
    assert conn.commands == []


def test_a_missing_source() -> None:
    with pytest.raises(NotFoundError, match="Folder Nope does not exist$"):
        _ = run(tree(), "Nope", "Other")


@pytest.mark.parametrize("target", ["Work2", "Work/Clients"])
def test_an_existing_target_is_refused(target: str) -> None:
    conn = tree()

    with pytest.raises(AlreadyExistsError, match=f"Folder {target} already exists"):
        _ = run(conn, "Work/Clients/Acme", target)
    assert conn.commands == []


def test_inbox_as_target_counts_as_existing_in_any_case() -> None:
    with pytest.raises(AlreadyExistsError):
        _ = run(tree(), "Work2", "inbox")


def test_the_same_name_is_refused() -> None:
    with pytest.raises(RefusedError, match="already named Work"):
        _ = run(tree(), "Work", "Work")


def test_a_folder_cannot_move_into_itself() -> None:
    conn = tree()

    with pytest.raises(RefusedError, match="into itself"):
        _ = run(conn, "Work", "Work/Clients/Work")
    assert conn.commands == []


@pytest.mark.parametrize("target", ["", "Work//X", "/X", "X/", "a/../b", "a*b", "a%b"])
def test_invalid_target_names(target: str) -> None:
    with pytest.raises(InvalidNameError, match="Invalid folder name"):
        _ = run(tree(), "Work2", target)


def test_a_dot_in_a_name_is_refused_on_a_dot_server() -> None:
    conn = FakeConn({"INBOX": "", "Work": ""}, delimiter=".")

    with pytest.raises(InvalidNameError, match="cannot contain '.'"):
        _ = run(conn, "Work", "Version 1.2")


def test_the_server_reason_is_shown_when_it_refuses() -> None:
    conn = FakeConn({"INBOX": "", "Old": ""})
    conn.rename_reason = "[CANNOT] Permission denied"

    with pytest.raises(ImapError, match=r"Cannot rename Old to New: \[CANNOT\] Perm"):
        _ = run(conn, "Old", "New")
    assert not any(c.startswith(("UNSUBSCRIBE", "SUBSCRIBE")) for c in conn.commands)


def test_subscription_failures_only_warn(caplog: pytest.LogCaptureFixture) -> None:
    conn = FakeConn({"INBOX": "", "Old": ""})
    conn.refuse_unsubscribe = True
    conn.refuse_subscribe = True

    with caplog.at_level(logging.WARNING):
        result = run(conn, "Old", "New")

    assert result.target == "New"
    assert "Could not unsubscribe from Old" in caplog.text
    assert "Could not subscribe to New" in caplog.text
