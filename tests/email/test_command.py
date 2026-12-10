from typer.testing import CliRunner

from tests.helpers import content
from umail.cli import app

runner = CliRunner()


def test_email_without_subcommand_shows_the_commands() -> None:
    result = runner.invoke(app, ["email"])

    words = {word for line in content(result.output) for word in line.split()}
    assert {"list", "search", "read", "new", "move", "delete"} <= words
    assert "Work with email messages" in " ".join(content(result.output))
