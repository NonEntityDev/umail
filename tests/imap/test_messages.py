import builtins
import imaplib
from datetime import date, datetime
from typing import cast, final

import pytest

from umail.imap.client import ImapError
from umail.imap.messages import (
    FETCH_CHUNK_SIZE,
    Message,
    SortField,
    SortOrder,
    Status,
    append_message,
    delete_messages,
    fetch_raw_message,
    find_special_folder,
    find_trash_folder,
    get_messages,
    has_unsubscribe_header,
    mark_answered,
    mark_seen,
    mark_unseen,
    move_messages,
    parse_header,
    search_messages,
)


def entry(
    uid: int,
    stamp: str,
    headers: str,
    flags: str = "\\Seen",
    structure: str = "",
) -> tuple[bytes, bytes]:
    extra = f" BODYSTRUCTURE {structure}" if structure else ""
    prefix = (
        f'{uid} (UID {uid} FLAGS ({flags}) INTERNALDATE "{stamp}"{extra} '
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
        self.trailing_extra: str = ""
        self.capabilities: tuple[str, ...] = ("IMAP4REV1", "UIDPLUS")
        self.deleted: list[int] = []
        self.store_status: str = "OK"
        self.folders: list[bytes] = []
        self.copy_status: str = "OK"
        self.raw: dict[int, bytes] = {}

    def expunge(self) -> tuple[str, list[None]]:
        self.calls.append(("expunge",))
        return "OK", [None]

    def trailing(self, uid: int) -> bytes:
        return (
            f" UID {uid} FLAGS ({self.trailing_flags}){self.trailing_extra})".encode()
        )

    def select(self, mailbox: str, readonly: bool = False) -> tuple[str, list[bytes]]:
        self.calls.append(("select", mailbox, readonly))
        return self.select_status, [b"3" if self.select_status == "OK" else b"nope"]

    def uid(self, command: str, *args: str) -> tuple[str, list[object]]:
        self.calls.append((command, *args))
        if command == "SEARCH":
            uids = self.deleted if args == ("DELETED",) else self.found
            return "OK", [" ".join(map(str, uids)).encode()]
        if command == "COPY":
            return self.copy_status, [None]
        if command == "STORE":
            return self.store_status, [None]
        if command == "EXPUNGE":
            return "OK", [None]
        wanted = [int(u) for u in args[0].split(",")]
        data: list[object] = []
        if args[1] == "(BODY.PEEK[])":
            for uid in wanted:
                if uid in self.raw:
                    head = f"{uid} (UID {uid} BODY[] {{{len(self.raw[uid])}}}"
                    data.extend([(head.encode(), self.raw[uid]), b")"])
            return "OK", data
        if args[1] == "(BODY.PEEK[HEADER])":
            for uid in wanted:
                if uid in self.raw:
                    block = self.raw[uid].split(b"\r\n\r\n")[0] + b"\r\n\r\n"
                    intro = f"{uid} (UID {uid} BODY[HEADER] {{{len(block)}}}"
                    data.extend([(intro.encode(), block), b")"])
            return "OK", data
        if args[1] == "(UID INTERNALDATE)":  # dates only, no literal
            for uid in wanted:
                prefix = self.entries[uid][0]
                stamp = prefix.split(b'INTERNALDATE "')[1].split(b'"')[0].decode()
                data.append(f'{uid} (UID {uid} INTERNALDATE "{stamp}")'.encode())
            return "OK", data
        for uid in wanted:
            if uid not in self.entries:
                continue
            item = self.entries[uid]
            has_uid = b" UID " in item[0]
            data.extend([item, b")" if has_uid else self.trailing(uid)])
        return "OK", data

    def list(self) -> tuple[str, builtins.list[bytes]]:
        return "OK", self.folders


def conn_of(fake: FakeConn) -> imaplib.IMAP4:
    return cast(imaplib.IMAP4, cast(object, fake))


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
def test_search_returns_newest_first_and_opens_read_only() -> None:
    fake = FakeConn([5, 7, 9])  # a server usually answers in ascending UID order
    fake.entries = {
        5: entry(
            5, "08-Dec-2026 09:05:00 +0000", "Subject: Old\r\nFrom: a@x.com\r\n\r\n"
        ),
        7: entry(
            7, "09-Dec-2026 17:30:00 +0000", "Subject: New\r\nFrom: b@x.com\r\n\r\n"
        ),
        # highest UID, but received before the others: dates decide, not UIDs
        9: entry(
            9, "07-Dec-2026 08:00:00 +0000", "Subject: Oldest\r\nFrom: c@x.com\r\n\r\n"
        ),
    }

    result = search_messages(conn_of(fake), "Entrada ções")

    assert [m.subject for m in result] == ["New", "Old", "Oldest"]
    assert fake.calls[0] == ("select", '"Entrada &AOcA9Q-es"', True)
    assert fake.calls[1] == ("SEARCH", "UNSEEN")
    assert "BODY.PEEK" in str(fake.calls[2][2])


@pytest.mark.usefixtures("utc")
def test_same_timestamp_puts_the_higher_uid_first() -> None:
    fake = FakeConn([1, 2])
    stamp = "09-Dec-2026 10:00:00 +0000"
    fake.entries = {
        1: entry(1, stamp, "Subject: first\r\nFrom: a@x.com\r\n\r\n"),
        2: entry(2, stamp, "Subject: second\r\nFrom: a@x.com\r\n\r\n"),
    }

    result = search_messages(conn_of(fake), "INBOX")

    assert [m.uid for m in result] == [2, 1]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (b"List-Unsubscribe: <https://x.com/u>\r\n\r\n", True),
        (b"list-unsubscribe: <mailto:u@x.com>\r\n\r\n", True),
        (b"List-Unsubscribe:\r\n <https://x.com/u>\r\n\r\n", True),
        (b"List-Unsubscribe: =?bad?q?\xff\xfe <<\r\n\r\n", True),
        (b"List-Unsubscribe:\r\n\r\n", False),
        (b"List-Unsubscribe:   \r\n\r\n", False),
        (b"List-Unsubscribe-Post: List-Unsubscribe=One-Click\r\n\r\n", False),
        (b"List-Id: <dev.x.com>\r\n\r\n", False),
        (b"\r\n", False),
    ],
)
def test_has_unsubscribe_header(raw: bytes, expected: bool) -> None:
    assert has_unsubscribe_header(raw) is expected


