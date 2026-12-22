import inspect
import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sentry_sdk

from pricor.domain.roles import ColumnRole
from pricor.shared.adapters.sentry_tracing import (
    PendingColumn,
    ProposalView,
    TracedChatClient,
    TracedColumnClassifier,
    TracedEmbedder,
    agent_run,
    conversation,
    record_person_review,
    tool_call,
    unwrap_classifier,
)
from pricor.shared.ports.chat_client import ChatReply, TokenUsage
from pricor.shared.ports.column_classifier import ColumnClassification
from pricor.shared.ports.model_errors import ModelTimeoutError

SCHEMA = {"type": "object"}


class FakeChat:
    timeout = 12.0
    base_url = "http://fake"
    model = "gemma4:e4b"

    def __init__(self, reply=None, error=None):
        self.reply = reply or ChatReply(
            {"answer": "ok"},
            0.5,
            usage=TokenUsage(100, 50, reasoning_output_tokens=20),
            model="gemma4:e4b-resolved",
        )
        self.error = error
        self.calls = []

    def chat_json(self, system, user, schema):
        self.calls.append(("text", system, user))
        if self.error:
            raise self.error
        return self.reply

    def chat_json_with_images(self, system, user, images, schema):
        self.calls.append(("vision", system, user, list(images)))
        return self.reply


def traced(inner=None, **kwargs):
    return TracedChatClient(inner or FakeChat(), provider="ollama", model="gemma4:e4b", **kwargs)


def test_a_chat_call_becomes_a_gen_ai_chat_span(sentry_capture):
    inner = FakeChat()

    reply = traced(inner).chat_json("be terse", "classify these", SCHEMA)

    assert reply is inner.reply
    (span,) = sentry_capture.by_op("gen_ai.chat")
    attrs = span["attributes"]
    assert span["name"] == "chat gemma4:e4b"
    assert attrs["gen_ai.operation.name"] == "chat"
    assert attrs["gen_ai.provider.name"] == "ollama"
    assert attrs["gen_ai.request.model"] == "gemma4:e4b"
    assert attrs["gen_ai.response.model"] == "gemma4:e4b-resolved"
    assert attrs["gen_ai.request.temperature"] == 0
    assert attrs["gen_ai.usage.input_tokens"] == 100
    assert attrs["gen_ai.usage.output_tokens"] == 50
    assert attrs["gen_ai.usage.total_tokens"] == 150
    assert attrs["gen_ai.usage.reasoning.output_tokens"] == 20
    assert attrs["gen_ai.system_instructions"] == "be terse"
    assert json.loads(attrs["gen_ai.input.messages"]) == [
        {"role": "user", "parts": [{"type": "text", "content": "classify these"}]}
    ]
    assert json.loads(attrs["gen_ai.output.messages"]) == [
        {"role": "assistant", "parts": [{"type": "text", "content": '{"answer": "ok"}'}]}
    ]
    assert span["status"] == "ok"


def test_response_model_falls_back_to_the_configured_model_and_usage_is_optional(sentry_capture):
    inner = FakeChat(ChatReply({"a": 1}, 0.1))

    traced(inner).chat_json("s", "u", SCHEMA)

    (span,) = sentry_capture.by_op("gen_ai.chat")
    assert span["attributes"]["gen_ai.response.model"] == "gemma4:e4b"
    assert "gen_ai.usage.input_tokens" not in span["attributes"]


def test_vision_calls_are_traced_without_the_image_bytes(sentry_capture):
    inner = FakeChat()
    images = [b"\x89PNG-one", b"\x89PNG-two"]

    traced(inner).chat_json_with_images("sys", "read the table", images, SCHEMA)

    assert inner.calls == [("vision", "sys", "read the table", images)]
    (span,) = sentry_capture.by_op("gen_ai.chat")
    messages = json.loads(span["attributes"]["gen_ai.input.messages"])
    contents = [part["content"] for part in messages[0]["parts"]]
    assert contents == ["read the table", "[2 PNG page images omitted]"]
    assert "PNG-one" not in json.dumps(span["attributes"])


def test_model_errors_mark_the_span_and_are_reraised(sentry_capture):
    client = traced(FakeChat(error=ModelTimeoutError("too slow")))

    with pytest.raises(ModelTimeoutError):
        client.chat_json("s", "u", SCHEMA)

    (span,) = sentry_capture.by_op("gen_ai.chat")
    assert span["status"] == "error"
    assert span["attributes"]["error.type"] == "ModelTimeoutError"


