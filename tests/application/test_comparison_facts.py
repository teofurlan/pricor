"""What the assistant is told about who is cheaper (issue #256)."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from pricor.assistant.application.ask_assistant import AskAssistant
from pricor.assistant.application.comparison_facts import (
    _TEXT,
    MAX_PRODUCTS,
    decimal_text,
    is_asked,
    rounded_cost,
)
from pricor.assistant.ports.assistant import AssistantQueryPlan, AssistantDraft, AssistantRequestContext
from pricor.comparison.application.compare_products import CompareProducts, RateChoice
from pricor.domain.contract import ContractRecord
from pricor.domain.fx import FxSnapshot
from pricor.domain.supplier_comparison import (
    ApprovedList,
    ComparedProduct,
    ListRow,
    Presentation,
    Unit,
)
from pricor.shared.ports.fx_rates import FxUnavailableError

from .test_ask_assistant import StubAssistantModel
from .test_spanish_register import _NOT_VOSEO

D = Decimal
NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
CINTA = "Cinta aisladora 20 m"


def presentation(supplier, description=CINTA, code="A1", quantity="1", unit=Unit.PIECE, equivalent=False):
    return Presentation(supplier, code, description, D(quantity), unit, equivalent)


class Store:
    """Compared products, and the latest list of each supplier, in memory."""

    def __init__(self):
        self.products, self.lists = [], {}

    def compare(self, name, *presentations):
        self.products.append(ComparedProduct(f"p{len(self.products)}", name, presentations))

    def price(self, supplier, *costs, currency="ARS", days_ago=1, description=CINTA, file_name="lista.xlsx"):
        rows = [ListRow(n, ContractRecord("A1", description, D(c), currency)) for n, c in enumerate(costs, 2)]
        self.lists[supplier.casefold()] = ApprovedList(
            f"import-{supplier}", file_name, NOW - timedelta(days=days_ago), rows
        )

    def list(self):
        return tuple(self.products)

    def lists_with(self, supplier, codes, since=None):
        found = self.lists.get(supplier)
        return {code: () if found is None else (found,) for code in codes}


class Rates:
    fail = False
    quoted_at = NOW

    def snapshot(self, from_currency, to_currency, rate_type, side):
        if self.fail:
            raise FxUnavailableError("cannot reach the source")
        rate = D({"oficial": "1000", "blue": "1200.50"}[rate_type])
        return FxSnapshot(rate, rate_type, side, "dolarapi", self.quoted_at)


@pytest.fixture
def store():
    return Store()


def ask(store, product=None, supplier=None, language="es", rate=RateChoice(), rates=None, configured=True):
    """The facts of the comparison, without the guide of the screen, and the reply's sources."""
    plan = AssistantQueryPlan("supplier_comparison", product_query=product, supplier_query=supplier)
    model = StubAssistantModel(plan, AssistantDraft("ok", tuple(f"C{n}" for n in range(1, 25))))
    comparison = CompareProducts(store, store, rates or Rates(), clock=lambda: NOW)
    use_case = AskAssistant(model, comparison=comparison if configured else None)
    reply = use_case.execute(AssistantRequestContext("comparison", language), "¿Quién?", rate=rate)
    ((_, _, facts, _),) = model.answer_calls
    assert reply.citations == tuple(fact.citation for fact in facts)
    return facts[1:]


def tape(store):
    store.price("Alfa", "870")
    store.price("Beta", "855")
    store.compare("Cinta", presentation("Alfa"), presentation("Beta"))


# -- the answer --


def test_the_answer_comes_from_the_comparison_with_its_sources(store):
    tape(store)

    product, first, second = ask(store, "cinta aisladora de 20 m")

    assert (product.citation.kind, product.citation.label) == ("comparison", "Cinta")
    assert product.citation.detail == "Más barato: Beta, 855,00 ARS por unidad, 1,7 % menos que el siguiente"
    assert product.data["cheapest"] == ["Beta"]
    assert product.data["saving_percent"] == "1,7"
    assert product.data["suppliers"][0] == {
        "supplier": "Alfa",
        "cost": "870,00 ARS por unidad",
        "list_date": "2026-12-28",
        "source": "lista.xlsx, fila 2",
        "warnings": [],
    }
    assert "sin IVA, flete, pedidos mínimos" in product.data["limits"]
    assert "exchange_rate" not in product.data
    row = second.citation
    assert (row.kind, row.supplier_name, row.session_id, row.row_number) == (
        "price_record", "Beta", "import-Beta", 2,
    )
    assert row.detail == "855,00 ARS por unidad · lista.xlsx, fila 2"
    assert first.citation.supplier_name == "Alfa"


