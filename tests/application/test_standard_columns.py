"""What the store changed in Pricor's standard columns: only the changes are kept."""

import pytest

from pricor.shared.ports.output_format import OUTPUT_FIELDS
from pricor.shared.ports.standard_columns import ColumnChoice, StandardColumns, standard_label

SHORT_LIST = ("supplier_code", "description", "unit_cost_net", "currency", "source_row")
WITH_BARCODE = (*SHORT_LIST[:4], "barcode", "source_row")


def choices(*fields, hidden=(), names=None):
    return [ColumnChoice(field, field not in hidden, (names or {}).get(field)) for field in fields]


def test_without_changes_every_column_a_list_brings_is_written_in_file_order():
    assert StandardColumns().visible(WITH_BARCODE) == WITH_BARCODE
    assert StandardColumns() == StandardColumns().with_choices(choices(*SHORT_LIST))


def test_a_column_the_store_never_saw_still_appears_when_a_list_brings_it():
    changed = StandardColumns().with_choices(choices(*SHORT_LIST, hidden=["source_row"]))
    assert changed.hidden == ("source_row",)
    assert changed.visible(SHORT_LIST) == SHORT_LIST[:4]
    assert changed.visible(WITH_BARCODE) == WITH_BARCODE[:5]


def test_a_new_order_leaves_the_columns_it_did_not_mention_in_their_place():
    order = ("unit_cost_net", "supplier_code", "description", "currency", "source_row")
    changed = StandardColumns().with_choices(choices(*order))
    assert changed.visible(SHORT_LIST) == order
    assert changed.visible(WITH_BARCODE) == (*order[:4], "barcode", "source_row")


def test_a_choice_keeps_what_was_changed_about_columns_this_list_lacks():
    first = StandardColumns().with_choices(
        choices(*WITH_BARCODE, hidden=["barcode"], names={"barcode": "EAN", "supplier_code": "SKU"})
    )
    second = first.with_choices(choices(*SHORT_LIST, names={"supplier_code": "SKU"}))
    assert second.hidden == ("barcode",)
    assert second.name_of("barcode", "es") == "EAN"
    assert second.name_of("supplier_code", "es") == "SKU"


def test_undoing_every_change_leaves_nothing_to_remember():
    changed = StandardColumns().with_choices(
        choices("description", "supplier_code", *SHORT_LIST[2:], hidden=["currency"], names={"description": "Artículo"})
    )
    assert changed != StandardColumns()
    assert changed.with_choices(choices(*SHORT_LIST)) == StandardColumns()


def test_the_standard_name_or_a_blank_one_is_not_a_change():
    names = {"supplier_code": " Código ", "description": "   ", "currency": "currency"}
    assert StandardColumns().with_choices(choices(*SHORT_LIST, names=names)) == StandardColumns()


@pytest.mark.parametrize("names", [
    {"supplier_code": "Dato", "description": "dato"},
    {"supplier_code": "descripción"},
    {"supplier_code": "Categoría"},  # not in this list, but another one may bring it
])
def test_two_columns_never_share_a_name(names):
    with pytest.raises(ValueError, match="column names must be unique"):
        StandardColumns().with_choices(choices(*SHORT_LIST, names=names))


def test_the_name_of_a_hidden_column_can_be_used_by_another():
    changed = StandardColumns().with_choices(
        choices(*SHORT_LIST, hidden=["description"], names={"supplier_code": "Descripción"})
    )
    assert changed.name_of("supplier_code", "es") == "Descripción"


@pytest.mark.parametrize(("columns", "message"), [
    ([], "no columns"),
    (choices("supplier_code", "supplier_code"), "repeated"),
    (choices("selling_price"), "unknown column"),
    (choices("supplier_code", names={"supplier_code": "x" * 101}), "at most 100"),
    (choices(*WITH_BARCODE, hidden=SHORT_LIST), "leave at least one"),
])
def test_invalid_choices_are_refused(columns, message):
    with pytest.raises(ValueError, match=message):
        StandardColumns().with_choices(columns)


def test_every_standard_column_has_a_spanish_name():
    labels = [standard_label(field, "es") for field in OUTPUT_FIELDS]
    assert len(set(labels)) == len(OUTPUT_FIELDS)
    assert not set(labels) & set(OUTPUT_FIELDS)
