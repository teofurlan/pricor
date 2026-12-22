import json
import time

from fastapi.testclient import TestClient

from pricor.assistant.adapters.gemma_assistant import GemmaAssistant
from pricor.domain.roles import ColumnRole as R
from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.importing.adapters.gemma_question_helper import GemmaQuestionHelper
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.shared.adapters.sentry_tracing import TracedChatClient, TracedColumnClassifier
from pricor.shared.ports.model_errors import ModelSchemaError

from ..adapters.gemma_fakes import FakeClient
from ..application.fakes import FakeClassifier
from .test_api import ROLES, answer, upload
from .test_api_assistant import SequencedFakeClient

# the price column is only a weak guess, so the cascade escalates it to the person
UNSURE = {**ROLES, "Precio lista": (R.COST_PRICE, 0.4)}


def build(table=UNSURE, helper_chat=None, assistant_chat=None, advisor=None):
    classifier = TracedColumnClassifier(
        FakeClassifier(table), tool="keyword_heuristics", description="keyword rules"
    )
    use_case = ImportFirstTime(
        FileSpreadsheetReader(),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", classifier)],
        advisor,
    )
    deps = ApiDependencies(
        use_case,
        question_helper=GemmaQuestionHelper(helper_chat) if helper_chat else None,
        assistant=GemmaAssistant(assistant_chat) if assistant_chat else None,
    )
    return TestClient(create_app(deps), raise_server_exceptions=False)


def test_the_import_is_one_agent_run_whose_conversation_is_the_session(sentry_capture):
    client = build()

    created = upload(client)

    assert created.status_code == 201
    session_id = created.json()["id"]
    (agent,) = sentry_capture.by_op("gen_ai.invoke_agent")
    (tool,) = sentry_capture.by_op("gen_ai.execute_tool")
    assert agent["name"] == "invoke_agent pricor-import"
    assert agent["attributes"]["gen_ai.conversation.id"] == session_id
    assert tool["attributes"]["gen_ai.tool.name"] == "keyword_heuristics"
    assert tool["attributes"]["gen_ai.conversation.id"] == session_id
    assert tool["parent_span_id"] == agent["span_id"]
    assert "lista.csv" in agent["attributes"]["gen_ai.input.messages"]


def test_choosing_the_roles_records_the_person_as_a_tool(sentry_capture):
    client = build()
    state = upload(client).json()
    session_id = state["id"]
    price = next(c for c in state["columns"] if c["header"] == "Precio lista")["index"]

    response = client.put(f"/imports/{session_id}/roles", json={"roles": {price: "ignore"}})

    assert response.status_code == 200
    (person,) = [
        s for s in sentry_capture.by_op("gen_ai.execute_tool")
        if s["attributes"]["gen_ai.tool.name"] == "ask_person"
    ]
    attrs = person["attributes"]
    assert attrs["gen_ai.conversation.id"] == session_id
    assert attrs["pricor.person.columns_reviewed"] == 1
    assert attrs["pricor.person.agreed_with_models"] == 0
    assert attrs["pricor.person.overrode_models"] == 1
    assert attrs["pricor.person.wait_seconds"] >= 0
    arguments = json.loads(attrs["gen_ai.tool.call.arguments"])
    assert arguments == [
        {
            "index": price,
            "header": "Precio lista",
            "settled": None,
            "proposals": [{"stage": "heuristics", "role": "cost_price", "score": 0.4}],
        }
    ]
    assert json.loads(attrs["gen_ai.tool.call.result"]) == {str(price): "ignore"}


def test_the_person_span_separates_escalated_columns_from_corrected_settled_ones(sentry_capture):
    client = build()
    state = upload(client).json()
    index = {c["header"]: c["index"] for c in state["columns"]}

    # the price column was escalated; the VAT column was settled by the cascade and the person changes it
    client.put(
        f"/imports/{state['id']}/roles",
        json={"roles": {index["Precio lista"]: "cost_price", index["IVA"]: "ignore"}},
    )

    (person,) = sentry_capture.by_op("gen_ai.execute_tool")[-1:]
    attrs = person["attributes"]
    assert attrs["pricor.person.columns_reviewed"] == 2
    assert attrs["pricor.person.escalated_columns"] == 1
    assert attrs["pricor.person.corrected_settled"] == 1
    # code and description were settled and left untouched
    assert attrs["pricor.person.accepted_settled_silently"] == 2
    arguments = {item["header"]: item for item in json.loads(attrs["gen_ai.tool.call.arguments"])}
    assert arguments["Precio lista"]["settled"] is None
    assert arguments["IVA"]["settled"] == "vat_rate"


def test_model_work_after_the_answer_is_not_charged_to_the_person(sentry_capture):
    class SlowAdvisor:
        def propose(self, *args, **kwargs):
            time.sleep(0.5)
            raise ModelSchemaError("unusable")

    client = build(advisor=SlowAdvisor())
    state = upload(client).json()
    price = next(c for c in state["columns"] if c["header"] == "Precio lista")["index"]

    client.put(f"/imports/{state['id']}/roles", json={"roles": {price: "cost_price"}})

    (person,) = [
        s for s in sentry_capture.by_op("gen_ai.execute_tool")
        if s["attributes"]["gen_ai.tool.name"] == "ask_person"
    ]
    run = sentry_capture.by_op("gen_ai.invoke_agent")[-1]
    assert run["end_timestamp"] - run["start_timestamp"] >= 0.5
    assert person["end_timestamp"] <= run["start_timestamp"]


