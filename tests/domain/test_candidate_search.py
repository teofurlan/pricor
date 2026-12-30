from datetime import UTC, datetime
from decimal import Decimal

from pricor.domain.candidate_search import Reason, SupplierList, find_candidates
from pricor.domain.contract import ContractRecord
from pricor.domain.supplier_comparison import ApprovedList, ListRow

EAN, OTHER_EAN = "7790001000019", "96385074"


def record(description, barcode=None, units_per_pack=None, code="A1"):
    return ContractRecord(
        code, description, Decimal(10), "ARS", units_per_pack=units_per_pack, barcode=barcode
    )


def supplier_list(supplier, *records):
    rows = [
        ListRow(number, item if isinstance(item, ContractRecord) else record(item, code=f"C{number}"))
        for number, item in enumerate(records, start=2)
    ]
    return SupplierList(supplier, ApprovedList(f"{supplier}-1", None, datetime(2026, 12, 1, tzinfo=UTC), rows))


FILLER = ("MARTILLO CARPINTERO", "PINTURA LATEX BLANCA 4 L", "LLANA DENTADA", "CANDADO BRONCE 40 MM")


def found(product, *lists, **options):
    item = product if isinstance(product, ContractRecord) else record(product)
    return [(c.supplier, c.row.record.description) for c in find_candidates(item, lists, **options)]


def test_the_same_product_written_in_another_way_is_first():
    beta = supplier_list("Beta", *FILLER, "CINTA PAPEL ACME 20 MT", "ACME CINTA AISLADORA NEGRA 20MTS", "CINTA AISLADORA ACME 10 M")

    assert found("Cinta aisladora Acme 20 m", beta)[0] == ("Beta", "ACME CINTA AISLADORA NEGRA 20MTS")


def test_a_shared_barcode_goes_before_a_better_text():
    beta = supplier_list("Beta", *FILLER, "CINTA AISLADORA 20 M", record("CTA AISL NGRA", "0" + EAN))

    first, second = find_candidates(record("CINTA AISLADORA 20 M", EAN), [beta])

    assert (first.row.record.description, first.reasons) == ("CTA AISL NGRA", (Reason.BARCODE,))
    assert second.reasons == (Reason.TEXT,)


def test_both_reasons_are_given_when_both_apply():
    beta = supplier_list("Beta", *FILLER, record("CINTA AISLADORA 20 M", EAN))

    (candidate,) = find_candidates(record("CINTA AISLADORA 20 M", EAN), [beta])

    assert candidate.reasons == (Reason.BARCODE, Reason.TEXT)


def test_an_internal_code_is_not_a_shared_barcode():
    internal = "2000000000008"
    beta = supplier_list("Beta", *FILLER, record("BALDE PLASTICO", internal))

    assert found(record("CINTA AISLADORA 20 M", internal), beta) == []


def test_without_a_good_candidate_the_list_is_empty():
    assert found("SACAPUNTAS METALICO DOBLE", supplier_list("Beta", *FILLER)) == []
    assert found("SACAPUNTAS METALICO DOBLE") == []


def test_another_size_ranks_below_the_same_size_and_shows_the_difference():
    beta = supplier_list("Beta", *FILLER, "CLAVO ESPIRALADO ACME 500 G", "CLAVO ACME ESPIRALADO BOLSA 100 GRS")

    candidates = find_candidates(record("CLAVO ESPIRALADO ACME 100 G"), [beta])

    assert candidates[0].row.record.description == "CLAVO ACME ESPIRALADO BOLSA 100 GRS"
    assert not candidates[0].differences
    others = [c.differences for c in candidates[1:]]
    assert all((d.product, d.candidate) == (("100 g",), ("500 g",)) for d in others)


def test_an_abbreviated_word_still_counts():
    beta = supplier_list("Beta", *FILLER, "TORN PHILLIPS 3X20", "TARUGO PLASTICO 8 MM")

    assert found("TORNILLO PHILLIPS 3X20", beta)[0] == ("Beta", "TORN PHILLIPS 3X20")


def test_each_supplier_has_a_short_list():
    many = [f"CINTA AISLADORA ACME 20 M COLOR {n}" for n in "ABCDEFGHIJ"]

    names = [s for s, _ in found("CINTA AISLADORA ACME 20 M", supplier_list("Beta", *many), supplier_list("Gama", *many), per_supplier=3)]

    assert (names.count("Beta"), names.count("Gama")) == (3, 3)


def test_the_pieces_of_the_pack_are_proposed():
    beta = supplier_list("Beta", *FILLER, "CINTA AISLADORA 20 M CAJA X50")

    assert find_candidates(record("CINTA AISLADORA 20 M"), [beta])[0].pieces == 50


def test_a_cost_already_divided_by_its_pack_covers_one_piece():
    divided = record("CINTA AISLADORA 20 M CAJA X50", units_per_pack=Decimal(50))

    assert find_candidates(record("CINTA AISLADORA 20 M"), [supplier_list("Beta", *FILLER, divided)])[0].pieces == 1


def test_the_order_does_not_depend_on_the_order_of_the_lists():
    beta, gama = supplier_list("Beta", *FILLER, "CINTA AISLADORA"), supplier_list("Gama", *FILLER, "CINTA AISLADORA")

    assert found("CINTA AISLADORA", beta, gama) == found("CINTA AISLADORA", gama, beta)


def test_the_fast_first_pass_never_drops_a_row_that_reaches_the_minimum():
    rows = (*FILLER, "CINTA AISL ACME 20 M", "CINTA PAPEL 20 M", "CINTA AISLADORA CAJA X50 UNID", "ACME", "20 M", "")
    product, lists = record("CINTA AISLADORA ACME 20 M CAJA X10"), [supplier_list("Beta", *rows)]
    everything = find_candidates(product, lists, minimum=0.0, per_supplier=99)

    for minimum in (0.1, 0.3, 0.5, 0.7, 0.9):
        expected = tuple(c for c in everything if c.score >= minimum)
        assert find_candidates(product, lists, minimum=minimum, per_supplier=99) == expected


def test_another_brand_ranks_below_a_description_that_leaves_the_brand_out():
    beta = supplier_list("Beta", *FILLER, "CARPETA ZETA 3 SOLAPAS A4", "CARPETA 3 SOLAPAS A4")

    texts = [text for _, text in found("CARPETA ACME 3 SOLAPAS A4", beta, minimum=0.1)]

    assert texts[:2] == ["CARPETA 3 SOLAPAS A4", "CARPETA ZETA 3 SOLAPAS A4"]


def test_another_colour_scores_less_than_a_colour_left_out():
    rows = ("CINTA AISLADORA NEGRA", "CINTA AISLADORA AZUL")

    def score(wanted, text):
        found = find_candidates(record(wanted), [supplier_list("Beta", *FILLER, *rows)], minimum=0.01)
        return next(c.score for c in found if c.row.record.description == text)

    same, other = (score("CINTA AISLADORA NEGRA", text) for text in rows)
    colour_left_out = score("CINTA AISLADORA", rows[1])
    assert same == 1.0
    assert other < colour_left_out


def test_usual_short_forms_are_the_same_word():
    beta = supplier_list("Beta", *FILLER, "LIBRETA C/INDICE 80H P/BOLSILLO S/TAPA")

    (candidate,) = find_candidates(record("LIBRETA CON INDICE 80 HOJAS PARA BOLSILLO SIN TAPA"), [beta])

    assert candidate.score == 1.0
