"""Minimal Ollama chat client over `urllib` (no third-party dependencies).

It asks for structured output (`format` = JSON schema), `temperature` 0 and no
streaming, and returns the parsed JSON object. The transport is injectable so
tests never touch the network. Everything the model says is untrusted: this
module only parses it, the adapters validate it.
"""

import base64
import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any

from pricor.shared.ports.chat_client import ChatReply, TokenUsage  # ChatReply re-exported: older code imports it from here
from pricor.shared.ports.model_errors import (
    ModelInvalidJsonError,
    ModelTimeoutError,
    ModelUnavailableError,
)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "http://localhost:11434"
DEFAULT_MODEL = "gemma4:e4b"
DEFAULT_TIMEOUT_SECONDS = 180.0
DEFAULT_MAX_5XX_RETRIES = 1
DEFAULT_RETRY_BACKOFF_SECONDS = 1.0
_MAX_RESPONSE_BYTES = 4_000_000
_MAX_ERROR_BODY_BYTES = 512

# (url, request body, timeout seconds) -> raw response body
Transport = Callable[[str, bytes, float], bytes]


def urllib_transport(url: str, body: bytes, timeout: float) -> bytes:
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return response.read(_MAX_RESPONSE_BYTES)



def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


class OllamaClient:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: Transport = urllib_transport,
        think: bool = False,
        max_5xx_retries: int = DEFAULT_MAX_5XX_RETRIES,
        retry_backoff_seconds: float = DEFAULT_RETRY_BACKOFF_SECONDS,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self._transport = transport
        # Gemma 4 can reason before answering; structured extraction does not need it.
        self.think = think
        self.max_5xx_retries = max(0, max_5xx_retries)
        self.retry_backoff_seconds = max(0.0, retry_backoff_seconds)

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> ChatReply:
        """Send one chat turn and return the JSON object the model produced."""
        return self._chat(system, {"role": "user", "content": user}, schema)

    def chat_json_with_images(
        self,
        system: str,
        user: str,
        images: Sequence[bytes],
        schema: dict[str, Any],
    ) -> ChatReply:
        """Send one chat turn with PNG image bytes and return the JSON object the model produced."""
        message = {
            "role": "user",
            "content": user,
            "images": [base64.b64encode(image).decode("ascii") for image in images],
        }
        return self._chat(system, message, schema)

    def _chat(
        self, system: str, user_message: dict[str, Any], schema: dict[str, Any]
    ) -> ChatReply:
        body = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    user_message,
                ],
                "stream": False,
                "think": self.think,
                "format": schema,
                "options": {"temperature": 0},
            }
        ).encode()
        started = time.perf_counter()
        raw = self._send(f"{self.base_url}/api/chat", body)
        latency = time.perf_counter() - started
        parsed, usage, model = self._parse_reply(raw)
        return ChatReply(parsed, latency, usage=usage, model=model)

    def _send(self, url: str, body: bytes) -> bytes:
        for attempt in range(self.max_5xx_retries + 1):
            try:
                return self._transport(url, body, self.timeout)
            except TimeoutError as error:
                raise ModelTimeoutError(
                    f"the model did not answer within {self.timeout:g}s"
                ) from error
            except urllib.error.HTTPError as error:
                detail = self._read_http_error_detail(error)
                if 500 <= error.code < 600 and attempt < self.max_5xx_retries:
                    logger.warning(
                        "Ollama returned HTTP %s (%s); retrying once%s",
                        error.code,
                        error.reason,
                        f": {detail}" if detail else "",
                    )
                    if self.retry_backoff_seconds > 0:
                        time.sleep(self.retry_backoff_seconds)
                    continue
                suffix = f" ({detail})" if detail else ""
                raise ModelUnavailableError(
                    f"the model server answered HTTP {error.code}: {error.reason}{suffix}"
                ) from error
            except urllib.error.URLError as error:
                if isinstance(error.reason, TimeoutError):
                    raise ModelTimeoutError(
                        f"the model did not answer within {self.timeout:g}s"
                    ) from error
                raise ModelUnavailableError(
                    f"cannot reach the model server at {self.base_url}: {error.reason}"
                ) from error
            except OSError as error:
                raise ModelUnavailableError(
                    f"cannot reach the model server at {self.base_url}: {error}"
                ) from error
        raise AssertionError("unreachable")

    @staticmethod
    def _read_http_error_detail(error: urllib.error.HTTPError) -> str:
        if error.fp is None:
            return ""
        try:
            raw = error.read(_MAX_ERROR_BODY_BYTES)
        except Exception:
            return ""
        if not raw:
            return ""
        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            return ""
        try:
            payload = json.loads(text)
        except ValueError:
            return text[:200]
        if isinstance(payload, dict):
            msg = payload.get("error")
            if isinstance(msg, str) and msg.strip():
                return msg.strip()[:200]
        return text[:200]

    @classmethod
    def _parse_reply(
        cls, raw: bytes
    ) -> tuple[dict[str, Any], TokenUsage | None, str | None]:
        parsed = cls._parse(raw)
        envelope = json.loads(raw)  # already known to be a JSON object by _parse
        input_tokens = envelope.get("prompt_eval_count")
        output_tokens = envelope.get("eval_count")
        usage = (
            TokenUsage(input_tokens, output_tokens)
            if _is_count(input_tokens) and _is_count(output_tokens)
            else None
        )
        model = envelope.get("model")
        return parsed, usage, model if isinstance(model, str) and model else None

    @staticmethod
    def _parse(raw: bytes) -> dict[str, Any]:
        try:
            envelope = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as error:
            raise ModelInvalidJsonError("the model server reply is not JSON") from error
        message = envelope.get("message") if isinstance(envelope, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise ModelInvalidJsonError("the model server reply has no message content")
        try:
            parsed = json.loads(content)
        except ValueError as error:
            raise ModelInvalidJsonError("the model answer is not valid JSON") from error
        if not isinstance(parsed, dict):
            raise ModelInvalidJsonError("the model answer is JSON but not an object")
        return parsed
