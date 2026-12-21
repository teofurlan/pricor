"""Shared fixtures. `sentry_capture` runs the real Sentry SDK against an in-memory transport."""

from dataclasses import dataclass, field
from typing import Any

import pytest
import sentry_sdk
from sentry_sdk.scope import Scope
from sentry_sdk.transport import Transport

FAKE_DSN = "https://publickey@o0.ingest.sentry.io/0"


class _CapturingTransport(Transport):
    def __init__(self, options: dict[str, Any] | None = None):
        super().__init__(options)
        self.envelopes: list[Any] = []

    def capture_envelope(self, envelope: Any) -> None:
        self.envelopes.append(envelope)


@dataclass
class SentryCapture:
    transport: _CapturingTransport
    _spans: list[dict[str, Any]] = field(default_factory=list)

    def spans(self) -> list[dict[str, Any]]:
        """Every span sent so far; attributes are flattened to plain values."""
        sentry_sdk.flush()
        for envelope in self.transport.envelopes:
            for item in envelope.items:
                if item.type != "span":
                    continue
                for span in item.payload.json["items"]:
                    flat = {key: attr["value"] for key, attr in span["attributes"].items()}
                    self._spans.append({**span, "attributes": flat})
        self.transport.envelopes.clear()
        return self._spans

    def by_op(self, op: str) -> list[dict[str, Any]]:
        return [s for s in self.spans() if s["attributes"].get("sentry.op") == op]


def _reset_sentry() -> None:
    client = sentry_sdk.get_client()
    if client.is_active():
        client.close()
    for scope in (Scope.get_global_scope(), Scope.get_isolation_scope(), Scope.get_current_scope()):
        scope.set_client(None)
        scope.remove_conversation_id()


@pytest.fixture
def sentry_capture():
    """Initialise Sentry with a fake DSN and capture every span it would send."""
    _reset_sentry()
    transport = _CapturingTransport()
    sentry_sdk.init(
        dsn=FAKE_DSN,
        transport=transport,
        traces_sample_rate=1.0,
        default_integrations=False,
        auto_enabling_integrations=False,
    )
    yield SentryCapture(transport)
    _reset_sentry()


@pytest.fixture
def sentry_clean():
    """No Sentry client before the test, and none left behind after it."""
    _reset_sentry()
    yield
    _reset_sentry()
