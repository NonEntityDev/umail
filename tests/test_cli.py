from pathlib import Path

from typer.testing import CliRunner

from tests.helpers import VALID, write_config
from umail.cli import app

runner = CliRunner()


def test_list_runs_with_config(tmp_path: Path) -> None:
    config = write_config(tmp_path, VALID)

    result = runner.invoke(app, ["--config", str(config), "list"])

    assert result.exit_code == 0
    assert "imap.example.com" in result.output


def test_missing_config_is_a_clean_error(tmp_path: Path) -> None:
    result = runner.invoke(app, ["--config", str(tmp_path / "nope.yaml"), "list"])

    assert result.exit_code == 1
    assert "Configuration file not found" in result.output
    assert "Traceback" not in result.output


def test_invalid_config_is_a_clean_error(tmp_path: Path) -> None:
    config = write_config(tmp_path, "imap: {}\n")

    result = runner.invoke(app, ["--config", str(config), "list"])

    assert result.exit_code == 1
    assert "Error:" in result.output


def test_help_works_without_config() -> None:
    result = runner.invoke(app, ["--config", "/nonexistent.yaml", "--help"])

    assert result.exit_code == 0
