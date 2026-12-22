import io
import zipfile
from decimal import Decimal

import openpyxl
import pytest

from pricor.domain.roles import ColumnRole
from pricor.shared.ports.spreadsheet import Sheet
from tools.benchmark.pipeline import STAGES, UnsupportedListError, choose_roles, files_digest, measure, rows_digest


def _zip(**parts: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, text in parts.items():
            archive.writestr(name.replace("__", "/").replace("_xml", ".xml"), text)
    return out.getvalue()


def test_roles_follow_the_best_header_name():
    roles = choose_roles({0: "CÓDIGO", 1: "Descripción", 2: "PRECIO VENTA", 3: "Precio", 4: "Precio Lista"})
    assert roles == {
        0: ColumnRole.CODE, 1: ColumnRole.DESCRIPTION, 2: ColumnRole.IGNORE,
        3: ColumnRole.IGNORE, 4: ColumnRole.COST_PRICE,
    }


def test_a_list_without_a_required_column_is_unsupported():
    with pytest.raises(UnsupportedListError, match="cost_price"):
        choose_roles({0: "Codigo", 1: "Descripcion"})


def test_rows_digest_tells_types_apart():
    digests = {rows_digest(Sheet("S", ((value,),))) for value in (1, "1", Decimal("1"), Decimal("1.0"), None)}
    assert len(digests) == 5


def test_files_digest_ignores_only_the_workbook_timestamps():
    first = _zip(docProps__core_xml="monday", a_xml="same")
    assert files_digest(first) == files_digest(_zip(docProps__core_xml="tuesday", a_xml="same"))
    assert files_digest(first) != files_digest(_zip(docProps__core_xml="monday", a_xml="other"))


def test_measure_runs_the_whole_pipeline(tmp_path):
    book = openpyxl.Workbook()
    for row in [("Codigo", "Descripcion", "Precio"), *((f"A{n}", f"Tornillo {n}", 10.5 + n) for n in range(30))]:
        book.active.append(row)
    path = tmp_path / "list.xlsx"
    book.save(path)
    run, total = measure(path, runs=1)
    assert run.rows == 31
    assert set(run.seconds) == set(STAGES)
    assert total > 0
