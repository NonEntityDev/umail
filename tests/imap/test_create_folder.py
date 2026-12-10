import builtins
import imaplib
from typing import cast, final

import pytest

from umail.imap.client import ImapError, create_folder, find_folder


@final
class FakeConn:
    """An IMAP connection that knows folders and records CREATE/SUBSCRIBE."""

    def __init__(
        self,
        folders: list[str],
        delimiter: str = "/",
        *,
        refuse_create: str | None = None,
        refuse_subscribe: bool = False,
    ) -> None:
        self.delimiter = delimiter
        self.folders = list(folders)
        self.commands: list[str] = []
        self.refuse_create = refuse_create
        self.refuse_subscribe = refuse_subscribe

    def list(self) -> tuple[str, list[bytes]]:
        return "OK", [
            f'(\\HasNoChildren) "{self.delimiter}" "{name}"'.encode()
            for name in self.folders
        ]

    def create(self, mailbox: str) -> tuple[str, builtins.list[bytes]]:
        self.commands.append(f"CREATE {mailbox}")
        if self.refuse_create:
            return "NO", [self.refuse_create.encode()]
        return "OK", [b"Create completed"]

    def subscribe(self, mailbox: str) -> tuple[str, builtins.list[bytes]]:
        self.commands.append(f"SUBSCRIBE {mailbox}")
        if self.refuse_subscribe:
            return "NO", [b"cannot subscribe"]
        return "OK", [b"done"]


def run(conn: FakeConn, path: str) -> list[str]:
    return create_folder(cast(imaplib.IMAP4, cast(object, conn)), path)


def test_creates_and_subscribes_a_top_level_folder() -> None:
    conn = FakeConn(["INBOX"])

    created = run(conn, "Work")

    assert created == ["Work"]
    assert conn.commands == ['CREATE "Work"', 'SUBSCRIBE "Work"']


def test_creates_missing_parents_but_not_existing_ones() -> None:
    conn = FakeConn(["INBOX", "Work"])

    created = run(conn, "Work/Clients/Acme")

    assert created == ["Work/Clients", "Work/Clients/Acme"]
    assert conn.commands == [
        'CREATE "Work/Clients"',
        'SUBSCRIBE "Work/Clients"',
        'CREATE "Work/Clients/Acme"',
        'SUBSCRIBE "Work/Clients/Acme"',
    ]


def test_uses_the_server_delimiter() -> None:
    conn = FakeConn(["INBOX", "Work"], delimiter=".")

    created = run(conn, "Work/Clients")

    assert created == ["Work/Clients"]  # shown the way it was typed
    assert conn.commands[0] == 'CREATE "Work.Clients"'


def test_delimiter_inside_a_segment_is_refused() -> None:
    conn = FakeConn(["INBOX"], delimiter=".")

    with pytest.raises(ImapError, match=r"cannot contain"):
        _ = run(conn, "Version 1.2")

    assert conn.commands == []


def test_existing_folder_is_an_error_and_nothing_is_created() -> None:
    conn = FakeConn(["INBOX", "Work", "Work/Clients"])

    with pytest.raises(ImapError, match="Folder Work/Clients already exists"):
        _ = run(conn, "Work/Clients")

    assert conn.commands == []


def test_inbox_exists_whatever_the_case() -> None:
    conn = FakeConn(["INBOX"])

    with pytest.raises(ImapError, match="already exists"):
        _ = run(conn, "inbox")

    assert conn.commands == []


def test_non_ascii_names_are_encoded() -> None:
    conn = FakeConn(["INBOX"])

    created = run(conn, "Contas/Faturação")

    assert created == ["Contas", "Contas/Faturação"]
    assert conn.commands[2] == 'CREATE "Contas/Fatura&AOcA4w-o"'


def test_existing_non_ascii_folder_is_recognised() -> None:
    conn = FakeConn(["INBOX", "Contas", "Contas/Faturação"])

    with pytest.raises(ImapError, match="already exists"):
        _ = run(conn, "Contas/Faturação")


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/",
        "Work/",
        "/Work",
        "Work//Acme",
        " ",
        "Work/ /x",
        ".",
        "a/../b",
        "a\x00b",
        "a*",
        "50%",
    ],
)
def test_invalid_paths(path: str) -> None:
    conn = FakeConn(["INBOX"])

    with pytest.raises(ImapError, match="Invalid folder"):
        _ = run(conn, path)

    assert conn.commands == []


def test_server_refusal_shows_the_reason_and_stops() -> None:
    conn = FakeConn(["INBOX"], refuse_create="[CANNOT] Permission denied")

    with pytest.raises(ImapError, match=r"Cannot create Work.*Permission denied"):
        _ = run(conn, "Work/Acme")

    assert conn.commands == ['CREATE "Work"']


def test_subscribe_failure_does_not_fail_the_creation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    conn = FakeConn(["INBOX"], refuse_subscribe=True)

    created = run(conn, "Work")

    assert created == ["Work"]
    assert "Could not subscribe" in caplog.text


def test_no_delimiter_falls_back_to_slash() -> None:
    conn = FakeConn([])

    assert run(conn, "Work/Acme") == ["Work", "Work/Acme"]


def test_inbox_subfolders_on_a_dot_server_are_case_insensitive() -> None:
    conn = FakeConn(["INBOX", "INBOX.Work"], delimiter=".")

    with pytest.raises(ImapError, match="already exists"):
        _ = run(conn, "inbox/Work")


def find(conn: FakeConn, path: str) -> str:
    return find_folder(cast(imaplib.IMAP4, cast(object, conn)), path)


def test_find_folder_returns_the_server_name() -> None:
    conn = FakeConn(["INBOX", "Folders", "Folders.Receipts"], delimiter=".")

    assert find(conn, "Folders/Receipts") == "Folders.Receipts"


def test_find_folder_with_a_slash_server() -> None:
    conn = FakeConn(["INBOX", "Work", "Work/Contas Faturação"])

    assert find(conn, "Work/Contas Faturação") == "Work/Contas Faturação"


def test_find_folder_inbox_in_any_case() -> None:
    conn = FakeConn(["INBOX"])

    assert find(conn, "inbox") == "INBOX"


def test_find_folder_is_case_sensitive_except_for_inbox() -> None:
    conn = FakeConn(["INBOX", "Work"])

    with pytest.raises(ImapError, match="does not exist"):
        _ = find(conn, "work")


def test_find_folder_missing_suggests_creating_it() -> None:
    conn = FakeConn(["INBOX", "Work"])

    with pytest.raises(ImapError, match=r"Folder Nope does not exist.*folder create"):
        _ = find(conn, "Nope")


def test_find_folder_invalid_path() -> None:
    conn = FakeConn(["INBOX"])

    with pytest.raises(ImapError, match="Invalid folder"):
        _ = find(conn, "a//b")
