from pathlib import Path

import pytest

from tests.helpers import VALID, write_config
from umail.config import ServerConfig
from umail.errors import ConfigurationError
from umail.services import credentials as credentials_module
from umail.services.credentials import Credentials


def count_runs(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    runs: list[str] = []

    def fake(server: ServerConfig) -> str:
        runs.append(server.username)
        return "pw-" + server.username

    monkeypatch.setattr(credentials_module, "resolve_password", fake)
    return runs


def test_nothing_runs_until_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = count_runs(monkeypatch)

    _ = Credentials(tmp_path / "missing.yaml")

    assert runs == []


def test_each_password_command_runs_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = count_runs(monkeypatch)
    credentials = Credentials(write_config(tmp_path, VALID))

    assert credentials.imap_password() == "pw-andre"
    assert credentials.imap_password() == "pw-andre"
    assert credentials.smtp_password() == "pw-andre-smtp"
    assert credentials.smtp_password() == "pw-andre-smtp"
    assert runs == ["andre", "andre-smtp"]


def test_config_is_loaded_once(tmp_path: Path) -> None:
    credentials = Credentials(write_config(tmp_path, VALID))

    assert credentials.config() is credentials.config()


def test_missing_config_is_a_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        _ = Credentials(tmp_path / "missing.yaml").config()


def test_failing_password_command_is_a_configuration_error(tmp_path: Path) -> None:
    config = write_config(tmp_path, VALID.replace("echo secret", "/nonexistent/x"))

    with pytest.raises(ConfigurationError, match="Password command not found"):
        _ = Credentials(config).imap_password()


def test_passwords_are_those_of_the_chosen_mailbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = count_runs(monkeypatch)
    work = VALID.replace("mailbox:", "work:", 1).replace(
        "username: andre\n", "username: boss\n"
    )
    path = write_config(tmp_path, VALID + work)

    assert Credentials(path, "work").imap_password() == "pw-boss"
    assert Credentials(path).imap_password() == "pw-andre"
    assert runs == ["boss", "andre"]
