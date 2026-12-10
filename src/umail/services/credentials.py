"""Lazily loaded configuration and cached passwords, once per command."""

from pathlib import Path
from typing import final

from umail.config import (
    Config,
    ConfigError,
    ServerConfig,
    load_config,
    resolve_password,
)
from umail.errors import ConfigurationError


@final
class Credentials:
    """Loads the configuration on first use and runs each password command once."""

    def __init__(self, config_path: Path, mailbox: str | None = None) -> None:
        self.config_path = config_path
        self.mailbox = mailbox
        self._config: Config | None = None
        self._imap_password: str | None = None
        self._smtp_password: str | None = None

    def config(self) -> Config:
        if self._config is None:
            try:
                self._config = load_config(self.config_path, self.mailbox)
            except ConfigError as e:
                raise ConfigurationError(str(e)) from e
        return self._config

    def imap_password(self) -> str:
        if self._imap_password is None:
            self._imap_password = self._resolve(self.config().imap)
        return self._imap_password

    def smtp_password(self) -> str:
        if self._smtp_password is None:
            self._smtp_password = self._resolve(self.config().smtp)
        return self._smtp_password

    @staticmethod
    def _resolve(server: ServerConfig) -> str:
        try:
            return resolve_password(server)
        except ConfigError as e:
            raise ConfigurationError(str(e)) from e
