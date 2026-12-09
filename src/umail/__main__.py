"""Allow running the package with ``python -m umail``."""

from umail.cli import app

if __name__ == "__main__":
    app(prog_name="umail")
