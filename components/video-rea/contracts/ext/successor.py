# SPDX-License-Identifier: AGPL-3.0-only
"""Explicitly pinned, synthetic-only REA joint exchange generations."""

from copy import deepcopy
from pathlib import Path
from types import MappingProxyType

GEN = "6deabcc80b13c15c792858fb62c36a103bbf84d40691e32bc755785f12cd4d35"
HISTORICAL_FIXTURE_GENERATION = "03fe9862f4a32603d26c41646fd3ad4d9970dca21917b81f19fff80f3f287359"
PUBLISHED_PORTABLE_FIXTURE_GENERATION = "9364980e6af23d9eb998374a22d7904438291081217deddbd7112091153f8070"
# The strict portable generation predates the canonical model and emit bodies.
PORTABLE_FIXTURE_GENERATION = "152d165f87e6dbcb4890235dc852fdb1056870824862e7d1d27019f3331e8a7d"
CANONICAL_CODEFACTS_FIXTURE_GENERATION = "82c107dabcb6b2fbebd73fef83ce54864cfe5b8731f5aeedad8ea7dd74f56a91"
FIXTURE_GENERATION = CANONICAL_CODEFACTS_FIXTURE_GENERATION
REQUEST = "urn:rea.slot_request:v2"
RESULT = "urn:rea.slot_result:v2"
PROVIDER = "urn:rea.provider:v2"
PROVIDER_RECORD = "rea.provider/v2"
_REQUEST_PIN = "48d99182552c07077a53ac95d5b759ca390f72c3087146a99152959991c59057"
_RESULT_PIN = "9ebda8d8791c02e4c14c2be1fa557818cc76ef3eb701fb8e6d87445f87cdebd0"
_PUBLISHED_PORTABLE_REQUEST_PIN = "40abca083407ee620e37fbfc54209c2229228f5a084f606a0058ba0ee4464bd2"
_PUBLISHED_PORTABLE_RESULT_PIN = "e868d82f94052899ffc129ce48d5a6f19072bbafde263484468ab6be9c54ddcc"
_PORTABLE_REQUEST_PIN = "1cb1c8b9a104a5774643f54feeebf05c66ac0e936caacdd7d1ec287bf29e1718"
_PORTABLE_RESULT_PIN = "db437cdf37dba7ee8533a2e1c96738268ac83ae5564454525ab76c39a6bf928d"
MANIFEST = "https://viewpoint.local/contracts/rea/rea.slot_manifest_v2.schema.json"
PROFILE = "external_process"
COMPATIBILITY = "explicit_new_binding_and_pins"
_COMPONENT = Path(__file__).resolve().parents[2]
_PIN_FILE = Path("contracts/ext/Q1_EXCHANGE_PINS.json")
_PORTABLE_PIN_FILE = _PIN_FILE.with_name("Q1_EXCHANGE_PORTABLE_PINS.json")
_PUBLISHED_PORTABLE_PIN_FILE = _PIN_FILE.with_name("Q1_EXCHANGE_PUBLISHED_PORTABLE_PINS.json")
_CANONICAL_CODEFACTS_PIN_FILE = _PIN_FILE.with_name("Q1_EXCHANGE_CANONICAL_CODEFACTS_PINS.json")
_CANDIDATE = Path("factory/re_factory/exchange_candidate")
_SOURCES = {
    PROVIDER: _CANDIDATE / "schemas/rea.provider_v2.schema.json",
    REQUEST: _CANDIDATE / "schemas/rea.slot_request_v2.schema.json",
    RESULT: _CANDIDATE / "schemas/rea.slot_result_v2.schema.json",
    MANIFEST: Path("contracts/manifest/rea.slot_manifest_v2.schema.json"),
}
_COMPAT_SOURCE = _CANDIDATE / "compatibility.json"
# The two engines agree on the empty suffix check, including after line terminators.
_DIGEST_PATTERN = r"^[0-9a-f]{64}(?![\s\S])"
_REF_PATH = r"^fixture/[a-zA-Z0-9_-]+[.][a-z0-9]+(?![\s\S])"
_PUBLISHED_DIGEST_PATTERN = "^[0-9a-f]{64}$"
_HISTORICAL_REF_PATH = r"^fixture/[a-zA-Z0-9_-]+[.][a-z0-9]+\Z"
_GENERATIONS = {
    HISTORICAL_FIXTURE_GENERATION: (
        _PIN_FILE, _HISTORICAL_REF_PATH, _PUBLISHED_DIGEST_PATTERN, _REQUEST_PIN, _RESULT_PIN,
    ),
    PUBLISHED_PORTABLE_FIXTURE_GENERATION: (
        _PUBLISHED_PORTABLE_PIN_FILE, _REF_PATH, _PUBLISHED_DIGEST_PATTERN,
        _PUBLISHED_PORTABLE_REQUEST_PIN, _PUBLISHED_PORTABLE_RESULT_PIN,
    ),
    PORTABLE_FIXTURE_GENERATION: (
        _PORTABLE_PIN_FILE, _REF_PATH, _DIGEST_PATTERN, _PORTABLE_REQUEST_PIN, _PORTABLE_RESULT_PIN,
    ),
    CANONICAL_CODEFACTS_FIXTURE_GENERATION: (
        _CANONICAL_CODEFACTS_PIN_FILE, _REF_PATH, _DIGEST_PATTERN, _PORTABLE_REQUEST_PIN, _PORTABLE_RESULT_PIN,
    ),
}
_JOB = ("lift_job", "re.lift.job/v1")
_IMAGE = ("lift_image", "re.lift.image/v1")
_TRACE = ("trace_manifest", "re.trace/v1")
_CASES = ("case_manifest", "re.lift.cases/v1")
_DECODE = ("lift_manifest", "re.lift.decode/v1")
_IR = ("lift_manifest", "re.lift.ir/v1")
_EFFECTS = ("lift_manifest", "re.lift.effects/v1")
_FACTS = ("codefacts", "re.codefacts/v1")
_GTIRB = ("lift_structure", "vp.artifact_ref/v1")
_CLAIM = ("claim", "re.claim/v1")


