"""Unit tests for password reset mailer adapters (local log + generic SMTP)."""

import logging
import smtplib

import pytest

from pricor.workspaces.adapters.password_reset_mailer import (
    LogPasswordResetMailer,
    SmtpConfig,
    SmtpPasswordResetMailer,
)
from pricor.workspaces.ports.password_reset_mailer import PasswordResetDeliveryError


class FakeSmtpConnection:
    def __init__(self, calls: list[tuple], *, fail_on_send: Exception | None = None) -> None:
        self.calls = calls
        self.fail_on_send = fail_on_send

    def __enter__(self):
        self.calls.append(("enter",))
        return self

    def __exit__(self, exc_type, exc, tb):
        self.calls.append(("exit",))
        return False

    def ehlo(self):
        self.calls.append(("ehlo",))

    def starttls(self, *, context=None):
        self.calls.append(("starttls", context is not None))

    def login(self, user: str, password: str):
        self.calls.append(("login", user, password))

    def send_message(self, message, from_addr=None, to_addrs=None):
        self.calls.append(
            ("send_message", message["From"], message["To"], to_addrs, message["Subject"], message)
        )
        if self.fail_on_send is not None:
            raise self.fail_on_send


def test_log_mailer_writes_reset_link_to_logs_without_failing(caplog):
    mailer = LogPasswordResetMailer()
    with caplog.at_level(logging.INFO, logger="pricor.workspaces.adapters.password_reset_mailer"):
        mailer.send_password_reset("ada@example.com", "http://localhost:8000/ingresar?reset=tok123")

    assert any(
        "ada@example.com" in rec.getMessage() and "http://localhost:8000/ingresar?reset=tok123" in rec.getMessage()
        for rec in caplog.records
    )


def test_smtp_config_hides_password_in_repr_and_validates_fields():
    cfg = SmtpConfig(
        host=" smtp.example.com ",
        from_address=" noreply@example.com ",
        port=587,
        username="user",
        password="super-secret-smtp-password",
    )
    assert cfg.host == "smtp.example.com"
    assert cfg.from_address == "noreply@example.com"
    assert "super-secret-smtp-password" not in repr(cfg)

    with pytest.raises(ValueError):
        SmtpConfig(host="", from_address="a@b.com")
    with pytest.raises(ValueError):
        SmtpConfig(host="smtp.example.com\r\n", from_address="a@b.com")
    with pytest.raises(ValueError):
        SmtpConfig(host="smtp.example.com", from_address="a@b.com", port=70000)
    with pytest.raises(ValueError):
        SmtpConfig(host="smtp.example.com", from_address="a@b.com", tls="bogus")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SmtpConfig(host="smtp.example.com", from_address="a@b.com", timeout=float("nan"))
    with pytest.raises(ValueError):
        SmtpConfig(host="smtp.example.com", from_address="a@b.com", timeout=float("inf"))
    with pytest.raises(ValueError):
        SmtpConfig(host="smtp.example.com", from_address="a@b.com", tls="none")
    with pytest.raises(ValueError):
        SmtpConfig(
            host="127.0.0.1",
            from_address="a@b.com",
            username="u",
            password="p",
            tls="none",
        )
    # Unauthenticated loopback dev relay is allowed with tls="none" (including bracketed IPv6)
    local_cfg = SmtpConfig(host="127.0.0.1", from_address="a@b.com", tls="none")
    assert local_cfg.tls == "none"
    ipv6_cfg = SmtpConfig(host="[::1]", port=1025, from_address="a@b.com", tls="none")
    assert ipv6_cfg.host == "::1"
    ipv6_calls: list[tuple] = []
    SmtpPasswordResetMailer(
        ipv6_cfg,
        smtp_factory=lambda host, port, timeout: (
            ipv6_calls.append(("connect", host, port, timeout)) or FakeSmtpConnection(ipv6_calls)
        ),
    ).send_password_reset("ada@example.com", "https://pricor.app/ingresar#reset=v6")
    assert ipv6_calls[0] == ("connect", "::1", 1025, 10.0)


