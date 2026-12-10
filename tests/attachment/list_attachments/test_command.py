import imaplib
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


@final
class FakeConn:
    def logout(self) -> None:
        pass


def message(*attachments: tuple[str | None, bytes, str, str]) -> bytes:
    msg = EmailMessage()
    msg["From"] = "a@x.com"
    msg["Subject"] = "Files"
    msg.set_content("See attached")
    for name, data, maintype, subtype in attachments:
        msg.add_attachment(
            data, maintype=maintype, subtype=subtype, filename=name or None
        )
    return msg.as_bytes()


@pytest.fixture
def fetched(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    calls: list[tuple[str, int]] = []

    def connect(_config: object, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    def mark_seen(_conn: imaplib.IMAP4, _folder: str, _uid: int) -> None:
        pytest.fail("the message must not be marked as read")

    monkeypatch.setattr(client, "connect", connect)
    monkeypatch.setattr(messages, "mark_seen", mark_seen)

    def record(_conn: imaplib.IMAP4, folder: str, uid: int) -> bytes:
        calls.append((folder, uid))
        return b""

    monkeypatch.setattr(messages, "fetch_raw_message", record)
    return calls


def serve(monkeypatch: pytest.MonkeyPatch, raw: bytes) -> None:

    def fetch(_conn: imaplib.IMAP4, _folder: str, _uid: int) -> bytes:
        return raw

    monkeypatch.setattr(messages, "fetch_raw_message", fetch)


def run(tmp_path: Path, *args: str) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "attachment", "list", *args])
    return result.exit_code, result.output


@pytest.mark.usefixtures("fetched")
def test_lists_name_size_and_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = message(
        ("Budget 2027.pdf", b"%PDF" * 5000, "application", "pdf"),
        ("photos.zip", b"x" * 3_000_000, "application", "zip"),
        ("tiny.txt", b"hi", "text", "plain"),
    )
    serve(monkeypatch, raw)

    code, output = run(tmp_path, "123")

    assert code == 0
    lines = [line.split() for line in output.splitlines()]
    assert lines[0] == ["#", "Name", "Size", "Type"]
    assert lines[1] == ["1", "Budget", "2027.pdf", "19.5", "KB", "application/pdf"]
    assert lines[2] == ["2", "photos.zip", "2.9", "MB", "application/zip"]
    assert lines[3] == ["3", "tiny.txt", "2", "B", "text/plain"]


@pytest.mark.usefixtures("fetched")
def test_table_has_no_borders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, message(("a.txt", b"x", "text", "plain")))

    _, output = run(tmp_path, "1")

    assert not any(c in output for c in "│┃─━┌┐└┘|+-")


@pytest.mark.usefixtures("fetched")
def test_sizes_are_right_aligned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(
        monkeypatch,
        message(
            ("a.bin", b"x" * 500, "application", "octet-stream"),
            ("b.bin", b"x" * 5_000_000, "application", "octet-stream"),
        ),
    )

    _, output = run(tmp_path, "1")

    ends = {
        line.index(" B") + 2 if " B " in line + " " else line.index("MB") + 2
        for line in output.splitlines()[1:]
    }
    assert len(ends) == 1


def test_uses_folder_and_does_not_mark_as_read(
    tmp_path: Path, fetched: list[tuple[str, int]]
) -> None:
    code, _ = run(tmp_path, "7", "--folder", "Work")

    assert code == 0
    assert fetched == [("Work", 7)]


@pytest.mark.usefixtures("fetched")
def test_no_attachments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, message())

    code, output = run(tmp_path, "123")

    assert code == 0
    assert "Message 123 has no attachments." in output


@pytest.mark.usefixtures("fetched")
def test_inline_images_are_not_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    msg = EmailMessage()
    msg.set_content("<img src='cid:l'>", subtype="html")
    msg.add_related(
        b"PNG", maintype="image", subtype="png", cid="<l>", disposition="inline"
    )
    serve(monkeypatch, msg.as_bytes())

    _, output = run(tmp_path, "1")

    assert "no attachments" in output


@pytest.mark.usefixtures("fetched")
def test_names_with_markup_are_shown_literally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, message(("[bold]x[/].txt", b"x", "text", "plain")))

    _, output = run(tmp_path, "1")

    assert "[bold]x[/].txt" in output


@pytest.mark.usefixtures("fetched")
def test_unnamed_attachment_is_flagged_with_no_size_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = (
        b"From: a@x.com\r\nContent-Type: multipart/mixed; boundary=b\r\n\r\n"
        b"--b\r\nContent-Type: text/plain\r\n\r\nhi\r\n"
        b"--b\r\nContent-Type: application/pdf\r\n"
        b"Content-Disposition: attachment\r\n\r\n%PDF\r\n--b--\r\n"
    )
    serve(monkeypatch, raw)

    code, output = run(tmp_path, "1")

    assert code == 0
    assert "(unnamed)" in output
    assert "application/pdf" in output


@pytest.mark.usefixtures("fetched")
def test_server_error_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_conn: imaplib.IMAP4, _folder: str, _uid: int) -> bytes:
        raise ImapError("No message with UID 9 in INBOX")

    monkeypatch.setattr(messages, "fetch_raw_message", boom)

    code, output = run(tmp_path, "9")

    assert code == 1
    assert "No message with UID 9" in output


def test_uid_must_be_positive(tmp_path: Path, fetched: list[tuple[str, int]]) -> None:
    code, _ = run(tmp_path, "0")

    assert code == 2
    assert fetched == []
