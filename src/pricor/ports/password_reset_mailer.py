"""Password reset email delivery port."""

from typing import Protocol


class PasswordResetDeliveryError(Exception):
    """Raised when a password reset email could not be delivered."""


class PasswordResetMailer(Protocol):
    """Delivers password reset links to an account's email address."""

    def send_password_reset(self, email: str, reset_url: str) -> None:
        """Send a reset link or raise `PasswordResetDeliveryError`."""
        ...
