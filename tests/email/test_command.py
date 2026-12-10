from typer.testing import CliRunner

from umail.cli import app

runner = CliRunner()


def test_email_without_subcommand_shows_help() -> None:
    result = runner.invoke(app, ["email"])

    commands = [
        line.split()[1] for line in result.output.splitlines() if line.startswith("│ ")
    ]
    assert "list" in commands
    assert "search" not in commands
    assert "Work with email messages" in result.output
