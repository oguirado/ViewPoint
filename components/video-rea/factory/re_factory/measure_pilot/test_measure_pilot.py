"""MCAP preregistration oracles and nightly policy contrasts."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from engine.trials import pairs

from ..kernel import canonical_s, load_json, validate_envelope
from ..measure_contract import contract
from ..measure_contract.seals import read_seal
from . import SEALED, seal_cell, verify_sealed
from . import __main__ as cli
from .cells import FACTORY, MCAP_REA_REVISION, cell_contract
from .revision import revision_file_sha256


def assert_input_drift_refused(test, verify, paths, error_for):
    read_bytes = Path.read_bytes
    for target in sorted(paths):
        def read_with_one_byte_changed(path):
            data = read_bytes(path)
            if path == target:
                return bytes([data[0] ^ 1]) + data[1:]
            return data

        with test.subTest(path=target), patch.object(Path, "read_bytes", read_with_one_byte_changed):
            with test.assertRaises(contract.ContractError) as refusal:
                verify()
            test.assertEqual(str(refusal.exception), error_for(target))


def assert_live_cli_refused(test, module):
    out, err = StringIO(), StringIO()
    with (redirect_stdout(out), redirect_stderr(err),
          patch.object(module, "batch") as batch,
          patch.object(module, "verify_sealed") as verify):
        with test.assertRaises(SystemExit) as refusal:
            module.main(["--mode", "live"])
    test.assertEqual(refusal.exception.code, 2)
    test.assertIn("LIVE_EXECUTION_PARKED", err.getvalue())
    test.assertEqual(out.getvalue(), "")
    batch.assert_not_called()
    verify.assert_not_called()


def assert_rejects_false_revision_pin(test, pilot, cell, group, field, name):
    with TemporaryDirectory(dir=pilot.SEALED.parent) as scratch:
        alternate = Path(scratch) / "sealed"
        shutil.copytree(pilot.SEALED, alternate)
        path = alternate / "receipt.json"
        receipt = load_json(path, profile="S")
        receipt["cells"][cell][group][field][name] = "0" * 64
        path.write_bytes(canonical_s(receipt))
        with test.assertRaisesRegex(contract.ContractError, "^revision_pin_mismatch:"):
            pilot.verify_sealed(alternate)


class PilotSeals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = load_json(SEALED / "receipt.json", profile="S")
        cls.refs = {ref["path"]: ref for ref in cls.receipt["receipts"]}

    def test_each_checked_in_contract_is_a_k2_pilot_with_real_medicion_seals(self):
        validate_envelope(self.receipt)
        expected = {"M-CAP-60FPS": ("capsule", "capture"),
                    "M-CAP-STOP": ("capsule", "playbox start/stop"),
                    "M-CAP-RJOURNAL": ("capsule", "rewind"),
                    "M-K-VALID": ("other", "plan.compile")}
        self.assertEqual(self.receipt["cells"].keys(), expected.keys())
        for cell, (path, stage) in expected.items():
            with self.subTest(cell=cell):
                meta = self.receipt["cells"][cell]
                contract_path = SEALED / f"{cell}.contract.json"
                record = contract.read_contract(contract_path)
                self.assertEqual((record["cell"], record["stage_id"]), (cell, stage))
                self.assertEqual(record["primary_endpoint"], "verified_outer_p95_ns")
                design = contract.render_design(record)
                self.assertIs(type(design), pairs.Design)
                self.assertEqual((design.cell, design.path, design.mode), (cell, path, "pilot"))
                self.assertEqual((design.reference_profile, design.candidate_profile), ("boundary", "boundary"))
                self.assertNotEqual(design.witness_id, design.collector_id)
                self.assertEqual((record["evidence_origin"], meta["origin"], meta["run_status"]),
                                 ("fixture", "fixture", "queued"))
                self.assertIs(meta["promotion"], False)

                raw = contract_path.read_bytes()
                ref = self.refs[contract_path.name]
                self.assertEqual((ref["profile"], ref["digest_method"]), ("S", "sha256_strict"))
                self.assertEqual(meta["measure_contract_ref"], ref["sha256"])
                self.assertEqual(ref["sha256"], sha256(raw).hexdigest())
                self.assertEqual(raw, contract.contract_bytes(record))

                registration, assignments = contract.register(record)
                for label, seal, schema in (("preregistration", registration, pairs.PREREGISTRATION),
                                            ("assignments", assignments, pairs.ASSIGNMENTS)):
                    name = f"{cell}.{label}.json"
                    ref = self.refs[name]
                    self.assertEqual((ref["profile"], ref["digest_method"], ref["schema"]),
                                     ("M", "sha256_file", schema))
                    self.assertEqual(read_seal(SEALED / name, ref["sha256"]).data, seal.data)
                prereg = registration.record(pairs.PREREGISTRATION)
                self.assertEqual(prereg["endpoints"]["confidence"], 0.95)
                self.assertEqual(pairs.Design(**prereg["design"]), design)
                self.assertNotIn("origin", prereg["design"])
                self.assertNotIn("evidence_origin", prereg["design"])
                assigned = assignments.record(pairs.ASSIGNMENTS)
                self.assertEqual(assigned["registration"], registration.digest)
                blocks = assigned["blocks"]
                self.assertGreaterEqual(len(blocks), 3)
                self.assertEqual(len({block["session_id"] for block in blocks}), len(blocks))
                self.assertEqual(sum(block["order"] == "AB" for block in blocks),
                                 sum(block["order"] == "BA" for block in blocks))
                for block in blocks:
                    self.assertEqual(block["stratum"], meta["aa_floor"]["stratum"])
                    self.assertEqual(
                        [job["offset_ns"] for job in block["attempts"] if job["arm"] == "A"],
                        [job["offset_ns"] for job in block["attempts"] if job["arm"] == "B"],
                    )

    def test_receipt_reproduces_with_pinned_workloads_and_unmeasured_a_a(self):
        self.assertEqual(verify_sealed(), self.receipt)
        for cell, meta in self.receipt["cells"].items():
            with self.subTest(cell=cell):
                self.assertEqual(meta["environment"]["core_class"], "A725")
                self.assertEqual(meta["environment"]["core_ranges"], [[0, 4], [10, 14]])
                workload = meta["workload"]
                if cell == "M-K-VALID":
                    self.assertEqual(workload["corpus"], "rf-k-validation-corpus")
                else:
                    self.assertEqual(workload["target"], "fixture-playbox")
                    self.assertTrue(workload["rung"])
                floor = meta["aa_floor"]
                self.assertEqual((floor["stratum"], floor["mode"]), (workload["stratum"], "aa"))
                self.assertEqual((floor["min_blocks"], floor["resamples"], floor["confidence_ppm"]),
                                 (10, 200, 950_000))
                self.assertIsNone(floor["interval"])
                self.assertEqual(floor["status"], "AUSENTE — no inventar")
                self.assertTrue(workload["fixture_file_sha256"])
                for rel, expected in workload["fixture_file_sha256"].items():
                    self.assertEqual(revision_file_sha256(FACTORY, MCAP_REA_REVISION, rel), expected)

    def test_sealed_medicion_input_refuses_single_byte_drift(self):
        assert_input_drift_refused(self, verify_sealed, {Path(pairs.__file__).resolve()},
                                   lambda path: f"file_pin_mismatch: {path}")

    def test_consumers_read_the_single_verified_mcap_identity(self):
        from .. import measure_pilot, trials
        from ..playbox import replay

        verified = verify_sealed(SEALED)
        self.assertEqual(verified, self.receipt)
        self.assertEqual(verified, verify_sealed())
        self.assertFalse(SEALED.with_name("sealed-reconciled").exists())
        receipt, _, _ = trials._reopen_pilot("MCAP", SEALED, measure_pilot.RECEIPT_SHA256)
        self.assertEqual(receipt, verified)
        self.assertEqual(replay._mcap_contract_refs(),
                         {cell: verified["cells"][cell]["measure_contract_ref"]
                          for cell in replay.MCAP_CELLS})

    def test_verified_fixture_rejects_a_pin_missing_from_its_revision(self):
        from .. import measure_pilot

        assert_rejects_false_revision_pin(
            self, measure_pilot, "M-K-VALID", "workload", "fixture_file_sha256", "gates/test_gates.py",
        )

    def test_batch_refuses_different_bytes_for_the_same_mcap_identity(self):
        from .. import measure_pilot

        def different_reason(cell):
            record, metadata = cell_contract(cell)
            if cell == "M-CAP-STOP":
                metadata["cited_baseline"]["metric"] = "other"
            return record, metadata

        with patch.object(measure_pilot, "cell_contract", different_reason):
            with self.assertRaisesRegex(contract.ContractError, "^seal_bytes_mismatch: receipt.json$"):
                measure_pilot.batch()

    def test_capsule_bounds_and_k_valid_correctness_guards_are_sealed(self):
        cells = self.receipt["cells"]
        capture = cells["M-CAP-60FPS"]["oracle"]
        frame = capture["acceptance"]
        self.assertEqual((capture["schema"], frame["width"], frame["height"], frame["pix_fmt"]),
                         ("re.frame_index/v1", 1920, 1080, "rgb24"))
        self.assertEqual((frame["min_delivered_fps"], frame["max_undeclared_gaps"],
                          frame["max_frame_bytes_on_disk"]), (60, 0, 0))
        stop = cells["M-CAP-STOP"]["oracle"]["acceptance"]
        self.assertEqual(stop["max_p95_ns"], 500_000_000)
        self.assertIs(stop["reap_witness_every_run"], True)
        rewind = cells["M-CAP-RJOURNAL"]["oracle"]
        self.assertEqual(rewind["restore_schema"], "re.checkpoint_restore/v1")
        self.assertIn("state_digest_observed", rewind["fields"])
        self.assertEqual(rewind["acceptance"]["max_p95_ns"], 2_000_000_000)
        self.assertEqual(rewind["acceptance"]["at_resimulated_ticks"], "K-1")
        self.assertIs(rewind["acceptance"]["all_state_digests_match"], True)
        self.assertEqual(cells["M-K-VALID"]["oracle"]["metric"], "identical gate verdicts")

    def test_stop_baseline_is_the_cited_managed_p50(self):
        cited = self.receipt["cells"]["M-CAP-STOP"]["cited_baseline"]
        self.assertEqual((cited["path"], cited["metric"], cited["value_ms"], cited["provenance"]),
                         ("managed", "managed_stop_p50_ms", 1_887, "[CITED]"))
        self.assertTrue(cited["source"].endswith("/REA_CAPSULE_DESIGN.md:273"))
        self.assertIsNone(cited["p95_ms"])
        self.assertEqual(cited["p95_status"], "AUSENTE — no inventar")


class NightlyPolicyContrasts(unittest.TestCase):
    def test_live_cli_refuses_before_sealing_or_verifying(self):
        assert_live_cli_refused(self, cli)

    def test_fixture_pilot_cannot_be_sealed_as_running(self):
        record, meta = cell_contract("M-K-VALID")
        with self.assertRaisesRegex(contract.ContractError, "^fixture_pilot_required$"):
            seal_cell(record, {**meta, "run_status": "running"})

    def test_promotion_is_refused(self):
        record, meta = cell_contract("M-CAP-STOP")
        data, _, _ = seal_cell(record, meta)
        self.assertEqual(data, contract.contract_bytes(record))
        with self.assertRaisesRegex(contract.ContractError, "promotion_forbidden"):
            seal_cell(record, {**meta, "promotion": True})
        with self.assertRaisesRegex(contract.ContractError, "promotion_forbidden"):
            seal_cell({**record, "promotion": True}, meta)

    def test_missing_a_a_floor_stratum_is_refused(self):
        record, meta = cell_contract("M-CAP-RJOURNAL")
        seal_cell(record, meta)
        del meta["aa_floor"]["stratum"]
        with self.assertRaisesRegex(contract.ContractError, "missing_aa_floor_stratum"):
            seal_cell(record, meta)

    def test_contract_and_a_a_strata_cannot_diverge(self):
        record, meta = cell_contract("M-K-VALID")
        record["strata"] = ["different-corpus"]
        for block in record["offered_schedule"]:
            block["stratum"] = "different-corpus"
        contract.register(record)
        with self.assertRaisesRegex(contract.ContractError, "missing_aa_floor_stratum"):
            seal_cell(record, meta)

    def test_higher_capture_profiles_without_proof_are_refused(self):
        record, meta = cell_contract("M-CAP-60FPS")
        seal_cell(record, meta)
        for profile in ("sampled", "diagnostic"):
            for arm in ("reference_profile", "candidate_profile"):
                with self.subTest(profile=profile, arm=arm):
                    mutated = {**record, arm: profile, "candidate_id": record["baseline_id"]}
                    contract.register(mutated)
                    with self.assertRaisesRegex(contract.ContractError, "capture_overhead_proof_required"):
                        seal_cell(mutated, meta)


if __name__ == "__main__":
    unittest.main()
