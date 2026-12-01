"""RF-M fixture replay and adverse controls."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from engine.trials import pairs

from .. import measure_pilot, measure_pilot2
from ..measure_contract import contract
from ..measure_contract import seals
from . import reopen_video_pilot, replay, review_fixture_trial
from .__main__ import main


class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = replay()

    def test_replay_covers_every_accepted_cell_by_stage(self):
        stages = {
            "M-CAP-60FPS": "capture",
            "M-CAP-RJOURNAL": "rewind",
            "M-CAP-STOP": "playbox start/stop",
            "M-K-VALID": "plan.compile",
            "M-A-OBS": "observe",
            "M-K-CANON": "kernel.canonicalize",
            "M-Q-AGENT-LOOP": "agent step",
            "M-Q-DATA-MOVEMENT": "report",
            "M-SEAM-Q1": "seam.q1.verify",
            "M-SEAM-Q1OPT": "seam.q1.confirm",
            "M-SEED-LOAD": "seed.load",
            "M-V-Q4": "align",
            "M-V-Q6": "segment",
            "M-V-Q7": "track",
            "Q-TORO-1": "toro_bridge",
            "Q-TORO-3": "toro_bridge",
            "Q-TORO-6": "toro_bridge",
        }
        cells = self.report["cells"]
        self.assertEqual({cell: row["stage_id"] for cell, row in cells.items()}, stages)
        for cell, row in cells.items():
            with self.subTest(cell=cell):
                self.assertEqual((row["disposition"], row["run_status"]), ("OPEN", "queued"))
                self.assertEqual((row["origin"], row["mode"]), ("fixture", "pilot"))
                self.assertIsNone(row["value_id"])
                self.assertIs(row["promotion"], False)
                self.assertIn("missing_matched_aa", row["reasons"])
        for cell in ("Q-TORO-1", "Q-TORO-3", "Q-TORO-6"):
            self.assertIn("D-TORO-STANDBY-NO-CONNECTION", cells[cell]["reasons"])
        self.assertEqual(
            {name: pin["sha256"] for name, pin in self.report["pilot_receipts"].items()},
            {"MCAP": "392955c09fb6ee077c024cbc64385a7709d44011996cff2b493c7e6ceaaa5776",
             "MCAP2": "18334cdb89f02757637d2fe42d9e513a5ed9b352218a775b7e8a82cf135470a8",
             "MCAP2-PUBLIC-VIDEO": measure_pilot2.PUBLIC_VIDEO_RECEIPT_SHA256},
        )
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main([]), 0)
        self.assertEqual(json.loads(output.getvalue()), self.report)
        repeated = StringIO()
        with redirect_stdout(repeated):
            self.assertEqual(main([]), 0)
        self.assertEqual(output.getvalue(), repeated.getvalue())

    def test_replay_advertises_the_pilot_used_by_video_review(self):
        for cell in ("M-V-Q4", "M-V-Q6", "M-V-Q7"):
            with self.subTest(cell=cell):
                row = self.report["cells"][cell]
                self.assertEqual(row["pilot"], "MCAP2-PUBLIC-VIDEO")
                self.assertEqual(row["contract_sha256"],
                                 sha256(contract.contract_bytes(reopen_video_pilot(cell))).hexdigest())

    def test_substituted_public_video_assignment_fails(self):
        replaced = measure_pilot2.PUBLIC_VIDEO_SEALED / "M-V-Q4.assignments.json"
        read_bytes = Path.read_bytes

        def substituted(path):
            data = read_bytes(path)
            return data + b" " if path == replaced else data

        with patch.object(Path, "read_bytes", substituted):
            with self.assertRaisesRegex(contract.ContractError, "M-V-Q4.assignments.json"):
                replay()

    def test_historical_values_stay_in_fixture_scope(self):
        cells = self.report["cells"]
        canon = cells["M-K-CANON"]["historical"]
        self.assertEqual(canon["fixture_aa"]["resolution"], "NOISE_FLOOR")
        self.assertEqual(canon["fixture_pilot"]["resolution"], "PILOT")
        self.assertEqual(canon["capture_profile"], "off")
        self.assertEqual(canon["eligible_floor"], "AUSENTE — no inventar")
        q1opt = cells["M-SEAM-Q1OPT"]["historical"]
        self.assertEqual(q1opt["value_id"],
                         "q1opt:sha256:f62662bed39eb3d75d4dbd6940096d1a581e9b6f3bce5d051abd2038767be592")
        self.assertEqual(q1opt["fixture_disposition"], "INSUFFICIENT")
        for historical in (canon, q1opt):
            self.assertEqual(historical["native_disposition"], "OPEN")
            self.assertEqual(historical["native_collector"], "collector_binding_absent")

    def test_substituted_sealed_assignment_fails(self):
        replaced = measure_pilot2.SEALED / "M-SEAM-Q1OPT.assignments.json"
        read_bytes = Path.read_bytes

        def substituted(path):
            data = read_bytes(path)
            return data + b" " if path == replaced else data

        with patch.object(Path, "read_bytes", substituted):
            with self.assertRaisesRegex(contract.ContractError, "M-SEAM-Q1OPT.assignments.json"):
                replay()

    def test_stale_receipt_fails_before_reducing_contracts(self):
        receipt = measure_pilot.SEALED / "receipt.json"
        read_bytes = Path.read_bytes

        def stale(path):
            return b"{}" if path == receipt else read_bytes(path)

        with patch.object(Path, "read_bytes", stale), patch.object(contract, "register") as register:
            with self.assertRaisesRegex(contract.ContractError, "receipt.json: seal digest mismatch"):
                replay()
            register.assert_not_called()

    def test_missing_historical_disposition_emits_no_replay(self):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
            main(["--evidence-root", str(Path(__file__).resolve().with_name("missing-evidence"))])
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("missing regular fixture file", stderr.getvalue())

    def test_live_and_scale_requests_refuse_before_readback(self):
        for request in ("live", "scale"):
            with self.subTest(request=request), patch(
                "factory.re_factory.trials.__main__.replay",
                side_effect=AssertionError("refusal tried to reopen fixture evidence"),
            ):
                output = StringIO()
                with redirect_stdout(output):
                    self.assertEqual(main([f"--{request}"]), 3)
                result = json.loads(output.getvalue())
                self.assertEqual(result, self.report[request])
                self.assertIs(result["promotion"], False)
        self.assertIn("LIVE_EXECUTION_PARKED", self.report["live"]["reasons"])
        scale = self.report["scale"]
        self.assertEqual(scale["minimum_concurrent_admitted_playboxes"], 4)
        self.assertEqual(scale["concurrent_admitted_playboxes"], "AUSENTE — no inventar")
        self.assertIn("insufficient_concurrent_admitted_playboxes", scale["reasons"])


class TrialGuardTest(unittest.TestCase):
    def setUp(self):
        self.source = pairs.Source("1" * 64, "2" * 64, 1)
        self.aa_source = pairs.Source("4" * 64, "5" * 64, 1)
        self.record = contract.read_contract(measure_pilot.SEALED / "M-K-VALID.contract.json")
        self.record.update(mode="decision", min_blocks=10)
        self.record["offered_schedule"] = [
            {"block_id": f"block-{n}", "session_id": f"trial-{n}", "offsets_ns": [0],
             "stratum": self.record["strata"][0]} for n in range(10)
        ]
        self.aa_record = deepcopy(self.record)
        self.aa_record.update(mode="aa", candidate_id=self.record["baseline_id"])
        for block in self.aa_record["offered_schedule"]:
            block["block_id"] = "aa-" + block["block_id"]
            block["session_id"] = "aa-" + block["session_id"]
        self.rows = self.make_rows(self.record, self.source)
        self.aa_rows = self.make_rows(self.aa_record, self.aa_source)
        _, assignment = contract.register(self.record)
        first_block = assignment.record(pairs.ASSIGNMENTS)["blocks"][0]
        candidate_id = next(row["attempt_id"] for row in first_block["attempts"] if row["arm"] == "B")
        self.candidate_finish = next(i for i, row in enumerate(self.rows["finishes"])
                                     if row.attempt_id == candidate_id)
        self.cleanup = {(row.session_id, row.arm): "confirmed_retired" for row in self.rows["windows"]}

    @staticmethod
    def make_rows(record, source):
        _, assignment = contract.register(record)
        rows = {"arrivals": [], "finishes": [], "windows": [], "drains": []}
        for block in assignment.record(pairs.ASSIGNMENTS)["blocks"]:
            for attempt in block["attempts"]:
                arm = attempt["arm"]
                session = block["session_id"]
                offered = block["order"].index(arm) * 100_000_000
                start = pairs.Tick(session, offered)
                work_end = pairs.Tick(session, offered + 50_000_000)
                end = pairs.Tick(session, offered + 60_000_000)
                latency = 10_000_000 if record["mode"] == "decision" and arm == "B" else 20_000_000
                finish = pairs.Tick(session, offered + latency)
                rows["arrivals"].append(pairs.Arrival(attempt["attempt_id"], record["witness_id"], start, source))
                rows["finishes"].append(pairs.Finish(
                    attempt["attempt_id"], record["witness_id"], start, finish, "completed",
                    source, "3" * 64, record["oracle_sha256"], True,
                ))
                rows["windows"].append(pairs.Window(
                    block["block_id"], arm, session, record["witness_id"], start, work_end, end, source,
                ))
                rows["drains"].append(pairs.Drain(
                    block["block_id"], arm, record["collector_id"], "boundary", end, source,
                    offered=1, unsampled=0, sampled=1, emitted=1, dropped=0, drained=1,
                    disposition="COMPLETE",
                ))
        return rows

    @staticmethod
    def evidence(record, rows):
        _, assignment = contract.register(record)
        return contract.seal_evidence(record, assignment, **rows)

    def cleanup_states(self, *, with_aa=True):
        cleanup = self.cleanup.copy()
        if with_aa:
            cleanup.update({(row.session_id, row.arm): "confirmed_retired" for row in self.aa_rows["windows"]})
        return cleanup

    def review(self, *, with_aa=True):
        aa = (self.aa_record, self.evidence(self.aa_record, self.aa_rows)) if with_aa else None
        result = review_fixture_trial(
            self.record, self.evidence(self.record, self.rows), aa=aa,
            cleanup_states=self.cleanup_states(with_aa=with_aa),
        )
        self.assertIs(result["promotion"], False)
        self.assertIsNone(result["value_id"])
        return result

    def test_clean_fixture_control_has_matched_aa_without_live_promotion(self):
        result = self.review()
        self.assertEqual(result["reasons"], ["signed_live_baseline_absent"])
        self.assertEqual(result["engine_resolution"], "UNDER_TARGET")
        self.assertEqual(result["disposition"], "OPEN")
        self.assertIsNotNone(result["aa_summary_sha256"])
        self.assertEqual(result["denominators"]["B"], {"scheduled": 10, "verified": 10, "paired": 10})

    def test_pinned_factory_seals_reopen_the_original_medicion_pair(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            reopened = []
            for record, rows in ((self.record, self.rows), (self.aa_record, self.aa_rows)):
                _, assignments = contract.register(record)
                collected = contract.seal_evidence(record, assignments, **rows)
                raw = pairs.seal_evidence(assignments, origin="fixture", **rows)
                self.assertEqual(collected.medicion.data, raw.data)
                self.assertEqual(json.loads(collected.binding.data), {
                    "schema": "re.measure-evidence-seal/v1",
                    "contract_sha256": sha256(contract.contract_bytes(record)).hexdigest(),
                    "assignments_sha256": assignments.digest,
                    "medicion_evidence_sha256": raw.digest,
                })
                retained_pin = collected.binding.sha256
                seals.store_seal(root, collected.binding.data)
                seals.store_seal(root, raw.data)
                reopened.append(seals.FactoryEvidence(
                    seals.read_seal(root / f"{retained_pin}.json", retained_pin),
                    pairs.Seal(seals.read_seal(root / f"{raw.digest}.json", raw.digest).data),
                ))
            result = review_fixture_trial(
                deepcopy(self.record), reopened[0], aa=(deepcopy(self.aa_record), reopened[1]),
                cleanup_states=self.cleanup_states(),
            )
        self.assertEqual(result, self.review())
        self.assertEqual((result["engine_resolution"], result["disposition"],
                          result["promotion"], result["value_id"]), ("UNDER_TARGET", "OPEN", False, None))

    def assert_rejected_before_reduction(self, primary, aa, reason):
        with patch.object(pairs, "summarize") as reducer:
            with self.assertRaisesRegex(contract.ContractError, reason):
                review_fixture_trial(*primary, aa=aa, cleanup_states=self.cleanup_states())
        reducer.assert_not_called()

    def test_changed_build_cannot_reuse_either_seal(self):
        primary = (self.record, self.evidence(self.record, self.rows))
        aa = (self.aa_record, self.evidence(self.aa_record, self.aa_rows))
        for index, (record, evidence) in enumerate((primary, aa)):
            with self.subTest(trial=("primary", "A/A")[index]):
                changed = {**record, "build_sha256": sha256(b"different build").hexdigest()}
                self.assertNotEqual(changed["build_sha256"], record["build_sha256"])
                self.assertEqual(contract.register(changed), contract.register(record))
                trials = [primary, aa]
                trials[index] = changed, evidence
                self.assert_rejected_before_reduction(*trials, "contract digest mismatch")

    def test_substituted_inner_evidence_cannot_reuse_either_outer_pin(self):
        primary = (self.record, self.evidence(self.record, self.rows))
        aa = (self.aa_record, self.evidence(self.aa_record, self.aa_rows))
        for index, ((record, evidence), rows) in enumerate(zip((primary, aa), (self.rows, self.aa_rows))):
            with self.subTest(trial=("primary", "A/A")[index]):
                changed_rows = {**rows, "finishes": rows["finishes"][1:]}
                substitute = self.evidence(record, changed_rows).medicion
                self.assertNotEqual(substitute.digest, evidence.medicion.digest)
                trials = [primary, aa]
                trials[index] = record, replace(evidence, medicion=substitute)
                self.assert_rejected_before_reduction(*trials, "Medicion evidence digest mismatch")

    def test_factory_receipt_bytes_must_match_the_retained_pin(self):
        evidence = self.evidence(self.record, self.rows)
        changed = replace(evidence.binding, data=evidence.binding.data + b" ")
        self.assert_rejected_before_reduction(
            (self.record, replace(evidence, binding=changed)), None, "factory evidence seal digest mismatch",
        )

    def test_factory_receipt_must_bind_registered_assignments(self):
        evidence = self.evidence(self.record, self.rows)
        receipt = json.loads(evidence.binding.data)
        _, foreign_assignments = contract.register(self.aa_record)
        receipt["assignments_sha256"] = foreign_assignments.digest
        data = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
        changed = replace(evidence, binding=seals.OpaqueSeal(data, sha256(data).hexdigest()))
        self.assert_rejected_before_reduction(
            (self.record, changed), None, "registered assignments digest mismatch",
        )

    def test_inner_evidence_must_name_the_same_registered_assignments(self):
        evidence = self.evidence(self.record, self.rows)
        foreign = self.evidence(self.aa_record, self.aa_rows).medicion
        receipt = json.loads(evidence.binding.data)
        receipt["medicion_evidence_sha256"] = foreign.digest
        data = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
        changed = seals.FactoryEvidence(seals.OpaqueSeal(data, sha256(data).hexdigest()), foreign)
        self.assert_rejected_before_reduction(
            (self.record, changed), None, "Medicion evidence assignments digest mismatch",
        )

    def test_unbound_medicion_seal_cannot_qualify_a_new_review(self):
        primary = (self.record, self.evidence(self.record, self.rows))
        aa = (self.aa_record, self.evidence(self.aa_record, self.aa_rows))
        for index, (record, evidence) in enumerate((primary, aa)):
            with self.subTest(trial=("primary", "A/A")[index]):
                trials = [primary, aa]
                trials[index] = record, evidence.medicion
                self.assert_rejected_before_reduction(*trials, "factory evidence binding required")

    def test_missing_aa_blocks(self):
        result = self.review(with_aa=False)
        self.assertIn("missing_matched_aa", result["reasons"])
        self.assertIsNone(result["aa_summary_sha256"])

    def test_reused_aa_sessions_do_not_count(self):
        for block in self.aa_record["offered_schedule"]:
            block["session_id"] = block["session_id"].removeprefix("aa-")
        self.aa_rows = self.make_rows(self.aa_record, self.aa_source)
        result = self.review()
        self.assertIn("missing_matched_aa", result["reasons"])
        self.assertIsNone(result["aa_summary_sha256"])

    def test_different_aa_offered_schedule_cannot_supply_floor(self):
        for n in (10, 11):
            self.aa_record["offered_schedule"].append({
                "block_id": f"aa-block-{n}", "session_id": f"aa-trial-{n}", "offsets_ns": [0],
                "stratum": self.aa_record["strata"][0],
            })
        self.aa_rows = self.make_rows(self.aa_record, self.aa_source)
        with self.assertRaisesRegex(contract.ContractError, "A/A offered schedule mismatch"):
            self.review()

    def test_reused_aa_assignment_or_source_under_fresh_sessions_cannot_supply_floor(self):
        for field in ("block_id", "cut_id", "source_digest"):
            with self.subTest(field=field):
                self.setUp()
                if field == "block_id":
                    self.aa_record["offered_schedule"][0][field] = self.record["offered_schedule"][0][field]
                source = pairs.Source(
                    self.source.cut_id if field == "cut_id" else self.aa_source.cut_id,
                    self.source.digest if field == "source_digest" else self.aa_source.digest,
                    1,
                )
                self.aa_rows = self.make_rows(self.aa_record, source)
                result = self.review()
                self.assertIn("missing_matched_aa", result["reasons"])
                self.assertIsNone(result["aa_summary_sha256"])
                self.assertIsNotNone(result["summary_sha256"])
                self.assertEqual(result["denominators"]["B"], {"scheduled": 10, "verified": 10, "paired": 10})

    def test_hidden_failure_stays_in_the_scheduled_denominator(self):
        self.rows["finishes"].pop(self.candidate_finish)
        result = self.review()
        self.assertIn("unverified_scheduled_attempts", result["reasons"])
        self.assertEqual(result["denominators"]["B"], {"scheduled": 10, "verified": 9, "paired": 9})

    def test_quality_loss_closes_candidate(self):
        index = self.candidate_finish
        self.rows["finishes"][index] = replace(self.rows["finishes"][index], oracle_verified=False)
        result = self.review()
        self.assertEqual(result["disposition"], "QUALITY_REGRESSION")
        self.assertEqual(result["denominators"]["B"]["scheduled"], 10)
        self.assertEqual(result["denominators"]["B"]["verified"], 9)

    def test_undrained_lease_blocks_despite_complete_recorder_drain(self):
        self.cleanup[("trial-0", "B")] = "unknown"
        result = self.review()
        self.assertIn("undrained_lease", result["reasons"])
        self.assertNotIn("incomplete_recorder_drain", result["reasons"])
        self.assertEqual(result["engine_resolution"], "UNDER_TARGET")

    def test_incomplete_recorder_drain_blocks_despite_retired_lease(self):
        self.rows["drains"][1] = replace(self.rows["drains"][1], drained=0, disposition="PENDING_DRAIN")
        result = self.review()
        self.assertIn("incomplete_recorder_drain", result["reasons"])
        self.assertEqual(result["engine_resolution"], "INCOMPLETE_WORKFLOW")

    def test_owner_stop_stays_terminal(self):
        index = self.candidate_finish
        self.rows["finishes"][index] = replace(self.rows["finishes"][index], disposition="stopped")
        result = self.review()
        self.assertEqual(result["disposition"], "SAFETY_STOP")

    def test_aa_owner_stop_stays_terminal_without_a_noise_floor(self):
        self.aa_rows["finishes"][0] = replace(self.aa_rows["finishes"][0], disposition="stopped")
        aa_summary = pairs.summarize(
            *contract.register(self.aa_record), self.evidence(self.aa_record, self.aa_rows).medicion,
        )
        self.assertEqual(aa_summary.record(pairs.SUMMARY)["resolution"], "SAFETY_STOP")
        result = self.review()
        self.assertEqual(result["disposition"], "SAFETY_STOP")
        self.assertIsNone(result["aa_summary_sha256"])
        self.assertIsNotNone(result["summary_sha256"])

    def test_live_contract_refuses_before_reading_attempts(self):
        self.record["evidence_origin"] = "live"
        evidence = Mock()
        result = review_fixture_trial(self.record, evidence, cleanup_states={})
        evidence.record.assert_not_called()
        self.assertEqual(result["live_gates"]["signed_live_baseline"], "AUSENTE — no inventar")
        self.assertIs(result["promotion"], False)


if __name__ == "__main__":
    unittest.main()
