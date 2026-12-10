import imaplib
import os
import time
from collections.abc import Iterator
from datetime import date, datetime
from typing import cast, final

import pytest

from umail.imap.client import ImapError
from umail.imap.messages import (
    FETCH_CHUNK_SIZE,
    Message,
    imap_date,
    parse_header,
    search_messages,
)


@pytest.fixture
def utc() -> Iterator[None]:
    """Run with TZ=UTC so INTERNALDATE conversion is deterministic."""
    old = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    yield
    if old is None:
        del os.environ["TZ"]
    else:
        os.environ["TZ"] = old
    time.tzset()


def entry(
    uid: int, stamp: str, headers: str, flags: str = "\\Seen"
) -> tuple[bytes, bytes]:
    prefix = (
        f'{uid} (UID {uid} FLAGS ({flags}) INTERNALDATE "{stamp}" '
        f"BODY[HEADER.FIELDS (SUBJECT FROM)] {{{len(headers)}}}"
    )
    return prefix.encode(), headers.encode()


def entry_uid_last(uid: int, stamp: str, headers: str) -> tuple[bytes, bytes]:
    """A response whose UID comes after the header literal (see FakeConn)."""
    prefix = (
        f'{uid + 100} (INTERNALDATE "{stamp}" '
        f"BODY[HEADER.FIELDS (SUBJECT FROM)] {{{len(headers)}}}"
    )
    return prefix.encode(), headers.encode()


@final
class FakeConn:
    def __init__(self, found: list[int], select_status: str = "OK") -> None:
        self.found = found
        self.select_status = select_status
        self.calls: list[tuple[object, ...]] = []
        self.entries: dict[int, tuple[bytes, bytes]] = {}
        self.trailing_flags: str = "\\Seen"

    def trailing(self, uid: int) -> bytes:
        return f" UID {uid} FLAGS ({self.trailing_flags}))".encode()

    def select(self, mailbox: str, readonly: bool = False) -> tuple[str, list[bytes]]:
        self.calls.append(("select", mailbox, readonly))
        return self.select_status, [b"3" if self.select_status == "OK" else b"nope"]

    def uid(self, command: str, *args: str) -> tuple[str, list[object]]:
        self.calls.append((command, *args))
        if command == "SEARCH":
            return "OK", [" ".join(map(str, self.found)).encode()]
        wanted = [int(u) for u in args[0].split(",")]
        data: list[object] = []
        for uid in wanted:
            item = self.entries[uid]
            has_uid = b" UID " in item[0]
            data.extend([item, b")" if has_uid else self.trailing(uid)])
        return "OK", data


def conn_of(fake: FakeConn) -> imaplib.IMAP4:
    return cast(imaplib.IMAP4, cast(object, fake))


def test_imap_date_uses_english_months() -> None:
    assert imap_date(date(2026, 3, 5)) == "05-Mar-2026"
    assert imap_date(date(2026, 12, 31)) == "31-Dec-2026"


def test_parse_header_decodes_subject_and_returns_the_address() -> None:
    raw = (
        b"Subject: =?UTF-8?Q?Caf=C3=A9_menu?=\r\n   today\r\n"
        b'From: "Jane Doe" <jane.doe@example.com>\r\n\r\n'
    )

    assert parse_header(raw) == ("Café menu today", "jane.doe@example.com")


def test_parse_header_without_address_falls_back_to_name() -> None:
    assert parse_header(b"From: Just A Name\r\n\r\n") == ("", "Just A Name")


def test_parse_header_missing_fields() -> None:
    assert parse_header(b"\r\n") == ("", "")


@pytest.mark.usefixtures("utc")
def test_search_returns_sorted_summaries_and_opens_read_only() -> None:
    fake = FakeConn([7, 5])
    fake.entries = {
        7: entry(
            7, "09-Dec-2026 17:30:00 +0000", "Subject: Newer\r\nFrom: b@x.com\r\n\r\n"
        ),
        5: entry(
            5, "08-Dec-2026 09:05:00 +0000", "Subject: Older\r\nFrom: a@x.com\r\n\r\n"
        ),
    }

    result = search_messages(conn_of(fake), "Entrada ções", date(2026, 12, 8))

    assert result == [
        Message(5, datetime(2026, 12, 8, 9, 5), "Older", "a@x.com"),
        Message(7, datetime(2026, 12, 9, 17, 30), "Newer", "b@x.com"),
    ]
    assert fake.calls[0] == ("select", '"Entrada &AOcA9Q-es"', True)
    assert fake.calls[1] == ("SEARCH", "SINCE", "08-Dec-2026")
    assert "BODY.PEEK" in str(fake.calls[2][2])


