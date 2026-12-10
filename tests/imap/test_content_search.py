from datetime import date
from email import policy
from email.message import EmailMessage

import pytest

from tests.imap.test_messages import FakeConn, conn_of, entry
from umail.imap import content_search
from umail.imap.client import ImapError
from umail.imap.content_search import search_content
from umail.imap.messages import (
    Message,
    SortField,
    SortOrder,
    find_all_folder,
)
from umail.search.query import parse_query

STAMPS = {
    1: "01-Dec-2026 10:00:00 +0000",
    2: "02-Dec-2026 10:00:00 +0000",
    3: "03-Dec-2026 10:00:00 +0000",
    4: "04-Dec-2026 10:00:00 +0000",
    5: "05-Dec-2026 10:00:00 +0000",
}


def raw_message(
    sender: str, subject: str, body: str = "plain body", attachment: str = ""
) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "me@x.com"
    msg["Subject"] = subject
    msg.set_content(body)
    if attachment:
        msg.add_attachment(
            b"data", maintype="application", subtype="pdf", filename=attachment
        )
    return msg.as_bytes(policy=policy.SMTP)


def populate(fake: FakeConn, rows: dict[int, tuple[str, str, str, str]]) -> None:
    """``rows``: uid -> (sender, subject, body, attachment name)."""
    fake.found = sorted(rows)
    for uid, (sender, subject, body, attachment) in rows.items():
        fake.raw[uid] = raw_message(sender, subject, body, attachment)
        headers = f"Subject: {subject}\r\nFrom: {sender}\r\n\r\n"
        fake.entries[uid] = entry(uid, STAMPS[uid], headers)


ROWS = {
    1: ("ana@x.com", "Hello", "nothing", ""),
    2: ("netflix@n.com", "Your bill", "pay now", ""),
    3: ("bob@x.com", "NETFLIX offer", "cheap", "plan.pdf"),
    4: ("carol@x.com", "Lunch", "about netflix", ""),
    5: ("dave@x.com", "Report", "numbers", "report.pdf"),
}


@pytest.fixture
def fake() -> FakeConn:
    conn = FakeConn([])
    populate(conn, ROWS)
    return conn


def uids(found: list[Message]) -> list[int]:
    return [m.uid for m in found]


def fetches(fake: FakeConn) -> list[tuple[object, ...]]:
    return [c for c in fake.calls if c[0] == "FETCH"]


@pytest.mark.usefixtures("utc")
def test_a_header_field_reads_only_headers_and_returns_summaries(
    fake: FakeConn,
) -> None:
    found = search_content(conn_of(fake), "All Mail", parse_query("subject:netflix"))

    assert uids(found) == [3]
    assert found[0].subject == "NETFLIX offer"
    assert fake.calls[0] == ("select", '"All Mail"', True)
    assert fake.calls[1] == ("SEARCH", "ALL")
    bodies = [c[2] for c in fetches(fake) if "BODY.PEEK" in str(c[2])]
    assert "(BODY.PEEK[HEADER])" in bodies
    assert "(BODY.PEEK[])" not in bodies


@pytest.mark.usefixtures("utc")
def test_free_text_reads_whole_messages_and_matches_any_field(
    fake: FakeConn,
) -> None:
    found = search_content(conn_of(fake), "INBOX", parse_query("netflix"))

    assert uids(found) == [4, 3, 2]  # sender, subject and body; newest first
    assert any(c[2] == "(BODY.PEEK[])" for c in fetches(fake))


@pytest.mark.usefixtures("utc")
def test_attachment_names_and_types_are_searched(fake: FakeConn) -> None:
    by_name = search_content(conn_of(fake), "INBOX", parse_query("attachment:plan*"))
    by_type = search_content(conn_of(fake), "INBOX", parse_query("attachment:pdf"))

    assert uids(by_name) == [3]
    assert uids(by_type) == [5, 3]


@pytest.mark.usefixtures("utc")
def test_regex_and_wildcards_work_on_the_body(fake: FakeConn) -> None:
    found = search_content(
        conn_of(fake), "INBOX", parse_query("body:/^about \\w+flix$/")
    )

    assert uids(found) == [4]


@pytest.mark.usefixtures("utc")
def test_nothing_matches(fake: FakeConn) -> None:
    assert search_content(conn_of(fake), "INBOX", parse_query("zzz")) == []


def test_an_empty_folder_fetches_nothing() -> None:
    fake = FakeConn([])

    assert search_content(conn_of(fake), "INBOX", parse_query("x")) == []
    assert fetches(fake) == []