def test_attributes_other_code_reads_are_forwarded():
    client = traced()

    assert (client.timeout, client.base_url, client.model) == (12.0, "http://fake", "gemma4:e4b")
    assert isinstance(client.inner, FakeChat)
    with pytest.raises(AttributeError):
        client.nonexistent


def test_long_prompts_are_truncated_but_stay_valid_json(sentry_capture):
    traced().chat_json("s" * 50_000, "u" * 50_000, SCHEMA)

    (span,) = sentry_capture.by_op("gen_ai.chat")
    attrs = span["attributes"]
    assert len(attrs["gen_ai.system_instructions"]) < 21_000
    messages = json.loads(attrs["gen_ai.input.messages"])
    assert len(messages[0]["parts"][0]["content"]) < 21_000
    assert "truncated" in messages[0]["parts"][0]["content"]


def test_content_is_left_out_when_sentry_data_collection_forbids_it(sentry_capture):
    sentry_sdk.get_client().options["data_collection"]["gen_ai"] = {
        "inputs": False,
        "outputs": False,
    }

    traced().chat_json("secret system", "secret user", SCHEMA)

    (span,) = sentry_capture.by_op("gen_ai.chat")
    attrs = span["attributes"]
    assert "gen_ai.input.messages" not in attrs
    assert "gen_ai.system_instructions" not in attrs
    assert "gen_ai.output.messages" not in attrs
    assert attrs["gen_ai.usage.input_tokens"] == 100


def test_agent_run_nests_the_chat_and_tags_agent_and_conversation(sentry_capture):
    with agent_run("pricor-import", conversation_id="sess-1", input_text="a.xlsx"):
        traced().chat_json("s", "u", SCHEMA)

    (agent,) = sentry_capture.by_op("gen_ai.invoke_agent")
    (chat,) = sentry_capture.by_op("gen_ai.chat")
    assert agent["name"] == "invoke_agent pricor-import"
    assert agent["attributes"]["gen_ai.operation.name"] == "invoke_agent"
    assert agent["attributes"]["gen_ai.agent.name"] == "pricor-import"
    assert chat["parent_span_id"] == agent["span_id"]
    assert chat["attributes"]["gen_ai.agent.name"] == "pricor-import"
    assert chat["attributes"]["gen_ai.conversation.id"] == "sess-1"
    assert agent["attributes"]["gen_ai.conversation.id"] == "sess-1"
    assert json.loads(agent["attributes"]["gen_ai.input.messages"])[0]["parts"][0]["content"] == "a.xlsx"


def test_the_conversation_id_does_not_leak_past_the_run(sentry_capture):
    with agent_run("pricor-import", conversation_id="sess-1", input_text=None):
        pass
    traced().chat_json("s", "u", SCHEMA)

    (chat,) = sentry_capture.by_op("gen_ai.chat")
    assert "gen_ai.conversation.id" not in chat["attributes"]
    assert "gen_ai.agent.name" not in chat["attributes"]


def test_a_failing_agent_run_is_marked_and_reraised(sentry_capture):
    with pytest.raises(RuntimeError):
        with agent_run("pricor-import", conversation_id=None, input_text=None):
            raise RuntimeError("boom")

    (agent,) = sentry_capture.by_op("gen_ai.invoke_agent")
    assert agent["status"] == "error"
    assert agent["attributes"]["error.type"] == "RuntimeError"


def test_agent_output_can_be_recorded(sentry_capture):
    with agent_run("pricor-assistant", conversation_id=None, input_text="q") as run:
        run.set_output("an answer")

    (agent,) = sentry_capture.by_op("gen_ai.invoke_agent")
    out = json.loads(agent["attributes"]["gen_ai.output.messages"])
    assert out[0]["parts"][0]["content"] == "an answer"


# -- classifier stages as tools ----------------------------------------------------------------


def sheet(*headers):
    return SimpleNamespace(
        columns=tuple(SimpleNamespace(index=i, raw_header=h) for i, h in enumerate(headers))
    )


def classification(index, header, role=ColumnRole.UNIT_PRICE, score=0.9):
    return ColumnClassification(index, header, role, score, "because")


class PlainClassifier:
    def classify_sheet(self, sheet):
        return [classification(c.index, c.raw_header) for c in sheet.columns]

    def warm_up(self):
        return "warm"


class LanguageClassifier:
    def classify_sheet(self, sheet, language="en"):
        return [classification(c.index, c.raw_header, score=0.5) for c in sheet.columns]


