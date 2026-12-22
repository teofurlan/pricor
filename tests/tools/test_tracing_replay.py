import json

from fastapi.testclient import TestClient

from pricor.domain.profile import profile_sheet
from pricor.domain.roles import ColumnRole as R
from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.application.import_first_time import ImportFirstTime
from tools.benchmark.datasets import SheetCase
from tools.tracing.replay import (
    ReplayOptions,
    SheetResult,
    person_edits,
    render_table,
    replay,
    replay_sheet,
    stage_tally,
    summarize,
)

from ..application.fakes import FakeClassifier
from ..entrypoints.test_api import ROLES, ROWS, csv_bytes


def column(index, role, decided_by="heuristics", header="h"):
    return {"index": index, "header": header, "role": role, "decided_by": decided_by}


def test_the_person_sends_undecided_and_wrongly_settled_columns_only():
    columns = [
        column(0, "code"),  # settled correctly: not sent
        column(1, None, decided_by=None),  # undecided: sent
        column(2, "vat_rate"),  # settled wrong: sent
    ]

    edits = person_edits({0: "code", 1: "description", 2: "cost_price"}, columns)

    assert edits.roles == {1: "description", 2: "cost_price"}
    assert edits.unmapped == []


def test_columns_the_labels_do_not_cover_are_never_sent():
    columns = [column(0, "code"), column(1, None, decided_by=None)]

    edits = person_edits({0: "code"}, columns)

    assert edits.roles == {}


def test_a_labeled_index_missing_from_the_session_is_reported_not_guessed():
    edits = person_edits({0: "code", 7: "ignore"}, [column(0, "code")])

    assert edits.roles == {}
    assert edits.unmapped == [7]


def test_the_tally_counts_settled_per_stage_escalated_and_settled_wrong():
    columns = [
        column(0, "code", decided_by="laya"),
        column(1, "description", decided_by="laya"),
        column(2, "vat_rate", decided_by="heuristics"),  # label says cost_price: wrong
        column(3, None, decided_by=None),
        column(4, "ignore", decided_by="gemma"),  # not labeled: not judged
    ]

    tally = stage_tally({0: "code", 1: "description", 2: "cost_price", 3: "ignore"}, columns)

    assert tally.settled_by_stage == {"laya": 2, "heuristics": 1, "gemma": 1}
    assert tally.escalated == 1
    assert tally.settled_wrong == 1


class StubResponse:
    def __init__(self, body, status_code=200):
        self._body, self.status_code = body, status_code

    def json(self):
        return self._body


class StubClient:
    """Records the calls and answers like the API, with a detected header that differs from the label."""

    def __init__(self, columns, header_row=0, fail_on=None):
        self.calls = []
        self.columns = columns
        self.header_row = header_row
        self.fail_on = fail_on

    def _state(self):
        return {
            "id": "s1",
            "header": {"row_index": self.header_row},
            "columns": self.columns,
            "notices": [{"code": "model_unreachable", "message": "m", "stage": "gemma"}],
        }

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        if self.fail_on == "POST" + url:
            self.fail_on = None  # fails once
            return StubResponse({"detail": "boom"}, 500)
        return StubResponse(self._state() if url == "/imports" else {"reply": "ok"}, 201)

    def put(self, url, **kwargs):
        self.calls.append(("PUT", url, kwargs))
        if url.endswith("/header"):
            self.header_row = kwargs["json"]["row_index"]
        return StubResponse(self._state())


def case(expected):
    rows = (("Codigo", "Detalle"), ("A1", "Tornillo"))
    return SheetCase("acme-1", "lista", profile_sheet(rows), expected)


def write_file(tmp_path):
    path = tmp_path / "lista.csv"
    path.write_bytes(b"Codigo,Detalle\nA1,Tornillo\n")
    return path


def test_the_labeled_header_row_is_put_when_the_detected_one_differs(tmp_path):
    client = StubClient([column(0, "code"), column(1, None, decided_by=None)], header_row=0)

    result = replay_sheet(client, case({0: "code", 1: "description"}), write_file(tmp_path), 1, ReplayOptions())

    kinds = [(method, url) for method, url, _ in client.calls]
    assert kinds == [("POST", "/imports"), ("PUT", "/imports/s1/header"), ("PUT", "/imports/s1/roles")]
    assert client.calls[1][2]["json"] == {"row_index": 1}
    assert client.calls[2][2]["json"] == {"roles": {1: "description"}}
    assert result.header_changed is True
    assert result.roles_sent == 1


def test_no_header_call_when_it_matches_and_an_empty_edit_skips_the_roles_call_but_counts(tmp_path):
    client = StubClient([column(0, "code"), column(1, "description")], header_row=1)

    result = replay_sheet(client, case({0: "code", 1: "description"}), write_file(tmp_path), 1, ReplayOptions())

    assert [url for _, url, _ in client.calls] == ["/imports"]
    assert result.header_changed is False
    assert result.roles_calls_skipped == 1
    assert result.roles_sent == 0


def test_a_headerless_label_puts_a_null_header_row(tmp_path):
    client = StubClient([column(0, None, decided_by=None)], header_row=1)

    replay_sheet(client, case({0: "code"}), write_file(tmp_path), None, ReplayOptions())

    assert client.calls[1][2]["json"] == {"row_index": None}