def test_a_list_and_a_rate_from_after_21_have_the_day_in_argentina(store, monkeypatch):
    late = datetime(2026, 12, 29, 1, tzinfo=UTC)  # 22:00 on December 28 in Argentina
    monkeypatch.setattr(Rates, "quoted_at", late)
    store.price("Alfa", "870", days_ago=11 / 24)
    store.price("Beta", "1", currency="USD", days_ago=11 / 24)
    store.compare("Cinta", presentation("Alfa"), presentation("Beta"))

    product, *rows = ask(store, "cinta")

    assert store.lists["alfa"].listed_at == late
    assert [line["list_date"] for line in product.data["suppliers"]] == ["2026-12-28", "2026-12-28"]
    assert [row.citation.label for row in rows] == ["Alfa · 2026-12-28", "Beta · 2026-12-28"]
    assert product.data["exchange_rate"]["date"] == "2026-12-28"


def test_the_answer_is_written_for_the_language(store):
    tape(store)
    product, *_ = ask(store, "cinta", language="en")
    assert product.citation.detail == "Cheapest: Beta, 855.00 ARS per unit, 1.7% less than the next one"


def test_a_tie_and_a_product_without_a_cheapest_are_said_as_they_are(store):
    store.price("Alfa", "855")
    store.price("Beta", "855")
    store.compare("Cinta", presentation("Alfa"), presentation("Beta"))
    store.compare("Rollo", presentation("Alfa"))

    note, tie, alone, *_ = ask(store)

    assert note.data["compared_products"] == 2
    assert tie.citation.detail == "Empate en el más barato: Alfa, Beta, 855,00 ARS por unidad"
    assert tie.data["saving_percent"] is None
    assert alone.citation.detail == "Hace falta otro proveedor para comparar este producto."


def test_every_warning_of_the_table_is_told(store):
    store.price("Vieja", "10", days_ago=31)
    store.price("Repetida", "10", "11")
    store.price("Cambiada", "10", description="Martillo de goma")
    store.price("Cero", "0")
    store.price("Euro", "1", currency="EUR")
    store.price("Metro", "10")
    names = ("Vieja", "Repetida", "Cambiada", "Cero", "Euro", "Ausente")
    store.compare(
        "Cinta",
        *(presentation(name) for name in names),
        presentation("Metro", unit=Unit.CENTIMETER, equivalent=True),
    )

    product, *rows = ask(store, "cinta")

    warnings = {item["supplier"]: " ".join(item["warnings"]) for item in product.data["suppliers"]}
    assert "más de 30 días" in warnings["Vieja"]
    assert "filas 2, 3" in warnings["Repetida"]
    assert "ahora la lista dice «Martillo de goma»" in warnings["Cambiada"]
    assert "en 0" in warnings["Cero"]
    assert "Está en EUR" in warnings["Euro"]
    assert "no está en ninguna lista" in warnings["Ausente"]
    assert "equivalente" in warnings["Metro"]
    costs = {item["supplier"]: item["cost"] for item in product.data["suppliers"]}
    assert (costs["Ausente"], costs["Metro"]) == ("Sin costo", "1.000,00 ARS por metro")
    assert {fact.citation.supplier_name for fact in rows} == {*names, "Metro"} - {"Repetida", "Ausente"}


def test_a_row_whose_list_was_deleted_cannot_be_opened(store):
    store.price("Alfa", "870", file_name=None)
    store.compare("Cinta", presentation("Alfa"))
    _, row = ask(store, "cinta")
    assert (row.citation.session_id, row.citation.detail) == (None, "870,00 ARS por unidad · fila 2")


# -- the exchange rate --


@pytest.mark.parametrize(
    ("choice", "origin", "value", "kind"),
    [
        (RateChoice(), "La cotización predeterminada de Pricor", "1 USD = 1.000 ARS", "oficial"),
        (RateChoice("blue", "venta"), "La cotización que elegiste", "1 USD = 1.200,50 ARS", "blue"),
        (RateChoice(rate="800"), "La cotización que elegiste", "1 USD = 800 ARS", "escrita a mano"),
    ],
)
def test_the_answer_says_which_rate_it_used(store, choice, origin, value, kind):
    store.price("Alfa", "1", currency="USD")
    store.price("Beta", "900")
    store.compare("Cinta", presentation("Alfa"), presentation("Beta"))

    product, *_ = ask(store, "cinta", rate=choice)

    used = product.data["exchange_rate"]
    assert used["origin"].startswith(origin)
    assert (used["value"], used["type"]) == (value, kind)
    assert product.data["cheapest"] == (["Alfa"] if choice.rate else ["Beta"])


