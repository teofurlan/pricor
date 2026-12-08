"""SMTP and local-log adapters for password reset emails."""

import ipaddress
import logging
import math
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Literal

from pricor.workspaces.ports.password_reset_mailer import PasswordResetDeliveryError

logger = logging.getLogger(__name__)

SmtpTlsMode = Literal["starttls", "ssl", "none"]
_VALID_TLS_MODES = ("starttls", "ssl", "none")
_FORBIDDEN_ADDR_CHARS = frozenset(',;<>"()\\:[]')


def _normalize_smtp_host(raw: str) -> str:
    host = raw.strip()
    if host.startswith("[") and host.endswith("]"):
        inner = host[1:-1]
        try:
            ip = ipaddress.ip_address(inner)
        except ValueError as error:
            raise ValueError("PRICOR_SMTP_HOST must be a valid host name") from error
        if not isinstance(ip, ipaddress.IPv6Address):
            raise ValueError("PRICOR_SMTP_HOST must be a valid host name")
        return inner
    return host


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _has_control_chars(value: str) -> bool:
    return any(ch in value for ch in ("\r", "\n", "\x00"))


def _has_forbidden_recipient_chars(value: str) -> bool:
    return _has_control_chars(value) or any(ch in _FORBIDDEN_ADDR_CHARS or ch.isspace() for ch in value)


@dataclass(frozen=True)
class SmtpConfig:
    """Generic SMTP connection parameters read from environment variables."""

    host: str
    from_address: str
    port: int = 587
    username: str | None = None
    password: str | None = field(default=None, repr=False)
    tls: SmtpTlsMode = "starttls"
    timeout: float = 10.0

    def __post_init__(self) -> None:
        if _has_control_chars(self.host):
            raise ValueError("PRICOR_SMTP_HOST must be a valid host name")
        host = _normalize_smtp_host(self.host)
        if not host or any(ch.isspace() for ch in host):
            raise ValueError("PRICOR_SMTP_HOST must be a valid host name")
        if _has_control_chars(self.from_address):
            raise ValueError("PRICOR_SMTP_FROM must be a valid email address")
        from_addr = self.from_address.strip()
        if not from_addr:
            raise ValueError("PRICOR_SMTP_FROM must be a valid email address")
        if not (1 <= self.port <= 65535):
            raise ValueError("PRICOR_SMTP_PORT must be between 1 and 65535")
        if self.tls not in _VALID_TLS_MODES:
            raise ValueError(f"PRICOR_SMTP_TLS must be one of: {', '.join(_VALID_TLS_MODES)}")
        if self.tls == "none":
            if not _is_loopback_host(host):
                raise ValueError("PRICOR_SMTP_TLS='none' is only allowed for loopback SMTP hosts")
            if self.username or self.password:
                raise ValueError("SMTP authentication requires TLS ('starttls' or 'ssl')")
        if not math.isfinite(self.timeout) or self.timeout <= 0:
            raise ValueError("PRICOR_SMTP_TIMEOUT must be a finite positive number of seconds")
        object.__setattr__(self, "host", host)
        object.__setattr__(self, "from_address", from_addr)


class LogPasswordResetMailer:
    """Local fallback: writes the password reset link to the log without external services."""

    def send_password_reset(self, email: str, reset_url: str) -> None:
        logger.info("Password reset link for %s: %s", email, reset_url)


class SmtpPasswordResetMailer:
    """Sends password reset emails through a generic SMTP server."""

    def __init__(
        self,
        config: SmtpConfig,
        *,
        smtp_factory: Callable[..., smtplib.SMTP] = smtplib.SMTP,
        smtp_ssl_factory: Callable[..., smtplib.SMTP_SSL] = smtplib.SMTP_SSL,
    ) -> None:
        self._config = config
        self._smtp_factory = smtp_factory
        self._smtp_ssl_factory = smtp_ssl_factory

    def send_password_reset(self, email: str, reset_url: str) -> None:
        if _has_forbidden_recipient_chars(email) or _has_control_chars(reset_url):
            raise PasswordResetDeliveryError("invalid email header or reset URL")

        message = EmailMessage()
        message["Subject"] = "Restablecer tu contraseña en Pricor"
        message["From"] = self._config.from_address
        message["To"] = email
        message.set_content(
            "Recibimos un pedido para restablecer la contraseña de tu cuenta en Pricor.\n\n"
            f"Abrí este enlace para elegir una contraseña nueva:\n{reset_url}\n\n"
            "El enlace vence en 1 hora y sirve una sola vez.\n"
            "Si no pediste este cambio, podés ignorar este correo.\n"
        )

        try:
            if self._config.tls == "ssl":
                context = ssl.create_default_context()
                client = self._smtp_ssl_factory(
                    self._config.host,
                    self._config.port,
                    timeout=self._config.timeout,
                    context=context,
                )
            else:
                client = self._smtp_factory(
                    self._config.host,
                    self._config.port,
                    timeout=self._config.timeout,
                )

            with client as conn:
                conn.ehlo()
                if self._config.tls == "starttls":
                    conn.starttls(context=ssl.create_default_context())
                    conn.ehlo()
                if self._config.username:
                    conn.login(self._config.username, self._config.password or "")
                conn.send_message(message, to_addrs=[email])
        except (smtplib.SMTPException, OSError) as error:
            logger.warning("SMTP password reset delivery failed (%s)", type(error).__name__)
            raise PasswordResetDeliveryError("failed to send password reset email") from error
