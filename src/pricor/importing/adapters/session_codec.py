"""Lossless JSON codec for `ImportSession` and everything it holds.

The encoded document is self-describing: every JSON object is a tagged node
(`{"$t": kind, ...}`), so cell text or a model-written table key can never be
mistaken for structure. Decimals travel as strings (exponent included), a tuple or
list whose items are all members of one enum is stored as one node naming the class
once, tuples stay tuples and dicts keep non-string keys.

Decoding only rebuilds dataclasses and enums that live under `pricor.`, so a
corrupted or hostile row in the database cannot name an arbitrary class.
"""

import dataclasses
import functools
import importlib
import json
from collections.abc import Collection
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

_ALLOWED_PREFIX = "pricor."

# The vertical-slice refactor (#38) moved these modules from `pricor.ports` into
# `pricor.shared.ports`. Their types keep the stored names that earlier releases wrote,
# so the stored format does not change: sessions saved before the move still load, and
# a release rolled back over the same database can still read sessions saved after it.
_STORED_MODULES = {
    f"pricor.shared.ports.{name}": f"pricor.ports.{name}"
    for name in ("import_session", "output_format", "plan_advisor", "question_model", "template_style")
}
_CURRENT_MODULES = {stored: current for current, stored in _STORED_MODULES.items()}


class SessionCodecError(Exception):
    """The stored document is not something this codec wrote."""


def _qualified_name(cls: type) -> str:
    module = _STORED_MODULES.get(cls.__module__, cls.__module__)
    return f"{module}.{cls.__qualname__}"


def _is_dataclass_instance(value: Any) -> bool:
    return dataclasses.is_dataclass(value) and not isinstance(value, type)


def _is_default(field: dataclasses.Field[Any], value: Any) -> bool:
    """True when a field holds its plain default, so it can be left out of the document.

    Decoding fills a missing field from its default, so leaving it out is lossless. It also
    keeps a session that does not use a newly added field readable by the previous release,
    whose decoder rejects field names it does not know (a rollback with the same database).
    """
    default = field.default
    if default is dataclasses.MISSING:
        return False
    return type(value) is type(default) and value == default


def _to_node(value: Any) -> Any:
    if isinstance(value, Enum):  # before the primitives: StrEnum members are also str
        return {"$t": "enum", "c": _qualified_name(type(value)), "v": _to_node(value.value)}
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Decimal):
        return {"$t": "dec", "v": str(value)}
    if isinstance(value, datetime):
        return {"$t": "datetime", "v": value.isoformat()}
    if isinstance(value, date):
        return {"$t": "date", "v": value.isoformat()}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            "$t": "dc",
            "c": _qualified_name(type(value)),
            "f": {
                field.name: _to_node(getattr(value, field.name))
                for field in dataclasses.fields(value)
                if field.init and not _is_default(field, getattr(value, field.name))
            },
        }
    if isinstance(value, tuple | list) and value and _is_dataclass_instance(value[0]):
        cls = type(value[0])
        fields = [field for field in dataclasses.fields(cls) if field.init]
        if fields and all(type(item) is cls for item in value):
            # Columnar: each field becomes one list node, so a field of enums or ints
            # collapses further and no per-item tag or field name is repeated.
            columns = {
                field.name: _to_node([getattr(item, field.name) for item in value])
                for field in fields
                if not all(_is_default(field, getattr(item, field.name)) for item in value)
            }
            # With every column at its default the item count would be lost, so such a
            # sequence falls through to the generic encoding below, one node per item.
            if columns:
                return {
                    "$t": "dcs",
                    "k": "tuple" if isinstance(value, tuple) else "list",
                    "c": _qualified_name(cls),
                    "f": columns,
                }
    if isinstance(value, tuple | list) and value and isinstance(value[0], Enum):
        cls = type(value[0])
        if all(type(item) is cls for item in value):  # exact class: subclasses go generic
            return {
                "$t": "enums",
                "k": "tuple" if isinstance(value, tuple) else "list",
                "c": _qualified_name(cls),
                "v": [_to_node(item.value) for item in value],
            }
    if isinstance(value, tuple):
        return {"$t": "tuple", "v": [_to_node(item) for item in value]}
    if isinstance(value, list):
        return {"$t": "list", "v": [_to_node(item) for item in value]}
    if isinstance(value, set | frozenset):
        kind = "frozenset" if isinstance(value, frozenset) else "set"
        return {"$t": kind, "v": [_to_node(item) for item in value]}
    if isinstance(value, dict):
        return {"$t": "dict", "v": [[_to_node(k), _to_node(v)] for k, v in value.items()]}
    raise SessionCodecError(f"cannot store a value of type {type(value).__name__}")


def _resolve(name: Any, kind: type) -> type:
    if not isinstance(name, str) or not name.startswith(_ALLOWED_PREFIX) or "." not in name:
        raise SessionCodecError(f"refusing to load {name!r}")
    return _load_type(name, kind)


