from typer.testing import CliRunner

from umail.cli import app

runner = CliRunner()


def test_folder_without_subcommand_shows_help() -> None:
    result = runner.invoke(app, ["folder"])

    assert "list" in result.output
    assert "Work with IMAP folders" in result.output


def test_old_flat_command_is_gone() -> None:
    result = runner.invoke(app, ["list-folders"])

    assert result.exit_code == 2
