import io

import pytest
from openpyxl import Workbook

from pricor.export.adapters.gemma_output_format import GemmaOutputFormat
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.shared.application.errors import InvalidInputError
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.shared.ports.model_errors import ModelUnavailableError
from pricor.shared.ports.output_format import OutputFormatNotFoundError
from pricor.shared.ports.spreadsheet import SpreadsheetError

from ..adapters.test_gemma_output_format import Chat, reply


@pytest.fixture
def manager():
    db = SqliteDatabase(":memory:")
    yield ManageOutputFormat(FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat())
    db.close()


def template(tmp_path, suffix="csv"):
    path = tmp_path / f"template.{suffix}"
    rows = [[None, None, None], ["SKU", None, "Note"], *[[f"00{i}", i, None] for i in range(7)]]
    if suffix == "csv":
        import csv
        buffer = io.StringIO()
        csv.writer(buffer).writerows(rows)
        path.write_text(buffer.getvalue(), encoding="utf-8", newline="")
    else:
        book = Workbook()
        book.active.title = "Template"
        for row in rows:
            book.active.append(row)
        book.save(path)
    return path


@pytest.mark.parametrize("suffix", ["csv", "xlsx"])
def test_upload_reads_first_nonempty_header_and_five_following_samples(manager, tmp_path, suffix):
    result = manager.upload(template(tmp_path, suffix))
    assert result.name == f"template.{suffix}"
    assert result.state == "proposed"
    assert [c.index for c in result.columns] == [0, 1, 2]
    assert [c.name for c in result.columns] == ["SKU", "Column 2", "Note"]
    assert [c.samples for c in result.columns] == [tuple(f"00{i}" for i in range(5)), tuple(str(i) for i in range(5)), ("",) * 5]
    assert [c.source for c in result.columns] == [None] * 3
    assert manager.get() == result


@pytest.mark.parametrize("error", [False, True])
def test_invalid_or_unavailable_gemma_falls_back_to_heuristics(tmp_path, error):
    db = SqliteDatabase(":memory:")
    chat = Chat(reply("field:not_allowed"), ModelUnavailableError("offline") if error else None)
    manager = ManageOutputFormat(FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat(), GemmaOutputFormat(chat))
    result = manager.upload(template(tmp_path))
    assert result.columns[0].proposal.source == "field:supplier_code"
    assert all(c.proposal.proposed_by == "heuristics" and c.source is None for c in result.columns)
    assert len(chat.calls) == 1
    db.close()


def test_confirm_requires_every_source_and_keeps_proposal(manager, tmp_path):
    proposed = manager.upload(template(tmp_path))
    sources = ["field:supplier_code", "empty", "constant:001"]
    confirmed = manager.confirm(sources)
    assert confirmed.state == "confirmed"
    assert [c.source for c in confirmed.columns] == sources
    assert [c.proposal for c in confirmed.columns] == [c.proposal for c in proposed.columns]
    assert manager.get() == confirmed
    manager.delete()
    with pytest.raises(OutputFormatNotFoundError):
        manager.get()


@pytest.mark.parametrize("sources", [[], ["empty"], ["empty"] * 4,
    ["field:nope", "empty", "empty"], ["constant:", "empty", "empty"],
    ["constant:   ", "empty", "empty"], ["constant:" + "x" * 201, "empty", "empty"],
    ["eval:1+1", "empty", "empty"], [None, "empty", "empty"],
])
def test_rejected_confirmation_never_replaces_stored_format(manager, tmp_path, sources):
    manager.upload(template(tmp_path))
    before = manager.confirm(["empty"] * 3)
    with pytest.raises(InvalidInputError):
        manager.confirm(sources)
    assert manager.get() == before


@pytest.mark.parametrize("length", [1, 200])
def test_constant_length_boundaries(manager, tmp_path, length):
    manager.upload(template(tmp_path))
    assert manager.confirm(["constant:" + "x" * length, "empty", "empty"]).state == "confirmed"


