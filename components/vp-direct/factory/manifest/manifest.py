"""Load the asset-factory contribution to the ViewPoint capability registry."""

import argparse
from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

from jsonschema import ValidationError


TOOL = "vp_factory_call"
CLI = "factory"
CAPABILITY = "vp.capability/v1"
MANIFEST = "vp.capability_manifest/v1"
REQUEST = "vp.control.req/v1"
REPLY = "vp.control.reply/v1"
SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"
REPO = SCHEMAS.parents[2]
ASSET_FACTORY = REPO / "components/asset-factory"
# The argument pin hashes canonical schema bytes. The discovery pin hashes
# the raw legacy capability document, whose embedded argument pin is different.
LEGACY_ARGS_SHA256 = "3e1b1779aad17f589ee9bab2835c60d0153f3be8d81eee95cdef147ebb461dcc"
LEGACY_DISCOVERY_SHA256 = "14411a0674f765f8eeca3d81dab392a3e16f3f3cad9a5c3561edc0a91674d93e"
LEGACY_OPS = frozenset({
    "af.generate", "af.matte", "af.repair", "af.lod", "af.uv_bake", "af.rig",
    "af.motion_from_video", "af.assemble", "af.render", "af.registry.resolve",
    "af.registry.put", "vqa3d.score", "vqa3d.gate", "af.publish", "af.lipsync",
})

_spec = spec_from_file_location("vp_factory_schema_validation", SCHEMAS / "validation.py")
_validation = module_from_spec(_spec)
_spec.loader.exec_module(_validation)
validate_contract = _validation.validate_contract
MODEL_OPS = _validation.FACTORY_MODEL_OPS


class ManifestError(ValueError):
    """The manifest cannot contribute a factory capability."""


def _validate_request(request):
    try:
        validate_contract(REQUEST, request)
    except ValidationError as exc:
        if _validation.unknown_factory_selector(request, exc):
            raise ManifestError("ARGS_SCHEMA_ABSENT") from exc
        raise


def _unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ManifestError(f"Duplicate JSON member: {name}")
        result[name] = value
    return result


def _reject_constant(value):
    raise ManifestError(f"Invalid JSON number: {value}")


def _schema(filename):
    return json.loads((SCHEMAS / filename).read_bytes())


@lru_cache(maxsize=1)
def _contracts():
    return (
        _schema("vp_factory_call.args_v1.schema.json"),
        _schema("vp.control.req_v1.schema.json"),
        _schema("vp.capability_v1.schema.json")["properties"]["risk_class"]["enum"],
        _schema("adapter_ops.json")[TOOL]["ops"],
    )


def _digest(value):
    return sha256(_validation.canonical_bytes(value)).hexdigest()


def _model_qualified(entry, verified_qualifications):
    """Return the selectors independently qualified for these exact weights."""
    model = entry.get("provider", {}).get("model")
    if model is None:
        return frozenset()
    qualification = model["qualification"]
    qualified = {op for op in MODEL_OPS.intersection(entry["ops"])
                 if (pin := _validation.factory_qualification_key(op, model)) is not None
                 and pin in verified_qualifications}
    if qualification["state"] == "runnable" and not qualified:
        qualification.update(state="unqualified", reason="Technical qualification is unverified")
    return qualified