@pytest.mark.usefixtures("utc")
def test_dates_narrow_the_candidates_on_the_server(fake: FakeConn) -> None:
    _ = search_content(
        conn_of(fake),
        "INBOX",
        parse_query("x"),
        after=date(2026, 12, 2),
        before=date(2026, 12, 5),
    )

    assert fake.calls[1] == (
        "SEARCH", "ALL", "SINCE", "02-Dec-2026", "BEFORE", "05-Dec-2026",
    )  # fmt: skip


@pytest.mark.usefixtures("utc")
def test_the_limit_stops_the_scan_early_newest_first(
    fake: FakeConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(content_search, "MESSAGE_CHUNK", 2)

    found = search_content(conn_of(fake), "INBOX", parse_query("netflix"), limit=1)

    assert uids(found) == [4]
    assert [c[1] for c in fetches(fake) if c[2] == "(BODY.PEEK[])"] == ["5,4"]


@pytest.mark.usefixtures("utc")
def test_oldest_first_scans_from_the_oldest(
    fake: FakeConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(content_search, "MESSAGE_CHUNK", 2)

    found = search_content(
        conn_of(fake), "INBOX", parse_query("netflix"), limit=1, order=SortOrder.ASC
    )

    assert uids(found) == [2]
    assert [c[1] for c in fetches(fake) if c[2] == "(BODY.PEEK[])"] == ["1,2"]


@pytest.mark.usefixtures("utc")
def test_sorting_by_text_scans_everything_then_limits(
    fake: FakeConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(content_search, "MESSAGE_CHUNK", 2)

    found = search_content(
        conn_of(fake),
        "INBOX",
        parse_query("netflix"),
        limit=2,
        sort_by=SortField.SUBJECT,
        order=SortOrder.ASC,
    )

    # subjects: Lunch (4), NETFLIX offer (3), Your bill (2)
    assert uids(found) == [4, 3]
    scanned = [c[1] for c in fetches(fake) if c[2] == "(BODY.PEEK[])"]
    assert len(scanned) == 3  # all five messages, two at a time


@pytest.mark.usefixtures("utc")
def test_the_limit_applies_after_matching_not_before(fake: FakeConn) -> None:
    found = search_content(conn_of(fake), "INBOX", parse_query("pdf"), limit=1)

    assert uids(found) == [5]


@pytest.mark.usefixtures("utc")
def test_progress_is_reported_per_chunk(
    fake: FakeConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(content_search, "MESSAGE_CHUNK", 2)
    seen: list[tuple[int, int]] = []

    _ = search_content(
        conn_of(fake),
        "INBOX",
        parse_query("zzz"),
        progress=lambda done, total: seen.append((done, total)),
    )

    assert seen == [(2, 5), (4, 5), (5, 5)]


@pytest.mark.usefixtures("utc")
def test_a_message_that_vanished_is_skipped(fake: FakeConn) -> None:
    del fake.raw[3]

    found = search_content(conn_of(fake), "INBOX", parse_query("netflix"))

    assert uids(found) == [4, 2]


@pytest.mark.usefixtures("utc")
def test_a_failed_fetch_is_an_error(
    fake: FakeConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = fake.uid

    def failing(command: str, *args: str) -> tuple[str, list[object]]:
        if command == "FETCH" and "BODY.PEEK" in args[1]:
            return "NO", [None]
        return original(command, *args)

    monkeypatch.setattr(fake, "uid", failing)

    with pytest.raises(ImapError, match="Fetching messages failed"):
        _ = search_content(conn_of(fake), "INBOX", parse_query("netflix"))


def test_the_server_refusing_the_search_is_an_error(
    fake: FakeConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refusing(_command: str, *_args: str) -> tuple[str, list[object]]:
        return "NO", [None]

    monkeypatch.setattr(fake, "uid", refusing)

    with pytest.raises(ImapError, match="Search failed"):
        _ = search_content(conn_of(fake), "INBOX", parse_query("x"))


def test_the_folder_must_open() -> None:
    fake = FakeConn([], select_status="NO")

    with pytest.raises(ImapError, match="Cannot open folder"):
        _ = search_content(conn_of(fake), "Nope", parse_query("x"))


# ----------------------------------------------------------- \All folder


def test_find_all_folder_uses_the_all_attribute() -> None:
    fake = FakeConn([])
    fake.folders = [
        b'(\\HasNoChildren) "/" "INBOX"',
        b'(\\HasNoChildren \\All) "/" "Todo o correio"',
        b'(\\HasNoChildren \\Archive) "/" "Archive"',
    ]

    assert find_all_folder(conn_of(fake)) == "Todo o correio"


def test_find_all_folder_missing_suggests_the_folder_option() -> None:
    fake = FakeConn([])
    fake.folders = [b'(\\HasNoChildren) "/" "INBOX"', b'(\\Archive) "/" "All"']

    with pytest.raises(ImapError, match="--folder"):
        find_all_folder(conn_of(fake))
