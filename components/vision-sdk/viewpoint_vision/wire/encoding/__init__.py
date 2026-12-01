# SPDX-License-Identifier: AGPL-3.0-only
"""Strict UTF-8 JSON decoding and RFC 8785 bytes for Vision SDK wire values."""

import hashlib
import json
import math
from json.encoder import encode_basestring

__all__ = ("CanonicalJSONError", "strict_loads", "canonical_bytes", "canonical_sha256")

_BINARY64_INTEGER_LIMIT = 1 << 53
_BINARY64_MAX_INTEGER_DIGITS = 309


class CanonicalJSONError(ValueError):
    """A wire value outside the canonical JSON domain."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _integer_as_binary64(value: int) -> float:
    try:
        converted = float(value)
    except OverflowError as error:
        raise CanonicalJSONError("number_range", "Integer overflows binary64.") from error
    if int(converted) != value:
        raise CanonicalJSONError("integer_precision", "Integer is inexact in binary64.")
    return converted


def _parse_integer(token: str) -> int:
    # The largest finite binary64 integer has 309 decimal digits. Reject
    # longer tokens before passing them to Python's integer parser.
    if len(token) - token.startswith("-") > _BINARY64_MAX_INTEGER_DIGITS:
        raise CanonicalJSONError("number_range", "Integer overflows binary64.")
    value = int(token)
    if abs(value) >= _BINARY64_INTEGER_LIMIT:
        _integer_as_binary64(value)
    return value


def _require_finite(value: float) -> None:
    if not math.isfinite(value):
        raise CanonicalJSONError("nonfinite_number", "JSON numbers must be finite.")


def _parse_float(token: str) -> float:
    value = float(token)
    _require_finite(value)
    return value


def _reject_constant(_token: str) -> None:
    raise CanonicalJSONError("nonfinite_number", "JSON numbers must be finite.")


def _object_from_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = set()
    for key, _ in pairs:
        if key in keys:
            raise CanonicalJSONError("duplicate_key", "Duplicate JSON object key.")
        keys.add(key)
    return dict(pairs)


def _check_strings(value: object) -> None:
    # json.loads accepts escaped lone surrogates even with strict=True.
    if type(value) is str:
        value.encode("utf-8")
    elif type(value) is list:
        for item in value:
            _check_strings(item)
    elif type(value) is dict:
        for key, item in value.items():
            key.encode("utf-8")
            _check_strings(item)


def strict_loads(data: bytes) -> object:
    """Decode JSON bytes with unique keys, Unicode scalars and finite binary64 numbers.

    Integer tokens must be exactly representable. Fractional and exponent
    tokens are rounded to binary64 by the JSON number parser.
    """
    if type(data) is not bytes:
        raise CanonicalJSONError("invalid_input_type", "Expected UTF-8 JSON bytes.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CanonicalJSONError("invalid_utf8", "Invalid UTF-8 JSON input.") from error
    try:
        value = json.loads(
            text,
            object_pairs_hook=_object_from_pairs,
            parse_int=_parse_integer,
            parse_float=_parse_float,
            parse_constant=_reject_constant,
        )
        _check_strings(value)
    except json.JSONDecodeError as error:
        raise CanonicalJSONError("invalid_json", "Invalid JSON syntax.") from error
    except UnicodeEncodeError as error:
        raise CanonicalJSONError("lone_surrogate", "Unpaired surrogate in JSON string.") from error
    except RecursionError as error:
        raise CanonicalJSONError("nesting_limit", "JSON nesting exceeds the parser limit.") from error
    return value


def _number(value: int | float) -> str:
    if type(value) is int:
        if abs(value) < _BINARY64_INTEGER_LIMIT:
            return str(value)
        value = _integer_as_binary64(value)
    _require_finite(value)
    if value == 0:
        return "0"

    # repr supplies the shortest round-tripping binary64 significand.
    # Apply ECMAScript's placement of the decimal point and exponent.
    mantissa, _, exponent = repr(abs(value)).partition("e")
    whole, _, fraction = mantissa.partition(".")
    digits = whole + fraction
    significant = digits.lstrip("0")
    point = len(whole) + int(exponent or "0") - (len(digits) - len(significant))
    significant = significant.rstrip("0")

    if 0 < point <= 21:
        if point < len(significant):
            number = significant[:point] + "." + significant[point:]
        else:
            number = significant.ljust(point, "0")
    elif -6 < point <= 0:
        number = "0." + "0" * -point + significant
    else:
        coefficient = significant[0]
        if significant[1:]:
            coefficient += "." + significant[1:]
        number = f"{coefficient}e{point - 1:+d}"
    return "-" + number if value < 0 else number


def _serialize(value: object) -> str:
    kind = type(value)
    if kind is str:
        return encode_basestring(value)
    if value is None:
        return "null"
    if kind is bool:
        return "true" if value else "false"
    if kind in (int, float):
        return _number(value)
    if kind is list:
        return "[" + ",".join(_serialize(item) for item in value) + "]"
    if kind is dict:
        if any(type(key) is not str for key in value):
            raise CanonicalJSONError("invalid_value", "JSON object keys must be strings.")
        keys = sorted(value, key=lambda key: key.encode("utf-16-be"))
        members = (encode_basestring(key) + ":" + _serialize(value[key]) for key in keys)
        return "{" + ",".join(members) + "}"
    raise CanonicalJSONError("invalid_value", "Expected a JSON value.")


def canonical_bytes(value: object) -> bytes:
    """Return canonical UTF-8 bytes for a JSON value, with no trailing newline."""
    try:
        return _serialize(value).encode("utf-8")
    except UnicodeEncodeError as error:
        raise CanonicalJSONError("lone_surrogate", "Unpaired surrogate in JSON string.") from error
    except RecursionError as error:
        raise CanonicalJSONError("nesting_limit", "JSON nesting exceeds the encoder limit.") from error


def canonical_sha256(value: object) -> str:
    """Return the lowercase SHA-256 digest of the canonical bytes."""
    return hashlib.sha256(canonical_bytes(value)).hexdigest()
