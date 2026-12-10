import imaplib
import os
import stat
from email.message import EmailMessage
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.imap import client, messages
from umail.imap.client import ImapError

runner = CliRunner()
PDF = b"%PDF-1.7 " + bytes(range(256)) * 20


@final
class FakeConn:
    def logout(self) -> None:
        pass


def message(*attachments: tuple[str, bytes]) -> bytes:
    msg = EmailMessage()
    msg["From"] = "a@x.com"
    msg.set_content("See attached")
    for name, data in attachments:
        msg.add_attachment(
            data, maintype="application", subtype="octet-stream", filename=name
        )
    return msg.as_bytes()


RAW = message(("Budget 2027.pdf", PDF), ("notes.txt", b"hello\n"))


@final
class Server:
    def __init__(self) -> None:
        self.raw: bytes = RAW
        self.calls: list[tuple[str, int]] = []


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    """Serves ``server.raw`` and records the (folder, uid) of each fetch."""
    fake = Server()

    def connect(_config: object, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    def fetch(_conn: imaplib.IMAP4, folder: str, uid: int) -> bytes:
        fake.calls.append((folder, uid))
        return fake.raw

    def mark_seen(_conn: imaplib.IMAP4, _folder: str, _uid: int) -> None:
        pytest.fail("the message must not be marked as read")

    monkeypatch.setattr(client, "connect", connect)
    monkeypatch.setattr(messages, "fetch_raw_message", fetch)
    monkeypatch.setattr(messages, "mark_seen", mark_seen)
    return fake


def run(tmp_path: Path, *args: str) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "attachment", "save", *args])
    return result.exit_code, " ".join(result.output.split())


@pytest.mark.usefixtures("server")
def test_saves_into_a_directory_under_its_own_name(tmp_path: Path) -> None:
    target = tmp_path / "out"
    target.mkdir()

    code, output = run(tmp_path, "123", "Budget 2027.pdf", str(target))

    assert code == 0
    assert (target / "Budget 2027.pdf").read_bytes() == PDF
    assert f"Saved Budget 2027.pdf (5.0 KB) to {target / 'Budget 2027.pdf'}" in output


@pytest.mark.usefixtures("server")
def test_saves_to_a_file_path_with_another_name(tmp_path: Path) -> None:
    target = tmp_path / "renamed.pdf"

    code, _ = run(tmp_path, "123", "Budget 2027.pdf", str(target))

    assert code == 0
    assert target.read_bytes() == PDF


@pytest.mark.usefixtures("server")
def test_file_is_private(tmp_path: Path) -> None:
    target = tmp_path / "a.txt"

    _ = run(tmp_path, "123", "notes.txt", str(target))

    assert stat.S_IMODE(target.stat().st_mode) == 0o600


@pytest.mark.usefixtures("server")
def test_tilde_is_expanded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    code, _ = run(tmp_path, "123", "notes.txt", "~/n.txt")

    assert code == 0
    assert (tmp_path / "n.txt").read_bytes() == b"hello\n"


def test_uses_folder_and_does_not_mark_as_read(tmp_path: Path, server: Server) -> None:
    code, _ = run(tmp_path, "7", "notes.txt", str(tmp_path / "n"), "--folder", "Work")

    assert code == 0
    assert server.calls == [("Work", 7)]


@pytest.mark.usefixtures("server")
def test_existing_file_is_not_overwritten(tmp_path: Path) -> None:
    target = tmp_path / "n.txt"
    target.write_text("precious", encoding="utf-8")

    code, output = run(tmp_path, "123", "notes.txt", str(target))

    assert code == 1
    assert "already exists" in output
    assert "--force" in output
    assert target.read_text(encoding="utf-8") == "precious"


@pytest.mark.usefixtures("server")
def test_force_overwrites(tmp_path: Path) -> None:
    target = tmp_path / "n.txt"
    target.write_text("old content that is longer", encoding="utf-8")

    code, _ = run(tmp_path, "123", "notes.txt", str(target), "--force")

    assert code == 0
    assert target.read_bytes() == b"hello\n"