class SelectionError(ValueError):
    """The exchange generation or exact selector could not be verified."""


# Each row has a role, required inputs in addition to lift_job, optional inputs,
# required outputs, and optional outputs. Emit's claims are counted by the job.
OPERATIONS = MappingProxyType({
    "load": ("binary_ingest", (("authored_build", None),), (_TRACE,), (_IMAGE,), ()),
    "decode": ("binary_lift", (_IMAGE,), (), (_DECODE,), ()),
    "lift": ("binary_lift", (_IMAGE, _DECODE), (), (_IR, _EFFECTS), ()),
    "opt": ("binary_lift", (_IR,), (_CASES,), (_IR, ("lift_manifest", "re.lift.opt/v1")), ()),
    "eval": ("binary_lift", (_IR, _CASES), (), (("lift_manifest", "re.lift.pred/v1"),), ()),
    "model": ("binary_model", (_IMAGE, _IR, _EFFECTS), (_TRACE,), (_FACTS,), (_GTIRB,)),
    "emit": ("binary_model", (_IR, _FACTS), (), (("lift_emit", "re.lift.emit/v1"),), (_CLAIM,)),
})
_ROLES = frozenset(operation[0] for operation in OPERATIONS.values())


def operation_scoped(operation_id, *selectors):
    """Recognize the joint branch even if a caller substitutes a role selector."""
    return (type(operation_id) is str and operation_id in OPERATIONS) or any(
        type(selector) is str and "&operation=" in selector for selector in selectors
    )


def fixture_exchange_pins(request_pin, result_pin):
    """Recognize a fixture schema pin even if the binding uses an ordinary verb."""
    return any(request_pin == expected_request or result_pin == expected_result
               for _, _, _, expected_request, expected_result in _GENERATIONS.values())


