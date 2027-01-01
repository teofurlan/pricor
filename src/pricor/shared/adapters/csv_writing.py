"""Helpers that write a header + rows table as CSV bytes, shared by the import export and the price report export."""

import csv
import io
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

_BOM = b"\xef\xbb\xbf"
_CRLF = "\r\n"
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
# A spreadsheet program with a `;` list separator (es-AR) reads `3387.84` as text and `1.250` as 1250.
_DECIMAL_MARKS = {";": ","}


def decimal_text(value: Decimal | None) -> str:
    """Plain positional notation with the value's own digits (`855.00`, never `8.55E+2`)."""
    return "" if value is None else format(value, "f")


def is_plain_number(text: str) -> bool:
    try:
        return Decimal(text).is_finite()
    except InvalidOperation:
        return False


def neutralize(text: str) -> str:
    """Stop a spreadsheet program from running untrusted text as a formula (CSV injection).

    Text that begins with a formula character gets a leading apostrophe, except a
    plain number such as `-123`, which is not a formula and must stay intact.
    """
    if text.startswith(_FORMULA_STARTS) and not is_plain_number(text):
        return "'" + text
    return text


def csv_cell(value: object, decimal_mark: str = ".") -> str:
    """One CSV field: empty for `None`, formula-safe text, decimals in positional notation.

    `decimal_mark` applies to `Decimal` values only: text that looks like a number stays as written.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return neutralize(value)
    if isinstance(value, int):
        return str(value)
    return decimal_text(value).replace(".", decimal_mark)


def csv_bytes(header: Iterable[str], rows: Iterable[list[object]], delimiter: str = ",") -> bytes:
    """UTF-8 with a byte-order mark (so Excel detects it), CRLF line ends, RFC 4180 quoting.

    Decimals are written with the mark that goes with `delimiter`: a comma with `;`, else a point.
    """
    decimal_mark = _DECIMAL_MARKS.get(delimiter, ".")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=delimiter, lineterminator=_CRLF)
    writer.writerow(csv_cell(name) for name in header)
    for row in rows:
        writer.writerow(csv_cell(value, decimal_mark) for value in row)
    return _BOM + buffer.getvalue().encode("utf-8")