@pytest.mark.usefixtures("utc")
def test_search_notes_which_messages_can_be_unsubscribed_from() -> None:
    fake = FakeConn([1, 2])
    stamp = "09-Dec-2026 10:00:00 +0000"
    fake.entries = {
        1: entry(1, stamp, "List-Unsubscribe: <https://x.com/u>\r\n\r\n"),
        2: entry(2, stamp, "Subject: plain\r\n\r\n"),
    }

    found = search_messages(conn_of(fake), "INBOX")

    assert {m.uid: m.unsubscribable for m in found} == {1: True, 2: False}
    assert "BODY.PEEK[HEADER.FIELDS (SUBJECT FROM LIST-UNSUBSCRIBE)]" in str(
        fake.calls[2][2]
    )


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

    result = search_messages(conn_of(fake), "INBOX")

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

    result = search_messages(conn_of(fake), "INBOX")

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

    result = search_messages(conn_of(fake), "INBOX")

    assert result[0].unread is True


@pytest.mark.usefixtures("utc")
@pytest.mark.parametrize(
    ("status", "criteria"),
    [
        (Status.UNREAD, "UNSEEN"),
        (Status.READ, "SEEN"),
        (Status.ALL, "ALL"),
    ],
)
def test_status_selects_the_search_criteria(status: Status, criteria: str) -> None:
    fake = FakeConn([])

    search_messages(conn_of(fake), "INBOX", status)

    assert fake.calls[1] == ("SEARCH", criteria)


