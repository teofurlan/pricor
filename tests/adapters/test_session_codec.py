import json

from pricor.adapters.session_codec import decode, encode
from pricor.ports.question_model import Suggestion


def test_old_suggestion_without_memory_ids_loads_with_an_empty_list():
    document = json.loads(encode(Suggestion("yes", 0.8)))
    document["f"].pop("memory_ids")

    restored = decode(json.dumps(document))

    assert restored.memory_ids == []


def _session(**extra):
    from pricor.domain.profile import profile_sheet
    from pricor.ports.import_session import ImportSession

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
    document = json.loads(encode(Suggestion("yes", 0.8)))
    document["f"].pop("cites_note")

    assert decode(json.dumps(document)).cites_note is False
