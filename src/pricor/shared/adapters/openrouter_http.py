"""HTTP access to OpenRouter, shared by the chat client and the embedder (no third-party code).

Every request asks for zero-data-retention endpoints and denies data collection. The API key
travels only in the `Authorization` header, never in the URL, logs, exception messages or
`repr()`. OpenRouter can report a failure inside an HTTP 200 reply, so those are read as the
status they carry.
"""

import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from pricor.shared.ports.model_errors import (
    ModelInvalidJsonError,
    ModelTimeoutError,
    ModelUnavailableError,
)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_TIMEOUT_SECONDS = 60.0
DEFAULT_MAX_5XX_RETRIES = 2
DEFAULT_RETRY_BACKOFF_SECONDS = 1.0
PRIVACY_PREFERENCES = {"zdr": True, "data_collection": "deny"}
_MAX_RESPONSE_BYTES = 16_000_000
_MAX_ERROR_BODY_BYTES = 4_096
_MAX_DETAIL_LENGTH = 200

# (url, headers, request body, timeout seconds) -> raw response body
Transport = Callable[[str, Mapping[str, str], bytes, float], bytes]


def urllib_transport(
    url: str, headers: Mapping[str, str], body: bytes, timeout: float
) -> bytes:
    request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return response.read(_MAX_RESPONSE_BYTES + 1)


class _RequestFailed(Exception):
    """A failure OpenRouter reported, by HTTP status or inside the reply."""

    def __init__(self, code: int, detail: str):
        super().__init__(code)
        self.code = code
        self.detail = detail


class OpenRouterHttp:
    def __init__(
        self,
        api_key: str,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        base_url: str = DEFAULT_BASE_URL,
        transport: Transport = urllib_transport,
        max_5xx_retries: int = DEFAULT_MAX_5XX_RETRIES,
        retry_backoff_seconds: float = DEFAULT_RETRY_BACKOFF_SECONDS,
    ):
        self._api_key = api_key
        self.timeout = timeout
        self.base_url = base_url.rstrip("/")
        self._transport = transport
        self.max_5xx_retries = max(0, max_5xx_retries)
        self.retry_backoff_seconds = max(0.0, retry_backoff_seconds)

    def __repr__(self) -> str:
        return f"OpenRouterHttp(timeout={self.timeout!r}, base_url={self.base_url!r})"

    def post(
        self, path: str, payload: Mapping[str, Any], *, require_parameters: bool = False
    ) -> dict[str, Any]:
        """Send one request and return the reply envelope, or raise a typed model error.

        `require_parameters` limits routing to endpoints that support every field in `payload`.
        """
        provider: dict[str, Any] = dict(PRIVACY_PREFERENCES)
        if require_parameters:
            provider["require_parameters"] = True
        body = json.dumps({**payload, "provider": provider}).encode()
        for attempt in range(self.max_5xx_retries + 1):
            try:
                return self._attempt(path, body)
            except _RequestFailed as failure:
                if 500 <= failure.code < 600 and attempt < self.max_5xx_retries:
                    logger.warning(
                        "OpenRouter answered %s (%s); retry %d/%d",
                        failure.code, failure.detail, attempt + 1, self.max_5xx_retries,
                    )
                    time.sleep(self.retry_backoff_seconds * (attempt + 1))
                    continue
                raise ModelUnavailableError(_failure_message(failure)) from None
        raise AssertionError("unreachable")

    def _attempt(self, path: str, body: bytes) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }
        try:
            raw = self._transport(f"{self.base_url}{path}", headers, body, self.timeout)
        except TimeoutError as error:
            raise self._timed_out() from error
        except urllib.error.HTTPError as error:
            raise _RequestFailed(error.code, self._http_error_detail(error)) from None
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise self._timed_out() from error
            raise self._unreachable(error.reason) from error
        except (OSError, http.client.HTTPException) as error:
            raise self._unreachable(error) from error
        return self._envelope(raw)

    def _envelope(self, raw: bytes) -> dict[str, Any]:
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise ModelInvalidJsonError("the model server reply is larger than expected")
        try:
            envelope = json.loads(raw)
        except ValueError as error:
            raise ModelInvalidJsonError("the model server reply is not JSON") from error
        if not isinstance(envelope, dict):
            raise ModelInvalidJsonError("the model server reply is not an object")
        reported = envelope.get("error")
        choices = envelope.get("choices")
        if not reported and isinstance(choices, list) and choices and isinstance(choices[0], dict):
            reported = choices[0].get("error")
        if reported:
            code = reported.get("code") if isinstance(reported, dict) else None
            raise _RequestFailed(code if isinstance(code, int) else 502, self._detail(reported))
        return envelope

    def _http_error_detail(self, error: urllib.error.HTTPError) -> str:
        try:
            payload = json.loads(error.read(_MAX_ERROR_BODY_BYTES))
        except Exception:  # an unreadable error body must not hide the status
            payload = None
        finally:
            error.close()
        reported = payload.get("error") if isinstance(payload, dict) else None
        return self._detail(reported) or self._sanitize(str(error.reason))

    def _detail(self, reported: Any) -> str:
        message = reported.get("message") if isinstance(reported, dict) else reported
        if not isinstance(message, str):
            return ""
        # Redact before cutting, so a cut can never leave part of the key.
        return self._sanitize(message.strip())[:_MAX_DETAIL_LENGTH]

    def _sanitize(self, text: str) -> str:
        return text.replace(self._api_key, "[REDACTED]") if self._api_key else text

    def _timed_out(self) -> ModelTimeoutError:
        return ModelTimeoutError(f"the model did not answer within {self.timeout:g}s")

    def _unreachable(self, reason: object) -> ModelUnavailableError:
        return ModelUnavailableError(
            f"cannot reach the model server at {self.base_url}: {self._sanitize(str(reason))}"
        )


def _failure_message(failure: _RequestFailed) -> str:
    meaning = {402: "credit exhausted", 429: "rate limit reached"}.get(failure.code)
    parts = [part for part in (meaning, failure.detail and f"({failure.detail})") if part]
    message = f"the model server answered HTTP {failure.code}"
    return f"{message}: {' '.join(parts)}" if parts else message
