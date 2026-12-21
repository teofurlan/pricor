"""Spanish wording for the rejection reasons written to the rejected-rows exports.

This mirrors `localizeReason` in `web/src/shared/i18n/serverText.ts`; the shared fixture
`tests/fixtures/rejection_reasons_es.json` is read by both test suites and keeps them in step.
Reasons come from `Engine._reject` (`domain/engine.py`) and `CellError` (`domain/parsing.py`).
"""

import re
from collections.abc import Callable, Iterable

_ROLE_LABELS = {
    "the product code": "el código de producto",
    "supplier_code": "el código de producto",
    "code": "el código de producto",
    "the description": "la descripción",
    "description": "la descripción",
    "the cost price": "el precio de costo",
    "cost_price": "el precio de costo",
    "the unit price": "el precio unitario",
    "unit_price": "el precio unitario",
    "the barcode": "el código de barras",
    "barcode": "el código de barras",
    "the retail price": "el precio de venta sugerido",
    "retail_price": "el precio de venta sugerido",
    "suggested_retail_price": "el precio de venta sugerido",
    "the vat rate": "la alícuota de IVA",
    "vat_rate": "la alícuota de IVA",
    "the units per pack": "las unidades por bulto",
    "units_per_pack": "las unidades por bulto",
    "the discount": "el descuento",
    "discount": "el descuento",
    "the currency": "la moneda",
    "currency": "la moneda",
    "unit_cost_net": "el costo unitario",
}

UNKNOWN_REASON_ES = "Esta fila tiene un problema que no pudimos describir. Revise sus valores en el archivo original."

# JavaScript's `.` skips every line terminator and its `\w` is ASCII-only; match both here.
_ANY = r"[^\n\r\u2028\u2029]"


def _role(label: str) -> str:
    return _ROLE_LABELS.get(label, label)


def _rule(body: str, translate: Callable[..., str]) -> tuple["re.Pattern[str]", Callable[..., str]]:
    return re.compile(rf"(?:({_ANY}+): )?{body}", re.ASCII), translate


_RULES = [
    _rule("units per pack is empty", lambda: "las unidades por bulto están vacías"),
    _rule(rf"units per pack is not a number: ({_ANY}+)", lambda value: f"las unidades por bulto no son un número: {value}"),
    _rule("units per pack is zero", lambda: "las unidades por bulto son cero"),
    _rule(rf"units per pack must be positive: ({_ANY}+)", lambda value: f"las unidades por bulto deben ser positivas: {value}"),
    _rule(r"(\w+) is empty", lambda field: f"la celda está vacía y hace falta {_role(field)}"),
    _rule(rf"unmapped value ({_ANY}+)", lambda value: f"el valor {value} no está en la tabla de equivalencias"),
    _rule(r"required field (\w+) is missing", lambda field: f"falta un dato obligatorio: {_role(field)}"),
    _rule(rf"negative unit cost: ({_ANY}+)", lambda cost: f"costo unitario negativo: {cost}"),
    _rule("unit cost out of range", lambda: "el costo unitario está fuera del rango permitido"),
    _rule(
        rf"currency ({_ANY}+) cannot be converted: the plan converts ({_ANY}+) to ({_ANY}+)",
        lambda currency, source, target: f"la moneda {currency} no se puede convertir: el plan convierte de {source} a {target}",
    ),
    _rule("converted unit cost out of range", lambda: "el costo unitario convertido está fuera del rango permitido"),
    _rule(r"arithmetic error in (\w+): ([\s\S]*)", lambda op, error: f"error de cálculo en el paso {op} ({error})"),
    _rule("empty value, expected a number", lambda: "valor vacío; se esperaba un número"),
    _rule("value too long to be a number", lambda: "el valor es demasiado largo para ser un número"),
    _rule(rf"not a number: ({_ANY}+)", lambda value: f"no es un número: {value}"),
    _rule(
        rf"conditional quantity discount ({_ANY}+) cannot be applied to a unit cost",
        lambda value: f"el descuento por cantidad condicional {value} no se puede aplicar a un costo unitario",
    ),
    _rule(rf"unreadable discount: ({_ANY}+)", lambda value: f"descuento ilegible: {value}"),
    _rule(rf"discount out of range \(0-100\): ({_ANY}+)", lambda value: f"descuento fuera de rango (0-100): {value}"),
    _rule("empty value, expected a VAT rate", lambda: "valor vacío; se esperaba una alícuota de IVA"),
    _rule(rf"unreadable VAT rate: ({_ANY}+)", lambda value: f"alícuota de IVA ilegible: {value}"),
    _rule(rf"VAT rate out of range \(0-100\): ({_ANY}+)", lambda value: f"alícuota de IVA fuera de rango (0-100): {value}"),
    _rule("vat_rate is not available", lambda: "no hay alícuota de IVA disponible"),
]


def localize_reason(text: str, language: str) -> str:
    """One rejection reason in the report's language; the raw English reason when it is not Spanish.

    In Spanish the first matching rule wins and keeps the column header the engine prefixed
    verbatim; a reason no rule knows becomes a generic sentence rather than English.
    """
    if language != "es":
        return text
    for pattern, translate in _RULES:
        match = pattern.fullmatch(text)
        if match:
            header, *groups = match.groups()
            return (f"{header}: " if header else "") + translate(*groups)
    return UNKNOWN_REASON_ES


def join_reasons(reasons: Iterable[str], language: str) -> str:
    """A row's reasons as the single cell of the rejected-rows report."""
    return "; ".join(localize_reason(reason, language) for reason in reasons)
