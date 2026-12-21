import json
from dataclasses import replace
from decimal import Decimal

import pytest

from pricor.importing.adapters import session_codec
from pricor.importing.adapters.session_codec import SessionCodecError, decode, encode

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
        if node.get("$t") in ("dc", "dcs", "enum", "enums"):
            names.add(node["c"])
        for value in node.values():
            _stored_type_names(value, names)
    elif isinstance(node, list):
        for item in node:
            _stored_type_names(item, names)
    return names


def test_decoding_imports_each_stored_type_once(monkeypatch):
    from pricor.importing.adapters import session_codec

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


# Every module a stored session names. These are stored names, not import paths: a stored
# type that moves to another module keeps its old name in `session_codec`, or sessions
# saved by earlier releases stop loading.
STORED_MODULES = {
    "pricor.domain.cells",
    "pricor.domain.contract",
    "pricor.domain.engine",
    "pricor.domain.fx",
    "pricor.domain.plan",
    "pricor.domain.plan_builder",
    "pricor.domain.profile",
    "pricor.domain.roles",
    "pricor.ports.import_session",
    "pricor.ports.output_format",
    "pricor.ports.plan_advisor",
    "pricor.ports.question_model",
    "pricor.ports.template_style",
}


@pytest.mark.parametrize("stage", ["header_choice_required", "questions_pending", "ready_for_preview", "approved"])
def test_sessions_keep_the_stored_type_names_of_earlier_releases(stage):
    names = _stored_type_names(json.loads(encode(stages()[stage])), set())

    assert "pricor.ports.import_session.ImportSession" in names
    assert {name.rpartition(".")[0] for name in names} <= STORED_MODULES


def test_a_session_naming_the_current_module_paths_also_loads():
    session = Flow().approved()
    text = encode(session).replace('"pricor.ports.', '"pricor.shared.ports.')

    assert '"pricor.shared.ports.import_session.ImportSession"' in text
    assert decode(text) == session


def test_a_reuse_session_round_trips_with_its_change_list():
    from dataclasses import replace

    from pricor.shared.ports.import_session import PlanChange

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
        document["f"].pop(name, None)  # fields at their default are not written at all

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


# -- compact enum sequences ---------------------------------------------------------


def _row_classes(session):
    return session.profile.row_classes


def test_homogeneous_enum_sequences_round_trip_as_tuple_and_list():
    from pricor.domain.profile import RowClass
    from pricor.domain.roles import ColumnRole

    for value in (
        (RowClass.DATA, RowClass.EMPTY, RowClass.DATA),
        [RowClass.DATA, RowClass.DATA],
        (ColumnRole.CODE,),
        [ColumnRole.CODE, ColumnRole.DESCRIPTION],
    ):
        node = json.loads(encode(value))
        assert node["$t"] == "enums"
        restored = decode(encode(value))
        assert restored == value and repr(restored) == repr(value)
        assert type(restored) is type(value)
        assert all(type(a) is type(b) for a, b in zip(restored, value, strict=True))


def test_plain_and_int_enums_use_the_compact_node_too():
    import enum

    class Level(enum.IntEnum):
        LOW = 1
        HIGH = 2

    class Mode(enum.Enum):
        A = "a"

    assert json.loads(encode((Level.LOW, Level.HIGH)))["v"] == [1, 2]
    assert json.loads(encode([Mode.A]))["v"] == ["a"]  # decoding is refused: not a pricor type


def test_mixed_sequences_take_the_generic_path():
    from pricor.domain.profile import RowClass
    from pricor.domain.roles import ColumnRole

    for value in (
        (RowClass.DATA, ColumnRole.CODE),
        (RowClass.DATA, "data"),
        (RowClass.DATA, None),
        (),
    ):
        assert json.loads(encode(value))["$t"] == "tuple"
        restored = decode(encode(value))
        assert restored == value and repr(restored) == repr(value)


def test_old_per_item_enum_nodes_still_decode():
    from pricor.domain.profile import RowClass

    item = '{"$t":"enum","c":"pricor.domain.profile.RowClass","v":"data"}'
    restored = decode('{"$t":"tuple","v":[%s,%s]}' % (item, item))
    assert restored == (RowClass.DATA, RowClass.DATA)