@pytest.mark.usefixtures("utc")
def test_search_finds_uid_after_the_header_literal() -> None:
    # Seen on a real server: "148 (INTERNALDATE ... BODY[...] {120}" ... " UID 48)"
    fake = FakeConn([48])
    fake.entries = {
        48: entry_uid_last(
            48,
            "09-Dec-2026 21:11:25 +0000",
            "Subject: Late uid\r\nFrom: a@x.com\r\n\r\n",
        )
    }

    result = search_messages(conn_of(fake), "INBOX", date(2026, 12, 9))

    assert result == [
        Message(48, datetime(2026, 12, 9, 21, 11, 25), "Late uid", "a@x.com")
    ]
    assert str(fake.calls[2][2]).startswith("(UID ")


@pytest.mark.usefixtures("utc")
def test_unread_flag_comes_from_the_seen_flag() -> None:
    fake = FakeConn([1, 2, 3])
    stamp = "09-Dec-2026 10:00:00 +0000"
    header = "Subject: s\r\nFrom: a@x.com\r\n\r\n"
    fake.entries = {
        1: entry(1, stamp, header, flags="\\Seen \\Flagged"),
        2: entry(2, stamp, header, flags=""),
        3: entry(3, stamp, header, flags="\\Flagged"),
    }

    result = search_messages(conn_of(fake), "INBOX", date(2026, 12, 9))

    assert {m.uid: m.unread for m in result} == {1: False, 2: True, 3: True}


@pytest.mark.usefixtures("utc")
def test_flags_can_come_after_the_header_literal() -> None:
    fake = FakeConn([48])
    fake.trailing_flags = ""
    fake.entries = {
        48: entry_uid_last(
            48, "09-Dec-2026 21:11:25 +0000", "Subject: x\r\nFrom: a@x.com\r\n\r\n"
        )
    }

    result = search_messages(conn_of(fake), "INBOX", date(2026, 12, 9))

    assert result[0].unread is True


@pytest.mark.usefixtures("utc")
def test_unread_only_adds_unseen_to_the_search() -> None:
    fake = FakeConn([])

    search_messages(conn_of(fake), "INBOX", date(2026, 12, 9), unread_only=True)

    assert fake.calls[1] == ("SEARCH", "UNSEEN", "SINCE", "09-Dec-2026")


@pytest.mark.usefixtures("utc")
def test_search_requests_flags() -> None:
    fake = FakeConn([1])
    fake.entries = {
        1: entry(1, "09-Dec-2026 10:00:00 +0000", "Subject: s\r\nFrom: a@x.com\r\n\r\n")
    }

    search_messages(conn_of(fake), "INBOX", date(2026, 12, 9))

    assert "FLAGS" in str(fake.calls[2][2])


@pytest.mark.usefixtures("utc")
def test_search_with_no_matches() -> None:
    assert search_messages(conn_of(FakeConn([])), "INBOX", date(2026, 1, 1)) == []


@pytest.mark.usefixtures("utc")
def test_search_fetches_in_chunks() -> None:
    uids = list(range(1, FETCH_CHUNK_SIZE + 6))
    fake = FakeConn(uids)
    fake.entries = {
        u: entry(u, "09-Dec-2026 10:00:00 +0000", "Subject: s\r\nFrom: a@x.com\r\n\r\n")
        for u in uids
    }

    result = search_messages(conn_of(fake), "INBOX", date(2026, 12, 9))

    assert len(result) == len(uids)
    assert [c[0] for c in fake.calls].count("FETCH") == 2


def test_search_unknown_folder_is_an_error() -> None:
    with pytest.raises(ImapError, match="Cannot open folder 'Nope'"):
        search_messages(conn_of(FakeConn([], "NO")), "Nope", date(2026, 1, 1))
