# SPDX-License-Identifier: AGPL-3.0-only
"""Independent RF-A workload checks and discriminating RF-M timing controls."""

from copy import deepcopy
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from engine.trials import pairs

from .. import measure_pilot, trials
from ..actuation import test_actuation
from ..actuation.test_retained_receipt import published
from ..kernel import KernelError, sha256_strict
from ..measure_contract import contract
from . import test_trials


CELLS = ("M-CAP-60FPS", "M-CAP-STOP", "M-CAP-RJOURNAL")
# Inclusive sequence bounds of the independent A1 vector, excluding its anchor.
TARGETS = {
    "web_app": ("D0", 11, 12, []),
    "desktop_program": ("D1", 11, 13, [(12, 12)]),
    "small_game": ("D2", 11, 14, [(12, 13)]),
}


class CapsuleWorkTests(unittest.TestCase):
    def test_replay_reproduces_each_target_workload_and_open_disposition(self):
        report = trials.replay()
        self.assertEqual(report, trials.replay())
        for target, (rung, first_seq, last_seq, gaps) in TARGETS.items():
            _, playbox, journal, recordings = test_actuation.fixture(target, rung)
            journal_rows = [json.loads(line) for line in journal.splitlines()]
            receipt_bytes, pin = published(target)
            source = json.loads(receipt_bytes)
            drops = sum(end - start + 1 for start, end in gaps)
            frames = last_seq - first_seq + 1
            attempts = len(recordings)
            reopened_steps = sum(len(json.loads(raw)["steps"]) for _, raw in recordings.values())
            denominators = {
                "M-CAP-60FPS": {"eligible_frames": frames * attempts,
                                "reopened_frames": (frames - drops) * attempts,
                                "declared_drops": drops * attempts},
                "M-CAP-STOP": {"eligible_attempts": attempts, "stopped_attempts": attempts},
                "M-CAP-RJOURNAL": {"eligible_journal_steps": len(journal_rows) * attempts,
                                   "replayed_journal_steps": reopened_steps},
            }
            for cell in CELLS:
                with self.subTest(target=target, cell=cell):
                    row = report["cells"][cell]
                    binding = row["capsule_work"][target]
                    work = binding["workload"]
                    self.assertEqual((row["disposition"], row["value_id"], row["promotion"]),
                                     ("OPEN", None, False))
                    self.assertIn("missing_capsule_timing_seal", row["reasons"])
                    self.assertIn("missing_matched_aa", row["reasons"])
                    self.assertEqual(binding, trials.reopen_capsule_work(cell, target))
                    self.assertEqual(binding["workload_sha256"], sha256_strict(work).sha256)
                    self.assertEqual(work["denominator"], denominators[cell])
                    self.assertEqual((work["target_kind"], work["target_sha256"], work["generation"]),
                                     (target, playbox["target_sha256"], playbox["actor"]["generation"]))
                    self.assertEqual(work["playbox_case_sha256"], sha256_strict(playbox).sha256)
                    self.assertEqual(work["actuation_receipt_sha256"], pin)
                    self.assertEqual(work["journal"]["sha256"], test_actuation.digest(journal))
                    self.assertEqual(work["journal"]["head_sha256"], source["journal"]["head_sha256"])
                    self.assertEqual(work["pilot_contract_sha256"], row["contract_sha256"])
                    pilot = contract.read_contract(measure_pilot.SEALED / f"{cell}.contract.json")
                    self.assertEqual(binding["comparison"], {
                        "baseline_id": pilot["baseline_id"], "candidate_id": pilot["candidate_id"],
                        "aa_id": pilot["baseline_id"],
                    })
                    for sample, actual in zip(work["samples"], source["samples"], strict=True):
                        self.assertEqual(sample["id"], actual["id"])
                        self.assertEqual(sample["guest_sha256"], actual["guest_sha256"])
                        if cell == "M-CAP-60FPS":
                            self.assertEqual(
                                [(gap["from_seq"], gap["to_seq"]) for gap in sample["frames"]["gaps"]],
                                gaps,
                            )
                            self.assertEqual(sample["queue"], actual["playbox"]["queue"])
                        elif cell == "M-CAP-STOP":
                            self.assertEqual(sample["terminal_packet_sha256"],
                                             actual["playbox"]["terminal_packet_sha256"])
                            self.assertIsNone(sample["physical_retirement"])
                        else:
                            recorded = json.loads(recordings[sample["id"]][1])
                            self.assertEqual([(row["step"], row["frame_seq"]) for row in sample["steps"]],
                                             [(row["step"], row["frame_seq"]) for row in recorded["steps"]])

    def test_foreign_raw_journal_fails_retained_receipt_replay(self):
        clean = test_actuation.fixture("web_app", "D0")
        foreign = test_actuation.fixture("desktop_program", "D1")[2]
        self.assertEqual(len(clean[2].splitlines()), len(foreign.splitlines()))
        self.assertNotEqual(clean[2], foreign)
        with patch.object(test_actuation, "fixture", return_value=(*clean[:2], foreign, clean[3])):
            with self.assertRaisesRegex(KernelError, "journal_predecessor_mismatch"):
                trials.reopen_capsule_work("M-CAP-RJOURNAL", "web_app")

    def test_live_refusal_precedes_receipt_and_timing_reads(self):
        with patch.object(trials, "_reopen_pilot") as reopen:
            outcome = trials.review_fixture_trial({"evidence_origin": "live"}, None, cleanup_states={})
        reopen.assert_not_called()
        self.assertIn("LIVE_EXECUTION_PARKED", outcome["reasons"])
        self.assertEqual(outcome["firecracker_n1_product"], "HOLD")
        for gate in ("signed_live_baseline", "qualified Q8 channel",
                     "Atalaya Unit 19 REA-CAPSULE (C4/C5)", "accepted_live_stage"):
            self.assertEqual(outcome["live_gates"][gate], trials.ABSENT)
        self.assertFalse(outcome["promotion"])


