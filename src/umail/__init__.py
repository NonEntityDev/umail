"""umail: a CLI utility to read, reply and forward emails from IMAP accounts."""

from importlib.metadata import PackageNotFoundError, version

try:
    # The one place the version is written is pyproject.toml.
    __version__ = version("umail")
except PackageNotFoundError:  # run from a source tree that was never installed
    __version__ = "unknown"
