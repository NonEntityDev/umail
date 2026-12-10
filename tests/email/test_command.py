from typer.testing import CliRunner

from umail.cli import app

runner = CliRunner()


def test_email_without_subcommand_shows_help() -> None:
    result = runner.invoke(app, ["email"])

    assert "search" in result.output
    assert "Work with email messages" in result.output
