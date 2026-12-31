"""The opt-in selling-price source: math, exports and proposers."""

import csv
import io
from dataclasses import replace
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.gemma_output_format import GemmaOutputFormat
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.shared.adapters.ollama_client import ChatReply
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.domain.contract import ContractRecord
from pricor.shared.ports.output_format import (
    OUTPUT_FIELDS,
    SELLING_PRICE_CURRENCY_SOURCE,
    SELLING_PRICE_SOURCE,
    OutputColumn,
    OutputFormat,
    OutputProposal,
    Pricing,
    TemplateColumn,
    cost_to_price,
    selling_price,
    validate_pricing,
    validate_source,
)
from pricor.shared.ports.price_history import ImportedRecord

from .exports import sample


def pricing(markup, step=None):
    return Pricing(Decimal(markup), step)


@pytest.mark.parametrize(("cost", "markup", "step", "expected"), [
    ("100", "30", None, "130.00"),
    ("101", "30", 10, "140.00"),
    ("100", "10", 10, "110.00"),  # an exact multiple stays
    ("100", "30", 1, "130.00"),
    ("101", "30", 1, "132.00"),  # 131.30 up to the next unit
    ("101", "30", 50, "150.00"),
    ("101", "30", 100, "200.00"),
    ("10.005", "10", None, "11.01"),  # 11.0055 half-up to cents
])
def test_selling_price_math(cost, markup, step, expected):
    assert selling_price(Decimal(cost), pricing(markup, step)) == Decimal(expected)


def test_selling_price_without_markup_is_none():
    assert selling_price(Decimal("100"), Pricing()) is None


@pytest.mark.parametrize(("cost", "step", "row_rate", "expected"), [
    ("100", None, None, "157.30"),  # no rate in the row: the store's
    ("100", None, "10.5", "143.65"),  # the row's own rate wins
    ("100", None, "0", "130.00"),  # an exempt product stays exempt
    ("100", 10, None, "160.00"),  # rounded up after VAT, not before
    ("10.005", None, None, "15.74"),  # 15.737865, rounded once
])
def test_vat_is_added_to_the_selling_price_when_the_option_is_on(cost, step, row_rate, expected):
    rate = None if row_rate is None else Decimal(row_rate)
    price = selling_price(Decimal(cost), Pricing(Decimal("30"), step, Decimal("21")), rate)
    assert price == Decimal(expected)


def test_the_rate_of_the_row_is_ignored_while_the_option_is_off():
    assert selling_price(Decimal("100"), pricing("30"), Decimal("21")) == Decimal("130.00")


@pytest.mark.parametrize("vat", ["0", "-21", "100.01", "NaN"])
def test_an_invalid_vat_rate_is_rejected(vat):
    with pytest.raises(ValueError):
        validate_pricing(Decimal("30"), None, Decimal(vat))


@pytest.mark.parametrize(("markup", "step"), [
    (Decimal("0"), None), (Decimal("-5"), None), (Decimal("1000.01"), None), (Decimal("NaN"), None),
    (Decimal("10"), 5), (Decimal("10"), 0), (Decimal("10"), True),
])
def test_invalid_pricing_is_rejected(markup, step):
    with pytest.raises(ValueError):
        validate_pricing(markup, step)


def test_valid_pricing_bounds():
    assert validate_pricing(Decimal("1000"), 100) == Pricing(Decimal("1000"), 100)
    assert validate_pricing(None, None) == Pricing()


def test_selling_price_is_a_valid_source_but_not_a_proposable_field():
    assert validate_source(SELLING_PRICE_SOURCE) == SELLING_PRICE_SOURCE
    assert "selling_price" not in OUTPUT_FIELDS


# -- exports --

COLUMNS = [("Costo", "field:unit_cost_net", "price"), ("PVP", SELLING_PRICE_SOURCE, "price")]


def fmt(columns, price=None):
    cols = tuple(
        OutputColumn(i, name, (), OutputProposal(source, "user", 1.0), source, kind)
        for i, (name, source, kind) in enumerate(columns)
    )
    return OutputFormat("t", "confirmed", cols, price or Pricing())


