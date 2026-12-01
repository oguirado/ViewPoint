# SPDX-License-Identifier: AGPL-3.0-only
"""Replay matched seam controls through the RF-M timing review."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from engine.trials import pairs
from slot_host.adapters.rea.adapter_gate import OfflineKit, oracle
from slot_host.projections.schema import jcs_bytes

from .. import measure_pilot2
from ..measure_contract import contract
from . import reopen_seam_work, replay, review_fixture_trial, seam_work, test_trials


def collect_fixture_run():
    """Exercise the accepted offline gate and capture the bytes offered on each face."""
    kit = OfflineKit()
    results = kit.gate()["cases"]
    faces = {"cli": "cli_shapes", "json": "json_contracts", "mcp": "mcp_tools", "router": "router_rows"}
    return {transport: tuple(
        seam_work.CaseObservation(
            transport, results[case_id][polarity]["receipt"]["attempt"]["operation"],
            case_id, polarity, jcs_bytes(kit.cases[case_id, "nominal"]["fixture"] if polarity == "nominal"
                                       else oracle._negative_fixture(kit.cases[case_id, "nominal"]["fixture"],
                                                                     case["mutation"])),
            jcs_bytes(kit.bundle[projection]), results[case_id][polarity]["outcome"],
            results[case_id][polarity]["code"], results[case_id][polarity]["record_sha256"],
        ) for (case_id, polarity), case in kit.cases.items()) for transport, projection in faces.items()}


class SeamWorkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch("subprocess.Popen", side_effect=AssertionError("offline replay attempted to spawn")):
            cls.reopened = replay()
            cls.runs = {arm: collect_fixture_run() for arm in pairs.ARMS}

    def record(self, cell, mode="decision", *, frozen_schedule=False):
        work = reopen_seam_work(cell)
        record = contract.read_contract(measure_pilot2.SEALED / f"{cell}.contract.json")
        record.update(mode=mode, min_blocks=10, workload_sha256=work["workload_sha256"],
                      oracle_sha256=work["oracle_sha256"])
        record["quality_guard"]["oracle_sha256"] = work["oracle_sha256"]
        if mode == "aa":
            record["candidate_id"] = record["baseline_id"]
        if not frozen_schedule:
            record["offered_schedule"] = [
                {"block_id": f"{mode}.{transport}.{index}", "session_id": f"{mode}.session.{transport}.{index}",
                 "offsets_ns": [0], "stratum": transport}
                for transport in record["strata"] for index in range(10)
            ]
        elif mode == "aa":
            for block in record["offered_schedule"]:
                block["block_id"] = "aa." + block["block_id"]
                block["session_id"] = "aa." + block["session_id"]
        return record

    def evidence(self, record, *, change=None, output_override=None, source=None, change_rows=None):
        _, assigned = contract.register(record)
        observed = {
            row["attempt_id"]: seam_work.AttemptObservation(
                block["session_id"], row["arm"], self.runs[row["arm"]][block["stratum"]],
            ) for block in assigned.record(pairs.ASSIGNMENTS)["blocks"] for row in block["attempts"]
        }
        if change is not None:
            change(observed)
        source_id = "1" if record["mode"] == "decision" else "4"
        if source is None:
            source = pairs.Source(source_id * 64, source_id * 64, 1)
        rows = test_trials.TrialGuardTest.make_rows(record, source)
        rows["finishes"] = [
            replace(finish, output_sha256=(output_override or {}).get(finish.attempt_id,
                        seam_work.output_sha256(observed[finish.attempt_id]))) for finish in rows["finishes"]
        ]
        if change_rows is not None:
            change_rows(rows)
        return (test_trials.TrialGuardTest.evidence(record, rows), observed,
                {(row.session_id, row.arm): "confirmed_retired" for row in rows["windows"]})

    def review(self, record, *, aa=None, change=None, output_override=None):
        evidence, observations, cleanup = self.evidence(record, change=change, output_override=output_override)
        kwargs = {}
        if aa is not None:
            aa_evidence, aa_observations, aa_cleanup = self.evidence(aa)
            cleanup.update(aa_cleanup)
            kwargs = {"aa": (aa, aa_evidence), "aa_seam_observations": aa_observations}
        return review_fixture_trial(record, evidence, seam_observations=observations, cleanup_states=cleanup, **kwargs)

    def test_frozen_replay_reopens_all_scheduled_work_and_keeps_history(self):
        cells = self.reopened["cells"]
        for cell, scheduled in (("M-SEAM-Q1", 72), ("M-SEAM-Q1OPT", 180)):
            report = cells[cell]
            work = report["seam_work"]
            bank = work["workload"]["cases_by_transport"]
            self.assertEqual(work["workload"]["pilot_assignments_sha256"], report["assignments_sha256"])
            self.assertEqual(work["pilot_scheduled_cases_per_arm"], dict.fromkeys(self.runs["A"], scheduled))
            for face, identities in bank.items():
                self.assertEqual(identities, [case.identity() for case in self.runs["A"][face]])
                self.assertEqual(sum(case["outcome"] == "fail" for case in identities), 9)
            self.assertEqual((report["disposition"], report["value_id"], report["promotion"]), ("OPEN", None, False))
            self.assertIn("missing_seam_attempt_observations", report["reasons"])
        historical = cells["M-SEAM-Q1OPT"]["historical"]
        self.assertEqual(historical["value_id"],
                         "q1opt:sha256:f62662bed39eb3d75d4dbd6940096d1a581e9b6f3bce5d051abd2038767be592")
        self.assertEqual(historical["fixture_disposition"], "INSUFFICIENT")

    def test_both_cells_accept_complete_matched_fixture_work(self):
        for cell, scheduled in (("M-SEAM-Q1", 288), ("M-SEAM-Q1OPT", 720)):
            with self.subTest(cell=cell):
                decision = self.record(cell, frozen_schedule=True)
                aa = self.record(cell, "aa", frozen_schedule=True)
                result = self.review(decision, aa=aa)
                expected = {"scheduled": scheduled, "matched": scheduled}
                for phase in ("decision", "aa"):
                    audit = result["seam_work"][phase]
                    self.assertIsNone(audit["first_difference"])
                    self.assertEqual(audit["denominators"], dict.fromkeys(pairs.ARMS, expected))

                frozen = pairs.Seal((measure_pilot2.SEALED / f"{cell}.assignments.json").read_bytes())
                self.assertEqual(frozen.digest, self.reopened["cells"][cell]["assignments_sha256"])
                _, assigned = contract.register(decision)
                self.assertEqual(assigned.record(pairs.ASSIGNMENTS)["blocks"],
                                 frozen.record(pairs.ASSIGNMENTS)["blocks"])
                self.assertIsNotNone(result["summary_sha256"])
                self.assertEqual((result["disposition"], result["value_id"], result["promotion"]), ("OPEN", None, False))
                if cell == "M-SEAM-Q1":
                    self.assertEqual(result["reasons"], ["missing_matched_aa", "signed_live_baseline_absent"])
                    self.assertIsNone(result["aa_summary_sha256"])
                else:
                    self.assertEqual(result["reasons"], ["signed_live_baseline_absent"])
                    self.assertIsNotNone(result["aa_summary_sha256"])
                    self.assertEqual(result["engine_resolution"], "UNDER_TARGET")

    def test_matching_work_without_aa_leaves_no_value(self):
        result = self.review(self.record("M-SEAM-Q1OPT"))
        self.assertIsNone(result["seam_work"]["decision"]["first_difference"])
        self.assertEqual(result["seam_work"]["decision"]["denominators"]["B"]["matched"], 720)
        self.assertIn("missing_matched_aa", result["reasons"])
        self.assertEqual((result["disposition"], result["value_id"], result["aa_summary_sha256"]), ("OPEN", None, None))

    def assert_first_difference(self, result, *, case_index):
        self.assertEqual((result["disposition"], result["value_id"], result["summary_sha256"]), ("OPEN", None, None))
        audit = result["seam_work"]["decision"]
        self.assertEqual(audit["denominators"]["A"]["scheduled"], 720)
        self.assertEqual(audit["denominators"]["B"]["scheduled"], 720)
        difference = audit["first_difference"]
        self.assertEqual((difference["case_index"], difference["scheduled_cases"]), (case_index, 18))
        return difference

    def test_equal_size_operation_transplant_fails_even_in_both_arms(self):
        def transplant(observed):
            for attempt_id, attempt in observed.items():
                site = attempt.cases[0]
                observed[attempt_id] = replace(attempt, cases=(replace(site, operation="replay"), *attempt.cases[1:]))

        result = self.review(self.record("M-SEAM-Q1"), change=transplant)
        difference = self.assert_first_difference(result, case_index=0)
        self.assertEqual(difference["expected"]["operation"], "record")
        self.assertEqual(difference["actual"]["operation"], "replay")
        self.assertEqual(difference["expected"]["input_sha256"], difference["actual"]["input_sha256"])
        self.assertEqual(difference["expected"]["projection_bytes"], difference["actual"]["projection_bytes"])

    def test_negative_omitted_from_both_arms_keeps_denominator(self):
        def omit_refusal(observed):
            for attempt_id, attempt in observed.items():
                observed[attempt_id] = replace(attempt, cases=(attempt.cases[0], *attempt.cases[2:]))

        result = self.review(self.record("M-SEAM-Q1OPT"), change=omit_refusal)
        difference = self.assert_first_difference(result, case_index=1)
        self.assertEqual((difference["expected"]["case_id"], difference["expected"]["polarity"],
                          difference["expected"]["code"]),
                         ("admit-and-project", "negative", "ORACLE_LIVE_PROFILE_NOT_ADMITTED"))
        self.assertEqual(result["seam_work"]["decision"]["denominators"]["B"]["matched"], 0)

    def test_each_case_identity_field_and_equal_length_byte_changes_refuse(self):
        record = self.record("M-SEAM-Q1")
        for field, replacement in (
            ("transport", lambda value: "mcp"), ("case_id", lambda value: "other-case"),
            ("polarity", lambda value: "negative"), ("input_bytes", lambda value: b"!" + value[1:]),
            ("projection_bytes", lambda value: b"!" + value[1:]), ("code", lambda value: "ORACLE_FAILED"),
        ):
            with self.subTest(field=field):
                def mutate(observed):
                    key = next(iter(observed))
                    attempt = observed[key]
                    first = attempt.cases[0]
                    changed = replace(first, **{field: replacement(getattr(first, field))})
                    observed[key] = replace(attempt, cases=(changed, *attempt.cases[1:]))

                result = self.review(record, change=mutate)
                difference = self.assert_first_difference(result, case_index=0)
                if field.endswith("_bytes"):
                    pin = field.replace("_bytes", "_sha256")
                    self.assertEqual(difference["expected"][field], difference["actual"][field])
                    self.assertNotEqual(difference["expected"][pin], difference["actual"][pin])
                else:
                    self.assertNotEqual(difference["expected"][field], difference["actual"][field])

    def test_reusing_one_decision_session_cannot_supply_aa(self):
        record = self.record("M-SEAM-Q1OPT")
        aa = self.record("M-SEAM-Q1OPT", "aa")
        reused = record["offered_schedule"][0]["session_id"]
        aa["offered_schedule"][0]["session_id"] = reused
        result = self.review(record, aa=aa)
        self.assertEqual(result["seam_work"]["aa"]["reused_sessions"], [reused])
        self.assertIn("reused_seam_aa_sessions", result["reasons"])
        self.assertEqual((result["disposition"], result["value_id"], result["aa_summary_sha256"]), ("OPEN", None, None))
        self.assert_decision_timing_retained(result)

    def assert_decision_timing_retained(self, result):
        self.assertIsNotNone(result["summary_sha256"])
        self.assertEqual(result["denominators"],
                         dict.fromkeys(pairs.ARMS, {"scheduled": 40, "verified": 40, "paired": 40}))
        self.assertEqual(result["seam_work"]["decision"]["denominators"],
                         dict.fromkeys(pairs.ARMS, {"scheduled": 720, "matched": 720}))

    def test_relabeled_decision_timing_cannot_supply_aa(self):
        record = self.record("M-SEAM-Q1OPT")
        evidence, observations, cleanup = self.evidence(record)
        for field in ("block_id", "cut_id", "source_digest"):
            with self.subTest(field=field):
                aa = self.record(record["cell"], "aa")
                if field == "block_id":
                    aa["offered_schedule"][0][field] = record["offered_schedule"][0][field]
                source = pairs.Source(("1" if field == "cut_id" else "4") * 64,
                                      ("1" if field == "source_digest" else "4") * 64, 1)
                aa_evidence, aa_observations, aa_cleanup = self.evidence(aa, source=source)
                result = review_fixture_trial(
                    record, evidence, aa=(aa, aa_evidence), cleanup_states=cleanup | aa_cleanup,
                    seam_observations=observations, aa_seam_observations=aa_observations,
                )
                overlap = result["seam_work"]["aa"]["reused_timing"]
                self.assertEqual(set(overlap), {"block_id", "attempt_id"} if field == "block_id" else {field})
                self.assertIn("reused_seam_aa_timing", result["reasons"])
                self.assertIn("missing_matched_aa", result["reasons"])
                self.assertNotIn("undrained_lease", result["reasons"])
                self.assertEqual((result["disposition"], result["value_id"], result["aa_summary_sha256"],
                                  result["promotion"]), ("OPEN", None, None, False))
                self.assert_decision_timing_retained(result)

    def test_seam_identity_cannot_be_relabelled(self):
        for cell in ("M-SEAM-Q1", "M-SEAM-Q1OPT"):
            for matching_keys in (("cell",), ("stage_id",), ("function_id",),
                                  ("stage_id", "function_id"), ("cell", "stage_id", "function_id")):
                with self.subTest(cell=cell, matching_keys=matching_keys):
                    record, aa = self.record(cell), self.record(cell, "aa")
                    for key in {"cell", "stage_id", "function_id"} - set(matching_keys):
                        record[key] = aa[key] = f"foreign-{key}"
                    if len(matching_keys) == 3:
                        record["question_id"] = aa["question_id"] = "foreign-question"
                    evidence, _, cleanup = self.evidence(record)
                    aa_evidence, _, aa_cleanup = self.evidence(aa)
                    with self.assertRaisesRegex(contract.ContractError, "seam measurement identity mismatch"):
                        review_fixture_trial(record, evidence, aa=(aa, aa_evidence),
                                             cleanup_states=cleanup | aa_cleanup)

    def test_missing_timing_seal_keeps_the_scheduled_cases(self):
        record = self.record("M-SEAM-Q1")
        _, observations, _ = self.evidence(record)
        result = review_fixture_trial(record, None, cleanup_states={}, seam_observations=observations)
        self.assertEqual((result["disposition"], result["value_id"], result["summary_sha256"], result["promotion"]),
                         ("OPEN", None, None, False))
        self.assertIn("missing_seam_timing_seal", result["reasons"])
        self.assertIn("missing_matched_aa", result["reasons"])
        self.assertEqual(result["denominators"],
                         dict.fromkeys(pairs.ARMS, {"scheduled": 40, "verified": 0, "paired": 0}))
        audit = result["seam_work"]["decision"]
        self.assertEqual(audit["denominators"], dict.fromkeys(pairs.ARMS, {"scheduled": 720, "matched": 0}))

    @staticmethod
    def stop_first_candidate(rows):
        index = next(i for i, row in enumerate(rows["finishes"]) if ":B:" in row.attempt_id)
        rows["finishes"][index] = replace(rows["finishes"][index], disposition="stopped",
                                          output_sha256=None, oracle_verified=False)

    def test_stopped_attempt_stays_terminal_with_or_without_its_observation(self):
        record = self.record("M-SEAM-Q1")
        evidence, observations, cleanup = self.evidence(record, change_rows=self.stop_first_candidate)
        first_b = next(key for key, value in observations.items() if value.arm == "B")
        for missing in (False, True):
            with self.subTest(missing_stopped_observation=missing):
                if missing:
                    observations.pop(first_b)
                result = review_fixture_trial(record, evidence, cleanup_states=cleanup, seam_observations=observations)
                self.assertEqual((result["disposition"], result["engine_resolution"]), ("SAFETY_STOP", "SAFETY_STOP"))
                self.assertIsNotNone(result["summary_sha256"])
                self.assertEqual(result["denominators"]["B"], {"scheduled": 40, "verified": 39, "paired": 39})
                audit = result["seam_work"]["decision"]
                self.assertEqual(audit["denominators"]["B"], {"scheduled": 720, "matched": 702})
                if missing:
                    self.assertEqual(audit["first_difference"]["reason"], "missing_attempt_observation")
                else:
                    self.assertIsNone(audit["first_difference"])

    def assert_audited_stop_summary(self, record, evidence, result, verified_attempts):
        registration, assignments = contract.register(record)
        finishes = {row["attempt_id"]: row for row in evidence.medicion.record(pairs.EVIDENCE)["finishes"]}

        # Rebuild the expected reduction through the fixture producer.
        def check_rows(rows):
            rows["finishes"] = [
                replace(finish, disposition=finishes[finish.attempt_id]["disposition"],
                        output_sha256=finishes[finish.attempt_id]["output_sha256"],
                        oracle_verified=finish.attempt_id in verified_attempts)
                for finish in rows["finishes"]
            ]

        checked, _, _ = self.evidence(record, change_rows=check_rows)
        summary = pairs.summarize(registration, assignments, checked.medicion)
        self.assertEqual(result["summary_sha256"], summary.digest)
        summary_record = summary.record(pairs.SUMMARY)
        self.assertEqual(summary_record["arms"]["B"]["dispositions"]["stopped"], 1)
        self.assertEqual((result["disposition"], result["engine_resolution"]), ("SAFETY_STOP", "SAFETY_STOP"))
        self.assertEqual((result["promotion"], result["value_id"]), (False, None))

    def test_stopped_decision_without_observations_credits_no_attempts(self):
        record = self.record("M-SEAM-Q1")
        evidence, _, cleanup = self.evidence(record, change_rows=self.stop_first_candidate)
        result = review_fixture_trial(record, evidence, cleanup_states=cleanup)

        self.assertIn("missing_seam_attempt_observations", result["reasons"])
        self.assertEqual(result["denominators"], dict.fromkeys(
            pairs.ARMS, {"scheduled": 40, "verified": 0, "paired": 0},
        ))
        self.assertEqual(result["seam_work"]["decision"]["denominators"], dict.fromkeys(
            pairs.ARMS, {"scheduled": 720, "matched": 0},
        ))
        self.assert_audited_stop_summary(record, evidence, result, set())

    def test_stopped_decision_credits_only_independently_verified_attempts_and_pairs(self):
        record = self.record("M-SEAM-Q1")
        _, assigned = contract.register(record)
        blocks = assigned.record(pairs.ASSIGNMENTS)["blocks"]
        stopped, paired, missing_a, bad_digest = [
            {attempt["arm"]: attempt["attempt_id"] for attempt in block["attempts"]} for block in blocks[:4]
        ]
        verified = {stopped["A"], paired["A"], paired["B"], missing_a["B"], bad_digest["A"]}
        evidence, observations, cleanup = self.evidence(
            record, change_rows=self.stop_first_candidate, output_override={bad_digest["B"]: "0" * 64},
        )
        observations = {key: observations[key] for key in verified | {stopped["B"], bad_digest["B"]}}
        result = review_fixture_trial(record, evidence, cleanup_states=cleanup, seam_observations=observations)

        self.assertEqual(result["denominators"], {
            "A": {"scheduled": 40, "verified": 3, "paired": 1},
            "B": {"scheduled": 40, "verified": 2, "paired": 1},
        })
        self.assertEqual(result["seam_work"]["decision"]["denominators"], {
            "A": {"scheduled": 720, "matched": 54},
            "B": {"scheduled": 720, "matched": 36},
        })
        self.assert_audited_stop_summary(record, evidence, result, verified)

    def test_unverified_candidate_finish_is_quality_regression(self):
        record = self.record("M-SEAM-Q1OPT")

        def reject(rows):
            index = next(i for i, row in enumerate(rows["finishes"]) if ":B:" in row.attempt_id)
            rows["finishes"][index] = replace(rows["finishes"][index], oracle_verified=False)

        evidence, observations, cleanup = self.evidence(record, change_rows=reject)
        result = review_fixture_trial(record, evidence, cleanup_states=cleanup, seam_observations=observations)
        self.assertEqual(result["disposition"], "QUALITY_REGRESSION")
        self.assertIn("QUALITY_REGRESSION", result["reasons"])
        self.assertIsNotNone(result["summary_sha256"])
        self.assertEqual(result["denominators"]["B"], {"scheduled": 40, "verified": 39, "paired": 39})
        audit = result["seam_work"]["decision"]
        self.assertIsNone(audit["first_difference"])
        self.assertEqual(audit["denominators"]["B"], {"scheduled": 720, "matched": 702})

    def test_missing_aa_observations_keep_decision_timing_and_check_aa_leases(self):
        record, aa = self.record("M-SEAM-Q1OPT"), self.record("M-SEAM-Q1OPT", "aa")
        evidence, observations, cleanup = self.evidence(record)
        aa_evidence, _, aa_cleanup = self.evidence(aa)
        missing_aa_lease = next(iter(aa_cleanup))
        del aa_cleanup[missing_aa_lease]
        result = review_fixture_trial(record, evidence, aa=(aa, aa_evidence), cleanup_states=cleanup | aa_cleanup,
                                      seam_observations=observations)
        self.assertIn("missing_seam_aa_observations", result["reasons"])
        self.assertIn("missing_matched_aa", result["reasons"])
        self.assertIn("undrained_lease", result["reasons"])
        self.assertEqual((result["disposition"], result["value_id"], result["aa_summary_sha256"],
                          result["promotion"]), ("OPEN", None, None, False))
        self.assert_decision_timing_retained(result)

    def test_aa_stop_survives_missing_work_observations_and_decision_timing(self):
        record, aa = self.record("M-SEAM-Q1OPT"), self.record("M-SEAM-Q1OPT", "aa")
        decision, observations, cleanup = self.evidence(record)

        def stop(rows):
            rows["finishes"][0] = replace(rows["finishes"][0], disposition="stopped")

        aa_evidence, _, aa_cleanup = self.evidence(aa, change_rows=stop)
        mismatched = observations.copy()
        attempt_id, attempt = next(iter(observations.items()))
        mismatched[attempt_id] = replace(
            attempt, cases=(replace(attempt.cases[0], operation="replay"), *attempt.cases[1:]),
        )
        for evidence, observed, missing_reason in (
            (decision, observations, None),
            (decision, None, "missing_seam_attempt_observations"),
            (decision, mismatched, "seam_work_mismatch"),
            (None, None, "missing_seam_timing_seal"),
        ):
            with self.subTest(decision_evidence=missing_reason):
                result = review_fixture_trial(
                    record, evidence, aa=(aa, aa_evidence), cleanup_states=cleanup | aa_cleanup,
                    seam_observations=observed,
                )
                self.assertEqual(result["disposition"], "SAFETY_STOP")
                self.assertIsNone(result["aa_summary_sha256"])
                if missing_reason is None:
                    self.assertEqual(result["engine_resolution"], "UNDER_TARGET")
                    self.assert_decision_timing_retained(result)
                else:
                    self.assertIn(missing_reason, result["reasons"])
                    self.assertIsNone(result["engine_resolution"])
                    self.assertIsNone(result["summary_sha256"])
                    self.assertEqual(result["denominators"], dict.fromkeys(
                        pairs.ARMS, {"scheduled": 40, "verified": 0, "paired": 0},
                    ))

    def test_decision_seam_mismatch_still_reports_incomplete_recorder_drain(self):
        record = self.record("M-SEAM-Q1")

        def pending_drain(rows):
            rows["drains"][1] = replace(rows["drains"][1], drained=0, disposition="PENDING_DRAIN")

        evidence, observations, cleanup = self.evidence(record, change_rows=pending_drain)
        observations.pop(next(iter(observations)))
        result = review_fixture_trial(record, evidence, cleanup_states=cleanup, seam_observations=observations)
        self.assertIn("seam_work_mismatch", result["reasons"])
        self.assertIn("incomplete_recorder_drain", result["reasons"])
        self.assertIsNone(result["summary_sha256"])

    def test_medicion_finish_cannot_claim_unrelated_output(self):
        record = self.record("M-SEAM-Q1")
        _, assigned = contract.register(record)
        first = assigned.record(pairs.ASSIGNMENTS)["blocks"][0]["attempts"][0]["attempt_id"]
        result = self.review(record, output_override={first: "0" * 64})
        difference = result["seam_work"]["decision"]["first_difference"]
        self.assertEqual((difference["attempt_id"], difference["reason"]), (first, "timing_output_binding_mismatch"))
        self.assertIsNone(result["summary_sha256"])

    def test_correct_output_with_foreign_oracle_loses_match_credit(self):
        record = self.record("M-SEAM-Q1OPT")
        aa = self.record(record["cell"], "aa")
        evidence, observations, cleanup = self.evidence(record)
        aa_evidence, aa_observations, aa_cleanup = self.evidence(aa)
        params = {"aa": (aa, aa_evidence), "aa_seam_observations": aa_observations,
                  "seam_observations": observations, "cleanup_states": {**cleanup, **aa_cleanup}}
        control = review_fixture_trial(record, evidence, **params)
        self.assertIsNotNone(control["aa_summary_sha256"])

        for phase, trial in (("decision", record), ("aa", aa)):
            for verified in (True, False):
                def bind_foreign_oracle(rows):
                    finish = rows["finishes"][0]
                    self.assertNotEqual(finish.oracle_sha256, "0" * 64)
                    rows["finishes"][0] = replace(finish, oracle_sha256="0" * 64, oracle_verified=verified)

                with self.subTest(phase=phase, oracle_verified=verified):
                    changed, observed, _ = self.evidence(trial, change_rows=bind_foreign_oracle)
                    attempt_id, attempt = next(iter(observed.items()))
                    if phase == "decision":
                        result = review_fixture_trial(record, changed, **params)
                    else:
                        result = review_fixture_trial(record, evidence, **{**params, "aa": (aa, changed)})

                    audit = result["seam_work"][phase]
                    difference = audit["first_difference"]
                    self.assertIsNotNone(difference, audit)
                    self.assertEqual((difference["attempt_id"], difference["reason"]),
                                     (attempt_id, "timing_output_binding_mismatch"))
                    expected = deepcopy(control["seam_work"][phase]["denominators"])
                    for counts in expected.values():
                        self.assertEqual(counts["matched"], counts["scheduled"])
                    self.assertEqual(difference["scheduled_cases"], len(attempt.cases))
                    expected[attempt.arm]["matched"] -= len(attempt.cases)
                    self.assertEqual(audit["denominators"], expected)
                    if phase == "decision":
                        self.assertIsNone(result["summary_sha256"])
                    else:
                        self.assertIsNone(result["aa_summary_sha256"])
                        self.assertIn("missing_matched_aa", result["reasons"])

    def test_q1_and_x2_receipt_pin_changes_stop_readback(self):
        read_bytes = Path.read_bytes
        for name in ("Q1_OFFLINE_CONFORMANCE.json", "READBACK.json"):
            def altered(path):
                raw = read_bytes(path)
                return raw + b" " if path.name == name else raw

            with self.subTest(name=name), patch.object(Path, "read_bytes", altered):
                with self.assertRaisesRegex(contract.ContractError, f"{name}: seal digest mismatch"):
                    reopen_seam_work("M-SEAM-Q1")

    def test_live_seam_refuses_before_reading_work_or_attempts(self):
        record = self.record("M-SEAM-Q1")
        live = deepcopy(record)
        live["evidence_origin"] = "live"
        evidence = Mock()
        with patch.object(seam_work, "reopen_bank", side_effect=AssertionError("live tried to read fixture bank")):
            result = review_fixture_trial(live, evidence, cleanup_states={})
            evidence.record.assert_not_called()
            result_aa = review_fixture_trial(record, None, aa=(live, evidence), cleanup_states={})
        self.assertEqual(result_aa, result)
        self.assertEqual(result["disposition"], "OPEN")
        self.assertIn("LIVE_EXECUTION_PARKED", result["reasons"])
        self.assertEqual(result["live_gates"]["signed_live_baseline"], "AUSENTE — no inventar")
