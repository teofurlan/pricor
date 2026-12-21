import base64
import io
import json
import urllib.error

import pytest

from pricor.shared.adapters.ollama_client import OllamaClient
from pricor.shared.ports.chat_client import TokenUsage
from pricor.shared.ports.model_errors import (
    ModelError,
    ModelInvalidJsonError,
    ModelTimeoutError,
    ModelUnavailableError,
)

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}


class FakeTransport:
    def __init__(self, reply=None, error=None):
        self.reply = reply
        self.error = error
        self.calls = []

    def __call__(self, url, body, timeout):
        self.calls.append((url, json.loads(body), timeout))
        if self.error:
            raise self.error
        return self.reply


def envelope(content):
    return json.dumps({"message": {"role": "assistant", "content": content}}).encode()


def client(transport, **kwargs):
    return OllamaClient(transport=transport, **kwargs)


def test_sends_a_deterministic_structured_non_streaming_chat_request():
    transport = FakeTransport(envelope('{"answer": "ok"}'))

    reply = client(transport, timeout=7.5).chat_json("system text", "user text", SCHEMA)

    (url, body, timeout), = transport.calls
    assert url == "http://localhost:11434/api/chat"
    assert body["model"] == "gemma4:e4b"
    assert body["stream"] is False
    assert body["format"] == SCHEMA
    assert body["options"]["temperature"] == 0
    assert body["messages"] == [
        {"role": "system", "content": "system text"},
        {"role": "user", "content": "user text"},
    ]
    assert timeout == 7.5
    assert reply.content == {"answer": "ok"}
    assert reply.latency_seconds >= 0


def test_thinking_is_off_unless_requested():
    off, on = FakeTransport(envelope("{}")), FakeTransport(envelope("{}"))

    client(off).chat_json("s", "u", SCHEMA)
    client(on, think=True).chat_json("s", "u", SCHEMA)

    assert off.calls[0][1]["think"] is False
    assert on.calls[0][1]["think"] is True


def test_base_url_and_model_are_configurable():
    transport = FakeTransport(envelope("{}"))

    client(transport, base_url="http://box:9999/", model="other:1b").chat_json("s", "u", SCHEMA)

    url, body, _ = transport.calls[0]
    assert url == "http://box:9999/api/chat"
    assert body["model"] == "other:1b"


def test_unreachable_server_is_unavailable():
    transport = FakeTransport(error=urllib.error.URLError(ConnectionRefusedError()))

    with pytest.raises(ModelUnavailableError):
        client(transport).chat_json("s", "u", SCHEMA)


def test_connection_error_is_unavailable():
    with pytest.raises(ModelUnavailableError):
        client(FakeTransport(error=ConnectionResetError())).chat_json("s", "u", SCHEMA)


def test_http_error_is_unavailable_and_keeps_the_status():
    error = urllib.error.HTTPError("u", 404, "model not found", {}, None)
    transport = FakeTransport(error=error)

    with pytest.raises(ModelUnavailableError, match="404"):
        client(transport, retry_backoff_seconds=0.0).chat_json("s", "u", SCHEMA)

    assert len(transport.calls) == 1


def test_http_error_includes_ollama_json_error_detail():
    body = io.BytesIO(b'{"error": "model runner has unexpectedly stopped"}')
    error = urllib.error.HTTPError("u", 500, "Internal Server Error", {}, body)

    with pytest.raises(ModelUnavailableError, match="500") as exc_info:
        client(
            FakeTransport(error=error), max_5xx_retries=0, retry_backoff_seconds=0.0
        ).chat_json("s", "u", SCHEMA)

    assert "model runner has unexpectedly stopped" in str(exc_info.value)


def test_http_5xx_retries_once_and_recovers():
    calls = []

    def flaky_transport(url, body, timeout):
        calls.append((url, json.loads(body), timeout))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url,
                500,
                "Internal Server Error",
                {},
                io.BytesIO(b'{"error": "runner crash"}'),
            )
        return envelope('{"answer": "recovered"}')

    reply = client(flaky_transport, retry_backoff_seconds=0.0).chat_json("s", "u", SCHEMA)

    assert reply.content == {"answer": "recovered"}
    assert len(calls) == 2


