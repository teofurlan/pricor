import pytest
from fastapi.testclient import TestClient

from pricor.assistant.adapters.gemma_assistant import GemmaAssistant
from pricor.shared.adapters.ollama_client import ChatReply
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.memory.adapters.sqlite_memory_store import SqliteMemoryStore
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.application.cascade import ClassifierStage
from pricor.memory.application.manage_memory import ManageMemory
from pricor.price_report.application.report_price_changes import ReportPriceChanges
from pricor.importing.application.reuse_supplier_plan import ReuseSupplierPlan
from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.entrypoints.rate_limit import classify_request
from pricor.entrypoints.workspaces import WORKSPACE_PREFIXES
from pricor.shared.ports.model_errors import ModelInvalidJsonError, ModelTimeoutError, ModelUnavailableError

from ..application.fakes import FakeClassifier
from ..application.test_manage_memory import FakeEmbedder
from .test_api import ROLES, answer, upload


class SequencedFakeClient:
    """Returns canned replies in order, or raises a configured error."""

    def __init__(self, responses=None, error=None):
        self.responses = list(responses or [])
        self.error = error
        self.calls = []

    def chat_json(self, system, user, schema):
        self.calls.append({"system": system, "user": user, "schema": schema})
        if self.error is not None:
            raise self.error
        content = self.responses.pop(0) if self.responses else {}
        return ChatReply(content, 0.1)


@pytest.fixture
def assistant_api(tmp_path):
    db = SqliteDatabase(tmp_path / "pricor.sqlite")
    embedder = FakeEmbedder()
    memory = ManageMemory(SqliteMemoryStore(db, embedder.model), embedder, db.sessions.get)
    imports = ReuseSupplierPlan(
        FileSpreadsheetReader(),
        db.sessions,
        [ClassifierStage("fake", FakeClassifier(ROLES))],
        plans=db.plans,
        approvals=db,
        memory=memory,
    )
    reports = ReportPriceChanges(imports.get, db.history)
    chat = SequencedFakeClient()
    app = create_app(
        ApiDependencies(
            imports,
            reports=reports,
            memory=memory,
            plans=db.plans,
            history=db.history,
            assistant=GemmaAssistant(chat),
        )
    )
    client = TestClient(app, raise_server_exceptions=False)
    return client, chat, memory


