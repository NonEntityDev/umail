from pathlib import Path

import pytest
import typer

from tests.helpers import VALID, write_config
from umail.context import AppContext


def test_load_config_returns_the_config(tmp_path: Path) -> None:
    config = AppContext(write_config(tmp_path, VALID)).load_config()

    assert config.imap.host == "imap.example.com"


def test_missing_config_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(typer.Exit) as exc:
        AppContext(tmp_path / "nope.yaml").load_config()

    assert exc.value.exit_code == 1
    assert "Configuration file not found" in capsys.readouterr().err


def test_invalid_config_is_a_clean_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(typer.Exit) as exc:
        AppContext(write_config(tmp_path, "imap: {}\n")).load_config()

    assert exc.value.exit_code == 1
    assert "Error:" in capsys.readouterr().err
