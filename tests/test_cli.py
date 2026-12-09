from pathlib import Path

from typer.testing import CliRunner

from umail.cli import app

runner = CliRunner()


def test_help_works_without_config() -> None:
    result = runner.invoke(app, ["--config", "/nonexistent.yaml", "--help"])

    assert result.exit_code == 0


def test_init_config_output_goes_to_stdout_without_log_prefix(tmp_path: Path) -> None:
    result = runner.invoke(app, ["config", "init", str(tmp_path / "c.yaml")])

    assert result.output.startswith("Created")
