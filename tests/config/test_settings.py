import logging
import os
import sys
from pathlib import Path

import pytest

from tests.helpers import VALID, write_config
from umail.config import (
    Config,
    ConfigError,
    Security,
    ServerConfig,
    load_config,
    resolve_password,
    write_default_config,
)


def make_config(command: str) -> ServerConfig:
    return ServerConfig(
        host="h",
        port=993,
        username="u",
        password_command=command,
        security=Security.SSL,
        name="n",
        email="e@x.com",
    )


def test_load_valid_config(tmp_path: Path) -> None:
    config = load_config(write_config(tmp_path, VALID))

    assert config == Config(
        imap=ServerConfig(
            host="imap.example.com",
            port=993,
            username="andre",
            password_command="echo secret",
            security=Security.SSL,
            name="Andre Silva",
            email="andre@example.com",
        ),
        smtp=ServerConfig(
            host="smtp.example.com",
            port=587,
            username="andre-smtp",
            password_command="echo smtp-secret",
            security=Security.STARTTLS,
            name="Andre Silva",
            email="andre@example.com",
        ),
    )


def test_default_path_is_home_dotfile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".umail.yaml").write_text(VALID, encoding="utf-8")
    (tmp_path / ".umail.yaml").chmod(0o600)

    assert load_config().imap.host == "imap.example.com"


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_group_writable_file_is_rejected(tmp_path: Path) -> None:
    path = write_config(tmp_path, VALID, mode=0o660)

    with pytest.raises(ConfigError, match="writable"):
        load_config(path)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("  host: imap.example.com\n", "", "'imap.host'"),
        ("  port: 993", "  port: abc", "'imap.port'"),
        ("  port: 587", "  port: 70000", "'smtp.port'"),
        ("  security: ssl", "  security: tls", "'imap.security'"),
        ("  security: starttls", "  security: tls", "'smtp.security'"),
        ("  password_command: echo smtp-secret\n", "", "'smtp.password_command'"),
        ("smtp:\n", "smtp: nope\nignored:\n", "Section 'smtp'"),
    ],
)
def test_invalid_fields(tmp_path: Path, old: str, new: str, message: str) -> None:
    path = write_config(tmp_path, VALID.replace(old, new))

    with pytest.raises(ConfigError, match=message):
        load_config(path)


def test_missing_section(tmp_path: Path) -> None:
    only_imap = VALID[: VALID.index("smtp:")]

    with pytest.raises(ConfigError, match="Section 'smtp'"):
        load_config(write_config(tmp_path, only_imap))


def test_non_mapping_yaml(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="mapping"):
        load_config(write_config(tmp_path, "- a\n- b\n"))


def test_security_is_case_insensitive(tmp_path: Path) -> None:
    path = write_config(tmp_path, VALID.replace("security: ssl", "security: StartTLS"))

    assert load_config(path).imap.security is Security.STARTTLS


def test_resolve_password_strips_trailing_newline() -> None:
    assert resolve_password(make_config("echo secret")) == "secret"


def test_password_command_is_not_run_through_a_shell(tmp_path: Path) -> None:
    marker = tmp_path / "pwned"
    config = make_config(f"echo hi ; touch {marker}")

    assert resolve_password(config) == f"hi ; touch {marker}"
    assert not marker.exists()


def test_password_command_failure() -> None:
    config = make_config(f"{sys.executable} -c 'import sys; sys.exit(3)'")

    with pytest.raises(ConfigError, match="exit 3"):
        resolve_password(config)


def test_password_command_not_found() -> None:
    with pytest.raises(ConfigError, match="not found"):
        resolve_password(make_config("definitely-not-a-command-xyz"))


def test_password_command_empty_output() -> None:
    with pytest.raises(ConfigError, match="no output"):
        resolve_password(make_config("true"))


def test_password_command_expands_tilde(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "pw").write_text("hunter2\n", encoding="utf-8")
    assert os.path.expanduser("~") == str(tmp_path)

    assert resolve_password(make_config("cat ~/pw")) == "hunter2"


def test_load_config_logs_debug_without_secrets(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="umail.config")

    load_config(write_config(tmp_path, VALID))

    text = caplog.text
    assert "Loading configuration from" in text
    assert "imap=imap.example.com:993" in text
    assert "echo secret" not in text


def test_write_default_config_logs_debug(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="umail.config")

    write_default_config(tmp_path / "c.yaml")

    assert "Writing default configuration to" in caplog.text
