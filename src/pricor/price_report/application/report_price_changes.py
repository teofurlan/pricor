"""`ReportPriceChanges`: what changed between an import and the previous approved one.

The comparison is always against the supplier's previous *approved* import (the price
history only holds approved ones), never against another supplier's or a later one.
A session in `ready_for_preview` can also be compared before approval against the
supplier's latest approved import.
"""

import inspect
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from pricor.shared.application.errors import (
    InvalidInputError,
    InvalidOperationError,
    NoPreviousImportError,
)
from pricor.export.application.export_import import ExportedFile, slug, with_delimiter
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.domain.engine import ImportResult, execute_numbered_rows
from pricor.domain.price_report import DEFAULT_ANOMALY_THRESHOLD, PriceReport, compare_price_lists
from pricor.domain.profile import RowClass, section_categories
from pricor.shared.ports.exporter import DEFAULT_DELIMITER
from pricor.shared.ports.import_session import ImportSession, SessionStatus
from pricor.shared.ports.price_history import ImportSummary, PriceHistory
from pricor.price_report.ports.report_exporter import ReportExporter

_ID_CHARS = 8


@dataclass(frozen=True)
class ImportComparison:
    current: ImportSummary
    previous: ImportSummary
    report: PriceReport


def parse_threshold(text: str | None) -> Decimal:
    """A threshold as the ratio the user typed (`0.30` is 30%); `None` is the default."""
    if text is None:
        return DEFAULT_ANOMALY_THRESHOLD
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite() or value < 0:
        raise InvalidInputError(
            f"threshold must be a ratio of zero or more such as 0.30 for 30%, got {text!r}"
        )
    return value


class ReportPriceChanges:
    def __init__(
        self,
        get_session: Callable[[str], ImportSession],
        history: PriceHistory,
        exporter: ReportExporter | Sequence[ReportExporter] | None = None,
        clock: Callable[[], datetime] | None = None,
    ):
        self._get_session = get_session
        self._history = history
        if exporter is None:
            exporters: Sequence[ReportExporter] = ()
        elif isinstance(exporter, Sequence):
            exporters = exporter
        else:
            exporters = (exporter,)
        self._exporters = {item.format: item for item in exporters}
        self._clock = clock or (lambda: datetime.now(UTC))

    def compare(
        self, session_id: str, threshold: Decimal = DEFAULT_ANOMALY_THRESHOLD
    ) -> ImportComparison:
        session = self._get_session(session_id)
        return self.compare_session(session, threshold)

    def compare_session(
        self,
        session: ImportSession,
        threshold: Decimal = DEFAULT_ANOMALY_THRESHOLD,
        *,
        result: ImportResult | None = None,
    ) -> ImportComparison:
        if session.approved:
            imports = self._history.imports_for(session.supplier_name)
            position = next(
                (index for index, item in enumerate(imports) if item.import_id == session.id), None
            )
            if position is None:
                raise InvalidOperationError("this import is not in the price history")
            if position == 0:
                raise NoPreviousImportError(
                    f"{session.supplier_name} has no earlier approved import to compare with"
                )
            previous, current = imports[position - 1], imports[position]
            report = compare_price_lists(
                [item.record for item in self._history.records_of(previous.import_id)],
                [item.record for item in self._history.records_of(current.import_id)],
                threshold,
            )
            return ImportComparison(current, previous, report)

        if session.status is not SessionStatus.READY_FOR_PREVIEW or session.plan is None:
            raise InvalidOperationError(
                f"the session is {session.status.value}; finish setup before asking what changed"
            )

        imports = self._history.imports_for(session.supplier_name)
        position = next(
            (index for index, item in enumerate(imports) if item.import_id == session.id), None
        )
        if position is not None:
            if position == 0:
                raise NoPreviousImportError(
                    f"{session.supplier_name} has no earlier approved import to compare with"
                )
            previous = imports[position - 1]
        else:
            if not imports:
                raise NoPreviousImportError(
                    f"{session.supplier_name} has no earlier approved import to compare with"
                )
            previous = imports[-1]
        effective_result = result if result is not None else _session_result(session)
        current = ImportSummary(
            import_id=session.id,
            supplier_key=previous.supplier_key,
            supplier_name=session.supplier_name,
            imported_at=self._clock(),
            record_count=len(effective_result.accepted),
        )
        report = compare_price_lists(
            [item.record for item in self._history.records_of(previous.import_id)],
            [item.record for item in effective_result.accepted],
            threshold,
        )
        return ImportComparison(current, previous, report)

    @property
    def formats(self) -> tuple[str, ...]:
        """The file formats `export` can produce, in the order they were given."""
        return tuple(self._exporters)

    def export(
        self,
        session_id: str,
        threshold: Decimal = DEFAULT_ANOMALY_THRESHOLD,
        format: str = "csv",
        delimiter: str = DEFAULT_DELIMITER,
    ) -> ExportedFile:
        if not self._exporters:
            raise InvalidOperationError("no report exporter is available")
        exporter = self._exporters.get(format)
        if exporter is None:
            raise InvalidInputError(
                f"unknown format {format!r}; use: {', '.join(self._exporters)}"
            )
        exporter = with_delimiter(exporter, delimiter)
        session = self._get_session(session_id)
        comparison = self.compare(session_id, threshold)
        name = (
            f"pricor-{slug(comparison.current.supplier_name)}-"
            f"{session_id[:_ID_CHARS]}-price-changes{exporter.extension}"
        )
        if "language" in inspect.signature(exporter.export).parameters:
            content = exporter.export(comparison.report, language=session.language)  # type: ignore[call-arg]
        else:
            content = exporter.export(comparison.report)
        return ExportedFile(name, exporter.media_type, content)


def _session_result(session: ImportSession) -> ImportResult:
    """Accepted/rejected rows of a ready-for-preview session, matching `approve()`."""
    if session.result is not None:
        return session.result
    profile = session.profile
    headers = [column.plan_header for column in profile.columns]
    data = [
        (index + 1, ImportFirstTime._effective_row(session, index + 1))
        for index in profile.indexes_of(RowClass.DATA)
        if (index + 1) not in session.ignored_rows
    ]
    categories = section_categories(session.rows, profile)
    return execute_numbered_rows(
        session.plan, headers, data, session.fx_snapshot, categories=categories
    )
