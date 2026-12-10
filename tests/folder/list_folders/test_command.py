import imaplib
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client
from umail.imap.client import Folder, ImapError
from umail.views.folders import render_flags as style_flags

runner = CliRunner()


@final
class FakeConn:
    """Stands in for an IMAP4 connection (only logout is used by the command)."""

    def __init__(self) -> None:
        self.logged_out: bool = False

    def logout(self) -> None:
        self.logged_out = True


def invoke(tmp_path: Path) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "folder", "list"])
    return result.exit_code, result.output


def test_lists_folders_and_logs_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = FakeConn()
    seen: list[tuple[str, str]] = []

    def fake_connect(config: ServerConfig, password: str) -> imaplib.IMAP4:
        seen.append((config.host, password))
        return cast(imaplib.IMAP4, cast(object, conn))

    monkeypatch.setattr(client, "connect", fake_connect)

    def fake_list(_conn: imaplib.IMAP4) -> list[Folder]:
        return [
            Folder("INBOX", "/", ("\\HasNoChildren",)),
            Folder("Sent [old]", "/", ("\\Sent",)),
        ]

    monkeypatch.setattr(client, "list_folders", fake_list)

    code, output = invoke(tmp_path)

    assert code == 0
    assert "INBOX" in output
    assert "Sent [old]" in output
    assert "\\Sent" in output
    assert seen == [("imap.example.com", "secret")]
    assert conn.logged_out


def test_imap_error_is_a_clean_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        raise ImapError("Cannot connect to imap.example.com:993: timed out")

    monkeypatch.setattr(client, "connect", fail_connect)

    code, output = invoke(tmp_path)

    assert code == 1
    assert "Cannot connect" in output
    assert "Traceback" not in output


def test_failing_password_command_is_a_clean_error(tmp_path: Path) -> None:
    config = write_config(
        tmp_path, VALID.replace("echo secret", "definitely-not-a-command-xyz")
    )

    result = runner.invoke(app, ["--config", str(config), "folder", "list"])

    assert result.exit_code == 1
    assert "not found" in result.output


def test_folders_are_sorted_by_name_ascending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, FakeConn()))

    monkeypatch.setattr(client, "connect", fake_connect)

    def fake_list(_conn: imaplib.IMAP4) -> list[Folder]:
        names = ["Trash", "archive", "INBOX", "Banana", "Apple"]
        return [Folder(n, "/", ()) for n in names]

    monkeypatch.setattr(client, "list_folders", fake_list)

    _, output = invoke(tmp_path)

    order = [output.index(n) for n in ["Apple", "archive", "Banana", "INBOX", "Trash"]]
    assert order == sorted(order)


def test_special_use_flags_are_green_and_others_dim() -> None:
    text = style_flags(("\\HasNoChildren", "\\Sent", "\\drafts"))

    assert text.plain == "\\HasNoChildren \\Sent \\drafts"
    styles = {text.plain[s.start : s.end]: str(s.style) for s in text.spans}
    assert styles == {
        "\\HasNoChildren": "dim",
        "\\Sent": "green",
        "\\drafts": "green",
    }
