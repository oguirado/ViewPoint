from dataclasses import asdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from engine.trials import pairs
from factory.re_factory.measure_contract import contract, pilots, seals


TEST_DIR = Path(__file__).resolve().parent
REA_ROOT = TEST_DIR.parents[3]
PILOTS = pilots.night_pilot_contracts


def pilot_record():
    return next(iter(PILOTS().values()))


def aa_record(**changes):
    record = pilot_record()
    record.update(mode="aa", candidate_id=record["baseline_id"], min_blocks=10,
                  offered_schedule=[
                      {"block_id": f"calibration-{i}", "session_id": f"aa-session-{i}",
                       "stratum": "corpus", "offsets_ns": [0, 1000]}
                      for i in range(10)
                  ])
    record.update(changes)
    return record


def trial(record, latency_ns):
    registration, assignments = contract.register(record)
    rows = {"arrivals": [], "finishes": [], "windows": [], "drains": []}
    source = pairs.Source("1" * 64, "2" * 64, 1)
    witness = record["witness_id"]
    for block in assignments.record(pairs.ASSIGNMENTS)["blocks"]:
        block_id = block["block_id"]
        session = block["session_id"]
        for index, arm in enumerate(block["order"]):
            opened = 30_000 * index
            work_end = opened + 10_000
            closed = work_end + 1_000

            def tick(ns):
                return pairs.Tick(session, ns)

            rows["windows"].append(pairs.Window(
                block_id, arm, session, witness, tick(opened), tick(work_end),
                tick(closed), source, process_cpu_ns=60,
            ))
            rows["drains"].append(pairs.Drain(
                block_id, arm, record["collector_id"], "boundary", tick(closed),
                source, offered=2, unsampled=0, sampled=2, emitted=2, drained=2,
                dropped=0, disposition="COMPLETE",
            ))
            for offered in (item for item in block["attempts"] if item["arm"] == arm):
                enqueue = opened + offered["offset_ns"]
                attempt_id = offered["attempt_id"]
                rows["arrivals"].append(pairs.Arrival(attempt_id, witness, tick(enqueue), source))
                rows["finishes"].append(pairs.Finish(
                    attempt_id, witness, tick(enqueue), tick(enqueue + latency_ns),
                    "completed", source, "3" * 64, record["oracle_sha256"], True,
                ))
    evidence = contract.seal_evidence(record, assignments, **rows)
    return registration, assignments, evidence


def rebind_contract_digest(evidence, record):
    receipt = json.loads(evidence.binding.data)
    receipt["contract_sha256"] = sha256(contract.contract_bytes(record)).hexdigest()
    data = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    return seals.FactoryEvidence(seals.OpaqueSeal(data, sha256(data).hexdigest()), evidence.medicion)


