"""Exercise the delivered bytes, the real Medicion constructor and refusal gates."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from engine.trials import pairs

from ..kernel import sha256_strict
from ..measure_contract import contract
from ..measure_pilot import SEALED as ACCEPTED
from ..measure_pilot.revision import revision_file_sha256
from ..measure_pilot.test_measure_pilot import (
    assert_input_drift_refused, assert_live_cli_refused, assert_rejects_false_revision_pin,
)
from . import __main__ as cli
from . import SEALED, cell_contract, seal_cell, verify_sealed
from .cells import COMPONENT, EVIDENCE, MCAP2_REA_REVISION, MEDICION_CAMPAIGN


EXPECTED = {
    "M-K-CANON": ("other", "M-K-CANON"),
    "M-SEED-LOAD": ("other", "M-SEED-LOAD"),
    "M-SEAM-Q1": ("agent_loop", "Q-REA-1"),
    "M-V-Q4": ("other", "Q-REA-4"),
    "M-V-Q6": ("other", "Q-REA-6"),
    "M-V-Q7": ("observation", "Q-REA-7"),
    "M-Q-AGENT-LOOP": ("agent_loop", "Q-REA-1"),
    "M-Q-DATA-MOVEMENT": ("data_movement", "Q-REA-1"),
    "M-A-OBS": ("observation", "Q-REA-3"),
    "Q-TORO-3": ("other", "Q-TORO-3"),
    "Q-TORO-1": ("other", "Q-TORO-1"),
    "Q-TORO-6": ("other", "Q-TORO-6"),
    "M-SEAM-Q1OPT": ("agent_loop", "Q-REA-1"),
}

EXPECTED_EXTERNAL_FILES = {
    f"{EVIDENCE}/context/RF-K/VECTORS.json",
    f"{EVIDENCE}/context/RF-K/REFERENCE_EXPECTED.json",
    "/home/OPERATOR/Documentos/publish/viewpoint-asset-factory/components/asset-factory/asset_factory/core.py",
    f"{MEDICION_CAMPAIGN}/engine-repo/docs/DECISION_QUESTIONS.json",
    f"{EVIDENCE}/measure/canon/DISPOSITION.json",
    f"{EVIDENCE}/measure/seam/DISPOSITION.json",
    f"{EVIDENCE}/measure/seam2/DISPOSITION.json",
    f"{MEDICION_CAMPAIGN}/w41r/out/q1opt/REPORT.md",
    f"{MEDICION_CAMPAIGN}/w41r/out/q1opt/DISPOSITION.json",
}


class PilotContracts(unittest.TestCase):
    def test_exact_inventory_constructs_and_registers_with_real_medicion(self):
        receipt = verify_sealed()
        self.assertEqual(set(receipt["cells"]), EXPECTED.keys())
        self.assertEqual(receipt["status"], "OK")
        self.assertEqual(receipt["origin"], "fixture")
        self.assertIs(receipt["promotion"], False)
        for cell, (path, question) in EXPECTED.items():
            with self.subTest(cell=cell):
                file = SEALED / f"{cell}.contract.json"
                record = contract.read_contract(file)
                design = contract.render_design(record)
                self.assertIs(type(design), pairs.Design)
                self.assertEqual((design.cell, design.path, design.question), (cell, path, question))
                self.assertEqual((design.mode, design.reference_profile, design.candidate_profile),
                                 ("pilot", "boundary", "boundary"))
                self.assertNotEqual(design.witness_id, design.collector_id)
                self.assertEqual(record["primary_endpoint"], "verified_outer_p95_ns")
                self.assertEqual(record["evidence_origin"], "fixture")
                self.assertEqual(receipt["cells"][cell]["environment"]["core_ranges"], [[0, 4], [10, 14]])
                self.assertEqual(receipt["cells"][cell]["environment"]["core_class"], "A725")
                self.assertEqual(sha256(file.read_bytes()).hexdigest(),
                                 receipt["cells"][cell]["measure_contract_ref"])
                _, registration, assignments = seal_cell(record, receipt["cells"][cell])
                self.assertEqual(registration.data, (SEALED / f"{cell}.preregistration.json").read_bytes())
                self.assertEqual(assignments.data, (SEALED / f"{cell}.assignments.json").read_bytes())

    def test_sealed_bytes_have_the_correct_profiles_and_file_hashes(self):
        receipt = verify_sealed()
        refs = {row["path"]: row for row in receipt["receipts"]}
        self.assertEqual(len(refs), len(EXPECTED) * 3)
        self.assertEqual(set(refs), {file.name for file in SEALED.iterdir()} - {"receipt.json"})
        for name, row in refs.items():
            with self.subTest(file=name):
                data = (SEALED / name).read_bytes()
                self.assertEqual(row["sha256"], sha256(data).hexdigest())
                if name.endswith(".contract.json"):
                    self.assertEqual((row["profile"], row["digest_method"], row["schema"]),
                                     ("S", "sha256_strict", "re.measure-contract/v1"))
                else:
                    schema = pairs.PREREGISTRATION if name.endswith(".preregistration.json") else pairs.ASSIGNMENTS
                    self.assertEqual((row["profile"], row["digest_method"], row["schema"]),
                                     ("M", "sha256_file", schema))

    def test_sealed_input_pins_match_revision_and_external_files(self):
        receipt = json.loads((SEALED / "receipt.json").read_bytes())
        external_files = set()
        for cell, meta in receipt["cells"].items():
            for pins in (meta["workload"]["fixture_file_sha256"],
                         meta["build"]["fixture_source_file_sha256"]):
                for name, pin in pins.items():
                    with self.subTest(cell=cell, file=name):
                        self.assertEqual(revision_file_sha256(COMPONENT, MCAP2_REA_REVISION, name), pin)
            prior = meta.get("prior_evidence", {})
            entries = list(meta["workload"]["external_input_sha256"].items())
            for path_field, digest_field in (("disposition", "sha256"), ("report", "report_sha256"),
                                             ("x1_disposition", "x1_disposition_sha256")):
                if path_field in prior:
                    entries.append((prior[path_field], prior[digest_field]))
            for name, pin in entries:
                external_files.add(name)
                with self.subTest(cell=cell, file=name):
                    self.assertEqual(sha256(Path(name).read_bytes()).hexdigest(), pin)
        self.assertEqual(external_files, EXPECTED_EXTERNAL_FILES)

    def test_every_external_input_refuses_single_byte_drift(self):
        accepted_receipt = ACCEPTED / "receipt.json"
        paths = {accepted_receipt, Path(pairs.__file__).resolve(),
                 *(Path(name) for name in EXPECTED_EXTERNAL_FILES)}

        def error_for(path):
            if path == accepted_receipt:
                return "mcap_receipt_pin_mismatch"
            return f"file_pin_mismatch: {path}"

        assert_input_drift_refused(self, verify_sealed, paths, error_for)

    def test_trials_reads_the_single_verified_mcap2_identity(self):
        from .. import trials

        verified = verify_sealed(SEALED)
        self.assertEqual(verified, verify_sealed())
        self.assertFalse(SEALED.with_name("sealed-reconciled").exists())
        receipt, _, _ = trials._reopen_pilot("MCAP2", SEALED, trials.MCAP2_SHA256)
        self.assertEqual(receipt, verified)

    def test_verified_fixture_rejects_a_pin_missing_from_its_revision(self):
        from .. import measure_pilot2

        assert_rejects_false_revision_pin(
            self, measure_pilot2, "M-SEAM-Q1", "build", "fixture_source_file_sha256",
            "slot_host/adapters/rea/adapter_gate.py",
        )

    def test_batch_refuses_different_bytes_for_the_same_mcap2_identity(self):
        from .. import measure_pilot2

        def different_reason(cell):
            record, metadata = cell_contract(cell)
            if cell == "M-SEAM-Q1":
                metadata["reason"] = "other"
            return record, metadata

        with patch.object(measure_pilot2, "cell_contract", different_reason):
            with self.assertRaisesRegex(contract.ContractError, "^seal_bytes_mismatch: receipt.json$"):
                measure_pilot2.batch()

    def test_duplicate_guard_refuses_corrupt_mcap_member_with_intact_receipt(self):
        member = ACCEPTED / "M-K-VALID.contract.json"
        record, metadata = cell_contract("M-K-CANON")
        assert_input_drift_refused(
            self, lambda: seal_cell(record, metadata), {member},
            lambda path: f"seal_bytes_mismatch: {path.name}",
        )

    def test_live_cli_refuses_before_sealing_or_verifying(self):
        assert_live_cli_refused(self, cli)

    def test_sealing_refuses_malformed_or_mismatched_input_pins(self):
        cases = (
            ("M-K-CANON", "workload", "fixture_file_sha256"),
            ("M-K-CANON", "workload", "external_input_sha256"),
            ("M-K-CANON", "build", "fixture_source_file_sha256"),
            ("M-K-CANON", "prior_evidence", "sha256"),
            ("M-SEAM-Q1", "prior_evidence", "x1_disposition_sha256"),
            ("M-SEAM-Q1OPT", "prior_evidence", "report_sha256"),
        )
        for cell, group, field in cases:
            record, metadata = cell_contract(cell)
            if group == "prior_evidence":
                pins, name = metadata[group], field
            else:
                pins = metadata[group][field]
                name = next(iter(pins))
            pin = pins[name]
            wrong_pin = ("revision_pin_mismatch" if field in {
                "fixture_file_sha256", "fixture_source_file_sha256",
            } else "file_pin_mismatch")
            for label, replacement, error in (
                ("truncated", pin[:47], "invalid_file_pin"),
                ("uppercase", pin.upper(), "invalid_file_pin"),
                ("wrong", "0" * 64, wrong_pin),
            ):
                with self.subTest(cell=cell, field=field, mutation=label):
                    pins[name] = replacement
                    if group != "prior_evidence":
                        record[f"{group}_sha256"] = sha256_strict(metadata[group]).sha256
                    with self.assertRaisesRegex(contract.ContractError, f"^{error}:"):
                        seal_cell(record, metadata)

    def test_each_planned_stratum_has_a_floor_and_balanced_independent_sessions(self):
        receipt = verify_sealed()
        for cell, metadata in receipt["cells"].items():
            with self.subTest(cell=cell):
                record = contract.read_contract(SEALED / f"{cell}.contract.json")
                floor = metadata["aa_floor"]
                self.assertEqual(set(floor["strata"]), set(record["strata"]))
                self.assertEqual(floor["mode"], "aa")
                self.assertEqual(floor["comparison_id"], record["baseline_id"])
                self.assertEqual(floor["profile"], record["reference_profile"])
                self.assertGreaterEqual(floor["min_blocks_per_stratum"], 10)
                self.assertGreaterEqual(floor["resamples"], 200)
                self.assertEqual(floor["confidence_ppm"], 950_000)
                self.assertEqual(floor["budget_metrics"], list(pairs.BUDGET_METRICS))
                self.assertEqual(floor["missing_interval_resolution"], "UNDEFINED_EFFECT")
                self.assertTrue(all(row["interval"] is None for row in floor["strata"].values()))
                blocks = json.loads((SEALED / f"{cell}.assignments.json").read_bytes())["blocks"]
                counts = Counter((row["stratum"], row["order"]) for row in blocks)
                self.assertEqual(len({row["session_id"] for row in blocks}), len(blocks))
                for stratum in record["strata"]:
                    self.assertEqual(counts[stratum, "AB"], counts[stratum, "BA"])
                    self.assertGreaterEqual(2 * counts[stratum, "AB"], record["min_blocks"])
                for row in blocks:
                    offsets = {arm: [a["offset_ns"] for a in row["attempts"] if a["arm"] == arm] for arm in "AB"}
                    self.assertEqual(offsets["A"], offsets["B"])

    def test_q1opt_requires_per_face_confirmation_and_matched_floors(self):
        record, metadata = cell_contract("M-SEAM-Q1OPT")
        guard = metadata["oracle"]["confirmation"]
        face_names = {"cli", "json", "mcp", "router"}
        self.assertEqual(record["baseline_id"], "q1stamp-51d51bb397f2f0c82d9b27e31edd82322d7e78bd")
        self.assertEqual(record["candidate_id"], "q1opt-661c41ef1828edcbe623d95728af890913c15c86")
        self.assertEqual(record["primary_endpoint"], "verified_outer_p95_ns")
        self.assertIn("per_face_p95_ns", record["secondary"])
        self.assertEqual(set(guard["faces"]), face_names)
        self.assertEqual(set(record["strata"]), face_names)
        self.assertEqual(set(metadata["aa_floor"]["strata"]), face_names)
        self.assertEqual(guard["max_face_p95_harm_ppm"], 30_000)
        self.assertEqual(guard["min_pooled_p95_gain_ppm"], 100_000)
        self.assertTrue(guard["require_independent_face_timings"])
        self.assertTrue(guard["require_complete_face_coverage"])
        self.assertEqual(metadata["prior_evidence"]["fixture_status"], "INSUFFICIENT")
        self.assertEqual(metadata["reason"], "collector_binding_absent")

    def test_owner_gates_preserve_queued_dispatch_and_offline_toro(self):
        receipt = verify_sealed()
        for name in ("M-Q-AGENT-LOOP", "M-Q-DATA-MOVEMENT"):
            cell = receipt["cells"][name]
            self.assertEqual(cell["run_status"], "queued")
            self.assertEqual(set(cell["stop_policy"]["owner_gates"]),
                             {"actual install", "T03", "T05", "T06", "MAIN enrolment"})
        for question in ("Q-TORO-1", "Q-TORO-3", "Q-TORO-6"):
            cell = receipt["cells"][question]
            self.assertEqual(cell["run_status"], "queued")
            self.assertIn("D-TORO-STANDBY-NO-CONNECTION", cell["stop_policy"]["owner_gates"])
            self.assertIs(cell["stop_policy"]["physical_connection_permitted"], False)
        self.assertEqual(receipt["cells"]["M-A-OBS"]["question_ids"], ["Q-REA-3", "Q-REA-7"])
        self.assertEqual(receipt["cells"]["M-A-OBS"]["oracle"]["service_target"]["p95_ns_lt"], 500_000_000)

    def test_promotion_true_refused_anywhere(self):
        record, metadata = cell_contract("M-K-CANON")
        for location in ("contract", "metadata", "stop_policy"):
            with self.subTest(location=location):
                altered_record, altered_metadata = deepcopy((record, metadata))
                targets = {
                    "contract": altered_record, "metadata": altered_metadata,
                    "stop_policy": altered_metadata["stop_policy"],
                }
                targets[location]["promotion"] = True
                with self.assertRaisesRegex(contract.ContractError, "^promotion_forbidden$"):
                    seal_cell(altered_record, altered_metadata)

    def test_missing_aa_stratum_refused_even_with_other_faces_present(self):
        record, metadata = cell_contract("M-SEAM-Q1OPT")
        for face in record["strata"]:
            with self.subTest(face=face):
                altered = deepcopy(metadata)
                del altered["aa_floor"]["strata"][face]
                with self.assertRaisesRegex(contract.ContractError, "^missing_aa_floor_stratum$"):
                    seal_cell(record, altered)

    def test_missing_floor_refused(self):
        record, metadata = cell_contract("M-K-CANON")
        del metadata["aa_floor"]
        with self.assertRaisesRegex(contract.ContractError, "^missing_aa_floor_stratum$"):
            seal_cell(record, metadata)

    def test_accepted_mcap_cells_refused_as_duplicates(self):
        accepted = json.loads((ACCEPTED / "receipt.json").read_bytes())
        self.assertEqual(set(accepted["cells"]), {"M-CAP-60FPS", "M-CAP-STOP", "M-CAP-RJOURNAL", "M-K-VALID"})
        for cell, metadata in accepted["cells"].items():
            with self.subTest(cell=cell):
                record = contract.read_contract(ACCEPTED / f"{cell}.contract.json")
                with self.assertRaisesRegex(contract.ContractError, "^duplicate_mcap_cell$"):
                    seal_cell(record, metadata)

    def test_capture_above_boundary_refused_without_proof(self):
        record, metadata = cell_contract("M-SEAM-Q1")
        for arm in ("reference_profile", "candidate_profile"):
            for profile in ("sampled", "diagnostic"):
                with self.subTest(arm=arm, profile=profile):
                    with self.assertRaisesRegex(contract.ContractError, "^boundary_capture_required$"):
                        seal_cell({**record, arm: profile}, metadata)

    def test_removed_offered_face_refused_even_with_floor_declared(self):
        record, metadata = cell_contract("M-SEAM-Q1OPT")
        record["offered_schedule"] = [b for b in record["offered_schedule"] if b["stratum"] != "router"]
        with self.assertRaisesRegex(contract.ContractError, "^missing_aa_floor_stratum$"):
            seal_cell(record, metadata)


if __name__ == "__main__":
    unittest.main()
