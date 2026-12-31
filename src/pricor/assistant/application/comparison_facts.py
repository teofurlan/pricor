"""What the assistant knows about which supplier is cheaper: the confirmed comparison, as the table shows it.

Nothing is worked out here. A product that the user has not compared is said to be so, and the rows
that look like it are left out on purpose: only the user says which rows are the same product.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any

from pricor.assistant.application.match_proposal import FILLERS, propose_match
from pricor.assistant.ports.assistant import MatchProposal
from pricor.comparison.application.compare_products import CompareProducts, RateChoice, TableRate
from pricor.comparison.application.search_products import SearchProducts
from pricor.domain.argentina_time import argentina_day
from pricor.domain.description_text import UNITS, canonical_number, tokens
from pricor.domain.fx import MANUAL
from pricor.domain.parsing import lookup_key
from pricor.domain.supplier_comparison import (
    Blocker,
    ComparedProduct,
    Comparison,
    SupplierCost,
    Unit,
)

if TYPE_CHECKING:
    from pricor.assistant.application.ask_assistant import _EvidenceCollector

MAX_PRODUCTS = 8  # with all their suppliers, what still fits in one answer

_SHORTEST_START = 3  # letters: a shorter word has to be whole

_TEXT: dict[str, dict[str, str]] = {
    "es": {
        "section": "Comparar proveedores",
        "overview": "Productos comparados: {total}",
        "left_out": "Se muestran {shown} de {total} productos comparados. El resto está en Comparar proveedores.",
        "not_compared": "«{query}» todavía no está entre los productos comparados, así que no se sabe qué proveedor lo tiene más barato.",
        "nothing_compared": "Todavía no hay productos comparados, así que no se sabe qué proveedor es más barato.",
        "none_of_supplier": "Ningún producto comparado tiene al proveedor «{supplier}».",
        "unavailable": "La comparación de proveedores no está disponible.",
        "how_to": "En Comparar proveedores, con Agregar producto, podés buscarlo, ver filas parecidas de otros proveedores y confirmar cuáles son el mismo producto.",
        "how_to_card": "En la tarjeta que está debajo de esta respuesta hay filas de las listas que pueden ser ese producto. Elegí cuáles son, revisá las unidades y tocá Confirmar: recién ahí se guarda.",
        "limits": "Costos netos por unidad según la última lista aprobada de cada proveedor, sin IVA, flete, pedidos mínimos ni plazos de pago.",
        "cheapest": "Más barato: {suppliers}, {cost}",
        "saving": "{percent} % menos que el siguiente",
        "tie": "Empate en el más barato: {suppliers}, {cost}",
        "needs_supplier": "Hace falta otro proveedor para comparar este producto.",
        "no_cheapest": "Por ahora no hay un proveedor más barato. Hacen falta dos costos que se puedan comparar.",
        "no_cost": "Sin costo",
        "old_list": "La lista tiene más de 30 días.",
        "equivalent": "Es un equivalente, no el mismo producto.",
        "file_row": "{file}, fila {row}",
        "row": "fila {row}",
        "missing": "No está en la última lista: es el último costo que tuvo, así que no puede ser el más barato.",
        "missing_everywhere": "El código {code} no está en ninguna lista guardada.",
        "repeated": "Código repetido: {code} está en las filas {rows} de la lista y no se sabe cuál es.",
        "review": "Para revisar: se confirmó «{before}» y ahora la lista dice «{now}», así que no puede ser el más barato.",
        "zero": "La lista lo trae en 0, que no es un precio.",
        "no_rate": "Está en {currency} y no hay una cotización para pasarlo a {target}.",
        "units": "No se mide igual que los costos de los demás proveedores, así que no se puede comparar.",
        "rate_chosen": "La cotización que elegiste en Comparar proveedores",
        "rate_default": "La cotización predeterminada de Pricor",
        "rate_missing": "Ahora no hay una cotización, así que los costos en dólares no se comparan.",
        "rate_stale": "Es la última guardada, porque la fuente no respondió.",
        "rate_manual": "escrita a mano",
    },
    "en": {
        "section": "Compare suppliers",
        "overview": "Compared products: {total}",
        "left_out": "{shown} of {total} compared products are shown. The rest are in Compare suppliers.",
        "not_compared": "\"{query}\" is not among the compared products yet, so it is not known which supplier has it cheaper.",
        "nothing_compared": "There are no compared products yet, so it is not known which supplier is cheaper.",
        "none_of_supplier": "No compared product has the supplier \"{supplier}\".",
        "unavailable": "The supplier comparison is not available.",
        "how_to": "In Compare suppliers, Add product lets you search for it, see similar rows of other suppliers and confirm which ones are the same product.",
        "how_to_card": "The card below this answer has rows of the lists that may be that product. Choose which ones are, check the units and press Confirm: only then is it saved.",
        "limits": "Net costs per unit from each supplier's latest approved list, without VAT, freight, minimum orders or payment terms.",
        "cheapest": "Cheapest: {suppliers}, {cost}",
        "saving": "{percent}% less than the next one",
        "tie": "Tied for cheapest: {suppliers}, {cost}",
        "needs_supplier": "Another supplier is needed to compare this product.",
        "no_cheapest": "There is no cheapest supplier for now. Two costs that can be compared are needed.",
        "no_cost": "No cost",
        "old_list": "The list is over 30 days old.",
        "equivalent": "It is an equivalent, not the same product.",
        "file_row": "{file}, row {row}",
        "row": "row {row}",
        "missing": "Not in the latest list: this is its last known cost, so it cannot be the cheapest.",
        "missing_everywhere": "Code {code} is not in any saved list.",
        "repeated": "Repeated code: {code} is in rows {rows} of the list, and it is not clear which one is meant.",
        "review": "To review: \"{before}\" was confirmed and the list now says \"{now}\", so it cannot be the cheapest.",
        "zero": "The list has it at 0, which is not a price.",
        "no_rate": "It is in {currency} and there is no rate to convert it to {target}.",
        "units": "It is not measured like the other suppliers' costs, so it cannot be compared with them.",
        "rate_chosen": "The exchange rate you chose in Compare suppliers",
        "rate_default": "Pricor's default exchange rate",
        "rate_missing": "There is no exchange rate now, so costs in dollars are not compared.",
        "rate_stale": "It is the last one saved, because the source did not answer.",
        "rate_manual": "typed by hand",
    },
}
_PER_UNIT = {
    "es": {"piece": "por unidad", "m": "por metro", "m2": "por m²", "kg": "por kilo", "l": "por litro"},
    "en": {"piece": "per unit", "m": "per metre", "m2": "per m²", "kg": "per kilo", "l": "per litre"},
}
# The unit a cost is given in, for those that are a part of another one.
_BASE = {Unit.CENTIMETER: "m", Unit.MILLIMETER: "m", Unit.GRAM: "kg", Unit.MILLILITER: "l"}
_RATE_NAMES = {
    "es": {"bolsa": "MEP (bolsa)", "contadoconliqui": "contado con liqui"},
    "en": {
        "oficial": "official", "bolsa": "MEP", "contadoconliqui": "CCL", "mayorista": "wholesale",
        "cripto": "crypto", "tarjeta": "card", "venta": "sell", "compra": "buy",
    },
}


def add_comparison_facts(
    collector: "_EvidenceCollector",
    comparison: CompareProducts | None,
    language: str,
    product_query: str | None,
    supplier_query: str | None,
    choice: RateChoice,
    search: SearchProducts | None = None,
) -> MatchProposal | None:
    """Add the facts. For a product the user does not compare, return the rows to start from."""
    text = _TEXT[language]
    if comparison is None:
        _add_note(collector, language, text["unavailable"], {"compared": False})
        return None
    query, supplier = (product_query or "").strip(), (supplier_query or "").strip()
    by_name = bool(_words(query))
    table = comparison.all(choice)
    if not table.products:
        return _add_not_compared(collector, language, text["nothing_compared"], search, query)

    if by_name:
        found = [entry for entry in table.products if is_asked(query, entry[0])]
        missing = text["not_compared"].format(query=query)
    else:
        found = [entry for entry in table.products if _has_supplier(entry[0], supplier)]
        missing = text["none_of_supplier"].format(supplier=supplier)
    if not found:
        return _add_not_compared(collector, language, missing, search, query)

    shown = found[:MAX_PRODUCTS]
    if len(found) > len(shown):
        note = text["left_out"].format(shown=len(shown), total=len(found))
        _add_note(collector, language, note, {"compared_products": len(found), "shown": len(shown)})
    elif not by_name:
        note = text["overview"].format(total=len(found))
        _add_note(collector, language, note, {"compared_products": len(found)})
    chosen = choice != RateChoice()
    for product, result in shown:
        _add_product(collector, language, product, result, table.rate, chosen)
    for product, result in shown:  # after every product, in case they do not all fit
        for line in result.suppliers:
            _add_row(collector, language, product, result, line)
    return None


# -- which products are asked about ----------------------------------------------------


def _words(text: str) -> list[str]:
    return [
        canonical_number(token) if token[0].isdigit() else UNITS.get(token, token)
        for token in tokens(text)
        if token not in FILLERS
    ]


def _is_written(word: str, written: set[str]) -> bool:
    if word in written:
        return True
    if word[0].isdigit():
        return False  # "20" is not "120" nor "200"
    singulars = {word, word.removesuffix("s"), word.removesuffix("es")}
    starts = tuple(start for start in singulars if len(start) >= _SHORTEST_START)
    return bool(starts) and any(term.startswith(starts) for term in written)


def is_asked(query: str, product: ComparedProduct) -> bool:
    """Whether one of its presentations, with the product's name, has every word of the query."""
    wanted = _words(query)
    return any(
        all(_is_written(word, written) for word in wanted)
        for item in product.presentations
        for written in [set(_words(f"{product.name} {item.description} {item.supplier_code}"))]
    )