def test_upload_replaces_confirmed_format_but_failed_upload_does_not(manager, tmp_path):
    path = template(tmp_path)
    manager.upload(path)
    before = manager.confirm(["empty"] * 3)
    empty = tmp_path / "empty.csv"
    empty.write_text("\n,,\n", encoding="utf-8")
    with pytest.raises(SpreadsheetError):
        manager.upload(empty)
    assert manager.get() == before
    replacement = manager.upload(path)
    assert replacement.state == "proposed" and all(c.source is None for c in replacement.columns)


def test_missing_format_is_not_found_for_read_and_confirm(manager):
    with pytest.raises(OutputFormatNotFoundError):
        manager.get()
    with pytest.raises(OutputFormatNotFoundError):
        manager.confirm(["empty"])


def test_explicit_sheet_selection_and_single_column(manager, tmp_path):
    path = tmp_path / "sheets.xlsx"
    book = Workbook()
    book.active.append(["Wrong"])
    sheet = book.create_sheet("Chosen")
    sheet.append(["My only field"])
    sheet.append(["sample"])
    book.save(path)
    result = manager.upload(path, "Chosen")
    assert [(c.name, c.samples) for c in result.columns] == [("My only field", ("sample",))]


def test_define_by_hand_confirms_exactly_those_columns_in_order(manager):
    result = manager.define([("Código", "field:supplier_code", None), ("Rubro", "constant:Ferretería", None), ("Nota", "empty", None)])
    assert result.state == "confirmed"
    assert result.name == ""
    assert [(c.index, c.name, c.source, c.samples) for c in result.columns] == [
        (0, "Código", "field:supplier_code", ()),
        (1, "Rubro", "constant:Ferretería", ()),
        (2, "Nota", "empty", ()),
    ]
    assert all(c.proposal.proposed_by == "user" and c.proposal.confidence == 1.0 for c in result.columns)
    assert manager.get() == result


def test_define_keeps_template_samples_for_linked_columns_and_allows_renames(manager, tmp_path):
    uploaded = manager.upload(template(tmp_path))
    result = manager.define([("Extra", "empty", None), ("Code", "field:supplier_code", 0)])
    assert result.name == uploaded.name
    assert [c.name for c in result.columns] == ["Extra", "Code"]
    assert result.columns[0].samples == ()
    assert result.columns[1].samples == uploaded.columns[0].samples
    assert result.columns[1].proposal == uploaded.columns[0].proposal


@pytest.mark.parametrize("columns, message", [
    ([], "at least one column"),
    ([("  ", "empty", None)], "name"),
    ([("A" * 101, "empty", None)], "name"),
    ([("SKU", "empty", None), ("sku ", "empty", None)], "unique"),
    ([("SKU", "field:nope", None)], "source"),
    ([("SKU", "empty", 7)], "template column"),
])
def test_define_rejects_invalid_columns_and_keeps_the_stored_format(manager, columns, message):
    stored = manager.define([("SKU", "field:supplier_code", None)])
    with pytest.raises(InvalidInputError, match=message):
        manager.define(columns)
    assert manager.get() == stored


def test_a_stray_cell_below_the_samples_adds_no_column(manager, tmp_path):
    path = tmp_path / "stray.csv"
    rows = ["SKU,Costo", *[f"00{i},{i}" for i in range(5)], "", ",,,,,,,,nota suelta"]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    assert [column.name for column in manager.upload(path).columns] == ["SKU", "Costo"]


def test_sample_rows_still_widen_the_template(manager, tmp_path):
    path = tmp_path / "wide.csv"
    path.write_text("SKU,Costo\n001,2,extra\n", encoding="utf-8")
    assert [column.name for column in manager.upload(path).columns] == ["SKU", "Costo", "Column 3"]


def csv_template(tmp_path, rows):
    import csv
    path = tmp_path / "template.csv"
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8", newline="")
    return path


def model_reply(*proposals):
    return {"columns": [
        {"index": index, "source": source, "confidence": confidence}
        for index, (source, confidence) in enumerate(proposals)
    ]}


def upload_with_model(tmp_path, rows, *proposals):
    db = SqliteDatabase(":memory:")
    chat = Chat(model_reply(*proposals))
    manager = ManageOutputFormat(FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat(), GemmaOutputFormat(chat))
    result = manager.upload(csv_template(tmp_path, rows))
    db.close()
    return [(c.proposal.source, c.proposal.proposed_by) for c in result.columns]


