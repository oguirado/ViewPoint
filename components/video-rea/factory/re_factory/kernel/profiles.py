# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded JSON and explicit digest domains for RE factory records."""

import hashlib
import json
import math
import re
import stat
from dataclasses import dataclass
from pathlib import Path

MAX_JSON_BYTES = 16 * 2**20
MAX_JSON_DEPTH = 128
_METHODS = {
    "S": frozenset({"sha256_strict"}),
    "R": frozenset({"sha256_rea_pin", "sha256_rea_raw_pin", "sha256_jcs"}),
    "M": frozenset({"sha256_file"}),
}
_SHA256 = re.compile(r"[0-9a-f]{64}")


class KernelError(ValueError):
    """Contract refusal with a machine-readable reason and exit code."""

    def __init__(self, code, path="$", *, rc=2):
        self.code = code
        self.path = path
        self.rc = rc
        super().__init__(f"{code}: {path}")


def is_sha256(value):
    return type(value) is str and _SHA256.fullmatch(value) is not None


def check_digest_method(profile, digest_method):
    if type(profile) is not str or profile not in _METHODS:
        raise KernelError("unknown_profile", "$/profile")
    if type(digest_method) is not str or digest_method not in _METHODS[profile]:
        raise KernelError("digest_method_mismatch", "$/digest_method")


@dataclass(frozen=True, eq=False)
class Digest:
    """An SHA-256 value with its required comparison domain."""

    profile: str
    digest_method: str
    sha256: str

    def __post_init__(self):
        check_digest_method(self.profile, self.digest_method)
        if not is_sha256(self.sha256):
            raise KernelError("invalid_digest", "$/sha256")

    def __eq__(self, other):
        if not isinstance(other, Digest):
            raise KernelError("untagged_digest")
        if self.profile != other.profile:
            raise KernelError("cross_profile_digest")
        if self.digest_method != other.digest_method:
            raise KernelError("digest_method_mismatch")
        return self.sha256 == other.sha256

    __hash__ = None

    def as_record(self):
        return {"profile": self.profile, "digest_method": self.digest_method, "sha256": self.sha256}


def verify_digest(actual, expected):
    if not isinstance(actual, Digest) or not isinstance(expected, Digest):
        raise KernelError("untagged_digest")
    if actual != expected:
        raise KernelError("pin_mismatch", "$/sha256", rc=5)
    return actual


def pointer(path, key):
    return path + "/" + str(key).replace("~", "~0").replace("/", "~1")


def _check_json(value, profile, path, depth, active):
    if depth > MAX_JSON_DEPTH:
        raise KernelError("depth_limit", path)
    kind = type(value)
    if value is None or kind in (int, bool):
        return
    if kind is str:
        try:
            value.encode("utf-8")
        except UnicodeError as error:
            raise KernelError("invalid_utf8", path) from error
        return
    if kind is float:
        if not math.isfinite(value):
            raise KernelError("non_finite_number", path)
        if profile == "S":
            raise KernelError("non_integer_number", path)
        return
    if kind not in (list, dict) or id(value) in active:
        raise KernelError("schema_mismatch", path)
    active.add(id(value))
    try:
        if kind is dict:
            for key, item in value.items():
                if type(key) is not str:
                    raise KernelError("schema_mismatch", path)
                _check_json(key, profile, path, depth, active)
                _check_json(item, profile, pointer(path, key), depth + 1, active)
        else:
            for index, item in enumerate(value):
                _check_json(item, profile, pointer(path, index), depth + 1, active)
    finally:
        active.remove(id(value))


def check_json(value, profile):
    if profile not in ("S", "R"):
        raise KernelError("json_profile_required", "$/profile")
    _check_json(value, profile, "$", 0, set())


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise KernelError("duplicate_json_key", pointer("$", key))
        result[key] = value
    return result


def _non_finite(_token):
    raise KernelError("non_finite_number")


def _reject_float(token):
    if not math.isfinite(float(token)):
        raise KernelError("non_finite_number")
    raise KernelError("non_integer_number")


