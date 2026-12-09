from typer.testing import CliRunner

from umail.cli import app

runner = CliRunner()


def test_list_runs() -> None:
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0
