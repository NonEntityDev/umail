import tomllib
from importlib import metadata
from pathlib import Path
from typing import cast

from typer.testing import CliRunner

import umail
from umail.cli import app

runner = CliRunner()


def test_help_works_without_config() -> None:
    result = runner.invoke(app, ["--config", "/nonexistent.yaml", "--help"])

    assert result.exit_code == 0


def test_init_config_output_goes_to_stdout_without_log_prefix(tmp_path: Path) -> None:
    result = runner.invoke(app, ["config", "init", str(tmp_path / "c.yaml")])

    assert result.output.startswith("Created")


def test_version_prints_the_installed_version() -> None:
    result = runner.invoke(app, ["--config", "/nonexistent.yaml", "version"])

    assert result.exit_code == 0
    assert result.output == f"umail {metadata.version('umail')}\n"


def test_the_version_is_the_one_in_pyproject() -> None:
    pyproject = Path(__file__).parent.parent / "pyproject.toml"
    project = cast(
        dict[str, str], tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
    )

    assert umail.__version__ == project["version"]