def _has_supplier(product: ComparedProduct, supplier: str) -> bool:
    needle = lookup_key(supplier)
    return any(needle in lookup_key(item.supplier) for item in product.presentations)


# -- the facts -------------------------------------------------------------------------


def _add_note(
    collector: "_EvidenceCollector", language: str, detail: str, data: dict[str, Any]
) -> None:
    collector.add(
        ("comparison_note",),
        kind="comparison",
        label=_TEXT[language]["section"],
        detail=detail,
        data={"note": detail, **data},
    )


def _add_not_compared(
    collector: "_EvidenceCollector",
    language: str,
    detail: str,
    search: SearchProducts | None,
    query: str,
) -> MatchProposal | None:
    """Say what is not compared and how to do it. The model learns that there is a card, not its rows."""
    proposal = propose_match(search, query)
    how_to = _TEXT[language]["how_to" if proposal is None else "how_to_card"]
    _add_note(collector, language, detail, {"compared": False, "how_to": how_to})
    return proposal


def _add_product(
    collector: "_EvidenceCollector",
    language: str,
    product: ComparedProduct,
    result: Comparison,
    rate: TableRate | None,
    chosen: bool,
) -> None:
    summary = _summary(language, result)
    data: dict[str, Any] = {
        "compared": True,
        "product": product.name,
        "result": summary,
        "cheapest": list(result.cheapest),
        "tie": result.tie,
        "saving_percent": _saving(language, result),
        "suppliers": [
            {
                "supplier": line.presentation.supplier,
                "cost": _cost_text(language, result, line),
                "list_date": None if line.cost is None else argentina_day(line.cost.listed_at),
                "source": _source(language, line),
                "warnings": _warnings(language, result, line),
            }
            for line in result.suppliers
        ],
        "limits": _TEXT[language]["limits"],
    }
    if (used := _rate_used(language, result, rate, chosen)) is not None:
        data["exchange_rate"] = used
    collector.add(
        ("compared_product", product.id), kind="comparison", label=product.name, detail=summary, data=data
    )