@pytest.mark.usefixtures("utc")
def test_status_defaults_to_unread() -> None:
    fake = FakeConn([])

    search_messages(conn_of(fake), "INBOX")

    assert fake.calls[1] == ("SEARCH", "UNSEEN")


@pytest.mark.usefixtures("utc")
def test_search_requests_flags() -> None:
    fake = FakeConn([1])
    fake.entries = {
        1: entry(1, "09-Dec-2026 10:00:00 +0000", "Subject: s\r\nFrom: a@x.com\r\n\r\n")
    }

    search_messages(conn_of(fake), "INBOX")

    assert "FLAGS" in str(fake.calls[2][2])


@pytest.mark.usefixtures("utc")
def test_search_with_no_matches() -> None:
    assert search_messages(conn_of(FakeConn([])), "INBOX") == []


@pytest.mark.usefixtures("utc")
def test_search_fetches_in_chunks() -> None:
    uids = list(range(1, FETCH_CHUNK_SIZE + 6))
    fake = FakeConn(uids)
    fake.entries = {
        u: entry(u, "09-Dec-2026 10:00:00 +0000", "Subject: s\r\nFrom: a@x.com\r\n\r\n")
        for u in uids
    }

    result = search_messages(conn_of(fake), "INBOX")

    assert len(result) == len(uids)
    assert [c[0] for c in fake.calls].count("FETCH") == 2


def test_search_unknown_folder_is_an_error() -> None:
    with pytest.raises(ImapError, match="Cannot open folder 'Nope'"):
        search_messages(conn_of(FakeConn([], "NO")), "Nope")


@pytest.mark.usefixtures("utc")
def test_get_messages_opens_the_folder_for_writing_and_keeps_the_given_order() -> None:
    fake = FakeConn([])
    make_dated(
        fake,
        {
            4: "05-Dec-2026 10:00:00 +0000",
            9: "06-Dec-2026 10:00:00 +0000",
            7: "07-Dec-2026 10:00:00 +0000",
        },
    )

    found = get_messages(conn_of(fake), "Work", [9, 4, 7])

    assert [m.uid for m in found] == [9, 4, 7]
    assert fake.calls[0] == ("select", '"Work"', False)
    assert fake.calls[1][:2] == ("FETCH", "9,4,7")


def test_get_messages_names_every_missing_uid() -> None:
    fake = FakeConn([])
    make_dated(fake, {5: "05-Dec-2026 10:00:00 +0000"})

    with pytest.raises(ImapError, match=r"No message with UIDs 7, 8 in folder 'INBOX'"):
        get_messages(conn_of(fake), "INBOX", [5, 7, 8])


def test_get_messages_single_missing_uid_wording() -> None:
    with pytest.raises(ImapError, match="No message with UID 7 in folder 'INBOX'"):
        get_messages(conn_of(FakeConn([])), "INBOX", [7])


def test_delete_flags_then_expunges_only_that_uid() -> None:
    fake = FakeConn([])

    delete_messages(conn_of(fake), [42])

    assert fake.calls == [
        ("STORE", "42", "+FLAGS.SILENT", "(\\Deleted)"),
        ("EXPUNGE", "42"),
    ]


def test_delete_without_uidplus_uses_plain_expunge_when_safe() -> None:
    fake = FakeConn([])
    fake.capabilities = ("IMAP4REV1",)
    fake.deleted = [42]  # only the message we just flagged

    delete_messages(conn_of(fake), [42])

    assert fake.calls[-1] == ("expunge",)


def test_delete_without_uidplus_refuses_when_others_are_flagged() -> None:
    fake = FakeConn([])
    fake.capabilities = ("IMAP4REV1",)
    fake.deleted = [42, 50]

    with pytest.raises(ImapError, match="1 other message"):
        delete_messages(conn_of(fake), [42])

    assert ("expunge",) not in fake.calls
    assert fake.calls[-1] == ("STORE", "42", "-FLAGS.SILENT", "(\\Deleted)")


