"""`ExportImport`: renders an approved import as files.

Only an approved session can be exported: the files are built from the frozen
`approved_result` and the products layout in force at approval, so they always
match what the user approved. `preview` shows the start of the products file
earlier, from the session as signing it now would freeze it.
"""

import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import TypeVar, cast

from pricor.shared.application.errors import InvalidInputError, InvalidOperationError
from pricor.domain.cells import display
from pricor.shared.ports.exporter import (
    CSV_DELIMITERS,
    DEFAULT_DELIMITER,
    Exporter,
    ImportExport,
    ProductsPreview,
    ProductsPreviewer,
    RejectedEntry,
)
from pricor.shared.ports.import_session import ImportSession
from pricor.shared.ports.output_format import OutputFormat, OutputFormatExporter, OutputFormatStore
from pricor.shared.ports.price_history import ImportedRecord

_SLUG_CHARS = re.compile(r"[^a-z0-9]+")
_SLUG_MAX = 40
_ID_CHARS = 8
MAX_COMBINED = 50
MAX_PREVIEW_ROWS = 50


def _signature(layout: OutputFormat | None) -> tuple[tuple[str, str | None, str | None], ...] | None:
    if layout is None:
        return None
    return tuple((column.name, column.source, column.kind) for column in layout.columns)


def _shared_title(layouts: Sequence[OutputFormat | None]) -> OutputFormat | None:
    """The first layout, keeping its template title only when every layout has that same title.

    Each import froze the layout in force at its approval, so a template uploaded again in between
    can bring another title (another date, another store line). One title above rows from several
    imports must hold for all of them, and must not depend on the order the imports are given in.
    """
    first = layouts[0]
    style = first.template_style if first is not None else None
    if style is None or style.title is None:
        return first
    titles = (layout.template_style.title if layout and layout.template_style else None for layout in layouts)
    if all(title == style.title for title in titles):
        return first
    return replace(first, template_style=replace(style, title=None))


@dataclass(frozen=True)
class ExportedFile:
    filename: str
    media_type: str
    content: bytes


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return _SLUG_CHARS.sub("-", ascii_text.lower()).strip("-")[:_SLUG_MAX].strip("-") or "supplier"


_E = TypeVar("_E")


def with_delimiter(exporter: _E, delimiter: str) -> _E:
    """`exporter` writing the named CSV delimiter; formats without one (XLSX) ignore it."""
    if delimiter not in CSV_DELIMITERS:
        raise InvalidInputError(f"unknown delimiter {delimiter!r}; use one of: {', '.join(CSV_DELIMITERS)}")
    if delimiter == DEFAULT_DELIMITER or not hasattr(exporter, "with_delimiter"):
        return exporter
    return cast(_E, exporter.with_delimiter(CSV_DELIMITERS[delimiter]))  # type: ignore[attr-defined]


def _text(cell: object) -> str:
    return "" if cell is None else display(cell)