def test_the_assistant_is_asked_once_with_the_session_only_when_requested(tmp_path):
    path = write_file(tmp_path)
    quiet = StubClient([column(0, "code")], header_row=0)
    replay_sheet(quiet, case({0: "code"}), path, 0, ReplayOptions())
    assert not any(url == "/assistant/ask" for _, url, _ in quiet.calls)

    asking = StubClient([column(0, "code")], header_row=0)
    result = replay_sheet(asking, case({0: "code"}), path, 0, ReplayOptions(assistant=True))

    (call,) = [c for c in asking.calls if c[1] == "/assistant/ask"]
    body = call[2]["json"]
    assert body["session_id"] == "s1"
    assert body["language"] == "es"
    assert result.assistant_asked is True


def test_think_time_is_simulated_only_when_asked_and_only_before_the_roles_call(tmp_path):
    slept = []
    path = write_file(tmp_path)
    columns = [column(0, None, decided_by=None)]

    default = replay_sheet(StubClient(columns), case({0: "code"}), path, 0, ReplayOptions(), sleep=slept.append)
    assert slept == [] and default.think_seconds_simulated == 0

    thinking = replay_sheet(
        StubClient(columns), case({0: "code"}), path, 0, ReplayOptions(think_seconds=2.5), sleep=slept.append
    )
    assert slept == [2.5]
    assert thinking.think_seconds_simulated == 2.5


def test_a_failing_sheet_is_recorded_and_the_run_goes_on(tmp_path):
    path = write_file(tmp_path)
    cases = [case({0: "code"}), case({0: "code"})]
    client = StubClient([column(0, "code")], header_row=0, fail_on="POST/imports")

    results = replay(
        client,
        cases,
        lambda source_id: path,
        lambda source_id, sheet: 0,
        ReplayOptions(),
    )

    assert results[0].error is not None and "500" in results[0].error
    assert results[1].error is None


def test_summary_totals_and_table_report_exactly_what_happened():
    ok = SheetResult("a", "s1", columns=4, settled_by_stage={"laya": 2, "gemma": 1}, escalated=1,
                     settled_wrong=1, roles_sent=2, wall_seconds=1.5, notices=["model_unreachable"])
    other = SheetResult("b", "s2", columns=3, settled_by_stage={"laya": 3}, escalated=0,
                        settled_wrong=0, roles_sent=0, wall_seconds=0.5, roles_calls_skipped=1)
    failed = SheetResult("c", "s3", error="HTTP 500")

    summary = summarize([ok, other, failed], tracing_active=False)

    totals = summary["totals"]
    assert totals["sheets"] == 3 and totals["failed"] == 1
    assert totals["columns"] == 7
    assert totals["settled_by_stage"] == {"laya": 5, "gemma": 1}
    assert totals["escalated"] == 1 and totals["settled_wrong"] == 1
    assert totals["wall_seconds"] == 2.0
    assert summary["tracing"]["dsn_set"] is False
    table = render_table(summary)
    assert "a / s1" in table and "HTTP 500" in table and "model_unreachable" in table
    assert "TOTAL" in table
    json.dumps(summary)


def test_replay_over_the_real_app_posts_the_right_roles_and_records_the_person_span(
    sentry_capture, tmp_path
):
    # the price column is only a weak guess (escalated); the VAT column is settled wrong
    table = {**ROLES, "Precio lista": (R.COST_PRICE, 0.4)}
    use_case = ImportFirstTime(
        FileSpreadsheetReader(),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(table))],
        None,
    )
    app = create_app(ApiDependencies(use_case))
    path = tmp_path / "lista.csv"
    path.write_bytes(csv_bytes(ROWS))
    expected = {0: "code", 1: "description", 2: "cost_price", 3: "ignore"}
    sheet_case = SheetCase("acme-1", "lista", profile_sheet(ROWS, 1), expected)

    results = replay(
        TestClient(app, raise_server_exceptions=False),
        [sheet_case],
        lambda source_id: path,
        lambda source_id, sheet: 1,
        ReplayOptions(),
    )

    (result,) = results
    assert result.error is None
    assert result.columns == 4
    assert result.settled_by_stage == {"heuristics": 3}
    assert result.escalated == 1
    assert result.settled_wrong == 1
    assert result.roles_sent == 2
    (person,) = [
        s for s in sentry_capture.by_op("gen_ai.execute_tool")
        if s["attributes"]["gen_ai.tool.name"] == "ask_person"
    ]
    attrs = person["attributes"]
    assert attrs["pricor.person.escalated_columns"] == 1
    assert attrs["pricor.person.corrected_settled"] == 1
    assert json.loads(attrs["gen_ai.tool.call.result"]) == {"2": "cost_price", "3": "ignore"}


def test_each_sheet_is_a_trace_of_its_own(sentry_capture, tmp_path):
    use_case = ImportFirstTime(
        FileSpreadsheetReader(),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(ROLES))],
        None,
    )
    path = tmp_path / "lista.csv"
    path.write_bytes(csv_bytes(ROWS))
    sheet_case = SheetCase("acme-1", "lista", profile_sheet(ROWS, 1), {0: "code"})

    replay(
        TestClient(create_app(ApiDependencies(use_case))),
        [sheet_case, sheet_case],
        lambda source_id: path,
        lambda source_id, sheet: 1,
        ReplayOptions(),
    )

    runs = sentry_capture.by_op("gen_ai.invoke_agent")
    assert len(runs) == 2
    assert len({run["trace_id"] for run in runs}) == 2
