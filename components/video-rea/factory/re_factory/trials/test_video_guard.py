# SPDX-License-Identifier: AGPL-3.0-only
"""RF-V fixture quality readback through the RF-M trial reviewer."""

from contextlib import redirect_stderr
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from engine.trials import pairs
from game.qualify import test_replay_coverage as v2_tests
from game.qualify.custody import gate_dispositions
from game.qualify.measure import compare_observations
from game.qualify.replay_coverage import case_key, public_replay_trace

from .. import measure_pilot2
from ..kernel import canonical_s
from ..measure_contract import contract
from ..measure_contract.seals import FactoryEvidence, read_seal
from . import reopen_video_pilot, review_fixture_trial
from . import test_trials


class VideoGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Keep the shared fixture helper's candidate seals in this write surface.
        scratch = patch.object(v2_tests, "HERE", Path(__file__).resolve().parent)
        scratch.start()
        cls.addClassCleanup(scratch.stop)
        fixture = v2_tests.ReplayCoverageTests()
        fixture.setUpClass()
        cls.fixture = fixture
        cls.report = fixture.qualify()
        cls.report_bytes = canonical_s(cls.report)

    @staticmethod
    def decision_contract(cell="M-V-Q4"):
        record = reopen_video_pilot(cell)
        record.update(mode="decision", min_blocks=10, offered_schedule=[
            {"block_id": f"block-{stratum}-{n}", "session_id": f"decision-{stratum}-{n}", "offsets_ns": [0],
             "stratum": stratum} for stratum in record["strata"] for n in range(10)
        ])
        return record

    def setUp(self):
        self.source = pairs.Source("1" * 64, "2" * 64, 1)
        self.aa_source = pairs.Source("4" * 64, "5" * 64, 1)
        self.record = self.decision_contract()

    def trials(self, report_bytes):
        from . import video_oracle_sha256

        oracle = video_oracle_sha256(self.record, sha256(report_bytes).hexdigest())
        self.record["oracle_sha256"] = self.record["quality_guard"]["oracle_sha256"] = oracle
        aa = deepcopy(self.record)
        aa.update(mode="aa", candidate_id=aa["baseline_id"], candidate_profile=aa["reference_profile"])
        for block in aa["offered_schedule"]:
            block["block_id"] = "aa-" + block["block_id"]
            block["session_id"] = block["session_id"].replace("decision-", "aa-")
        return aa

    def make_evidence(self, record):
        source = self.aa_source if record["mode"] == "aa" else self.source
        rows = test_trials.TrialGuardTest.make_rows(record, source)
        cleanup = {(row.session_id, row.arm): "confirmed_retired" for row in rows["windows"]}
        return test_trials.TrialGuardTest.evidence(record, rows), cleanup

    def review(self, *, report_bytes=None, aa=None):
        evidence, cleanup = self.make_evidence(self.record)
        aa_trial = None
        if aa is not None:
            aa_evidence, aa_cleanup = self.make_evidence(aa)
            aa_trial = (aa, aa_evidence)
            cleanup.update(aa_cleanup)
        result = review_fixture_trial(
            self.record, evidence, aa=aa_trial, cleanup_states=cleanup, video_report=report_bytes,
        )
        self.assertFalse(result["promotion"])
        self.assertIsNone(result["value_id"])
        return result

    def test_disjoint_trials_reopen_frozen_inputs_and_repeat_disposition(self):
        aa = self.trials(self.report_bytes)
        decision, decision_cleanup = self.make_evidence(self.record)
        floor, aa_cleanup = self.make_evidence(aa)
        cleanup = decision_cleanup | aa_cleanup
        self.assertTrue(decision_cleanup.keys().isdisjoint(aa_cleanup))
        reviewed = review_fixture_trial(
            self.record, decision, aa=(aa, floor), cleanup_states=cleanup, video_report=self.report_bytes,
        )
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as scratch:
            root = Path(scratch)
            reopened = {}
            for name, evidence in (("decision", decision), ("aa", floor)):
                timing_path = root / f"{name}.json"
                timing_path.write_bytes(evidence.medicion.data)
                binding_path = root / f"{name}.binding.json"
                binding_path.write_bytes(evidence.binding.data)
                reopened[name] = FactoryEvidence(
                    read_seal(binding_path, evidence.binding.sha256),
                    pairs.Seal(timing_path.read_bytes()),
                )
            report_path = root / "v2.json"
            report_path.write_bytes(self.report_bytes)
            replayed = review_fixture_trial(
                deepcopy(self.record), reopened["decision"], aa=(deepcopy(aa), reopened["aa"]),
                cleanup_states=dict(cleanup), video_report=report_path.read_bytes(),
            )
        self.assertEqual(reviewed, replayed)
        self.assertEqual(("align", "M-V-Q4", "OPEN", None, False), (
            replayed["stage_id"], replayed["cell"], replayed["disposition"], replayed["value_id"],
            replayed["promotion"],
        ))
        self.assertEqual(["signed_live_baseline_absent"], replayed["reasons"])
        self.assertIsNotNone(replayed["aa_summary_sha256"])
        self.assertEqual({arm: {"scheduled": 30, "verified": 30, "paired": 30} for arm in ("A", "B")},
                         replayed["denominators"])
        self.assertEqual(self.report["strata"], replayed["video_quality"]["strata"])
        self.assertEqual(self.record["oracle_sha256"], replayed["video_quality"]["oracle_sha256"])
        self.assertEqual(self.record["quality_guard"], replayed["video_quality"]["quality_guard"])
        self.assertEqual(self.record["baseline_id"], replayed["video_quality"]["baseline_id"])
        self.assertEqual(self.report["public_schedule"]["sha256"],
                         replayed["video_quality"]["public_schedule_sha256"])

    def test_foreign_aa_baseline_or_cell_is_rejected(self):
        for field, value in (("baseline_id", "foreign-baseline"), ("cell", "M-V-Q7")):
            with self.subTest(field=field):
                aa = self.trials(self.report_bytes)
                aa[field] = value
                if field == "baseline_id":
                    aa["candidate_id"] = value
                with self.assertRaisesRegex(contract.ContractError, "A/A contract binding mismatch"):
                    self.review(report_bytes=self.report_bytes, aa=aa)

    def test_cli_quality_envelope_binds_segment_and_track(self):
        raw = canonical_s({"gates": gate_dispositions(origin="fixture"), "measurement": self.report})
        for cell, stage in (
            ("M-V-Q6", "segment"),
            ("M-V-Q7", "track"),
        ):
            with self.subTest(cell=cell):
                self.record = self.decision_contract(cell)
                aa = self.trials(raw)
                result = self.review(report_bytes=raw, aa=aa)
                self.assertEqual((cell, stage, "OPEN"),
                                 (result["cell"], result["stage_id"], result["disposition"]))
                self.assertEqual(self.report["strata"], result["video_quality"]["strata"])

    def test_public_pilot_repins_real_fixture_dimensions(self):
        receipt = measure_pilot2.verify_public_video()
        for cell, metadata in receipt["cells"].items():
            with self.subTest(cell=cell):
                pilot = reopen_video_pilot(cell)
                self.assertEqual(["WIDE.192x112", "synth_game.192x112", "synth_gui.640x360"], pilot["strata"])
                self.assertEqual(self.report["public_schedule"]["sha256"], metadata["workload"]["public_schedule_sha256"])
                self.assertEqual(measure_pilot2.RECEIPT_SHA256, metadata["workload"]["mcap2_receipt_sha256"])
                self.assertEqual(("fixture", "queued", False),
                                 (metadata["origin"], metadata["run_status"], metadata["promotion"]))

    def test_public_pilot_cli_refuses_live_mode_before_readback(self):
        from ..measure_pilot2 import __main__ as pilot_cli

        stderr = StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as refusal, patch.object(
                pilot_cli, "verify_public_video", side_effect=AssertionError("live pilot readback")):
            pilot_cli.main(["--public-video-fixture", "--mode", "live"])
        self.assertEqual(2, refusal.exception.code)
        self.assertIn("LIVE_EXECUTION_PARKED", stderr.getvalue())

    def test_aa_with_different_scheduled_denominator_is_rejected(self):
        aa = self.trials(self.report_bytes)
        aa["offered_schedule"].append({
            "block_id": "aa-extra", "session_id": "aa-extra", "offsets_ns": [0], "stratum": aa["strata"][0],
        })
        with self.assertRaisesRegex(contract.ContractError, "A/A offered schedule mismatch"):
            self.review(report_bytes=self.report_bytes, aa=aa)

    def test_foreign_trial_scope_cannot_reuse_oracle(self):
        for field, value in (
            ("stage_id", "track"), ("cell", "M-V-Q7"), ("strata", ["synth_gui.720p"]),
            ("baseline_id", "foreign-baseline"), ("offered_schedule", None), ("quality_guard", None),
        ):
            with self.subTest(field=field):
                self.record = self.decision_contract()
                self.trials(self.report_bytes)
                if field == "strata":
                    for block in self.record["offered_schedule"]:
                        block["stratum"] = value[0]
                if field == "offered_schedule":
                    self.record[field][0]["offsets_ns"] = [1]
                elif field == "quality_guard":
                    self.record[field]["non_inferiority_margin_ppm"] = 1
                else:
                    self.record[field] = value
                with self.assertRaisesRegex(contract.ContractError, "video pilot contract binding mismatch"):
                    self.review(report_bytes=self.report_bytes)

    def test_recomputed_oracle_cannot_authorize_unregistered_work(self):
        for field, changed in (("baseline_id", "foreign-baseline"), ("candidate_id", "foreign-candidate"),
                               ("stop_policy_sha256", "5" * 64), ("workload_sha256", "6" * 64),
                               ("strata", ["synth_gui.720p"]), ("strata", ["synth_gui.640x360"])):
            with self.subTest(field=field, changed=changed):
                self.record = self.decision_contract()
                self.record[field] = changed
                if field == "strata":
                    for block in self.record["offered_schedule"]:
                        block["stratum"] = changed[0]
                aa = self.trials(self.report_bytes)
                with self.assertRaisesRegex(contract.ContractError, "video pilot contract binding mismatch"):
                    self.review(report_bytes=self.report_bytes, aa=aa)

    def test_aa_cannot_substitute_pilot_workload(self):
        aa = self.trials(self.report_bytes)
        aa["workload_sha256"] = "6" * 64
        with self.assertRaisesRegex(contract.ContractError, "video pilot contract binding mismatch"):
            self.review(report_bytes=self.report_bytes, aa=aa)

    def test_substituted_report_bytes_are_rejected(self):
        aa = self.trials(self.report_bytes)
        substituted = canonical_s(self.fixture.qualify(replay_candidate={}))
        for raw in (self.report_bytes + b"\n", substituted):
            with self.subTest(report_sha256=sha256(raw).hexdigest()):
                with self.assertRaisesRegex(contract.ContractError, "video quality oracle binding mismatch"):
                    self.review(report_bytes=raw, aa=aa)

    def test_observation_only_report_cannot_supply_required_replay(self):
        raw = canonical_s(compare_observations(self.fixture.rows, self.fixture.rows, origin="fixture"))
        aa = self.trials(raw)
        with self.assertRaisesRegex(contract.ContractError, "pinned V2 replay report required"):
            self.review(report_bytes=raw, aa=aa)

    def test_resealed_report_cannot_shrink_pinned_denominators(self):
        report = deepcopy(self.report)
        gui = self.fixture.stratum(report, v2_tests.GUI)
        case = self.fixture.case(report, v2_tests.GUI)
        for row in (gui, case):
            row["scheduled_occurrences"] -= 1
            row["verified_prefix_occurrences"] -= 1
        for side in ("reference", "candidate"):
            case[side]["occurrences"] -= 1
        raw = canonical_s(report)
        aa = self.trials(raw)
        with self.assertRaisesRegex(contract.ContractError, "video case schedule mismatch"):
            self.review(report_bytes=raw, aa=aa)

    def test_resealed_matching_negative_event_counts_are_rejected(self):
        report = deepcopy(self.report)
        case = self.fixture.case(report, v2_tests.WIDE)
        for side in ("reference", "candidate"):
            case[side]["events"] = -1
        raw = canonical_s(report)
        aa = self.trials(raw)
        with self.assertRaisesRegex(contract.ContractError, "invalid V2 observation counts"):
            self.review(report_bytes=raw, aa=aa)

    def test_resealed_matching_counts_must_bind_pinned_reference_case(self):
        report = deepcopy(self.report)
        case = self.fixture.case(report, v2_tests.WIDE)
        for side in ("reference", "candidate"):
            case[side]["events"] += 1
        raw = canonical_s(report)
        aa = self.trials(raw)
        with self.assertRaisesRegex(contract.ContractError, "V2 reference counts mismatch"):
            self.review(report_bytes=raw, aa=aa)

    def test_resealed_malformed_count_fields_are_rejected(self):
        mutations = (
            ("trajectory_samples", True),
            ("unresolved", -1),
            ("roles", {"role": {"detected": True, "associated": 0}}),
            ("roles", {"role": {"detected": 1, "associated": -1}}),
            ("roles", {"role": {"detected": 1}}),
        )
        for field, value in mutations:
            with self.subTest(field=field, value=value):
                self.record = self.decision_contract()
                report = deepcopy(self.report)
                case = self.fixture.case(report, v2_tests.WIDE)
                for side in ("reference", "candidate"):
                    case[side][field] = value
                raw = canonical_s(report)
                aa = self.trials(raw)
                with self.assertRaisesRegex(contract.ContractError, "invalid V2 observation counts"):
                    self.review(report_bytes=raw, aa=aa)

    def missing_occurrence_report(self):
        traces = deepcopy(self.fixture.traces)
        trace = traces[v2_tests.GUI]
        trace["states"].pop(1)
        for tick, state in enumerate(trace["states"]):
            state["tick"] = tick
        trace["state_digests"] = [sha256(canonical_s(state)).hexdigest() for state in trace["states"]]
        return self.fixture.qualify(replay_reference=traces, replay_candidate=traces)

    def test_missing_occurrence_on_both_sides_is_quality_regression(self):
        raw = canonical_s(self.missing_occurrence_report())
        aa = self.trials(raw)
        result = self.review(report_bytes=raw, aa=aa)
        self.assertEqual("QUALITY_REGRESSION", result["disposition"])
        quality = self.fixture.stratum(result["video_quality"], v2_tests.GUI)
        self.assertEqual((8, 4), (quality["scheduled_occurrences"], quality["verified_prefix_occurrences"]))
        case = next(row for row in quality["cases"] if row["case_id"] == v2_tests.GUI[3])
        self.assertEqual((5, 1), (case["scheduled_occurrences"], case["verified_prefix_occurrences"]))
        self.assertEqual({"reference", "candidate"}, set(case["replay_failures"]))
        issue = case["first_replay_divergence"]
        self.assertEqual(("missing_occurrence", 40, 2), (
            issue["field"], issue["occurrence"]["pts_ticks"], issue["observed_occurrence"]["frame_index"],
        ))
        self.assertEqual(30, result["denominators"]["B"]["verified"])

    def test_resealed_missing_occurrence_cannot_claim_full_prefix(self):
        clean = self.review(report_bytes=self.report_bytes, aa=self.trials(self.report_bytes))
        quality = clean["video_quality"]
        self.assertEqual(("OPEN", "PASS"), (clean["disposition"], quality["fixture_status"]))
        self.assertEqual((44, 44), (
            sum(row["scheduled_occurrences"] for row in quality["strata"]),
            sum(row["verified_prefix_occurrences"] for row in quality["strata"]),
        ))

        report = self.missing_occurrence_report()
        self.fixture.case(report, v2_tests.GUI)["verified_prefix_occurrences"] = 5
        self.fixture.stratum(report, v2_tests.GUI)["verified_prefix_occurrences"] = 8
        raw = canonical_s(report)
        with self.assertRaisesRegex(contract.ContractError, "V2 verified prefix disagrees"):
            self.review(report_bytes=raw, aa=self.trials(raw))

    def test_resealed_repeated_occurrence_requires_the_pinned_coordinate(self):
        report = self.missing_occurrence_report()
        case = self.fixture.case(report, v2_tests.GUI)
        issue = case["replay_failures"]["reference"]
        issue["occurrence"]["frame_index"] = True
        case["first_replay_divergence"] = {**issue, "side": "reference"}
        raw = canonical_s(report)
        with self.assertRaisesRegex(contract.ContractError, "pinned occurrence schedule"):
            self.review(report_bytes=raw, aa=self.trials(raw))

    def test_resealed_missing_occurrence_cannot_move_to_a_later_pinned_coordinate(self):
        report = self.missing_occurrence_report()
        later = self.fixture.traces[v2_tests.GUI]["states"][2]
        for change_tick, rejection in (
            (False, "pinned occurrence schedule"),
            (True, "inconsistent V2 missing occurrence"),
        ):
            with self.subTest(change_tick=change_tick):
                forged = deepcopy(report)
                case = self.fixture.case(forged, v2_tests.GUI)
                for issue in case["replay_failures"].values():
                    issue["occurrence"] = later["occurrence"]
                    if change_tick:
                        issue["tick"] = later["tick"]
                case["first_replay_divergence"] = {**case["replay_failures"]["reference"], "side": "reference"}
                case["verified_prefix_occurrences"] = 2
                self.fixture.stratum(forged, v2_tests.GUI)["verified_prefix_occurrences"] = 5
                raw = canonical_s(forged)
                with self.assertRaisesRegex(contract.ContractError, rejection):
                    self.review(report_bytes=raw, aa=self.trials(raw))

    def test_missing_and_invalid_replay_must_bind_the_first_occurrence(self):
        traces = self.fixture.traces
        missing = {key: trace for key, trace in traces.items() if key != v2_tests.GUI}
        later = traces[v2_tests.GUI]["states"][1]
        for field, supplied in (
            ("missing_replay", missing),
            ("invalid_replay", traces | {v2_tests.GUI: {}}),
        ):
            with self.subTest(field=field):
                report = self.fixture.qualify(replay_candidate=supplied)
                raw = canonical_s(report)
                reviewed = self.review(report_bytes=raw, aa=self.trials(raw))
                case = self.fixture.case(reviewed["video_quality"], v2_tests.GUI)
                self.assertEqual(("QUALITY_REGRESSION", 0, field, 0), (
                    reviewed["disposition"], case["verified_prefix_occurrences"],
                    case["first_replay_divergence"]["field"], case["first_replay_divergence"]["tick"],
                ))
                case = self.fixture.case(report, v2_tests.GUI)
                issue = case["replay_failures"]["candidate"]
                issue.update(tick=later["tick"], occurrence=later["occurrence"])
                case["first_replay_divergence"] = {**issue, "side": "candidate"}
                case["verified_prefix_occurrences"] = 1
                self.fixture.stratum(report, v2_tests.GUI)["verified_prefix_occurrences"] = 4
                raw = canonical_s(report)
                with self.assertRaisesRegex(contract.ContractError, "must bind the first occurrence"):
                    self.review(report_bytes=raw, aa=self.trials(raw))

    def test_sparse_pts_prefix_uses_both_replay_arms_and_observations(self):
        rows = deepcopy(self.fixture.rows)
        observation = next(row for row in rows if case_key(row) == v2_tests.WIDE)
        reference, candidate = deepcopy(observation), deepcopy(observation)
        for row, position in ((observation, 1), (reference, 2), (candidate, 3)):
            row["occurrences"][position]["pts_ticks"] += 1

        traces = self.fixture.traces
        report = self.fixture.qualify(
            candidate=rows,
            replay_reference=traces | {v2_tests.WIDE: public_replay_trace(reference)},
            replay_candidate=traces | {v2_tests.WIDE: public_replay_trace(candidate)},
        )
        raw = canonical_s(report)
        result = self.review(report_bytes=raw, aa=self.trials(raw))
        case = self.fixture.case(result["video_quality"], v2_tests.WIDE)
        self.assertEqual(("QUALITY_REGRESSION", 1, "reference"), (
            result["disposition"], case["verified_prefix_occurrences"], case["first_replay_divergence"]["side"],
        ))
        for position, issue in (
            (1, case["first_observation_divergence"]),
            (2, case["replay_failures"]["reference"]),
            (3, case["replay_failures"]["candidate"]),
        ):
            self.assertEqual(position, issue["tick"])
            self.assertEqual(traces[v2_tests.WIDE]["states"][position]["occurrence"], issue["occurrence"])
            self.assertGreater(issue["occurrence"]["pts_ticks"], case["scheduled_occurrences"])

        for side in ("reference", "candidate", "observation"):
            with self.subTest(pts_as_tick=side):
                forged = deepcopy(report)
                case = self.fixture.case(forged, v2_tests.WIDE)
                if side == "observation":
                    issue = case["first_observation_divergence"]
                else:
                    issue = case["replay_failures"][side]
                issue["tick"] = issue["occurrence"]["pts_ticks"]
                if side == "reference":
                    case["first_replay_divergence"] = {**issue, "side": side}
                raw = canonical_s(forged)
                with self.assertRaisesRegex(contract.ContractError, "pinned occurrence schedule"):
                    self.review(report_bytes=raw, aa=self.trials(raw))

        wrong_arm = deepcopy(report)
        case = self.fixture.case(wrong_arm, v2_tests.WIDE)
        case["first_replay_divergence"] = {**case["replay_failures"]["candidate"], "side": "candidate"}
        raw = canonical_s(wrong_arm)
        with self.assertRaisesRegex(contract.ContractError, "inconsistent V2 first replay divergence"):
            self.review(report_bytes=raw, aa=self.trials(raw))

        short = deepcopy(report)
        self.fixture.case(short, v2_tests.WIDE)["candidate"]["occurrences"] = 0
        raw = canonical_s(short)
        with self.assertRaisesRegex(contract.ContractError, "exceeds the V2 candidate occurrence count"):
            self.review(report_bytes=raw, aa=self.trials(raw))

        self.fixture.case(report, v2_tests.WIDE)["verified_prefix_occurrences"] = 2
        self.fixture.stratum(report, v2_tests.WIDE)["verified_prefix_occurrences"] = 2
        raw = canonical_s(report)
        with self.assertRaisesRegex(contract.ContractError, "V2 verified prefix disagrees"):
            self.review(report_bytes=raw, aa=self.trials(raw))

    def test_append_only_observation_requires_a_longer_candidate(self):
        rows = deepcopy(self.fixture.rows)
        row = next(row for row in rows if case_key(row) == v2_tests.WIDE)
        end = len(row["occurrences"])
        last = row["occurrences"][-1]
        row["occurrences"].append({
            **last, "frame_index": last["frame_index"] + 1,
            "pts_ticks": last["pts_ticks"] + 1,
        })
        report = self.fixture.qualify(candidate=rows)
        raw = canonical_s(report)
        result = self.review(report_bytes=raw, aa=self.trials(raw))
        case = self.fixture.case(result["video_quality"], v2_tests.WIDE)
        issue = case["first_observation_divergence"]
        self.assertEqual(("QUALITY_REGRESSION", end, end, "unexpected_occurrence", None, end + 1), (
            result["disposition"], case["verified_prefix_occurrences"], issue["tick"], issue["field"],
            issue["occurrence"], case["candidate"]["occurrences"],
        ))

        for count, rejection in (
            (0, "exceeds the V2 candidate occurrence count"),
            (end, "V2 appended observation requires additional candidate occurrences"),
        ):
            with self.subTest(candidate_occurrences=count):
                forged = deepcopy(report)
                self.fixture.case(forged, v2_tests.WIDE)["candidate"]["occurrences"] = count
                raw = canonical_s(forged)
                with self.assertRaisesRegex(contract.ContractError, rejection):
                    self.review(report_bytes=raw, aa=self.trials(raw))

    def test_append_only_failure_uses_exact_end_boundary(self):
        traces = self.fixture.traces
        trace = traces[v2_tests.GUI]
        end = len(trace["states"])
        appended = trace | {"events": [{"tick": end}]}
        report = self.fixture.qualify(replay_candidate=traces | {v2_tests.GUI: appended})
        raw = canonical_s(report)
        result = self.review(report_bytes=raw, aa=self.trials(raw))
        case = self.fixture.case(result["video_quality"], v2_tests.GUI)
        issue = case["first_replay_divergence"]
        self.assertEqual(("QUALITY_REGRESSION", False, end, end, "event_order", None), (
            result["disposition"], case["oracle_verified"], case["verified_prefix_occurrences"],
            issue["tick"], issue["field"], issue["occurrence"],
        ))
        for changes in ({"tick": end + 1}, {"field": "missing_occurrence"}):
            with self.subTest(changes=changes):
                forged = deepcopy(report)
                case = self.fixture.case(forged, v2_tests.GUI)
                issue = case["replay_failures"]["candidate"]
                issue.update(changes)
                case["first_replay_divergence"] = {**issue, "side": "candidate"}
                raw = canonical_s(forged)
                with self.assertRaisesRegex(contract.ContractError, "pinned occurrence schedule"):
                    self.review(report_bytes=raw, aa=self.trials(raw))

    def event_witness_failure_report(self):
        rows = deepcopy(self.fixture.rows)
        row = next(row for row in rows if case_key(row) == v2_tests.GUI)
        pointer = next(event for event in row["events"] if event["transition"] == "pointer_moved")
        del row["records"][pointer["preceding_witness"]["frame"]["sha256"]]
        return self.fixture.qualify(candidate=rows)

    def test_resealed_event_witness_failure_cannot_claim_verified_credit(self):
        clean = self.review(report_bytes=self.report_bytes, aa=self.trials(self.report_bytes))
        self.assertEqual(("M-V-Q4", "OPEN", "PASS"), (
            clean["cell"], clean["disposition"], clean["video_quality"]["fixture_status"],
        ))

        raw = canonical_s(self.event_witness_failure_report())
        self.assertEqual("8c270366c6d00ce0080ac68fd233f344230a81654fa6c79a1d103ebbc4fae6a2",
                         sha256(raw).hexdigest())
        failure = self.review(report_bytes=raw, aa=self.trials(raw))
        quality = failure["video_quality"]
        self.assertEqual(("M-V-Q4", "QUALITY_REGRESSION", "FAIL"), (
            failure["cell"], failure["disposition"], quality["fixture_status"],
        ))
        self.assertIn("QUALITY_REGRESSION", failure["reasons"])
        case = self.fixture.case(quality, v2_tests.GUI)
        self.assertFalse(case["oracle_verified"])
        self.fixture.assert_event_witness_failure(case, event_index=1, transition="pointer_moved", tick=2)

        contradictory = deepcopy(self.report)
        self.fixture.case(contradictory, v2_tests.GUI)["first_event_witness_divergence"] = (
            case["first_event_witness_divergence"]
        )
        raw = canonical_s(contradictory)
        self.assertEqual("5fbc80ce9636e1f6632c769af08bb7d35a617c7496b84b60d1ce4f3934d5ee51",
                         sha256(raw).hexdigest())
        aa = self.trials(raw)
        with self.assertRaisesRegex(contract.ContractError, "inconsistent V2 event witness guard"):
            self.review(report_bytes=raw, aa=aa)

    def test_resealed_event_witness_guard_requires_a_reported_divergence(self):
        report = self.event_witness_failure_report()
        self.fixture.case(report, v2_tests.GUI)["first_event_witness_divergence"] = None
        raw = canonical_s(report)
        aa = self.trials(raw)
        with self.assertRaisesRegex(contract.ContractError, "inconsistent V2 event witness guard"):
            self.review(report_bytes=raw, aa=aa)

    def test_resealed_event_witness_failure_limits_the_verified_prefix(self):
        report = self.event_witness_failure_report()
        self.fixture.case(report, v2_tests.GUI)["verified_prefix_occurrences"] += 1
        self.fixture.stratum(report, v2_tests.GUI)["verified_prefix_occurrences"] += 1
        raw = canonical_s(report)
        aa = self.trials(raw)
        with self.assertRaisesRegex(contract.ContractError, "invalid V2 event witness divergence or verified prefix"):
            self.review(report_bytes=raw, aa=aa)

    def test_resealed_event_witness_must_match_the_observation_boundary(self):
        report = self.event_witness_failure_report()
        case = self.fixture.case(report, v2_tests.GUI)
        issue = case["first_event_witness_divergence"]
        later = self.fixture.traces[v2_tests.GUI]["states"][issue["tick"] + 1]
        case["first_observation_divergence"] = {
            "field": "events", "tick": later["tick"], "occurrence": later["occurrence"],
        }
        raw = canonical_s(report)
        with self.assertRaisesRegex(contract.ContractError, "inconsistent V2 event witness divergence"):
            self.review(report_bytes=raw, aa=self.trials(raw))

    def test_quality_loss_in_decision_attempt_stays_in_denominator(self):
        aa = self.trials(self.report_bytes)
        rows = test_trials.TrialGuardTest.make_rows(self.record, self.source)
        _, assignment = contract.register(self.record)
        attempt = next(row["attempt_id"] for row in assignment.record(pairs.ASSIGNMENTS)["blocks"][0]["attempts"]
                       if row["arm"] == "B")
        index = next(i for i, row in enumerate(rows["finishes"]) if row.attempt_id == attempt)
        rows["finishes"][index] = replace(rows["finishes"][index], oracle_verified=False)
        decision = test_trials.TrialGuardTest.evidence(self.record, rows)
        floor, aa_cleanup = self.make_evidence(aa)
        cleanup = aa_cleanup | {(row.session_id, row.arm): "confirmed_retired" for row in rows["windows"]}
        result = review_fixture_trial(
            self.record, decision, aa=(aa, floor), cleanup_states=cleanup, video_report=self.report_bytes,
        )
        self.assertEqual(("PASS", "QUALITY_REGRESSION", None, False), (
            result["video_quality"]["fixture_status"], result["disposition"], result["value_id"],
            result["promotion"],
        ))
        self.assertEqual({"scheduled": 30, "verified": 29, "paired": 29}, result["denominators"]["B"])

    def test_missing_report_is_open(self):
        aa = self.trials(self.report_bytes)
        result = self.review(aa=aa)
        self.assertEqual("OPEN", result["disposition"])
        self.assertIn("missing_video_quality_report", result["reasons"])
        self.assertIsNone(result["video_quality"])

    def test_missing_aa_is_open_despite_complete_video_quality(self):
        self.trials(self.report_bytes)
        result = self.review(report_bytes=self.report_bytes)
        self.assertEqual("OPEN", result["disposition"])
        self.assertIn("missing_matched_aa", result["reasons"])
        self.assertIsNone(result["aa_summary_sha256"])
        self.assertEqual("PASS", result["video_quality"]["fixture_status"])

    def test_report_does_not_supply_any_timing_observation_or_floor(self):
        self.trials(self.report_bytes)
        decision = test_trials.TrialGuardTest.evidence(
            self.record, {"arrivals": [], "finishes": [], "windows": [], "drains": []},
        )
        result = review_fixture_trial(self.record, decision, cleanup_states={}, video_report=self.report_bytes)
        self.assertEqual(("OPEN", None, None, False), (
            result["disposition"], result["value_id"], result["aa_summary_sha256"], result["promotion"],
        ))
        self.assertEqual("AUSENTE", result["video_quality"]["calibrated_floor"])
        self.assertEqual("PASS", result["video_quality"]["fixture_status"])
        self.assertEqual({arm: {"scheduled": 30, "verified": 0, "paired": 0} for arm in ("A", "B")},
                         result["denominators"])

    def test_undrained_aa_lease_blocks_despite_complete_video_quality(self):
        aa = self.trials(self.report_bytes)
        decision, decision_cleanup = self.make_evidence(self.record)
        floor, aa_cleanup = self.make_evidence(aa)
        aa_cleanup[(aa["offered_schedule"][0]["session_id"], "B")] = "unknown"
        result = review_fixture_trial(
            self.record, decision, aa=(aa, floor), cleanup_states=decision_cleanup | aa_cleanup,
            video_report=self.report_bytes,
        )
        self.assertEqual(("OPEN", False, None), (result["disposition"], result["promotion"], result["value_id"]))
        self.assertIn("undrained_lease", result["reasons"])
        self.assertEqual("PASS", result["video_quality"]["fixture_status"])

    def test_live_is_parked_before_video_or_timing_readback(self):
        self.record["evidence_origin"] = "live"
        with patch.object(pairs.Seal, "record", side_effect=AssertionError("live evidence read")):
            result = review_fixture_trial(self.record, pairs.Seal(b"{}"), cleanup_states={}, video_report=b"{")
        self.assertIn("LIVE_EXECUTION_PARKED", result["reasons"])
        self.assertFalse(result["promotion"])
        self.assertTrue(all(value == "AUSENTE — no inventar" for value in result["live_gates"].values()))


if __name__ == "__main__":
    unittest.main()