def _row(op, declaration, frozen, qualified, *, legacy=False):
    policy = frozen[op]
    binding_sha256 = policy.get("binding_sha256")
    if binding_sha256 is not None and binding_sha256 != _validation.binding_digest(op, policy["binding"]):
        raise ManifestError(f"Invalid frozen binding digest for {op}")
    if declaration is not None:
        if (declaration["risk_class"] != policy["risk_class"]
                or declaration["operator_only"] != policy["operator_only"]):
            raise ManifestError(f"Manifest disagrees with frozen risk or authority for {op}")
        for field in ("args_schema_sha256", "reply_schema_sha256"):
            if declaration[field] != policy[field]:
                raise ManifestError(f"Manifest disagrees with frozen {field} for {op}")
        if legacy:
            if (declaration["supported"] or "binding_sha256" in declaration
                    or declaration["binding"] != {"kind": "none", "name": "", "source": None}):
                raise ManifestError(f"Legacy manifest must declare an unsupported binding for {op}")
        elif (declaration["binding"] != policy["binding"]
              or declaration.get("binding_sha256") != binding_sha256):
            raise ManifestError(f"Manifest disagrees with frozen binding or binding digest for {op}")
    row = {key: deepcopy(policy[key]) for key in (
        "supported", "operator_only", "risk_class", "args_schema_sha256",
        "reply_schema_sha256", "binding",
    )}
    if binding_sha256 is not None:
        row["binding_sha256"] = binding_sha256
    row["op"] = op
    row["supported"] = (
        not legacy
        and declaration is not None
        and declaration["supported"]
        and policy["supported"]
        and policy["binding"]["kind"] == "factory_cmd"
        and not policy.get("refusal_only", False)
        and qualified
    )
    return row


def _read_manifest(raw):
    document = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    if (not isinstance(document, dict) or document.get("schema") != MANIFEST
            or document.get("origin") != "factory"
            or not isinstance(document.get("capabilities"), list)):
        raise ManifestError(f"Expected a factory {MANIFEST} document")
    capabilities = document["capabilities"]
    for entry in capabilities:
        if not isinstance(entry, dict):
            raise ManifestError("Malformed factory capability")
    if len(capabilities) != 1:
        raise ManifestError(f"Expected one registry entry for {TOOL}")
    return capabilities[0]


def _registry_entry(entry, verified_qualifications, raw_digest):
    if (entry.get("tool"), entry.get("cli"), entry.get("json_op"), entry.get("origin")) != (
        TOOL, CLI, TOOL, "factory"
    ):
        raise ManifestError(f"Expected {TOOL}, {CLI}, and factory origin")
    if not isinstance(entry.get("supported"), bool):
        raise ManifestError("Capability support must be explicit")

    args, _, levels, frozen = _contracts()
    try:
        if (isinstance(entry.get("ops"), list) and all(isinstance(op, str) for op in entry["ops"])
                and set(entry["ops"]) - frozen.keys()):
            raise ManifestError("ARGS_SCHEMA_ABSENT")
        qualified = _model_qualified(entry, verified_qualifications)
        # Validate declaration shape before evaluating support. The effective
        # capability is validated again after admission policy is applied.
        submitted = deepcopy(entry)
        submitted["supported"] = False
        for row in submitted.get("op_table", ()):
            if row.get("supported") is True:
                row["supported"] = False
        validate_contract(CAPABILITY, submitted)
    except (AttributeError, KeyError, TypeError, ValidationError) as exc:
        raise ManifestError("Invalid factory capability") from exc

    args_digest = _digest(args)
    legacy = entry["args_schema_sha256"] == LEGACY_ARGS_SHA256 or raw_digest == LEGACY_DISCOVERY_SHA256
    if not legacy and entry["args_schema_sha256"] != args_digest:
        raise ManifestError("Factory argument schema digest mismatch")
    if not entry["ops"]:
        raise ManifestError("The factory operation list is empty")
    declarations = {row["op"]: row for row in entry.get("op_table", ())}
    if legacy:
        if entry["supported"] or not set(entry["ops"]) <= LEGACY_OPS:
            raise ManifestError("Legacy factory manifest is discovery-only")
        entry["args_schema_sha256"] = args_digest
        if raw_digest == LEGACY_DISCOVERY_SHA256:
            entry["ops"] = list(frozen)
    rows = [_row(op, declarations.get(op), frozen,
                 op in qualified or op not in MODEL_OPS, legacy=legacy)
            for op in entry["ops"]]
    entry["op_table"] = rows
    entry["supported"] = any(row["supported"] for row in rows)
    entry["operator_only"] = all(row["operator_only"] for row in rows)
    entry["risk_class"] = max((row["risk_class"] for row in rows), key=levels.index)
    validate_contract(CAPABILITY, entry)
    return entry