def test_delete_store_failure() -> None:
    fake = FakeConn([])
    fake.store_status = "NO"

    with pytest.raises(ImapError, match="Could not mark message 42 as deleted"):
        delete_messages(conn_of(fake), [42])

    assert ("EXPUNGE", "42") not in fake.calls


def test_find_trash_folder_uses_the_trash_attribute() -> None:
    fake = FakeConn([])
    fake.folders = [
        b'(\\HasNoChildren) "/" "INBOX"',
        b'(\\HasNoChildren \\Trash) "/" "Lixeira"',
        b'(\\HasNoChildren \\Sent) "/" "Sent"',
    ]

    assert find_trash_folder(conn_of(fake)) == "Lixeira"


def test_find_trash_folder_missing() -> None:
    fake = FakeConn([])
    fake.folders = [b'(\\HasNoChildren) "/" "INBOX"', b'(\\Sent) "/" "Trash"']

    with pytest.raises(ImapError, match="use --hard"):
        find_trash_folder(conn_of(fake))


def test_move_copies_then_deletes_from_the_source() -> None:
    fake = FakeConn([])

    move_messages(conn_of(fake), [42], "Entrada ções")

    assert fake.calls == [
        ("COPY", "42", '"Entrada &AOcA9Q-es"'),
        ("STORE", "42", "+FLAGS.SILENT", "(\\Deleted)"),
        ("EXPUNGE", "42"),
    ]


def test_move_does_not_delete_when_the_copy_fails() -> None:
    fake = FakeConn([])
    fake.copy_status = "NO"

    with pytest.raises(ImapError, match="Could not copy message 42"):
        move_messages(conn_of(fake), [42], "Trash")

    assert [c[0] for c in fake.calls] == ["COPY"]


def make_dated(fake: FakeConn, dates: dict[int, str]) -> None:
    fake.found = sorted(dates)
    fake.entries = {
        uid: entry(uid, stamp, f"Subject: m{uid}\r\nFrom: a@x.com\r\n\r\n")
        for uid, stamp in dates.items()
    }


@pytest.mark.usefixtures("utc")
def test_limit_returns_the_newest_by_date_and_fetches_only_their_headers() -> None:
    fake = FakeConn([])
    make_dated(
        fake,
        {
            1: "05-Dec-2026 10:00:00 +0000",
            2: "09-Dec-2026 10:00:00 +0000",
            3: "07-Dec-2026 10:00:00 +0000",
            4: "02-Dec-2026 10:00:00 +0000",  # highest UID but oldest
            5: "08-Dec-2026 10:00:00 +0000",
        },
    )

    result = search_messages(conn_of(fake), "INBOX", limit=2)

    assert [m.uid for m in result] == [2, 5]
    fetches = [c for c in fake.calls if c[0] == "FETCH"]
    assert fetches[0][2] == "(UID INTERNALDATE)"
    assert fetches[0][1] == "1,2,3,4,5"
    assert "BODY.PEEK" in str(fetches[1][2])
    assert sorted(map(int, str(fetches[1][1]).split(","))) == [2, 5]


@pytest.mark.usefixtures("utc")
@pytest.mark.parametrize("limit", [None, 3, 10])
def test_no_date_prefetch_when_the_limit_does_not_cut(limit: int | None) -> None:
    fake = FakeConn([])
    make_dated(
        fake,
        {
            1: "05-Dec-2026 10:00:00 +0000",
            2: "06-Dec-2026 10:00:00 +0000",
            3: "07-Dec-2026 10:00:00 +0000",
        },
    )

    result = search_messages(conn_of(fake), "INBOX", limit=limit)

    assert [m.uid for m in result] == [3, 2, 1]
    assert [c[0] for c in fake.calls].count("FETCH") == 1


