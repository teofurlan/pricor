"""The daily totals, for the one Google account configured as administrator."""

from pricor.usage.ports.usage_totals import DailyTotals, UsageTotals
from pricor.workspaces.ports.google_auth import GoogleTokenVerifier


class NotAdministratorError(Exception):
    """A valid Google account that is not the administrator's."""


class ReadUsage:
    def __init__(self, totals: UsageTotals, verifier: GoogleTokenVerifier, admin_email: str) -> None:
        self._totals = totals
        self._verifier = verifier
        self._admin_email = admin_email.strip().lower()

    def __call__(self, credential: str) -> DailyTotals:
        """Raises `InvalidGoogleTokenError` or `NotAdministratorError` before reading anything."""
        identity = self._verifier.verify(credential)
        if identity.email.strip().lower() != self._admin_email:
            raise NotAdministratorError()
        return self._totals.read()