def test_http_5xx_stops_after_retry_budget_and_raises():
    calls = []

    def always_500(url, body, timeout):
        calls.append((url, json.loads(body), timeout))
        raise urllib.error.HTTPError(
            url,
            500,
            "Internal Server Error",
            {},
            io.BytesIO(b'{"error": "out of memory"}'),
        )

    with pytest.raises(ModelUnavailableError, match="out of memory"):
        client(always_500, max_5xx_retries=1, retry_backoff_seconds=0.0).chat_json("s", "u", SCHEMA)

    assert len(calls) == 2


@pytest.mark.parametrize(
    "error", [TimeoutError(), urllib.error.URLError(TimeoutError("timed out"))]
)
def test_timeouts_are_typed(error):
    with pytest.raises(ModelTimeoutError):
        client(FakeTransport(error=error)).chat_json("s", "u", SCHEMA)


@pytest.mark.parametrize(
    "reply",
    [b"not json at all", envelope("this is prose, not json"), envelope("")],
)
def test_unparseable_replies_are_invalid_json(reply):
    with pytest.raises(ModelInvalidJsonError):
        client(FakeTransport(reply)).chat_json("s", "u", SCHEMA)


@pytest.mark.parametrize("reply", [b"[]", b'{"nope": 1}', b'{"message": {"content": 5}}'])
def test_unexpected_envelope_is_invalid_json(reply):
    with pytest.raises(ModelInvalidJsonError):
        client(FakeTransport(reply)).chat_json("s", "u", SCHEMA)


def test_json_that_is_not_an_object_is_invalid():
    with pytest.raises(ModelInvalidJsonError):
        client(FakeTransport(envelope("[1, 2]"))).chat_json("s", "u", SCHEMA)


def test_all_errors_share_a_base_type():
    for error in (ModelUnavailableError, ModelTimeoutError, ModelInvalidJsonError):
        assert issubclass(error, ModelError)


def test_chat_json_with_images_encodes_base64_images_on_user_message():
    transport = FakeTransport(envelope('{"answer": "vision"}'))
    img1 = b"\x89PNG\r\n\x1a\npage1"
    img2 = b"\x89PNG\r\n\x1a\npage2"

    reply = client(transport).chat_json_with_images("system vision", "extract rows", [img1, img2], SCHEMA)

    (url, body, _), = transport.calls
    assert url == "http://localhost:11434/api/chat"
    assert body["messages"] == [
        {"role": "system", "content": "system vision"},
        {
            "role": "user",
            "content": "extract rows",
            "images": [
                base64.b64encode(img1).decode("ascii"),
                base64.b64encode(img2).decode("ascii"),
            ],
        },
    ]
    assert body["format"] == SCHEMA
    assert body["options"]["temperature"] == 0
    assert reply.content == {"answer": "vision"}


def test_chat_json_with_images_propagates_typed_errors():
    with pytest.raises(ModelUnavailableError):
        client(FakeTransport(error=ConnectionResetError())).chat_json_with_images("s", "u", [b"png"], SCHEMA)

    with pytest.raises(ModelInvalidJsonError):
        client(FakeTransport(b"not json")).chat_json_with_images("s", "u", [b"png"], SCHEMA)


def test_reports_token_usage_and_model_from_the_envelope():
    raw = json.dumps(
        {
            "model": "gemma4:e4b",
            "message": {"role": "assistant", "content": '{"answer": "ok"}'},
            "prompt_eval_count": 120,
            "eval_count": 45,
        }
    ).encode()

    reply = client(FakeTransport(raw)).chat_json("s", "u", SCHEMA)

    assert reply.usage == TokenUsage(input_tokens=120, output_tokens=45)
    assert reply.model == "gemma4:e4b"


def test_usage_is_none_when_the_envelope_has_no_counts():
    reply = client(FakeTransport(envelope('{"answer": "ok"}'))).chat_json("s", "u", SCHEMA)

    assert reply.usage is None
    assert reply.model is None


def test_usage_is_none_when_only_one_count_is_present():
    raw = json.dumps(
        {"message": {"content": '{"answer": "ok"}'}, "eval_count": 5}
    ).encode()

    assert client(FakeTransport(raw)).chat_json("s", "u", SCHEMA).usage is None
