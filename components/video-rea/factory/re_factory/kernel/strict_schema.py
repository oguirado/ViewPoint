# SPDX-License-Identifier: AGPL-3.0-only
"""The asset factory's closed JSON Schema subset, for Profile S only.

The schema checks are adapted from asset_factory/core.py at
a06f8333b56a6dfdfbd8350b80ffe9e891d6469e [CITED].
"""

from .profiles import MAX_JSON_DEPTH, KernelError, canonical_s, check_json, pointer

_KEYWORDS = frozenset(("$schema", "$id", "$ref", "$defs", "type", "const", "enum",
                       "required", "properties", "additionalProperties", "items", "minItems", "oneOf"))
_TYPES = {"null": type(None), "boolean": bool, "integer": int, "string": str,
          "array": list, "object": dict}


def _resolve_ref(root, ref):
    if type(ref) is not str or not (ref == "#" or ref.startswith("#/")):
        raise KernelError("schema_mismatch", "$ref")
    node = root
    if ref == "#":
        return node
    for part in ref[2:].split("/"):
        # Only JSON Pointer escaping is accepted; no URI/network resolution.
        if "~" in part.replace("~0", "").replace("~1", ""):
            raise KernelError("schema_mismatch", ref)
        key = part.replace("~1", "/").replace("~0", "~")
        try:
            if type(node) is list:
                if not key.isascii() or not key.isdecimal() or str(int(key)) != key:
                    raise KeyError(key)
                node = node[int(key)]
            else:
                node = node[key]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise KernelError("schema_mismatch", ref) from exc
    if type(node) is not dict:
        raise KernelError("schema_mismatch", ref)
    return node


def _preflight(node, root, seen, depth=0):
    if depth > MAX_JSON_DEPTH or type(node) is not dict:
        raise KernelError("schema_mismatch", "$schema")
    if id(node) in seen:
        return
    seen.add(id(node))
    if set(node) - _KEYWORDS:
        raise KernelError("schema_mismatch", "$schema")
    for key in ("$schema", "$id"):
        if key in node and (type(node[key]) is not str or not node[key]):
            raise KernelError("schema_mismatch", key)
    if "$ref" in node:
        _preflight(_resolve_ref(root, node["$ref"]), root, seen, depth + 1)
    if "type" in node:
        types = node["type"] if type(node["type"]) is list else [node["type"]]
        if not types or any(type(t) is not str or t not in _TYPES for t in types):
            raise KernelError("schema_mismatch", "$schema/type")
        if len(set(types)) != len(types):
            raise KernelError("schema_mismatch", "$schema/type")
    for key in ("properties", "$defs"):
        if key in node:
            if type(node[key]) is not dict:
                raise KernelError("schema_mismatch", "$schema/" + key)
            for child in node[key].values():
                _preflight(child, root, seen, depth + 1)
    if "required" in node:
        required = node["required"]
        if (type(required) is not list or any(type(k) is not str for k in required)
                or len(set(required)) != len(required)):
            raise KernelError("schema_mismatch", "$schema/required")
    if "enum" in node:
        values = node["enum"]
        if (type(values) is not list or not values
                or len({canonical_s(v) for v in values}) != len(values)):
            raise KernelError("schema_mismatch", "$schema/enum")
    if "minItems" in node and (type(node["minItems"]) is not int or node["minItems"] < 0):
        raise KernelError("schema_mismatch", "$schema/minItems")
    if "additionalProperties" in node:
        ap = node["additionalProperties"]
        if type(ap) is not bool:
            _preflight(ap, root, seen, depth + 1)
    if "items" in node:
        _preflight(node["items"], root, seen, depth + 1)
    if "oneOf" in node:
        if type(node["oneOf"]) is not list or not node["oneOf"]:
            raise KernelError("schema_mismatch", "$schema/oneOf")
        for child in node["oneOf"]:
            _preflight(child, root, seen, depth + 1)


def _matches(value, node, root, path, active, depth):
    pair = (id(value), id(node))
    if depth > MAX_JSON_DEPTH or pair in active:
        raise KernelError("schema_mismatch", path)
    active.add(pair)
    try:
        if "$ref" in node:
            _matches(value, _resolve_ref(root, node["$ref"]), root, path, active, depth + 1)
        if "type" in node:
            types = node["type"] if type(node["type"]) is list else [node["type"]]
            if not any(type(value) is _TYPES[t] for t in types):
                code = "non_integer_number" if type(value) is bool and "integer" in types else "schema_mismatch"
                raise KernelError(code, path)
        if "const" in node and canonical_s(value) != canonical_s(node["const"]):
            raise KernelError("schema_mismatch", path)
        if "enum" in node and not any(canonical_s(value) == canonical_s(v) for v in node["enum"]):
            raise KernelError("schema_mismatch", path)
        if "oneOf" in node:
            matches = 0
            for child in node["oneOf"]:
                try:
                    _matches(value, child, root, path, active, depth + 1)
                except KernelError:
                    continue
                matches += 1
            if matches != 1:
                raise KernelError("schema_mismatch", path)
        if type(value) is dict:
            for key in node.get("required", []):
                if key not in value:
                    raise KernelError("missing_required", pointer(path, key))
            properties = node.get("properties", {})
            for key, child in value.items():
                if key in properties:
                    _matches(child, properties[key], root, pointer(path, key), active, depth + 1)
                else:
                    extra = node.get("additionalProperties", True)
                    if extra is False:
                        raise KernelError("unknown_property", pointer(path, key))
                    if type(extra) is dict:
                        _matches(child, extra, root, pointer(path, key), active, depth + 1)
        if type(value) is list:
            if len(value) < node.get("minItems", 0):
                raise KernelError("schema_mismatch", path)
            if "items" in node:
                for index, child in enumerate(value):
                    _matches(child, node["items"], root, pointer(path, index), active, depth + 1)
    finally:
        active.remove(pair)


def validate_strict(payload: object, schema: dict) -> None:
    check_json(schema, "S")
    _preflight(schema, schema, set())
    check_json(payload, "S")
    _matches(payload, schema, schema, "$", set(), 0)
