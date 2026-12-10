import imaplib
import re
from typing import cast, final

import pytest

from umail.imap import locate
from umail.imap.client import ImapError
from umail.imap.locate import Location, locate_messages

ALL = ("\\All", "\\Noinferiors")

# aliases, because World.list (an IMAP method) hides the builtin in annotations
Lines = list[bytes]
Objects = list[object]
Strings = list[str]


@final
class World:
    """A server with several folders; messages are known by their Message-ID."""

    def __init__(self, delimiter: str = "/") -> None:
        self.delimiter = delimiter
        self.flags: dict[str, tuple[str, ...]] = {}
        self.content: dict[str, dict[int, str | None]] = {}
        self.selected = ""
        self.calls: list[tuple[object, ...]] = []
        self.unselectable: set[str] = set()

    def add(self, name: str, messages: dict[int, str | None], *flags: str) -> None:
        self.flags[name] = flags
        self.content[name] = messages

    def list(self) -> tuple[str, Lines]:
        lines = [
            f'({" ".join(flags)}) "{self.delimiter}" "{name}"'.encode()
            for name, flags in self.flags.items()
        ]
        return "OK", lines

    def select(self, mailbox: str, readonly: bool = False) -> tuple[str, Lines]:
        name = mailbox.strip('"')
        self.calls.append(("select", name, readonly))
        if name in self.unselectable or name not in self.content:
            return "NO", [b"nope"]
        self.selected = name
        return "OK", [str(len(self.content[name])).encode()]

    def uid(self, command: str, *args: str) -> tuple[str, Objects]:
        self.calls.append((command, self.selected, *args))
        here = self.content[self.selected]
        if command == "SEARCH":
            wanted, rest = self.parse(list(args))
            assert rest == [], rest
            hits = [
                uid
                for uid, mid in here.items()
                if mid is not None and any(w in mid for w in wanted)
            ]
            return "OK", [" ".join(map(str, hits)).encode()]
        assert command == "FETCH"
        assert args[1] == "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])"
        data: Objects = []
        for uid in (int(u) for u in args[0].split(",")):
            if uid not in here:
                continue
            mid = here[uid]
            block = f"Message-ID: {mid}\r\n\r\n".encode() if mid else b"\r\n"
            intro = (
                f"{uid} (UID {uid} BODY[HEADER.FIELDS (MESSAGE-ID)] {{{len(block)}}}"
            )
            data.extend([(intro.encode(), block), b")"])
        return "OK", data

    def parse(self, tokens: Strings) -> tuple[Strings, Strings]:
        """The Message-IDs asked for by ``HEADER`` and ``OR``, and the tokens left."""
        if tokens[0] == "OR":
            first, rest = self.parse(tokens[1:])
            second, rest = self.parse(rest)
            return first + second, rest
        assert tokens[:2] == ["HEADER", "Message-ID"], tokens
        text = tokens[2][1:-1].replace('\\"', '"').replace("\\\\", "\\")
        return [text], tokens[3:]


def conn_of(world: World) -> imaplib.IMAP4:
    return cast(imaplib.IMAP4, cast(object, world))


@pytest.fixture
def world() -> World:
    w = World()
    w.add("INBOX", {1: "<a@x>", 2: "<b@x>"}, "\\Noinferiors")
    w.add("Archive", {5: "<c@x>"}, "\\Archive")
    w.add("Folders/Receipts", {7: "<a@x>", 8: "<d@x>"})
    w.add("Folders", {}, "\\Noselect")
    w.add("Sent", {3: "<e@x>"}, "\\Sent")
    w.add("Starred", {9: "<a@x>"}, "\\Flagged")
    w.add("All Mail", {101: "<a@x>", 102: "<b@x>", 103: "<c@x>", 104: "<z@x>",
                       105: "<d@x>", 106: None}, *ALL)  # fmt: skip
    return w


def test_a_message_is_found_in_every_real_folder_that_has_it(world: World) -> None:
    found = locate_messages(conn_of(world), "All Mail", [101, 102, 103])

    assert found == {
        101: [Location("INBOX", 1), Location("Folders/Receipts", 7)],
        102: [Location("INBOX", 2)],
        103: [Location("Archive", 5)],
    }