def _closed(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def _rows(required, optional, *, path_pattern, digest_pattern, allow_claims=False):
    def discriminator(key):
        role, record_schema = key
        return {"required": ["role", "record_schema"],
                "properties": {"role": {"const": role}, "record_schema": {"const": record_schema}}}

    keys = required + optional
    return {
        "type": "array", "uniqueItems": True,
        "items": {**_closed({
            "role": {"type": "string"}, "record_schema": {"type": ["string", "null"]},
            "sha256": {"type": "string", "pattern": digest_pattern},
            "path": {"type": "string", "pattern": path_pattern},
            "media_type": {"type": "string", "minLength": 1},
        }), "oneOf": [discriminator(key) for key in keys]},
        "allOf": [
            {"contains": discriminator(key), "minContains": int(key in required), "maxContains": 1}
            for key in keys if not (allow_claims and key == _CLAIM)
        ],
    }


def _build_schemas(sources, *, path_pattern=_REF_PATH, digest_pattern=_DIGEST_PATTERN):
    schemas = deepcopy(sources)
    request_branches = schemas[REQUEST]["allOf"]
    seed_params = next(branch["then"]["properties"]["params"] for branch in request_branches
                       if branch["if"]["properties"].get("slot", {}).get("const") == "binary_lift")
    attachment_patterns = {"path_pattern": path_pattern, "digest_pattern": digest_pattern}
    for uri in (REQUEST, RESULT):
        schema = schemas[uri]
        branches = schema["allOf"]
        schema["allOf"] = [branch for branch in branches
                           if branch["if"]["properties"].get("slot", {}).get("const") not in _ROLES]
        permitted_ops = []
        for op, (role, inputs, optional_inputs, outputs, optional_outputs) in OPERATIONS.items():
            identity = {"required": ["slot", "binding"], "properties": {
                "slot": {"const": role},
                "binding": {"required": ["operation_id"], "properties": {"operation_id": {"const": op}}},
            }}
            permitted_ops.append(identity)
            if uri == REQUEST:
                rules = {"properties": {"inputs": _rows((_JOB, *inputs), optional_inputs, **attachment_patterns),
                                        "params": seed_params}}
            else:
                allow_claims = op == "emit"
                rules = {
                    "required": ["residuals"],
                    "properties": {"outputs": _rows((), outputs + optional_outputs, allow_claims=allow_claims,
                                                    **attachment_patterns)},
                    "if": {"properties": {"status": {"const": "OK"}}},
                    "then": {"properties": {"outputs": _rows(outputs, optional_outputs, allow_claims=allow_claims,
                                                             **attachment_patterns)},
                             "required": ["evidence_page"]},
                }
            schema["allOf"].append({"if": identity, "then": rules})
        schema["allOf"].append({
            "if": {"required": ["slot"], "properties": {"slot": {"enum": sorted(_ROLES)}}},
            "then": {"oneOf": permitted_ops},
        })
    operation = schemas[MANIFEST]["$defs"]["operation"]["properties"]
    for field in ("input_ref", "output_ref"):
        operation[field]["pattern"] = operation[field]["pattern"][:-1] + "(&operation=[a-z_]+)?$"
    return schemas


class FixtureExchange:
    """Open one generation using a separately provided expected pin."""

    def __init__(self, expected_generation, *, component=_COMPONENT):
        from .verify import Catalog, ContractError, decode, read_file
        from slot_host.projections.schema import digest

        if type(expected_generation) is not str or expected_generation not in _GENERATIONS:
            raise SelectionError("STALE_EXCHANGE_GENERATION: explicit fixture generation required")
        pin_file, path_pattern, digest_pattern, request_pin, result_pin = _GENERATIONS[expected_generation]
        try:
            pins = decode(read_file(component / pin_file, "STALE_EXCHANGE_GENERATION", expected_generation))
            if (pins["scope"] != "offline_fixture" or pins["legacy_generation"] != GEN
                    or pins["schema"] != "rea.q1_exchange_pins/v1"):
                raise SelectionError("invalid fixture exchange pin set")
            catalog = Catalog(component, GEN)
            sources = {uri: decode(read_file(component / path, "SUCCESSOR_PIN", pins["sources"][str(path)]))
                       for uri, path in _SOURCES.items()}
            self._compatibility = decode(read_file(component / _COMPAT_SOURCE, "SUCCESSOR_PIN",
                                                   pins["sources"][str(_COMPAT_SOURCE)]))
            schemas = _build_schemas(sources, path_pattern=path_pattern, digest_pattern=digest_pattern)
            if ({uri: digest(schema) for uri, schema in schemas.items()} != pins["schemas"]
                    or (pins["schemas"][REQUEST], pins["schemas"][RESULT]) != (request_pin, result_pin)):
                raise SelectionError("SUCCESSOR_PIN: compiled schema digest differs")
            self.codefacts_pins = None
            if expected_generation == CANONICAL_CODEFACTS_FIXTURE_GENERATION:
                facts = pins["codefacts"]
                if (facts["schema"], facts["profile"], facts["fixture"]) != (_FACTS[1], "S", "b2uf/equal-content"):
                    raise SelectionError("SUCCESSOR_PIN: wrong canonical codefacts contract")
                self.codefacts_pins = MappingProxyType(facts)
            self._registry = {uri: catalog.registry.contents(uri) for uri in catalog.registry}
            self._registry.update(schemas)
        except (ContractError, KeyError, TypeError) as error:
            raise SelectionError(str(error)) from error
        self.generation = expected_generation
        self.schema_digests = MappingProxyType(pins["schemas"])

    def registry(self, additional=None):
        from slot_host.projections.schema import jcs_bytes

        additional = additional or {}
        for ref in self._registry.keys() & additional.keys():
            if jcs_bytes(additional[ref]) != jcs_bytes(self._registry[ref]):
                raise SelectionError(f"STALE_EXCHANGE_GENERATION: substituted resource {ref}")
        return deepcopy({**additional, **self._registry})

    def selectors(self, role, operation_id, profile):
        expected = OPERATIONS.get(operation_id)
        if expected is None or (role, profile) != (expected[0], PROFILE):
            raise SelectionError("EXCHANGE_SELECTOR_MISMATCH: exact role, operation and profile required")
        suffix = f"#slot={role}&operation={operation_id}"
        return REQUEST + suffix, RESULT + suffix

    def select(self, role, operation_id, profile, *, verified_origin):
        if verified_origin != "fixture":
            raise SelectionError("LIVE_EXECUTION_PARKED: verified fixture origin required")
        return self.selectors(role, operation_id, profile)

    def compatibility(self):
        matrix = deepcopy(self._compatibility)
        for op, (role, inputs, optional_inputs, outputs, optional_outputs) in OPERATIONS.items():
            entry = matrix.setdefault(role, {"operations": [], "v2": {},
                                             "compatibility": COMPATIBILITY})
            entry["operations"].append(op)
            request, result = self.selectors(role, op, PROFILE)
            entry.setdefault("v1", {
                "provider": "rea.provider/v1",
                "request": f"urn:rea.slot_request:v1#slot={role}",
                "result": f"urn:rea.slot_result:v1#slot={role}",
                "execution_profile": "offline_fixture",
            })
            entry["v2"][op] = {
                "provider": PROVIDER_RECORD, "request": request, "result": result,
                "execution_profile": PROFILE, "inputs": (_JOB, *inputs),
                "optional_inputs": optional_inputs, "outputs": outputs,
                "optional_outputs": tuple(row for row in optional_outputs if row != _CLAIM),
            }
            if op == "emit":
                entry["v2"][op]["per_function_outputs"] = (_CLAIM,)
        return matrix
