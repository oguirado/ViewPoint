# SPDX-License-Identifier: AGPL-3.0-only
"""Validate an offline successor exchange against pinned schemas and host fixtures."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError
from referencing.jsonschema import DRAFT202012

from contracts.ext.verify import PRIVATE, Catalog, ContractError, check_references, decode
from slot_host.projections.schema import PublicationError, digest, jcs_bytes
from slot_host.runtime.conformance_authority import (
    ConformanceRejected,
    is_receipt_fresh,
    receipt_matches_binding,
    validate_receipt,
)


COMPONENT = Path(__file__).resolve().parents[3]
GENERATION = "6deabcc80b13c15c792858fb62c36a103bbf84d40691e32bc755785f12cd4d35"
DRAFT = "https://json-schema.org/draft/2020-12/schema"
PROVIDER = "rea.provider/v2"
REQUEST = "urn:rea.slot_request:v2"
RESULT = "urn:rea.slot_result:v2"
PROFILE = "external_process"
SCHEMAS = {
    "rea.provider_v2.schema.json": ("urn:rea.provider:v2", PROVIDER),
    "rea.slot_request_v2.schema.json": (REQUEST, "rea.slot_request/v2"),
    "rea.slot_result_v2.schema.json": (RESULT, "rea.slot_result/v2"),
}


class ExchangeRejected(ValueError):
    """A structural or cross-record requirement did not hold."""


def _require(condition, reason):
    if not condition:
        raise ExchangeRejected(reason)


@dataclass(frozen=True)
class EvidenceReceipt:
    """Receipt and ordered item digests resolved by a fixture's trusted host."""

    sha256: str
    items: tuple[str, ...]


@dataclass(frozen=True)
class OfflineAuthority:
    """Independent fixture readback scoped to the selected binding and operation."""

    now: datetime
    registry_generation: int
    kit_sha256: str
    conformance: dict
    evidence: dict[str, EvidenceReceipt]
    capability_trials: dict[tuple[str, str, str], str]
    handles: dict[tuple[str, str], tuple[int, int | None]]
    measure_contract_ref: str


def _cell_key(cell):
    return cell["isa"], cell["container_format"], cell["os"]