def test_views_and_containers_are_not_places(world: World) -> None:
    _ = locate_messages(conn_of(world), "All Mail", [101])

    searched = {c[1] for c in world.calls if c[0] == "SEARCH"}
    assert "Starred" not in searched
    assert "All Mail" not in searched
    assert "Folders" not in searched


def test_a_message_nobody_has_is_not_located(world: World) -> None:
    found = locate_messages(conn_of(world), "All Mail", [104])

    assert found == {104: []}


def test_a_message_without_a_message_id_is_not_located(world: World) -> None:
    found = locate_messages(conn_of(world), "All Mail", [106])

    assert found == {106: []}


def test_locations_are_sorted_with_the_inbox_first(world: World) -> None:
    world.add("Alpha", {1: "<b@x>"})

    found = locate_messages(conn_of(world), "All Mail", [102])

    assert found is not None
    assert [loc.folder for loc in found[102]] == ["INBOX", "Alpha"]


def test_a_real_folder_needs_no_locating(world: World) -> None:
    assert locate_messages(conn_of(world), "INBOX", [1, 2]) is None
    assert not any(c[0] == "SEARCH" for c in world.calls)


def test_starred_is_a_view_too(world: World) -> None:
    found = locate_messages(conn_of(world), "Starred", [9])

    assert found == {9: [Location("INBOX", 1), Location("Folders/Receipts", 7)]}


def test_an_unknown_folder_is_left_alone(world: World) -> None:
    assert locate_messages(conn_of(world), "Nope", [1]) is None


def test_no_uids_means_no_work(world: World) -> None:
    assert locate_messages(conn_of(world), "All Mail", []) == {}
    assert world.calls == []


def test_many_messages_are_searched_in_batches(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(locate, "BATCH", 2)

    found = locate_messages(conn_of(world), "All Mail", [101, 102, 103, 105])

    assert found == {
        101: [Location("INBOX", 1), Location("Folders/Receipts", 7)],
        102: [Location("INBOX", 2)],
        103: [Location("Archive", 5)],
        105: [Location("Folders/Receipts", 8)],
    }
    inbox = [c for c in world.calls if c[0] == "SEARCH" and c[1] == "INBOX"]
    assert len(inbox) == 2  # four ids, two at a time


def test_folder_names_are_written_with_slashes() -> None:
    w = World(delimiter=".")
    w.add("All Mail", {1: "<a@x>"}, *ALL)
    w.add("Folders.Receipts", {4: "<a@x>"})

    found = locate_messages(conn_of(w), "All Mail", [1])

    assert found == {1: [Location("Folders/Receipts", 4)]}


def test_a_folder_that_cannot_be_opened_is_skipped(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    world.unselectable.add("Archive")

    found = locate_messages(conn_of(world), "All Mail", [103])

    assert found == {103: []}
    assert "Archive" in caplog.text


def test_an_ascii_unsafe_message_id_is_not_searched(world: World) -> None:
    world.content["All Mail"][107] = "<café@x>"

    found = locate_messages(conn_of(world), "All Mail", [107])

    assert found == {107: []}


def test_a_message_id_with_quotes_is_escaped(world: World) -> None:
    world.content["All Mail"][108] = '<a"b@x>'
    world.add("Odd", {1: '<a"b@x>'})

    found = locate_messages(conn_of(world), "All Mail", [108])

    assert found == {108: [Location("Odd", 1)]}


def test_the_source_folder_failing_to_open_is_an_error(world: World) -> None:
    world.unselectable.add("All Mail")

    with pytest.raises(ImapError, match="Cannot open folder"):
        _ = locate_messages(conn_of(world), "All Mail", [101])


def test_the_id_is_read_from_a_folded_header() -> None:
    assert locate.message_id_of(b"Message-ID:\r\n <abc@x>\r\n\r\n") == "<abc@x>"
    assert locate.message_id_of(b"Message-ID: abc@x \r\n\r\n") == "abc@x"
    assert locate.message_id_of(b"\r\n") is None
    assert re.fullmatch(r"<.*>", locate.message_id_of(b"message-id: <q@x>\r\n") or "")
