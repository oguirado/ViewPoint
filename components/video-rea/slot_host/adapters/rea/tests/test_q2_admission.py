# SPDX-License-Identifier: AGPL-3.0-only
"""Offline oracles for the Q2 install matrix and read-only admission checks."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from contracts.ext import successor
from slot_host.adapters.rea import adapter_gate, admission
from slot_host.projections import PublicationError, cli_invoke, control_envelope, json_invoke, mcp_invoke
from slot_host.projections.cli import parse_slot_command
from slot_host.projections.schema import accepts, standalone
from slot_host.runtime.binding import Binding
from slot_host.runtime.conformance_authority import ConformanceReceipt
from slot_host.runtime.evidence_projection import jcs_bytes, record_bytes, record_digest
from slot_host.runtime.receipts import RetainedReadback, verify_inspection
from slot_host.runtime.retention import RetentionIdentity


def pin(label):
    return sha256(label.encode()).hexdigest()


class Q2AdmissionFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = adapter_gate.OfflineKit()
        cls.gate = admission.AdmissionGate(cls.kit)

    def setUp(self):
        self.now = datetime(2026, 1, 12, tzinfo=timezone.utc)
        self.binding = Binding(
            manifest_digest=pin("manifest"), slot_id="rea", provider_id="rea", provider_revision="fixture-revision",
            implementation_sha256=pin("implementation"), adapter_id="rea.mcp.v1", adapter_sha256=pin("adapter"),
            executable_path="/nonexistent/rea-q2-fixture", observed_sha256=pin("implementation"),
            execution_profile="external_process", grants=(), transport_kind="mcp_stdio", argv_prefix=("mcp",),
            framing="jsonrpc_stdio", cwd_policy="run_scratch", env_allowlist=(), operation_id="record", role="replay",
            operation_binding={"kind": "mcp_tool", "tool": "export_evidence_bundle"},
            installation_ref="fixture:installation", provider_schema="rea.provider/v2", provider_sha256=pin("provider"),
            request_digest=pin("synthetic request pin"), result_digest=pin("synthetic result pin"),
        )
        self.inspector = RetentionIdentity(object(), "fixture-reader")
        self.selected_admission = self.fixture_admission("fixture-request", pin("request"))
        self.owner = admission.OwnerSelection(
            binding=self.binding, registry_generation=3, conformance_kit_sha256=pin("kit"), tenant="fixture-tenant",
            writer_principal="fixture-writer", inspector=self.inspector, denial_principal="fixture-denial",
            attempt_id=self.selected_admission["attempt_id"], receipt_ref="rcp_" + "a" * 32,
            request_id=self.selected_admission["request_id"], request_sha256=self.selected_admission["request_sha256"],
            admission_sha256=self.selected_admission["admission_sha256"],
        )
        self.conformance = ConformanceReceipt(
            receipt_id="fixture:conformance", slot_id="rea", operation_id="record",
            implementation_sha256=pin("implementation"), manifest_digest=pin("manifest"),
            conformance_kit_sha256=pin("kit"), registry_generation=3,
            issued_at=self.now - timedelta(minutes=1), expires_at=self.now + timedelta(minutes=1),
            provider_revision="fixture-revision", adapter_sha256=pin("adapter"), installation_ref="fixture:installation",
        )
        self.readback = self.fixture_readback(self.fixture_admission("fixture-request", pin("request")))

    @staticmethod
    def fixture_admission(request_id, request_sha256):
        held = {
            "attempt_id": "fixture-attempt", "operation": "record",
            "request_id": request_id, "request_sha256": request_sha256,
            "installation_ref": "fixture:installation", "slot_id": "rea", "provider_id": "rea",
            "provider_revision": "fixture-revision", "manifest_sha256": pin("manifest"),
            "implementation_sha256": pin("implementation"), "adapter_sha256": pin("adapter"),
            "executor_id": "fixture-writer",
        }
        held["admission_sha256"] = sha256(jcs_bytes(held)).hexdigest()
        return held

    def fixture_readback(self, held):
        start = {key: held[key] for key in ("attempt_id", "request_id", "request_sha256")}
        index = {key: held[key] for key in (*start, "operation", "admission_sha256")}
        return RetainedReadback({
            "admission": held, "start": start, "start_sha256": record_digest(start),
            "tenant": self.owner.tenant, "attempt_id": self.owner.attempt_id, "state": "committed",
            "receipt_ref": self.owner.receipt_ref,
        }, record_bytes(index), index, {})

    def assert_parked(self, result, reason):
        self.assertEqual(result["installation_status"], "not_installed")
        self.assertEqual(result["live_status"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(result["live_admission_receipt"], "AUSENTE")
        self.assertEqual(result["reason"], reason)
        if reason in ("receipt_registry_mismatch", "receipt_stale"):
            self.assertEqual((result["status"], result["rc"]), ("STALE", 4))

    def preflight(self, operation_id="record", transport="mcp_stdio", **changes):
        inputs = {"binding": self.binding, "owner": self.owner, "conformance": self.conformance,
                  "inspector": self.inspector, "readback": self.readback, "now": self.now}
        return self.gate.preflight(operation_id, transport, **(inputs | changes))

    def check(self, reason, **changes):
        self.assert_parked(self.preflight(**changes), reason)


class Q2AdmissionTests(Q2AdmissionFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("Q2 must not launch a process")))
        self.enterContext(patch("socket.socket", side_effect=AssertionError("Q2 must not open a socket")))

    def test_public_matrix_joins_pinned_successor_and_replays_both_legacy_polarities(self):
        stdout = BytesIO()
        with patch.object(adapter_gate.sys, "stdout", SimpleNamespace(buffer=stdout)):
            self.assertEqual(adapter_gate.main(["--install-matrix"]), 0)
        matrix = json.loads(stdout.getvalue())
        self.assert_parked(matrix, "production_gates_absent")
        self.assertEqual(matrix["execution_profile"], "offline_fixture")
        q1 = matrix["q1"]
        self.assertEqual(q1["exchange_generation"], successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION)
        self.assertEqual(q1["legacy_generation"], successor.GEN)
        self.assertIs(q1["legacy_byte_parity"], True)
        self.assertEqual(q1["projections.json"], "4693ec068016c28a130d2bcac420c95c54859a0ebf686338a46eeffb3f721b30")
        self.assertEqual(q1["offline-receipts.json"], "a8a41a4ef671ce981109e2da903e103cfc2295db66728b012268569a20cfe70f")
        self.assertEqual(q1["spawn_refusal"]["process_starts"], 0)
        self.assertEqual(set(q1["fixture_operations"]), {"load", "decode", "lift", "opt", "eval", "model", "emit"})
        model = q1["fixture_operations"]["model"]
        self.assertEqual(model["request_selector"], "urn:rea.slot_request:v2#slot=binary_model&operation=model")
        self.assertEqual(model["result_selector"], "urn:rea.slot_result:v2#slot=binary_model&operation=model")
        self.assertEqual(model["execution_profile"], "offline_fixture")
        self.assertTrue(matrix["live_gates"])
        self.assertEqual(set(matrix["live_gates"].values()), {"AUSENTE"})

    def test_install_matrix_preserves_mcp_tools_host_composition_and_separate_cli_alternate(self):
        operations = self.gate.install_matrix()["operations"]
        expected = {
            "record": ({"kind": "mcp_tool", "tool": "export_evidence_bundle"}, "at_most_once"),
            "replay": ({"kind": "host_composition", "mini_tool": "behaviour.replay", "native_call": None}, "at_most_once"),
            "compare": ({"kind": "mcp_tool", "tool": "compare_artifacts"}, "idempotent"),
        }
        self.assertEqual(operations.keys(), expected.keys())
        for operation, (binding, retry) in expected.items():
            with self.subTest(operation=operation):
                row = operations[operation]
                self.assertEqual(row["transports"]["mcp_stdio"]["binding"], binding)
                self.assertEqual(row["retry_semantics"]["mode"], retry)
                self.assertIsNone(row["transports"]["cli_argv"]["binding"])
                self.assert_parked(row["transports"]["cli_argv"], "operation_transport_not_declared")
                self.assertEqual(row["projection"]["cli_argv_shape"][:4], ["slot", "call", "rea", operation])
                self.assertNotIn(row["projection"]["mcp_name"], self.kit.bundle["mcp_tools"])

    def test_parked_projections_refuse_invocation_and_control_schema_rejects_mutants(self):
        for operation, row in self.gate.install_matrix()["operations"].items():
            projection = row["projection"]
            self.assertIsNone(projection["argument_schema_ref"])
            argv = projection["cli_argv_shape"][:4]
            route, arguments, _ = parse_slot_command(argv + ["--args", '{"request_id":"q2-fixture"}'])
            self.assertEqual(route, f"ext.rea.{operation}")
            context = {"caller": "operator", "agent_instance": "q2-fixture"}
            manifest, bundle = self.kit.manifest, self.kit.bundle
            host = {"policy": self.kit.policy, "registry": self.kit.registry}
            valid = control_envelope(manifest, route, arguments, context=context)
            for invoke, command in ((mcp_invoke, (projection["mcp_name"], arguments)),
                                    (cli_invoke, (argv, arguments)), (json_invoke, (valid,))):
                with self.assertRaises(PublicationError) as denied:
                    invoke(manifest, bundle, *command, **host)
                self.assertEqual(denied.exception.code, "AVAILABILITY_NOT_INSTALLED")
            for malformed in ('[]', '{"request_id":1,"request_id":2}', '{"extra":NaN}'):
                with self.assertRaises(PublicationError) as denied:
                    parse_slot_command(argv + ["--args", malformed])
                self.assertEqual(denied.exception.code, "SCHEMA_INVALID")
            ref = projection["control_request_schema_ref"]
            schema = standalone(self.kit.registry[ref], self.kit.registry, control_op="rea.slot.project")
            self.assertTrue(accepts(valid, schema))
            for mutant in ({**valid, "args": []}, {**valid, "args": {"route_id": route, "arguments": []}},
                           {**valid, "request_id": 1}, {**valid, "op": "other"}):
                with self.subTest(ref=ref, mutant=mutant):
                    self.assertFalse(accepts(mutant, schema))

    def test_corrupt_q1_receipt_and_legacy_replay_fail_matrix(self):
        generation = successor.FIXTURE_GENERATION
        path, _ = admission._Q1_RECEIPTS[generation]
        with patch.dict(admission._Q1_RECEIPTS, {generation: (path, pin("altered receipt"))}):
            with self.assertRaisesRegex(ValueError, "Q1_CONFORMANCE"):
                self.gate.install_matrix()
        kit = adapter_gate.OfflineKit()
        run = kit.run
        with patch.object(kit, "run", side_effect=lambda test_id: {"nominal": run(test_id)["nominal"]}):
            with self.assertRaisesRegex(ValueError, "diverging|polarity"):
                admission.AdmissionGate(kit).install_matrix()

    def test_exact_fixture_identities_still_leave_production_parked(self):
        self.check("production_gates_absent")
        self.check("binding_missing", binding=None)
        self.check("owner_selection_missing", owner=None)
        self.check("retained_readback_missing", readback=None)

    def test_owner_selected_request_rejects_coherent_retained_substitution(self):
        self.check("production_gates_absent")

        substituted = self.fixture_readback(self.fixture_admission("other-request", pin("other request")))
        admitted = verify_inspection(substituted.inspection, tenant=self.owner.tenant,
                                     attempt_id=self.owner.attempt_id)
        self.assertEqual(substituted.inspection["receipt_ref"], self.owner.receipt_ref)
        request_fields = ("request_id", "request_sha256", "admission_sha256")
        self.assertEqual(
            {key: value for key, value in admitted.items() if key not in request_fields},
            {key: value for key, value in self.selected_admission.items() if key not in request_fields},
        )
        for key in request_fields:
            self.assertEqual(substituted.index[key], admitted[key])
            self.assertNotEqual(admitted[key], self.selected_admission[key])
        self.check("retained_readback_mismatch", readback=substituted)

    def test_each_expected_request_field_is_required_to_match(self):
        for key, mismatch in (
            ("request_id", "other-request"),
            ("request_sha256", pin("other request")),
            ("admission_sha256", pin("other admission")),
        ):
            for value in (None, "", mismatch):
                with self.subTest(key=key, value=value):
                    self.check("retained_readback_mismatch", owner=replace(self.owner, **{key: value}))
            for value in (None, ""):
                with self.subTest(key=key, missing_in_both=value):
                    fields = {key: value}
                    readback = self.fixture_readback(self.selected_admission | fields)
                    self.check("retained_readback_mismatch", owner=replace(self.owner, **fields), readback=readback)

    def test_wrong_adapter_id_digest_and_missing_selected_provider_pin_refuse(self):
        self.check("adapter_mismatch", binding=replace(self.binding, adapter_id="substitute.mcp.v1"))
        self.check("adapter_mismatch", binding=replace(self.binding, adapter_sha256=pin("other adapter")))
        self.check("owner_binding_mismatch", binding=replace(self.binding, provider_sha256=pin("other provider")))
        unpinned = replace(self.binding, implementation_sha256=None)
        self.check("owner_binding_mismatch", binding=unpinned, owner=replace(self.owner, binding=unpinned))

    def test_substituted_inspector_and_wrong_retained_operation_refuse(self):
        for principal in (self.inspector.principal, self.owner.writer_principal, self.owner.denial_principal):
            self.check("inspector_mismatch", inspector=RetentionIdentity(object(), principal))
        writer = RetentionIdentity(object(), self.owner.writer_principal)
        self.check("inspector_mismatch", owner=replace(self.owner, inspector=writer), inspector=writer)
        substituted = replace(self.readback, index={**self.readback.index, "operation": "replay"})
        self.check("retained_readback_mismatch", readback=substituted)
        self.check("retained_readback_mismatch", owner=replace(self.owner, receipt_ref="rcp_" + "b" * 32))

    def test_stale_exchange_generation_registry_generation_and_expired_receipt_refuse(self):
        with self.assertRaisesRegex(successor.SelectionError, "STALE_EXCHANGE_GENERATION"):
            admission.AdmissionGate(self.kit, exchange_generation=successor.GEN)
        self.check("receipt_registry_mismatch", conformance=replace(self.conformance, registry_generation=2))
        self.check("receipt_stale", now=self.conformance.expires_at)

    def test_missing_or_substituted_conformance_receipt_refuses(self):
        self.check("receipt_missing", conformance=None)
        self.check("receipt_invalid", conformance={"outcome": "passed"})
        self.check("receipt_mismatch", conformance=replace(self.conformance, operation_id="replay"))
        self.check("receipt_mismatch", conformance=replace(self.conformance, conformance_kit_sha256=pin("other kit")))

    def test_uncertain_at_most_once_requests_require_reconciliation(self):
        for operation in ("record", "replay"):
            self.check("UNCERTAIN_OUTCOME", operation_id=operation, prior_control_outcome="UNCERTAIN_OUTCOME")
        self.check("binding_missing", operation_id="compare", binding=None, prior_control_outcome="UNCERTAIN_OUTCOME")

    def test_refuses_cli_substitution_joint_fixture_and_cross_operation_binding(self):
        self.check("operation_transport_not_declared", transport="cli_argv")
        self.check("operation_not_declared", operation_id="model")
        self.check("operation_binding_mismatch", binding=replace(self.binding, operation_id="replay"))
        self.check("profile_not_admitted", binding=replace(self.binding, execution_profile="offline_fixture"))
        fixture_pin = self.gate.install_matrix()["q1"]["exchange_schema_sha256"][successor.REQUEST]
        self.check("profile_not_admitted", binding=replace(self.binding, request_digest=fixture_pin))


if __name__ == "__main__":
    unittest.main()
