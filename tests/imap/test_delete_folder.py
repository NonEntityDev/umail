import builtins
import imaplib
from typing import cast, final

import pytest

from umail.imap.client import (
    FolderToDelete,
    ImapError,
    decode_modified_utf7,
    delete_folder,
    plan_folder_deletion,
)


@final
class FakeConn:
    """Knows folders (name, flags, message count) and records commands."""

    def __init__(
        self,
        folders: dict[str, tuple[str, int]],
        delimiter: str = "/",
    ) -> None:
        self.delimiter = delimiter
        self.folders = folders  # name -> (flags, message count)
        self.commands: builtins.list[str] = []
        self.status_error = False
        self.delete_reason: str | None = None
        self.refuse_unsubscribe = False

    def list(self) -> tuple[str, builtins.list[bytes]]:
        return "OK", [
            f'({flags}) "{self.delimiter}" "{name}"'.encode()
            for name, (flags, _count) in self.folders.items()
        ]

    def status(self, mailbox: str, names: str) -> tuple[str, builtins.list[bytes]]:
        self.commands.append(f"STATUS {mailbox} {names}")
        if self.status_error:
            return "NO", [b"status failed"]
        name = decode_modified_utf7(mailbox.strip('"'))
        return "OK", [f'"{name}" (MESSAGES {self.folders[name][1]})'.encode()]

    def unsubscribe(self, mailbox: str) -> tuple[str, builtins.list[bytes]]:
        self.commands.append(f"UNSUBSCRIBE {mailbox}")
        return ("NO", [b"nope"]) if self.refuse_unsubscribe else ("OK", [b"done"])

    def delete(self, mailbox: str) -> tuple[str, builtins.list[bytes]]:
        self.commands.append(f"DELETE {mailbox}")
        if self.delete_reason:
            return "NO", [self.delete_reason.encode()]
        return "OK", [b"Delete completed"]


def conn_of(fake: FakeConn) -> imaplib.IMAP4:
    return cast(imaplib.IMAP4, cast(object, fake))


def plan(fake: FakeConn, path: str, *, recursive: bool = False) -> list[FolderToDelete]:
    return plan_folder_deletion(conn_of(fake), path, recursive=recursive)


TREE = {
    "INBOX": ("\\HasNoChildren", 10),
    "Sent": ("\\Sent", 5),
    "Work": ("\\HasChildren", 3),
    "Work/Clients": ("\\HasChildren", 0),
    "Work/Clients/Acme": ("\\HasNoChildren", 2),
    "Workshop": ("\\HasNoChildren", 7),
    "Old": ("\\HasNoChildren", 42),
}


def test_plans_a_single_folder_with_its_message_count() -> None:
    result = plan(FakeConn(dict(TREE)), "Old")

    assert result == [FolderToDelete(name="Old", shown="Old", messages=42)]


def test_status_is_used_without_selecting_the_folder() -> None:
    fake = FakeConn(dict(TREE))

    _ = plan(fake, "Old")

    assert fake.commands == ['STATUS "Old" (MESSAGES)']


@pytest.mark.parametrize("path", ["INBOX", "inbox", "Inbox"])
def test_inbox_is_never_deleted(path: str) -> None:
    with pytest.raises(ImapError, match="INBOX cannot be deleted"):
        _ = plan(FakeConn(dict(TREE)), path)


def test_special_use_folders_are_refused() -> None:
    with pytest.raises(ImapError, match=r"Sent.*\\Sent.*cannot be deleted"):
        _ = plan(FakeConn(dict(TREE)), "Sent")


def test_missing_folder() -> None:
    with pytest.raises(ImapError, match="Folder Nope does not exist$"):
        _ = plan(FakeConn(dict(TREE)), "Nope")


def test_subfolders_need_recursive() -> None:
    with pytest.raises(ImapError) as info:
        _ = plan(FakeConn(dict(TREE)), "Work")

    message = str(info.value)
    assert "Work has subfolders" in message
    assert "Work/Clients, Work/Clients/Acme" in message
    assert "--recursive" in message