def test_post_assistant_ask_returns_grounded_reply_and_verified_citations(assistant_api):
    client, chat, _ = assistant_api
    created = upload(client, language="es")
    assert created.status_code == 201
    state = created.json()

    chat.responses = [
        {
            "intent": "guide_step",
            "product_query": None,
            "supplier_query": None,
            "row_number": None,
            "only_rejected": False,
        },
        {
            "reply": "Todavía faltan responder las preguntas pendientes para generar el plan.",
            "cited_ids": ["C1", "C999"],
        },
    ]

    response = client.post(
        "/assistant/ask",
        json={
            "message": "  ¿Qué paso sigue ahora?  ",
            "screen": "questions",
            "language": "es",
            "session_id": state["id"],
            "history": [{"role": "user", "text": "Hola"}],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "Todavía faltan responder las preguntas pendientes para generar el plan."
    assert len(body["citations"]) == 1
    assert body["citations"][0]["id"] == "C1"
    assert body["citations"][0]["kind"] == "screen_guide"
    assert body["citations"][0]["session_id"] == state["id"]
    # Session state must remain completely untouched.
    assert client.get(f"/imports/{state['id']}").json() == state


def test_post_assistant_ask_works_without_session_on_home_screen(assistant_api):
    client, chat, memory = assistant_api
    saved = memory.create_note("Ferretería Sur da 15% por pago en efectivo", supplier_name="Ferretería Sur")

    chat.responses = [
        {
            "intent": "plan_or_memory",
            "product_query": None,
            "supplier_query": "Ferretería Sur",
            "row_number": None,
            "only_rejected": False,
        },
        {
            "reply": "Tienes una nota guardada: Ferretería Sur da 15% por pago en efectivo.",
            "cited_ids": ["C2"],
        },
    ]

    response = client.post(
        "/assistant/ask",
        json={
            "message": "¿Qué nota guardé sobre Ferretería Sur?",
            "screen": "home",
            "language": "es",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["citations"]) == 1
    assert body["citations"][0]["kind"] == "memory"
    assert body["citations"][0]["memory_id"] == saved.id


def test_unknown_session_id_returns_404_without_calling_model(assistant_api):
    client, chat, _ = assistant_api
    response = client.post(
        "/assistant/ask",
        json={"message": "Help", "screen": "preview", "language": "en", "session_id": "missing"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "session_not_found"
    assert chat.calls == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"message": ""},
        {"message": "   "},
        {"message": "x" * 501},
        {"message": 42},
        {"message": "Hi", "screen": "unknown"},
        {"message": "Hi", "language": "fr"},
        {"message": "Hi", "session_id": "   "},
        {"message": "Hi", "extra": True},
        {"message": "Hi", "history": [{"role": "user", "text": "x"}] * 7},
        {"message": "Hi", "history": [{"role": "system", "text": "x"}]},
        {"message": "Hi", "history": [{"role": "user", "text": "x" * 1501}]},
    ],
)
def test_invalid_request_returns_422_without_calling_model(assistant_api, body):
    client, chat, _ = assistant_api
    response = client.post("/assistant/ask", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert chat.calls == []


@pytest.mark.parametrize("error", [ModelUnavailableError, ModelTimeoutError, ModelInvalidJsonError])
def test_model_failures_return_503_model_unavailable(assistant_api, error):
    client, chat, _ = assistant_api
    chat.error = error("Ollama is unreachable")
    response = client.post(
        "/assistant/ask",
        json={"message": "¿Qué hago acá?", "screen": "home", "language": "es"},
    )
    assert response.status_code == 503
    assert response.json() == {
        "error": {"code": "model_unavailable", "message": "Ollama is unreachable"}
    }


def test_unconfigured_assistant_returns_503(tmp_path):
    db = SqliteDatabase(tmp_path / "pricor.sqlite")
    imports = ReuseSupplierPlan(
        FileSpreadsheetReader(),
        db.sessions,
        [ClassifierStage("fake", FakeClassifier(ROLES))],
        plans=db.plans,
        approvals=db,
    )
    client = TestClient(create_app(ApiDependencies(imports)), raise_server_exceptions=False)
    response = client.post(
        "/assistant/ask",
        json={"message": "Help", "screen": "home", "language": "en"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_unavailable"


def test_assistant_route_is_workspace_scoped_and_heavy_rate_limited():
    assert "assistant" in WORKSPACE_PREFIXES
    assert classify_request("POST", "/assistant/ask") == "heavy"


def _ready_session(client, rows: list[str]) -> dict:
    csv_bytes = ("\n".join(rows) + "\n").encode("utf-8")
    created = client.post(
        "/imports",
        data={"supplier_name": "Acme", "language": "es"},
        files={"file": ("rows.csv", csv_bytes, "text/csv")},
    )
    assert created.status_code == 201
    state = created.json()
    if state["status"] == "header_choice_required":
        state = client.put(f"/imports/{state['id']}/header", json={"row_index": 0}).json()
    while state["questions"]:
        q = state["questions"][0]
        token = {"price_includes_vat": "no", "currency": "ARS", "number_format": "decimal_point"}.get(
            q["id"], q["options"][0]["token"]
        )
        state = answer(client, state["id"], q["id"], token).json()
    assert state["status"] == "ready_for_preview"
    return state


def test_preview_resolves_page_containing_row_number_under_filter(assistant_api):
    client, _, _ = assistant_api
    rows = ["Codigo,Descripcion,Precio lista,IVA"]
    for i in range(1, 56):
        rows.append(f"R{i},Broken {i},not_a_price,21%")
    rows.append("A1,Good Bolt,100,21%")
    state = _ready_session(client, rows)
    session_id = state["id"]

    # Row 53 is the 52nd rejected row (0-based index 51 in filtered rejected rows -> offset 50 with limit 50).
    res = client.get(f"/imports/{session_id}/preview?limit=50&status=rejected&row_number=53")
    assert res.status_code == 200
    body = res.json()
    assert body["offset"] == 50
    assert any(item["row_number"] == 53 for item in body["items"])

    # Invalid row_number is rejected cleanly.
    bad = client.get(f"/imports/{session_id}/preview?row_number=0")
    assert bad.status_code == 422


def test_post_assistant_ask_serializes_row_status_on_session_row_citations(assistant_api):
    client, chat, _ = assistant_api
    state = _ready_session(
        client,
        [
            "Codigo,Descripcion,Precio lista,IVA",
            "A1,Bolt,100,21%",
            "A2,Broken,consultar,21%",
        ],
    )

    chat.responses = [
        {
            "intent": "session_rows",
            "product_query": None,
            "supplier_query": None,
            "row_number": 3,
            "only_rejected": True,
        },
        {"reply": "La fila 3 fue rechazada.", "cited_ids": ["C2"]},
    ]
    response = client.post(
        "/assistant/ask",
        json={"message": "¿Por qué falló la fila 3?", "screen": "preview", "language": "es", "session_id": state["id"]},
    )
    assert response.status_code == 200
    citation = response.json()["citations"][0]
    assert citation["kind"] == "session_row"
    assert citation["row_number"] == 3
    assert citation["row_status"] == "rejected"
