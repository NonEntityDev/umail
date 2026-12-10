"""Loading of the IMAP and SMTP account configuration."""

import logging
import os
import shlex
import stat
import subprocess  # nosec B404
from collections.abc import Hashable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TextIO, cast, override

import yaml

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path("~/.umail.yaml")
PASSWORD_COMMAND_TIMEOUT_SECONDS = 60
_SECTIONS = ("imap", "smtp")
_MERGE_TAG = "tag:yaml.org,2002:merge"


CONFIG_TEMPLATE = """\
# umail configuration. Keep this file private: it names commands that umail runs.
#
# password_command is run WITHOUT a shell (no pipes, no $(...)) and must print
# the password on stdout, e.g. "pass show mail/imap" or "gpg -qd ~/.umail.gpg".
# security is one of: none, ssl, starttls.
#
# Rename "mailbox" to anything you like. The first mailbox in this file is the one
# used when you don't pass --mailbox. Add more entries for more mailboxes.

mailbox:
  imap:
    host: imap.example.com
    port: 993
    username: you@example.com
    password_command: pass show umail/imap
    security: ssl
    name: Your Name
    email: you@example.com

  smtp:
    host: smtp.example.com
    port: 587
    username: you@example.com
    password_command: pass show umail/smtp
    security: starttls
    name: Your Name
    email: you@example.com
"""


class ConfigError(Exception):
    """The configuration is missing, unsafe or invalid."""


class Security(StrEnum):
    NONE = "none"
    SSL = "ssl"
    STARTTLS = "starttls"


@dataclass(frozen=True)
class ServerConfig:
    """Connection details and identity for one server (IMAP or SMTP)."""

    host: str
    port: int
    username: str
    password_command: str
    security: Security
    name: str
    email: str


@dataclass(frozen=True)
class Config:
    """The settings of one mailbox."""

    mailbox: str
    imap: ServerConfig
    smtp: ServerConfig


def _check_file_safety(path: Path) -> None:
    """Refuse files that someone other than the current user could tamper with.

    The file contains a command that will be executed, so it must not be
    writable by group/others nor owned by another user.
    """
    st = path.stat()
    if st.st_uid != os.getuid():
        raise ConfigError(f"{path} must be owned by the current user")
    if st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ConfigError(
            f"{path} must not be writable by group or others (try: chmod 600 {path})"
        )


def _require_str(data: dict[str, object], section: str, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(
            f"'{section}.{key}' is required and must be a non-empty string"
        )
    return value.strip()


def _require_port(data: dict[str, object], section: str) -> int:
    value = data.get("port")
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"'{section}.port' is required and must be an integer")
    if not 1 <= value <= 65535:
        raise ConfigError(f"'{section}.port' must be between 1 and 65535")
    return value


def _require_security(data: dict[str, object], section: str) -> Security:
    value = _require_str(data, section, "security").lower()
    try:
        return Security(value)
    except ValueError:
        allowed = ", ".join(s.value for s in Security)
        raise ConfigError(f"'{section}.security' must be one of: {allowed}") from None


def _parse_server(mailbox: dict[str, object], name: str, section: str) -> ServerConfig:
    where = f"{name}.{section}"
    raw = mailbox.get(section)
    if not isinstance(raw, dict):
        raise ConfigError(f"Section '{where}' is required and must be a mapping")
    data = cast(dict[str, object], raw)
    return ServerConfig(
        host=_require_str(data, where, "host"),
        port=_require_port(data, where),
        username=_require_str(data, where, "username"),
        password_command=_require_str(data, where, "password_command"),
        security=_require_security(data, where),
        name=_require_str(data, where, "name"),
        email=_require_str(data, where, "email"),
    )


class _UniqueKeyLoader(yaml.SafeLoader):
    """A safe loader that refuses a key written twice in the same mapping.

    PyYAML keeps the last one, which would silently replace a whole mailbox.
    """

    @override
    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[Hashable, object]:
        seen: set[str] = set()
        for key, _ in cast(list[tuple[yaml.Node, yaml.Node]], node.value):
            # "<<: *anchor" merges are not keys of their own.
            if not isinstance(key, yaml.ScalarNode):
                continue
            tag: str = key.tag
            if tag == _MERGE_TAG:
                continue
            written = str(key.value)  # pyright: ignore[reportAny]
            if written in seen:
                where = str(self.name)  # pyright: ignore[reportAny]
                raise ConfigError(f"Duplicate key {written!r} in {where}")
            seen.add(written)
        return super().construct_mapping(node, deep=deep)


def _read_yaml(stream: TextIO) -> object:
    # Safe: _UniqueKeyLoader is a SafeLoader.
    # The nosec marker is last: bandit reads everything that follows it.
    loaded: object = yaml.load(stream, Loader=_UniqueKeyLoader)  # pyright: ignore[reportAny]  # noqa: S506  # nosec B506
    return loaded


def _is_old_layout(root: dict[object, object]) -> bool:
    """Whether ``imap``/``smtp`` are at the top level, as before mailboxes."""
    for section in _SECTIONS:
        value = root.get(section)
        if isinstance(value, dict) and "host" in value:
            return True
    return False


