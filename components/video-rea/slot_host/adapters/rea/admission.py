# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare the REA install matrix and diagnose live refusals without dispatch."""

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

from contracts.ext import successor
from contracts.ext.verify import decode, read_file
from slot_host.projections.q1_conformance import has_zero_start_refusal, legacy_parity
from slot_host.runtime.binding import (
    Binding, BindingRejected, _manifest_digest, fixture_operation_carrier, matches_manifest_operation,
)
from slot_host.runtime.conformance_authority import (
    ConformanceReceipt, MAIN_ENROLMENT_DENY_REASON, is_receipt_fresh, receipt_matches_binding,
)
from slot_host.runtime.executable_custody import ExecutableCustodyError
from slot_host.runtime.live_park import LIVE_EXECUTION_PARKED, live_admission
from slot_host.runtime.receipts import RetainedReadback, verify_inspection
from slot_host.runtime.retention import RetentionIdentity


_COMPONENT = Path(__file__).resolve().parents[3]
_Q1_RECEIPTS = {
    successor.HISTORICAL_FIXTURE_GENERATION: (
        "slot_host/projections/Q1_OFFLINE_CONFORMANCE.json",
        "cb2836dce20249033eae4ad1cc3df2952397499e1ef2ff504fe3c3144209e9f8",
    ),
    successor.PUBLISHED_PORTABLE_FIXTURE_GENERATION: (
        "slot_host/projections/Q1_PORTABLE_OFFLINE_CONFORMANCE.json",
        "f0a038049e5bee450f7b1cd75fb4d0f6ac73a49d3b9d635ff9c3226cd2cad7cb",
    ),
    successor.PORTABLE_FIXTURE_GENERATION: (
        "slot_host/adapters/rea/Q1_STRICT_PORTABLE_OFFLINE_CONFORMANCE.json",
        "57b08f16eb74f500ef3e995a9357d2f9c061423d41d852e25a61551c08368c41",
    ),
    successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION: (
        "slot_host/projections/Q1_CANONICAL_CODEFACTS_OFFLINE_CONFORMANCE.json",
        "76d9b0845de94713cf3911626687940321c08c5b9bd9914148081b6a4d0e74ae",
    ),
}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_LIVE_GATES = (
    "owner-selected installation and pinned capable provider",
    "production v2 exchange generation",
    "ConformanceReceipt",
    "independent retained readback",
    "separate host qualification",
    "MAIN enrolment",
    "Tools T03/T05/T06 exact-operation retention",
    "LocalOpenPolicy / rea.live_activation/v2",
    "re.provenance-decision/v1 and executable custody",
    "Toro U15 exact-operation receipt (joint route)",
)


@dataclass(frozen=True, kw_only=True)
class OwnerSelection:
    """Host-owned expected pins for one candidate and attempt, independent of readback."""

    binding: Binding
    registry_generation: int
    conformance_kit_sha256: str
    tenant: str
    writer_principal: str
    inspector: RetentionIdentity
    denial_principal: str
    attempt_id: str
    receipt_ref: str
    request_id: str | None = None
    request_sha256: str | None = None
    admission_sha256: str | None = None

    def authority_scope(self):
        return {"tenant": self.tenant, "writer": self.writer_principal,
                "inspector": self.inspector.principal, "denial": self.denial_principal}


def _park(reason):
    result = {"installation_status": "not_installed", "live_status": LIVE_EXECUTION_PARKED,
              "live_admission_receipt": "AUSENTE", "promotion": False, "reason": reason}
    if reason in ("exchange_generation_mismatch", "receipt_registry_mismatch", "receipt_stale"):
        result.update(status="STALE", rc=4)
    return result


def _is_sha256(value):
    return type(value) is str and _SHA256.fullmatch(value) is not None and value != "0" * 64