def test_a_session_stores_row_classes_without_per_item_nodes():
    session = Flow().start()
    text = encode(session)
    assert session.profile.row_classes
    assert '"$t":"dcs"' in text
    assert text.count("RowClassification") == 1
    assert text.count('"$t":"enum"') < len(session.profile.row_classes)
    assert decode(text).profile.row_classes == session.profile.row_classes


@pytest.mark.parametrize(
    "payload",
    [
        '{"$t":"enums","k":"tuple","c":"enum.Enum","v":["a"]}',
        '{"$t":"enums","k":"tuple","c":"os.path","v":["a"]}',
        '{"$t":"enums","k":"tuple","c":"pricor.domain.profile.RowClass","v":["nope"]}',
        '{"$t":"enums","k":"set","c":"pricor.domain.profile.RowClass","v":["data"]}',
        '{"$t":"enums","c":"pricor.domain.profile.RowClass","v":["data"]}',
        '{"$t":"enums","k":"tuple","c":"pricor.domain.profile.RowClass"}',
        '{"$t":"enums","k":"tuple","c":"pricor.domain.profile.RowClass","v":[[1]]}',
        '{"$t":"enums","k":"tuple","c":"pricor.domain.plan.Plan","v":[]}',
    ],
)
def test_malformed_or_foreign_enum_sequences_are_refused(payload):
    with pytest.raises(SessionCodecError):
        decode(payload)


def test_homogeneous_dataclass_sequences_are_columnar_and_exact():
    from pricor.domain.profile import RowClass, RowClassification

    for value in (
        (RowClassification(0, RowClass.DATA), RowClassification(5, RowClass.EMPTY)),
        [RowClassification(1, RowClass.DATA)],
    ):
        assert json.loads(encode(value))["$t"] == "dcs"
        restored = decode(encode(value))
        assert restored == value and repr(restored) == repr(value)
        assert type(restored) is type(value)


def test_mixed_dataclass_sequences_take_the_generic_path():
    from pricor.domain.profile import RowClass, RowClassification

    value = (RowClassification(0, RowClass.DATA), "x")
    assert json.loads(encode(value))["$t"] == "tuple"
    assert decode(encode(value)) == value


@pytest.mark.parametrize(
    "payload",
    [
        '{"$t":"dcs","k":"tuple","c":"os.path","f":{"a":{"$t":"list","v":[1]}}}',
        '{"$t":"dcs","k":"tuple","c":"pricor.domain.profile.RowClassification","f":{"index":{"$t":"list","v":[1,2]},"kind":{"$t":"list","v":[]}}}',
        '{"$t":"dcs","k":"tuple","c":"pricor.domain.profile.RowClassification","f":{"index":1,"kind":2}}',
        '{"$t":"dcs","k":"set","c":"pricor.domain.profile.RowClassification","f":{"index":{"$t":"list","v":[1]},"kind":{"$t":"list","v":["data"]}}}',
        '{"$t":"dcs","k":"tuple","c":"pricor.domain.profile.RowClassification","f":{"nope":{"$t":"list","v":[1]}}}',
    ],
)
def test_malformed_dataclass_sequences_are_refused(payload):
    with pytest.raises(SessionCodecError):
        decode(payload)


def test_a_field_can_be_left_out_of_a_decoded_dataclass():
    session = replace(Flow().ready(), result=None)
    light = decode(encode(session), without=("profile",))
    assert light.profile is None
    assert replace(light, profile=session.profile) == session
    assert light.status is session.status


def test_leaving_out_a_field_never_builds_its_values(monkeypatch):
    text = encode(Flow().ready())
    built = []
    resolve = session_codec._resolve
    monkeypatch.setattr(
        session_codec, "_resolve", lambda name, kind: built.append(name) or resolve(name, kind)
    )
    decode(text, without=("profile",))
    assert built and not [name for name in built if name.endswith((".SheetProfile", ".RowClass"))]
