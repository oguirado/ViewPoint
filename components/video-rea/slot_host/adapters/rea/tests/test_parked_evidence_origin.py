# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen historical Q1 evidence and follow Q2's parked refusal end to end."""

from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from contracts.ext import successor
from slot_host.adapters.rea import admission
from slot_host.adapters.rea.tests import command_roundtrip_cases, test_q2_admission
from slot_host.runtime.evidence_projection import jcs_bytes


COMPONENT = Path(__file__).resolve().parents[4]
RECEIPT = "slot_host/projections/Q1_OFFLINE_CONFORMANCE.json"
RECEIPT_SHA256 = "cb2836dce20249033eae4ad1cc3df2952397499e1ef2ff504fe3c3144209e9f8"
GENERATION = "03fe9862f4a32603d26c41646fd3ad4d9970dca21917b81f19fff80f3f287359"
FIXTURES = "slot_host.projections.q1_fixtures"
PROBE = '''\
import json
import os
import sys

sys.modules["slot_host.projections.q1_fixtures"] = None

def record(kind):
    os.write(2, (json.dumps({"kind": kind}) + "\\n").encode())

def guard(event, args):
    if event == "builtins.input":
        record("prompt")
        record("wait")
    if event.startswith("socket.") or event in {
        "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty",
    }:
        record("unexpected_effect")
        raise RuntimeError(f"unexpected inspection effect: {event}")
    if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
        record("unexpected_effect")
        raise RuntimeError(f"inspection tried to write: {args[0]}")

sys.addaudithook(guard)
record("probe_ready")
'''