def test_smtp_mailer_starttls_sends_reset_email_and_authenticates():
    calls: list[tuple] = []

    def factory(host, port, timeout):
        calls.append(("connect", host, port, timeout))
        return FakeSmtpConnection(calls)

    cfg = SmtpConfig(
        host="smtp.example.com",
        port=587,
        from_address="Pricor <no-reply@pricor.app>",
        username="mailer",
        password="secret",
        tls="starttls",
    )
    mailer = SmtpPasswordResetMailer(cfg, smtp_factory=factory)
    mailer.send_password_reset("ada@example.com", "https://pricor.app/ingresar#reset=abc")

    assert calls[0] == ("connect", "smtp.example.com", 587, 10.0)
    assert ("starttls", True) in calls
    assert ("login", "mailer", "secret") in calls
    sent = [c for c in calls if c[0] == "send_message"]
    assert len(sent) == 1
    assert sent[0][1] == "Pricor <no-reply@pricor.app>"
    assert sent[0][2] == "ada@example.com"
    assert sent[0][3] == ["ada@example.com"]
    message = sent[0][5]
    assert message.is_multipart()
    assert message.get_content_type() == "multipart/alternative"

    plain_part = message.get_body(preferencelist=("plain",))
    html_part = message.get_body(preferencelist=("html",))
    assert plain_part is not None
    assert html_part is not None

    plain_body = plain_part.get_content()
    html_body = html_part.get_content()
    assert "https://pricor.app/ingresar#reset=abc" in plain_body
    assert "1 hora" in plain_body
    assert "una sola vez" in plain_body
    assert "ignorar" in plain_body

    assert "<table" in html_body
    assert 'role="presentation"' in html_body
    assert 'href="https://pricor.app/ingresar#reset=abc"' in html_body
    assert ">https://pricor.app/ingresar#reset=abc</a>" in html_body
    assert "1 hora" in html_body
    assert "una sola vez" in html_body
    assert "ignorar" in html_body
    lowered_html = html_body.lower()
    assert "<script" not in lowered_html
    assert "<link" not in lowered_html
    assert "<style" not in lowered_html
    assert "<img" not in lowered_html
    assert "<svg" not in lowered_html


def test_smtp_mailer_escapes_html_in_reset_url_and_rejects_unsafe_schemes():
    calls: list[tuple] = []
    cfg = SmtpConfig(host="127.0.0.1", port=1025, from_address="no-reply@pricor.app", tls="none")
    mailer = SmtpPasswordResetMailer(cfg, smtp_factory=lambda *_, **__: FakeSmtpConnection(calls))

    tricky_url = 'https://pricor.app/ingresar?a=1&b="><script>alert(1)</script>\''
    mailer.send_password_reset("ada@example.com", tricky_url)

    sent = [c for c in calls if c[0] == "send_message"]
    assert len(sent) == 1
    message = sent[0][5]
    plain_body = message.get_body(preferencelist=("plain",)).get_content()
    html_body = message.get_body(preferencelist=("html",)).get_content()

    assert tricky_url in plain_body
    assert "<script>" not in html_body
    expected_escaped = (
        "https://pricor.app/ingresar?a=1&amp;b=&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;&#x27;"
    )
    assert f'href="{expected_escaped}"' in html_body
    assert f">{expected_escaped}</a>" in html_body

    for unsafe_url in (
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "ftp://pricor.app/ingresar?reset=abc",
        "https://",
        "http://:80/ingresar",
        "https://pricor.app:notaport/ingresar",
        "https://pricor.app/ingresar?reset=abc\r\nX-Test: 1",
        "https://pricor.app/ingresar?reset=with space",
        "",
    ):
        with pytest.raises(PasswordResetDeliveryError):
            mailer.send_password_reset("ada@example.com", unsafe_url)


def test_smtp_mailer_ssl_mode_uses_ssl_factory_without_starttls():
    calls: list[tuple] = []

    def ssl_factory(host, port, timeout, context):
        calls.append(("connect_ssl", host, port, timeout, context is not None))
        return FakeSmtpConnection(calls)

    cfg = SmtpConfig(host="smtp.example.com", port=465, from_address="no-reply@pricor.app", tls="ssl")
    mailer = SmtpPasswordResetMailer(cfg, smtp_ssl_factory=ssl_factory)
    mailer.send_password_reset("ada@example.com", "https://pricor.app/ingresar?reset=abc")

    assert calls[0] == ("connect_ssl", "smtp.example.com", 465, 10.0, True)
    assert not any(c[0] == "starttls" for c in calls)
    assert not any(c[0] == "login" for c in calls)


def test_smtp_mailer_rejects_header_injection_and_never_logs_secret_on_error(caplog):
    calls: list[tuple] = []
    secret_url = "https://pricor.app/ingresar?reset=TOP-SECRET-TOKEN"

    def failing_factory(host, port, timeout):
        return FakeSmtpConnection(calls, fail_on_send=smtplib.SMTPServerDisconnected("boom"))

    cfg = SmtpConfig(
        host="smtp.example.com",
        from_address="no-reply@pricor.app",
        username="u",
        password="TOP-SECRET-PASSWORD",
        tls="starttls",
    )
    mailer = SmtpPasswordResetMailer(cfg, smtp_factory=failing_factory)

    with pytest.raises(PasswordResetDeliveryError):
        mailer.send_password_reset("ada@example.com\r\nBcc: evil@example.com", secret_url)
    with pytest.raises(PasswordResetDeliveryError):
        mailer.send_password_reset("root,ada@example.com", secret_url)
    with pytest.raises(PasswordResetDeliveryError):
        mailer.send_password_reset("ada@example.com;evil@example.com", secret_url)

    with caplog.at_level(logging.DEBUG, logger="pricor.workspaces.adapters.password_reset_mailer"):
        with pytest.raises(PasswordResetDeliveryError):
            mailer.send_password_reset("ada@example.com", secret_url)

    combined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "TOP-SECRET-TOKEN" not in combined_logs
    assert "TOP-SECRET-PASSWORD" not in combined_logs
