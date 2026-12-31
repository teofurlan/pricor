"""Read a template, propose its sources and activate only explicit confirmation."""

from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from pricor.shared.application.errors import InvalidInputError
from pricor.domain.cells import CellKind, classify_cell, display, is_blank
from pricor.shared.ports.model_errors import ModelError
from pricor.shared.ports.output_format import (
    OutputColumn,
    OutputFormat,
    OutputFormatNotFoundError,
    OutputFormatProposer,
    OutputFormatStore,
    OutputProposal,
    Pricing,
    TemplateColumn,
    SELLING_PRICE_SOURCES,
    default_kind,
    parse_decimal_text,
    validate_kind,
    validate_pricing,
    validate_source,
)
from pricor.shared.ports.spreadsheet import SpreadsheetError, SpreadsheetReader, UnsupportedFormatError
from pricor.shared.ports.template_style import (
    FILE_STYLE_STANDARD,
    FILE_STYLE_TEMPLATE,
    FILE_STYLES,
    MAX_TITLE_ROWS,
    TemplateStyle,
    TemplateStyleReader,
)

_STYLE_SUFFIXES = frozenset({".xlsx", ".xlsm"})

BARCODE_SOURCE = "field:barcode"
MAX_COLUMNS = 200
MAX_NAME_LENGTH = 100
NEEDS_MARKUP = "the selling price needs a markup: set it before using that source"


def _checked(column: TemplateColumn, proposal: OutputProposal) -> OutputProposal:
    """A model's barcode proposal stands only when every sample looks like an EAN/GTIN."""
    if proposal.source != BARCODE_SOURCE:
        return proposal
    samples = [sample for sample in column.samples if not is_blank(sample)]
    if all(classify_cell(sample).barcode_like for sample in samples):
        return proposal
    return OutputProposal("empty", proposal.proposed_by, 0.0)


def _header_index(rows: Sequence[Sequence[object]]) -> int | None:
    """The template's header row: the first non-empty row, past one-cell title rows above it.

    Rows with a single filled cell (a store name, "Lista de precios") are a title when the next
    row with two or more filled cells reads as column labels and is close enough to fit in a
    title block. Labels are plain text, and some column filled in both it and the next non-empty
    row holds a different kind of cell, as data under a header does. Otherwise the first non-empty row is the
    header, as in a single-column template or a header with blank labels above its data.
    """
    first = next((i for i, row in enumerate(rows) if any(not is_blank(c) for c in row)), None)
    if first is None:
        return None
    for index in range(first, min(len(rows), MAX_TITLE_ROWS + 1)):
        shape = _shape(rows[index])
        if sum(kind is not None for kind in shape) < 2:
            continue
        if index == first:
            return index
        below = next((row for row in rows[index + 1:] if any(not is_blank(c) for c in row)), None)
        labels = all(kind in (None, CellKind.TEXT) for kind in shape)
        return index if labels and below is not None and _differs(shape, _shape(below)) else first
    return first


def _shape(row: Sequence[object]) -> tuple[CellKind | None, ...]:
    """The kind of each cell in the row (None when blank)."""
    return tuple(None if is_blank(cell) else classify_cell(display(cell)).kind for cell in row)


def _differs(upper: Sequence[CellKind | None], lower: Sequence[CellKind | None]) -> bool:
    """True when a column filled in both rows holds a different kind of cell in each.

    A blank cell says nothing about its column, so it never counts as a difference.
    """
    return any(a is not None and b is not None and a != b for a, b in zip(upper, lower))


