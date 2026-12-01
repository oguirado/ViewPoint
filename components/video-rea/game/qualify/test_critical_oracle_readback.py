# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the frozen public oracle score and its independent CLI readback."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory.re_factory.kernel import canonical_s
from game.qualify import critical_oracle_readback as scoring
from game.qualify import test_modality_controls as fixture
from game.qualify.__main__ import main

AMBIGUOUS = ("synth_game", 192, 112, "v1-ambig-001", "a")


class CriticalOracleReadbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.builder = fixture.ModalityControlsTests()
        cls.builder.setUpClass()

    def setUp(self):
        self.scratch = Path(self.enterContext(TemporaryDirectory(dir=fixture.HERE)))

    def public_bundle(self, *, equal_crossing=None):
        bundle = self.builder.fixture()
        for arm in fixture.ARM_STREAMS:
            refusal = self.builder.row(bundle[2], AMBIGUOUS, arm)
            refusal.update(terminal="refused", occurrences=[])
            if arm != equal_crossing:
                replay = self.builder.row(bundle[2], fixture.CROSS, arm)
                repeated = replay["occurrences"][3]
                if arm == "binary-only":
                    repeated["event_t_us"] += 1
                else:
                    repeated["vision"]["presentation"]["pts_ticks"] += 1
        return bundle

    def write(self, name, document):
        path = self.scratch / f"{name}.json"
        path.write_bytes(canonical_s(document))
        return str(path), fixture.digest(document)

    def pinned_index(self, bundle):
        assignment, *journals = bundle
        for journal in journals:
            journal["assignment_sha256"] = fixture.digest(assignment)
        options = ["--modality-canary", fixture.CANARY]
        pins = {}
        for name, document in zip(("assignment", *fixture.SIDES), bundle, strict=True):
            path, pins[name] = self.write(name, document)
            options.extend((f"--modality-{name}", path, f"--modality-{name}-sha256", pins[name]))
        built = self.builder.command(*options, "--build-modality-index")
        self.assertEqual(("rea.game.modality_index_build/v1", "PASS"),
                         (built["schema"], built["status"]))
        return options, pins, built["index"], built["index_sha256"]

    def score(self, options, index_source):
        path, pin = index_source
        return self.builder.command(*options, "--score-critical-oracles",
                                    "--modality-index", path, "--modality-index-sha256", pin)

    def seek(self, options, index_source, identity, boundary):
        path, pin = index_source
        return self.builder.command(*options, "--modality-index", path, "--modality-index-sha256", pin,
                                    "--modality-assignment-id", identity, "--modality-boundary", str(boundary))

    @staticmethod
    def row(arm, case):
        return next(row for row in arm["oracles"] if (row["fixture"]["case_id"], row["fixture"]["arm"]) == case[3:])

    def test_fresh_reader_scores_all_modalities_and_retains_first_divergence(self):
        options, pins, index, index_pin = self.pinned_index(self.public_bundle())
        source = self.write("index", index)
        self.assertEqual(index_pin, source[1])
        scored = self.score(options, source)
        self.assertEqual((scoring.SCHEMA, "fixture", False, "PASS"),
                         tuple(scored[key] for key in ("schema", "origin", "promotion", "status")))
        self.assertEqual(pins, scored["input_sha256"])
        self.assertEqual(index_pin, scored["index_sha256"])
        self.assertEqual(scoring.INVENTORY_SHA256, scored["inventory_sha256"])
        self.assertEqual(scoring.public_bank.INVENTORY_SHA256, scored["public_bank_sha256"])
        self.assertEqual({"branches": 7, "assigned_by_modality": dict.fromkeys(fixture.ARM_STREAMS, 7)},
                         scored["bank_coverage"])
        self.assertEqual(set(fixture.ARM_STREAMS), scored["arms"].keys())
        self.assertTrue(all(case["incomplete_completed_sides"] == [] for case in index["cases"].values()))
        refused_seek = self.seek(options, source, "v1-ambig-001/a/joined", 1)
        self.assertEqual("FAIL", refused_seek["status"])
        self.assertEqual("abstain", refused_seek["indexed_readback"]["verdict"])
        self.assertEqual([], refused_seek["indexed_readback"]["incomplete_completed_sides"])
        for arm, result in scored["arms"].items():
            with self.subTest(arm=arm):
                self.assertEqual(("PASS", 7, 7, 0, []), tuple(result[key] for key in
                                 ("status", "numerator", "assigned_denominator", "critical_false_equivalences",
                                  "unresolved_rows")))
                self.assertEqual({"numerator": 2, "assigned_denominator": 2, "unresolved": 0}, result["critical"])
                self.assertEqual({"numerator": 5, "assigned_denominator": 5, "unresolved": 0}, result["other"])
                refusal = self.row(result, AMBIGUOUS)
                self.assertEqual(("refusal", "refusal", "abstain"),
                                 tuple(refusal[key] for key in ("expected", "observed", "indexed_verdict")))
                self.assertEqual({"original": "completed", "reconstruction": "refused"}, refusal["terminals"])
                crossing = self.row(result, fixture.CROSS)
                self.assertEqual("mismatch", crossing["observed"])
                issue = crossing["first_divergence"]
                self.assertEqual(index["cases"][crossing["assignment_id"]]["first_divergence"], issue)
                if arm == "binary-only":
                    self.assertEqual((3, "event_t_us"), (issue["tick"], issue["field"]))
                else:
                    self.assertEqual((3, "presentation.pts_ticks", 60, 61),
                                     tuple(issue[key] for key in ("tick", "field", "expected", "observed")))
                    self.assertEqual((60, 61), tuple(issue["observed_presentations"][side]["pts_ticks"]
                                                     for side in fixture.SIDES))

    def test_critical_false_equivalence_fails_only_the_affected_modality(self):
        options, _, index, _ = self.pinned_index(self.public_bundle(equal_crossing="joined"))
        scored = self.score(options, self.write("index", index))
        self.assertEqual("FAIL", scored["status"])
        self.assertEqual({"vision-only": "PASS", "binary-only": "PASS", "joined": "FAIL"},
                         {arm: value["status"] for arm, value in scored["arms"].items()})
        joined = scored["arms"]["joined"]
        self.assertEqual((6, 7, 1), tuple(joined[key] for key in
                         ("numerator", "assigned_denominator", "critical_false_equivalences")))
        self.assertEqual({"numerator": 5, "assigned_denominator": 5, "unresolved": 0}, joined["other"])
        crossing = self.row(joined, fixture.CROSS)
        self.assertEqual(("mismatch", "match", None),
                         tuple(crossing[key] for key in ("expected", "observed", "first_divergence")))
        self.assertEqual(dict.fromkeys(fixture.SIDES, "completed"), crossing["terminals"])

    def test_missing_occurrences_stay_unresolved_in_the_critical_denominator(self):
        for empty_sides in (fixture.SIDES, ("reconstruction",)):
            with self.subTest(empty_sides=empty_sides):
                bundle = self.public_bundle(equal_crossing="joined")
                for side, journal in zip(fixture.SIDES, bundle[1:], strict=True):
                    if side in empty_sides:
                        self.builder.row(journal, fixture.CROSS, "joined")["occurrences"] = []
                options, _, index, _ = self.pinned_index(bundle)
                scored = self.score(options, self.write("index", index))
                joined = scored["arms"]["joined"]
                crossing = self.row(joined, fixture.CROSS)
                self.assertEqual(("INCOMPLETE", "INCOMPLETE", 6, 7),
                                 (scored["status"], joined["status"], joined["numerator"],
                                  joined["assigned_denominator"]))
                self.assertEqual({"numerator": 1, "assigned_denominator": 2, "unresolved": 1},
                                 joined["critical"])
                self.assertEqual(("mismatch", "AUSENTE", "mismatch", 0), tuple(crossing[key] for key in
                                 ("expected", "observed", "indexed_verdict", "verified_prefix_occurrences")))
                self.assertEqual(dict.fromkeys(fixture.SIDES, "completed"), crossing["terminals"])
                issue = crossing["first_divergence"]
                self.assertEqual((0, "missing_occurrence", list(empty_sides)),
                                 (issue["tick"], issue["field"], issue["missing_sides"]))
                self.assertEqual([crossing["assignment_id"]],
                                 [row["assignment_id"] for row in joined["unresolved_rows"]])

    def assert_incomplete_completed_ticks(self, bundle, case, side, divergence, prefix):
        options, pins, index, index_pin = self.pinned_index(bundle)
        source = self.write("index", index)
        self.assertEqual(index_pin, source[1])
        scored = self.score(options, source)
        self.assertEqual(pins, scored["input_sha256"])
        self.assertEqual(index_pin, scored["index_sha256"])
        self.assertEqual({"branches": 7, "assigned_by_modality": dict.fromkeys(fixture.ARM_STREAMS, 7)},
                         scored["bank_coverage"])
        self.assertEqual("INCOMPLETE", scored["status"])
        self.assertEqual({"vision-only": "PASS", "binary-only": "PASS", "joined": "INCOMPLETE"},
                         {arm: result["status"] for arm, result in scored["arms"].items()})
        joined = scored["arms"]["joined"]
        self.assertEqual((6, 7), (joined["numerator"], joined["assigned_denominator"]))
        self.assertEqual({"numerator": 1, "assigned_denominator": 2, "unresolved": 1}, joined["critical"])
        row = self.row(joined, case)
        self.assertEqual(("AUSENTE", "completed"), (row["observed"], row["terminals"][side]))
        self.assertEqual([{"fixture": row["fixture"], "assignment_id": row["assignment_id"],
                           "reason": f"completed tick coverage AUSENTE for {side}"}], joined["unresolved_rows"])
        issue = row["first_divergence"]
        identity = row["assignment_id"]
        self.assertEqual(("mismatch", prefix, *divergence),
                         (row["indexed_verdict"], row["verified_prefix_occurrences"], issue["tick"], issue["field"]))

        indexed = index["cases"][identity]
        direct = self.builder.command(*options)
        self.assertEqual(("rea.game.modality_result/v1", "FAIL"), (direct["schema"], direct["status"]))
        direct_case = next(case for case in direct["arms"]["joined"]["cases"] if case["assignment_id"] == identity)
        seek = self.seek(options, source, identity, len(indexed["boundaries"]) - 1)
        self.assertEqual("FAIL", seek["status"])
        for result in (indexed, direct_case, seek["indexed_readback"]):
            self.assertEqual(("mismatch", prefix, issue, [side]), tuple(result[key] for key in (
                "verdict", "verified_prefix_occurrences", "first_divergence", "incomplete_completed_sides")))
        return joined

    def test_truncated_completed_original_cannot_earn_refusal_credit(self):
        bundle = self.public_bundle()
        original = self.builder.row(bundle[1], AMBIGUOUS, "joined")
        del original["occurrences"][1:]
        joined = self.assert_incomplete_completed_ticks(
            bundle, AMBIGUOUS, "original", (0, "missing_occurrence"), prefix=0)
        self.assertEqual("refused", self.row(joined, AMBIGUOUS)["terminals"]["reconstruction"])
        self.assertEqual("mismatch", self.row(joined, fixture.CROSS)["observed"])

    def test_completed_original_must_match_its_tape_to_earn_refusal_credit(self):
        identity = "v1-ambig-001/a/joined"
        for mutation in ("intact", "drop_actions", "shift_pts"):
            with self.subTest(mutation=mutation):
                bundle = self.public_bundle()
                assigned = self.builder.row(bundle[0], AMBIGUOUS, "joined")["occurrences"]
                original = self.builder.row(bundle[1], AMBIGUOUS, "joined")["occurrences"]
                self.assertEqual(list(range(5)), [row["tick"] for row in assigned])
                self.assertEqual([1] * 5, [len(row["actions"]) for row in assigned])
                if mutation == "drop_actions":
                    for occurrence in original:
                        occurrence["actions"] = []
                elif mutation == "shift_pts":
                    original[-1]["vision"]["presentation"]["pts_ticks"] += 1

                options, pins, index, index_pin = self.pinned_index(bundle)
                if mutation == "drop_actions":
                    self.assertEqual("3804b76b9695eb57a1de7ba63ec733fde283a08aca6f55e6157656cd7f06c675",
                                     index_pin)
                source = self.write("index", index)
                self.assertEqual(index_pin, source[1])
                reopened = self.seek(options, source, identity, 0)["indexed_readback"]
                self.assertEqual(pins, reopened["input_sha256"])
                self.assertEqual({"original": original, "reconstruction": []}, reopened["occurrences_from_boundary"])
                self.assertEqual({"original": "completed", "reconstruction": "refused"}, reopened["terminals"])
                self.assertEqual(("abstain", 0, []), tuple(reopened[key] for key in (
                    "verdict", "verified_prefix_occurrences", "incomplete_completed_sides")))
                self.assertEqual((0, "missing_occurrence"), tuple(reopened["first_divergence"][key]
                                                                 for key in ("tick", "field")))

                scored = self.score(options, source)
                self.assertEqual(pins, scored["input_sha256"])
                self.assertEqual(index_pin, scored["index_sha256"])
                joined = scored["arms"]["joined"]
                row = self.row(joined, AMBIGUOUS)
                self.assertEqual((identity, "refusal", "abstain"), tuple(row[key] for key in (
                    "assignment_id", "expected", "indexed_verdict")))
                self.assertEqual(7, joined["assigned_denominator"])
                if mutation == "intact":
                    self.assertEqual(("PASS", "PASS", "refusal"), (scored["status"], joined["status"], row["observed"]))
                    self.assertEqual({"numerator": 2, "assigned_denominator": 2, "unresolved": 0}, joined["critical"])
                    self.assertEqual([], joined["unresolved_rows"])
                    continue

                self.assertEqual(("INCOMPLETE", "INCOMPLETE", "AUSENTE"),
                                 (scored["status"], joined["status"], row["observed"]))
                self.assertEqual({"numerator": 1, "assigned_denominator": 2, "unresolved": 1}, joined["critical"])
                self.assertEqual([{"assignment_id": identity, "fixture": row["fixture"], "reason": row["unresolved_reason"]}],
                                 joined["unresolved_rows"])
                self.assertEqual(reopened["first_divergence"], row["first_divergence"])
                if mutation == "drop_actions":
                    self.assertEqual({"field": "wender_action", "expected": assigned[0]["actions"][0],
                                      "observed": None, "side": "original", "step": 0, "tick": 0},
                                     row["original_tape_divergence"])
                else:
                    pts = assigned[-1]["presentation"]["pts_ticks"]
                    self.assertEqual([entry["actions"] for entry in assigned], [entry["actions"] for entry in original])
                    self.assertEqual({"field": "presentation.pts_ticks", "expected": pts,
                                      "observed": pts + 1, "side": "original", "tick": assigned[-1]["tick"]},
                                     row["original_tape_divergence"])

    def test_completed_reconstruction_with_wrong_tail_cannot_earn_mismatch_credit(self):
        for replace_final_tick in (False, True):
            with self.subTest(replace_final_tick=replace_final_tick):
                bundle = self.public_bundle()
                reconstruction = self.builder.row(bundle[2], fixture.CROSS, "joined")
                tail = reconstruction["occurrences"].pop()
                if replace_final_tick:
                    reconstruction["occurrences"].append({**tail, "tick": tail["tick"] + 1})
                joined = self.assert_incomplete_completed_ticks(
                    bundle, fixture.CROSS, "reconstruction", (3, "presentation.pts_ticks"), prefix=3)
                self.assertEqual("refusal", self.row(joined, AMBIGUOUS)["observed"])

    def test_shared_pts_shift_does_not_witness_a_difference_between_journals(self):
        bundle = self.public_bundle(equal_crossing="joined")
        for journal in bundle[1:]:
            replay = self.builder.row(journal, fixture.CROSS, "joined")
            replay["occurrences"][3]["vision"]["presentation"]["pts_ticks"] += 1
        options, _, index, _ = self.pinned_index(bundle)
        joined = self.score(options, self.write("index", index))["arms"]["joined"]
        crossing = self.row(joined, fixture.CROSS)
        self.assertEqual(("INCOMPLETE", "AUSENTE", "mismatch"),
                         (joined["status"], crossing["observed"], crossing["indexed_verdict"]))
        self.assertEqual({"numerator": 1, "assigned_denominator": 2, "unresolved": 1}, joined["critical"])
        issue = crossing["first_divergence"]
        self.assertEqual((3, "presentation.pts_ticks", 60, 61),
                         tuple(issue[key] for key in ("tick", "field", "expected", "observed")))
        self.assertEqual((61, 61), tuple(issue["observed_presentations"][side]["pts_ticks"]
                                         for side in fixture.SIDES))

    def test_action_and_effect_diagnostics_require_a_cross_journal_difference(self):
        for field, section, value in (("wender_action", "actions", "action_sha256"),
                                      ("same_build_effect_conflict", "binary", "effect_sha256")):
            for shared in (False, True):
                with self.subTest(field=field, shared=shared):
                    bundle = self.public_bundle(equal_crossing="joined")
                    for journal in bundle[1:] if shared else bundle[2:]:
                        row = self.builder.row(journal, fixture.CROSS, "joined")["occurrences"][1]
                        changed = row[section][0] if section == "actions" else row[section]
                        changed[value] = fixture.digest("changed public fixture observation")
                    options, _, index, _ = self.pinned_index(bundle)
                    joined = self.score(options, self.write("index", index))["arms"]["joined"]
                    crossing = self.row(joined, fixture.CROSS)
                    self.assertEqual(field, crossing["first_divergence"]["field"])
                    self.assertEqual(("INCOMPLETE", "AUSENTE") if shared else ("PASS", "mismatch"),
                                     (joined["status"], crossing["observed"]))

    def test_omitted_refusal_stays_in_the_assigned_denominator(self):
        bundle = self.public_bundle()
        missing = self.builder.row(bundle[2], AMBIGUOUS, "vision-only")
        bundle[2]["replays"].remove(missing)
        options, _, index, _ = self.pinned_index(bundle)
        scored = self.score(options, self.write("index", index))
        self.assertEqual("INCOMPLETE", scored["status"])
        self.assertEqual(missing["assignment_id"], scored["bank_offense"]["coordinate"]["assignment_id"])
        arm = scored["arms"]["vision-only"]
        self.assertEqual((6, 7), (arm["numerator"], arm["assigned_denominator"]))
        self.assertEqual({"numerator": 1, "assigned_denominator": 2, "unresolved": 1}, arm["critical"])
        row = self.row(arm, AMBIGUOUS)
        self.assertEqual(("refusal", "AUSENTE", "missing_replay"),
                         (row["expected"], row["observed"], row["terminals"]["reconstruction"]))
        self.assertEqual([{"fixture": row["fixture"], "assignment_id": missing["assignment_id"],
                           "reason": "replay_terminal_AUSENTE"}], arm["unresolved_rows"])

    def test_unknown_terminal_cannot_satisfy_an_expected_refusal(self):
        bundle = self.public_bundle()
        self.builder.row(bundle[2], AMBIGUOUS, "binary-only")["terminal"] = "unknown"
        options, _, index, _ = self.pinned_index(bundle)
        scored = self.score(options, self.write("index", index))
        arm = scored["arms"]["binary-only"]
        self.assertEqual(("INCOMPLETE", "INCOMPLETE", 6, 7),
                         (scored["status"], arm["status"], arm["numerator"], arm["assigned_denominator"]))
        row = self.row(arm, AMBIGUOUS)
        self.assertEqual(("abstain", "AUSENTE", "unknown"),
                         (row["indexed_verdict"], row["observed"], row["terminals"]["reconstruction"]))
        self.assertEqual([row["assignment_id"]], [item["assignment_id"] for item in arm["unresolved_rows"]])

    def test_forged_repinned_index_cannot_replace_independent_readback(self):
        options, _, index, _ = self.pinned_index(self.public_bundle(equal_crossing="joined"))
        original = index["cases"]["v1-cross-001/a/joined"]
        original.update(verdict="mismatch", first_divergence={"tick": 3, "field": "event_t_us"})
        scored = self.score(options, self.write("forged-index", index))
        self.assertEqual("FAIL", scored["status"])
        self.assertIn("occurrence index does not match the pinned assignment and journals", scored["reason"])
        for arm in scored["arms"].values():
            self.assertEqual((0, 7, 7), (arm["numerator"], arm["assigned_denominator"], len(arm["unresolved_rows"])))

    def test_repinned_index_cannot_hide_incomplete_completed_sides(self):
        bundle = self.public_bundle()
        self.builder.row(bundle[2], fixture.CROSS, "joined")["occurrences"].pop()
        options, _, index, pin = self.pinned_index(bundle)
        identity = "v1-cross-001/a/joined"
        case = index["cases"][identity]
        self.assertEqual(["reconstruction"], case["incomplete_completed_sides"])
        case["incomplete_completed_sides"] = []
        forged = self.write("forged-coverage", index)
        self.assertNotEqual(pin, forged[1])
        for result in (self.seek(options, forged, identity, 0), self.score(options, forged)):
            self.assertEqual("FAIL", result["status"])
            self.assertIn("occurrence index does not match the pinned assignment and journals", result["reason"])

    def test_missing_index_keeps_denominators_unresolved(self):
        options, _, _, pin = self.pinned_index(self.public_bundle())
        scored = self.score(options, (str(self.scratch / "missing-index.json"), pin))
        self.assertEqual("INCOMPLETE", scored["status"])
        self.assertIn("AUSENTE", scored["reason"])
        for arm in scored["arms"].values():
            self.assertEqual((0, 7, 7), (arm["numerator"], arm["assigned_denominator"], len(arm["unresolved_rows"])))

    def assert_inventory_refusal(self, inventory, reason, *, repin):
        path, pin = self.write("changed-inventory", inventory)
        unavailable = (self.scratch / "unopened", "a" * 64)
        with (patch.object(scoring, "INVENTORY", Path(path)),
              patch.object(scoring, "INVENTORY_SHA256", pin if repin else scoring.INVENTORY_SHA256),
              patch.object(scoring.public_bank, "read_public_bank") as open_candidates):
            report = scoring.qualify_critical_oracles(
                unavailable, unavailable, unavailable, unavailable, origin="fixture", canary=fixture.CANARY)
        open_candidates.assert_not_called()
        self.assertEqual("FAIL", report["status"])
        self.assertIn(reason, report["reason"])

    def test_duplicate_oracle_refuses_a_repinned_inventory(self):
        inventory = json.loads(scoring.INVENTORY.read_bytes())
        inventory["oracles"].append(inventory["oracles"][0])
        self.assert_inventory_refusal(inventory, "duplicate oracle branch", repin=True)

    def test_empty_critical_or_other_stratum_refuses_a_repinned_inventory(self):
        for critical in (True, False):
            with self.subTest(critical=critical):
                inventory = json.loads(scoring.INVENTORY.read_bytes())
                for row in inventory["oracles"]:
                    row["critical"] = critical
                self.assert_inventory_refusal(inventory, "empty critical or other oracle stratum", repin=True)

    def test_post_result_reclassification_fails_the_frozen_pin_before_candidate_reads(self):
        options, _, index, _ = self.pinned_index(self.public_bundle(equal_crossing="joined"))
        self.assertEqual(1, self.score(options, self.write("index", index))["arms"]["joined"][
            "critical_false_equivalences"])
        inventory = json.loads(scoring.INVENTORY.read_bytes())
        crossing = next(row for row in inventory["oracles"] if row["expected"] == "mismatch")
        crossing.update(critical=False, expected="match")
        self.assert_inventory_refusal(inventory, "pinned public fixture digest mismatch", repin=False)

    def test_live_and_heldout_refuse_before_any_evidence_read(self):
        flags = ["--require-modality", "--score-critical-oracles"]
        for origin, custody, reason in (
            ("live", [], "LIVE_EXECUTION_PARKED"),
            ("heldout", [], "LIVE_EXECUTION_PARKED"),
            ("fixture", ["--phase-verification", "unopened"], "held-out custody"),
            ("fixture", ["--runner-verification-sha256", "unopened"], "held-out custody"),
        ):
            with self.subTest(origin=origin, custody=custody):
                output = io.StringIO()
                with (redirect_stdout(output), patch.object(scoring, "_read") as open_score_input,
                      patch.object(scoring.public_bank, "read_public_bank") as open_candidates):
                    self.assertEqual(3, main(["--origin", origin, *flags, *custody]))
                open_score_input.assert_not_called()
                open_candidates.assert_not_called()
                report = json.loads(output.getvalue())["modality"]
                self.assertEqual(("fixture", False, "INCOMPLETE"),
                                 tuple(report[key] for key in ("origin", "promotion", "status")))
                self.assertIn(reason, report["reason"])
                self.assertNotIn("arms", report)


