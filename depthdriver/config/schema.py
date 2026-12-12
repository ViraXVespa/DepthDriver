"""A small JSON Schema subset validator, so DepthDriver needs no extra package.

Supports: type, enum, const, pattern, required, properties, additionalProperties, propertyNames,
minProperties, items, minItems, minimum, maximum, anyOf, $ref to #/$defs/... . Enough for the schemas/ folder.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from depthdriver import shared

SCHEMAS = shared("schemas")
_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


@lru_cache(maxsize=None)
def schema(name: str) -> dict:
    return json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))


def _is(value: object, kind: str) -> bool:
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[kind])


def _check(value: object, sch: dict, root: dict, where: str, out: list[str]) -> None:
    if "$ref" in sch:
        ref = sch["$ref"]
        node: object = root
        for part in ref.lstrip("#/").split("/"):
            node = node[part]  # type: ignore[index]
        _check(value, node, root, where, out)  # type: ignore[arg-type]
        return
    if "anyOf" in sch:
        closest: list[str] | None = None
        closest_rank: tuple[int, int] | None = None
        for option in sch["anyOf"]:
            trial: list[str] = []
            _check(value, option, root, where, trial)
            if not trial:
                break
            # The closest shape is the one validation got furthest into
            # the value with — its problems sit deepest — because a shape
            # that shares the value's keys fails late and long, while a
            # shape missing them fails at once, shallow and short. Ties
            # go to the shape with the fewest problems.
            rank = (max(len(err.split(": ", 1)[0]) for err in trial), -len(trial))
            if closest_rank is None or rank > closest_rank:
                closest, closest_rank = trial, rank
        else:
            out.append(f"{where}: does not match any allowed shape")
            if closest:
                out.append(f"{where}: the closest allowed shape fails with:")
                out.extend(closest)
            return
    kinds = sch.get("type")
    if kinds:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if not any(_is(value, k) for k in kinds):
            out.append(f"{where}: should be {' or '.join(kinds)}, got {type(value).__name__}")
            return
    if "const" in sch and value != sch["const"]:
        out.append(f"{where}: must be {sch['const']!r}")
    if "enum" in sch and value not in sch["enum"]:
        out.append(f"{where}: {value!r} is not one of {sch['enum']}")
    if isinstance(value, str) and "pattern" in sch and not re.search(sch["pattern"], value):
        out.append(f"{where}: {value!r} does not match {sch['pattern']}")
    if _is(value, "number"):
        if "minimum" in sch and value < sch["minimum"]:  # type: ignore[operator]
            out.append(f"{where}: below {sch['minimum']}")
        if "maximum" in sch and value > sch["maximum"]:  # type: ignore[operator]
            out.append(f"{where}: above {sch['maximum']}")
    if isinstance(value, dict):
        if "minProperties" in sch and len(value) < sch["minProperties"]:
            out.append(f"{where}: has {len(value)} properties, needs at least {sch['minProperties']}")
        for key in sch.get("required", []):
            if key not in value:
                out.append(f"{where}: missing {key}")
        if "propertyNames" in sch:
            for key in value:
                _check(key, sch["propertyNames"], root, f"{where} key {key!r}", out)
        props = sch.get("properties", {})
        extra = sch.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                _check(item, props[key], root, f"{where}.{key}", out)
            elif extra is False:
                out.append(f"{where}: unknown key {key}")
            elif isinstance(extra, dict):
                _check(item, extra, root, f"{where}.{key}", out)
    if isinstance(value, list):
        if "minItems" in sch and len(value) < sch["minItems"]:
            out.append(f"{where}: needs at least {sch['minItems']} item(s)")
        if "items" in sch:
            for i, item in enumerate(value):
                _check(item, sch["items"], root, f"{where}[{i}]", out)


def validate(value: object, name: str, where: str = "") -> list[str]:
    sch = schema(name)
    out: list[str] = []
    _check(value, sch, sch, where or name, out)
    return out