def _add_row(
    collector: "_EvidenceCollector",
    language: str,
    product: ComparedProduct,
    result: Comparison,
    line: SupplierCost,
) -> None:
    cost = line.cost
    if cost is None:
        return
    supplier, listed = line.presentation.supplier, argentina_day(cost.listed_at)
    cost_text, source = _cost_text(language, result, line), _source(language, line)
    collector.add(
        ("compared_row", product.id, cost.import_id, cost.row_number),
        kind="price_record",
        label=f"{supplier} · {listed}",
        detail=f"{cost_text} · {source}",
        data={
            "compared_product": product.name,
            "supplier": supplier,
            "supplier_code": cost.record.supplier_code,
            "description": cost.record.description,
        },
        supplier_name=supplier,
        # Without its file, the list was deleted and there is nothing to open.
        session_id=None if cost.file_name is None else cost.import_id,
        file_name=cost.file_name,
        row_number=cost.row_number,
        supplier_code=cost.record.supplier_code,
    )


def _summary(language: str, result: Comparison) -> str:
    text = _TEXT[language]
    if not result.cheapest:
        return text["needs_supplier" if len(result.suppliers) < 2 else "no_cheapest"]
    winner = next(line for line in result.suppliers if line.presentation.supplier in result.cheapest)
    summary = text["tie" if result.tie else "cheapest"].format(
        suppliers=", ".join(result.cheapest), cost=_cost_text(language, result, winner)
    )
    saving = _saving(language, result)
    return summary if saving is None else f"{summary}, {text['saving'].format(percent=saving)}"


