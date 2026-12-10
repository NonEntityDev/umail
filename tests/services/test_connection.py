import imaplib
from pathlib import Path
from typing import cast, final

import pytest

from tests.helpers import VALID, write_config
from umail.config import ServerConfig
from umail.errors import ConfigurationError, ServerError
from umail.imap import client
from umail.imap.client import ImapError
from umail.services.connection import Connections
from umail.services.credentials import Credentials


@final
class Conn:
    def __init__(self) -> None:
        self.logged_out = False

    def logout(self) -> None:
        self.logged_out = True


def connections(tmp_path: Path) -> Connections:
    return Connections(Credentials(write_config(tmp_path, VALID)))


def test_connects_with_the_cached_password_and_logs_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = Conn()
    seen: list[tuple[str, str]] = []

    def connect(config: ServerConfig, password: str) -> imaplib.IMAP4:
        seen.append((config.host, password))
        return cast(imaplib.IMAP4, cast(object, conn))

    monkeypatch.setattr(client, "connect", connect)

    with connections(tmp_path).open() as opened:
        assert opened is cast(object, conn)
        assert not conn.logged_out

    assert seen == [("imap.example.com", "secret")]
    assert conn.logged_out


def test_logs_out_when_the_body_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = Conn()

    def connect(_c: ServerConfig, _p: str) -> imaplib.IMAP4:
        return cast(imaplib.IMAP4, cast(object, conn))

    monkeypatch.setattr(client, "connect", connect)

    with pytest.raises(ServerError, match="boom"), connections(tmp_path).open():
        raise ImapError("boom")

    assert conn.logged_out


def test_connect_failures_are_domain_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def connect(_c: ServerConfig, _p: str) -> imaplib.IMAP4:
        raise ImapError("Cannot connect")

    monkeypatch.setattr(client, "connect", connect)

    with (
        pytest.raises(ServerError, match="Cannot connect"),
        connections(tmp_path).open(),
    ):
        pass


def test_configuration_problems_are_domain_errors(tmp_path: Path) -> None:
    missing = Connections(Credentials(tmp_path / "nope.yaml"))

    with pytest.raises(ConfigurationError), missing.open():
        pass