class CapsuleTimingTests(unittest.TestCase):
    @staticmethod
    def pin(record, workload, pilot_oracle):
        workload_pin = sha256_strict(workload).sha256
        oracle_pin = sha256_strict({
            "pilot_oracle_sha256": pilot_oracle, "workload_sha256": workload_pin,
        }).sha256
        record.update(workload_sha256=workload_pin, oracle_sha256=oracle_pin)
        record["quality_guard"]["oracle_sha256"] = oracle_pin

    def setup_trial(self, cell="M-CAP-STOP", target="desktop_program"):
        self.target = target
        self.work = trials.reopen_capsule_work(cell, target)
        record = contract.read_contract(measure_pilot.SEALED / f"{cell}.contract.json")
        self.pilot_oracle = record["oracle_sha256"]
        record.update(mode="decision", min_blocks=10, offered_schedule=[
            {"block_id": f"block-{n}", "session_id": f"trial-{n}", "offsets_ns": [0],
             "stratum": record["strata"][0]} for n in range(10)
        ])
        self.pin(record, self.work["workload"], self.pilot_oracle)
        self.record = record
        self.aa_record = deepcopy(record)
        self.aa_record.update(mode="aa", candidate_id=self.record["baseline_id"])
        for block in self.aa_record["offered_schedule"]:
            for field in ("block_id", "session_id"):
                block[field] = "aa-" + block[field]

    @staticmethod
    def rows(record, cut, digest):
        source = pairs.Source(cut * 64, digest * 64, 1)
        rows = test_trials.TrialGuardTest.make_rows(record, source)
        rows["finishes"] = [replace(row, output_sha256=record["workload_sha256"])
                            for row in rows["finishes"]]
        return rows

    def inputs(self, *, decision_rows=None, aa_rows=None, with_aa=True):
        decision_rows = self.rows(self.record, "1", "2") if decision_rows is None else decision_rows
        cleanup = {(row.session_id, row.arm): "confirmed_retired" for row in decision_rows["windows"]}
        decision = test_trials.TrialGuardTest.evidence(self.record, decision_rows)
        aa = None
        if with_aa:
            aa_rows = self.rows(self.aa_record, "3", "4") if aa_rows is None else aa_rows
            cleanup.update({(row.session_id, row.arm): "confirmed_retired" for row in aa_rows["windows"]})
            aa = self.aa_record, test_trials.TrialGuardTest.evidence(self.aa_record, aa_rows)
        return decision, aa, cleanup

    def review(self, **kwargs):
        decision, aa, cleanup = self.inputs(**kwargs)
        return trials.review_fixture_trial(self.record, decision, aa=aa, cleanup_states=cleanup,
                                           capsule_target=self.target)

    def test_bound_decision_and_disjoint_aa_reopen_for_every_cell_and_target(self):
        for target in TARGETS:
            for cell in CELLS:
                with self.subTest(target=target, cell=cell):
                    self.setup_trial(cell, target)
                    decision, aa, cleanup = self.inputs()
                    result = self.review()
                    self.assertEqual(trials.review_fixture_trial(
                        deepcopy(self.record), replace(decision, medicion=pairs.Seal(decision.medicion.data)),
                        aa=(deepcopy(aa[0]), replace(aa[1], medicion=pairs.Seal(aa[1].medicion.data))),
                        cleanup_states=dict(cleanup),
                        capsule_target=target,
                    ), result)
                    self.assertEqual(result["capsule_work"], self.work)
                    self.assertEqual(result["reasons"], ["signed_live_baseline_absent"])
                    self.assertEqual((result["disposition"], result["value_id"], result["promotion"]),
                                     ("OPEN", None, False))
                    self.assertIsNotNone(result["aa_summary_sha256"])
                    self.assertEqual(result["denominators"],
                                     {arm: {"scheduled": 10, "verified": 10, "paired": 10}
                                      for arm in pairs.ARMS})

    def test_missing_timing_seal_keeps_offered_denominators_and_open(self):
        self.setup_trial()
        _, aa, cleanup = self.inputs()
        result = trials.review_fixture_trial(self.record, None, aa=aa, cleanup_states=cleanup,
                                             capsule_target=self.target)
        self.assertEqual((result["disposition"], result["summary_sha256"], result["aa_summary_sha256"]),
                         ("OPEN", None, None))
        self.assertIn("missing_capsule_timing_seal", result["reasons"])
        self.assertEqual(result["denominators"], {arm: {"scheduled": 10, "verified": 0, "paired": 0}
                                                  for arm in pairs.ARMS})

    def test_missing_or_incomplete_aa_keeps_open(self):
        self.setup_trial()
        aa_rows = self.rows(self.aa_record, "3", "4")
        aa_rows["finishes"].pop()
        for result in (self.review(with_aa=False), self.review(aa_rows=aa_rows)):
            self.assertEqual((result["disposition"], result["aa_summary_sha256"]), ("OPEN", None))
            self.assertIn("missing_matched_aa", result["reasons"])

    def test_missing_work_binding_cannot_emit_a_qualified_timing_summary(self):
        self.setup_trial()
        decision, aa, cleanup = self.inputs()
        result = trials.review_fixture_trial(self.record, decision, aa=aa, cleanup_states=cleanup)
        self.assertEqual((result["disposition"], result["summary_sha256"], result["aa_summary_sha256"]),
                         ("OPEN", None, None))
        self.assertIn("missing_capsule_work_binding", result["reasons"])
        self.assertIsNone(result["engine_resolution"])
        self.assertNotIn("undrained_lease", result["reasons"])
        self.assertEqual(result["denominators"]["B"], {"scheduled": 10, "verified": 0, "paired": 0})

    def test_aa_stop_survives_missing_capsule_target_and_decision_timing(self):
        self.setup_trial()
        aa_rows = self.rows(self.aa_record, "3", "4")
        aa_rows["finishes"][0] = replace(aa_rows["finishes"][0], disposition="stopped",
                                         output_sha256=None, oracle_verified=False)
        decision, aa, cleanup = self.inputs(aa_rows=aa_rows)
        for evidence, target in ((decision, self.target), (None, self.target),
                                 (decision, None), (None, None)):
            with self.subTest(target=target, has_decision_timing=evidence is not None):
                result = trials.review_fixture_trial(self.record, evidence, aa=aa,
                                                     cleanup_states=cleanup, capsule_target=target)
                self.assertEqual(result["disposition"], "SAFETY_STOP")
                self.assertIsNone(result["aa_summary_sha256"])
                self.assertIn("missing_matched_aa", result["reasons"])
                self.assertNotIn("undrained_lease", result["reasons"])
                if evidence is not None and target is not None:
                    self.assertEqual(result["engine_resolution"], "UNDER_TARGET")
                    self.assertIsNotNone(result["summary_sha256"])
                    verified = 10
                else:
                    self.assertIsNone(result["engine_resolution"])
                    self.assertIsNone(result["summary_sha256"])
                    verified = 0
                self.assertEqual(result["denominators"], dict.fromkeys(
                    pairs.ARMS, {"scheduled": 10, "verified": verified, "paired": verified},
                ))
                if target is None:
                    self.assertIn("missing_capsule_work_binding", result["reasons"])
                if evidence is None:
                    self.assertIn("missing_capsule_timing_seal", result["reasons"])

    def test_rejects_declared_drop_counted_as_delivered_even_when_resealed(self):
        self.setup_trial("M-CAP-60FPS")
        work = deepcopy(self.work["workload"])
        work["denominator"]["declared_drops"] -= 1
        work["denominator"]["reopened_frames"] += 1
        frames = work["samples"][0]["frames"]
        frames["declared_dropped"] -= 1
        frames["payloads_reopened"] += 1
        frames["gaps"].clear()
        self.pin(self.record, work, self.pilot_oracle)
        with self.assertRaisesRegex(contract.ContractError, "capsule comparison workload binding mismatch"):
            self.review(with_aa=False)

    def test_rejects_removed_stopped_attempt_even_when_totals_match_subset(self):
        self.setup_trial()
        work = deepcopy(self.work["workload"])
        work["samples"].pop()
        work["denominator"] = {"eligible_attempts": 1, "stopped_attempts": 1}
        self.pin(self.record, work, self.pilot_oracle)
        with self.assertRaisesRegex(contract.ContractError, "capsule comparison workload binding mismatch"):
            self.review(with_aa=False)

    def test_rejects_same_size_foreign_journal_and_stale_generation(self):
        self.setup_trial("M-CAP-RJOURNAL", "web_app")
        foreign = trials.reopen_capsule_work("M-CAP-RJOURNAL", "desktop_program")["workload"]
        self.assertEqual(foreign["denominator"], self.work["workload"]["denominator"])
        self.assertEqual(foreign["generation"], self.work["workload"]["generation"])
        self.assertNotEqual(foreign["journal"]["sha256"], self.work["workload"]["journal"]["sha256"])
        for change in ({"journal": foreign["journal"]}, {"generation": foreign["generation"] - 1}):
            with self.subTest(change=change):
                self.pin(self.record, {**self.work["workload"], **change}, self.pilot_oracle)
                with self.assertRaisesRegex(contract.ContractError, "capsule comparison workload binding mismatch"):
                    self.review(with_aa=False)

    def test_rejects_aa_arm_reuse_by_assignment_or_source_under_fresh_labels(self):
        for overlap in ("session_id", "block_id", "cut_id", "source_digest"):
            with self.subTest(overlap=overlap):
                self.setup_trial()
                if overlap in ("session_id", "block_id"):
                    blocks = self.aa_record["offered_schedule"], self.record["offered_schedule"]
                    blocks[0][0][overlap] = blocks[1][0][overlap]
                aa_rows = self.rows(self.aa_record, "1" if overlap == "cut_id" else "3",
                                    "2" if overlap == "source_digest" else "4")
                with self.assertRaisesRegex(contract.ContractError, "capsule A/A timing arm reused"):
                    self.review(aa_rows=aa_rows)

    def test_rejects_output_digest_substitution_and_foreign_comparison_id(self):
        self.setup_trial()
        rows = self.rows(self.record, "1", "2")
        rows["finishes"][0] = replace(rows["finishes"][0], output_sha256="0" * 64)
        with self.assertRaisesRegex(contract.ContractError, "capsule timing output binding mismatch"):
            self.review(decision_rows=rows)
        self.record["candidate_id"] = "foreign-candidate"
        with self.assertRaisesRegex(contract.ContractError, "capsule comparison workload binding mismatch"):
            self.review(with_aa=False)
        self.record["cell"] = "foreign-cell"
        with self.assertRaisesRegex(contract.ContractError, "capsule measurement question and cell mismatch"):
            self.review(with_aa=False)

    def test_stopped_timing_attempt_stays_in_scheduled_denominator(self):
        self.setup_trial()
        rows = self.rows(self.record, "1", "2")
        index = next(i for i, row in enumerate(rows["finishes"]) if ":B:" in row.attempt_id)
        rows["finishes"][index] = replace(rows["finishes"][index], disposition="stopped",
                                          output_sha256=None, oracle_verified=False)
        result = self.review(decision_rows=rows)
        self.assertEqual(result["disposition"], "SAFETY_STOP")
        self.assertEqual(result["denominators"]["B"], {"scheduled": 10, "verified": 9, "paired": 9})
        rows["finishes"].pop(index)
        result = self.review(decision_rows=rows)
        self.assertIn("unverified_scheduled_attempts", result["reasons"])
        self.assertEqual(result["denominators"]["B"], {"scheduled": 10, "verified": 9, "paired": 9})