@functools.cache
def _load_type(name: str, kind: type) -> type:
    """Import and check a stored type once per process.

    A session holds the same few types in every row, so this runs once per type
    instead of once per node. A refused name raises, and raising is never cached,
    so the cache only ever holds checked `pricor.` types.
    """
    module_name, _, attribute = name.rpartition(".")
    module_name = _CURRENT_MODULES.get(module_name, module_name)
    try:
        cls = getattr(importlib.import_module(module_name), attribute)
    except (ImportError, AttributeError) as error:
        raise SessionCodecError(f"unknown stored type {name!r}") from error
    ok = (
        isinstance(cls, type)
        and issubclass(cls, Enum)
        if kind is Enum
        else dataclasses.is_dataclass(cls) and isinstance(cls, type)
    )
    if not ok:
        raise SessionCodecError(f"{name!r} is not a stored {kind.__name__.lower()} type")
    return cls


def _from_node(node: Any) -> Any:
    if node is None or isinstance(node, bool | int | float | str):
        return node
    if not isinstance(node, dict) or "$t" not in node:
        raise SessionCodecError("malformed stored node")
    kind = node["$t"]
    try:
        match kind:
            case "dec":
                return Decimal(node["v"])
            case "datetime":
                return datetime.fromisoformat(node["v"])
            case "date":
                return date.fromisoformat(node["v"])
            case "enum":
                return _resolve(node["c"], Enum)(_from_node(node["v"]))
            case "enums":
                # One class lookup for the whole sequence (e.g. one RowClass per sheet row).
                cls = _resolve(node["c"], Enum)
                members = [cls(_from_node(item)) for item in node["v"]]
                if node["k"] == "tuple":
                    return tuple(members)
                if node["k"] == "list":
                    return members
                raise SessionCodecError(f"unknown enum sequence kind {node['k']!r}")
            case "dcs":
                cls = _resolve(node["c"], type(None))
                columns = {name: _from_node(item) for name, item in node["f"].items()}
                lengths = {len(column) for column in columns.values()}
                if len(lengths) != 1 or not all(isinstance(c, list) for c in columns.values()):
                    raise SessionCodecError("malformed stored 'dcs' node")
                items = [cls(**dict(zip(columns, row, strict=True))) for row in zip(*columns.values())]
                if node["k"] == "tuple":
                    return tuple(items)
                if node["k"] == "list":
                    return items
                raise SessionCodecError(f"unknown dataclass sequence kind {node['k']!r}")
            case "dc":
                cls = _resolve(node["c"], type(None))
                return cls(**{name: _from_node(item) for name, item in node["f"].items()})
            case "tuple":
                return tuple(_from_node(item) for item in node["v"])
            case "list":
                return [_from_node(item) for item in node["v"]]
            case "set":
                return {_from_node(item) for item in node["v"]}
            case "frozenset":
                return frozenset(_from_node(item) for item in node["v"])
            case "dict":
                return {_from_node(k): _from_node(v) for k, v in node["v"]}
    except SessionCodecError:
        raise
    except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError) as error:
        raise SessionCodecError(f"malformed stored {kind!r} node") from error
    raise SessionCodecError(f"unknown stored node kind {kind!r}")


def encode(value: Any) -> str:
    return json.dumps(_to_node(value), ensure_ascii=False, separators=(",", ":"))


def decode(text: str, *, without: Collection[str] = ()) -> Any:
    """Restore a stored value.

    `without` names fields of the outermost dataclass to leave as None, so a caller that
    does not need a bulky one never pays for building it.
    """
    try:
        node = json.loads(text)
    except (TypeError, ValueError) as error:
        raise SessionCodecError("stored document is not valid JSON") from error
    if without and isinstance(node, dict) and isinstance(node.get("f"), dict):
        node["f"].update(dict.fromkeys(without))
    return _from_node(node)


_RAW_SCALARS = (type(None), bool, int, float, str)


def encode_rows(rows: Any) -> str:
    """Encode raw sheet rows compactly.

    A tuple of tuples (what the readers produce) becomes a JSON array of arrays in
    which None, bool, int, float and str cells are written raw and every other cell
    goes through the tagged node form. Anything that is not a tuple of tuples (a list
    row, a list of rows) is stored as a tagged node in its place, so the container
    kinds always come back exactly. A raw cell is never a JSON object and a tagged
    cell always is, which keeps the two apart.
    """
    if not isinstance(rows, tuple):
        return json.dumps(_to_node(rows), ensure_ascii=False, separators=(",", ":"))
    encoded = [
        [value if type(value) in _RAW_SCALARS else _to_node(value) for value in row]
        if isinstance(row, tuple)
        else _to_node(row)
        for row in rows
    ]
    return json.dumps(encoded, ensure_ascii=False, separators=(",", ":"))


def decode_rows(text: str) -> Any:
    try:
        node = json.loads(text)
    except (TypeError, ValueError) as error:
        raise SessionCodecError("stored rows are not valid JSON") from error
    if not isinstance(node, list):
        return _from_node(node)  # a tagged container: the rows were not a tuple
    return tuple(
        tuple(_from_node(cell) if isinstance(cell, dict) else cell for cell in row)
        if isinstance(row, list)
        else _from_node(row)
        for row in node
    )
