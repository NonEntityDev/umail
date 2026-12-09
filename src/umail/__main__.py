"""Allow running the package with ``python -m umail``."""

import logging

from umail.cli import app
from umail.infra.logging import initialize_logging

logger = logging.getLogger(__name__)


def main() -> None:
    initialize_logging()
    logger.debug("Initializing umail...")
    app(prog_name="umail")


if __name__ == "__main__":
    main()
