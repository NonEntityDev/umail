from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.helpers import write_config
from umail.cli import app
from umail.config import Security, load_config

runner = CliRunner()


def test_init_config_creates_loadable_private_file(tmp_path: Path) -> None:
    target = tmp_path / "umail.yaml"

    result = runner.invoke(app, ["config", "init", str(target)])

    assert result.exit_code == 0
    assert target.stat().st_mode & 0o777 == 0o600
    assert load_config(target).smtp.security is Security.STARTTLS


def test_init_config_falls_back_to_config_option(tmp_path: Path) -> None:
    target = tmp_path / "umail.yaml"

    result = runner.invoke(app, ["--config", str(target), "config", "init"])

    assert result.exit_code == 0
    assert target.exists()


def test_init_config_defaults_to_home_dotfile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    result = runner.invoke(app, ["config", "init"])

    assert result.exit_code == 0
    assert (tmp_path / ".umail.yaml").exists()


def test_init_config_refuses_to_overwrite(tmp_path: Path) -> None:
    target = write_config(tmp_path, "keep me\n")

    result = runner.invoke(app, ["config", "init", str(target)])

    assert result.exit_code == 1
    assert "already exists" in result.output
    assert target.read_text(encoding="utf-8") == "keep me\n"


def test_init_config_force_overwrites(tmp_path: Path) -> None:
    target = write_config(tmp_path, "replace me\n", mode=0o644)

    result = runner.invoke(app, ["config", "init", "--force", str(target)])

    assert result.exit_code == 0
    assert load_config(target).imap.port == 993
    assert target.stat().st_mode & 0o777 == 0o600


def test_the_template_loads_as_one_mailbox_and_explains_the_default(
    tmp_path: Path,
) -> None:
    target = tmp_path / "c.yaml"

    runner.invoke(app, ["config", "init", str(target)])

    assert load_config(target).mailbox == "mailbox"
    text = target.read_text(encoding="utf-8")
    assert "first mailbox" in text and "--mailbox" in text