def test_a_classifier_stage_is_an_execute_tool_span(sentry_capture):
    wrapped = TracedColumnClassifier(PlainClassifier(), tool="keyword_heuristics", description="d")

    results = wrapped.classify_sheet(sheet("Code", "Price"))

    assert [r.header for r in results] == ["Code", "Price"]
    (span,) = sentry_capture.by_op("gen_ai.execute_tool")
    attrs = span["attributes"]
    assert span["name"] == "execute_tool keyword_heuristics"
    assert attrs["gen_ai.operation.name"] == "execute_tool"
    assert attrs["gen_ai.tool.name"] == "keyword_heuristics"
    assert attrs["gen_ai.tool.description"] == "d"
    assert json.loads(attrs["gen_ai.tool.call.arguments"]) == {"headers": ["Code", "Price"]}
    assert json.loads(attrs["gen_ai.tool.call.result"]) == [
        {"index": 0, "header": "Code", "role": ColumnRole.UNIT_PRICE.value, "score": 0.9},
        {"index": 1, "header": "Price", "role": ColumnRole.UNIT_PRICE.value, "score": 0.9},
    ]


def test_the_wrapper_keeps_the_signature_the_cascade_inspects():
    plain = TracedColumnClassifier(PlainClassifier(), tool="t", description="d")
    lang = TracedColumnClassifier(LanguageClassifier(), tool="t", description="d")

    assert "language" not in inspect.signature(plain.classify_sheet).parameters
    assert "language" in inspect.signature(lang.classify_sheet).parameters


def test_language_is_passed_through_when_the_inner_classifier_takes_it(sentry_capture):
    seen = {}

    class Spy:
        def classify_sheet(self, sheet, language="en"):
            seen["language"] = language
            return []

    TracedColumnClassifier(Spy(), tool="t", description="d").classify_sheet(
        sheet("a"), language="es"
    )

    assert seen == {"language": "es"}


def test_the_wrapper_exposes_the_inner_classifier():
    inner = PlainClassifier()
    wrapped = TracedColumnClassifier(inner, tool="t", description="d")

    assert unwrap_classifier(wrapped) is inner
    assert unwrap_classifier(inner) is inner
    assert wrapped.warm_up() == "warm"


def test_a_failing_classifier_marks_the_tool_span(sentry_capture):
    class Broken:
        def classify_sheet(self, sheet):
            raise ValueError("bad")

    wrapped = TracedColumnClassifier(Broken(), tool="laya_classifier", description="d")
    with pytest.raises(ValueError):
        wrapped.classify_sheet(sheet("a"))

    (span,) = sentry_capture.by_op("gen_ai.execute_tool")
    assert span["status"] == "error"
    assert span["attributes"]["error.type"] == "ValueError"


# -- the person ---------------------------------------------------------------------------------


def pending():
    return [
        PendingColumn(
            0,
            "Precio",
            (ProposalView("laya", "unit_price", 0.55), ProposalView("gemma", "list_price", 0.7)),
        ),
        PendingColumn(1, "Cod", (ProposalView("laya", "sku", 0.4),)),
        PendingColumn(2, "Extra", ()),
    ]


def test_the_person_span_counts_corrections_of_columns_the_cascade_had_settled(sentry_capture):
    columns = [
        PendingColumn(0, "Precio", (ProposalView("gemma", "cost_price", 0.6),)),
        PendingColumn(1, "IVA", (ProposalView("laya", "vat_rate", 0.97),), settled_role="vat_rate"),
        PendingColumn(2, "Cod", (ProposalView("laya", "code", 0.99),), settled_role="code"),
    ]

    record_person_review(
        conversation_id="s",
        pending=columns,
        chosen={0: "cost_price", 1: "ignore", 2: "code"},
        ready_at=None,
        accepted_silently=4,
    )

    (span,) = sentry_capture.by_op("gen_ai.execute_tool")
    attrs = span["attributes"]
    assert attrs["pricor.person.escalated_columns"] == 1
    assert attrs["pricor.person.corrected_settled"] == 1
    assert attrs["pricor.person.accepted_settled_silently"] == 4
    arguments = json.loads(attrs["gen_ai.tool.call.arguments"])
    assert [item["settled"] for item in arguments] == [None, "vat_rate", "code"]