def data(cost="101", vat_rate=None):
    record = ContractRecord("A1", "Tornillo", Decimal(cost), "ARS", vat_rate=vat_rate)
    return sample(accepted=[ImportedRecord(1, record)], rejected=[])


def csv_rows(content):
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))


def test_csv_and_xlsx_carry_the_same_selling_price():
    output = fmt(COLUMNS, pricing("30", 10))
    assert csv_rows(CsvExporter().export_formatted(data(), output)) == [["Costo", "PVP"], ["101.00", "140.00"]]
    sheet = load_workbook(io.BytesIO(XlsxExporter().export_formatted(data(), output)))["Products"]
    cells = list(sheet)[1]
    assert [float(c.value) for c in cells] == [101.0, 140.0]
    assert cells[1].data_type == "n"
    assert cells[1].number_format == "0.00"


def test_unit_cost_is_untouched_and_two_decimals_without_rounding():
    output = fmt(COLUMNS, pricing("30"))
    assert csv_rows(CsvExporter().export_formatted(data("100"), output))[1] == ["100.00", "130.00"]


def test_combined_export_uses_the_selling_price():
    output = fmt(COLUMNS, pricing("30", 10))
    assert csv_rows(CsvExporter().export_combined([data()], output))[1][-1] == "140.00"


def test_exports_add_the_vat_of_each_row_and_leave_the_cost_alone():
    output = fmt(COLUMNS, Pricing(Decimal("30"), None, Decimal("21")))
    assert csv_rows(CsvExporter().export_formatted(data("100"), output))[1] == ["100.00", "157.30"]
    reduced = data("100", Decimal("10.5"))
    assert csv_rows(CsvExporter().export_formatted(reduced, output))[1] == ["100.00", "143.65"]


def test_a_selling_price_column_without_markup_is_empty():
    assert csv_rows(CsvExporter().export_formatted(data(), fmt(COLUMNS)))[1] == ["101.00", ""]


def test_a_row_without_cost_has_an_empty_selling_price(monkeypatch):
    from pricor.export.adapters import export_common

    monkeypatch.setattr(export_common, "_as_decimal", lambda value: None)
    output = fmt([("PVP", SELLING_PRICE_SOURCE, "price")], pricing("30"))
    assert csv_rows(CsvExporter().export_formatted(data(), output))[1] == [""]


# -- lists converted to pesos (#318) --

PRICED = [
    ("Costo", "field:unit_cost_net", "price"),
    ("Moneda", "field:currency", "text"),
    ("PVP", SELLING_PRICE_SOURCE, "price"),
    ("Moneda PVP", SELLING_PRICE_CURRENCY_SOURCE, "text"),
]
PESOS = ContractRecord("P19176", "Taladro", Decimal("3387.84"), "ARS")
DOLLARS = ContractRecord("P38333", "Amoladora", Decimal("7873.04"), "USD")
CONVERTED = replace(DOLLARS, unit_cost_net_converted=Decimal("13029881.20"), fx_rate=Decimal("1655"))


def mixed(*records):
    return sample(accepted=[ImportedRecord(n, record) for n, record in enumerate(records, 1)], rejected=[])


@pytest.mark.parametrize(("record", "expected"), [
    (PESOS, (Decimal("3387.84"), "ARS")),
    (DOLLARS, (Decimal("7873.04"), "USD")),
    (CONVERTED, (Decimal("13029881.20"), "ARS")),
])
def test_a_price_starts_from_the_converted_cost_when_there_is_one(record, expected):
    assert cost_to_price(record) == expected


def test_a_converted_row_is_priced_in_pesos_in_every_file():
    output = fmt(PRICED, pricing("30"))
    rows = mixed(PESOS, CONVERTED)
    expected = [
        ["3387.84", "ARS", "4404.19", "ARS"],
        ["7873.04", "USD", "16938845.56", "ARS"],
    ]
    assert csv_rows(CsvExporter().export_formatted(rows, output))[1:] == expected
    assert [list(row) for row in CsvExporter().preview(rows, output, 10).rows] == expected
    assert [row[1:] for row in csv_rows(CsvExporter().export_combined([rows], output))[1:]] == expected
    sheet = load_workbook(io.BytesIO(XlsxExporter().export_formatted(rows, output)))["Products"]
    assert [cell.value for cell in list(sheet)[2]] == [7873.04, "USD", 16938845.56, "ARS"]


