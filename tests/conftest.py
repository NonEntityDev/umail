import logging
import os
import time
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


@pytest.fixture
def utc() -> Iterator[None]:
    """Run with TZ=UTC so local-time conversions are deterministic."""
    old = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    yield
    if old is None:
        del os.environ["TZ"]
    else:
        os.environ["TZ"] = old
    time.tzset()