def decode_json(raw, *, profile):
    """Read one UTF-8 JSON record in the specified structured profile."""
    if profile not in ("S", "R"):
        raise KernelError("json_profile_required", "$/profile")
    if type(raw) is not bytes:
        raise KernelError("invalid_json")
    if len(raw) > MAX_JSON_BYTES:
        raise KernelError("json_size_limit")
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_float=_reject_float if profile == "S" else float,
            parse_constant=_non_finite,
        )
    except KernelError:
        raise
    except RecursionError as error:
        raise KernelError("depth_limit") from error
    except (UnicodeError, ValueError) as error:
        raise KernelError("invalid_json") from error
    check_json(value, profile)
    return value


def load_json(path, *, profile):
    """Enforce the byte limit on the read itself."""
    if profile not in ("S", "R"):
        raise KernelError("json_profile_required", "$/profile")
    try:
        with Path(path).open("rb") as source:
            raw = source.read(MAX_JSON_BYTES + 1)
    except OSError as error:
        raise KernelError("file_read_error", str(path)) from error
    return decode_json(raw, profile=profile)


def canonical_s(value):
    check_json(value, "S")
    try:
        return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    except (ValueError, UnicodeError) as error:
        raise KernelError("schema_mismatch") from error


def sha256_strict(value):
    return Digest("S", "sha256_strict", hashlib.sha256(canonical_s(value)).hexdigest())


def sha256_rea_pin(value):
    from contracts.pins import canonical_digest

    check_json(value, "R")
    try:
        return Digest("R", "sha256_rea_pin", canonical_digest(value))
    except KernelError:
        raise
    except ValueError as error:
        raise KernelError("schema_mismatch") from error


def sha256_rea_raw_pin(path):
    """Hash a named regular file for a raw REA pin, before any decoding."""
    path = Path(path).absolute()
    try:
        if path != path.resolve(strict=True) or not stat.S_ISREG(path.lstat().st_mode):
            raise KernelError("unsafe_file", str(path))
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
    except (OSError, RuntimeError) as error:
        raise KernelError("file_read_error", str(path)) from error
    return Digest("R", "sha256_rea_raw_pin", digest)


def sha256_jcs(value):
    from slot_host.projections.schema import PublicationError, digest

    check_json(value, "R")
    try:
        return Digest("R", "sha256_jcs", digest(value))
    except PublicationError as error:
        raise KernelError("schema_mismatch") from error


def verify_medicion_seal(path, expected, *, value_id=None, expected_value_id=None):
    """Hash opaque seal bytes and, when provided, check both out-of-band IDs."""
    if not isinstance(expected, Digest):
        raise KernelError("untagged_digest")
    if expected.profile != "M":
        raise KernelError("cross_profile_digest")
    if value_id is not None or expected_value_id is not None:
        if any(type(identifier) is not str or not identifier.strip()
               for identifier in (value_id, expected_value_id)):
            raise KernelError("invalid_value_id", "$/value_id")
        if value_id != expected_value_id:
            raise KernelError("value_id_mismatch", "$/value_id", rc=5)
    digest = hashlib.sha256()
    try:
        with Path(path).open("rb") as source:
            for chunk in iter(lambda: source.read(2**20), b""):
                digest.update(chunk)
    except OSError as error:
        raise KernelError("file_read_error", str(path)) from error
    return verify_digest(Digest("M", "sha256_file", digest.hexdigest()), expected)


def validate_rea(value, schema, *, registry):
    """Use REA's Draft 2020-12 implementation with an explicitly offline registry."""
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError, ValidationError
    from referencing import Registry
    from referencing.exceptions import Unresolvable

    check_json(value, "R")
    check_json(schema, "R")
    if not isinstance(registry, Registry):
        raise KernelError("invalid_schema_registry")
    offline = Registry().with_resources((uri, registry[uri]) for uri in registry)
    try:
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema, registry=offline).validate(value)
    except ValidationError as error:
        raise KernelError("schema_mismatch", error.json_path) from error
    except (SchemaError, Unresolvable, RecursionError) as error:
        raise KernelError("invalid_schema") from error
