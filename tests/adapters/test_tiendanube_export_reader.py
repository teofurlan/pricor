"""The products CSV of a Tiendanube store, in the shape a real export has (2026-12).

`;` between fields, Windows-1252, LF line ends, 31 columns, prices such as `15,000.00`, and the
product name only on the first row of a product with variants. The products are invented.
"""

import csv
import io
from decimal import Decimal

import pytest

from pricor.shared.ports.spreadsheet import (
    FileTooLargeError,
    SpreadsheetError,
    TooManyRowsError,
    UnsupportedFormatError,
)
from pricor.store_update.adapters.tiendanube_export_reader import TiendanubeExportReader
from pricor.store_update.ports.store_export_reader import NotAStoreExportError

HEADER = (
    "Identificador de URL", "Nombre", "Categorías",
    "Nombre de propiedad 1", "Valor de propiedad 1",
    "Nombre de propiedad 2", "Valor de propiedad 2",
    "Nombre de propiedad 3", "Valor de propiedad 3",
    "Precio", "Precio promocional", "Peso (kg)", "Alto (cm)", "Ancho (cm)", "Profundidad (cm)",
    "Stock", "SKU", "Código de barras", "Mostrar en tienda", "Envío sin cargo", "Descripción",
    "Tags", "Título para SEO", "Descripción para SEO", "Marca", "Producto Físico",
    "MPN (Número de pieza del fabricante)", "Sexo", "Rango de edad", "Costo", "Visibilidad",
)  # fmt: skip


def row(url="cano-pvc", name="Caño PVC", price="3,200.00", **cells):
    values = {"Identificador de URL": url, "Nombre": name, "Precio": price, "Stock": "10", **cells}
    return tuple(values.get(column, "") for column in HEADER)


def text_of(rows, header=HEADER, delimiter=";"):
    buffer = io.StringIO(newline="")
    csv.writer(buffer, delimiter=delimiter, lineterminator="\n").writerows([header, *rows])
    return buffer.getvalue()


@pytest.fixture
def read(tmp_path):
    def _read(content, name="export.csv", encoding="cp1252", **limits):
        path = tmp_path / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode(encoding))
        return TiendanubeExportReader(**limits).read(path)

    return _read


def test_reads_the_products_with_their_codes_and_exact_prices(read):
    export = read(text_of([
        row(SKU="00123", **{"Código de barras": "7790001000064", "Costo": "2,100.00"}),
        row("taladro", "Taladro", "1,089,999.90", **{"Precio promocional": "74,999.90"}),
    ]))  # fmt: skip

    pipe, drill = export.items
    assert (pipe.url_id, pipe.name) == ("cano-pvc", "Caño PVC")
    assert (pipe.sku, pipe.barcode) == ("00123", "7790001000064")
    assert (pipe.price, pipe.promotional_price, pipe.cost) == (Decimal("3200.00"), None, Decimal("2100.00"))
    assert (drill.sku, drill.barcode) == ("", "")
    assert (drill.price, drill.promotional_price, drill.cost) == (Decimal("1089999.90"), Decimal("74999.90"), None)


def test_every_variant_carries_its_product_name_and_its_own_values(read):
    size = {"Nombre de propiedad 1": "Talle"}
    colour = {"Nombre de propiedad 2": "Color", "Valor de propiedad 2": "Azul"}
    export = read(text_of([
        row("remera", "Remera", SKU="REM-S", **size, **{"Valor de propiedad 1": "S"}),
        row("remera", "", SKU="REM-M", **size, **{"Valor de propiedad 1": "M"}, **colour),
        row("gorra", "Gorra"),
    ]))  # fmt: skip

    assert [item.name for item in export.items] == ["Remera", "Remera", "Gorra"]
    assert [item.variant for item in export.items] == [
        (("Talle", "S"),),
        (("Talle", "M"), ("Color", "Azul")),
        (),
    ]


def test_the_name_is_found_even_when_the_rows_were_sorted(read):
    export = read(text_of([row("remera", ""), row("gorra", "Gorra"), row("remera", "Remera")]))

    assert [item.name for item in export.items] == ["Remera", "Gorra", "Remera"]


def test_keeps_the_header_the_cells_and_the_file_format_to_write_it_back(read):
    original = row(**{"Descripción": '<p>Caño;\n1/2" "reforzado"</p>', "SKU": " 00123 "})
    export = read(text_of([original, row("otro", "Otro")]))

    assert export.header == HEADER
    assert export.items[0].cells == original
    assert export.items[0].sku == "00123"
    assert (export.encoding, export.delimiter) == ("cp1252", ";")
    # A description over several lines is still one spreadsheet row.
    assert [item.row_number for item in export.items] == [2, 3]