class ConstructorTests(unittest.TestCase):
    def test_every_night_stage_has_a_constructor_valid_fixture_pilot(self):
        registered = PILOTS()
        expected = {
            "re_kernel.digests": ("M-K-CANON", "other", "M-K-CANON"),
            "re_kernel.validation": ("M-K-VALID", "other", "M-K-VALID"),
            "re_kernel.worst_rc": ("M-K-VALID", "other", "M-K-VALID"),
            "re_kernel.publish": ("M-K-VALID", "other", "M-K-VALID"),
            "plan.compile": ("M-K-VALID", "other", "M-K-VALID"),
            "claim.ledger": ("M-K-VALID", "other", "M-K-VALID"),
            "spine.join": ("M-K-VALID", "other", "M-K-VALID"),
            "measure.contract": ("M-K-VALID", "other", "M-K-VALID"),
            "seed.load": ("M-SEED-LOAD", "other", "M-SEED-LOAD"),
            "seam.q1": ("M-SEAM-Q1", "agent_loop", "Q-REA-1"),
        }
        self.assertCountEqual((rec["stage_id"] for rec in registered.values()), expected.keys())
        for digest, record in registered.items():
            stage = record["stage_id"]
            with self.subTest(stage=stage):
                design = contract.render_design(record)
                self.assertIs(type(design), pairs.Design)
                self.assertEqual((design.cell, design.path, design.question), expected[stage])
                self.assertEqual((design.mode, record["evidence_origin"]), ("pilot", "fixture"))
                self.assertEqual((design.reference_profile, design.candidate_profile),
                                 ("boundary", "boundary"))
                self.assertNotEqual(design.witness_id, design.collector_id)
                data = contract.contract_bytes(record)
                self.assertEqual(sha256(data).hexdigest(), digest)
                self.assertTrue(data.endswith(b"\n"))
                registration, assignments = contract.register(record)
                reg = registration.record(pairs.PREREGISTRATION)
                self.assertEqual(reg["endpoints"]["primary"], "verified_outer_p95_ns")
                self.assertEqual(reg["endpoints"]["confidence"], .95)
                self.assertEqual(pairs.Design(**reg["design"]), design)
                assigned = assignments.record(pairs.ASSIGNMENTS)["blocks"]
                self.assertEqual(len({block["session_id"] for block in assigned}), len(assigned))
                self.assertEqual({block["order"] for block in assigned}, {"AB", "BA"})
                for block in assigned:
                    self.assertEqual(
                        [item["offset_ns"] for item in block["attempts"] if item["arm"] == "A"],
                        [item["offset_ns"] for item in block["attempts"] if item["arm"] == "B"],
                    )

    def test_ppm_conversions_match_exact_rational_values(self):
        record = pilot_record()
        record.update(min_coverage_ppm=932_147, max_overhead_ppm=26_487,
                      max_relative_ci_width_ppm=542_319)
        design = contract.render_design(record)
        self.assertEqual(design.min_coverage, float(Fraction(932_147, 1_000_000)))
        self.assertEqual(design.max_overhead_pct, float(Fraction(26_487, 10_000)))
        self.assertEqual(design.max_relative_ci_width_pct, float(Fraction(542_319, 10_000)))

    def test_seed_and_seam_workloads_pin_real_fixture_inputs(self):
        records = {record["stage_id"]: record for record in PILOTS().values()}
        for stage, rel in (("seed.load", "slot_host/measure/fixtures/manifest.json"),
                           ("seam.q1", "slot_host/adapters/rea/fixtures.json")):
            with self.subTest(stage=stage):
                design = contract.render_design(records[stage])
                self.assertEqual(design.workload_sha256,
                                 sha256((REA_ROOT / rel).read_bytes()).hexdigest())

    def test_origin_only_reaches_evidence_seal(self):
        fixture = pilot_record()
        live = {**fixture, "evidence_origin": "live"}
        self.assertEqual(contract.render_design(fixture), contract.render_design(live))
        registration, assignments = contract.register(fixture)
        self.assertEqual((registration, assignments), contract.register(live))
        design = registration.record(pairs.PREREGISTRATION)["design"]
        self.assertNotIn("origin", design)
        self.assertNotIn("evidence_origin", design)
        self.assertEqual(set(design), set(asdict(contract.render_design(fixture))) -
                         {"native_capture", "main_milestones"})
        for record in (fixture, live):
            with self.subTest(origin=record["evidence_origin"]):
                rows = {"arrivals": [], "finishes": [], "windows": [], "drains": []}
                evidence = contract.seal_evidence(record, assignments, **rows).medicion
                self.assertEqual(evidence.record(pairs.EVIDENCE)["origin"], record["evidence_origin"])
                self.assertEqual(evidence.record(pairs.EVIDENCE)["assignments"], assignments.digest)
        with self.assertRaisesRegex(contract.ContractError, "assignments disagree"):
            contract.seal_evidence({**fixture, "seed": 19}, assignments, **rows)

    def test_stage_annotations_stay_outside_design(self):
        record = pilot_record()
        adjusted = {**record, "primary_endpoint": "factory annotation",
                    "secondary": ["sample peak RSS"]}
        self.assertEqual(contract.render_design(record), contract.render_design(adjusted))
        self.assertNotEqual(contract.contract_bytes(record), contract.contract_bytes(adjusted))

    def test_measurement_contract_canonical_bytes_match_asset_factory(self):
        import asset_factory.core as af

        record = pilot_record()
        record["secondary"] = ["diagnóstico"]
        self.assertEqual(contract.contract_bytes(record), af.canonical_json(record).encode("utf-8"))

    def test_ab_is_not_a_design_mode(self):
        with self.assertRaisesRegex(contract.ContractError, "unknown experiment mode"):
            contract.render_design({**pilot_record(), "mode": "ab"})

    def test_aa_requires_identical_ids_and_profiles(self):
        self.assertEqual(contract.render_design(aa_record()).mode, "aa")
        for mutation in ({"candidate_id": "different"}, {"candidate_profile": "off"}):
            with self.subTest(mutation=mutation):
                with self.assertRaisesRegex(contract.ContractError, "same variant and capture profile"):
                    contract.render_design(aa_record(**mutation))

    def test_path_must_be_in_real_paths(self):
        with self.assertRaisesRegex(contract.ContractError, "unknown trial path"):
            contract.render_design({**pilot_record(), "medicion_path": "outside-PATHS"})

    def test_minimum_blocks_by_mode(self):
        for record, minimum in ((pilot_record(), 3), (aa_record(), 10),
                                ({**pilot_record(), "mode": "decision"}, 10)):
            with self.subTest(mode=record["mode"]):
                self.assertEqual(contract.render_design({**record, "min_blocks": minimum}).min_blocks,
                                 minimum)
                with self.assertRaisesRegex(contract.ContractError, "insufficient preregistered precision"):
                    contract.render_design({**record, "min_blocks": minimum - 1})

    def test_resamples_below_200_are_refused(self):
        for record in (pilot_record(), aa_record(), {**pilot_record(), "mode": "decision",
                                                     "min_blocks": 10}):
            with self.subTest(mode=record["mode"]):
                self.assertEqual(contract.render_design(record).resamples, 200)
                with self.assertRaisesRegex(contract.ContractError, "insufficient preregistered precision"):
                    contract.render_design({**record, "resamples": 199})

    def test_same_witness_and_collector_are_refused(self):
        record = pilot_record()
        with self.assertRaisesRegex(contract.ContractError, "independent work witness"):
            contract.render_design({**record, "collector_id": record["witness_id"]})

    def test_integer_contract_refuses_floats_and_boolean_ppm(self):
        for ppm in (930_000.0, True):
            with self.subTest(ppm=ppm):
                with self.assertRaisesRegex(contract.ContractError, "min_coverage_ppm must be an integer"):
                    contract.contract_bytes({**pilot_record(), "min_coverage_ppm": ppm})

    def test_registration_refuses_missing_schedule_short_schedule_and_reused_session(self):
        record = pilot_record()
        schedule = record.pop("offered_schedule")
        with self.assertRaisesRegex(contract.ContractError, "requires build_sha256 and offered_schedule"):
            contract.register(record)
        record["offered_schedule"] = schedule[:-1]
        with self.assertRaisesRegex(contract.ContractError, "too few blocks"):
            contract.register(record)
        schedule[1]["session_id"] = schedule[0]["session_id"]
        record["offered_schedule"] = schedule
        with self.assertRaisesRegex(ValueError, "independent sessions must be unique"):
            contract.register(record)

    def test_plan_requires_exact_contract_for_each_stage(self):
        registered = PILOTS()
        stages = [{"stage_id": rec["stage_id"], "measure_contract_ref": digest}
                  for digest, rec in registered.items()]
        plan = {"schema": "re.plan/v1", "stages": stages}
        contract.validate_plan(plan, registered)
        first_stage = stages[0]
        reference = first_stage.pop("measure_contract_ref")
        with self.assertRaisesRegex(contract.ContractError, "missing measure_contract_ref"):
            contract.validate_plan(plan, registered)
        first_stage["measure_contract_ref"] = reference
        with self.assertRaisesRegex(contract.ContractError, "digest mismatch"):
            contract.validate_plan(plan, {**registered, reference: {**registered[reference], "seed": 1}})
        first_stage["measure_contract_ref"] = stages[1]["measure_contract_ref"]
        with self.assertRaisesRegex(contract.ContractError, "stage mismatch"):
            contract.validate_plan(plan, registered)

    def test_profile_s_file_reader_refuses_duplicate_fields_and_float_tokens(self):
        record = pilot_record()
        with tempfile.TemporaryDirectory(dir=TEST_DIR) as temporary:
            path = Path(temporary) / "contract.json"
            data = contract.contract_bytes(record)
            path.write_bytes(data)
            self.assertEqual(contract.read_contract(path), record)
            path.write_bytes(b'{"mode":"pilot",' + data[1:])
            with self.assertRaisesRegex(contract.ContractError, "duplicate field"):
                contract.read_contract(path)
            path.write_bytes(data.replace(b'"min_blocks":3', b'"min_blocks":3.0'))
            with self.assertRaisesRegex(contract.ContractError, "non_integer_number"):
                contract.read_contract(path)