def test_the_person_is_an_execute_tool_span_with_agreement_counts(sentry_capture):
    ready_at = datetime.now(timezone.utc) - timedelta(seconds=90)

    record_person_review(
        conversation_id="sess-9",
        pending=pending(),
        chosen={0: "list_price", 1: "name", 2: "ignore"},
        ready_at=ready_at,
    )

    (span,) = sentry_capture.by_op("gen_ai.execute_tool")
    attrs = span["attributes"]
    assert span["name"] == "execute_tool ask_person"
    assert attrs["gen_ai.tool.name"] == "ask_person"
    assert "store owner" in attrs["gen_ai.tool.description"]
    assert attrs["gen_ai.conversation.id"] == "sess-9"
    arguments = json.loads(attrs["gen_ai.tool.call.arguments"])
    assert arguments[0] == {
        "index": 0,
        "header": "Precio",
        "settled": None,
        "proposals": [
            {"stage": "laya", "role": "unit_price", "score": 0.55},
            {"stage": "gemma", "role": "list_price", "score": 0.7},
        ],
    }
    assert json.loads(attrs["gen_ai.tool.call.result"]) == {
        "0": "list_price",
        "1": "name",
        "2": "ignore",
    }
    assert attrs["pricor.person.columns_reviewed"] == 3
    assert attrs["pricor.person.agreed_with_models"] == 1
    assert attrs["pricor.person.overrode_models"] == 2
    assert attrs["pricor.person.wait_seconds"] == pytest.approx(90, abs=5)
    # backdated: the span lasts as long as the person took
    assert span["end_timestamp"] - span["start_timestamp"] == pytest.approx(90, abs=5)


def test_the_person_span_without_a_ready_time_has_no_wait(sentry_capture):
    record_person_review(
        conversation_id=None, pending=pending()[:1], chosen={0: "list_price"}, ready_at=None
    )

    (span,) = sentry_capture.by_op("gen_ai.execute_tool")
    assert "pricor.person.wait_seconds" not in span["attributes"]
    assert "gen_ai.conversation.id" not in span["attributes"]


def test_the_person_span_ends_when_the_answer_arrived_not_when_it_was_processed(sentry_capture):
    now = time.time()

    record_person_review(
        conversation_id="s",
        pending=pending(),
        chosen={0: "list_price"},
        ready_at=now - 60,
        answered_at=now - 48,  # 48 s of model work happened after the person answered
    )

    (span,) = sentry_capture.by_op("gen_ai.execute_tool")
    assert span["attributes"]["pricor.person.wait_seconds"] == pytest.approx(12, abs=0.1)
    assert span["end_timestamp"] - span["start_timestamp"] == pytest.approx(12, abs=0.1)


# -- embeddings ---------------------------------------------------------------------------------


class FakeEmbedder:
    model = "bge-m3"
    timeout = 7

    def __init__(self, error=None):
        self.error = error

    def embed(self, texts):
        if self.error:
            raise self.error
        return [[1.0, 0.0] for _ in texts]


def test_an_embedding_call_is_a_gen_ai_span(sentry_capture):
    embedder = TracedEmbedder(FakeEmbedder(), "ollama")

    with agent_run("pricor-import", "sess-1"):
        assert embedder.embed(["a", "b"]) == [[1.0, 0.0], [1.0, 0.0]]

    (span,) = sentry_capture.by_op("gen_ai.embeddings")
    attrs = span["attributes"]
    assert span["name"] == "embeddings bge-m3"
    assert attrs["gen_ai.operation.name"] == "embeddings"
    assert attrs["gen_ai.provider.name"] == "ollama"
    assert attrs["gen_ai.request.model"] == "bge-m3"
    assert attrs["gen_ai.agent.name"] == "pricor-import"
    assert attrs["gen_ai.conversation.id"] == "sess-1"
    assert embedder.model == "bge-m3"
    assert embedder.timeout == 7


def test_a_failed_embedding_marks_the_span(sentry_capture):
    with pytest.raises(TimeoutError):
        TracedEmbedder(FakeEmbedder(TimeoutError()), "ollama").embed(["a"])

    (span,) = sentry_capture.by_op("gen_ai.embeddings")
    assert span["status"] == "error"
    assert span["attributes"]["error.type"] == "TimeoutError"


# -- no DSN: a pure passthrough -----------------------------------------------------------------


def test_without_sentry_everything_passes_through():
    assert not sentry_sdk.get_client().is_active()
    inner = FakeChat()

    with agent_run("a", conversation_id="c", input_text="i") as run:
        run.set_output("o")
        reply = traced(inner).chat_json("s", "u", SCHEMA)
        with tool_call("t", "d", {"x": 1}) as call:
            call.set_result({"y": 2})
        with conversation("c"):
            pass
    wrapped = TracedColumnClassifier(PlainClassifier(), tool="t", description="d")
    results = wrapped.classify_sheet(sheet("a"))
    record_person_review(conversation_id="c", pending=pending(), chosen={}, ready_at=time.time())

    assert reply is inner.reply
    assert len(results) == 1
