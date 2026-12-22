"""A markup set for one supplier replaces the store-wide one, for that supplier only."""

import csv
import io
from decimal import Decimal

import pytest

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.application.export_import import ExportImport
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.export.application.manage_supplier_markup import ManageSupplierMarkup
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.shared.application.errors import InvalidInputError

from ..persistence.sessions import Flow

SUPPLIER = "Ferreteria Ejemplo"


@pytest.fixture
def db():
    database = SqliteDatabase(":memory:")
    formats = ManageOutputFormat(FileSpreadsheetReader(), database.output_format, HeuristicOutputFormat())
    formats.define([("Costo", "field:unit_cost_net", None)])
    formats.set_pricing(Decimal("100"), None)
    formats.define([("Costo", "field:unit_cost_net", None), ("PVP", "field:selling_price", None)])
    yield database
    database.close()


@pytest.fixture
def markups(db):
    return ManageSupplierMarkup(db.supplier_markups, db.output_format)


def approved(db, repository, supplier=SUPPLIER):
    flow = Flow(repository, supplier=supplier, output_formats=db.output_format, supplier_markups=db.supplier_markups)
    return flow.approved().id


def factors(db, repository, *ids):
    """Selling price over cost of the first product of each import, read from the downloaded files."""
    exports = ExportImport(repository.get, [CsvExporter()], output_format=db.output_format)
    result = []
    for session_id in ids:
        row = list(csv.DictReader(io.StringIO(exports.products(session_id, "csv").content.decode("utf-8-sig"))))[0]
        result.append(round(Decimal(row["PVP"]) / Decimal(row["Costo"]), 2))
    return result


def test_the_supplier_markup_wins_only_for_that_supplier(db, markups):
    repository = InMemoryImportSessionRepository()
    markups.set("  ferreteria EJEMPLO ", Decimal("50"))  # the same supplier, written differently
    assert factors(db, repository, approved(db, repository), approved(db, repository, "Otro")) == [
        Decimal("1.50"), Decimal("2.00"),
    ]


def test_an_approved_import_keeps_the_markup_it_was_approved_with(db, markups):
    repository = InMemoryImportSessionRepository()
    markups.set(SUPPLIER, Decimal("50"))
    first = approved(db, repository)
    markups.set(SUPPLIER, None)
    assert factors(db, repository, first, approved(db, repository)) == [Decimal("1.50"), Decimal("2.00")]


def test_a_combined_file_prices_each_import_with_its_own_markup(db, markups):
    repository = InMemoryImportSessionRepository()
    markups.set(SUPPLIER, Decimal("50"))
    ids = [approved(db, repository), approved(db, repository, "Otro")]
    exports = ExportImport(repository.get, [CsvExporter()], output_format=db.output_format)
    rows = list(csv.reader(io.StringIO(exports.combined(ids, "csv").content.decode("utf-8-sig"))))[1:]
    seen = {row[0]: round(Decimal(row[2]) / Decimal(row[1]), 2) for row in rows}
    assert seen == {SUPPLIER: Decimal("1.50"), "Otro": Decimal("2.00")}


def test_reading_says_which_markup_applies(db, markups):
    before = markups.get(SUPPLIER)
    assert (before.supplier_percent, before.store_percent) == (None, Decimal("100"))
    after = markups.set(SUPPLIER, Decimal("12.5"))
    assert (after.supplier_percent, after.store_percent) == (Decimal("12.5"), Decimal("100"))
    assert markups.get(SUPPLIER) == after
    db.output_format.delete()
    assert markups.get(SUPPLIER).store_percent is None


@pytest.mark.parametrize(("supplier", "markup"), [
    (SUPPLIER, "0"), (SUPPLIER, "-1"), (SUPPLIER, "1000.01"), (SUPPLIER, "NaN"), ("   ", "30"),
])
def test_an_invalid_markup_or_supplier_changes_nothing(markups, supplier, markup):
    with pytest.raises(InvalidInputError):
        markups.set(supplier, Decimal(markup))
    assert markups.get(SUPPLIER).supplier_percent is None
