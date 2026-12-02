import json
from decimal import Decimal

import pytest

from pricor.adapters.session_codec import SessionCodecError, decode, encode

from .sessions import Flow


def stages():
    flow = Flow()
    return {
        "header_choice_required": flow.headerless(),
        "questions_pending": flow.start(),
        "ready_for_preview": flow.ready(),
        "approved": Flow().approved(),
    }


@pytest.mark.parametrize("stage", ["header_choice_required", "questions_pending", "ready_for_preview", "approved"])
def test_every_stage_of_a_session_round_trips_exactly(stage):
    session = stages()[stage]
    restored = decode(encode(session))
    assert restored == session
    assert repr(restored) == repr(session)  # Decimal exponents, tuple/list kinds, enum members
    assert restored.status is session.status


def test_decimals_keep_their_digits():
    values = [Decimal("855.00"), Decimal("0.1"), Decimal("1E+2"), Decimal("-0.000")]
    restored = decode(encode(values))
    assert [str(value) for value in restored] == ["855.00", "0.1", "1E+2", "-0.000"]


def test_dicts_with_non_string_keys_and_reserved_looking_keys_survive():
    data = {1: "a", "$t": "not a tag", "k": (1, [2, (3,)])}
    assert decode(encode(data)) == data


def test_encoded_form_is_json():
    json.loads(encode(Flow().approved()))


@pytest.mark.parametrize(
    "payload",
    [
        '{"$t": "dc", "c": "os.path", "f": []}',
        '{"$t": "dc", "c": "pricor.domain.plan.Nope", "f": []}',
        '{"$t": "dc", "c": "builtins.dict", "f": []}',
        '{"$t": "mystery"}',
        "not json",
    ],
)
def test_untrusted_or_corrupt_payloads_are_refused(payload):
    with pytest.raises(SessionCodecError):
        decode(payload)


def _stored_type_names(node, names):
    if isinstance(node, dict):
        if node.get("$t") in ("dc", "enum"):
            names.add(node["c"])
        for value in node.values():
            _stored_type_names(value, names)
    elif isinstance(node, list):
        for item in node:
            _stored_type_names(item, names)
    return names


def test_decoding_imports_each_stored_type_once(monkeypatch):
    from pricor.adapters import session_codec

    session_codec._load_type.cache_clear()
    imports = []
    real_import = session_codec.importlib.import_module
    monkeypatch.setattr(
        session_codec.importlib,
        "import_module",
        lambda name: imports.append(name) or real_import(name),
    )
    text = encode(Flow().approved())

    decode(text)
    decode(text)

    assert len(imports) == len(_stored_type_names(json.loads(text), set()))


def test_a_refused_type_stays_refused_after_valid_types_were_loaded():
    decode(encode(Flow().approved()))
    for _ in range(2):
        with pytest.raises(SessionCodecError):
            decode('{"$t": "dc", "c": "pricor.domain.plan.Nope", "f": []}')
        with pytest.raises(SessionCodecError):
            decode('{"$t": "enum", "c": "pricor.ports.question_model.Suggestion", "v": "x"}')


def test_a_reuse_session_round_trips_with_its_change_list():
    from dataclasses import replace

    from pricor.ports.import_session import PlanChange

    session = replace(
        Flow().start(),
        mode="reuse",
        based_on_plan_version=2,
        changes=(PlanChange("moved", "codigo", 0, 1, "code", "code", role="code"),),
    )

    restored = decode(encode(session))

    assert restored == session
    assert restored.changes[0].role == "code"


def test_a_session_stored_before_reuse_existed_still_loads():
    document = json.loads(encode(Flow().start()))
    for name in ("mode", "based_on_plan_version", "changes"):
        document["f"].pop(name)

    restored = decode(json.dumps(document))

    assert (restored.mode, restored.based_on_plan_version, restored.changes) == (
        "first_import",
        None,
        (),
    )


def test_ignored_rows_and_cell_overrides_round_trip_and_stay_backward_compatible():
    from dataclasses import replace

    session = replace(
        Flow().ready(),
        ignored_rows={4, 6},
        cell_overrides={(7, 2): "121,00"},
    )
    restored = decode(encode(session))
    assert restored == session
    assert restored.ignored_rows == {4, 6}
    assert restored.cell_overrides == {(7, 2): "121,00"}

    legacy_doc = json.loads(encode(Flow().ready()))
    for name in ("ignored_rows", "cell_overrides"):
        legacy_doc["f"].pop(name, None)
    legacy_restored = decode(json.dumps(legacy_doc))
    assert legacy_restored.ignored_rows == set()
    assert legacy_restored.cell_overrides == {}