@pytest.mark.usefixtures("utc")
def test_limit_with_dates_in_chunks() -> None:
    uids = list(range(1, FETCH_CHUNK_SIZE + 6))
    fake = FakeConn([])
    make_dated(fake, {u: f"{u % 28 + 1:02d}-Nov-2026 10:00:00 +0000" for u in uids})

    result = search_messages(conn_of(fake), "INBOX", limit=3)

    assert len(result) == 3
    date_fetches = [
        c for c in fake.calls if c[:1] == ("FETCH",) and c[2] == "(UID INTERNALDATE)"
    ]
    assert len(date_fetches) == 2


def test_several_uids_are_handled_in_one_command_each() -> None:
    fake = FakeConn([])

    move_messages(conn_of(fake), [12, 7, 30], "Trash")

    assert fake.calls == [
        ("COPY", "12,7,30", '"Trash"'),
        ("STORE", "12,7,30", "+FLAGS.SILENT", "(\\Deleted)"),
        ("EXPUNGE", "12,7,30"),
    ]


def test_hard_delete_of_several_uids() -> None:
    fake = FakeConn([])

    delete_messages(conn_of(fake), [1, 2])

    assert fake.calls == [
        ("STORE", "1,2", "+FLAGS.SILENT", "(\\Deleted)"),
        ("EXPUNGE", "1,2"),
    ]


def test_many_uids_are_split_into_batches() -> None:
    fake = FakeConn([])
    uids = list(range(1, FETCH_CHUNK_SIZE + 4))

    delete_messages(conn_of(fake), uids)

    expunges = [c for c in fake.calls if c[0] == "EXPUNGE"]
    assert len(expunges) == 2
    assert str(expunges[0][1]).count(",") == FETCH_CHUNK_SIZE - 1
    assert (
        str(expunges[1][1])
        == f"{FETCH_CHUNK_SIZE + 1},{FETCH_CHUNK_SIZE + 2},{FETCH_CHUNK_SIZE + 3}"
    )


def test_plain_expunge_fallback_only_ignores_the_given_uids() -> None:
    fake = FakeConn([])
    fake.capabilities = ("IMAP4REV1",)
    fake.deleted = [10, 11]  # both are in the batch we are deleting

    delete_messages(conn_of(fake), [10, 11])

    assert fake.calls[-1] == ("expunge",)


PDF_PART = (
    '("APPLICATION" "PDF" ("NAME" "a.pdf") NIL NIL "BASE64" 9 NIL '
    '("ATTACHMENT" ("FILENAME" "a.pdf")) NIL NIL)'
)
TEXT_PART = '("TEXT" "PLAIN" ("CHARSET" "UTF-8") NIL NIL "7BIT" 3 1 NIL NIL NIL NIL)'
TWO_ATTACHMENTS = (
    f'({TEXT_PART}{PDF_PART}{PDF_PART} "MIXED" ("BOUNDARY" "x") NIL NIL NIL)'
)


@pytest.mark.usefixtures("utc")
def test_attachments_are_counted_from_bodystructure_before_the_header() -> None:
    fake = FakeConn([])
    header = "Subject: s\r\nFrom: a@x.com\r\n\r\n"
    fake.entries = {
        1: entry(1, "09-Dec-2026 10:00:00 +0000", header, structure=TWO_ATTACHMENTS),
        2: entry(2, "09-Dec-2026 11:00:00 +0000", header, structure=TEXT_PART),
        3: entry(3, "09-Dec-2026 12:00:00 +0000", header),  # not reported
    }
    fake.found = [1, 2, 3]

    result = search_messages(conn_of(fake), "INBOX")

    assert {m.uid: m.attachments for m in result} == {
        1: (("application/pdf", 2),),
        2: (),
        3: (),
    }
    assert "BODYSTRUCTURE" in str(fake.calls[2][2])


@pytest.mark.usefixtures("utc")
def test_bodystructure_can_come_after_the_header_literal() -> None:
    fake = FakeConn([48])
    fake.trailing_extra = f" BODYSTRUCTURE {TWO_ATTACHMENTS}"
    fake.entries = {
        48: entry_uid_last(
            48, "09-Dec-2026 21:11:25 +0000", "Subject: x\r\nFrom: a@x.com\r\n\r\n"
        )
    }

    result = search_messages(conn_of(fake), "INBOX")

    assert result[0].attachments == (("application/pdf", 2),)


