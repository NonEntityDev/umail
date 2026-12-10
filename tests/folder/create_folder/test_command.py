import imaplib
from pathlib import Path
from typing import cast, final

import pytest
from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app
from umail.config import ServerConfig
from umail.imap import client
from umail.imap.client import ImapError

runner = CliRunner()


@final
class FakeConn:
    def __init__(self) -> None:
        self.logged_out: bool = False

    def logout(self) -> None:
        self.logged_out = True


@pytest.fixture
def conn(monkeypatch: pytest.MonkeyPatch) -> FakeConn:
    fake = FakeConn()

    def connect(_config: ServerConfig, _password: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, fake))

    monkeypatch.setattr(client, "connect", connect)
    return fake


def run(tmp_path: Path, *args: str) -> tuple[int, str]:
    config = write_config(tmp_path, VALID)
    result = runner.invoke(app, ["--config", str(config), "folder", "create", *args])
    return result.exit_code, " ".join(result.output.split())


def test_reports_each_created_folder(
    tmp_path: Path, conn: FakeConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []

    def fake_create(_conn: imaplib.IMAP4, path: str) -> list[str]:
        seen.append(path)
        return ["Work", "Work/Clients"]

    monkeypatch.setattr(client, "create_folder", fake_create)

    code, output = run(tmp_path, "Work/Clients")

    assert code == 0
    assert seen == ["Work/Clients"]
    assert output == (
        "Using mailbox mailbox. Created folder Work Created folder Work/Clients"
    )
    assert conn.logged_out


def test_errors_are_reported_without_a_traceback(
    tmp_path: Path, conn: FakeConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_create(_conn: imaplib.IMAP4, _path: str) -> list[str]:
        raise ImapError("Folder Work already exists")

    monkeypatch.setattr(client, "create_folder", fake_create)

    code, output = run(tmp_path, "Work")

    assert code == 1
    assert output == "Using mailbox mailbox. Error: Folder Work already exists"
    assert conn.logged_out


@pytest.mark.usefixtures("conn")
def test_markup_in_names_is_shown_literally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_create(_conn: imaplib.IMAP4, _path: str) -> list[str]:
        return ["[bold]x[/]"]

    monkeypatch.setattr(client, "create_folder", fake_create)

    _, output = run(tmp_path, "[bold]x[/]")

    assert "Created folder [bold]x[/]" in output


def test_path_is_required(tmp_path: Path, conn: FakeConn) -> None:
    code, _ = run(tmp_path)

    assert code == 2
    assert not conn.logged_out
