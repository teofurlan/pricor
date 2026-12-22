import dataclasses
import json

from pricor.importing.adapters.session_codec import decode, encode
from pricor.importing.application.questions import question_for
from pricor.shared.ports.plan_advisor import Evidence, ParameterHypothesis, ParameterId
from pricor.shared.ports.question_model import NoteConflict, Suggestion


def test_old_suggestion_without_memory_ids_loads_with_an_empty_list():
    document = json.loads(encode(Suggestion("yes", 0.8)))
    document["f"].pop("memory_ids")

    restored = decode(json.dumps(document))

    assert restored.memory_ids == []


def _session(**extra):
    from pricor.domain.profile import profile_sheet
    from pricor.shared.ports.import_session import ImportSession

    rows = (("code", "price"), ("A1", "10"))
    return ImportSession(
        id="s1",
        supplier_name="Acme",
        file_name="f.csv",
        sheet_name="f",
        language="en",
        rows=rows,
        profile=profile_sheet(rows),
        header_confirmed=True,
        **extra,
    )


def test_session_note_round_trips():
    assert decode(encode(_session(note="Prices have VAT"))).note == "Prices have VAT"
    assert decode(encode(_session())).note is None


def test_session_stored_before_notes_existed_loads_with_no_note():
    document = json.loads(encode(_session(note="x")))
    document["f"].pop("note")

    assert decode(json.dumps(document)).note is None


def test_suggestion_cites_note_round_trips_and_defaults_to_false():
    assert decode(encode(Suggestion("yes", 0.8, cites_note=True))).cites_note is True
    assert decode(encode(Suggestion("yes", 0.8))).cites_note is False


def test_fields_at_their_default_are_left_out_so_the_previous_release_can_read_them():
    # The previous release rejects field names it does not know; a rollback keeps the database.
    assert "note" not in json.loads(encode(_session()))["f"]
    assert "cites_note" not in json.loads(encode(Suggestion("yes", 0.8)))["f"]
    assert "note_conflict" not in json.loads(encode(question_for(ParameterId.PRICE_INCLUDES_VAT)))["f"]
    hypothesis = ParameterHypothesis(ParameterId.PRICE_INCLUDES_VAT, True, 0.9)
    encoded_hypothesis = json.loads(encode(hypothesis))["f"]
    assert "conflicts_with_file" not in encoded_hypothesis
    assert "file_value" not in encoded_hypothesis
    assert json.loads(encode(_session(note="x")))["f"]["note"] == "x"


def test_note_conflict_and_hypothesis_conflict_fields_round_trip():
    conflict = NoteConflict(
        note_option="yes",
        file_option="no",
        file_evidence=(Evidence(2, "PRECIO S/IVA"),),
    )
    question = dataclasses.replace(question_for(ParameterId.PRICE_INCLUDES_VAT), note_conflict=conflict)
    assert decode(encode(question)).note_conflict == conflict

    hypothesis = ParameterHypothesis(
        ParameterId.PRICE_INCLUDES_VAT,
        True,
        0.9,
        evidence=(Evidence(2, "PRECIO S/IVA"),),
        memory_refs=(1,),
        conflicts_with_file=True,
        file_value=False,
    )
    assert decode(encode(hypothesis)) == hypothesis


def test_a_column_is_left_out_only_when_every_item_holds_the_default():
    plain = (Suggestion("yes", 0.8), Suggestion("no", 0.4))
    mixed = (Suggestion("yes", 0.8), Suggestion("no", 0.4, cites_note=True))

    assert "cites_note" not in json.loads(encode(plain))["f"]
    assert [item.cites_note for item in decode(encode(plain))] == [False, False]
    assert [item.cites_note for item in decode(encode(mixed))] == [False, True]


def test_a_sequence_whose_items_all_hold_their_defaults_keeps_its_length():
    from pricor.shared.ports.import_session import ImportSession

    blank = (Suggestion("yes", 0.8), Suggestion("yes", 0.8))
    assert decode(encode(blank)) == blank

    @dataclasses.dataclass(frozen=True)
    class Band:  # every field has a default, like an empty style band
        color: str | None = None
        bold: bool = False

    Band.__module__ = ImportSession.__module__  # only pricor classes are decoded
    Band.__qualname__ = "Band"
    import pricor.shared.ports.import_session as module

    module.Band = Band
    try:
        for value in ((Band(), Band()), [Band(), Band(), Band()], (Band(), Band(color="red"))):
            restored = decode(encode(value))
            assert restored == value and type(restored) is type(value)
    finally:
        del module.Band
