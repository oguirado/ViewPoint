# SPDX-License-Identifier: AGPL-3.0-only
"""M-K-CANON reference reopen, reducer integration and adverse controls."""

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
import unittest
from unittest.mock import patch

from engine.trials import pairs

from contracts import pins
from slot_host.projections import schema

from .. import kernel, measure_pilot2
from ..measure_contract import contract
from ..measure_contract.seals import FactoryEvidence, OpaqueSeal
from ..measure_pilot2.cells import CANON_INPUTS, EVIDENCE
from . import canon_work, reopen_canon_work, replay, review_fixture_trial, test_trials


def run_canonicalization(af, cases, *, candidate):
    """Witness the fixture operations on both accepted implementations."""
    observations = []
    for row in cases:
        identity = row.identity
        payload, method = identity.input_bytes, identity.method
        output = digest = rejection = None
        if method == "sha256_strict":
            try:
                if candidate:
                    value = kernel.decode_json(payload, profile="S")
                    output = kernel.canonical_s(value)
                    digest = kernel.sha256_strict(value).sha256
                else:
                    value = json.loads(payload, object_pairs_hook=af._unique_object,
                                       parse_float=af._reject_number)
                    output = af.canonical_json(value).encode()
                    digest = af.sha256_json(value)
            except (af.ContractError, kernel.KernelError) as error:
                rejection = (error.code, error.rc)
        elif method == "sha256_rea_raw_pin":
            output = payload
            if candidate:
                with NamedTemporaryFile(dir=Path(__file__).resolve().parent) as source:
                    source.write(payload)
                    source.flush()
                    digest = kernel.sha256_rea_raw_pin(source.name).sha256
            else:
                digest = sha256(payload).hexdigest()
        elif method == "sha256_jcs":
            value = json.loads(payload, object_pairs_hook=pins.unique_keys)
            output = schema.jcs_bytes(value)
            digest = kernel.sha256_jcs(value).sha256 if candidate else schema.digest(value)
        else:
            value = json.loads(payload, object_pairs_hook=pins.unique_keys)
            output = (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                                 allow_nan=False) + "\n").encode()
            digest = kernel.sha256_rea_pin(value).sha256 if candidate else pins.canonical_digest(value)
            if identity.claimed_sha256 is not None and digest != identity.claimed_sha256:
                rejection = ("extension_canonical_pin_mismatch", 5)
                output = digest = None
        observations.append(canon_work.CaseObservation(identity, output, digest, rejection))
    return tuple(observations)


class CanonWorkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = canon_work.reopen_cases(Path(EVIDENCE))
        path, = (Path(path) for path in CANON_INPUTS if path.endswith("/core.py"))
        cls.assert_reference_pin(path)
        spec = importlib.util.spec_from_file_location("af_canon_reference", path)
        af = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(af)
        cls.af = af
        cls.reference = run_canonicalization(af, cls.cases, candidate=False)
        cls.candidate = run_canonicalization(af, cls.cases, candidate=True)
        cls.pilot = contract.read_contract(measure_pilot2.SEALED / "M-K-CANON.contract.json")

    @staticmethod
    def assert_reference_pin(path):
        if sha256(path.read_bytes()).hexdigest() != CANON_INPUTS[str(path)]:
            raise AssertionError("AF reference core pin mismatch")

    def setUp(self):
        self.record = deepcopy(self.pilot)
        self.aa_record = deepcopy(self.pilot)
        self.aa_record.update(mode="aa", min_blocks=10, candidate_id=self.pilot["baseline_id"])
        self.aa_record["offered_schedule"] = [
            {"block_id": f"canon-aa-block-{n}", "session_id": f"canon-aa-session-{n}",
             "offsets_ns": [0], "stratum": "corpus"}
            for n in range(10)
        ]
        self.rows, self.observations = self.phase(self.record, self.reference, self.candidate, "1")
        self.aa_rows, self.aa_observations = self.phase(self.aa_record, self.reference, self.reference, "3")
        self.cleanup = {(row.session_id, row.arm): "confirmed_retired"
                        for phase in (self.rows, self.aa_rows) for row in phase["windows"]}

    @staticmethod
    def phase(record, arm_a, arm_b, source):
        rows = test_trials.TrialGuardTest.make_rows(record, pairs.Source(source * 64, source * 64, 1))
        _, assignments = contract.register(record)
        observations = {
            attempt["attempt_id"]: canon_work.AttemptObservation(
                block["session_id"], attempt["arm"], arm_a if attempt["arm"] == "A" else arm_b,
            )
            for block in assignments.record(pairs.ASSIGNMENTS)["blocks"]
            for attempt in block["attempts"]
        }
        return rows, observations

    @staticmethod
    def seal(record, rows, observations, *, mismatched_attempt=None):
        _, assignments = contract.register(record)
        sealed_rows = {**rows, "finishes": [
            replace(finish, output_sha256=(
                "e" * 64 if finish.attempt_id == mismatched_attempt
                else canon_work.output_sha256(observations[finish.attempt_id])
            ))
            for finish in rows["finishes"]
        ]}
        return contract.seal_evidence(record, assignments, **sealed_rows)

    def sealed_review_inputs(self):
        evidence = self.seal(self.record, self.rows, self.observations)
        aa = (self.aa_record, self.seal(self.aa_record, self.aa_rows, self.aa_observations))
        params = {"aa": aa, "cleanup_states": self.cleanup, "canon_observations": self.observations,
                  "aa_canon_observations": self.aa_observations}
        return evidence, params

    def review(self, **overrides):
        evidence, params = self.sealed_review_inputs()
        result = review_fixture_trial(self.record, evidence, **{**params, **overrides})
        self.assertFalse(result["promotion"])
        self.assertIsNone(result["value_id"])
        return result

    def test_registered_pilot_and_disjoint_aa_reopen_every_reference_case(self):
        work = reopen_canon_work()
        assignments = (measure_pilot2.SEALED / "M-K-CANON.assignments.json").read_bytes()
        self.assertEqual(work["workload"]["pilot_assignments_sha256"], sha256(assignments).hexdigest())
        self.assertEqual(work["pilot_scheduled_cases_per_arm"], {"A": 492, "B": 492})
        self.assertEqual(sum(case["rejection"] is not None for case in work["oracle"]), 6)
        self.assertEqual(work["oracle"], [case.record() for case in self.cases])
        for is_pilot, phase in ((True, self.observations), (False, self.aa_observations)):
            for attempt_id, observation in phase.items():
                cases = run_canonicalization(self.af, self.cases,
                                             candidate=is_pilot and observation.arm == "B")
                phase[attempt_id] = replace(observation, cases=cases)
        result = self.review()
        self.assertEqual(result["engine_resolution"], "PILOT")
        self.assertEqual(result["disposition"], "OPEN")
        self.assertIsNotNone(result["aa_summary_sha256"])
        self.assertEqual(result["canon_work"]["trial"]["denominators"],
                         {arm: {"scheduled": 492, "matched": 492} for arm in pairs.ARMS})
        self.assertEqual(result["canon_work"]["aa"]["denominators"],
                         {arm: {"scheduled": 1230, "matched": 1230} for arm in pairs.ARMS})
        self.assertEqual(result["reasons"], ["signed_live_baseline_absent"])
        self.assertEqual(result["eligible_floor"], "AUSENTE — no inventar")

    def test_published_cases_use_kernel_digest_domains(self):
        work = reopen_canon_work()
        errors = []
        for row in work["oracle"]:
            try:
                if row["output_sha256"] is None:
                    kernel.profiles.check_digest_method(row["profile"], row["method"])
                else:
                    kernel.Digest(row["profile"], row["method"], row["output_sha256"])
            except kernel.KernelError as error:
                errors.append((row["case_id"], error.code))
        self.assertEqual(errors, [], f"{len(errors)} invalid digest domains, first: {errors[:1]}")
        raw = next(row for row in work["oracle"] if row["case_id"] == "contracts/PINS.json:raw")
        self.assertEqual((raw["profile"], raw["method"]), ("R", "sha256_rea_raw_pin"))

    def test_publisher_refuses_a_wrong_kernel_digest_domain(self):
        raw = next(case for case in self.cases if case.identity.case_id == "contracts/PINS.json:raw")
        invalid = replace(raw, identity=replace(raw.identity, method="sha256_file"))
        _, assignments = contract.register(self.pilot)
        with self.assertRaisesRegex(kernel.KernelError, "digest_method_mismatch"):
            canon_work.bind_work(self.pilot, assignments, (invalid,))

    def bind_decision(self):
        work = reopen_canon_work()
        for record in (self.record, self.aa_record):
            record.update(workload_sha256=work["workload_sha256"], oracle_sha256=work["oracle_sha256"])
            record["quality_guard"]["oracle_sha256"] = work["oracle_sha256"]
        self.record.update(mode="decision", min_blocks=10, offered_schedule=[
            {**block, "block_id": block["block_id"] + "-decision", "session_id": block["session_id"] + "-decision"}
            for block in self.aa_record["offered_schedule"]
        ])

    def test_new_decision_review_uses_work_pins_and_known_reducer(self):
        self.bind_decision()
        self.rows, self.observations = self.phase(self.record, self.reference, self.candidate, "1")
        self.aa_rows, self.aa_observations = self.phase(self.aa_record, self.reference, self.reference, "3")
        self.cleanup = {(row.session_id, row.arm): "confirmed_retired"
                        for phase in (self.rows, self.aa_rows) for row in phase["windows"]}
        result = self.review()
        self.assertIsNotNone(result["aa_summary_sha256"])
        self.assertEqual(result["denominators"]["B"], {"scheduled": 10, "verified": 10, "paired": 10})

    def test_decision_requires_equal_aa_offered_work(self):
        self.bind_decision()
        self.aa_record["offered_schedule"].append({
            "block_id": "canon-aa-block-extra", "session_id": "canon-aa-session-extra",
            "offsets_ns": [0], "stratum": "corpus",
        })
        self.rows, self.observations = self.phase(self.record, self.reference, self.candidate, "1")
        self.aa_rows, self.aa_observations = self.phase(self.aa_record, self.reference, self.reference, "3")
        self.aa_rows["finishes"][0] = replace(self.aa_rows["finishes"][0],
                                             disposition="stopped", oracle_verified=False)
        evidence, params = self.sealed_review_inputs()
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as missing:
            for root in (Path(EVIDENCE), Path(missing)):
                with self.subTest(evidence_root=root):
                    with self.assertRaisesRegex(contract.ContractError, "A/A offered schedule mismatch"):
                        review_fixture_trial(self.record, evidence, evidence_root=root, **params)

    def test_historical_fixture_status_and_absent_floor_survive_reopen(self):
        report = replay()["cells"]["M-K-CANON"]
        self.assertEqual(report["historical"]["fixture_aa"]["resolution"], "NOISE_FLOOR")
        self.assertEqual(report["historical"]["fixture_pilot"]["resolution"], "PILOT")
        self.assertEqual(report["historical"]["eligible_floor"], "AUSENTE — no inventar")
        self.assertEqual(report["historical"]["native_disposition"], "OPEN")
        self.assertEqual(report["historical"]["native_collector"], "collector_binding_absent")
        self.assertEqual(report["disposition"], "OPEN")
        self.assertIsNone(report["value_id"])
        self.assertEqual(report["canon_work"]["workload_sha256"], reopen_canon_work()["workload_sha256"])

    def alter(self, case_id, change, *, phase="pilot", all_attempts=True):
        observations = self.observations if phase == "pilot" else self.aa_observations
        for attempt_id, observation in list(observations.items()):
            cases = list(observation.cases)
            index = next(i for i, case in enumerate(cases) if case.identity.case_id == case_id)
            cases[index:index + 1] = change(cases[index])
            observations[attempt_id] = replace(observation, cases=tuple(cases))
            if not all_attempts:
                return observation.arm

    def assert_both_arms_reject(self, case_id):
        result = self.review()
        self.assertEqual(result["disposition"], "QUALITY_REGRESSION")
        self.assertEqual(result["engine_resolution"], "INSUFFICIENT_PAIRS")
        self.assertEqual(result["canon_work"]["trial"]["first_difference"]["expected_case"], case_id)
        self.assertEqual(result["denominators"],
                         {arm: {"scheduled": 4, "verified": 0, "paired": 0} for arm in pairs.ARMS})

    def test_matching_arms_cannot_omit_the_same_rejection(self):
        case = "K1-S-I01:0"
        self.alter(case, lambda original: [])
        self.assert_both_arms_reject(case)

    def test_matching_arms_cannot_substitute_equal_length_input(self):
        case = "S:shared-09"

        def substitute(original):
            data = original.identity.input_bytes
            substitute = data.replace(b"-17", b"-18")
            self.assertEqual(len(data), len(substitute))
            self.assertNotEqual(data, substitute)
            return [replace(original, identity=replace(original.identity, input_bytes=substitute))]

        self.alter(case, substitute)
        self.assert_both_arms_reject(case)

    def test_matching_reported_hashes_cannot_cover_wrong_output_bytes(self):
        case = "S:shared-02"
        self.alter(case, lambda original: [replace(original, output_bytes=b"1\n")])
        self.assert_both_arms_reject(case)

    def test_matching_rehashed_wrong_bytes_cannot_replace_reference(self):
        case = "R:shared-02"
        self.alter(case, lambda original: [
            replace(original, output_bytes=b"1\n", output_sha256=sha256(b"1\n").hexdigest()),
        ])
        self.assert_both_arms_reject(case)

    def test_one_failed_attempt_remains_in_the_reducer_denominator(self):
        arm = self.alter("K1-R-V02", lambda original: [], all_attempts=False)
        result = self.review()
        self.assertEqual(result["denominators"][arm], {"scheduled": 4, "verified": 3, "paired": 3})
        self.assertIn("unverified_scheduled_attempts", result["reasons"])
        self.assertEqual(result["disposition"], "QUALITY_REGRESSION")

    def test_failed_terminal_remains_with_full_case_readback(self):
        first = self.rows["finishes"][0]
        self.rows["finishes"][0] = replace(first, disposition="failed", oracle_verified=False)
        arm = self.observations[first.attempt_id].arm
        result = self.review()
        self.assertEqual(result["denominators"][arm], {"scheduled": 4, "verified": 3, "paired": 3})
        self.assertEqual(result["canon_work"]["trial"]["first_difference"]["reason"],
                         "missing_completed_timing")
        self.assertEqual(result["disposition"], "OPEN")

    def test_missing_observations_are_open_and_unverified(self):
        result = self.review(canon_observations=None)
        self.assertEqual(result["disposition"], "OPEN")
        self.assertIn("missing_canon_attempt_observations", result["reasons"])
        self.assertEqual(result["denominators"]["A"], {"scheduled": 4, "verified": 0, "paired": 0})

    def test_missing_timing_stays_open_with_scheduled_denominators(self):
        result = review_fixture_trial(self.record, None, cleanup_states={})
        self.assertEqual(result["disposition"], "OPEN")
        self.assertEqual(result["denominators"]["B"], {"scheduled": 4, "verified": 0, "paired": 0})
        self.assertIn("missing_canon_timing_seal", result["reasons"])
        self.assertIsNone(result["summary_sha256"])
        self.assertIsNone(result["value_id"])

    def test_missing_and_stale_reference_fail_before_timing_scores(self):
        original = Path.read_bytes

        def missing(path):
            if path.name == "REFERENCE_EXPECTED.json":
                raise FileNotFoundError(path)
            return original(path)

        with patch.object(Path, "read_bytes", missing):
            result = self.review()
        self.assertIn("missing_canon_reference_work", result["reasons"])
        self.assertIsNone(result["summary_sha256"])

        def altered(path):
            data = original(path)
            return data + b" " if path.name == "REFERENCE_EXPECTED.json" else data

        with patch.object(Path, "read_bytes", altered), patch.object(pairs, "summarize") as reduce:
            with self.assertRaisesRegex(contract.ContractError, "REFERENCE_EXPECTED.json: seal digest mismatch"):
                self.review()
            reduce.assert_not_called()

    def test_aa_missing_a_rejecting_case_cannot_supply_a_matched_comparator(self):
        self.alter("K1-R-V02", lambda original: [], phase="aa")
        result = self.review()
        self.assertEqual(result["engine_resolution"], "PILOT")
        self.assertIsNone(result["aa_summary_sha256"])
        self.assertIn("unverified_canon_aa_work", result["reasons"])
        self.assertIn("missing_matched_aa", result["reasons"])

    def test_aa_reusing_timing_sources_is_refused(self):
        self.aa_rows, self.aa_observations = self.phase(self.aa_record, self.reference, self.reference, "1")
        result = self.review()
        self.assertIsNone(result["aa_summary_sha256"])
        self.assertIn("reused_canon_aa_timing", result["reasons"])

    def test_aa_with_a_different_reference_pin_is_refused(self):
        self.aa_record["oracle_sha256"] = "f" * 64
        self.aa_record["quality_guard"]["oracle_sha256"] = self.aa_record["oracle_sha256"]
        self.aa_rows, self.aa_observations = self.phase(self.aa_record, self.reference, self.reference, "3")
        evidence, params = self.sealed_review_inputs()
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as missing:
            for root in (Path(EVIDENCE), Path(missing)):
                with self.subTest(evidence_root=root):
                    with self.assertRaisesRegex(contract.ContractError, "canonicalization comparison workload binding mismatch"):
                        review_fixture_trial(self.record, evidence, evidence_root=root, **params)

    def test_missing_aa_and_undrained_lease_block_fixture_review(self):
        result = self.review(aa=None, aa_canon_observations=None, cleanup_states={})
        self.assertEqual(result["disposition"], "OPEN")
        self.assertIsNone(result["aa_summary_sha256"])
        self.assertIn("missing_matched_aa", result["reasons"])
        self.assertIn("undrained_lease", result["reasons"])

    def test_aa_safety_stop_survives_unverified_case_work(self):
        self.aa_rows["finishes"][0] = replace(self.aa_rows["finishes"][0],
                                             disposition="stopped", oracle_verified=False)
        result = self.review()
        self.assertEqual(result["disposition"], "SAFETY_STOP")
        self.assertEqual(result["canon_work"]["aa"]["engine_resolution"], "SAFETY_STOP")
        self.assertIsNone(result["aa_summary_sha256"])

    def test_terminal_disposition_survives_missing_reference_work(self):
        self.bind_decision()
        self.rows, self.observations = self.phase(self.record, self.reference, self.candidate, "1")
        self.aa_rows, self.aa_observations = self.phase(self.aa_record, self.reference, self.reference, "3")
        self.cleanup = {(row.session_id, row.arm): "confirmed_retired"
                        for phase in (self.rows, self.aa_rows) for row in phase["windows"]}
        scheduled = sum(len(block["offsets_ns"]) for block in self.record["offered_schedule"])
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as missing:
            for stopped in (None, "primary", "aa"):
                with self.subTest(stopped=stopped):
                    phase = {"primary": self.rows, "aa": self.aa_rows}.get(stopped)
                    if phase is not None:
                        finish = phase["finishes"][0]
                        phase["finishes"][0] = replace(finish, disposition="stopped", oracle_verified=False)
                    evidence, params = self.sealed_review_inputs()
                    if phase is not None:
                        phase["finishes"][0] = finish
                    complete = review_fixture_trial(self.record, evidence, evidence_root=Path(EVIDENCE), **params)
                    absent = review_fixture_trial(self.record, evidence, evidence_root=Path(missing), **params)
                    expected = "OPEN" if stopped is None else "SAFETY_STOP"
                    self.assertEqual(complete["disposition"], expected)
                    self.assertEqual(absent["disposition"], expected)
                    if stopped == "primary":
                        self.assertEqual(complete["engine_resolution"], "SAFETY_STOP")
                    elif stopped == "aa":
                        self.assertEqual(complete["canon_work"]["aa"]["engine_resolution"], "SAFETY_STOP")
                    self.assertEqual(absent["reasons"], ["missing_canon_reference_work", "missing_matched_aa",
                                                         "signed_live_baseline_absent"])
                    self.assertEqual(absent["denominators"], {
                        arm: {"scheduled": scheduled, "verified": 0, "paired": 0} for arm in pairs.ARMS
                    })
                    self.assertEqual(absent["eligible_floor"], "AUSENTE — no inventar")
                    self.assertFalse(absent["promotion"])
                    for field in ("value_id", "engine_resolution", "summary_sha256", "aa_summary_sha256", "canon_work"):
                        self.assertIsNone(absent[field], field)

    def test_valid_observations_must_match_their_timing_finish(self):
        sealed = self.seal(self.record, self.rows, self.observations,
                           mismatched_attempt=self.rows["finishes"][0].attempt_id)
        result = review_fixture_trial(self.record, sealed, cleanup_states=self.cleanup,
                                      canon_observations=self.observations)
        self.assertEqual(result["canon_work"]["trial"]["first_difference"]["reason"],
                         "timing_output_binding_mismatch")
        self.assertEqual(result["disposition"], "QUALITY_REGRESSION")

    def test_finish_repeats_are_idempotent_and_conflicts_fail_in_either_order(self):
        evidence, params = self.sealed_review_inputs()
        expected = review_fixture_trial(self.record, evidence, **params)

        for phase, record, rows, observations in (
            ("trial", self.record, self.rows, self.observations),
            ("aa", self.aa_record, self.aa_rows, self.aa_observations),
        ):
            def review_phase(seal, observed):
                if phase == "trial":
                    return review_fixture_trial(
                        self.record, seal, **{**params, "canon_observations": observed},
                    )
                return review_fixture_trial(
                    self.record, evidence,
                    **{**params, "aa": (record, seal), "aa_canon_observations": observed},
                )

            finish = rows["finishes"][0]
            finishes = rows["finishes"]
            with self.subTest(phase=phase, repeat="identical"):
                repeated = self.seal(record, {**rows, "finishes": [*finishes, finish]}, observations)
                actual = review_phase(repeated, observations)
                # A summary digest commits the full input seal, including any replayed rows.
                for field in ("disposition", "engine_resolution", "denominators", "canon_work", "reasons"):
                    self.assertEqual(actual[field], expected[field])

            conflicting = self.seal(record, {
                **rows, "finishes": [*finishes, replace(finish, oracle_verified=False)],
            }, observations)
            fields = conflicting.medicion.record(pairs.EVIDENCE)
            fields["finishes"].reverse()
            reversed_seal = pairs.Seal(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("ascii"))
            receipt = json.loads(conflicting.binding.data)
            receipt["medicion_evidence_sha256"] = reversed_seal.digest
            data = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
            reversed_evidence = FactoryEvidence(OpaqueSeal(data, sha256(data).hexdigest()), reversed_seal)
            absent = dict(observations)
            del absent[finish.attempt_id]

            for order, seal in (("sealed", conflicting), ("reversed", reversed_evidence)):
                with self.subTest(phase=phase, order=order):
                    with self.assertRaisesRegex(contract.ContractError, "conflicting immutable trial evidence"):
                        review_phase(seal, absent)

    def test_either_build_mismatch_refuses_before_canonicalization_reduction(self):
        for rows in (self.rows, self.aa_rows):
            rows["finishes"][0] = replace(rows["finishes"][0], disposition="stopped", oracle_verified=False)
        primary = self.record, self.seal(self.record, self.rows, self.observations)
        aa = self.aa_record, self.seal(self.aa_record, self.aa_rows, self.aa_observations)
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as missing:
            for index, (record, sealed) in enumerate((primary, aa)):
                trials = [primary, aa]
                trials[index] = {**record, "build_sha256": "e" * 64}, sealed
                for root in (Path(EVIDENCE), Path(missing)):
                    with self.subTest(trial=("primary", "A/A")[index], evidence_root=root):
                        with patch.object(pairs, "summarize") as reduce:
                            with self.assertRaisesRegex(contract.ContractError, "contract digest mismatch"):
                                review_fixture_trial(*trials[0], aa=trials[1], cleanup_states=self.cleanup,
                                                     evidence_root=root)
                            reduce.assert_not_called()

    def test_mislabeled_canonicalization_cannot_bypass_the_work_gate(self):
        self.record["cell"] = "alternate"
        with self.assertRaisesRegex(contract.ContractError, "canonicalization measurement identity mismatch"):
            review_fixture_trial(self.record, None, cleanup_states={})

    def test_live_refuses_before_fixture_reopen(self):
        live_pilot = {**self.record, "evidence_origin": "live"}
        live_aa = {**self.aa_record, "evidence_origin": "live"}
        with patch.object(canon_work, "reopen_cases", side_effect=AssertionError("opened fixtures")):
            result = review_fixture_trial(self.record, None, aa=(live_aa, None), cleanup_states={})
            self.assertEqual(result, review_fixture_trial(live_pilot, None, cleanup_states={}))
        self.assertEqual(result["disposition"], "OPEN")
        self.assertFalse(result["promotion"])
        self.assertIn("LIVE_EXECUTION_PARKED", result["reasons"])
        for gate in ("physical_readiness", "signed_live_baseline", "accepted_live_stage", "live_integrate_decision"):
            self.assertEqual(result["live_gates"][gate], "AUSENTE — no inventar")
