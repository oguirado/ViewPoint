# SPDX-License-Identifier: AGPL-3.0-only
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from contracts.ext.verify import canonical_digest
from game.qualify.__main__ import main
from game.qualify.measure import readback_v1
from game.qualify.rules import S3_FIXTURES_SHA256, build_public_rule_set
from game.replay.records import rule_records
from game.scene.fixture_inputs import contract_catalog, pinned_bytes, reopen_public
from game.scene.tests.public_evidence import require_public_evidence_root
from source.records import canonical

HERE = Path(__file__).resolve().parent
V1 = HERE.parent / "scene/fixture_candidate"
V1_PIN = "023e986dc87a341e3641d714510a8ab3a0cc7e231207d0780da95766836a4d71"


def red_event(case, index):
    event, = (event for event in case["events"]
              if event["record"]["entity_ids"] == ["0:red:1"]
              and event["record"]["provenance"]["frame_index"] == index)
    return event


def event_ref(event):
    return {"schema": "rea.game.event/v1", "sha256": canonical_digest(event["record"])}


class RuleReadbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence_skip_reason = None
        try:
            evidence = require_public_evidence_root()
        except unittest.SkipTest as error:
            if "RF_V_PUBLIC_EVIDENCE" in os.environ:
                raise ValueError("RF_V_PUBLIC_EVIDENCE is empty") from error
            cls.evidence_skip_reason = str(error)
            return
        cls.prep = evidence / "replan/rf-v-fixture-prep"
        cls.visual = evidence / "seed/visual"
        cls.adverse = evidence / "seed/adverse"
        reopen_public(cls.prep, cls.visual)
        pinned_bytes(cls.adverse, "FIXTURES.json", S3_FIXTURES_SHA256)
        rows = readback_v1(V1, V1_PIN, origin="fixture")
        cases = {(case["case_id"], case["arm"]): case for case in rows}
        a = cases["v1-cross-001", "a"]
        b = cases["v1-cross-001", "b"]
        cls.foreign = red_event(cases["v1-ambig-001", "a"], 1)
        cls.contrary = red_event(b, 2)
        # Author the proposal independently of the mining and readback paths.
        visible = "red_mark_visible_before_step"
        controls = [("cross-a-visible", a, (1, 2, 3, 4), visible, "mark_moved", "witnessed", []),
                    ("cross-b-visible", b, (1, 2, 4), visible, "mark_moved", "unresolved",
                     [cls.contrary["witness"]]),
                    ("cross-b-unknown", b, (3,), "red_collision_enabled", "mark_visible_again", "unresolved", [])]
        cls.records = {digest: payload for case in rows for digest, payload in case["records"].items()}
        cls.records.update({canonical_digest(event["record"]): event["record"]
                            for case in rows for event in case["events"]})
        rules = [{"id": rule, "prestate": f"v1-cross-001/{case['arm']}/fixture_tick_ready",
                  "action": "advance_fixture_tick",
                  "guard": guard, "effect": effect, "observability": status, "counterexamples": contrary,
                  "event_refs": [event_ref(red_event(case, frame)) for frame in indexes]}
                 for rule, case, indexes, guard, effect, status, contrary in controls]
        events = sorted({ref["sha256"] for rule in rules for ref in rule["event_refs"]})
        provenance = [cls.records[digest]["provenance"] for digest in events]
        cls.model = {"schema": "rea.game.model/v1", "scene_ids": ["v1-cross-001"], "level_maps": [],
                     "entities": [], "events": events, "physics": None, "rules": [], "hud_and_menus": [],
                     "derived_from": sorted({p["frame_sha256"] for p in provenance}), "evidence": provenance}
        cls.catalog = contract_catalog()
        cls.proposal = rule_records(cls.model, rules, cls.catalog, cls.records)

    def setUp(self):
        if self.evidence_skip_reason is not None:
            self.skipTest(self.evidence_skip_reason)

    def run_cli(self, *args, origin="fixture"):
        out = StringIO()
        with redirect_stdout(out):
            rc = main(["--origin", origin, "--require-rules", *args])
        self.assertEqual(3, rc)
        report = json.loads(out.getvalue())
        self.assertEqual({"G2", "G3A", "G3B"}, report["gates"].keys())
        self.assertTrue(all(gate["status"] == "INCOMPLETE" and gate["rc"] == 3 and not gate["promotion"]
                            for gate in report["gates"].values()))
        self.assertFalse(report["rules"]["promotion"])
        return report["rules"]

    def qualify(self, proposal=None, *, pin=None, s3=None):
        with TemporaryDirectory(dir=HERE) as scratch:
            candidate = Path(scratch) / "rule_set.json"
            raw = canonical(self.proposal if proposal is None else proposal)
            candidate.write_bytes(raw)
            return self.run_cli("--v1", str(V1), "--v1-receipt-sha256", V1_PIN,
                                "--public-prep", str(self.prep), "--public-visual", str(self.visual),
                                "--public-adverse", str(self.adverse if s3 is None else s3), "--rule-set", str(candidate),
                                "--rule-set-sha256", pin if pin is not None else sha256(raw).hexdigest())

    def assert_refused(self, proposal, reason, **kwargs):
        report = self.qualify(proposal, **kwargs)
        self.assertEqual("FAIL", report["status"])
        self.assertIn(reason, report["reason"])
        self.assertNotIn("rules", report)

    def test_identical_pixels_count_by_distinct_presentation_occurrence(self):
        report = self.qualify()
        self.assertEqual("PASS", report["status"])
        self.assertEqual(V1_PIN, report["source_pins"]["v1_receipt_sha256"])
        self.assertEqual("84bd4968e9f1e4fca7290d75b538039220268c4b315675155586769f3e5daf4d",
                         report["source_pins"]["s2_seal_sha256"])
        self.assertEqual("39dcec84489e6ea47ed8d8477edf5d99f54488d206b27e2ed6c333414b4537d1",
                         report["source_pins"]["s3_fixtures_sha256"])
        self.assertEqual("S3-AMBIGUOUS-03", report["s3_event_control"])
        rule = report["rules"][0]
        self.assertEqual((4, "mark_moved"), (rule["support"], rule["unique_effect"]))
        self.assertEqual([1, 2, 3, 4], [r["witness"]["occurrence"]["frame_index"] for r in rule["occurrences"]])
        first, _, repeat_pixels, _ = rule["occurrences"]
        self.assertEqual(first["rgb_sha256"], repeat_pixels["rgb_sha256"])
        self.assertEqual(first["witness"]["occurrence"]["frame_sha256"],
                         repeat_pixels["witness"]["occurrence"]["frame_sha256"])
        self.assertEqual([20, 60], [r["witness"]["clock"]["pts_ticks"] for r in (first, repeat_pixels)])
        self.assertNotEqual(first["event_ref"], repeat_pixels["event_ref"])

    def test_miner_derives_counterexamples_and_deduplicates_reference(self):
        effects = {row["id"]: row["effect"] for row in self.proposal["rules"]}
        result = build_public_rule_set(V1, V1_PIN, prep=self.prep, visual=self.visual, adverse=self.adverse,
                                       origin="fixture", effects=effects)
        self.assertEqual(self.proposal, result)
        self.assertEqual("PASS", self.qualify(result)["status"])
        edited = deepcopy(result)
        # A candidate duplicating a reference is invalid even under a new pin.
        edited["rules"][0]["event_refs"].append(edited["rules"][0]["event_refs"][0])
        self.assert_refused(edited, "uniqueItems")

    def test_contrary_effect_remains_visible_and_withdraws_unique_claim(self):
        report = self.qualify()
        self.assertEqual("PASS", report["status"])
        visible, unknown = report["rules"][1:]
        self.assertEqual(2, visible["support"])
        self.assertIsNone(visible["unique_effect"])
        self.assertEqual(["support", "counterexample", "support"],
                         [row["disposition"] for row in visible["occurrences"]])
        contrary = visible["occurrences"][1]
        self.assertEqual("mark_not_visible", contrary["effect"])
        self.assertEqual(event_ref(self.contrary), contrary["event_ref"])
        self.assertEqual(self.contrary["witness"], contrary["witness"])
        self.assertEqual((False, 0, None), (unknown["guard_observed"], unknown["support"], unknown["unique_effect"]))
        self.assertEqual("unresolved_guard", unknown["occurrences"][0]["disposition"])

    def test_resealed_omitted_counterexample_is_refused(self):
        candidate = deepcopy(self.proposal)
        candidate["rules"][1]["counterexamples"] = []
        rule_records(self.model, candidate["rules"], self.catalog, self.records)
        self.assert_refused(candidate, "counterexample occurrence inventory mismatch")
        candidate["rules"][1]["event_refs"].remove(event_ref(self.contrary))
        self.assert_refused(candidate, "missing scheduled event reference")

    def test_resealed_foreign_case_reference_or_counterexample_is_refused(self):
        candidate = deepcopy(self.proposal)
        candidate["rules"][0]["event_refs"][0] = event_ref(self.foreign)
        rule_records(self.model, candidate["rules"], self.catalog, self.records)
        self.assert_refused(candidate, "foreign event reference for scheduled case and arm")
        candidate = deepcopy(self.proposal)
        candidate["rules"][1]["counterexamples"] = [self.foreign["witness"]]
        rule_records(self.model, candidate["rules"], self.catalog, self.records)
        self.assert_refused(candidate, "counterexample occurrence inventory mismatch")

    def test_resealed_unknown_guard_and_contradicted_claim_cannot_be_witnessed(self):
        for index in (1, 2):
            with self.subTest(index=index):
                candidate = deepcopy(self.proposal)
                candidate["rules"][index]["observability"] = "witnessed"
                rule_records(self.model, candidate["rules"], self.catalog, self.records)
                self.assert_refused(candidate, "observability exceeds or differs from reopened evidence")
        candidate["rules"][2]["guard"] = "red_mark_visible_before_step"
        self.assert_refused(candidate, "scheduled prestate, action or guard mismatch")

    def test_resealed_foreign_action_is_refused(self):
        candidate = deepcopy(self.proposal)
        candidate["rules"][0]["action"] = "press_right"
        rule_records(self.model, candidate["rules"], self.catalog, self.records)
        self.assert_refused(candidate, "scheduled prestate, action or guard mismatch")

    def test_mismatched_candidate_or_s3_pin_refuses_before_scoring(self):
        self.assert_refused(None, "fixture pin mismatch: rule_set.json", pin="0" * 64)
        with TemporaryDirectory(dir=HERE) as scratch:
            (Path(scratch) / "FIXTURES.json").write_text("[]\n", encoding="utf-8")
            self.assert_refused(None, "fixture pin mismatch: FIXTURES.json", s3=Path(scratch))

    def test_live_and_held_out_refuse_before_any_public_or_custody_read(self):
        with patch("game.qualify.rules.qualify_public_rules", side_effect=AssertionError("public read")), \
                patch("game.qualify.custody._pinned", side_effect=AssertionError("custody read")):
            for origin in ("live", "heldout"):
                report = self.run_cli("--rule-set", "/absent", origin=origin)
                self.assertEqual("INCOMPLETE", report["status"])
                self.assertIn("LIVE_EXECUTION_PARKED", report["reason"])
                self.assertNotIn("rules", report)
            report = self.run_cli("--phase-verification", "/absent", "--runner-verification-sha256", "0" * 64)
            self.assertEqual("INCOMPLETE", report["status"])
            self.assertIn("held-out custody", report["reason"])
            self.assertNotIn("rules", report)