class ManageOutputFormat:
    def __init__(
        self,
        reader: SpreadsheetReader,
        store: OutputFormatStore,
        fallback: OutputFormatProposer,
        proposer: OutputFormatProposer | None = None,
        pdf_reader: SpreadsheetReader | None = None,
        style_reader: TemplateStyleReader | None = None,
    ):
        self._style_reader = style_reader
        self._reader = reader
        self._pdf_reader = pdf_reader
        self.store = store
        self._fallback = fallback
        self._proposer = proposer

    def get(self) -> OutputFormat:
        result = self.store.get()
        if result is None:
            raise OutputFormatNotFoundError("no output format has been uploaded")
        return result

    def upload(self, path: Path, sheet: str | None = None, *, name: str | None = None) -> OutputFormat:
        if path.suffix.lower() == ".pdf":
            if self._pdf_reader is None:
                raise UnsupportedFormatError("PDF templates are not supported here")
            rows = self._pdf_reader.read_sheet(path, None).rows
            read_sheet = None
        else:
            read = self._reader.read_sheet(path, sheet)
            rows = read.rows
            read_sheet = read.name
        header_index = _header_index(rows)
        if header_index is None:
            raise SpreadsheetError("the template has no non-empty row")
        samples = rows[header_index + 1:header_index + 6]
        # Spreadsheet readers may omit trailing blank header cells even when the
        # sample rows populate those columns. Keep that width, but only from the
        # header and its samples: a stray cell further down is not a column.
        width = max(len(row) for row in (rows[header_index], *samples))
        header = (*rows[header_index], *([None] * (width - len(rows[header_index]))))
        columns = tuple(
            TemplateColumn(
                index,
                f"Column {index + 1}" if is_blank(cell) else display(cell),
                tuple(display(row[index]) if index < len(row) and row[index] is not None else "" for row in samples),
            )
            for index, cell in enumerate(header)
        )
        proposals = self._propose(columns)
        # The selling price is opt-in: whatever a proposer says, only the user maps to it.
        proposals = tuple(
            OutputProposal("empty", p.proposed_by, 0.0) if p.source in SELLING_PRICE_SOURCES else p
            for p in proposals
        )
        style = self._capture_style(path, read_sheet, header_index, len(columns))
        stored = self.store.get()
        # A new template replaces the captured style; the option survives only when the new one has a style.
        file_style = stored.file_style if stored and style is not None else FILE_STYLE_STANDARD
        result = OutputFormat(
            name if name is not None else path.name,
            "proposed",
            tuple(OutputColumn(c.index, c.name, c.samples, p, kind=default_kind(p.source), template_index=c.index) for c, p in zip(columns, proposals, strict=True)),
            stored.pricing if stored else Pricing(),
            file_style,
            style,
        )
        self.store.save(result)
        return result

    def _propose(self, columns: tuple[TemplateColumn, ...]) -> tuple[OutputProposal, ...]:
        """Heuristic alias matches win; the model only fills the columns they leave empty."""
        heuristic = self._fallback.propose(columns)
        if self._proposer is None:
            return heuristic
        try:
            model = self._proposer.propose(columns)
        except ModelError:
            return heuristic
        return tuple(
            known if known.source != "empty" else _checked(column, guess)
            for column, known, guess in zip(columns, heuristic, model, strict=True)
        )

    def _capture_style(self, path: Path, sheet: str | None, header_index: int, width: int) -> TemplateStyle | None:
        """The template's look for XLSX/XLSM files; any failure just means no captured style."""
        if self._style_reader is None or sheet is None or path.suffix.lower() not in _STYLE_SUFFIXES:
            return None
        try:
            return self._style_reader.read(path, sheet, header_index + 1, width)
        except Exception:  # noqa: BLE001 - style is optional, the upload must not fail because of it
            return None

    def confirm(self, sources: Sequence[str]) -> OutputFormat:
        proposed = self.get()
        if len(sources) != len(proposed.columns):
            raise InvalidInputError("provide exactly one source for every template column")
        try:
            validated = tuple(validate_source(source) for source in sources)
        except ValueError as error:
            raise InvalidInputError(str(error)) from error
        if proposed.pricing.markup_percent is None and any(source in SELLING_PRICE_SOURCES for source in validated):
            raise InvalidInputError(NEEDS_MARKUP)
        confirmed = replace(
            proposed,
            state="confirmed",
            columns=tuple(
                replace(column, source=source, kind=default_kind(source))
                for column, source in zip(proposed.columns, validated, strict=True)
            ),
        )
        self.store.save(confirmed)
        return confirmed

    def define(self, columns: Sequence[tuple]) -> OutputFormat:
        """Save the user's own column list, confirmed: exactly these columns, in this order.

        Each column is `(name, source, template_index[, kind])`. A template index links the
        column to a column of the stored template, keeping its samples and proposal. A
        missing kind defaults to the one the source suggests.
        """
        if not 1 <= len(columns) <= MAX_COLUMNS:
            raise InvalidInputError(f"provide at least one column and at most {MAX_COLUMNS}")
        stored = self.store.get()
        template = {column.index: column for column in stored.columns} if stored else {}
        seen: set[str] = set()
        result: list[OutputColumn] = []
        for position, (raw_name, source, template_index, *rest) in enumerate(columns):
            name = raw_name.strip() if isinstance(raw_name, str) else ""
            if not 1 <= len(name) <= MAX_NAME_LENGTH:
                raise InvalidInputError(f"every column needs a name of 1 to {MAX_NAME_LENGTH} characters")
            if name.casefold() in seen:
                raise InvalidInputError(f"column names must be unique; {name!r} is repeated")
            seen.add(name.casefold())
            if source in SELLING_PRICE_SOURCES and (stored is None or stored.pricing.markup_percent is None):
                raise InvalidInputError(f"column {name!r}: {NEEDS_MARKUP}")
            try:
                validated = validate_source(source)
            except ValueError as error:
                raise InvalidInputError(str(error)) from error
            raw_kind = rest[0] if rest else None
            try:
                kind = default_kind(validated) if raw_kind is None else validate_kind(raw_kind)
            except ValueError as error:
                raise InvalidInputError(str(error)) from error
            if (
                kind in ("number", "price")
                and validated.startswith("constant:")
                and parse_decimal_text(validated.removeprefix("constant:")) is None
            ):
                raise InvalidInputError(f"column {name!r}: a {kind} constant must be a number such as 12,50")
            if template_index is None:
                result.append(OutputColumn(position, name, (), OutputProposal(validated, "user", 1.0), validated, kind))
                continue
            linked = template.get(template_index)
            if linked is None:
                raise InvalidInputError(f"there is no template column {template_index}")
            origin = linked.template_index if linked.template_index is not None else template_index
            result.append(OutputColumn(position, name, linked.samples, linked.proposal, validated, kind, origin))
        linked_template = any(column[2] is not None for column in columns)
        defined = OutputFormat(
            stored.name if stored and linked_template else "", "confirmed", tuple(result),
            stored.pricing if stored else Pricing(),
            stored.file_style if stored and linked_template else FILE_STYLE_STANDARD,
            stored.template_style if stored and linked_template else None,
        )
        self.store.save(defined)
        return defined

    def set_pricing(
        self, markup_percent: Decimal | None, round_up_to: int | None, vat_percent: Decimal | None = None
    ) -> OutputFormat:
        """Set or clear the store-wide selling-price setting; `None` markup clears all of it."""
        stored = self.get()
        try:
            pricing = validate_pricing(markup_percent, round_up_to, vat_percent)
        except ValueError as error:
            raise InvalidInputError(str(error)) from error
        if pricing.markup_percent is None:
            if round_up_to is not None:
                raise InvalidInputError("round_up_to needs a markup_percent")
            if vat_percent is not None:
                raise InvalidInputError("vat_percent needs a markup_percent")
            if stored.uses_selling_price():
                raise InvalidInputError("a column uses the selling price: remove it before clearing the markup")
        updated = replace(stored, pricing=pricing)
        self.store.save(updated)
        return updated

    def set_file_style(self, file_style: str) -> OutputFormat:
        """Choose Pricor's standard look or the captured template look for XLSX exports."""
        stored = self.get()
        if not isinstance(file_style, str) or file_style not in FILE_STYLES:
            raise InvalidInputError(f"file_style must be one of: {', '.join(FILE_STYLES)}")
        if file_style == FILE_STYLE_TEMPLATE and not stored.template_style_available():
            raise InvalidInputError(
                "the template style needs an XLSX template with a captured style and a confirmed column from it"
            )
        updated = replace(stored, file_style=file_style)
        self.store.save(updated)
        return updated

    def delete(self) -> None:
        self.store.delete()
