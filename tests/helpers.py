from pathlib import Path

VALID = """\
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


def write_config(tmp_path: Path, content: str, mode: int = 0o600) -> Path:
    path = tmp_path / "umail.yaml"
    path.write_text(content, encoding="utf-8")
    path.chmod(mode)
    return path
