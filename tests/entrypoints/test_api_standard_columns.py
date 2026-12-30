"""Choosing the columns of the standard file: `/output-format/standard-columns` and the exports."""

from io import BytesIO

import pytest
from openpyxl import load_workbook

from .test_api_export import csv_rows
from .test_api_output_preview import OWN_COLUMNS, client, output_preview, ready_import, xlsx_rows  # noqa: F401

URL = "/output-format/standard-columns"
NOTHING = {"customized": False, "hidden": [], "names": {}}


def choose(client, preview, hidden=(), names=None, first=None):
    """Save the columns of `preview` with some changes, as the web app does."""
    columns = [
        {"field": column["field"], "visible": column["field"] not in hidden, "name": (names or {}).get(column["field"])}
        for column in preview["columns"]
    ]
    columns.sort(key=lambda column: column["field"] != first)
    return client.put(URL, json={"columns": columns})


def download(client, session_id, fmt="csv"):
    response = client.get(f"/imports/{session_id}/export", params={"format": fmt})
    assert response.status_code == 200
    return csv_rows(response) if fmt == "csv" else xlsx_rows(response)


def sign(client, session_id):
    assert client.post(f"/imports/{session_id}/approve").status_code == 200


def test_the_preview_lists_the_columns_of_the_file(client):  # noqa: F811
    preview = output_preview(client, ready_import(client))
    assert [column["name"] for column in preview["columns"]] == preview["header"]
    assert preview["columns"][0] == {
        "field": "supplier_code", "name": "supplier_code", "standard_name": "supplier_code", "visible": True,
    }
    assert client.get(URL).json() == NOTHING


def test_the_chosen_columns_are_previewed_downloaded_and_remembered(client):  # noqa: F811
    session_id = ready_import(client)
    saved = choose(
        client, output_preview(client, session_id),
        hidden=["source_row", "currency"], names={"supplier_code": "SKU"}, first="unit_cost_net",
    )
    assert (saved.status_code, saved.json()) == (
        200, {"customized": True, "hidden": ["currency", "source_row"], "names": {"supplier_code": "SKU"}}
    )
    preview = output_preview(client, session_id)
    assert preview["header"] == ["unit_cost_net", "SKU", "description", "vat_rate"]
    assert [column["field"] for column in preview["columns"] if not column["visible"]] == ["currency", "source_row"]

    sign(client, session_id)
    assert download(client, session_id) == download(client, session_id, "xlsx") == [preview["header"], *preview["rows"]]
    assert output_preview(client, ready_import(client))["header"] == preview["header"]


def test_a_signed_list_keeps_the_columns_it_was_signed_with(client):  # noqa: F811
    plain, chosen = ready_import(client), ready_import(client)
    sign(client, plain)
    before = download(client, plain)
    choose(client, output_preview(client, chosen), hidden=["source_row"])
    sign(client, chosen)
    assert client.delete(URL).status_code == 204
    assert client.get(URL).json() == NOTHING
    assert download(client, plain) == before
    assert "source_row" in before[0]
    assert "source_row" not in download(client, chosen)[0]


def test_a_combined_file_uses_the_columns_of_the_last_list(client):  # noqa: F811
    first, last = ready_import(client), ready_import(client)
    sign(client, first)
    choose(client, output_preview(client, last), hidden=["source_row"], names={"supplier_code": "SKU"})
    sign(client, last)
    response = client.post("/imports/combined-export", json={"session_ids": [first, last], "format": "csv"})
    assert response.status_code == 200
    rows = csv_rows(response)
    assert rows[0] == ["supplier", "SKU", *download(client, last)[0][1:]]
    assert {len(row) for row in rows} == {len(rows[0])}


def test_a_format_of_the_stores_own_ignores_the_changes_until_it_is_removed(client):  # noqa: F811
    session_id = ready_import(client)
    choose(client, output_preview(client, session_id), hidden=["source_row"])
    client.put("/output-format", json={"columns": OWN_COLUMNS})
    own = output_preview(client, session_id)
    assert own["header"] == [column["name"] for column in OWN_COLUMNS]
    assert own["columns"] is None
    client.delete("/output-format")
    assert "source_row" not in output_preview(client, session_id)["header"]


@pytest.mark.parametrize("body", [
    {"columns": []},
    {"columns": [{"field": "nope", "visible": True}]},
    {"columns": [{"field": "supplier_code", "visible": "yes please"}]},
    {"columns": [{"field": "supplier_code", "visible": True, "name": "description"}]},
])
def test_an_invalid_choice_changes_nothing(client, body):  # noqa: F811
    assert client.put(URL, json=body).status_code == 422
    assert client.get(URL).json() == NOTHING



def test_a_name_that_looks_like_a_formula_is_written_as_text(client):  # noqa: F811
    session_id = ready_import(client)
    choose(client, output_preview(client, session_id), names={"supplier_code": "=1+1"})
    preview = output_preview(client, session_id)
    sign(client, session_id)
    assert preview["header"][0] == download(client, session_id)[0][0] == "'=1+1"
    response = client.get(f"/imports/{session_id}/export", params={"format": "xlsx"})
    cell = load_workbook(BytesIO(response.content)).worksheets[0]["A1"]
    assert (cell.value, cell.data_type) == ("=1+1", "s")