def test_fetch_raw_message_peeks_and_opens_read_only() -> None:
    fake = FakeConn([])
    raw = b"From: a@x.com\r\nSubject: Hi\r\n\r\nBody \xc3\xa9\r\n"
    fake.raw = {5: raw}

    assert fetch_raw_message(conn_of(fake), "Work", 5) == raw
    assert fake.calls == [("select", '"Work"', True), ("FETCH", "5", "(BODY.PEEK[])")]


def test_fetch_raw_message_unknown_uid() -> None:
    with pytest.raises(ImapError, match="No message with UID 9 in folder 'INBOX'"):
        fetch_raw_message(conn_of(FakeConn([])), "INBOX", 9)


def test_mark_seen_opens_for_writing_and_sets_the_flag() -> None:
    fake = FakeConn([])

    mark_seen(conn_of(fake), "Work", 5)

    assert fake.calls == [
        ("select", '"Work"', False),
        ("STORE", "5", "+FLAGS.SILENT", "(\\Seen)"),
    ]


def test_mark_seen_failure() -> None:
    fake = FakeConn([])
    fake.store_status = "NO"

    with pytest.raises(ImapError, match="Could not mark message 5 as read"):
        mark_seen(conn_of(fake), "Work", 5)


def test_mark_answered_sets_both_flags() -> None:
    fake = FakeConn([])

    mark_answered(conn_of(fake), "Work", 5)

    assert fake.calls == [
        ("select", '"Work"', False),
        ("STORE", "5", "+FLAGS.SILENT", "(\\Seen \\Answered)"),
    ]


def test_mark_answered_failure() -> None:
    fake = FakeConn([])
    fake.store_status = "NO"

    with pytest.raises(ImapError, match="Could not mark message 5 as answered"):
        mark_answered(conn_of(fake), "Work", 5)


@pytest.mark.usefixtures("utc")
def test_sender_adds_a_quoted_from_criterion() -> None:
    fake = FakeConn([])

    search_messages(conn_of(fake), "INBOX", Status.ALL, sender="claro.com.br")

    assert fake.calls[1] == ("SEARCH", "ALL", "FROM", '"claro.com.br"')


@pytest.mark.usefixtures("utc")
def test_sender_text_cannot_break_out_of_its_quotes() -> None:
    fake = FakeConn([])

    search_messages(conn_of(fake), "INBOX", sender='a" OR ALL "b\\')

    assert fake.calls[1] == ("SEARCH", "UNSEEN", "FROM", '"a\\" OR ALL \\"b\\\\"')


@pytest.mark.parametrize("text", ["caf\u00e9", "a\r\nb", "a\x00b", "\u202e"])
def test_sender_must_be_plain_printable_ascii(text: str) -> None:
    with pytest.raises(ImapError, match="plain printable ASCII"):
        search_messages(conn_of(FakeConn([])), "INBOX", sender=text)


def sortable(fake: FakeConn) -> None:
    """Four messages whose date, sender and subject all order differently."""
    fake.found = [1, 2, 3, 4]
    rows = {
        1: ("05-Dec-2026 10:00:00 +0000", "banana", "carol@x.com"),
        2: ("08-Dec-2026 10:00:00 +0000", "Cherry", "alice@x.com"),
        3: ("02-Dec-2026 10:00:00 +0000", "apple", "Dave@x.com"),
        4: ("07-Dec-2026 10:00:00 +0000", "Date", "bob@x.com"),
    }
    fake.entries = {
        uid: entry(uid, stamp, f"Subject: {subject}\r\nFrom: {sender}\r\n\r\n")
        for uid, (stamp, subject, sender) in rows.items()
    }