def test_without_a_rate_the_answer_says_so(store):
    store.price("Alfa", "1", currency="USD")
    store.price("Beta", "900")
    store.compare("Cinta", presentation("Alfa"), presentation("Beta"))
    rates = Rates()
    rates.fail = True
    product, *_ = ask(store, "cinta", rates=rates)
    assert "no hay una cotización" in product.data["exchange_rate"]["note"]
    assert product.data["cheapest"] == []


# -- products that are not compared --


def test_a_product_that_is_not_compared_is_said_to_be_so_without_any_row(store):
    tape(store)
    (note,) = ask(store, "cinta aisladora 10 m")
    assert note.citation.kind == "comparison"
    assert "«cinta aisladora 10 m» todavía no está" in note.citation.detail
    assert note.data["compared"] is False
    assert "Agregar producto" in note.data["how_to"]  # without rows to propose there is no card
    assert "855" not in json.dumps(note.data)


def test_nothing_compared_and_nothing_configured_are_explained(store):
    (empty,) = ask(store, "cinta")
    assert "Todavía no hay productos comparados" in empty.citation.detail
    (missing,) = ask(store, "cinta", configured=False)
    assert "no está disponible" in missing.citation.detail


# -- which products --


@pytest.mark.parametrize(
    ("query", "asked"),
    [
        ("cinta aisladora de 20 m", True),
        ("CINTAS AISLADORAS 20 metros", True),
        ("aisla 20", True),
        ("a1", True),
        ("cinta 2", False),
        ("cinta 120", False),
        ("cinta 20 cm", False),
        ("cinta sin adhesivo", False),
        ("cinta papel", False),
    ],
)
def test_a_product_is_the_one_asked_when_it_has_every_word(query, asked):
    assert is_asked(query, ComparedProduct("p", "Cinta", (presentation("Alfa"),))) is asked


def test_the_words_have_to_be_in_one_presentation():
    product = ComparedProduct("p", "Cinta", (presentation("Alfa"), presentation("Beta", "Cinta negra 10 m")))
    assert is_asked("cinta negra 10 m", product)
    assert not is_asked("cinta negra 20 m", product)


def test_products_that_match_are_kept_apart(store):
    store.compare("Cinta 20", presentation("Alfa"))
    store.compare("Cinta 10", presentation("Alfa", "Cinta aisladora 10 m"))
    facts = ask(store, "cinta aisladora")
    assert [fact.citation.label for fact in facts] == ["Cinta 20", "Cinta 10"]


def test_a_supplier_narrows_the_products(store):
    tape(store)
    store.compare("Rollo", presentation("Alfa"))
    note, only, *_ = ask(store, supplier="beta")
    assert (note.data["compared_products"], only.citation.label) == (1, "Cinta")
    (none,) = ask(store, supplier="Gama")
    assert "«Gama»" in none.citation.detail


def test_products_go_before_rows_and_the_ones_left_out_are_counted(store):
    store.price("Alfa", "1")
    for number in range(MAX_PRODUCTS + 2):
        store.compare(f"Cinta {number}", presentation("Alfa"))
    facts = ask(store)
    assert facts[0].data == {
        "note": "Se muestran 8 de 10 productos comparados. El resto está en Comparar proveedores.",
        "compared_products": 10,
        "shown": 8,
    }
    kinds = [fact.citation.kind for fact in facts[1:]]
    assert kinds == ["comparison"] * MAX_PRODUCTS + ["price_record"] * MAX_PRODUCTS


# -- numbers and texts --


@pytest.mark.parametrize(
    ("cost", "shown"),  # the cases of `roundedCost`, in web/src/features/comparison/figures.test.ts
    [
        ("855", "855,00"),
        ("855.5", "855,50"),
        ("1234567.891", "1.234.567,89"),
        ("3.335", "3,34"),
        ("999.999", "1.000,00"),
        ("0.03456", "0,0346"),
        ("0.5", "0,50"),
        ("0", "0,00"),
        ("-2.5", "-2,50"),
        ("0.00001", "0,00001"),
    ],
)
def test_costs_are_written_as_the_table_writes_them(cost, shown):
    assert rounded_cost(D(cost), "es") == shown


def test_a_number_is_grouped_for_the_language():
    assert (decimal_text(D("1420.50"), "es"), decimal_text(D("1420.50"), "en")) == ("1.420,50", "1,420.50")


def test_both_languages_have_the_same_texts_and_spanish_uses_vos():
    assert _TEXT["es"].keys() == _TEXT["en"].keys()
    assert not [text for text in _TEXT["es"].values() if _NOT_VOSEO.search(text)]
