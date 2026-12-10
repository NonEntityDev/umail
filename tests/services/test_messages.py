import imaplib
from datetime import datetime
from pathlib import Path
from typing import cast, final

import pytest

from tests.helpers import VALID, write_config
from umail.config import ServerConfig
from umail.errors import InvalidInput, NotFound, Refused, ServerError
from umail.imap import client, messages
from umail.imap.client import ImapError, NotFoundError
from umail.imap.messages import Message, Status
from umail.models import MessageDeletionPlan, MessageSummary, MoveResult
from umail.services.connection import Connections
from umail.services.credentials import Credentials
from umail.services.messages import MessageService

WHEN = datetime(2026, 12, 10, 9, 30)
KNOWN = {
    1: Message(1, WHEN, "One", "a@x.com", True, (("application/pdf", 1),)),
    2: Message(2, WHEN, "Two", "b@x.com"),
}


def summary(uid: int) -> MessageSummary:
    m = KNOWN[uid]
    return MessageSummary(
        m.uid, m.received, m.subject, m.sender, m.unread, m.attachments
    )


@final
class World:
    def __init__(self) -> None:
        self.log: list[str] = []
        self.logouts = 0
        self.trash: str = "Trash"


@final
class Conn:
    def __init__(self, world: World) -> None:
        self.world = world

    def logout(self) -> None:
        self.world.logouts += 1


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    state = World()

    def connect(_c: ServerConfig, _p: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, Conn(state)))

    def search(
        _c: imaplib.IMAP4,
        folder: str,
        status: Status,
        limit: int | None,
        sender: str | None = None,
    ) -> list[Message]:
        origin = "" if sender is None else f" from {sender}"
        state.log.append(f"search {folder} {status.value} {limit}{origin}")
        return list(KNOWN.values())

    def get(_c: imaplib.IMAP4, folder: str, uids: list[int]) -> list[Message]:
        state.log.append(f"get {folder} {uids}")
        missing = [u for u in uids if u not in KNOWN]
        if missing:
            raise NotFoundError(
                f"No message with UID {missing[0]} in folder {folder!r}"
            )
        return [KNOWN[u] for u in uids]

    def trash(_c: imaplib.IMAP4) -> str:
        return state.trash

    def open_folder(_c: imaplib.IMAP4, folder: str, *, readonly: bool) -> None:
        state.log.append(f"open {folder} readonly={readonly}")

    def move(_c: imaplib.IMAP4, uids: list[int], destination: str) -> None:
        state.log.append(f"move {uids} {destination}")

    def delete(_c: imaplib.IMAP4, uids: list[int]) -> None:
        state.log.append(f"delete {uids}")

    def find(_c: imaplib.IMAP4, path: str, *, hint: bool = True) -> str:
        del hint
        if path == "Nope":
            raise NotFoundError("Folder Nope does not exist")
        return "INBOX" if path == "inbox" else path

    monkeypatch.setattr(client, "connect", connect)
    monkeypatch.setattr(client, "find_folder", find)
    monkeypatch.setattr(messages, "search_messages", search)
    monkeypatch.setattr(messages, "get_messages", get)
    monkeypatch.setattr(messages, "find_trash_folder", trash)
    monkeypatch.setattr(messages, "open_folder", open_folder)
    monkeypatch.setattr(messages, "move_messages", move)
    monkeypatch.setattr(messages, "delete_messages", delete)
    return state


@pytest.fixture
def service(tmp_path: Path) -> MessageService:
    return MessageService(Connections(Credentials(write_config(tmp_path, VALID))))


def test_search_returns_summaries(service: MessageService, world: World) -> None:
    result = service.search("Work", Status.ALL, 5)

    assert result == (summary(1), summary(2))
    assert world.log == ["search Work all 5"]
    assert world.logouts == 1


def test_plan_to_trash_dedupes_and_keeps_order(
    service: MessageService, world: World
) -> None:
    plan = service.plan_deletion("INBOX", [2, 1, 2], hard=False)

    assert plan == MessageDeletionPlan("INBOX", (summary(2), summary(1)), "Trash")
    assert plan.uids == (2, 1)
    assert world.log == ["get INBOX [2, 1]"]


def test_hard_plan_has_no_destination_and_ignores_trash(
    service: MessageService, world: World
) -> None:
    world.trash = "Trash"

    assert service.plan_deletion("Trash", [1], hard=True).destination is None


def test_plan_refuses_messages_already_in_trash(
    service: MessageService, world: World
) -> None:
    with pytest.raises(Refused, match="already in 'Trash'; use --hard"):
        _ = service.plan_deletion("Trash", [1], hard=False)
    assert world.logouts == 1


def test_plan_reports_missing_uids(service: MessageService, world: World) -> None:
    with pytest.raises(NotFound, match="No message with UID 9"):
        _ = service.plan_deletion("INBOX", [1, 9], hard=False)
    assert world.logouts == 1


def test_delete_moves_to_trash_from_the_right_folder(
    service: MessageService, world: World
) -> None:
    service.delete(MessageDeletionPlan("Work", (summary(1), summary(2)), "Trash"))

    assert world.log == ["open Work readonly=False", "move [1, 2] Trash"]
    assert world.logouts == 1


def test_delete_permanently(service: MessageService, world: World) -> None:
    service.delete(MessageDeletionPlan("Work", (summary(1),), None))

    assert world.log == ["open Work readonly=False", "delete [1]"]


def test_move(service: MessageService, world: World) -> None:
    result = service.move("INBOX", [1, 1, 2], "Work/Clients")

    assert result == MoveResult("INBOX", "Work/Clients", (1, 2))
    assert world.log == ["get INBOX [1, 2]", "move [1, 2] Work/Clients"]


def test_move_to_a_missing_folder(service: MessageService, world: World) -> None:
    with pytest.raises(NotFound, match="Folder Nope does not exist"):
        _ = service.move("INBOX", [1], "Nope")
    assert world.log == []


def test_move_checks_every_uid_before_moving(
    service: MessageService, world: World
) -> None:
    with pytest.raises(NotFound):
        _ = service.move("INBOX", [1, 9], "Work")
    assert all(not line.startswith("move") for line in world.log)


def test_move_to_the_same_folder_is_refused(
    service: MessageService, world: World
) -> None:
    with pytest.raises(Refused, match="already in INBOX"):
        _ = service.move("INBOX", [1], "inbox")
    assert all(not line.startswith("move") for line in world.log)


def test_server_failures_are_server_errors(
    service: MessageService, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def search(
        _c: imaplib.IMAP4,
        _f: str,
        _s: Status,
        _l: int | None,
        sender: str | None = None,
    ) -> list[Message]:
        del sender
        raise ImapError("Search failed")

    monkeypatch.setattr(messages, "search_messages", search)

    with pytest.raises(ServerError, match="Search failed"):
        _ = service.search("INBOX", Status.ALL, None)
    assert world.logouts == 1


def test_search_passes_the_sender_trimmed(
    service: MessageService, world: World
) -> None:
    _ = service.search("INBOX", Status.ALL, None, "  Claro.COM.br ")

    assert world.log == ["search INBOX all None from Claro.COM.br"]


@pytest.mark.parametrize("text", ["", "   ", "caf\u00e9", "a\x00b"])
def test_search_refuses_unusable_senders(
    service: MessageService, world: World, text: str
) -> None:
    with pytest.raises(InvalidInput):
        _ = service.search("INBOX", Status.ALL, None, text)
    assert world.log == []