class FactoryManifest:
    """One validated snapshot for registry registration, discovery and offline preview."""

    def __init__(self, entry, evidence):
        self._entry = entry
        self._evidence = evidence
        self._rows = {row["op"]: row for row in entry["op_table"]}

    def registry_entry(self):
        """Pass this entry to the shared capability registry."""
        return deepcopy(self._entry)

    def tools_list(self):
        """MCP tool contribution with a flat inputSchema and manifest-only selectors."""
        return [{"name": TOOL, "inputSchema": _validation.mcp_input_schema(TOOL, self._rows)}]

    def cli_ops(self):
        return {self._entry["cli"]: list(self._rows)}

    def json_lane_ops(self):
        return {self._entry["json_op"]: list(self._rows)}

    def preview(self, request):
        """Return a frozen control receipt for an already normalized dry-run."""
        _validate_request(request)
        if request["op"] != TOOL or request["dry_run"] is not True:
            raise ManifestError(f"Expected a {TOOL} dry-run")
        row = self._rows.get(request["args"]["op"])
        if row is None:
            raise ManifestError("ARGS_SCHEMA_ABSENT")

        evidence = dict(self._evidence)
        if row["operator_only"] and request["context"]["caller"] != "operator":
            code = "OWNER"
        else:
            code = "OK" if row["supported"] else "FACTORY_BINDING_PENDING"
        result = {"artifact_refs": [], "receipt": evidence} if code == "OK" else {}
        reply = {
            "schema": REPLY,
            "request_id": request["request_id"],
            "op": TOOL,
            "ok": code == "OK",
            "code": code,
            "result": result,
            "effective_request_sha256": _digest(request),
            "evidence": [evidence],
            "not_verified": ["factory execution"],
            **_validation.factory_reported_model(self._entry),
        }
        if code == "FACTORY_BINDING_PENDING":
            op = row["op"]
            reason = _validation.factory_pending_reason(_contracts()[3][op])
            reply["not_verified"].append(f"{op}: {reason}")
        _validation.validate_adapter_exchange(request, reply)
        return reply


def load_manifest(path, *, asset_factory_root=ASSET_FACTORY, verified_qualifications=()):
    """Read a manifest under the trusted factory root.

    Qualification pins are (operation selector, weight tree SHA-256, receipt path,
    receipt SHA-256) tuples supplied by the verifier. Manifest claims cannot
    add a pin, and the loader never opens paths supplied inside the document.
    """
    root = Path(asset_factory_root).resolve()
    path = Path(path).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ManifestError("Manifest must be a file under the asset-factory root")
    raw = path.read_bytes()
    raw_digest = sha256(raw).hexdigest()
    try:
        entry = _registry_entry(_read_manifest(raw), frozenset(verified_qualifications), raw_digest)
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise ManifestError("Invalid factory manifest JSON") from exc
    path_ref = path.relative_to(REPO) if path.is_relative_to(REPO) else path
    return FactoryManifest(entry, {"path": path_ref.as_posix(), "sha256": raw_digest})


def main(argv=None):
    """Offline CLI for inspecting M1 dry-runs before the live lanes are wired."""
    parser = argparse.ArgumentParser(description="Preview a factory control request")
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--json-arg", required=True, type=Path)
    parser.add_argument("--dry-run", required=True, action="store_true")
    options = parser.parse_args(argv)
    try:
        manifest = load_manifest(options.manifest)
        request = json.loads(options.json_arg.read_bytes(), object_pairs_hook=_unique_object,
                             parse_constant=_reject_constant)
        _validate_request(request)
        request["context"]["caller"] = "agent"
        request["dry_run"] = options.dry_run
        reply = manifest.preview(request)
    except (OSError, ValueError, ValidationError) as exc:
        parser.error(str(exc))
    print(_validation.canonical_bytes(reply).decode("utf-8"), end="")
    return 0 if reply["ok"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
