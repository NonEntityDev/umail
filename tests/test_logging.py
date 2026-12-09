import logging

import pytest

from umail.infra.logging import initialize_logging


def test_initialize_logging_writes_to_console(
    capsys: pytest.CaptureFixture[str],
) -> None:
    initialize_logging(logging.DEBUG)

    logging.getLogger("umail.test").info("hello")

    err = capsys.readouterr().err
    assert "INFO" in err
    assert "umail.test: hello" in err


def test_initialize_logging_is_idempotent() -> None:
    initialize_logging()
    initialize_logging()

    assert len(logging.getLogger().handlers) == 1


@pytest.mark.parametrize("value", ["DEBUG", "debug", " Debug ", "10"])
def test_level_from_environment(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("UMAIL_LOGGING_LEVEL", value)

    initialize_logging()

    assert logging.getLogger().level == logging.DEBUG


def test_default_level_is_info(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UMAIL_LOGGING_LEVEL", raising=False)

    initialize_logging()

    assert logging.getLogger().level == logging.INFO


def test_explicit_level_overrides_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UMAIL_LOGGING_LEVEL", "DEBUG")

    initialize_logging(logging.ERROR)

    assert logging.getLogger().level == logging.ERROR


def test_invalid_environment_value_falls_back_with_warning(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("UMAIL_LOGGING_LEVEL", "LOUD")

    initialize_logging()

    assert logging.getLogger().level == logging.INFO
    assert "Invalid UMAIL_LOGGING_LEVEL='LOUD'" in capsys.readouterr().err
