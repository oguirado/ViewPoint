# SPDX-License-Identifier: AGPL-3.0-only
"""Offline oracles for the Q2 install matrix and read-only admission checks."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from contracts.ext import successor
from slot_host.adapters.rea import adapter_gate, admission
from slot_host.projections import PublicationError, cli_invoke, control_envelope, json_invoke, mcp_invoke
from slot_host.projections.cli import parse_slot_command
from slot_host.projections.schema import accepts, standalone
from slot_host.runtime.binding import Binding, _manifest_digest
from slot_host.runtime.conformance_authority import create_fixture_receipt_for_binding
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
        self.prepare_operation(self.kit.manifest, "record")

    def prepare_operation(self, manifest, operation_id):
        operation = next(row for row in manifest["operations"] if row["id"] == operation_id)
        transport = manifest["transport"]
        provider = manifest["provider_ref"]
        adapter = manifest["capabilities"]["adapter_identity"]
        slot_id = manifest["slot_id"]
        self.binding = Binding(
            manifest_digest=_manifest_digest(manifest), slot_id=slot_id, provider_id=provider["provider_id"],
            provider_revision=("fixture-revision" if provider["provider_revision"] == "unpinned"
                               else provider["provider_revision"]),
            implementation_sha256=pin(f"{slot_id} implementation"), adapter_id=adapter["adapter_id"],
            adapter_sha256=pin(f"{slot_id} adapter"), executable_path=f"/nonexistent/{slot_id}-q2-fixture",
            observed_sha256=pin(f"{slot_id} implementation"), execution_profile="external_process",
            grants=tuple(operation["required_grants"]), transport_kind=transport["kind"],
            argv_prefix=tuple(transport["argv_prefix"]), framing=transport["framing"],
            cwd_policy=transport["cwd_policy"], env_allowlist=tuple(transport["env_allowlist"]),
            operation_id=operation_id, role=operation["role"], operation_binding=operation["binding"],
            required_effects=tuple(operation["required_effects"]), retry_semantics=operation["retry_semantics"],
            **operation["limits"], installation_ref=f"fixture:{slot_id}", provider_schema=successor.PROVIDER_RECORD,
            provider_sha256=pin(f"{slot_id} provider"), job_origin="fixture",
            exchange_generation=successor.FIXTURE_GENERATION,
            request_schema_ref=successor.REQUEST, result_schema_ref=successor.RESULT,
            request_digest=pin(f"{slot_id} {operation_id} request"),
            result_digest=pin(f"{slot_id} {operation_id} result"),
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
        self.conformance = create_fixture_receipt_for_binding(
            self.binding, operation_id, conformance_kit_sha256=self.owner.conformance_kit_sha256,
            registry_generation=self.owner.registry_generation, now=self.now - timedelta(minutes=1),
            valid_for_seconds=120, authority_scope=self.owner.authority_scope(),
        )
        self.readback = self.fixture_readback(self.selected_admission)

    def fixture_admission(self, request_id, request_sha256):
        binding = self.binding
        held = {
            "attempt_id": "fixture-attempt", "operation": binding.operation_id,
            "request_id": request_id, "request_sha256": request_sha256,
            "installation_ref": binding.installation_ref, "slot_id": binding.slot_id, "provider_id": binding.provider_id,
            "provider_revision": binding.provider_revision, "manifest_sha256": binding.manifest_digest,
            "implementation_sha256": binding.implementation_sha256, "adapter_sha256": binding.adapter_sha256,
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
        self.assertIs(result["promotion"], False)
        self.assertEqual(result["reason"], reason)
        if reason in ("exchange_generation_mismatch", "receipt_registry_mismatch", "receipt_stale"):
            self.assertEqual((result["status"], result["rc"]), ("STALE", 4))

    def preflight(self, operation_id="record", transport="mcp_stdio", **changes):
        inputs = {"binding": self.binding, "owner": self.owner, "conformance": self.conformance,
                  "inspector": self.inspector, "readback": self.readback, "now": self.now}
        return self.gate.preflight(operation_id, transport, **(inputs | changes))

    def check(self, reason, **changes):
        self.assert_parked(self.preflight(**changes), reason)


class Q2AdmissionTests(Q2AdmissionFixture):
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

    def test_refuses_legacy_and_wrong_role_exchange_before_main(self):
        with patch.object(self.gate, "_production_park", wraps=self.gate._production_park) as main_gate:
            for fields in (
                {"request_schema_ref": "urn:rea.slot_request:v1", "result_schema_ref": "urn:rea.slot_result:v1"},
                {"request_schema_ref": "urn:rea.slot_request:v1#slot=replay"},
                {"result_schema_ref": "urn:rea.slot_result:v1#slot=replay"},
                {"request_schema_ref": None},
                {"result_schema_ref": None},
                {"provider_schema": "rea.provider/v1"},
                {"request_schema_ref": successor.REQUEST + "#slot=verify"},
                {"result_schema_ref": successor.RESULT + "#slot=replay&operation=record"},
            ):
                with self.subTest(fields=fields):
                    candidate = replace(self.binding, **fields)
                    receipt = create_fixture_receipt_for_binding(
                        candidate, "record", conformance_kit_sha256=self.owner.conformance_kit_sha256,
                        registry_generation=self.owner.registry_generation, now=self.now,
                        authority_scope=self.owner.authority_scope(),
                    )
                    self.check("profile_not_admitted", binding=candidate, conformance=receipt,
                               owner=replace(self.owner, binding=candidate))
            main_gate.assert_not_called()

        manifest = {**self.kit.manifest, "operations": [
            {**row, "role": "verify"} if row["id"] == "record" else row
            for row in self.kit.manifest["operations"]
        ]}
        self.gate = admission.AdmissionGate(SimpleNamespace(manifest=manifest))
        self.prepare_operation(manifest, "record")
        with patch.object(self.gate, "_production_park", wraps=self.gate._production_park) as main_gate:
            self.check("profile_not_admitted")
            main_gate.assert_not_called()

    def test_every_manifest_operation_reaches_main_gate_and_refuses_substitutions(self):
        manifests = Path(__file__).resolve().parents[2]
        export = (b'{"jsonrpc":"2.0","id":1,"method":"tools/call",'
                  b'"params":{"name":"export_evidence_bundle","arguments":{}}}\n')
        compare = (b'{"jsonrpc":"2.0","id":1,"method":"tools/call",'
                   b'"params":{"name":"compare_artifacts","arguments":{}}}\n')
        assignments = {
            "rust-anything": ("cli_argv", "none", {
                "record": ("cli_subcommand", ("record", "fixture-target")),
                "replay": ("host_composition", ("behaviour.replay", "diff")),
                "compare": ("host_composition", ("behaviour.compare", None)),
            }),
            "craft-anything": ("cli_argv", "none", {
                "record": ("host_composition", ("behaviour.record", None)),
                "replay": ("host_composition", ("behaviour.replay", None)),
                "compare": ("host_composition", ("behaviour.compare", None)),
            }),
            "rea": ("mcp_stdio", "jsonrpc_stdio", {
                "record": ("mcp_tool", export),
                "replay": ("host_composition", ("behaviour.replay", None)),
                "compare": ("mcp_tool", compare),
            }),
        }
        attempts = None
        launch_events = {"subprocess.Popen", "os.exec", "os.posix_spawn", "os.system", "os.fork", "os.forkpty"}

        def audit(event, _args):
            if attempts is not None and (event in launch_events or event.startswith("socket.")):
                attempts.append(event)
                raise AssertionError(f"unexpected fixture effect: {event}")

        sys.addaudithook(audit)
        attempts = []
        try:
            # The path cannot name an executable. A working hook sees the real
            # exec attempt and stops it before the OS is called.
            with self.assertRaisesRegex(AssertionError, "unexpected fixture effect: os.exec"):
                os.execv("/dev/null/q2-audit-control", ["q2-audit-control"])
            self.assertEqual(attempts, ["os.exec"])
        finally:
            attempts = None

        for slot, (transport, framing, operations) in assignments.items():
            manifest = json.loads((manifests / slot / f"{slot}.slot.json").read_bytes())
            self.assertEqual(manifest["status"], "not_installed")
            self.assertEqual({row["id"] for row in manifest["operations"]}, operations.keys())
            gate = admission.AdmissionGate(SimpleNamespace(manifest=manifest))
            for operation, (kind, expected_message) in operations.items():
                with self.subTest(slot=slot, operation=operation, transport=transport, kind=kind):
                    self.prepare_operation(manifest, operation)
                    binding = self.binding
                    self.assertEqual(binding.operation_binding["kind"], kind)
                    inputs = {"binding": binding, "owner": self.owner, "conformance": self.conformance,
                              "inspector": self.inspector, "readback": self.readback, "now": self.now}
                    cli_argv = ["fixture-target"] if kind == "cli_subcommand" else None

                    def round_trip(reason, *, wire=transport, response=expected_message,
                                   argv=cli_argv, reaches_transport=True, **changes):
                        nonlocal attempts
                        fake_transport = Mock(return_value=response)
                        effect_dispatch = Mock(side_effect=AssertionError("Q2 must not dispatch"))
                        attempts = []
                        try:
                            with (patch.object(gate, "_production_park", wraps=gate._production_park) as main_gate,
                                  patch.object(gate, "_matches_readback", wraps=gate._matches_readback) as readback_gate,
                                  patch.object(admission, "live_admission", wraps=admission.live_admission) as launch_gate):
                                stages = Mock()
                                stages.attach_mock(readback_gate, "readback")
                                stages.attach_mock(main_gate, "main")
                                stages.attach_mock(launch_gate, "launch")
                                result = gate.preflight_fixture(
                                    operation, wire, argv=argv, fixture_transport=fake_transport,
                                    effect_dispatch=effect_dispatch, **(inputs | changes),
                                )
                        finally:
                            observed = attempts
                            attempts = None
                        self.assertEqual(observed, [])
                        effect_dispatch.assert_not_called()
                        if reaches_transport:
                            fake_transport.assert_called_once_with(transport, framing, kind, expected_message)
                        else:
                            fake_transport.assert_not_called()
                        self.assert_parked(result, reason)
                        if reason == "production_gates_absent":
                            self.assertEqual([name for name, *_ in stages.mock_calls], ["readback", "main", "launch"])
                            readback_gate.assert_called_once_with(self.readback, self.owner, binding)
                            main_gate.assert_called_once_with(operation, transport)
                            launch_gate.assert_called_once_with(
                                binding, live_authority=None, operation_id=operation,
                                request_id=self.owner.request_id, attempt_id=self.owner.attempt_id,
                            )
                        else:
                            main_gate.assert_not_called()
                            launch_gate.assert_not_called()
                            self.assertNotIn("main_enrolment", result)
                        return result

                    result = round_trip("production_gates_absent")
                    self.assertEqual(result["main_enrolment"], {
                        "slot_id": slot, "adapter_id": binding.adapter_id, "operation_id": operation,
                        "transport": transport, "status": "AUSENTE", "reason": "main_not_enrolled: owner-pending: MAIN",
                    })
                    self.assertEqual(set(result["live_gates"].values()), {"AUSENTE"})

                    alternate = manifest["transport"]["alternates"][0]["kind"]
                    round_trip("operation_transport_not_declared", wire=alternate, reaches_transport=False)
                    changed_install = replace(binding, installation_ref="fixture:substituted")
                    wrong_index = {**self.readback.index, "operation": "other_operation"}
                    for reason, changes in (
                        ("owner_binding_mismatch", {"binding": changed_install}),
                        ("receipt_mismatch", {"binding": changed_install, "owner": replace(self.owner, binding=changed_install)}),
                        ("inspector_mismatch", {"inspector": RetentionIdentity(object(), self.inspector.principal)}),
                        ("receipt_stale", {"now": self.conformance.expires_at}),
                        ("retained_readback_mismatch", {"readback": replace(self.readback, index=wrong_index)}),
                    ):
                        with self.subTest(reason=reason):
                            round_trip(reason, **changes)
                    if kind == "cli_subcommand":
                        round_trip("fixture_carrier_mismatch", response=("other-subcommand", "fixture-target"))
                        round_trip("fixture_carrier_invalid", argv=[""], reaches_transport=False)
                    elif kind == "mcp_tool":
                        round_trip("fixture_carrier_mismatch", response=expected_message.replace(
                            binding.operation_binding["tool"].encode(), b"other_tool"))
                        round_trip("fixture_carrier_mismatch", response=expected_message.rstrip(b"\n"))
                    else:
                        mini_tool, native_call = expected_message
                        round_trip("fixture_carrier_mismatch", response=("other.tool", native_call))
                        round_trip("fixture_carrier_mismatch", response=(mini_tool, "other_native_call"))

    def test_exact_gate_rejects_coherent_scoped_substitutions_before_readback(self):
        with patch.object(self.gate, "_matches_readback", wraps=self.gate._matches_readback) as readback:
            for reason, variant in (
                ("receipt_mismatch", replace(self.binding, provider_sha256=pin("other provider"))),
                ("receipt_mismatch", replace(self.binding, adapter_sha256=pin("other adapter"))),
                ("receipt_mismatch", replace(self.binding, request_digest=pin("other request"))),
                ("job_origin_not_admitted", replace(self.binding, job_origin="live")),
                ("job_origin_not_admitted", replace(self.binding, job_origin=None)),
                ("exchange_generation_mismatch", replace(self.binding, exchange_generation=successor.GEN)),
                ("operation_binding_mismatch", replace(self.binding, required_effects=())),
                ("operation_binding_mismatch", replace(self.binding, role="verify")),
            ):
                with self.subTest(reason=reason, binding=variant):
                    self.check(reason, binding=variant, owner=replace(self.owner, binding=variant))
            other_inspector = RetentionIdentity(object(), "different-inspector")
            for changes in ({"writer_principal": "different-writer"}, {"denial_principal": "different-denial"},
                            {"denial_principal": self.owner.writer_principal}, {"inspector": other_inspector}):
                with self.subTest(authority=changes):
                    owner = replace(self.owner, **changes)
                    self.check("receipt_mismatch", owner=owner, inspector=owner.inspector)
            self.check("receipt_mismatch", conformance=replace(self.conformance, receipt_id="legacy-receipt"))
            readback.assert_not_called()


if __name__ == "__main__":
    unittest.main()