@pytest.mark.parametrize("header,sample", [("SKU", "A-001"), ("Codigo", "A-1")])
def test_exact_heuristic_alias_wins_over_the_model(tmp_path, header, sample):
    rows = [[header, "Producto", "Costo"], [sample, "Detergente 1L", "1063.02"]]
    proposals = upload_with_model(
        tmp_path, rows, ("field:barcode", 0.7), ("field:category", 0.9), ("field:unit_price", 0.9),
    )
    assert proposals == [
        ("field:supplier_code", "heuristics"),
        ("field:description", "heuristics"),
        ("field:unit_cost_net", "heuristics"),
    ]


def test_model_fills_the_columns_the_heuristic_cannot_match(tmp_path):
    rows = [["Identificador", "Marca comercial"], ["7790001000011", "Acme"]]
    proposals = upload_with_model(tmp_path, rows, ("field:barcode", 0.8), ("field:category", 0.6))
    assert proposals == [("field:barcode", "gemma"), ("field:category", "gemma")]


@pytest.mark.parametrize("samples", [("A-001", "A-002"), ("12345", "67890"), ("7790001000011", "A-002")])
def test_model_barcode_needs_ean_gtin_samples(tmp_path, samples):
    rows = [["Identificador"], *[[sample] for sample in samples]]
    proposals = upload_with_model(tmp_path, rows, ("field:barcode", 0.8))
    assert proposals == [("empty", "gemma")]


def rows_template(tmp_path, rows, suffix="xlsx"):
    path = tmp_path / f"titled.{suffix}"
    book = Workbook()
    for row in rows:
        book.active.append(row)
    book.save(path)
    return path


@pytest.mark.parametrize("suffix", ["csv", "xlsx"])
def test_one_cell_title_rows_above_the_header_are_skipped(manager, tmp_path, suffix):
    rows = [["Ferreteria Ejemplo"], [None, "Lista de precios"], [], ["SKU", "Price"], ["001", 10]]
    if suffix == "csv":
        path = tmp_path / "titled.csv"
        path.write_text("Ferreteria Ejemplo,\n,Lista de precios\n,\nSKU,Price\n001,10\n", encoding="utf-8")
    else:
        path = rows_template(tmp_path, rows)
    uploaded = manager.upload(path)
    assert [column.name for column in uploaded.columns] == ["SKU", "Price"]
    assert uploaded.columns[0].samples == ("001",)


def test_single_column_template_keeps_its_first_row_as_header(manager, tmp_path):
    uploaded = manager.upload(rows_template(tmp_path, [["Productos"], ["Tornillo"], ["Tuerca"]]))
    assert [column.name for column in uploaded.columns] == ["Productos"]


def test_wide_row_too_far_down_keeps_the_first_row_as_header(manager, tmp_path):
    rows = [["Ferreteria Ejemplo"], *([["nota"]] * 10), ["SKU", "Price"]]
    uploaded = manager.upload(rows_template(tmp_path, rows))
    assert uploaded.columns[0].name == "Ferreteria Ejemplo"


@pytest.mark.parametrize("wide", [["001", "text"], ["SKU", 10], ["EAN13", "Price"]])
def test_one_cell_row_stays_the_header_when_the_wider_row_is_not_all_labels(manager, tmp_path, wide):
    uploaded = manager.upload(rows_template(tmp_path, [["Code"], wide]))
    assert uploaded.columns[0].name == "Code"


@pytest.mark.parametrize(
    "rows",
    [
        [["Code"], ["Bolt", "steel"]],  # nothing below to tell labels from data
        [["Code"], ["Bolt", "steel"], ["Nut", "brass"]],  # the wider row looks like the rows below it
        [["Code"], ["Bolt", "steel"], ["Nut", None]],  # a blank cell below is not a different kind
    ],
)
def test_partly_blank_header_above_text_data_stays_the_header(manager, tmp_path, rows):
    uploaded = manager.upload(rows_template(tmp_path, rows))
    assert [column.name for column in uploaded.columns] == ["Code", "Column 2"]
    assert uploaded.columns[0].samples[0] == "Bolt"
