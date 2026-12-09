"""Application logging configuration."""

import logging
import os
from typing import override

from rich.text import Text

from umail.infra.console import err

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
_LEVEL_STYLES = {
    logging.DEBUG: "dim",
    logging.INFO: "",
    logging.WARNING: "yellow",
    logging.ERROR: "red",
    logging.CRITICAL: "bold red",
}


class ConsoleHandler(logging.Handler):
    """Print log records on the shared stderr console, colored by level.

    Records are printed as plain text (no rich markup) and never wrapped, so
    long paths stay intact and greppable.
    """

    @override
    def emit(self, record: logging.LogRecord) -> None:
        try:
            style = _LEVEL_STYLES.get(record.levelno, "")
            err.print(Text(self.format(record), style=style), soft_wrap=True)
        except Exception:  # noqa: BLE001
            self.handleError(record)


LEVEL_ENV_VAR = "UMAIL_LOGGING_LEVEL"
DEFAULT_LEVEL = logging.INFO


def _parse_level(value: str) -> int | None:
    """Convert a level name (case-insensitive) or number to a logging level."""
    value = value.strip()
    if value.isdigit():
        return int(value)
    return logging.getLevelNamesMapping().get(value.upper())


def initialize_logging(level: int | str | None = None) -> None:
    """Configure the root logger to write to the stderr console.

    The level is taken from ``level`` if given, otherwise from the
    ``UMAIL_LOGGING_LEVEL`` environment variable (e.g. ``DEBUG``), otherwise
    it defaults to ``INFO``. An invalid environment value falls back to the
    default and emits a warning.

    Safe to call more than once: any previously installed root handlers are
    replaced instead of duplicated.
    """
    invalid_env: str | None = None
    if level is None:
        raw = os.environ.get(LEVEL_ENV_VAR)
        if raw:
            level = _parse_level(raw)
            if level is None:
                invalid_env = raw
        level = DEFAULT_LEVEL if level is None else level

    logging.basicConfig(
        level=level, format=LOG_FORMAT, handlers=[ConsoleHandler()], force=True
    )

    if invalid_env is not None:
        logging.getLogger(__name__).warning(
            "Invalid %s=%r, using %s",
            LEVEL_ENV_VAR,
            invalid_env,
            logging.getLevelName(DEFAULT_LEVEL),
        )
