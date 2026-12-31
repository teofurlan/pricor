"""SMTP and local-log adapters for password reset emails."""

import html
import ipaddress
import logging
import math
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Literal
from urllib.parse import urlsplit

from pricor.workspaces.ports.password_reset_mailer import PasswordResetDeliveryError

logger = logging.getLogger(__name__)

SmtpTlsMode = Literal["starttls", "ssl", "none"]
_VALID_TLS_MODES = ("starttls", "ssl", "none")
_FORBIDDEN_ADDR_CHARS = frozenset(',;<>"()\\:[]')
_ALLOWED_RESET_URL_SCHEMES = frozenset(("http", "https"))
PASSWORD_RESET_SUBJECT = "Restablecer tu contraseña en Pricor"
_UI_FONT_STACK = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
_MONO_FONT_STACK = "ui-monospace,'Cascadia Mono',Consolas,monospace"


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


def _is_valid_reset_url(value: str) -> bool:
    if not value or _has_control_chars(value) or any(ch.isspace() for ch in value):
        return False
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        return False
    return parsed.scheme.lower() in _ALLOWED_RESET_URL_SCHEMES and bool(parsed.hostname)


def build_password_reset_text(reset_url: str) -> str:
    """Build the plain-text fallback body for a password reset email."""
    return (
        "Recibimos un pedido para restablecer la contraseña de tu cuenta en Pricor.\n\n"
        f"Abrí este enlace para elegir una contraseña nueva:\n{reset_url}\n\n"
        "El enlace vence en 1 hora y sirve una sola vez.\n"
        "Si no pediste este cambio, podés ignorar este correo.\n"
    )


def build_password_reset_html(reset_url: str) -> str:
    """Build an email-client-safe HTML body matching Pricor's Sereno visual language."""
    escaped_url = html.escape(reset_url, quote=True)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="es">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1.0">\n'
        '<meta name="color-scheme" content="light">\n'
        '<meta name="supported-color-schemes" content="light">\n'
        f"<title>{PASSWORD_RESET_SUBJECT}</title>\n"
        "</head>\n"
        f'<body style="margin:0;padding:0;background-color:#f5f5f7;color:#1d1d1f;font-family:{_UI_FONT_STACK};-webkit-text-size-adjust:100%;">\n'
        '<div style="display:none;max-height:0;overflow:hidden;opacity:0;font-size:1px;line-height:1px;color:#f5f5f7;">'
        "Abrí el enlace para elegir una contraseña nueva. Vence en 1 hora y sirve una sola vez."
        "</div>\n"
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" bgcolor="#f5f5f7" style="width:100%;table-layout:fixed;background-color:#f5f5f7;border-collapse:collapse;">\n'
        "<tr>\n"
        '<td align="center" style="padding:32px 16px 40px 16px;">\n'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="width:100%;max-width:520px;table-layout:fixed;margin:0 auto;border-collapse:collapse;">\n'
        "<tr>\n"
        f'<td style="padding:0 4px 16px 4px;font-family:{_UI_FONT_STACK};font-size:20px;line-height:1.2;font-weight:700;letter-spacing:-0.02em;color:#1d1d1f;text-align:left;">'
        "Pricor"
        "</td>\n"
        "</tr>\n"
        "<tr>\n"
        '<td style="padding:0;">\n'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" bgcolor="#ffffff" style="width:100%;table-layout:fixed;background-color:#ffffff;border:1px solid #d9d9de;border-radius:16px;border-collapse:separate;border-spacing:0;">\n'
        "<tr>\n"
        '<td style="padding:28px 24px;text-align:left;">\n'
        f'<h1 style="margin:0 0 12px 0;font-family:{_UI_FONT_STACK};font-size:24px;line-height:1.2;font-weight:700;letter-spacing:-0.025em;color:#1d1d1f;">'
        "Restablecé tu contraseña"
        "</h1>\n"
        f'<p style="margin:0 0 24px 0;font-family:{_UI_FONT_STACK};font-size:15px;line-height:1.55;color:#1d1d1f;">'
        "Recibimos un pedido para restablecer la contraseña de tu cuenta en Pricor. "
        "Hacé clic en el botón para elegir una nueva:"
        "</p>\n"
        '<table role="presentation" cellspacing="0" cellpadding="0" border="0" style="border-collapse:separate;margin:0 0 24px 0;">\n'
        "<tr>\n"
        '<td bgcolor="#0062cc" style="background-color:#0062cc;border-radius:12px;text-align:center;">\n'
        f'<a href="{escaped_url}" style="display:inline-block;padding:13px 22px;font-family:{_UI_FONT_STACK};font-size:15px;line-height:1.2;font-weight:600;color:#ffffff;text-decoration:none;border-radius:12px;">'
        "Elegir contraseña nueva"
        "</a>\n"
        "</td>\n"
        "</tr>\n"
        "</table>\n"
        f'<p style="margin:0 0 24px 0;font-family:{_UI_FONT_STACK};font-size:14px;line-height:1.55;color:#5b5b60;">'
        "El enlace vence en 1 hora y sirve una sola vez. "
        "Si no pediste este cambio, podés ignorar este correo."
        "</p>\n"
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="width:100%;table-layout:fixed;border-collapse:collapse;">\n'
        "<tr>\n"
        '<td style="border-top:1px solid #d9d9de;padding-top:20px;">\n'
        f'<p style="margin:0 0 8px 0;font-family:{_UI_FONT_STACK};font-size:13px;line-height:1.5;color:#5b5b60;">'
        "Si el botón no funciona, copiá y pegá este enlace en tu navegador:"
        "</p>\n"
        f'<p style="margin:0;font-family:{_MONO_FONT_STACK};font-size:12px;line-height:1.55;word-break:break-all;overflow-wrap:anywhere;">'
        f'<a href="{escaped_url}" style="color:#0062cc;text-decoration:underline;word-break:break-all;overflow-wrap:anywhere;">{escaped_url}</a>'
        "</p>\n"
        "</td>\n"
        "</tr>\n"
        "</table>\n"
        "</td>\n"
        "</tr>\n"
        "</table>\n"
        "</td>\n"
        "</tr>\n"
        "<tr>\n"
        f'<td style="padding:16px 4px 0 4px;font-family:{_UI_FONT_STACK};font-size:12px;line-height:1.5;color:#5b5b60;text-align:left;">'
        "Pricor · Correo automático para restablecer tu contraseña."
        "</td>\n"
        "</tr>\n"
        "</table>\n"
        "</td>\n"
        "</tr>\n"
        "</table>\n"
        "</body>\n"
        "</html>\n"
    )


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
        if _has_forbidden_recipient_chars(email) or not _is_valid_reset_url(reset_url):
            raise PasswordResetDeliveryError("invalid email header or reset URL")

        message = EmailMessage()
        message["Subject"] = PASSWORD_RESET_SUBJECT
        message["From"] = self._config.from_address
        message["To"] = email
        message.set_content(build_password_reset_text(reset_url))
        message.add_alternative(build_password_reset_html(reset_url), subtype="html")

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