class OracleThresholdTests(unittest.TestCase):
    def score(self, other_matches, *, critical="mismatch", unknown=False):
        rows = [{"critical": True, "expected": "mismatch", "observed": critical}]
        for index in range(20):
            rows.append({"critical": False, "expected": "match",
                         "observed": "match" if index < other_matches else "mismatch"})
        if unknown:
            rows[-1].update(observed="AUSENTE", fixture={"case_id": "public-example"}, assignment_id="public-example",
                            unresolved_reason="no terminal")
        return scoring._score_arm(rows)

    def test_exact_95_percent_passes(self):
        result = self.score(19)
        self.assertEqual(("PASS", 19, 20), (result["status"], result["other"]["numerator"],
                                           result["other"]["assigned_denominator"]))

    def test_one_more_miss_fails(self):
        result = self.score(18)
        self.assertEqual(("FAIL", 18, 20), (result["status"], result["other"]["numerator"],
                                           result["other"]["assigned_denominator"]))

    def test_critical_false_equivalence_blocks_a_passing_aggregate(self):
        result = self.score(20, critical="match")
        self.assertGreaterEqual(result["numerator"] * 100, 95 * result["assigned_denominator"])
        self.assertEqual(("FAIL", 1), (result["status"], result["critical_false_equivalences"]))

    def test_other_wrong_critical_classification_also_blocks(self):
        result = self.score(20, critical="refusal")
        self.assertEqual(("FAIL", 0, 0),
                         (result["status"], result["critical_false_equivalences"], result["critical"]["numerator"]))

    def test_unknown_other_blocks_even_at_the_threshold(self):
        result = self.score(19, unknown=True)
        self.assertEqual(("INCOMPLETE", 19, 20, 1), (result["status"], result["other"]["numerator"],
                                                    result["other"]["assigned_denominator"],
                                                    len(result["unresolved_rows"])))
