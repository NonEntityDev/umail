"""Sending a message through the configured SMTP server."""

import logging
import smtplib
import ssl
from collections.abc import Sequence
from email.message import EmailMessage

from umail.config import ConfigError, Security, ServerConfig, resolve_password

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 60


class SendError(Exception):
    """The message could not be sent; the message is one line, with no secrets."""


def send(
    server: ServerConfig,
    message: EmailMessage,
    recipients: Sequence[str],
    password: str | None = None,
) -> None:
    """Send ``message`` to ``recipients`` (the envelope, which may include Bcc).

    ``password`` is used as is; when ``None`` the ``password_command`` runs.
    """
    if password is None:
        try:
            password = resolve_password(server)
        except ConfigError as e:
            raise SendError(str(e)) from e
    secret = password

    where = f"{server.host}:{server.port}"
    logger.debug("Connecting to %s (%s)", where, server.security)
    smtp: smtplib.SMTP | None = None

    def one_line(error: BaseException) -> str:
        # Never show the password, even if a server echoes it back.
        text = " ".join(str(error).split())
        return text.replace(secret, "***") if secret else text

    try:
        context = ssl.create_default_context()
        if server.security is Security.SSL:
            smtp = smtplib.SMTP_SSL(
                server.host, server.port, timeout=TIMEOUT_SECONDS, context=context
            )
        else:
            smtp = smtplib.SMTP(server.host, server.port, timeout=TIMEOUT_SECONDS)
            if server.security is Security.STARTTLS:
                _ = smtp.starttls(context=context)
        _ = smtp.login(server.username, secret)
        _ = smtp.send_message(
            message, from_addr=server.email, to_addrs=list(recipients)
        )
    except smtplib.SMTPException as e:
        raise SendError(f"SMTP error from {where}: {one_line(e)}") from e
    except ssl.SSLError as e:
        raise SendError(f"TLS error with {where}: {one_line(e)}") from e
    except OSError as e:
        raise SendError(f"Cannot connect to {where}: {one_line(e)}") from e
    finally:
        if smtp is not None:
            _close(smtp)


def _close(smtp: smtplib.SMTP) -> None:
    try:
        _ = smtp.quit()
    except smtplib.SMTPException, OSError:
        smtp.close()