def operator_touch_counts(observations, *, expected_count=1):
    """Count affected processes from complete probe, exit and cleanup event records."""
    unknown = {"operator_touches": None, "operator_owned_steps": None}
    if (observations is None or type(expected_count) is not int or expected_count < 1
            or len(observations) != expected_count):
        return unknown

    touches = owned_steps = 0
    for events in observations:
        if not events:
            return unknown
        kinds = {event.get("kind") for event in events}
        reaped = any(event.get("kind") == "cleanup" and event.get("reaped") is True for event in events)
        if not {"probe_ready", "exit"} <= kinds or not reaped:
            return unknown
        blocked_exit = any(event.get("kind") == "exit" and event.get("blocked") is True for event in events)
        touches += bool(kinds & {"prompt", "wait", "approval_requested"} or blocked_exit)
        owned_steps += "operator_owned_step" in kinds
    return {"operator_touches": touches, "operator_owned_steps": owned_steps}


class AdmissionGate:
    """Read-only Q2 entry point. A preflight result never grants launch authority."""

    def __init__(self, kit, *, exchange_generation=successor.FIXTURE_GENERATION):
        self._exchange = successor.FixtureExchange(exchange_generation)
        self._compatibility = self._exchange.compatibility()
        self._kit = kit
        manifest = self._manifest = deepcopy(kit.manifest)
        self._manifest_sha256 = _manifest_digest(manifest)
        self._slot_id = manifest["slot_id"]
        self._provider = manifest["provider_ref"]
        self._adapter_pin = manifest["capabilities"]["adapter_identity"]["adapter_sha256"]
        self._adapter_id = manifest["capabilities"]["adapter_identity"]["adapter_id"]
        self._transport = manifest["transport"]["kind"]
        self._alternates = tuple(row["kind"] for row in manifest["transport"]["alternates"])
        self._operations = {row["id"]: deepcopy(row) for row in manifest["operations"]}

    def _production_park(self, operation_id, transport):
        scope = {"slot_id": self._slot_id, "adapter_id": self._adapter_id,
                 "operation_id": operation_id, "transport": transport}
        refusal = {
            **_park("production_gates_absent"),
            "missing_owner_binding": {**scope, "status": "AUSENTE"},
            "main_enrolment": {**scope, "status": "AUSENTE", "reason": MAIN_ENROLMENT_DENY_REASON},
            "live_gates": dict.fromkeys(_LIVE_GATES, "AUSENTE"),
            **operator_touch_counts(None),
        }
        if self._slot_id != "rea":
            return refusal
        return {
            **refusal,
            "next_action": {
                "argv": [sys.executable, "-B", "-m", "slot_host.adapters.rea.adapter_gate", "--install-matrix"],
                "cwd": str(_COMPONENT),
                "expected_exit_code": 0,
            },
            "retry_condition": {
                "predicate": "install_matrix_reports_ready_binding",
                **scope,
                "automatic_retry": False,
                "required_row_evidence": ["owner_binding", "live_admission_receipt"],
                "required_applicable_gate_status": "PASS",
                "blocked_live_status": LIVE_EXECUTION_PARKED,
                "timeout_ms": 5_000,
                "max_readbacks": 1,
            },
        }

    def install_matrix(self):
        """Replay legacy parity and read back the selected pinned fixture proof."""
        generation = self._exchange.generation
        if generation not in _Q1_RECEIPTS:
            raise successor.SelectionError("STALE_EXCHANGE_GENERATION: Q1_CONFORMANCE receipt pin absent")
        receipt_path, receipt_pin = _Q1_RECEIPTS[generation]
        receipt = decode(read_file(_COMPONENT / receipt_path, "Q1_CONFORMANCE", receipt_pin))
        if receipt["exchange_generation"] != self._exchange.generation:
            raise successor.SelectionError("STALE_EXCHANGE_GENERATION: Q1_CONFORMANCE receipt generation differs")
        exchange_pins = dict(self._exchange.schema_digests)
        expected = {"schema": "rea.q1.offline_conformance/v1", "scope": "offline_fixture", "status": "PASS",
                    "exchange_schema_sha256": exchange_pins, "installation_status": "not_installed",
                    "live_status": LIVE_EXECUTION_PARKED, "live_admission_receipt": "AUSENTE",
                    "production_generation": "AUSENTE"}
        if any(receipt[key] != value for key, value in expected.items()):
            raise ValueError("Q1_CONFORMANCE: offline receipt does not bind the fixture exchange")
        if not has_zero_start_refusal(receipt.get("spawn_refusal")):
            raise ValueError("Q1_CONFORMANCE: invalid retained spawn refusal")
        legacy = legacy_parity(self._kit)
        if receipt["legacy"] != legacy:
            raise ValueError("Q1_CONFORMANCE: replayed legacy parity differs")
        fixture_operations = receipt["successor"]
        if fixture_operations.keys() != successor.OPERATIONS.keys():
            raise ValueError("Q1_CONFORMANCE: successor operation inventory differs")
        for operation_id, (role, *_) in successor.OPERATIONS.items():
            request, result = self._exchange.select(role, operation_id, successor.PROFILE, verified_origin="fixture")
            expected = {"role": role, "operation_id": operation_id, "request_selector": request,
                        "result_selector": result, "exchange_generation": self._exchange.generation,
                        "execution_profile": "offline_fixture", "availability": "not_installed",
                        "live_status": LIVE_EXECUTION_PARKED}
            if any(fixture_operations[operation_id][key] != value for key, value in expected.items()):
                raise ValueError(f"Q1_CONFORMANCE: successor binding differs for {operation_id}")

        operations = {}
        projections = {row["id"]: row for row in self._kit.bundle["router_rows"]}
        for operation_id, operation in self._operations.items():
            binding = operation["binding"]
            reason = ("host_composition_qualification_absent" if binding["kind"] == "host_composition"
                      else "mcp_transport_qualification_absent")
            transports = {self._transport: {"binding": deepcopy(binding), "owner_binding": "AUSENTE",
                                            "main_enrolment": "AUSENTE",
                                            **_park(reason)}}
            for alternate in self._alternates:
                transports[alternate] = {"binding": None, **_park("operation_transport_not_declared")}
            projection = projections[f"ext.rea.{operation_id}"]
            operations[operation_id] = {
                "role": operation["role"], "retry_semantics": deepcopy(operation["retry_semantics"]),
                "transports": transports, "projection": {
                    "cli_argv_shape": list(projection["cli_argv_shape"]), "mcp_name": projection["mcp_name"],
                    "argument_schema_ref": projection["input_schema_ref"],
                    "control_request_schema_ref": projection["json_contract_ref"]["control_request_schema_ref"],
                },
            }

        return {
            **_park("production_gates_absent"), **operator_touch_counts(None),
            "slot_id": self._kit.manifest["slot_id"],
            "adapter_id": self._adapter_id, "execution_profile": "offline_fixture",
            "operations": operations, "live_gates": dict.fromkeys(_LIVE_GATES, "AUSENTE"),
            "q1": {"receipt": receipt_path, "sha256": receipt_pin,
                   "exchange_generation": self._exchange.generation,
                   "exchange_schema_sha256": exchange_pins,
                    "legacy_generation": legacy["exchange_generation"],
                    "legacy_base": legacy["base"],
                    "legacy_byte_parity": legacy["byte_parity"],
                    "projection_sha256": legacy["projection_sha256"],
                    "projections.json": legacy["projections.json"],
                    "offline-receipts.json": legacy["offline-receipts.json"],
                    "legacy_polarities": legacy["polarities"],
                    "spawn_refusal": receipt["spawn_refusal"], "fixture_operations": fixture_operations,
                    # The receipt binds operation selectors but has no transport field.
                    "successor_transport": "AUSENTE",
                    "checks": {
                        "legacy_parity": {"origin": "current_attempt", "ran_this_attempt": True, "status": "PASS"},
                        "receipt_readback": {"origin": "current_attempt", "ran_this_attempt": True, "status": "PASS"},
                        "successor_conformance": {"origin": "historical_receipt", "ran_this_attempt": False,
                                                  "status": receipt["status"]},
                        "spawn_refusal": {"origin": "historical_receipt", "ran_this_attempt": False},
                    },
                    "current_successor_conformance": {"status": "unverified", "fixture_inputs": "AUSENTE"},
                    "current_spawn_refusal": {"status": "unverified", "process_starts": None}},
        }

    def preflight(self, operation_id, transport, *, binding=None, owner=None, conformance=None,
                  inspector=None, readback=None, prior_control_outcome=None, now=None):
        """Diagnose a candidate from host inputs without contacting the provider or Tools.

        The host supplies the verified job origin, selected exchange, expected request
        and owner identities independently of RetainedReadback, which is the output
        of the host's read_retained. Any prior control outcome also comes from the host.
        Every result from this fixture preflight leaves production parked.
        """
        refusal = self._preflight_refusal(
            operation_id, transport, binding=binding, owner=owner, conformance=conformance,
            inspector=inspector, readback=readback, prior_control_outcome=prior_control_outcome, now=now,
        )
        if refusal is not None:
            return refusal
        return self._production_park(operation_id, transport)

    def preflight_fixture(self, operation_id, transport, *, fixture_transport, effect_dispatch,
                          argv=None, **evidence):
        """Round-trip the declared carrier in memory before the parked effect boundary.

        The injected transport echoes the observed carrier. Both callbacks are host
        fixture fakes. This entry point never supplies live authority to the runner gate.
        """
        carrier = None

        def verify_carrier(binding):
            nonlocal carrier
            try:
                carrier = fixture_operation_carrier(binding, argv)
            except (BindingRejected, ExecutableCustodyError):
                return "fixture_carrier_invalid"
            observed = fixture_transport(transport, binding.framing, binding.operation_binding["kind"], carrier)
            if type(observed) is not type(carrier) or observed != carrier:
                return "fixture_carrier_mismatch"
            return None

        refusal = self._preflight_refusal(operation_id, transport, verify_carrier=verify_carrier, **evidence)
        if refusal is not None:
            return refusal
        result = self._production_park(operation_id, transport)
        owner = evidence["owner"]
        with live_admission(evidence["binding"], live_authority=None, operation_id=operation_id,
                            request_id=owner.request_id, attempt_id=owner.attempt_id) as allowed:
            if allowed is True and result["main_enrolment"]["status"] == "PASS":
                effect_dispatch(transport, carrier)
        return result

    def _preflight_refusal(self, operation_id, transport, *, binding=None, owner=None, conformance=None,
                           inspector=None, readback=None, prior_control_outcome=None, now=None, verify_carrier=None):
        operation = self._operations.get(operation_id) if type(operation_id) is str else None
        if operation is None:
            return _park("operation_not_declared")
        if transport != self._transport:
            return _park("operation_transport_not_declared")
        if (prior_control_outcome == "UNCERTAIN_OUTCOME"
                and operation["retry_semantics"]["mode"] == "at_most_once"):
            return _park("UNCERTAIN_OUTCOME")
        if type(binding) is not Binding:
            return _park("binding_missing")
        if ((binding.slot_id, binding.provider_id, binding.adapter_id) != (
                self._slot_id, self._provider["provider_id"], self._adapter_id)
                or (self._adapter_pin is not None and binding.adapter_sha256 != self._adapter_pin)):
            return _park("adapter_mismatch")
        if not matches_manifest_operation(binding, self._manifest, operation_id):
            return _park("operation_binding_mismatch")
        exchange_role = self._compatibility.get(operation["role"], {})
        if (operation_id not in exchange_role.get("operations", ())
                or (binding.execution_profile, binding.provider_schema, binding.request_schema_ref,
                    binding.result_schema_ref) != (successor.PROFILE, successor.PROVIDER_RECORD,
                                                   successor.REQUEST, successor.RESULT)
                or successor.operation_scoped(operation_id)
                or successor.fixture_exchange_pins(binding.request_digest, binding.result_digest)):
            return _park("profile_not_admitted")
        if binding.job_origin != "fixture":
            return _park("job_origin_not_admitted")
        if binding.exchange_generation != self._exchange.generation:
            return _park("exchange_generation_mismatch")
        if verify_carrier is not None:
            carrier_refusal = verify_carrier(binding)
            if carrier_refusal is not None:
                return _park(carrier_refusal)
        if type(owner) is not OwnerSelection or type(owner.binding) is not Binding:
            return _park("owner_selection_missing")
        if binding.adapter_sha256 != owner.binding.adapter_sha256:
            return _park("adapter_mismatch")
        if (binding != owner.binding or type(binding.installation_ref) is not str or not binding.installation_ref.strip()
                or binding.manifest_digest != self._manifest_sha256
                or type(binding.provider_revision) is not str or not binding.provider_revision.strip()
                or binding.provider_revision == "unpinned"
                or (self._provider["provider_revision"] != "unpinned"
                    and binding.provider_revision != self._provider["provider_revision"])
                or any(self._provider[key] is not None and getattr(binding, key) != self._provider[key]
                       for key in ("provider_sha256", "implementation_sha256"))
                or binding.observed_sha256 != binding.implementation_sha256
                or not all(_is_sha256(pin) for pin in (binding.provider_sha256, binding.implementation_sha256,
                                                       binding.adapter_sha256, binding.manifest_digest,
                                                       binding.request_digest, binding.result_digest))):
            return _park("owner_binding_mismatch")
        if conformance is None:
            return _park("receipt_missing")
        if type(conformance) is not ConformanceReceipt:
            return _park("receipt_invalid")
        if (type(owner.registry_generation) is not int or owner.registry_generation < 1
                or conformance.registry_generation != owner.registry_generation):
            return _park("receipt_registry_mismatch")

        if inspector is None or readback is None:
            return _park("retained_readback_missing")
        if (type(inspector) is not RetentionIdentity or inspector is not owner.inspector
                or not inspector.principal or inspector.principal in (owner.writer_principal, owner.denial_principal)):
            return _park("inspector_mismatch")
        if (conformance.conformance_kit_sha256 != owner.conformance_kit_sha256
                or not receipt_matches_binding(conformance, binding, operation_id,
                                               authority_scope=owner.authority_scope())):
            return _park("receipt_mismatch")
        if not is_receipt_fresh(conformance, datetime.now(timezone.utc) if now is None else now):
            return _park("receipt_stale")
        if not self._matches_readback(readback, owner, binding):
            return _park("retained_readback_mismatch")

        return None

    @staticmethod
    def _matches_readback(readback, owner, binding):
        if type(readback) is not RetainedReadback:
            return False
        if (type(owner.request_id) is not str or not owner.request_id.strip()
                or not _is_sha256(owner.request_sha256) or not _is_sha256(owner.admission_sha256)):
            return False
        try:
            inspection = readback.inspection
            admitted = verify_inspection(inspection, tenant=owner.tenant, attempt_id=owner.attempt_id)
            expected = {
                "operation": binding.operation_id, "installation_ref": binding.installation_ref,
                "slot_id": binding.slot_id, "provider_id": binding.provider_id,
                "provider_revision": binding.provider_revision, "manifest_sha256": binding.manifest_digest,
                "implementation_sha256": binding.implementation_sha256, "adapter_sha256": binding.adapter_sha256,
                "executor_id": owner.writer_principal, "request_id": owner.request_id,
                "request_sha256": owner.request_sha256, "admission_sha256": owner.admission_sha256,
            }
            return (
                inspection["state"] == "committed" and inspection["receipt_ref"] == owner.receipt_ref
                and all(admitted[key] == value for key, value in expected.items())
                and all(readback.index[key] == admitted[key] for key in (
                    "operation", "attempt_id", "request_id", "request_sha256", "admission_sha256"))
            )
        except (KeyError, TypeError, ValueError):
            return False