def test_reads_a_utf8_file_separated_by_commas(read):
    export = read(text_of([row()], delimiter=","), encoding="utf-8-sig")

    assert export.items[0].name == "Caño PVC"
    assert export.header == HEADER
    assert (export.encoding, export.delimiter) == ("utf-8-sig", ",")


def test_plain_utf8_is_written_back_without_a_byte_order_mark(read):
    assert read(text_of([row()]), encoding="utf-8").encoding == "utf-8"


def test_the_cost_column_may_be_missing(read):
    position = HEADER.index("Costo")
    header = HEADER[:position] + HEADER[position + 1 :]
    cells = row()[:position] + row()[position + 1 :]

    assert read(text_of([cells], header)).items[0].cost is None


def test_empty_rows_are_skipped_and_counted_in_the_row_number(read):
    export = read(text_of([row(), ("",) * len(HEADER), row("otro", "Otro")]) + "\n")

    assert [item.row_number for item in export.items] == [2, 4]


@pytest.mark.parametrize("written", ["3200", "3200.5", "3,200", "3,200.50", "0.00"])
def test_accepts_the_ways_a_price_is_written_with_a_decimal_dot(read, written):
    assert read(text_of([row(price=written)])).items[0].price == Decimal(written.replace(",", ""))


@pytest.mark.parametrize("written", ["15.000", "15.000,00", "15,00", "-5.00", "$ 100", "gratis", "1e3", "٣"])
def test_a_price_that_could_be_misread_stops_the_file_and_names_the_row(read, written):
    with pytest.raises(SpreadsheetError, match="row 3.*Precio"):
        read(text_of([row(), row("otro", "Otro", written)]), encoding="utf-8")


@pytest.mark.parametrize("barcode", ["7,79E+12", "7.79E+12", "7.79e+12", "8E+12"])
def test_a_barcode_rounded_by_a_spreadsheet_program_stops_the_file(read, barcode):
    with pytest.raises(SpreadsheetError, match="row 2.*export the products again"):
        read(text_of([row(**{"Código de barras": barcode})]))


def test_a_row_without_its_url_identifier_stops_the_file(read):
    with pytest.raises(SpreadsheetError, match="row 2.*Identificador de URL"):
        read(text_of([row(url=" ")]))


def test_a_row_with_another_number_of_cells_stops_the_file(read):
    with pytest.raises(SpreadsheetError, match="row 3"):
        read(text_of([row(), row()[:-1]]))


def test_an_unclosed_quote_does_not_swallow_the_rest_of_the_file(read):
    with pytest.raises(SpreadsheetError, match="cannot read export.csv"):
        read(text_of([row()]) + '"otro;Otro\n' + ";".join(row()) + "\n")


@pytest.mark.parametrize("missing", ["Identificador de URL", "Nombre", "Precio", "Precio promocional", "SKU", "Código de barras"])
def test_a_file_without_a_needed_column_is_not_a_store_export(read, missing):
    header = tuple("Otra" if column == missing else column for column in HEADER)

    with pytest.raises(NotAStoreExportError) as caught:
        read(text_of([row()], header))
    assert caught.value.missing == (missing,)


def test_a_supplier_list_is_not_a_store_export(read):
    with pytest.raises(NotAStoreExportError):
        read("Código;Descripción;Precio\nA1;Tornillo;100,00\n")


def test_a_repeated_column_is_refused_because_its_value_would_be_ambiguous(read):
    header = tuple("Precio" if column == "Tags" else column for column in HEADER)

    with pytest.raises(NotAStoreExportError, match="Precio"):
        read(text_of([row()], header))


@pytest.mark.parametrize("content", ["", "\n\n", text_of([])])
def test_a_file_without_products_is_refused(read, content):
    with pytest.raises(SpreadsheetError):
        read(content)


def test_bytes_that_are_not_text_are_refused(read):
    with pytest.raises(SpreadsheetError):
        read(b"\x81\x8d\x00\xff")


def test_only_csv_files_are_read(read):
    with pytest.raises(UnsupportedFormatError):
        read(text_of([row()]), name="export.xlsx")


def test_the_size_and_row_limits_are_enforced(read):
    content = text_of([row(), row("otro", "Otro")])

    with pytest.raises(FileTooLargeError):
        read(content, max_file_bytes=100)
    with pytest.raises(TooManyRowsError):
        read(content, max_rows=1)
    assert len(read(content, max_rows=2).items) == 2


def test_a_missing_file_is_reported_as_unreadable(tmp_path):
    with pytest.raises(SpreadsheetError):
        TiendanubeExportReader().read(tmp_path / "nothing.csv")