def test_recursive_lists_deepest_first_and_the_target_last() -> None:
    result = plan(FakeConn(dict(TREE)), "Work", recursive=True)

    assert [(f.shown, f.messages) for f in result] == [
        ("Work/Clients/Acme", 2),
        ("Work/Clients", 0),
        ("Work", 3),
    ]


def test_a_folder_with_a_similar_name_is_not_a_subfolder() -> None:
    result = plan(FakeConn(dict(TREE)), "Work", recursive=True)

    assert "Workshop" not in [f.name for f in result]


def test_recursive_on_a_leaf_is_just_the_leaf() -> None:
    result = plan(FakeConn(dict(TREE)), "Old", recursive=True)

    assert [f.shown for f in result] == ["Old"]


def test_special_use_descendants_are_refused_too() -> None:
    tree = {
        "Work": ("\\HasChildren", 0),
        "Work/Archive": ("\\Archive", 4),
    }

    with pytest.raises(ImapError, match="cannot be deleted"):
        _ = plan(FakeConn(tree), "Work", recursive=True)


def test_dot_delimiter_server() -> None:
    tree = {
        "INBOX": ("\\HasNoChildren", 1),
        "Folders": ("\\HasChildren", 0),
        "Folders.Receipts": ("\\HasChildren", 5),
        "Folders.Receipts.2026": ("\\HasNoChildren", 3),
    }
    fake = FakeConn(tree, delimiter=".")

    result = plan(fake, "Folders/Receipts", recursive=True)

    assert [(f.name, f.shown) for f in result] == [
        ("Folders.Receipts.2026", "Folders/Receipts/2026"),
        ("Folders.Receipts", "Folders/Receipts"),
    ]


def test_unselectable_parents_are_not_asked_for_their_status() -> None:
    tree = {
        "Group": ("\\Noselect \\HasChildren", 0),
        "Group/Leaf": ("\\HasNoChildren", 1),
    }
    fake = FakeConn(tree)

    result = plan(fake, "Group", recursive=True)

    assert [(f.shown, f.messages) for f in result] == [("Group/Leaf", 1), ("Group", 0)]
    assert fake.commands == ['STATUS "Group/Leaf" (MESSAGES)']


def test_status_failure() -> None:
    fake = FakeConn(dict(TREE))
    fake.status_error = True

    with pytest.raises(ImapError, match=r"Cannot read the size of Old.*status failed"):
        _ = plan(fake, "Old")


def test_non_ascii_names() -> None:
    tree = {"Contas": ("\\HasChildren", 0), "Contas/Faturação": ("\\HasNoChildren", 2)}
    fake = FakeConn(tree)

    result = plan(fake, "Contas/Faturação")

    assert [(f.shown, f.messages) for f in result] == [("Contas/Faturação", 2)]
    assert fake.commands == ['STATUS "Contas/Fatura&AOcA4w-o" (MESSAGES)']


def test_delete_unsubscribes_then_deletes() -> None:
    fake = FakeConn(dict(TREE))

    delete_folder(conn_of(fake), "Old")

    assert fake.commands == ['UNSUBSCRIBE "Old"', 'DELETE "Old"']


def test_unsubscribe_failure_does_not_stop_the_deletion(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeConn(dict(TREE))
    fake.refuse_unsubscribe = True

    delete_folder(conn_of(fake), "Old")

    assert fake.commands[-1] == 'DELETE "Old"'
    assert "Could not unsubscribe" in caplog.text


def test_server_refusal_shows_the_reason() -> None:
    fake = FakeConn(dict(TREE))
    fake.delete_reason = "[INUSE] Mailbox is in use"

    with pytest.raises(ImapError, match=r"Cannot delete Old.*Mailbox is in use"):
        delete_folder(conn_of(fake), "Old", shown="Old")
