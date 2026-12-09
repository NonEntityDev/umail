import logging
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _reset_root_logger() -> Iterator[None]:
    """Undo initialize_logging() so tests don't leak handlers or levels."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)
