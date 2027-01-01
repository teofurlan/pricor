"""Times the deterministic import pipeline (no model stage) over real supplier lists.

    uv run python -m tools.benchmark.pipeline --raw data/raw --runs 5

Each list goes through the production reader, use case, SQLite store and exporters with fixed
roles and answers. Times are medians after one warm-up run. The fingerprints cover the rows read
and the exported files, so two versions can be compared for speed *and* for identical output.
"""

import argparse
import hashlib
import io
import statistics
import tempfile
import time
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pricor.domain.parsing import normalize_header
from pricor.domain.roles import ColumnRole
from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.export.application.export_import import ExportImport
from pricor.importing.adapters.heuristic_classifier import HeuristicColumnClassifier
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.application.import_first_time import ClassifierStage, ImportFirstTime
from pricor.shared.ports.import_session import ImportSession
from pricor.shared.ports.spreadsheet import Sheet, SpreadsheetError

STAGES = ("read", "profile", "answers", "preview", "approve", "csv", "xlsx")
# Normalized headers per role, best first. Every other column is ignored.
_ROLE_HEADERS = {
    ColumnRole.CODE: ("codigo", "codart", "codigo id"),
    ColumnRole.DESCRIPTION: ("descripcion", "descrip", "nombre"),
    ColumnRole.COST_PRICE: ("precio lista", "precio", "precios", "precio 1", "precio de venta", "precio sugerido"),
}
_ANSWERS = {
    "number_format": "decimal_point",
    "price_includes_vat": "yes",
    "vat_rate": "constant:21",
    "price_is_per_pack": "no",
    "currency": "ARS",
    "fx_conversion": "keep",
}
_T = TypeVar("_T")


class UnsupportedListError(Exception):
    """The fixed roles do not fit this list, so it cannot be timed end to end."""


@dataclass(frozen=True)
class Run:
    rows: int
    seconds: dict[str, float]
    rows_digest: str
    files_digest: str


def choose_roles(headers: dict[int, str]) -> dict[int, ColumnRole]:
    """One column per required role, picked by header name; the rest are ignored."""
    names = {normalize_header(header): index for index, header in reversed(headers.items())}
    roles = dict.fromkeys(headers, ColumnRole.IGNORE)
    for role, candidates in _ROLE_HEADERS.items():
        index = next((names[name] for name in candidates if name in names), None)
        if index is None:
            raise UnsupportedListError(f"no {role.value} column")
        roles[index] = role
    return roles


def find_header(session: ImportSession) -> int:
    """The first header candidate that names every required column."""
    for candidate in session.header_candidates:
        try:
            choose_roles(dict(enumerate(candidate.cells)))
        except UnsupportedListError:
            continue
        return candidate.row_index
    raise UnsupportedListError("no header row with the required columns")


def rows_digest(sheet: Sheet) -> str:
    """Fingerprint of every cell with its type: `1`, `"1"` and `Decimal("1.0")` all differ."""
    digest = hashlib.sha256()
    for row in sheet.rows:
        digest.update(repr(row).encode())
    return digest.hexdigest()[:12]


def files_digest(*files: bytes) -> str:
    """Fingerprint of the exported files; a workbook counts by its parts, without timestamps."""
    digest = hashlib.sha256()
    for content in files:
        if not content.startswith(b"PK"):
            digest.update(content)
            continue
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for name in sorted(archive.namelist()):
                if name != "docProps/core.xml":
                    # openpyxl writes `\n` as `\r\n` on Windows only; XML readers see the same text.
                    digest.update(name.encode() + archive.read(name).replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


class _TimedReader(FileSpreadsheetReader):
    """The production reader, remembering how long the last read took."""

    seconds = 0.0
    sheet: Sheet | None = None

    def read_sheet(self, path: Path, sheet: str | None = None, *, skip_price_list_check: bool = False) -> Sheet:
        started = time.perf_counter()
        self.sheet = super().read_sheet(path, sheet, skip_price_list_check=skip_price_list_check)
        self.seconds = time.perf_counter() - started
        return self.sheet


def _answer_all(imports: ImportFirstTime, session: ImportSession) -> None:
    session = imports.set_roles(
        session.id, choose_roles({column.index: column.header for column in session.columns})
    )
    while pending := [question.id.value for question in session.questions if question.id not in session.answers]:
        if pending[0] not in _ANSWERS:
            raise UnsupportedListError(f"no fixed answer for {pending[0]}")
        session = imports.answer(session.id, pending[0], _ANSWERS[pending[0]], confirmed=True)


def run_once(path: Path, directory: Path) -> Run:
    seconds: dict[str, float] = {}

    def timed(stage: str, action: Callable[[], _T]) -> _T:
        started = time.perf_counter()
        result = action()
        seconds[stage] = time.perf_counter() - started
        return result

    database = SqliteDatabase(directory / "bench.db")
    try:
        reader = _TimedReader()
        imports = ImportFirstTime(
            reader, database.sessions, [ClassifierStage("heuristics", HeuristicColumnClassifier())],
            approvals=database,
        )

        def start() -> ImportSession:
            session = imports.start(path, "Benchmark", skip_price_list_check=True)
            if session.header_confirmed:
                return session
            return imports.choose_header(session.id, find_header(session))

        session = timed("profile", start)
        seconds["read"] = reader.seconds
        seconds["profile"] -= reader.seconds
        timed("answers", lambda: _answer_all(imports, session))
        timed("preview", lambda: imports.preview(session.id))
        timed("approve", lambda: imports.approve(session.id))
        exports = ExportImport(imports.get, [CsvExporter(), XlsxExporter()])
        csv = timed("csv", lambda: exports.products(session.id, "csv")).content
        xlsx = timed("xlsx", lambda: exports.products(session.id, "xlsx")).content
        assert reader.sheet is not None
        return Run(len(reader.sheet.rows), seconds, rows_digest(reader.sheet), files_digest(csv, xlsx))
    finally:
        database.close()


def measure(path: Path, runs: int) -> tuple[Run, float]:
    """Per-stage medians of `runs` runs after one warm-up, and the median of the full runs."""
    results = []
    for _ in range(runs + 1):
        with tempfile.TemporaryDirectory(prefix="pricor-bench-") as directory:
            results.append(run_once(path, Path(directory)))
    first, timed = results[0], results[1:]
    if any((r.rows_digest, r.files_digest) != (first.rows_digest, first.files_digest) for r in timed):
        raise RuntimeError(f"{path.name}: the output changes between runs")
    medians = {stage: statistics.median(r.seconds[stage] for r in timed) for stage in STAGES}
    total = statistics.median(sum(r.seconds.values()) for r in timed)
    return Run(first.rows, medians, first.rows_digest, first.files_digest), total


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--only", default="", help="time only the files whose path contains this text")
    options = parser.parse_args(argv)
    if options.runs < 1:
        parser.error("--runs must be at least 1")
    print("| File | Rows | " + " | ".join(STAGES) + " | Total (s) | Rows read | Files |")
    print("|---" * (len(STAGES) + 5) + "|")
    for path in sorted(options.raw.glob("*/*/*.xls*")):
        if options.only not in path.as_posix() or "simulated" in path.parent.name:
            continue
        try:
            run, total = measure(path, options.runs)
        except (UnsupportedListError, SpreadsheetError) as error:
            print(f"| {path.name} | skipped: {error} |")
            continue
        stages = " | ".join(f"{run.seconds[stage]:.2f}" for stage in STAGES)
        print(
            f"| {path.name} | {run.rows} | {stages} | {total:.2f} | {run.rows_digest} | {run.files_digest} |",
            flush=True,
        )


if __name__ == "__main__":
    main()