def _saving(language: str, result: Comparison) -> str | None:
    percent = result.saving_percent
    return percent.replace(".", ",") if percent is not None and language == "es" else percent


def _cost_text(language: str, result: Comparison, line: SupplierCost) -> str:
    """The cost the table shows: converted when it can be, or else in the supplier's currency."""
    if line.comparable_cost is not None:
        cost, currency = line.comparable_cost, result.currency
    elif line.unit_cost is not None:
        cost, currency = line.unit_cost, line.currency
    else:
        return _TEXT[language]["no_cost"]
    unit = line.presentation.unit
    return f"{rounded_cost(cost, language)} {currency} {_PER_UNIT[language][_BASE.get(unit, unit.value)]}"


def _source(language: str, line: SupplierCost) -> str | None:
    if line.cost is None:
        return None
    text, row = _TEXT[language], line.cost.row_number
    if line.cost.file_name is None:
        return text["row"].format(row=row)
    return text["file_row"].format(file=line.cost.file_name, row=row)


def _warnings(language: str, result: Comparison, line: SupplierCost) -> list[str]:
    text, item = _TEXT[language], line.presentation
    explained = {
        Blocker.MISSING_FROM_LATEST_LIST: text[
            "missing_everywhere" if line.cost is None and not line.repeated_rows else "missing"
        ].format(code=item.supplier_code),
        Blocker.AMBIGUOUS_CODE: text["repeated"].format(
            code=item.supplier_code, rows=", ".join(map(str, line.repeated_rows))
        ),
        Blocker.TO_REVIEW: text["review"].format(
            before=item.description, now="" if line.cost is None else line.cost.record.description
        ),
        Blocker.ZERO_COST: text["zero"],
        Blocker.NO_EXCHANGE_RATE: text["no_rate"].format(currency=line.currency, target=result.currency),
        Blocker.UNITS_NOT_CONVERTIBLE: text["units"],
    }
    return [
        *([text["equivalent"]] if item.equivalent else []),
        *([text["old_list"]] if line.old_list else []),
        *(explained[blocker] for blocker in line.blockers),
    ]


def _rate_used(
    language: str, result: Comparison, rate: TableRate | None, chosen: bool
) -> dict[str, Any] | None:
    """The rate behind this product, or `None` when it needs none."""
    text = _TEXT[language]
    if rate is None:
        return None
    if rate.snapshot is None:
        blocked = any(Blocker.NO_EXCHANGE_RATE in line.blockers for line in result.suppliers)
        return {"note": text["rate_missing"]} if blocked else None
    if result.rate is None:
        return None
    used, names = result.rate, _RATE_NAMES[language]
    value = f"1 {used.from_currency} = {decimal_text(used.rate, language)} {used.to_currency}"
    described: dict[str, Any] = {"origin": text["rate_chosen" if chosen else "rate_default"], "value": value}
    if used.source == MANUAL:
        described["type"] = text["rate_manual"]
    else:
        described["type"] = names.get(used.rate_type, used.rate_type)
        described["side"] = names.get(used.side, used.side)
        described["date"] = used.date
    if used.stale:
        described["warning"] = text["rate_stale"]
    return described


# -- numbers, written as the table writes them -----------------------------------------

_MAX_DECIMALS = 6


def rounded_cost(cost: Decimal, language: str) -> str:
    """Two decimals, or four below 0.1, and never a false zero."""
    places = Decimal("0.0001") if 0 < abs(cost) < Decimal("0.1") else Decimal("0.01")
    rounded = cost.quantize(places, rounding=ROUND_HALF_UP)
    return decimal_text(cost if rounded == 0 and cost != 0 else rounded, language)


def decimal_text(value: Decimal, language: str) -> str:
    whole, _, decimals = format(value, ",f").partition(".")
    if len(decimals) > _MAX_DECIMALS:
        decimals = decimals[:_MAX_DECIMALS].rstrip("0") + "…"
    group, mark = (".", ",") if language == "es" else (",", ".")
    return whole.replace(",", group) + (mark + decimals if decimals else "")
