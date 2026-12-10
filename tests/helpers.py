import re
from pathlib import Path
from types import SimpleNamespace

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_RULE_CHARACTERS = set("─━│┃┌┐└┘├┤┬┴┼═ ")

VALID = """\
mailbox:
  imap:
    host: imap.example.com
    port: 993
    username: andre
    password_command: echo secret
    security: ssl
    name: Andre Silva
    email: andre@example.com
  smtp:
    host: smtp.example.com
    port: 587
    username: andre-smtp
    password_command: echo smtp-secret
    security: starttls
    name: Andre Silva
    email: andre@example.com
"""


def fake_credentials(mailbox: str = "work") -> object:
    """What a command asks the credentials for: the mailbox it is working on."""
    config = SimpleNamespace(mailbox=mailbox)
    return SimpleNamespace(config=lambda: config)


def write_config(tmp_path: Path, content: str, mode: int = 0o600) -> Path:
    path = tmp_path / "umail.yaml"
    path.write_text(content, encoding="utf-8")
    path.chmod(mode)
    return path


def content(text: str) -> list[str]:
    """What ``text`` says, without how it is laid out.

    Runs of blanks become one space, and blank lines and lines made only of rule
    or border characters are dropped. Assert on this, not on columns, padding,
    borders or spacing.
    """
    lines = [" ".join(line.split()) for line in _ANSI.sub("", text).splitlines()]
    return [line for line in lines if line and not set(line) <= _RULE_CHARACTERS]
