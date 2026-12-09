from typer.testing import CliRunner

from umail.cli import app

runner = CliRunner()


def test_config_without_subcommand_shows_help() -> None:
    result = runner.invoke(app, ["config"])

    assert "init" in result.output
    assert "Manage the configuration file" in result.output


def test_old_flat_command_is_gone() -> None:
    result = runner.invoke(app, ["init-config"])

    assert result.exit_code == 2