class ExportImport:
    def __init__(
        self, get_session: Callable[[str], ImportSession], exporters: Sequence[Exporter],
        output_format: OutputFormatStore | None = None,
        *,
        as_approved: Callable[[str], ImportSession] | None = None,
        previewer: ProductsPreviewer | None = None,
    ):
        self._get_session = get_session
        self._exporters = {exporter.format: exporter for exporter in exporters}
        self._output_format = output_format
        self._as_approved = as_approved
        self._previewer = previewer

    def _layout(self, session: ImportSession) -> OutputFormat | None:
        """The confirmed products layout of an approved session, `None` for the standard columns."""
        if session.output_format_frozen:
            output_format = session.approved_output_format
        else:  # approved before layouts were frozen: the store-wide layout, as before
            output_format = self._output_format.get() if self._output_format else None
        return output_format if output_format is not None and output_format.state == "confirmed" else None

    def products(self, session_id: str, format: str, delimiter: str = DEFAULT_DELIMITER) -> ExportedFile:
        exporter, session = self._resolve(session_id, format, delimiter)
        output_format = self._layout(session)
        view = self._view(session)
        if output_format is not None:
            content = cast(OutputFormatExporter, exporter).export_formatted(view, output_format)
        else:
            content = exporter.export(view)
        return self._file(session, exporter, "products", content)

    def preview(self, session_id: str, limit: int = 10) -> ProductsPreview:
        """The first rows of the products file, before or after approval."""
        if not 1 <= limit <= MAX_PREVIEW_ROWS:
            raise InvalidInputError(f"limit must be between 1 and {MAX_PREVIEW_ROWS}")
        if self._as_approved is None or self._previewer is None:
            raise InvalidOperationError("the file preview is not configured")
        session = self._as_approved(session_id)
        return self._previewer.preview(self._view(session), self._layout(session), limit)

    def combined(
        self, session_ids: Sequence[str], format: str, kind: str = "products",
        delimiter: str = DEFAULT_DELIMITER,
    ) -> ExportedFile:
        """One file with the rows of several approved imports, in the order given."""
        if kind not in ("products", "rejected"):
            raise InvalidInputError(f"unknown kind {kind!r}; use products or rejected")
        if not 1 <= len(session_ids) <= MAX_COMBINED:
            raise InvalidInputError(f"combine between 1 and {MAX_COMBINED} imports")
        if len(set(session_ids)) != len(session_ids):
            raise InvalidInputError("each import can be combined only once")
        resolved = [self._resolve(session_id, format, delimiter) for session_id in session_ids]
        exporter = cast(OutputFormatExporter, resolved[0][0])
        sessions = [session for _, session in resolved]
        layouts = [self._layout(session) for session in sessions]
        views = [
            replace(self._view(session), pricing=layout.pricing if layout else None)
            for session, layout in zip(sessions, layouts, strict=True)
        ]
        if kind == "rejected":
            content = exporter.export_rejected_combined(views)
        else:
            if any(_signature(layout) != _signature(layouts[0]) for layout in layouts):
                raise InvalidOperationError(
                    "these files were approved with different output formats; "
                    "export them separately or approve them again with the same format"
                )
            content = exporter.export_combined(views, _shared_title(layouts))
        name = f"pricor-combined-{len(sessions)}-files-{kind}{resolved[0][0].extension}"
        return ExportedFile(name, resolved[0][0].media_type, content)

    def rejected(self, session_id: str, format: str, delimiter: str = DEFAULT_DELIMITER) -> ExportedFile:
        exporter, session = self._resolve(session_id, format, delimiter)
        content = exporter.export_rejected(self._view(session))
        return self._file(session, exporter, "rejected", content)

    # -- internals ---------------------------------------------------------------

    def _resolve(
        self, session_id: str, format: str, delimiter: str = DEFAULT_DELIMITER
    ) -> tuple[Exporter, ImportSession]:
        exporter = self._exporters.get(format)
        if exporter is None:
            raise InvalidInputError(f"unknown format {format!r}; use one of: {', '.join(sorted(self._exporters))}")
        exporter = with_delimiter(exporter, delimiter)
        session = self._get_session(session_id)
        if not session.approved or session.approved_result is None:
            raise InvalidOperationError(
                f"the session is {session.status.value}; approve it before exporting"
            )
        return exporter, session

    @staticmethod
    def _file(session: ImportSession, exporter: Exporter, kind: str, content: bytes) -> ExportedFile:
        name = f"pricor-{slug(session.supplier_name)}-{session.id[:_ID_CHARS]}-{kind}{exporter.extension}"
        return ExportedFile(name, exporter.media_type, content)

    @staticmethod
    def _view(session: ImportSession) -> ImportExport:
        result = session.approved_result
        return ImportExport(
            session.supplier_name,
            tuple(
                ImportedRecord(item.row_number, item.record)
                for item in sorted(result.accepted, key=lambda row: row.row_number)
            ),
            tuple(
                RejectedEntry(item.row_number, tuple(_text(c) for c in item.cells), item.reasons)
                for item in sorted(result.rejected, key=lambda row: row.row_number)
            ),
            tuple(column.plan_header for column in session.profile.columns),
            language=session.language,
            standard_columns=session.approved_standard_columns,
        )
