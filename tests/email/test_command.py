from typer.testing import CliRunner

from umail.cli import app

runner = CliRunner()


def test_email_without_subcommand_shows_the_commands() -> None:
    result = runner.invoke(app, ["email"])

    words = set(result.output.split())
    assert {"list", "search", "read", "new", "move", "delete"} <= words
    assert "Work with email messages" in result.output
