import imaplib
from pathlib import Path
from types import SimpleNamespace
from typing import cast, final

import pytest

from tests.helpers import VALID, write_config
from umail.config import ServerConfig
from umail.errors import AlreadyExists, NotFound, PartialFailure, Refused, ServerError
from umail.imap import client
from umail.imap.client import (
    AlreadyExistsError,
    Folder,
    ImapError,
    NotFoundError,
    RefusedError,
)
from umail.models import (
    FolderDeletionPlan,
    FolderInfo,
    FolderRenameResult,
    FolderToDelete,
)
from umail.services.connection import Connections
from umail.services.credentials import Credentials
from umail.services.folders import FolderService, match_folders


@final
class Conn:
    def __init__(self) -> None:
        self.logouts = 0

    def logout(self) -> None:
        self.logouts += 1


@pytest.fixture
def conn(monkeypatch: pytest.MonkeyPatch) -> Conn:
    fake = Conn()

    def connect(_c: ServerConfig, _p: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, fake))

    monkeypatch.setattr(client, "connect", connect)
    return fake


@pytest.fixture
def service(tmp_path: Path) -> FolderService:
    return FolderService(Connections(Credentials(write_config(tmp_path, VALID))))


def test_list_returns_sorted_dtos(
    service: FolderService, conn: Conn, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders = [
        Folder("sent", "/", ("\\Sent",)),
        Folder("INBOX", "/", ()),
        Folder("Archive", "/", ("\\Archive",)),
    ]

    def list_folders(_c: imaplib.IMAP4) -> list[Folder]:
        return folders

    monkeypatch.setattr(client, "list_folders", list_folders)

    assert service.list() == (
        FolderInfo("Archive", "/", ("\\Archive",)),
        FolderInfo("INBOX", "/", ()),
        FolderInfo("sent", "/", ("\\Sent",)),
    )
    assert conn.logouts == 1


def test_create_returns_the_names_created(
    service: FolderService, conn: Conn, monkeypatch: pytest.MonkeyPatch
) -> None:

    def create(_c: imaplib.IMAP4, _p: str) -> list[str]:
        return ["A", "A/B"]

    monkeypatch.setattr(client, "create_folder", create)

    assert service.create("A/B") == ("A", "A/B")
    assert conn.logouts == 1


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (AlreadyExistsError("exists"), AlreadyExists),
        (ImapError("server said no"), ServerError),
    ],
)
def test_create_failures_are_domain_errors(
    service: FolderService,
    conn: Conn,
    monkeypatch: pytest.MonkeyPatch,
    raised: ImapError,
    expected: type[Exception],
) -> None:
    def create(_c: imaplib.IMAP4, _p: str) -> list[str]:
        raise raised

    monkeypatch.setattr(client, "create_folder", create)

    with pytest.raises(expected, match=str(raised)):
        _ = service.create("X")
    assert conn.logouts == 1


def test_plan_deletion_returns_a_plan(
    service: FolderService, conn: Conn, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, bool]] = []

    def plan(
        _c: imaplib.IMAP4, path: str, *, recursive: bool
    ) -> list[client.FolderToDelete]:
        seen.append((path, recursive))
        return [
            client.FolderToDelete("W/C", "W/C", 2),
            client.FolderToDelete("W", "W", 3),
        ]

    monkeypatch.setattr(client, "plan_folder_deletion", plan)

    result = service.plan_deletion("W", recursive=True)

    assert result == FolderDeletionPlan(
        (FolderToDelete("W/C", "W/C", 2), FolderToDelete("W", "W", 3))
    )
    assert result.total_messages == 5
    assert seen == [("W", True)]
    assert conn.logouts == 1


@pytest.mark.parametrize(
    ("raised", "expected"),
    [(RefusedError("no"), Refused), (NotFoundError("gone"), NotFound)],
)
def test_plan_deletion_failures_are_domain_errors(
    service: FolderService,
    conn: Conn,
    monkeypatch: pytest.MonkeyPatch,
    raised: ImapError,
    expected: type[Exception],
) -> None:
    def plan(
        _c: imaplib.IMAP4, _p: str, *, recursive: bool
    ) -> list[client.FolderToDelete]:
        del recursive
        raise raised

    monkeypatch.setattr(client, "plan_folder_deletion", plan)

    with pytest.raises(expected):
        _ = service.plan_deletion("INBOX", recursive=False)
    assert conn.logouts == 1