class CandidateExchange:
    """Use only local resources. Loading this candidate leaves host registries untouched."""

    def __init__(self, component=COMPONENT):
        catalog = Catalog(component, GENERATION)
        route = decode((component / "slot_host/retention.local-open.v1.json").read_bytes())
        _require(route["successor_route"] == {"provider": PROVIDER, "request": REQUEST, "result": RESULT},
                 "successor route differs from the local-open declaration")
        directory = Path(__file__).resolve().parent / "schemas"
        documents = {}
        for filename, (resource_id, record_schema) in SCHEMAS.items():
            schema = decode((directory / filename).read_bytes())
            _require(schema["$schema"] == DRAFT and schema["$id"] == resource_id
                     and schema["properties"]["schema"] == {"const": record_schema},
                     f"schema identity mismatch: {filename}")
            Draft202012Validator.check_schema(schema)
            documents[resource_id] = schema

        self.registry = catalog.registry.with_resources(
            (resource_id, DRAFT202012.create_resource(schema))
            for resource_id, schema in documents.items()
        ).crawl()
        for schema in documents.values():
            check_references(schema, self.registry)

        self.selectors = {}
        for name in ("slot_request", "slot_result"):
            for version in (1, 2):
                resource_id = f"urn:rea.{name}:v{version}"
                record_schema = f"rea.{name}/v{version}"
                schema = self.registry.contents(resource_id)
                for clause in schema["allOf"]:
                    role = clause["if"]["properties"].get("slot", {}).get("const")
                    if role:
                        self.selectors[f"{resource_id}#slot={role}"] = (resource_id, record_schema, role)
        self.request_digest = digest(documents[REQUEST])
        self.result_digest = digest(documents[RESULT])

    def validate_record(self, resource_id, record):
        try:
            jcs_bytes(record)
        except PublicationError as error:
            raise ExchangeRejected(f"schema_invalid [{resource_id}]: {error}") from error
        schema = self.registry.contents(resource_id)
        validator = Draft202012Validator(schema, registry=self.registry, format_checker=Draft202012Validator.FORMAT_CHECKER)
        try:
            validator.validate(record)
        except ValidationError as error:
            location = "/".join(map(str, error.absolute_path))
            raise ExchangeRejected(f"schema_invalid [{resource_id} /{location}]: {error.message}") from error

    def validate_selector(self, selector, record):
        """Check the exact role and version before evaluating the selected schema."""
        _require(isinstance(selector, str) and selector in self.selectors, "unknown exchange selector")
        resource_id, record_schema, role = self.selectors[selector]
        _require(isinstance(record, dict) and record.get("schema") == record_schema and record.get("slot") == role,
                 "route_mismatch: exchange version or role differs from the selector")
        self.validate_record(resource_id, record)

    def validate(self, provider, request, result, *, binding, operation, authority):
        """Verify provider, request and result together using independent fixture authority."""
        self.validate_record("urn:rea.provider:v2", provider)
        role = binding.role
        _require((binding.provider_schema, binding.request_schema_ref, binding.result_schema_ref,
                  binding.execution_profile) == (PROVIDER, REQUEST, RESULT, PROFILE),
                 "route_mismatch: expected the complete successor route")
        self.validate_selector(f"{REQUEST}#slot={role}", request)
        self.validate_selector(f"{RESULT}#slot={role}", result)

        _require(provider["runnable"], "provider_blocked")
        _require((provider["id"], provider["revision"], provider["implementation_sha256"], provider["slot"])
                 == (binding.provider_id, binding.provider_revision, binding.implementation_sha256, role)
                 and (digest(provider), self.request_digest, self.result_digest)
                 == (binding.provider_sha256, binding.request_digest, binding.result_digest),
                 "wrong_binding: provider or schema pins differ")
        identity = {
            "manifest_digest": binding.manifest_digest,
            "operation_id": binding.operation_id,
            "adapter_sha256": binding.adapter_sha256,
            "installation_ref": binding.installation_ref,
        }
        for record in (request, result):
            _require(record["binding"] == identity
                     and (record["provider_id"], record["provider_revision"], record["implementation_sha256"])
                     == (binding.provider_id, binding.provider_revision, binding.implementation_sha256),
                     "wrong_binding: exchange identity differs")
            _require(record["measurement"]["measure_contract_ref"] == authority.measure_contract_ref,
                     "measurement_contract_mismatch")
        _require(result["request_id"] == request["request_id"] and result["request_sha256"] == digest(request),
                 "wrong_binding: result does not bind the requested exchange")
        timeout = request["context"]["timeout_s"]
        _require(timeout <= provider["runtime"]["timeout_s"], "timeout_exceeded: provider")
        _require(timeout <= binding.timeout_s, "timeout_exceeded: binding")
        if "limits" in operation:
            _require(timeout <= operation["limits"]["timeout_s"], "timeout_exceeded: operation")

        try:
            receipt = validate_receipt(authority.conformance)
        except ConformanceRejected as error:
            raise ExchangeRejected(f"conformance_invalid: {error}") from error
        _require(is_receipt_fresh(receipt, authority.now)
                 and receipt.registry_generation == authority.registry_generation,
                 "stale_conformance")
        _require((receipt.adapter_sha256, receipt.provider_revision, receipt.conformance_kit_sha256)
                 == (binding.adapter_sha256, binding.provider_revision, authority.kit_sha256)
                 and receipt_matches_binding(receipt, binding, binding.operation_id),
                 "wrong_binding: conformance receipt differs")

        _require((operation["id"], operation["role"], operation["input_ref"], operation["output_ref"])
                 == (binding.operation_id, role, f"{REQUEST}#slot={role}", f"{RESULT}#slot={role}"),
                 "wrong_binding: operation differs")
        required_effects = set(operation["required_effects"])
        required_grants = set(operation["required_grants"])
        bound_effects = set(binding.required_effects)
        bound_grants = set(binding.grants)
        for mapping in provider["tool_effects"].values():
            _require(set(mapping["required_effects"]) <= required_effects
                     and set(mapping["required_effects"]) <= bound_effects
                     and set(mapping["required_grants"]) <= required_grants
                     and set(mapping["required_grants"]) <= bound_grants,
                     "effect_mapping_ungranted")
        _require(required_effects <= bound_effects, "operation_effects_ungranted")
        _require(required_grants <= bound_grants, "operation_grants_ungranted")
        _require("process.spawn:child" in required_effects, "subprocess_effect_required")
        _require("grant.exec.external_process" in required_grants, "subprocess_grant_required")

        cells = {_cell_key(cell): cell["trial_receipt_sha256"] for cell in provider["capability_cells"]}
        _require(len(cells) == len(provider["capability_cells"])
                 and all(authority.capability_trials.get(key) == pin for key, pin in cells.items()),
                 "capability_trial_unverified")
        selected = request["capability_cell"]
        _require(cells.get(_cell_key(selected)) == selected["trial_receipt_sha256"], "capability_cell_unavailable")

        for handle in request["handles"]:
            _require(authority.handles.get((handle["kind"], handle["id"]))
                     == (handle["generation"], handle.get("epoch")),
                     "stale_or_unknown_handle")

        self._validate_evidence(request["evidence_page"], result, authority.evidence)
        if result["status"] == "OK":
            try:
                Catalog._route(request["slot"], request["inputs"], result["outputs"])
            except ContractError as error:
                raise ExchangeRejected(str(error)) from error

    @staticmethod
    def _validate_evidence(requested, result, authorized):
        receipts = {}
        for receipt in result["receipts"]:
            _require(receipt["schema"] not in PRIVATE, "private_receipt: custody receipt in public result")
            ref = receipt["path"]
            _require(ref not in receipts and ref in authorized and receipt["sha256"] == authorized[ref].sha256,
                     "evidence_receipt_unauthorized")
            receipts[ref] = authorized[ref]

        continuation = requested["continuation"]
        if continuation is not None:
            ref = continuation["receipt_ref"]
            _require(ref in authorized and continuation["offset"] < len(authorized[ref].items),
                     "evidence_continuation_invalid")
        page = result.get("evidence_page")
        if page is None:
            return

        ref = page["receipt_ref"]
        _require(ref in receipts, "evidence_receipt_unauthorized")
        if continuation is None:
            _require(page["offset"] == 0, "evidence_continuation_invalid")
        else:
            _require(continuation == {"receipt_ref": ref, "offset": page["offset"]},
                     "evidence_continuation_invalid")
        items = receipts[ref].items
        offset = page["offset"]
        end = min(len(items), offset + requested["limit"])
        _require(offset < len(items) and tuple(page["items"]) == items[offset:end]
                 and page["next_offset"] == (end if end < len(items) else None),
                 "evidence_page_mismatch")
