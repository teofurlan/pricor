"""The optional `delimiter` (comma | semicolon) of the CSV downloads, over HTTP."""

import csv
import io

import pytest

from .test_api import make_client, upload
from .test_api_export import approved_import
from .test_api_report import approve, client as report_client, parts  # noqa: F401

CSV_TYPE = "text/csv; charset=utf-8"
UNKNOWN = "unknown delimiter 'tab'; use one of: comma, semicolon"

HOSTILE = [
    ["Codigo", "Descripcion", "Precio lista", "IVA"],
    ["A1", 'Tornillo; "zincado"', "1.210,00", "21%"],
    ["A2", '=HYPERLINK("http://evil";"x")', "968,00", "21%"],
    ["A3", "+54 11 5555", "121,00", "21%"],
    ["A4", "@SUM(A1;A2)", "60,50", "21%"],
    ["A5", "-123", "1.815,00", "21%"],
    ["A6", "Brida", "abc", "21%"],
]


def text(response) -> str:
    return response.content.decode("utf-8-sig")


def parse(response, delimiter=";"):
    return list(csv.reader(io.StringIO(text(response), newline=""), delimiter=delimiter))


def assert_semicolon_csv(response, description_column: int):
    assert response.status_code == 200
    assert response.headers["content-type"] == CSV_TYPE
    raw = text(response)
    rows = parse(response)
    assert ";" in raw.splitlines()[0] and "," not in raw.splitlines()[0]
    descriptions = [row[description_column] for row in rows[1:]]
    # RFC 4180: a field with the delimiter or quotes is quoted, quotes doubled
    assert 'Tornillo; "zincado"' in descriptions
    assert '"Tornillo; ""zincado"""' in raw
    # formula-like text is neutralized; a plain negative number stays raw
    assert "'=HYPERLINK(\"http://evil\";\"x\")" in descriptions
    assert "'+54 11 5555" in descriptions
    assert "'@SUM(A1;A2)" in descriptions
    assert "-123" in descriptions
    assert {len(row) for row in rows} == {len(rows[0])}


def test_products_csv_with_semicolon():
    client = make_client()
    session_id = approved_import(client, HOSTILE)
    response = client.get(f"/imports/{session_id}/export", params={"delimiter": "semicolon"})
    assert_semicolon_csv(response, 1)
    assert text(response).splitlines()[0].startswith("supplier_code;description;")


def test_rejected_csv_with_semicolon():
    client = make_client()
    rows = HOSTILE + [["A7", '=HYPERLINK("http://evil";"x")', "abc", "21%"]]
    rows[-2] = ["A6", "Brida", "abc", "21%"]
    session_id = approved_import(client, rows)
    response = client.get(
        f"/imports/{session_id}/rejected", params={"format": "csv", "delimiter": "semicolon"}
    )
    parsed = parse(response)
    assert response.status_code == 200 and response.headers["content-type"] == CSV_TYPE
    assert parsed[0][:2] == ["source_row", "reasons"] and ";" in text(response).splitlines()[0]
    originals = [row[3] for row in parsed[1:]]  # original cells follow source_row, reasons, code
    assert "'=HYPERLINK(\"http://evil\";\"x\")" in originals
    assert '"\'=HYPERLINK(""http://evil"";""x"")"' in text(response)


def test_combined_csv_with_semicolon():
    client = make_client()
    a = approved_import(client, HOSTILE)
    b = approved_import(client, HOSTILE)
    response = client.post(
        "/imports/combined-export",
        json={"session_ids": [a, b], "format": "csv", "delimiter": "semicolon"},
    )
    assert_semicolon_csv(response, 2)
    assert text(response).splitlines()[0].startswith("supplier;supplier_code;description;")
    rejected = client.post(
        "/imports/combined-export",
        json={"session_ids": [a], "format": "csv", "kind": "rejected", "delimiter": "semicolon"},
    )
    assert text(rejected).splitlines()[0].startswith("supplier;source_row;reasons;")


def test_report_csv_with_semicolon(report_client):  # noqa: F811
    client = report_client
    first = [["Codigo", "Descripcion", "Precio lista", "IVA"]] + [
        [code, "Base", "100,00", "21%"] for code in ("A1", "A2", "A3", "A4", "A5")
    ]
    approve(client, first)
    second = approve(client, [HOSTILE[0]] + [row[:1] + row[1:2] + ["200,00", "21%"] for row in HOSTILE[1:6]])
    response = client.get(
        f"/imports/{second}/report/export", params={"threshold": "0.30", "delimiter": "semicolon"}
    )
    raw = text(response)
    assert response.status_code == 200 and response.headers["content-type"] == CSV_TYPE
    assert raw.splitlines()[0].startswith("section;supplier_code;description;")
    assert "," not in raw.splitlines()[0]
    # the changed description shows up, so it is checked where the report carries it
    descriptions = [row[2] for row in parse(response)[1:]]
    assert 'Tornillo; "zincado"' in descriptions
    assert "'=HYPERLINK(\"http://evil\";\"x\")" in descriptions
    assert "'+54 11 5555" in descriptions and "'@SUM(A1;A2)" in descriptions
    assert "-123" in descriptions
    assert '"Tornillo; ""zincado"""' in raw


def test_comma_is_the_default_and_xlsx_ignores_the_delimiter():
    client = make_client()
    session_id = approved_import(client)
    default = client.get(f"/imports/{session_id}/export")
    assert default.content == client.get(
        f"/imports/{session_id}/export", params={"delimiter": "comma"}
    ).content
    assert text(default).splitlines()[0].startswith("supplier_code,description,")
    xlsx = client.get(f"/imports/{session_id}/export", params={"format": "xlsx", "delimiter": "semicolon"})
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"


def test_an_unknown_delimiter_is_a_422_on_every_route(report_client):  # noqa: F811
    client = report_client
    approve(client, [["Codigo", "Descripcion", "Precio lista", "IVA"], ["A1", "Base", "100,00", "21%"]])
    second = approve(client, [["Codigo", "Descripcion", "Precio lista", "IVA"], ["A1", "Base", "110,00", "21%"]])
    responses = [
        client.get(f"/imports/{second}/export", params={"delimiter": "tab"}),
        client.get(f"/imports/{second}/export", params={"format": "xlsx", "delimiter": "tab"}),
        client.get(f"/imports/{second}/rejected", params={"delimiter": "tab"}),
        client.get(f"/imports/{second}/report/export", params={"delimiter": "tab"}),
        client.post(
            "/imports/combined-export",
            json={"session_ids": [second], "format": "csv", "delimiter": "tab"},
        ),
    ]
    for response in responses:
        assert response.status_code == 422, response.text
        assert response.json() == {"error": {"code": "invalid_input", "message": UNKNOWN}}