class ParkedEvidenceOriginTests(test_q2_admission.Q2AdmissionFixture):
    def test_reopens_history_and_runs_exact_parked_action_with_current_fixtures_unavailable(self):
        raw = (COMPONENT / RECEIPT).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), RECEIPT_SHA256)
        historical = json.loads(raw)
        self.assertEqual(historical["exchange_generation"], GENERATION)
        historical_gate = admission.AdmissionGate(self.kit, exchange_generation=GENERATION)

        with (patch.dict(sys.modules, {FIXTURES: None}),
              patch("subprocess.Popen", side_effect=AssertionError("provider start")),
              patch("socket.socket", side_effect=AssertionError("socket open")),
              patch.object(admission, "legacy_parity", wraps=admission.legacy_parity) as replay):
            refusal = self.preflight()
            matrix = self.gate.install_matrix()
        replay.assert_called_once_with(self.kit)
        historical_q1 = historical_gate.install_matrix()["q1"]
        self.assertEqual((historical_q1["receipt"], historical_q1["sha256"], historical_q1["exchange_generation"]),
                         (RECEIPT, RECEIPT_SHA256, GENERATION))
        self.assertEqual(historical_q1["fixture_operations"], historical["successor"])

        self.assert_parked(refusal, "production_gates_absent")
        exact_scope = {"slot_id": "rea", "adapter_id": "rea.mcp.v1", "operation_id": "record",
                       "transport": "mcp_stdio"}
        self.assertEqual(refusal["missing_owner_binding"], {**exact_scope, "status": "AUSENTE"})
        action = refusal["next_action"]
        self.assertEqual(action, {
            "argv": [sys.executable, "-B", "-m", "slot_host.adapters.rea.adapter_gate", "--install-matrix"],
            "cwd": str(COMPONENT),
            "expected_exit_code": 0,
        })
        retry = refusal["retry_condition"]
        self.assertEqual(retry, {
            "predicate": "install_matrix_reports_ready_binding", **exact_scope, "automatic_retry": False,
            "required_row_evidence": ["owner_binding", "live_admission_receipt"],
            "required_applicable_gate_status": "PASS", "blocked_live_status": "LIVE_EXECUTION_PARKED",
            "timeout_ms": 5_000, "max_readbacks": 1,
        })

        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as probe:
            scratch = Path(probe)
            (scratch / "sitecustomize.py").write_text(PROBE, encoding="utf-8")
            events = []
            timeout = retry["timeout_ms"] / 1_000
            with subprocess.Popen(
                action["argv"], cwd=action["cwd"], stdin=subprocess.DEVNULL,
                env=os.environ | {"PYTHONPATH": probe}, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as child:
                try:
                    stdout, stderr = child.communicate(timeout=timeout)
                except subprocess.TimeoutExpired:
                    events.append({"kind": "wait", "source": "deadline"})
                    child.kill()
                    stdout, stderr = child.communicate(timeout=timeout)
            self.assertEqual(child.returncode, action["expected_exit_code"], stderr)
            events.extend(json.loads(line) for line in stderr.splitlines())
            self.assertNotIn("unexpected_effect", {event["kind"] for event in events})
            events.append({"kind": "exit", "code": child.returncode})
            events.append({"kind": "cleanup", "reaped": not Path(f"/proc/{child.pid}").exists()})
            self.assertEqual(admission.operator_touch_counts([events]), {
                "operator_touches": 0, "operator_owned_steps": 0,
            })

            changed = scratch / Path(RECEIPT).name
            changed.write_bytes(raw + b"\n")
            with (patch.dict(admission._Q1_RECEIPTS, {GENERATION: (str(changed), RECEIPT_SHA256)}),
                  patch.object(admission, "legacy_parity") as replay):
                with self.assertRaisesRegex(ValueError, "Q1_CONFORMANCE: digest mismatch"):
                    historical_gate.install_matrix()
            replay.assert_not_called()

        inspected = json.loads(stdout)
        self.assertEqual(inspected, matrix)
        self.assert_parked(inspected, "production_gates_absent")
        self.assertNotIn("next_action", inspected)
        self.assertNotIn("retry_condition", inspected)
        self.assertEqual(inspected["slot_id"], retry["slot_id"])
        self.assertEqual(inspected["adapter_id"], retry["adapter_id"])
        transports = inspected["operations"][retry["operation_id"]]["transports"]
        row = transports[retry["transport"]]
        self.assertEqual(row["binding"], {"kind": "mcp_tool", "tool": "export_evidence_bundle"})
        self.assertEqual(row["owner_binding"], refusal["missing_owner_binding"]["status"])
        self.assertEqual(row["live_status"], retry["blocked_live_status"])
        absent_evidence = [field for field in retry["required_row_evidence"]
                           if row.get(field) in (None, "", "AUSENTE")]
        self.assertEqual(absent_evidence, ["owner_binding", "live_admission_receipt"])
        gate_statuses = set(inspected["live_gates"].values())
        self.assertEqual(gate_statuses, {"AUSENTE"})
        retry_ready = (
            not absent_evidence and row["live_status"] != retry["blocked_live_status"]
            and gate_statuses == {retry["required_applicable_gate_status"]}
        )
        self.assertFalse(retry_ready)
        self.assert_parked(transports["cli_argv"], "operation_transport_not_declared")
        self.assertIsNone(transports["cli_argv"]["binding"])
        for key in ("operator_touches", "operator_owned_steps"):
            self.assertIsNone(refusal[key])
            self.assertIsNone(inspected[key])

        q1 = inspected["q1"]
        self.assertEqual(q1["exchange_generation"], successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION)
        self.assertEqual(q1["legacy_polarities"], historical["legacy"]["polarities"])
        self.assertIs(q1["legacy_byte_parity"], True)
        self.assertEqual(q1["spawn_refusal"], historical["spawn_refusal"])
        self.assertEqual(q1["checks"], {
            "legacy_parity": {"origin": "current_attempt", "ran_this_attempt": True, "status": "PASS"},
            "receipt_readback": {"origin": "current_attempt", "ran_this_attempt": True, "status": "PASS"},
            "successor_conformance": {"origin": "historical_receipt", "ran_this_attempt": False, "status": "PASS"},
            "spawn_refusal": {"origin": "historical_receipt", "ran_this_attempt": False},
        })
        self.assertEqual(q1["successor_transport"], "AUSENTE")
        self.assertEqual(q1["current_successor_conformance"], {"status": "unverified", "fixture_inputs": "AUSENTE"})
        self.assertEqual(q1["current_spawn_refusal"], {"status": "unverified", "process_starts": None})

        cli_binding = replace(self.binding, transport_kind="cli_argv",
                              manifest_digest=test_q2_admission.pin("cli manifest"),
                              operation_binding={"kind": "cli_subcommand", "argv": ["record"]})
        cli_receipt = replace(self.conformance, manifest_digest=cli_binding.manifest_digest)
        cli_admission = self.fixture_admission(self.owner.request_id, self.owner.request_sha256)
        cli_admission["manifest_sha256"] = cli_binding.manifest_digest
        del cli_admission["admission_sha256"]
        cli_admission["admission_sha256"] = sha256(jcs_bytes(cli_admission)).hexdigest()
        self.check("operation_binding_mismatch", binding=cli_binding)
        self.check("owner_binding_mismatch", owner=replace(self.owner, binding=cli_binding))
        self.check("receipt_mismatch", conformance=cli_receipt)
        self.check("retained_readback_mismatch", readback=self.fixture_readback(cli_admission),
                   owner=replace(self.owner, admission_sha256=cli_admission["admission_sha256"]))
        self.check("receipt_invalid", conformance=q1)
        self.check("receipt_stale", now=self.conformance.expires_at)

    def test_incomplete_observations_leave_touch_counts_unknown(self):
        ready = {"kind": "probe_ready"}
        exited = {"kind": "exit", "code": 0}
        reaped = {"kind": "cleanup", "reaped": True}
        complete = [ready, exited, reaped]
        for observations, expected_count in (
            (None, 1), ([], 1), ([complete], 2), ([complete], 0),
            ([[exited, reaped]], 1), ([[ready, reaped]], 1), ([[ready, exited]], 1),
            ([[ready, exited, {"kind": "cleanup", "reaped": False}]], 1),
            ([complete, [ready, exited]], 2),
        ):
            with self.subTest(observations=observations, expected_count=expected_count):
                self.assertEqual(admission.operator_touch_counts(observations, expected_count=expected_count), {
                    "operator_touches": None, "operator_owned_steps": None,
                })

    def test_complete_observations_count_touched_processes_and_owned_steps(self):
        ready = {"kind": "probe_ready"}
        exited = {"kind": "exit", "code": 0}
        reaped = {"kind": "cleanup", "reaped": True}
        records = [
            [ready, {"kind": "prompt"}, {"kind": "wait"}, exited, reaped],
            [ready, {"kind": "wait"}, exited, reaped],
            [ready, {"kind": "approval_requested"}, exited, reaped],
            [ready, {"kind": "exit", "code": 1, "blocked": True}, reaped],
            [ready, {"kind": "operator_owned_step"}, exited, reaped],
            [ready, exited, reaped],
        ]
        self.assertEqual(admission.operator_touch_counts(records, expected_count=len(records)), {
            "operator_touches": 4, "operator_owned_steps": 1,
        })

    def test_recognized_foreign_fixture_generation_cannot_read_back_history(self):
        generation = successor.PUBLISHED_PORTABLE_FIXTURE_GENERATION
        gate = admission.AdmissionGate(self.kit, exchange_generation=generation)
        published = gate.install_matrix()["q1"]
        self.assertEqual((published["receipt"], published["sha256"], published["exchange_generation"]),
                         ("slot_host/projections/Q1_PORTABLE_OFFLINE_CONFORMANCE.json",
                          "f0a038049e5bee450f7b1cd75fb4d0f6ac73a49d3b9d635ff9c3226cd2cad7cb", generation))
        with (patch.dict(admission._Q1_RECEIPTS, {generation: (RECEIPT, RECEIPT_SHA256)}),
              patch.object(admission, "legacy_parity") as replay):
            with self.assertRaisesRegex(successor.SelectionError, "STALE_EXCHANGE_GENERATION: Q1_CONFORMANCE"):
                gate.install_matrix()
        replay.assert_not_called()


class OwnerCommandRoundtripTests(command_roundtrip_cases.RoundtripCases):
    """Byte-exact owner command replay. The frozen owner command selects this module, so it collects the cases."""