@pytest.mark.usefixtures("utc")
@pytest.mark.parametrize(
    ("sort_by", "order", "expected"),
    [
        (SortField.DATE, SortOrder.DESC, [2, 4, 1, 3]),
        (SortField.DATE, SortOrder.ASC, [3, 1, 4, 2]),
        # case does not matter: Cherry sorts between banana and Date
        (SortField.SUBJECT, SortOrder.ASC, [3, 1, 2, 4]),
        (SortField.SUBJECT, SortOrder.DESC, [4, 2, 1, 3]),
        (SortField.FROM, SortOrder.ASC, [2, 4, 1, 3]),
        (SortField.FROM, SortOrder.DESC, [3, 1, 4, 2]),
    ],
)
def test_sorting_by_field_and_order(
    sort_by: SortField, order: SortOrder, expected: list[int]
) -> None:
    fake = FakeConn([])
    sortable(fake)

    result = search_messages(conn_of(fake), "INBOX", sort_by=sort_by, order=order)

    assert [m.uid for m in result] == expected


@pytest.mark.usefixtures("utc")
def test_sorting_defaults_to_newest_first() -> None:
    fake = FakeConn([])
    sortable(fake)

    result = search_messages(conn_of(fake), "INBOX")

    assert [m.uid for m in result] == [2, 4, 1, 3]


@pytest.mark.usefixtures("utc")
def test_equal_values_are_ordered_by_date_then_uid_in_the_chosen_direction() -> None:
    fake = FakeConn([1, 2, 3])
    fake.entries = {
        1: entry(
            1, "05-Dec-2026 10:00:00 +0000", "Subject: Same\r\nFrom: a@x.com\r\n\r\n"
        ),
        2: entry(
            2, "06-Dec-2026 10:00:00 +0000", "Subject: same\r\nFrom: a@x.com\r\n\r\n"
        ),
        3: entry(
            3, "06-Dec-2026 10:00:00 +0000", "Subject: SAME\r\nFrom: a@x.com\r\n\r\n"
        ),
    }

    asc = search_messages(
        conn_of(fake), "INBOX", sort_by=SortField.SUBJECT, order=SortOrder.ASC
    )
    desc = search_messages(
        conn_of(fake), "INBOX", sort_by=SortField.SUBJECT, order=SortOrder.DESC
    )

    assert [m.uid for m in asc] == [1, 2, 3]
    assert [m.uid for m in desc] == [3, 2, 1]


@pytest.mark.usefixtures("utc")
def test_limit_with_oldest_first_keeps_the_oldest_and_fetches_only_their_headers() -> (
    None
):
    fake = FakeConn([])
    make_dated(
        fake,
        {
            1: "05-Dec-2026 10:00:00 +0000",
            2: "09-Dec-2026 10:00:00 +0000",
            3: "07-Dec-2026 10:00:00 +0000",
            4: "02-Dec-2026 10:00:00 +0000",
            5: "08-Dec-2026 10:00:00 +0000",
        },
    )

    result = search_messages(conn_of(fake), "INBOX", limit=2, order=SortOrder.ASC)

    assert [m.uid for m in result] == [4, 1]
    fetches = [c for c in fake.calls if c[0] == "FETCH"]
    assert fetches[0][2] == "(UID INTERNALDATE)"
    assert sorted(map(int, str(fetches[1][1]).split(","))) == [1, 4]


@pytest.mark.usefixtures("utc")
@pytest.mark.parametrize(
    ("sort_by", "order", "expected"),
    [
        (SortField.SUBJECT, SortOrder.ASC, [3, 1]),
        (SortField.FROM, SortOrder.DESC, [3, 1]),
        (SortField.FROM, SortOrder.ASC, [2, 4]),
    ],
)
def test_limit_applies_after_sorting_by_text_fields(
    sort_by: SortField, order: SortOrder, expected: list[int]
) -> None:
    fake = FakeConn([])
    sortable(fake)

    result = search_messages(
        conn_of(fake), "INBOX", limit=2, sort_by=sort_by, order=order
    )

    assert [m.uid for m in result] == expected
    fetches = [c for c in fake.calls if c[0] == "FETCH"]
    # the headers of every match are needed to know which come first
    assert all(c[2] != "(UID INTERNALDATE)" for c in fetches)