PLAN = FolderDeletionPlan(
    (
        FolderToDelete("W/C", "W/C", 2),
        FolderToDelete("W", "W", 3),
    )
)


def test_delete_removes_folders_in_order(
    service: FolderService, conn: Conn, monkeypatch: pytest.MonkeyPatch
) -> None:
    deleted: list[str] = []

    def delete(_c: imaplib.IMAP4, name: str, _shown: str | None = None) -> None:
        deleted.append(name)

    monkeypatch.setattr(client, "delete_folder", delete)

    assert service.delete(PLAN) == PLAN.folders
    assert deleted == ["W/C", "W"]
    assert conn.logouts == 1


def test_delete_failure_reports_what_was_already_deleted(
    service: FolderService, conn: Conn, monkeypatch: pytest.MonkeyPatch
) -> None:
    def delete(_c: imaplib.IMAP4, name: str, shown: str | None = None) -> None:
        if name == "W":
            raise ImapError(f"Cannot delete {shown}: in use")

    monkeypatch.setattr(client, "delete_folder", delete)

    with pytest.raises(PartialFailure) as info:
        _ = service.delete(PLAN)

    assert str(info.value) == "Cannot delete W: in use. Already deleted: W/C"
    assert info.value.done == ("W/C",)
    assert conn.logouts == 1


def test_delete_failure_of_the_first_folder_says_nothing_was_deleted(
    service: FolderService, conn: Conn, monkeypatch: pytest.MonkeyPatch
) -> None:
    def delete(_c: imaplib.IMAP4, _n: str, shown: str | None = None) -> None:
        raise ImapError(f"Cannot delete {shown}: in use")

    monkeypatch.setattr(client, "delete_folder", delete)

    with pytest.raises(PartialFailure) as info:
        _ = service.delete(PLAN)

    assert str(info.value) == "Cannot delete W/C: in use. Nothing was deleted"
    assert info.value.done == ()
    assert conn.logouts == 1


def test_rename_returns_what_was_done(
    service: FolderService, conn: Conn, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, str]] = []

    def rename(_c: imaplib.IMAP4, source: str, target: str) -> client.FolderRename:
        seen.append((source, target))
        return client.FolderRename(source, target, ("Archive",), 2)

    monkeypatch.setattr(client, "rename_folder", rename)

    assert service.rename("Work", "Archive/Jobs") == FolderRenameResult(
        "Work", "Archive/Jobs", ("Archive",), 2
    )
    assert seen == [("Work", "Archive/Jobs")]
    assert conn.logouts == 1


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (AlreadyExistsError("exists"), AlreadyExists),
        (RefusedError("no"), Refused),
        (NotFoundError("gone"), NotFound),
        (ImapError("server said no"), ServerError),
    ],
)
def test_rename_failures_are_domain_errors(
    service: FolderService,
    conn: Conn,
    monkeypatch: pytest.MonkeyPatch,
    raised: ImapError,
    expected: type[Exception],
) -> None:
    def rename(_c: imaplib.IMAP4, _s: str, _t: str) -> client.FolderRename:
        raise raised

    monkeypatch.setattr(client, "rename_folder", rename)

    with pytest.raises(expected, match=str(raised)):
        _ = service.rename("A", "B")
    assert conn.logouts == 1


FOLDERS = ("Entrada ções", "Work", "Work/Clients")


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("work", ("Work",)),
        ("wor", ("Work", "Work/Clients")),
        ("clients", ("Work/Clients",)),
        ("ENTRADA", ("Entrada ções",)),
        ("zzz", ()),
    ],
)
def test_match_folders(typed: str, found: tuple[str, ...]) -> None:
    assert match_folders(typed, FOLDERS) == found


def test_move_targets_leave_out_what_cannot_be_chosen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def connect(_c: ServerConfig, _p: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, SimpleNamespace(logout=lambda: None)))

    def folders(_c: imaplib.IMAP4) -> list[client.Folder]:
        return [
            client.Folder("work", ".", ()),
            client.Folder("INBOX", ".", ()),
            client.Folder("All Mail", ".", ("\\All",)),
            client.Folder("Folders", ".", ("\\Noselect",)),
            client.Folder("Folders.Receipts", ".", ()),
            client.Folder("Gone", ".", ("\\NonExistent",)),
        ]

    monkeypatch.setattr(client, "connect", connect)
    monkeypatch.setattr(client, "list_folders", folders)
    service = FolderService(Connections(Credentials(write_config(tmp_path, VALID))))

    assert service.move_targets("inbox") == ("Folders/Receipts", "work")