class CalibrationTests(unittest.TestCase):
    def test_complete_aa_has_a_noise_floor(self):
        record = aa_record()
        result = contract.require_noise_floor(record, *trial(record, 100)).record(pairs.SUMMARY)
        self.assertEqual(result["resolution"], "NOISE_FLOOR")
        self.assertEqual(result["origin"], "fixture")
        for metric in pairs.BUDGET_METRICS:
            self.assertEqual(result["intervals"][metric]["interval"], [0, 0])

    def test_swapped_contract_is_rejected_before_reduction(self):
        record = aa_record()
        registration, assignments, evidence = trial(record, 100)
        expected_record = {**record, "build_sha256": sha256(b"other fixture build").hexdigest()}
        self.assertEqual(contract.register(expected_record), (registration, assignments))

        with patch.object(pairs, "summarize", wraps=pairs.summarize) as summarize:
            with self.assertRaisesRegex(contract.ContractError, "factory evidence contract digest mismatch"):
                contract.require_noise_floor(expected_record, registration, assignments, evidence)
            summarize.assert_not_called()

    def test_rehashed_foreign_assignments_are_rejected_before_reduction(self):
        foreign = aa_record()
        registration, assignments, evidence = trial(foreign, 100)
        expected = {**foreign, "seed": foreign["seed"] + 1}
        self.assertNotEqual(contract.register(expected)[1], assignments)
        evidence = rebind_contract_digest(evidence, expected)
        message = "assignments disagree with measurement contract"

        with self.subTest(entry_point="verify_evidence_binding"):
            with self.assertRaisesRegex(contract.ContractError, message):
                seals.verify_evidence_binding(expected, assignments, evidence)
        with self.subTest(entry_point="require_noise_floor"):
            with patch.object(pairs, "summarize", wraps=pairs.summarize) as summarize:
                with self.assertRaisesRegex(contract.ContractError, message):
                    contract.require_noise_floor(expected, registration, assignments, evidence)
                summarize.assert_not_called()

    def test_mismatched_registration_is_rejected_before_reduction(self):
        record = aa_record()
        registration, assignments, evidence = trial(record, 100)
        foreign_registration, _ = contract.register({**record, "seed": record["seed"] + 1})
        self.assertNotEqual(foreign_registration, registration)

        with patch.object(pairs, "summarize", wraps=pairs.summarize) as summarize:
            with self.assertRaisesRegex(contract.ContractError, "registration disagrees with measurement contract"):
                contract.require_noise_floor(record, foreign_registration, assignments, evidence)
            summarize.assert_not_called()

    def test_pilot_contract_is_rejected_before_reduction(self):
        record = aa_record(mode="pilot", candidate_id="pilot-candidate")
        registration, assignments, evidence = trial(record, 100)

        with patch.object(pairs, "summarize", wraps=pairs.summarize) as summarize:
            with self.assertRaisesRegex(contract.ContractError, "A/A required"):
                contract.require_noise_floor(record, registration, assignments, evidence)
            summarize.assert_not_called()

    def test_rehashed_fixture_evidence_for_live_contract_is_rejected_before_reduction(self):
        fixture = aa_record()
        registration, assignments, evidence = trial(fixture, 100)
        live = {**fixture, "evidence_origin": "live"}
        self.assertEqual(contract.register(live), (registration, assignments))
        evidence = rebind_contract_digest(evidence, live)
        message = "Medicion evidence origin disagrees with measurement contract"

        with patch.object(pairs, "summarize", wraps=pairs.summarize) as summarize:
            with self.assertRaisesRegex(contract.ContractError, message):
                contract.require_noise_floor(live, registration, assignments, evidence)
            summarize.assert_not_called()

    def test_missing_budget_interval_is_undefined_effect(self):
        # Every paired attempt has zero latency, so relative tail harm is undefined.
        record = aa_record()
        registration, assignments, evidence = trial(record, 0)
        medicion, _ = seals.verify_evidence_binding(record, assignments, evidence)
        summary = pairs.summarize(registration, assignments, medicion).record(pairs.SUMMARY)
        self.assertIsNone(summary["intervals"]["tail_delta_pct"]["interval"])
        self.assertEqual(summary["resolution"], "UNDEFINED_EFFECT")
        with self.assertRaisesRegex(contract.ContractError, "UNDEFINED_EFFECT"):
            contract.require_noise_floor(record, registration, assignments, evidence)

    def test_live_calibration_needs_verified_custody(self):
        record = aa_record(evidence_origin="live")
        with self.assertRaisesRegex(contract.ContractError, "UNVERIFIED_CUSTODY"):
            contract.require_noise_floor(record, *trial(record, 100))


class SealTests(unittest.TestCase):
    def test_stored_profile_m_seals_preserve_bytes_and_refuse_wrong_hash(self):
        registration, _ = contract.register(pilot_record())
        with tempfile.TemporaryDirectory(dir=TEST_DIR) as temporary:
            directory = Path(temporary)
            for data in (registration.data, b'\xffopaque\n{"float": 1.20}\n'):
                seal = seals.store_seal(directory, data)
                self.assertEqual(seal.profile, "M")
                self.assertEqual(seal.sha256, sha256(data).hexdigest())
                path = directory / f"{seal.sha256}.json"
                self.assertEqual(path.read_bytes(), data)
                self.assertEqual(seals.store_seal(directory, data), seal)
                path.write_bytes(data + b"\n")
                with self.assertRaisesRegex(contract.ContractError, "seal digest mismatch"):
                    seals.read_seal(path, seal.sha256)
                with self.assertRaisesRegex(contract.ContractError, "seal digest mismatch"):
                    seals.store_seal(directory, data)


if __name__ == "__main__":
    unittest.main()