@pytest.mark.usefixtures("utc")
def test_dates_add_since_and_before_criteria_in_english() -> None:
    fake = FakeConn([])

    search_messages(
        conn_of(fake),
        "INBOX",
        Status.ALL,
        after=date(2026, 3, 1),
        before=date(2026, 12, 9),
    )

    assert fake.calls[1] == (
        "SEARCH",
        "ALL",
        "SINCE",
        "01-Mar-2026",
        "BEFORE",
        "09-Dec-2026",
    )


@pytest.mark.usefixtures("utc")
@pytest.mark.parametrize(
    ("after", "before", "criteria"),
    [
        (date(2026, 1, 31), None, ("SINCE", "31-Jan-2026")),
        (None, date(2026, 5, 2), ("BEFORE", "02-May-2026")),
        (None, None, ()),
    ],
)
def test_one_sided_or_no_dates(
    after: date | None, before: date | None, criteria: tuple[str, ...]
) -> None:
    fake = FakeConn([])

    search_messages(conn_of(fake), "INBOX", after=after, before=before)

    assert fake.calls[1] == ("SEARCH", "UNSEEN", *criteria)


@pytest.mark.usefixtures("utc")
def test_dates_combine_with_the_sender() -> None:
    fake = FakeConn([])

    search_messages(
        conn_of(fake), "INBOX", Status.ALL, sender="x.com", after=date(2026, 12, 1)
    )

    assert fake.calls[1] == ("SEARCH", "ALL", "FROM", '"x.com"', "SINCE", "01-Dec-2026")


@final
class AppendConn:
    def __init__(self, status: str = "OK") -> None:
        self.status = status
        self.appended: builtins.list[tuple[str, str, object, bytes]] = []

    def list(self) -> tuple[str, builtins.list[bytes]]:
        return "OK", [b'(\\HasNoChildren \\DRAFTS) "/" "Rascunhos"']

    def append(
        self, mailbox: str, flags: str, date_time: object, message: bytes
    ) -> tuple[str, builtins.list[bytes]]:
        self.appended.append((mailbox, flags, date_time, message))
        return self.status, [b"[OVERQUOTA] no room"]


def test_find_special_folder_ignores_case() -> None:
    conn = cast(imaplib.IMAP4, cast(object, AppendConn()))

    found = find_special_folder(conn, "\\Drafts")

    assert found is not None and found.name == "Rascunhos"


def test_find_special_folder_returns_none_without_one() -> None:
    conn = cast(imaplib.IMAP4, cast(object, AppendConn()))

    assert find_special_folder(conn, "\\Junk") is None


def test_append_quotes_the_folder_and_passes_the_flags() -> None:
    fake = AppendConn()

    append_message(
        cast(imaplib.IMAP4, cast(object, fake)), "My Drafts", b"x", "(\\Draft)"
    )

    assert fake.appended == [('"My Drafts"', "(\\Draft)", None, b"x")]


def test_append_refused_raises() -> None:
    conn = cast(imaplib.IMAP4, cast(object, AppendConn(status="NO")))

    with pytest.raises(ImapError, match="Drafts.*no room"):
        append_message(conn, "Drafts", b"x", "(\\Draft)")


def test_mark_unseen_removes_the_seen_flag() -> None:
    fake = FakeConn([])

    mark_unseen(cast(imaplib.IMAP4, cast(object, fake)), "INBOX", 7)

    assert fake.calls == [
        ("select", '"INBOX"', False),
        ("STORE", "7", "-FLAGS.SILENT", "(\\Seen)"),
    ]


def test_a_refused_unmark_raises() -> None:
    fake = FakeConn([])
    fake.store_status = "NO"

    with pytest.raises(ImapError, match="Could not mark message 7 as unread"):
        mark_unseen(cast(imaplib.IMAP4, cast(object, fake)), "INBOX", 7)