def test_vat_and_rounding_apply_to_the_converted_cost():
    output = fmt([("PVP", SELLING_PRICE_SOURCE, "price")], Pricing(Decimal("30"), 100, Decimal("21")))
    assert csv_rows(CsvExporter().export_formatted(mixed(CONVERTED), output))[1] == ["20496100.00"]


def test_a_row_that_was_not_converted_keeps_its_own_currency():
    output = fmt(PRICED, pricing("30"))
    assert csv_rows(CsvExporter().export_formatted(mixed(DOLLARS), output))[1] == ["7873.04", "USD", "10234.95", "USD"]


def test_the_currency_of_a_price_that_does_not_exist_is_empty():
    assert csv_rows(CsvExporter().export_formatted(mixed(CONVERTED), fmt(PRICED)))[1] == ["7873.04", "USD", "", ""]


@pytest.mark.parametrize(("records", "expected"), [
    ((PESOS, CONVERTED), ("ARS",)),
    ((PESOS, DOLLARS), ("ARS", "USD")),
])
def test_the_preview_says_the_currencies_of_the_selling_price_in_the_whole_file(records, expected):
    preview = CsvExporter().preview(mixed(*records), fmt(PRICED[:3], pricing("30")), 1)
    assert preview.selling_price_currencies == expected


def test_a_file_without_a_selling_price_has_no_currency_to_say():
    assert CsvExporter().preview(mixed(CONVERTED), None, 1).selling_price_currencies is None
    assert CsvExporter().preview(mixed(CONVERTED), fmt(PRICED[:2], pricing("30")), 1).selling_price_currencies is None


def test_the_selling_price_currency_is_a_valid_source_but_never_proposed():
    assert validate_source(SELLING_PRICE_CURRENCY_SOURCE) == SELLING_PRICE_CURRENCY_SOURCE
    assert "selling_price_currency" not in OUTPUT_FIELDS
    chat = Chat({"columns": [{"index": 0, "source": SELLING_PRICE_CURRENCY_SOURCE, "confidence": 0.99}]})
    (proposal,) = GemmaOutputFormat(chat).propose([TemplateColumn(0, "Moneda", ("ARS",))])
    assert proposal.source == "empty"


def test_pricing_alone_never_changes_an_export():
    plain = fmt(COLUMNS[:1])
    priced = fmt(COLUMNS[:1], pricing("30", 10))
    for exporter in (CsvExporter(), XlsxExporter()):
        plain_bytes = exporter.export_formatted(data(), plain)
        priced_bytes = exporter.export_formatted(data(), priced)
        if isinstance(exporter, CsvExporter):
            assert plain_bytes == priced_bytes
        else:
            assert [[c.value for c in row] for row in load_workbook(io.BytesIO(plain_bytes))["Products"]] == [
                [c.value for c in row] for row in load_workbook(io.BytesIO(priced_bytes))["Products"]
            ]


# -- proposers --

@pytest.mark.parametrize("header", ["Precio venta", "Precio de venta", "PVP", "Selling price", "Precio de Venta"])
def test_heuristic_never_proposes_the_selling_price(header):
    proposal, = HeuristicOutputFormat().propose((TemplateColumn(0, header, ()),))
    assert proposal.source != SELLING_PRICE_SOURCE


class Chat:
    def __init__(self, content):
        self.content = content
        self.calls = []

    def chat_json(self, system, user, schema):
        self.calls.append(system)
        return ChatReply(self.content, 0.1)


def test_gemma_never_proposes_the_selling_price_and_the_prompt_omits_it():
    chat = Chat({"columns": [{"index": 0, "source": SELLING_PRICE_SOURCE, "confidence": 0.99}]})
    result, = GemmaOutputFormat(chat).propose((TemplateColumn(0, "Precio de venta", ("12",)),))
    assert (result.source, result.confidence) == ("empty", 0.0)
    assert "selling_price" not in chat.calls[0]
