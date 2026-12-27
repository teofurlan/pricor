"""The file Tiendanube imports: the exported text with only the approved prices replaced."""

from decimal import Decimal as D

import pytest

from pricor.shared.ports.spreadsheet import SpreadsheetError, TooManyRowsError
from pricor.store_update.adapters.tiendanube_export_reader import TiendanubeExportReader
from pricor.store_update.adapters.tiendanube_update_writer import TiendanubeUpdateWriter

# Quoted as the store does it: whatever has a space, whether it needs quotes or not.
HEADER = (
    '"Identificador de URL";Nombre;"Nombre de propiedad 1";"Valor de propiedad 1";Precio;'
    '"Precio promocional";Stock;SKU;"Código de barras";Descripción;Costo\n'
)
PIPE = 'cano-pvc;"Caño PVC";;;3,200.00;2,900.00;10;00123;7790001000064;"<p>Uno; ""dos""\ny tres</p>\n";2,100.00\n'
SMALL = 'remera;Remera;Talle;S;"15,000.00";;3;REM-S;;;\n'
LARGE = "remera;;Talle;L;15,000.00;;0;REM-L;;;\n"
CAP = "gorra;Gorra;;;;;5;GOR;;;\n"
EXPORT = HEADER + PIPE + SMALL + LARGE + CAP


@pytest.fixture
def write(tmp_path):
    def _write(prices, content=EXPORT, encoding="cp1252", **limits):
        path = tmp_path / "export.csv"
        path.write_bytes(content.encode(encoding))
        return TiendanubeUpdateWriter(**limits).write(path, prices).decode(encoding)

    return _write


def _without_stock(row: str, stock: str) -> str:
    return row.replace(f";{stock};", ";;", 1)


def test_only_the_approved_price_changes_and_stock_is_cleared(write):
    assert write({2: D("4100.50")}) == HEADER + _without_stock(PIPE.replace("3,200.00", "4100.50"), "10")


def test_a_product_keeps_all_its_variants_with_blank_stock(write):
    """The product's own fields are on its first variant only, so that row has to be there."""
    assert write({4: D("18000.00")}) == (
        HEADER + _without_stock(SMALL, "3") + _without_stock(LARGE.replace("15,000.00", "18000.00"), "0")
    )


def test_a_quoted_and_a_blank_price_are_replaced(write):
    updated = write({3: D("18000"), 5: D("900.00")})

    assert updated == (
        HEADER
        + _without_stock(SMALL.replace('"15,000.00"', "18000.00"), "3")
        + _without_stock(LARGE, "0")
        + "gorra;Gorra;;;900.00;;;GOR;;;\n"
    )


def test_stock_is_cleared_before_price_and_when_quoted(write):
    header = "Identificador de URL;Nombre;Stock;Precio;Precio promocional;SKU;Código de barras\n"
    content = header + 'a;Alfa;"10";1,000.00;;A;\n' + "b;Beta;;2,000.00;;B;\n"

    assert write({2: D("1250.00"), 3: D("2500.00")}, content) == (
        header + "a;Alfa;;1250.00;;A;\n" + "b;Beta;;2500.00;;B;\n"
    )


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_the_encoding_is_kept(tmp_path, encoding):
    path = tmp_path / "export.csv"
    path.write_bytes((HEADER + PIPE).encode(encoding))

    assert TiendanubeUpdateWriter().write(path, {2: D("1.00")}) == (
        (HEADER + _without_stock(PIPE.replace("3,200.00", "1.00"), "10")).encode(encoding)
    )


def test_commas_windows_line_ends_and_a_missing_last_one_are_kept(write):
    header = "Identificador de URL,Nombre,Precio,Precio promocional,SKU,Código de barras"
    content = f'{header}\r\na,"Uno, dos","1,000.00",,A,\r\n\r\nb,Tres,5.00,,B,'

    assert write({2: D("1200.00"), 4: D("6.00")}, content) == (
        f'{header}\r\na,"Uno, dos",1200.00,,A,\r\nb,Tres,6.00,,B,'
    )


def test_what_was_not_replaced_reads_the_same(tmp_path, write):
    updated = tmp_path / "updated.csv"
    updated.write_bytes(write({2: D("4100.00"), 3: D("1.00")}).encode("cp1252"))
    pipe, small, large = TiendanubeExportReader().read(updated).items

    assert (pipe.price, pipe.promotional_price, pipe.sku) == (D("4100.00"), D("2900.00"), "00123")
    assert (small.price, large.price, large.name) == (D("1.00"), D("15000.00"), "Remera")


def test_a_row_that_is_not_in_the_file_is_refused(write):
    with pytest.raises(SpreadsheetError, match="row 9"):
        write({9: D("1.00")})


@pytest.mark.parametrize("price", ["0", "-1.00", "1.005"])
def test_a_price_the_store_would_not_read_as_written_is_refused(write, price):
    with pytest.raises(SpreadsheetError, match="price"):
        write({2: D(price)})


def test_more_rows_than_one_import_takes_are_refused(write):
    assert write({3: D("1.00")}, max_import_rows=2)
    with pytest.raises(TooManyRowsError, match="3 rows"):
        write({2: D("1.00"), 3: D("1.00")}, max_import_rows=2)