def test_confirming_the_model_proposal_counts_as_agreement(sentry_capture):
    client = build()
    state = upload(client).json()
    price = next(c for c in state["columns"] if c["header"] == "Precio lista")["index"]

    client.put(f"/imports/{state['id']}/roles", json={"roles": {price: "cost_price"}})

    (person,) = sentry_capture.by_op("gen_ai.execute_tool")[-1:]
    assert person["attributes"]["pricor.person.agreed_with_models"] == 1
    assert person["attributes"]["pricor.person.overrode_models"] == 0


def test_answers_are_an_agent_run_in_the_conversation_of_the_session(sentry_capture):
    client = build(table=ROLES)
    state = upload(client, language="es").json()

    answer(client, state["id"], "price_includes_vat", "yes")

    runs = sentry_capture.by_op("gen_ai.invoke_agent")
    (answered,) = [r for r in runs if "price_includes_vat" in r["attributes"]["gen_ai.input.messages"]]
    assert answered["name"] == "invoke_agent pricor-import"
    assert answered["attributes"]["gen_ai.conversation.id"] == state["id"]


def test_the_question_helper_is_an_agent_run_in_the_session_conversation(sentry_capture):
    chat = TracedChatClient(
        FakeClient({"reply": "Check VAT.", "suggested_option": "no"}),
        provider="ollama",
        model="gemma4:e4b",
    )
    client = build(table=ROLES, helper_chat=chat)
    state = upload(client, language="es").json()

    response = client.post(
        f"/imports/{state['id']}/questions/price_includes_vat/ask", json={"message": "what is VAT?"}
    )

    assert response.status_code == 200
    (agent,) = [
        s for s in sentry_capture.by_op("gen_ai.invoke_agent")
        if s["name"] == "invoke_agent pricor-question-helper"
    ]
    (chat_span,) = sentry_capture.by_op("gen_ai.chat")
    assert agent["attributes"]["gen_ai.conversation.id"] == state["id"]
    assert chat_span["parent_span_id"] == agent["span_id"]
    assert chat_span["attributes"]["gen_ai.conversation.id"] == state["id"]
    assert chat_span["attributes"]["gen_ai.agent.name"] == "pricor-question-helper"


def test_the_assistant_traces_plan_lookup_and_answer(sentry_capture):
    chat = SequencedFakeClient(
        [
            {
                "intent": "guide_step",
                "product_query": None,
                "supplier_query": None,
                "row_number": None,
                "only_rejected": False,
            },
            {"reply": "Answer the pending questions.", "cited_ids": ["C1"]},
        ]
    )
    traced = TracedChatClient(chat, provider="ollama", model="gemma4:e4b")
    client = build(table=ROLES, assistant_chat=traced)
    state = upload(client, language="es").json()

    response = client.post(
        "/assistant/ask",
        json={"message": "What next?", "screen": "questions", "language": "es", "session_id": state["id"]},
    )

    assert response.status_code == 200
    (agent,) = [
        s for s in sentry_capture.by_op("gen_ai.invoke_agent")
        if s["name"] == "invoke_agent pricor-assistant"
    ]
    assert agent["attributes"]["gen_ai.conversation.id"] == state["id"]
    chats = sentry_capture.by_op("gen_ai.chat")
    assert [c["parent_span_id"] for c in chats] == [agent["span_id"]] * 2
    (lookup,) = [
        s for s in sentry_capture.by_op("gen_ai.execute_tool")
        if s["attributes"]["gen_ai.tool.name"] == "lookup_facts"
    ]
    assert lookup["parent_span_id"] == agent["span_id"]
    assert json.loads(lookup["attributes"]["gen_ai.tool.call.arguments"])["intent"] == "guide_step"
    result = json.loads(lookup["attributes"]["gen_ai.tool.call.result"])
    assert result["facts"] >= 1
    assert "What next?" in agent["attributes"]["gen_ai.input.messages"]
    assert "Answer the pending questions." in agent["attributes"]["gen_ai.output.messages"]


def test_the_assistant_without_a_session_has_no_conversation(sentry_capture):
    chat = SequencedFakeClient(
        [
            {
                "intent": "general",
                "product_query": None,
                "supplier_query": None,
                "row_number": None,
                "only_rejected": False,
            },
            {"reply": "Hello.", "cited_ids": []},
        ]
    )
    client = build(table=ROLES, assistant_chat=chat)

    response = client.post("/assistant/ask", json={"message": "hi", "screen": "home", "language": "en"})

    assert response.status_code == 200
    (agent,) = sentry_capture.by_op("gen_ai.invoke_agent")
    assert "gen_ai.conversation.id" not in agent["attributes"]


def test_without_sentry_the_api_behaves_as_before(sentry_clean):
    client = build()
    created = upload(client)
    assert created.status_code == 201
    price = next(c for c in created.json()["columns"] if c["header"] == "Precio lista")["index"]
    assert client.put(
        f"/imports/{created.json()['id']}/roles", json={"roles": {price: "cost_price"}}
    ).status_code == 200


def test_unknown_sessions_still_404_under_tracing(sentry_capture):
    client = build()
    assert client.put("/imports/nope/roles", json={"roles": {0: "ignore"}}).status_code == 404