def _parse_mailbox(name: object, raw: object) -> Config:
    if not isinstance(name, str):
        raise ConfigError(f"Mailbox name {name!r} must be text; put it in quotes")
    if not name.strip():
        raise ConfigError("A mailbox name must not be empty")
    if not isinstance(raw, dict):
        raise ConfigError(f"Mailbox {name!r} must be a mapping with 'imap' and 'smtp'")
    data = cast(dict[str, object], raw)
    for section in data:
        if section not in _SECTIONS:
            raise ConfigError(
                f"Unknown section '{name}.{section}'; a mailbox has 'imap' and 'smtp'"
            )
    return Config(
        mailbox=name,
        imap=_parse_server(data, name, "imap"),
        smtp=_parse_server(data, name, "smtp"),
    )


def load_config(path: Path | None = None, mailbox: str | None = None) -> Config:
    """Load the configuration and return the settings of one mailbox.

    That is ``mailbox``, or the first one declared in the file. Every mailbox is
    validated. Defaults to ``~/.umail.yaml``. The password is not resolved here;
    see :func:`resolve_password`.
    """
    path = (path or DEFAULT_CONFIG_PATH).expanduser()
    logger.debug("Loading configuration from %s", path)
    try:
        _check_file_safety(path)
        with path.open(encoding="utf-8") as f:
            raw = _read_yaml(f)
    except FileNotFoundError:
        raise ConfigError(f"Configuration file not found: {path}") from None
    except OSError as e:
        raise ConfigError(f"Cannot read {path}: {e.strerror}") from e
    except yaml.YAMLError as e:
        raise ConfigError(f"Invalid YAML in {path}: {e}") from e

    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must contain a YAML mapping")
    root = cast(dict[object, object], raw)
    if _is_old_layout(root):
        raise ConfigError(
            f"{path} uses the old layout; put its 'imap' and 'smtp' blocks under"
            + " a mailbox name, e.g. 'mailbox:'"
        )
    if not root:
        raise ConfigError(f"{path} declares no mailbox")
    # A dict keeps the order of the file, so the first one is the default.
    configs = [_parse_mailbox(name, value) for name, value in root.items()]
    if mailbox is None:
        config = configs[0]
    else:
        found = [c for c in configs if c.mailbox == mailbox]
        if not found:
            names = ", ".join(c.mailbox for c in configs)
            raise ConfigError(
                f"Unknown mailbox {mailbox!r}. The configuration has: {names}"
            )
        config = found[0]
    logger.debug(
        "Loaded mailbox %s: imap=%s:%d (%s), smtp=%s:%d (%s)",
        config.mailbox,
        config.imap.host,
        config.imap.port,
        config.imap.security,
        config.smtp.host,
        config.smtp.port,
        config.smtp.security,
    )
    return config


def resolve_password(config: ServerConfig) -> str:
    """Run ``password_command`` and return its output as the password.

    The command is split with shell quoting rules but executed *without* a
    shell, so operators such as ``;``, ``|`` or ``$(...)`` are not interpreted.
    A leading ``~`` in an argument is expanded. Neither the output nor the
    password is ever logged.
    """
    try:
        argv = [os.path.expanduser(a) for a in shlex.split(config.password_command)]
    except ValueError as e:
        raise ConfigError(f"Invalid password_command: {e}") from e
    if not argv:
        raise ConfigError("password_command is empty")

    logger.debug("Running password command: %s", argv[0])
    try:
        result = subprocess.run(  # noqa: S603  # nosec B603
            argv,
            capture_output=True,
            text=True,
            check=False,
            timeout=PASSWORD_COMMAND_TIMEOUT_SECONDS,
        )
    except FileNotFoundError:
        raise ConfigError(f"Password command not found: {argv[0]}") from None
    except subprocess.TimeoutExpired:
        raise ConfigError("Password command timed out") from None
    except OSError as e:
        raise ConfigError(f"Cannot run password command: {e.strerror}") from e

    if result.returncode != 0:
        detail = result.stderr.strip()
        raise ConfigError(
            f"Password command failed (exit {result.returncode})"
            + (f": {detail}" if detail else "")
        )

    password = result.stdout.rstrip("\r\n")
    if not password:
        raise ConfigError("Password command produced no output")
    return password


def write_default_config(path: Path, *, force: bool = False) -> Path:
    """Create a configuration file with every expected attribute.

    The file is created with mode 0600. An existing file is only replaced
    when ``force`` is true. Returns the path that was written.
    """
    path = path.expanduser()
    logger.debug("Writing default configuration to %s (force=%s)", path, force)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if force else os.O_EXCL)
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError:
        raise ConfigError(f"{path} already exists (use --force to overwrite)") from None
    except OSError as e:
        raise ConfigError(f"Cannot write {path}: {e.strerror}") from e
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(CONFIG_TEMPLATE)
    logger.debug("Default configuration written to %s with mode 0600", path)
    return path