@pytest.mark.usefixtures("server")
def test_existing_file_inside_a_directory_is_protected_too(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("precious", encoding="utf-8")

    code, output = run(tmp_path, "123", "notes.txt", str(tmp_path))

    assert code == 1
    assert "already exists" in output
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "precious"


@pytest.mark.usefixtures("server")
def test_symlink_target_is_never_followed(tmp_path: Path) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_text("safe", encoding="utf-8")
    link = tmp_path / "link.txt"
    link.symlink_to(victim)

    code, _ = run(tmp_path, "123", "notes.txt", str(link), "--force")

    assert code == 1
    assert victim.read_text(encoding="utf-8") == "safe"


@pytest.mark.usefixtures("server")
def test_missing_parent_directory(tmp_path: Path) -> None:
    code, output = run(tmp_path, "123", "notes.txt", str(tmp_path / "nope" / "n.txt"))

    assert code == 1
    assert "directory" in output
    assert not (tmp_path / "nope").exists()


@pytest.mark.usefixtures("server")
def test_target_that_is_an_unwritable_place_is_reported(tmp_path: Path) -> None:
    if os.geteuid() == 0:
        pytest.skip("root can write anywhere")
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        code, output = run(tmp_path, "123", "notes.txt", str(locked))
    finally:
        locked.chmod(0o700)

    assert code == 1
    assert "Cannot write" in output


@pytest.mark.usefixtures("server")
def test_unknown_name_lists_the_available_ones(tmp_path: Path) -> None:
    code, output = run(tmp_path, "123", "nope.pdf", str(tmp_path))

    assert code == 1
    assert "No attachment named nope.pdf in message 123" in output
    assert "Budget 2027.pdf" in output
    assert "notes.txt" in output


def test_message_without_attachments(tmp_path: Path, server: Server) -> None:
    server.raw = message()

    code, output = run(tmp_path, "123", "a.pdf", str(tmp_path))

    assert code == 1
    assert "Message 123 has no attachments" in output


def test_duplicate_names_need_an_index(tmp_path: Path, server: Server) -> None:
    server.raw = message(("a.txt", b"first"), ("b.txt", b"x"), ("a.txt", b"second"))
    target = tmp_path / "out.txt"

    code, output = run(tmp_path, "123", "a.txt", str(target))

    assert code == 1
    assert "2 attachments are named a.txt" in output
    assert "--index" in output
    assert "1, 3" in output
    assert not target.exists()

    code, _ = run(tmp_path, "123", "a.txt", str(target), "--index", "3")

    assert code == 0
    assert target.read_bytes() == b"second"


@pytest.mark.usefixtures("server")
def test_index_must_point_at_the_named_attachment(tmp_path: Path) -> None:
    code, output = run(
        tmp_path, "123", "notes.txt", str(tmp_path / "n"), "--index", "1"
    )

    assert code == 1
    assert "Attachment 1 is named Budget 2027.pdf, not notes.txt" in output

    code, output = run(
        tmp_path, "123", "notes.txt", str(tmp_path / "n"), "--index", "9"
    )

    assert code == 1
    assert "no attachment 9" in output.lower()


@pytest.mark.parametrize(
    ("name", "saved_as"),
    [
        ("../../evil.sh", "evil.sh"),
        ("/etc/cron.d/evil", "evil"),
        ("..\\..\\evil.bat", "evil.bat"),
    ],
)
def test_hostile_names_cannot_escape_the_target_directory(
    tmp_path: Path, name: str, saved_as: str, server: Server
) -> None:
    server.raw = message((name, b"payload"))
    target = tmp_path / "safe"
    target.mkdir()
    code, _ = run(tmp_path, "123", name, str(target))

    assert code == 0
    assert [p.name for p in target.iterdir()] == [saved_as]
    assert not (tmp_path / "evil.sh").exists()


@pytest.mark.parametrize("name", ["..", ".", "/"])
def test_names_without_a_usable_file_name_need_a_file_target(
    tmp_path: Path, name: str, server: Server
) -> None:
    server.raw = message((name, b"x"))

    code, output = run(tmp_path, "123", name, str(tmp_path))

    assert code == 1
    assert "no usable file name" in output

    code, _ = run(tmp_path, "123", name, str(tmp_path / "ok.bin"))

    assert code == 0
    assert (tmp_path / "ok.bin").read_bytes() == b"x"


@pytest.mark.usefixtures("server")
def test_server_error_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_conn: imaplib.IMAP4, _folder: str, _uid: int) -> bytes:
        raise ImapError("No message with UID 9 in INBOX")

    monkeypatch.setattr(messages, "fetch_raw_message", boom)

    code, output = run(tmp_path, "9", "a.pdf", str(tmp_path))

    assert code == 1
    assert "No message with UID 9" in output


def test_usage_errors(tmp_path: Path) -> None:
    assert run(tmp_path, "0", "a", "b")[0] == 2
    assert run(tmp_path, "1", "a", "b", "--index", "0")[0] == 2
    assert run(tmp_path, "1")[0] == 2
