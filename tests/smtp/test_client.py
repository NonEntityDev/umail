import smtplib
import ssl
from email.message import EmailMessage
from types import SimpleNamespace
from typing import override

import pytest

from umail.config import Security, ServerConfig
from umail.smtp import client


def server(security: Security) -> ServerConfig:
    return ServerConfig(
        host="smtp.x.com",
        port=587,
        username="me@x.com",
        password_command="echo s3cret",
        security=security,
        name="Me",
        email="me@x.com",
    )


class FakeSMTP:
    calls: list[str]
    fail_on: str | None = None

    def __init__(self, host: str, port: int, **kwargs: object) -> None:
        FakeSMTP.calls = [f"{type(self).__name__}({host}:{port})"]
        assert kwargs.get("timeout") == client.TIMEOUT_SECONDS

    def _step(self, name: str) -> None:
        FakeSMTP.calls.append(name)
        if FakeSMTP.fail_on == name:
            raise smtplib.SMTPAuthenticationError(535, b"bad login s3cret")

    def starttls(self, *, context: ssl.SSLContext) -> None:
        assert context.verify_mode == ssl.CERT_REQUIRED
        self._step("starttls")

    def login(self, user: str, password: str) -> None:
        assert (user, password) == ("me@x.com", "s3cret")
        self._step("login")

    def send_message(
        self, _msg: EmailMessage, *, from_addr: str, to_addrs: list[str]
    ) -> None:
        self._step(f"send {from_addr} -> {','.join(to_addrs)}")

    def quit(self) -> None:
        FakeSMTP.calls.append("quit")

    def close(self) -> None:
        FakeSMTP.calls.append("close")


class FakeSMTPSSL(FakeSMTP):
    def __init__(self, host: str, port: int, **kwargs: object) -> None:
        super().__init__(host, port, **kwargs)
        assert isinstance(kwargs.get("context"), ssl.SSLContext)


def install(monkeypatch: pytest.MonkeyPatch, smtp: object = FakeSMTP) -> None:
    fake = SimpleNamespace(
        SMTP=smtp, SMTP_SSL=FakeSMTPSSL, SMTPException=smtplib.SMTPException
    )
    monkeypatch.setattr(client, "smtplib", fake)


@pytest.fixture(autouse=True)
def fake_smtplib(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeSMTP.fail_on = None
    FakeSMTP.calls = []
    install(monkeypatch)


def message() -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = "x"
    return msg


def test_ssl_uses_smtp_ssl() -> None:
    client.send(server(Security.SSL), message(), ["a@x.com"])

    assert FakeSMTP.calls == [
        "FakeSMTPSSL(smtp.x.com:587)",
        "login",
        "send me@x.com -> a@x.com",
        "quit",
    ]


def test_starttls_upgrades_before_login() -> None:
    client.send(server(Security.STARTTLS), message(), ["a@x.com", "b@x.com"])

    assert FakeSMTP.calls == [
        "FakeSMTP(smtp.x.com:587)",
        "starttls",
        "login",
        "send me@x.com -> a@x.com,b@x.com",
        "quit",
    ]


def test_none_does_not_upgrade() -> None:
    client.send(server(Security.NONE), message(), ["a@x.com"])

    assert "starttls" not in FakeSMTP.calls


def test_smtp_error_becomes_send_error_without_the_password() -> None:
    FakeSMTP.fail_on = "login"

    with pytest.raises(client.SendError) as info:
        client.send(server(Security.STARTTLS), message(), ["a@x.com"])

    assert "\n" not in str(info.value)
    assert "s3cret" not in str(info.value)
    assert "535" in str(info.value)
    assert FakeSMTP.calls[-1] in ("quit", "close")


def test_connection_refused_becomes_send_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> object:
        raise ConnectionRefusedError(111, "Connection refused")

    install(monkeypatch, refuse)

    with pytest.raises(client.SendError, match=r"smtp\.x\.com:587.*refused"):
        client.send(server(Security.STARTTLS), message(), ["a@x.com"])


def test_tls_failure_becomes_send_error(monkeypatch: pytest.MonkeyPatch) -> None:
    class BadTLS(FakeSMTP):
        @override
        def starttls(self, *, context: ssl.SSLContext) -> None:
            raise ssl.SSLCertVerificationError("certificate verify failed")

    install(monkeypatch, BadTLS)

    with pytest.raises(client.SendError, match="certificate"):
        client.send(server(Security.STARTTLS), message(), ["a@x.com"])

    assert "login" not in FakeSMTP.calls


def test_bad_password_command_becomes_send_error() -> None:
    bad = ServerConfig(
        host="smtp.x.com",
        port=587,
        username="me@x.com",
        password_command="/nonexistent/command",
        security=Security.SSL,
        name="Me",
        email="me@x.com",
    )

    with pytest.raises(client.SendError):
        client.send(bad, message(), ["a@x.com"])

    assert FakeSMTP.calls == []


def test_a_given_password_is_used_without_running_the_command() -> None:
    config = server(Security.SSL)
    config = ServerConfig(
        host=config.host,
        port=config.port,
        username=config.username,
        password_command="/nonexistent/never-run",
        security=config.security,
        name=config.name,
        email=config.email,
    )

    client.send(config, message(), ["a@x.com"], "s3cret")

    assert "login" in FakeSMTP.calls
