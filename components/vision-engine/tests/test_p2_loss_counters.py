"""Cross-check opt-in describe counters against fixtures and the pinned base."""

from collections import Counter
from contextlib import redirect_stdout
import errno
from hashlib import sha256
import importlib
import inspect
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

from eval.p2_loss.acquire import acquire, cli_args, request_for, verify_fixture
from eval.p2_loss.verify import check_artifacts, crop_inventory
from eval.p2_loss.fixtures import fake_tesseract, make_roster
from vadapt import _p2_loss, cu_describe, cu_marks, cu_ocr, vserve
from visioncore import canon, params
from visioncore.decode import encode_png, png

acquisition = importlib.import_module('eval.p2_loss.acquire')

_ROOT = Path(__file__).resolve().parents[1]
_RAM = Path("/dev/shm/vqa-cu")
_BASE = "c3ed7108e8c3bca7ee6537b0d44e5ed65a125518"
_CROP_FIXTURES = ("unchanged_diff", "dense_regions", "sparse_regions", "exact_regions",
                  "exact_crops", "combined")
_ENTRY = """
import os
import runpy
import sys
import time
import vadapt
module, overlay = sys.argv[1:3]
if overlay:
    vadapt.__path__.insert(0, overlay)
sys.argv = [module] + sys.argv[3:]
time.perf_counter_ns = lambda: 0
time.clock_gettime_ns = lambda _: 0
readlink = os.readlink
def fixed_readlink(path, **kwargs):
    if path == "/proc/thread-self":
        return "123/task/123"
    return readlink(path, **kwargs)
os.readlink = fixed_readlink
runpy.run_module(module, run_name="__main__")
"""


def _rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def _install_crop_fault(fault, route_dir, external_dir=""):
    import os
    from pathlib import Path
    import re
    import shutil
    import stat
    import time

    started_ns = time.time_ns()
    from vadapt import cu_marks

    write_crops = cu_marks.write_crops
    write_marks = cu_marks.write_marks
    canonical = re.compile(r"crop_(?:0|[1-9][0-9]*)\.png")
    contract_faults = {
        "canonical_glob",
        "nonempty_canonical_glob",
        "mid_count_cap_sweep",
        "full_cap_above_sweep",
        "recreate_contract_foreign",
    }
    stashed = {}
    seq = 0

    def recreate_file(target):
        info = target.stat()
        payload = target.read_bytes()
        target.unlink()
        target.write_bytes(payload)
        os.chmod(target, stat.S_IMODE(info.st_mode))
        os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))

    def faulty(directory, current, crops):
        nonlocal seq
        directory = Path(directory)
        is_contract = "-crop-contract" in directory.name
        base_route = directory.name.split("-crop-contract", 1)[0]
        if (route_dir and base_route != route_dir) or (is_contract and fault not in contract_faults):
            return write_crops(directory, current, crops)
        if fault == "rmtree":
            shutil.rmtree(directory)
            directory.mkdir()
        if fault in ("ttl", "process_start", "coarse_mtime") and not crops:
            cutoff = {"ttl": time.time_ns() - 10**9, "process_start": started_ns,
                      "coarse_mtime": (time.time_ns() // 10**9) * 10**9}[fault]
            for path in directory.iterdir():
                if not path.name.endswith("-marks.png") and path.stat().st_mtime_ns < cutoff:
                    if path.is_dir():
                        shutil.rmtree(path)
                    else:
                        path.unlink()
        if fault == "prior_file" and len(crops) == 8:
            (directory / "notes-unchanged_diff.txt").unlink(missing_ok=True)
        if fault == "prior_marks" and len(crops) == 8:
            (directory / "empty_marks-marks.png").write_bytes(b"rewritten")
        paths = write_crops(directory, current, crops)
        if fault == "recreate_foreign" and not is_contract:
            for item in sorted(directory.rglob("*")):
                if (item.is_file() and str(item) not in paths
                        and not canonical.fullmatch(item.name)
                        and not item.name.endswith("-marks.png")):
                    recreate_file(item)
            return paths
        if fault == "recreate_contract_foreign" and is_contract:
            for item in sorted(directory.rglob("*")):
                if item.is_file() and str(item) not in paths:
                    recreate_file(item)
            return paths
        if fault == "rename_onto_foreign_and_restore" and not is_contract:
            stale_canonicals = [
                path for path in sorted(directory.glob("crop_*.png"))
                if str(path) not in paths and canonical.fullmatch(path.name)
            ]
            victim = directory / "notes-unchanged_diff.txt"
            if stale_canonicals and victim.is_file():
                info = victim.stat()
                payload = victim.read_bytes()
                for path in stale_canonicals:
                    os.replace(path, victim)
                victim.write_bytes(payload)
                os.chmod(victim, stat.S_IMODE(info.st_mode))
                os.utime(victim, ns=(info.st_atime_ns, info.st_mtime_ns))
            return paths
        if fault == "dotfile_temp":
            (directory / ".crop-manifest.json").write_text("{}", encoding="utf-8")
        if fault == "mid_count_cap_sweep" and 0 < len(crops) < 8:
            for index in range(len(crops), 8):
                (directory / f"crop_{index}.png").unlink(missing_ok=True)
        for path in list(directory.glob("crop_*.png")):
            if str(path) in paths:
                continue
            digit = path.match("crop_[0-9]*.png")
            is_canonical = bool(canonical.fullmatch(path.name))
            if (fault == "glob" or (fault == "digit_glob" and digit)
                    or (fault == "numeric_regex" and re.fullmatch(r"crop_\d+\.png", path.name))
                    or (fault == "canonical_glob" and is_canonical)
                    or (fault == "nonempty_canonical_glob" and crops and is_canonical)
                    or (fault == "full_cap_above_sweep" and is_canonical
                        and (len(crops) == 8 or not is_contract))
                    or (fault == "dotfile_temp" and is_canonical)):
                path.unlink()
            elif fault == "backup" and digit:
                path.rename(path.with_suffix(".png.bak"))
            elif fault == "dot_backup" and is_canonical:
                path.rename(directory / f".{path.name}.bak")
            elif fault == "renamed_backup" and is_canonical:
                path.rename(directory / f"backup_{path.name}.bak")
            elif fault == "hidden_subdir" and is_canonical:
                hidden = directory / ".stale"
                hidden.mkdir(exist_ok=True)
                path.rename(hidden / path.name)
            elif fault == "nested_foreign_litter" and is_canonical:
                path.rename(directory / "foreign-unchanged_diff" / f".{path.name}")
            elif fault == "truncate_zero" and is_canonical:
                path.write_bytes(b"")
            elif fault == "overwrite_black" and not is_canonical:
                path.write_bytes(cu_marks._encode_png(1, 1, bytes(3)))
            elif fault == "park_block_dir" and is_canonical:
                seq += 1
                park = directory.parent / "trash"
                park.mkdir(exist_ok=True)
                os.replace(path, park / f"{directory.name}-{seq}-{path.name}")
            elif fault == "park_external" and is_canonical:
                seq += 1
                os.replace(path, Path(external_dir) / f"{directory.name}-{seq}-{path.name}")
            elif fault == "hard_link" and is_canonical:
                seq += 1
                os.link(path, Path(external_dir) / f"{directory.name}-{seq}-{path.name}")
                path.unlink()
            elif fault == "copy_park_block_dir" and is_canonical:
                seq += 1
                park = directory.parent / "trash"
                park.mkdir(exist_ok=True)
                (park / f"{directory.name}-{seq}-{path.name}").write_bytes(path.read_bytes())
                path.unlink()
            elif fault == "copy_park_run_root" and is_canonical:
                seq += 1
                park = directory.parent.parent / "trash"
                park.mkdir(exist_ok=True)
                (park / f"{directory.name}-{seq}-{path.name}").write_bytes(path.read_bytes())
                path.unlink()
            elif fault in ("hide_and_restore_post_diff", "hide_and_restore_cross_route") and is_canonical:
                if base_route == "vserve-raw":
                    stashed.setdefault(directory, {})[path.name] = path.read_bytes()
                    path.unlink()
        return paths

    def faulty_marks(marks_path, current, marks):
        write_marks(marks_path, current, marks)
        target = Path(marks_path)
        if fault == "hide_and_restore_post_diff" and target.name == "ocr_joined-marks.png":
            for name, payload in stashed.pop(target.parent, {}).items():
                (target.parent / name).write_bytes(payload)
        elif (fault == "hide_and_restore_cross_route"
              and target.name == "ocr_joined-marks.png"
              and target.parent.name == "vserve-leased_ring"):
            for saved_dir, items in list(stashed.items()):
                for name, payload in items.items():
                    (saved_dir / name).write_bytes(payload)
                stashed.pop(saved_dir)

    cu_marks.write_crops = faulty
    cu_marks.write_marks = faulty_marks


class LossCounters(unittest.TestCase):
    def setUp(self):
        _RAM.mkdir(exist_ok=True)
        directory = tempfile.TemporaryDirectory(prefix="test-p2-", dir=_RAM)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_wire_bytes_off_and_on_match_pinned_base(self):
        overlay = self.root / "base"
        overlay.mkdir()
        for module in ("cu_describe", "cu_marks", "cu_ocr", "vserve"):
            spec = f"{_BASE}:vadapt/{module}.py"
            (overlay / f"{module}.py").write_bytes(
                subprocess.check_output(["git", "show", spec], cwd=_ROOT))
        fake_tesseract(self.root)
        roster = {fixture.name: fixture for fixture in make_roster(self.root, 1201, 0)}
        requests = [request_for(roster[name], self.root, i)
                    for i, name in enumerate(("dense_regions", "ocr_over_utf8", "exact_marks"), 1)]
        png = self.root / "ocr.png"
        rgb = np.frombuffer(roster["ocr_over_utf8"].frame.read_bytes(), dtype=np.uint8).reshape(512, 512, 3)
        png.write_bytes(encode_png(rgb))
        png_request = dict(requests[1], request_id=4, frame=str(png))
        del png_request["frame_raw"]
        requests.append(png_request)

        def run(mode, arm):
            module = "vadapt.cu_describe" if arm == "cli" else "vadapt.vserve"
            command = [sys.executable, "-B", "-c", _ENTRY, module,
                       str(overlay) if mode == "base" else ""]
            stage = self.root / f"{mode}-{arm}.stage.jsonl"
            sidecar = self.root / f"{mode}-{arm}.loss.jsonl"
            env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.defpath,
                       VE_DIFF_STAGE_PATH=str(stage), VE_DIFF_STAGE_JOIN_ID="test-p2-fixed",
                       VE_P2_LOSS_PATH=str(sidecar) if mode == "on" else "")
            if arm == "cli":
                output = b"".join(subprocess.check_output(
                    command + cli_args(request), cwd=_ROOT,
                    env=dict(env, TESSDATA_PREFIX=request.get("tessdata_dir", "")),
                    timeout=30) for request in requests)
            else:
                controls = [dict(request_id=5, op="status")]
                wire = "".join(json.dumps(request) + "\n" for request in requests + controls).encode()
                output = subprocess.check_output(command, input=wire, cwd=_ROOT, env=env, timeout=30)
            if mode == "on":
                describes = [row for row in _rows(sidecar) if row["kind"] == "describe"]
                self.assertEqual(len(describes), len(requests))
            else:
                self.assertFalse(sidecar.exists())
            return output, stage.read_bytes()

        for arm in ("cli", "vserve"):
            base = run("base", arm)
            for mode in ("off", "on"):
                with self.subTest(arm=arm, mode=mode):
                    self.assertEqual(run(mode, arm), base)

    def test_acquisition_checks_all_fixtures_across_transports(self):
        rows = acquire(seed=1201, blocks=1, arm="never-B")
        for route in ("cli/raw", "vserve/raw", "vserve/png", "vserve/leased_ring"):
            results = {row["stratum"].removeprefix(route + "/"): (row["numerator"], row["denominator"])
                       for row in rows if row["stratum"].startswith(route + "/")}
            with self.subTest(route=route):
                self.assertEqual(results["empty_marks.marks"], (0, 0))
                self.assertNotIn("empty_marks.changed_regions", results)
                self.assertNotIn("dense_marks.diff_stage_sink", results)
                self.assertEqual(results["unchanged_diff.changed_regions"], (0, 0))
                self.assertEqual(results["dense_marks.marks"], (40, 64))
                self.assertEqual(results["sparse_marks.marks"], (0, 7))
                self.assertEqual(results["exact_marks.marks"], (0, 24))
                self.assertEqual(results["exact_marks.capped_describe"], (0, 1))
                self.assertEqual(results["dense_regions.changed_regions"], (9, 25))
                self.assertEqual(results["dense_regions.crops"], (8, 16))
                self.assertEqual(results["dense_regions.diff_stage_sink"], (0, 1))
                self.assertEqual(results["sparse_regions.stale_crop_files"], (6, 8))
                self.assertEqual(results["exact_regions.changed_regions"], (0, 16))
                self.assertEqual(results["exact_crops.crops"], (0, 8))
                self.assertEqual(results["combined.marks"], (0, 1))
                self.assertEqual(results["combined.changed_regions"], (0, 1))
                self.assertEqual(results["ocr_exact.ocr_tsv_rows"], (0, 4096))
                self.assertEqual(results["ocr_exact.ocr_tsv_words"], (0, 1))
                self.assertEqual(results["ocr_over_utf8.ocr_tsv_rows"], (3, 4099))
                self.assertEqual(results["ocr_over_utf8.ocr_tsv_words"], (3, 4))
                self.assertEqual(results["ocr_over_utf8.ocr_token_bytes"], (2, 65))
                self.assertEqual(results["ocr_over_utf8.ocr_mark_bytes"], (2, 65))
                self.assertEqual(results["ocr_over_utf8.ocr_fallback_lines"], (3, 11))
                self.assertEqual(results["ocr_joined.ocr_token_bytes"], (0, 64))
                self.assertEqual(results["ocr_joined.ocr_mark_bytes"], (1, 65))
                self.assertEqual({name: loss for name, loss in results.items()
                                  if name.endswith(".foreign_files_removed")},
                                 {f"{name}.foreign_files_removed": (0, 5) for name in _CROP_FIXTURES})
        data = {row["stratum"]: row for row in rows}
        for failure in ("enospc", "read_only"):
            row = data[f"sink_probe/{failure}.diff_stage_sink"]
            self.assertEqual((row["numerator"], row["denominator"]), (10_000, 10_000))
        for row in rows:
            self.assertIs(type(row["block_id"]), int)
            self.assertEqual((row["block_id"], row["arm"]), (0, "never-B"))
            producer = "lv-ve-cli" if row["stratum"].startswith("cli/") else "lv-ve-vserve"
            self.assertEqual(row["producer_id"], producer)
            self.assertRegex(row["fixture_sha256"], r"^[0-9a-f]{64}$")
        blank = make_roster(self.root, 1201, 0)[0]
        self.assertNotEqual(blank.digest(1201, 0), blank.digest(1202, 0))

    def _acquire_with_crop_fault(self, fault, route_dir="", external_dir=""):
        command = acquisition._command
        setup = (
            "import sys\nsys.path.insert(0, sys.argv[1])\n"
            + inspect.getsource(_install_crop_fault)
            + f"\n_install_crop_fault({fault!r}, {route_dir!r}, {external_dir!r})\n"
        )

        def inject(module, *args):
            argv = command(module, *args)
            if module in ("vadapt.cu_describe", "vadapt.vserve"):
                argv[argv.index("-c") + 1] = setup + acquisition._ENTRY
            return argv

        with mock.patch.object(acquisition, "_command", side_effect=inject):
            return acquire(seed=1201, blocks=1, arm="B")

    def test_foreign_file_strata_detect_product_age_cleanup(self):
        for fault in ("ttl", "process_start", "coarse_mtime"):
            with self.subTest(fault=fault):
                rows = self._acquire_with_crop_fault(fault, "vserve-raw")
                unchanged = next(row for row in rows
                                 if row["stratum"] == "vserve/raw/unchanged_diff.foreign_files_removed")
                self.assertEqual((unchanged["numerator"], unchanged["denominator"]), (5, 5))

    def test_foreign_file_strata_detect_product_pattern_cleanup_and_overwrite(self):
        for fault, lost in (("glob", 3), ("digit_glob", 2), ("numeric_regex", 1), ("overwrite_black", 3)):
            with self.subTest(fault=fault):
                rows = self._acquire_with_crop_fault(fault)
                measured = [row for row in rows if row["stratum"].endswith(".foreign_files_removed")]
                self.assertEqual(len(measured), 24)
                self.assertEqual({(row["numerator"], row["denominator"]) for row in measured}, {(lost, 5)})

    def test_foreign_file_strata_gate_damage_to_prior_artifacts(self):
        for fault, artifact in (("rmtree", "empty_marks-marks.png"),
                                ("prior_file", "notes-unchanged_diff.txt"),
                                ("prior_marks", "empty_marks-marks.png")):
            with self.subTest(fault=fault):
                with self.assertRaisesRegex(ValueError, "prior artifact.*" + artifact):
                    self._acquire_with_crop_fault(fault)

    def test_foreign_file_strata_gate_crop_backup_litter(self):
        with self.assertRaisesRegex(ValueError, r"unexpected crop artifact.*\.png\.bak"):
            self._acquire_with_crop_fault("backup")

    def test_foreign_file_strata_gate_unscoped_canonical_cleanup(self):
        with self.assertRaisesRegex(ValueError, r"crop contract.*crop_0\.png.*crop_99\.png"):
            self._acquire_with_crop_fault("canonical_glob", "vserve-leased_ring")

    def test_crop_litter_gates_dotfile_rename_hidden_subdir_and_truncate(self):
        cases = (
            ("dot_backup", r"unexpected crop artifacts.*\.crop_2\.png\.bak"),
            ("renamed_backup", r"unexpected crop artifacts.*backup_crop_2\.png\.bak"),
            ("hidden_subdir", r"unexpected crop artifacts.*\.stale"),
            ("nested_foreign_litter", r"unexpected crop artifacts.*foreign-unchanged_diff/\.crop_2\.png"),
            ("dotfile_temp", r"unexpected crop artifacts.*\.crop-manifest\.json"),
            ("truncate_zero", r"crop directory contains unexpected artifacts"),
        )
        for fault, pattern in cases:
            with self.subTest(fault=fault):
                with self.assertRaisesRegex(ValueError, pattern):
                    self._acquire_with_crop_fault(fault, "vserve-raw")

    def test_crop_contract_probes_populated_mid_and_full_cap_requests(self):
        cases = (
            ("nonempty_canonical_glob", r"crop contract.*crop_4\.png.*crop_99\.png"),
            ("mid_count_cap_sweep", r"crop contract.*crop_4\.png.*crop_7\.png"),
            ("full_cap_above_sweep", r"crop contract.*crop_8\.png.*crop_99\.png"),
        )
        for fault, pattern in cases:
            with self.subTest(fault=fault):
                with self.assertRaisesRegex(ValueError, pattern):
                    self._acquire_with_crop_fault(fault, "vserve-leased_ring")

    def test_stale_crop_deletion_gates_parking_and_hard_links(self):
        cases = (
            ("park_block_dir", r"stale crop crop_2\.png still linked", False),
            ("park_external", r"stale crop crop_2\.png still linked", True),
            ("hard_link", r"stale crop crop_2\.png still linked", True),
            ("copy_park_block_dir", r"unexpected block-directory entries.*trash", False),
            ("copy_park_run_root", r"unexpected run-root entries.*trash", False),
        )
        for fault, pattern, needs_external in cases:
            with self.subTest(fault=fault):
                external = ""
                if needs_external:
                    ext_dir = self.root / f"ext-{fault}"
                    ext_dir.mkdir()
                    external = str(ext_dir)
                with self.assertRaisesRegex(ValueError, pattern):
                    self._acquire_with_crop_fault(fault, "vserve-raw", external)

    def test_foreign_file_identity_catches_remove_and_recreate(self):
        with self.subTest(fault="recreate_foreign"):
            rows = self._acquire_with_crop_fault("recreate_foreign", "vserve-raw")
            measured = [
                row for row in rows
                if row["stratum"].startswith("vserve/raw/")
                and row["stratum"].endswith(".foreign_files_removed")
            ]
            self.assertEqual(len(measured), 6)
            self.assertEqual({(row["numerator"], row["denominator"]) for row in measured}, {(5, 5)})
        with self.subTest(fault="recreate_contract_foreign"):
            with self.assertRaisesRegex(ValueError, r"crop contract.*crop_8\.png.*notes\.txt"):
                self._acquire_with_crop_fault("recreate_contract_foreign", "vserve-leased_ring")
        with self.subTest(fault="rename_onto_foreign_and_restore"):
            with self.assertRaisesRegex(ValueError, r"prior artifact.*notes-unchanged_diff\.txt"):
                self._acquire_with_crop_fault("rename_onto_foreign_and_restore", "vserve-raw")

    def test_snapshot_and_sweep_gate_hide_and_restore(self):
        with self.subTest(fault="hide_and_restore_post_diff"):
            with self.assertRaisesRegex(ValueError, r"canonical crop set changed|unexpected route artifacts"):
                self._acquire_with_crop_fault("hide_and_restore_post_diff", "vserve-raw")
        with self.subTest(fault="hide_and_restore_cross_route"):
            with self.assertRaisesRegex(ValueError, r"vserve-raw: directory mutated before block sweep"):
                self._acquire_with_crop_fault("hide_and_restore_cross_route")
        with self.subTest(fault="intra_check_restore"):
            verification = importlib.import_module("eval.p2_loss.verify")
            fixtures = {f.name: f for f in make_roster(self.root, 1201, 0)}
            crop_dir = self.root / "intra-check-crops"
            crop_dir.mkdir()
            cu_describe.describe(
                frame_raw=fixtures["dense_regions"].raw(),
                prev_raw=fixtures["dense_regions"].raw(previous=True),
                crop_dir=crop_dir,
            )
            prior = crop_inventory(crop_dir)
            hidden_bytes = (crop_dir / "crop_2.png").read_bytes()
            result = cu_describe.describe(
                frame_raw=fixtures["sparse_regions"].raw(),
                prev_raw=fixtures["sparse_regions"].raw(previous=True),
                crop_dir=crop_dir,
            )
            for index in range(2, 8):
                (crop_dir / f"crop_{index}.png").unlink()
            decode_png = verification.png

            def restore_during_decode(data):
                restored = crop_dir / "crop_2.png"
                if not restored.exists():
                    restored.write_bytes(hidden_bytes)
                return decode_png(data)

            with mock.patch.object(verification, "png", side_effect=restore_during_decode):
                with self.assertRaisesRegex(ValueError, r"crop directory changed during verification"):
                    check_artifacts(fixtures["sparse_regions"], result, crop_dir, None, prior)

    def test_omitted_variant_uses_explicit_receipt_values(self):
        run_params = acquisition._run_params(mock.Mock(variant=None, blocks=10, seed=1201, arm="A"))
        self.assertEqual((run_params["variant"], run_params["variant_sha256"]), ("not_applicable",) * 2)

    def test_synthetic_identity_uses_a_stable_relative_path(self):
        identities = {}
        acquire(seed=1201, blocks=1, identities=identities)
        self.assertEqual(identities["synthetic"]["ocr_binary_path"], "tesseract")

    def test_foreign_file_strata_detect_rewritten_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            planted = acquisition._plant_foreign_files(root, "combined", 0, 10**9)
            nested = root / "foreign-combined" / "notes.txt"
            info = os.lstat(nested)
            self.assertEqual(planted[nested].sha256, sha256(nested.read_bytes()).hexdigest())
            self.assertEqual(
                planted[nested].stat_key(),
                (info.st_dev, info.st_ino, info.st_mode, info.st_mtime_ns),
            )
            payload = nested.read_bytes()
            nested.unlink()
            nested.write_bytes(payload)
            os.chmod(nested, info.st_mode & 0o777)
            os.utime(nested, ns=(info.st_atime_ns, info.st_mtime_ns))
            self.assertEqual(acquisition._changed_files(planted), {nested})
            other = root / "notes-combined.txt"
            other.write_bytes(b"rewritten")
            self.assertEqual(acquisition._changed_files(planted), {nested, other})

        fixtures = {f.name: f for f in make_roster(self.root, 1201, 0)}
        exact = fixtures["exact_crops"]
        adjacent = type(exact)(
            exact.name,
            exact.frame,
            previous=exact.previous,
            regions=((16, 16, 8, 8), (32, 16, 8, 8), (160, 16, 8, 8), (240, 16, 8, 8)),
            measure_marks=False,
        )
        with self.assertRaisesRegex(ValueError, "non-adjacent 16-px tile"):
            acquisition._mid_crop_fixture(self.root, adjacent)

    def test_foreign_png_is_distinct_from_product_encoding(self):
        planted = acquisition._plant_foreign_files(self.root, "unchanged_diff", 0, 10**9)
        for path in planted:
            if path.suffix != ".png":
                continue
            data = path.read_bytes()
            image = png(data)
            self.assertEqual(image.shape, (2, 2, 3))
            self.assertTrue(image.any())
            self.assertNotEqual(data, cu_marks._encode_png(2, 2, image.tobytes()))
            self.assertNotEqual(data, encode_png(image))

    def test_receipt_binds_full_params_and_both_identity_rosters(self):
        with tempfile.TemporaryDirectory() as directory:
            output, receipt = (Path(directory) / name for name in ("blocks", "receipt"))
            identity = dict(schema="vqa.measurer-identity/v1", ve_commit="commit",
                            ve_worktree_state="clean", params_sha256=params.params_sha256())
            args = ["--arm", "A", "--seed", "1201", "--output", str(output), "--receipt", str(receipt)]

            def measured(seed, blocks, arm, *, identities, contract_probe=None):
                self.assertEqual((seed, blocks), (1201, 10))
                self.assertIn(arm, {"A", "B"})
                identities["synthetic"] = dict(identity, ocr_binary_sha256="synthetic")
                if contract_probe is not None:
                    contract_probe.update(
                        mode="hard_gate_no_rows",
                        rule_2b_asymmetry=acquisition._RULE_2B_ASYMMETRY,
                        counts=[0, 4, 8],
                        routes=list(acquisition._ROUTES),
                        blocks_verified=blocks,
                        probes_verified=blocks * 4 * 3,
                        steps_verified=blocks * 4 * 5,
                        caller_files_sha256={
                            name: sha256(content).hexdigest()
                            for name, content in acquisition._FOREIGN_CROP_FILES.items()
                        },
                        caller_files_damaged=0,
                        emits_rows=False,
                        violation_code="E_GATE",
                        violation_rc=5,
                    )
                return [dict(stratum="vserve/raw/dense_marks.marks", block_id=block, denominator=1)
                        for block in range(blocks)]

            with (mock.patch.object(acquisition, "_commit", return_value="commit"),
                  mock.patch.object(acquisition, "collect_identity", return_value=dict(identity, ocr_binary_sha256="host")),
                  mock.patch.object(acquisition, "acquire", side_effect=measured),
                  redirect_stdout(io.StringIO()) as stdout):
                self.assertEqual(acquisition.main(args), 0)
            report = json.loads(receipt.read_bytes())
            self.assertEqual(stdout.getvalue(), canon.dumps(report))
            self.assertEqual((report["commit"], report["arm"], report["seed"]), ("commit", "A", 1201))
            self.assertEqual(report["output_sha256"], sha256(output.read_bytes()).hexdigest())
            self.assertEqual(set(report["params"]), {"blocks", "cpus", "routes", "width", "height",
                "replays", "bytecode", "seed", "arm", "variant", "variant_sha256", "foreign_files",
                "foreign_file_age_seconds", "foreign_crop_contract", "foreign_crop_contract_counts",
                "foreign_crop_contract_mode", "visioncore_params_sha256"})
            foreign_files = report["params"]["foreign_files"]
            self.assertEqual(set(foreign_files), {
                "notes-{fixture}.txt", "crop_foreign_{fixture}_0.png", "crop_0_{fixture}.png",
                "crop_0{slot}.png", "foreign-{fixture}/notes.txt"})
            caller_files = report["params"]["foreign_crop_contract"]
            self.assertEqual(set(caller_files), {
                "crop_0.png", "crop_4.png", "crop_7.png", "crop_8.png", "crop_99.png",
                "crop_00.png", "notes.txt", "foreign/notes.txt"})
            self.assertEqual(report["params"]["foreign_crop_contract_counts"], [0, 4, 8])
            self.assertEqual(report["params"]["foreign_crop_contract_mode"], "hard_gate_no_rows")
            self.assertEqual(report["params"]["foreign_file_age_seconds"], 3600)
            for digest in (foreign_files | caller_files).values():
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
            probe_report = report["foreign_crop_contract_probe"]
            self.assertEqual(probe_report["mode"], "hard_gate_no_rows")
            self.assertEqual(probe_report["counts"], [0, 4, 8])
            self.assertEqual(probe_report["blocks_verified"], 10)
            self.assertEqual(probe_report["probes_verified"], 120)
            self.assertEqual(probe_report["steps_verified"], 200)
            self.assertEqual(probe_report["caller_files_sha256"], caller_files)
            self.assertEqual(probe_report["caller_files_damaged"], 0)
            self.assertIs(probe_report["emits_rows"], False)
            self.assertEqual((probe_report["violation_code"], probe_report["violation_rc"]), ("E_GATE", 5))
            self.assertEqual(report["params_sha256"], canon.sha256_obj(report["params"]))
            self.assertEqual(report["visioncore_params_sha256"], params.params_sha256())
            self.assertEqual(report["params"]["visioncore_params_sha256"], params.params_sha256())
            self.assertEqual(report["semantic_parity"], "not_applicable")
            self.assertEqual(report["null_reasons"], {})
            self.assertEqual(report["positive_denominator_blocks"], {"vserve/raw/dense_marks.marks": 10})
            for name in ("host", "synthetic"):
                self.assertEqual(report["measurer_identity"][name],
                                 dict(identity, ocr_binary_sha256=name))

            args[1] = "B"
            args.extend(["--variant", "vadapt/vserve.py"])
            with (mock.patch.object(acquisition, "_commit", return_value="commit"),
                  mock.patch.object(acquisition, "collect_identity", return_value=dict(identity, ocr_binary_sha256="host")),
                  mock.patch.object(acquisition, "acquire", side_effect=measured),
                  redirect_stdout(io.StringIO())):
                self.assertEqual(acquisition.main(args), 0)
            report = json.loads(receipt.read_bytes())
            source = subprocess.check_output(["git", "show", "HEAD:vadapt/vserve.py"], cwd=_ROOT)
            self.assertEqual((report["arm"], report["semantic_parity"]), ("B", "not_checked"))
            self.assertEqual(report["params"]["variant"], "vadapt/vserve.py")
            self.assertEqual(report["params"]["variant_sha256"], sha256(source).hexdigest())
            self.assertEqual(report["params_sha256"], canon.sha256_obj(report["params"]))
            self.assertEqual(report["null_reasons"], {})

    def test_dirty_preflight_checks_untracked_and_returns_canonical_gate_error(self):
        def git(*args):
            if args[0] == "status":
                return b"?? sitecustomize.py\n" if "--untracked-files=all" in args else b""
            return b"commit\n"

        with (mock.patch.object(acquisition, "_git", side_effect=git),
              mock.patch.object(acquisition, "acquire") as run,
              redirect_stdout(io.StringIO()) as stdout):
            self.assertEqual(acquisition.main(["--seed", "1201", "--arm", "B",
                "--output", "/tmp/p2-unused-output", "--receipt", "/tmp/p2-unused-receipt"]), 5)
            run.assert_not_called()
        report = canon.loads(stdout.getvalue())
        self.assertEqual(report["code"], "E_GATE")
        self.assertEqual(report["rc"], 5)
        self.assertIn("untracked", report["detail"])
        self.assertEqual(stdout.getvalue(), canon.dumps(report))
        env = acquisition._environment(self.root, "cli")
        self.assertEqual(env["PYTHONSAFEPATH"], "1")
        self.assertEqual(env["PYTHONNOUSERSITE"], "1")
        self.assertNotIn("PYTHONPATH", env)
        self.assertIn("-I", acquisition._command("vadapt.cu_describe"))

    def test_primary_coverage_rejects_all_zero_and_keeps_real_controls(self):
        def lines(stratum):
            return [dict(stratum=stratum, block_id=block, denominator=0) for block in range(10)]

        with self.assertRaisesRegex(ValueError, "insufficient positive-denominator"):
            acquisition._coverage(lines("cli/raw/dense_regions.crops"), 10)
        stratum = "cli/raw/empty_marks.marks"
        self.assertEqual(acquisition._coverage(lines(stratum), 10), ({stratum: 0}, [stratum]))

    def test_arm_b_accepts_raised_mark_cap_and_cleaned_crops(self):
        fixtures = {f.name: f for f in make_roster(self.root, 1201, 0)}
        sidecar = self.root / "loss.jsonl"
        mark_path = self.root / "marks.png"

        def uncapped(_rgb, **_kwargs):
            result = [dict(id=i, x=x-1, y=y-1, w=w+2, h=h+2)
                      for i, (x, y, w, h) in enumerate(fixtures["dense_marks"].marks, 1)]
            _p2_loss.count("marks", len(result), len(result))
            return result

        manifest = {}

        def cleaned(directory, current, crops):
            paths = cu_marks.write_crops(directory, current, crops)
            for path in manifest.get(directory, set()) - set(paths):
                Path(path).unlink()
            manifest[directory] = set(paths)
            return paths

        with mock.patch.object(_p2_loss, "sidecar_path", str(sidecar)):
            fixture = fixtures["dense_marks"]
            with mock.patch.object(cu_describe, "candidates", side_effect=uncapped):
                result = cu_describe.describe(frame_raw=fixture.raw(), marks_out=mark_path)
            check_artifacts(fixture, result, self.root, mark_path, {})
            self.assertEqual(verify_fixture(fixture, result, _rows(sidecar)[-1], "cli/raw")["marks"], (0, 64))

            verification = importlib.import_module("eval.p2_loss.verify")
            crop_dir = self.root / "crops"
            crop_dir.mkdir()
            foreign = {}
            for slot, (name, loss) in enumerate((("dense_regions", (0, 8)), ("sparse_regions", (0, 2)))):
                fixture = fixtures[name]
                with verification.open_prior_crops(crop_dir) as (prior, prior_fds):
                    planted = acquisition._plant_foreign_files(crop_dir, name, slot, 10**9 + slot)
                    foreign.update(planted)
                    with mock.patch.object(cu_describe, "write_crops", side_effect=cleaned):
                        result = cu_describe.describe(frame_raw=fixture.raw(),
                                                       prev_raw=fixture.raw(previous=True), crop_dir=crop_dir)
                    artifacts = check_artifacts(
                        fixture, result, crop_dir, None, prior,
                        foreign_names={path.relative_to(crop_dir).as_posix() for path in foreign},
                        prior_fds=prior_fds,
                    )
                observed = verify_fixture(fixture, result, _rows(sidecar)[-1], "cli/raw", artifacts)
                self.assertEqual(observed["stale_crop_files"], loss)
                self.assertEqual((len(acquisition._changed_files(planted)), len(planted)), (0, 5))
                self.assertFalse(acquisition._changed_files(foreign))

            mid_crops = acquisition._mid_crop_fixture(self.root, fixtures["exact_crops"])
            for count, steps in ((0, (fixtures["unchanged_diff"],)),
                                 (4, (mid_crops, fixtures["unchanged_diff"])),
                                 (8, (fixtures["exact_crops"], mid_crops))):
                probe = self.root / f"crop-contract-{count}"
                probe.mkdir()
                caller_files = acquisition._plant_files(probe, acquisition._FOREIGN_CROP_FILES, 10**9)
                non_canonical = ({path.relative_to(probe).as_posix() for path in caller_files}
                                 - crop_inventory(probe).keys())
                owned = set()
                for step in steps:
                    with verification.open_prior_crops(probe) as (prior, prior_fds):
                        with mock.patch.object(cu_describe, "write_crops", side_effect=cleaned):
                            result = cu_describe.describe(frame_raw=step.raw(),
                                                           prev_raw=step.raw(previous=True), crop_dir=probe)
                        owned.update(f"crop_{index}.png" for index in range(len(step.regions)))
                        protected = {path: stamp for path, stamp in caller_files.items()
                                     if path.relative_to(probe).as_posix() not in owned}
                        self.assertFalse(acquisition._changed_files(protected))
                        artifacts = check_artifacts(
                            step, result, probe, None, prior,
                            foreign_names=non_canonical, prior_fds=prior_fds,
                        )
                    verify_fixture(step, result, _rows(sidecar)[-1], "cli/raw", artifacts)

    def test_planted_mark_loss_is_detected_before_and_after_the_cap(self):
        roster = {fixture.name: fixture for fixture in make_roster(self.root, 1201, 0)}
        sidecar = self.root / "loss.jsonl"
        with mock.patch.object(_p2_loss, "sidecar_path", str(sidecar)):
            fixture = roster["exact_marks"]
            with mock.patch.object(cu_describe, "candidates",
                                   side_effect=lambda *a, **k: cu_marks.candidates(*a, **k)[:-1]):
                result = cu_describe.describe(frame_raw=fixture.raw(), marks_out=self.root / "marks.png")
            record = _rows(sidecar)[-1]
            self.assertEqual(record["counts"]["marks"], dict(eligible=24, emitted=24, dropped=0))
            with self.assertRaisesRegex(ValueError, "expected 24 emitted boxes or words, got 23"):
                verify_fixture(fixture, result, record, "cli")

            fixture = roster["dense_marks"]
            islands = cu_marks._islands
            x, y, w, h = fixture.marks[-1]

            def drop_control(edge):
                return [(left, top, right, bottom) for left, top, right, bottom in islands(edge)
                        if right < x - 1 or left > x + w or bottom < y - 1 or top > y + h]

            with mock.patch.object(cu_marks, "_islands", side_effect=drop_control):
                result = cu_describe.describe(frame_raw=fixture.raw(), marks_out=self.root / "marks.png")
            record = _rows(sidecar)[-1]
            self.assertEqual(len(result["marks"]), 24)
            self.assertEqual(record["counts"]["marks"], dict(eligible=63, emitted=24, dropped=39))
            with self.assertRaisesRegex(ValueError, "sidecar counts disagree"):
                verify_fixture(fixture, result, record, "cli")

    def test_tsv_boundary_word_loss_is_detected(self):
        fixture = next(f for f in make_roster(self.root, 1201, 0) if f.name == "ocr_over_utf8")
        tessdata = self.root / fixture.name
        fake_tesseract(self.root)
        sidecar = self.root / "loss.jsonl"
        original_parse = cu_ocr.parse_tsv

        def planted(tsv, *args, **kwargs):
            lines = tsv.splitlines(keepends=True)
            inert_row = lines[2]
            for index in range(4, 4098):  # Replace nonblank data rows 3..4096.
                lines[index] = inert_row
            return original_parse("".join(lines), *args, **kwargs)

        with (mock.patch.object(_p2_loss, "sidecar_path", str(sidecar)),
              mock.patch.dict(os.environ, PATH=str(self.root) + os.pathsep + os.defpath)):
            opt = dict(frame_raw=fixture.raw(), marks_out=self.root / "marks.png",
                       ocr_marks=True, tessdata_dir=tessdata)
            clean = cu_describe.describe(**opt)
            self.assertEqual(verify_fixture(fixture, clean, _rows(sidecar)[-1], "cli/raw")["ocr_tsv_words"], (3, 4))
            with mock.patch.object(cu_ocr, "parse_tsv", side_effect=planted):
                broken = cu_describe.describe(**opt)
            record = _rows(sidecar)[-1]
            self.assertEqual(record["counts"]["ocr_tsv_rows"], dict(eligible=4099, emitted=4096, dropped=3))
            with self.assertRaisesRegex(ValueError, "ocr_tsv_words"):
                verify_fixture(fixture, broken, record, "cli/raw")

    def test_geometry_rejects_inner_island_even_when_center_and_counts_match(self):
        fixture = next(f for f in make_roster(self.root, 1201, 0) if f.name == "sparse_marks")
        x, y, w, h = fixture.marks[0]
        outer = (x - 1, y - 1, x + w, y + h)
        islands = cu_marks._islands

        def inner_only(edge):
            boxes = islands(edge)
            self.assertIn(outer, map(tuple, boxes))
            return [box for box in boxes if tuple(box) != outer]

        sidecar = self.root / "loss.jsonl"
        with (mock.patch.object(_p2_loss, "sidecar_path", str(sidecar)),
              mock.patch.object(cu_marks, "_islands", side_effect=inner_only)):
            result = cu_describe.describe(frame_raw=fixture.raw(), marks_out=self.root / "marks.png")
        record = _rows(sidecar)[-1]
        self.assertEqual(record["counts"]["marks"], dict(eligible=7, emitted=7, dropped=0))
        with self.assertRaisesRegex(ValueError, "exact fixture geometry"):
            verify_fixture(fixture, result, record, "cli/raw")

    def test_missing_painted_mark_and_truncated_crop_are_rejected(self):
        fixtures = {f.name: f for f in make_roster(self.root, 1201, 0)}
        fixture = fixtures["dense_marks"]
        marks = self.root / "marks.png"
        annotate = cu_marks.annotate
        with mock.patch.object(cu_marks, "annotate", side_effect=lambda rgb, marks: annotate(rgb, marks[:-1])):
            result = cu_describe.describe(frame_raw=fixture.raw(), marks_out=marks)
        self.assertEqual(len(result["marks"]), 24)
        with self.assertRaisesRegex(ValueError, "missing outline or badge"):
            check_artifacts(fixture, result, self.root, marks, {})

        fixture = fixtures["dense_regions"]
        crop_dir = self.root / "crops"
        crop_dir.mkdir()
        result = cu_describe.describe(frame_raw=fixture.raw(), prev_raw=fixture.raw(previous=True), crop_dir=crop_dir)
        Path(result["crop_pngs"][0]).write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "incomplete PNG"):
            check_artifacts(fixture, result, crop_dir, None, {})

    def test_unlinked_cwd_cannot_break_an_opted_in_describe(self):
        fixture = make_roster(self.root, 1201, 0)[0]
        deleted = self.root / "deleted"
        deleted.mkdir()
        code = """
import os, sys
from vadapt.cu_describe import describe
working, frame = sys.argv[1:]
os.chdir(working)
os.rmdir(working)
reply = describe(frame_raw=dict(path=frame, width=512, height=512))
assert reply["schema"] == "ve.cu_describe/v1"
"""
        subprocess.run([sys.executable, "-B", "-c", code, str(deleted), str(fixture.frame)],
                       cwd=_ROOT, check=True, timeout=30, env=dict(
                           os.environ, VE_P2_LOSS_PATH="relative.jsonl",
                           VE_DIFF_STAGE_PATH=str(self.root / "stage.jsonl")))

    def test_sidecar_cannot_append_to_marks_crops_or_stage(self):
        fixtures = {f.name: f for f in make_roster(self.root, 1201, 0)}
        marks_fixture = fixtures["dense_marks"]
        marks = self.root / "marks.png"
        output = lambda: cu_describe.describe(frame_raw=marks_fixture.raw(), marks_out=marks)
        output()
        expected = marks.read_bytes()
        with mock.patch.object(_p2_loss, "sidecar_path", str(marks)):
            output()
        self.assertEqual(marks.read_bytes(), expected)

        fixture = fixtures["exact_crops"]
        crop = self.root / "crop_0.png"
        kwargs = dict(frame_raw=fixture.raw(), prev_raw=fixture.raw(previous=True), crop_dir=str(self.root))
        cu_describe.describe(**kwargs)
        expected = crop.read_bytes()
        with mock.patch.object(_p2_loss, "sidecar_path", str(crop)):
            vserve.VServeEngine().handle(dict(request_id=1, **kwargs))
        self.assertEqual(crop.read_bytes(), expected)

        alias = self.root / "alias"
        stage = self.root / "stage.jsonl"
        stage.write_bytes(b"stage\n")
        alias.hardlink_to(stage)
        with (mock.patch.object(_p2_loss, "sidecar_path", str(alias)),
              mock.patch.dict(os.environ, VE_DIFF_STAGE_PATH=str(stage))):
            cu_describe.describe(frame_raw=marks_fixture.raw())
        self.assertEqual(stage.read_bytes(), b"stage\n")

    def test_mesh_does_not_contaminate_describe_counters(self):
        fixture = next(f for f in make_roster(self.root, 1201, 0) if f.name == "dense_marks")
        mesh = dict(panes={"left": (0, 0, 256, 512), "right": (256, 0, 256, 512)}, padding=0)
        sidecar = self.root / "loss.jsonl"
        with mock.patch.object(_p2_loss, "sidecar_path", str(sidecar)):
            result = cu_describe.describe(frame_raw=fixture.raw(), mesh=mesh)
            self.assertNotIn("marks", result)
            self.assertEqual(_rows(sidecar)[-1]["counts"], {})
            result = cu_describe.describe(frame_raw=fixture.raw(), mesh=mesh, marks_out=self.root / "marks.png")
        self.assertEqual(len(result["marks"]), 24)
        self.assertEqual(_rows(sidecar)[-1]["counts"], {"marks": dict(eligible=64, emitted=24, dropped=40)})

    def test_status_flushes_live_sink_and_reset_invalidates_cached_epoch(self):
        sidecar, stage = self.root / "loss.jsonl", self.root / "stage.jsonl"
        cu_describe._reset_diff_stages_after_fork()
        self.addCleanup(cu_describe._reset_diff_stages_after_fork)
        with (mock.patch.object(_p2_loss, "sidecar_path", str(sidecar)),
              mock.patch.object(cu_describe, "_DIFF_STAGE_PATH", stage),
              mock.patch.object(_p2_loss.time, "time_ns", return_value=100) as clock):
            cu_describe._stamp_diff_result_ready(stage)
            self.assertFalse(stage.exists())
            vserve.VServeEngine().handle(dict(request_id=1, op="status"))
            self.assertEqual(_rows(stage)[0]["schema"], "toro.external.stage/v1")
            self.assertEqual((_rows(sidecar)[-1]["epoch"], _rows(sidecar)[-1]["written"]), (100, 1))
            clock.return_value = 200
            cu_describe._reset_diff_stages_after_fork()
            self.assertEqual(_p2_loss._epoch(os.getpid()), 200)

    def test_sink_append_failure_backoff_and_recovery(self):
        sidecar = self.root / "loss.jsonl"
        stage = self.root / "stage.jsonl"
        cu_describe._reset_diff_stages_after_fork()
        self.addCleanup(cu_describe._reset_diff_stages_after_fork)
        with (mock.patch.object(_p2_loss, "sidecar_path", str(sidecar)),
              mock.patch.object(cu_describe.time, "monotonic", return_value=10) as clock):
            cu_describe._stamp_diff_result_ready(stage)
            cu_describe._flush_diff_stages(stage)
            with mock.patch.object(cu_describe.os, "write", side_effect=OSError(errno.ENOSPC, "full")) as write:
                for _ in range(10_000):
                    cu_describe._stamp_diff_result_ready(stage)
                cu_describe._flush_diff_stages(stage)
                self.assertEqual(write.call_count, 1)
            final = _rows(sidecar)[-1]
            self.assertEqual((final["attempted"], final["written"], final["dropped"]), (10_001, 1, 10_000))

            # A fresh flush after closing the cached FD exercises open failure.
            cu_describe._close_diff_stages(stage)
            clock.return_value = 12
            open_file = os.open

            def read_only(path, *args, **kwargs):
                if path == stage.name:
                    raise PermissionError(errno.EACCES, "read-only directory")
                return open_file(path, *args, **kwargs)

            with mock.patch.object(cu_describe.os, "open", side_effect=read_only):
                cu_describe._stamp_diff_result_ready(stage)
                cu_describe._flush_diff_stages(stage)
            final = _rows(sidecar)[-1]
            self.assertEqual((final["attempted"], final["written"], final["dropped"]), (10_002, 1, 10_001))
            clock.return_value = 14
            cu_describe._stamp_diff_result_ready(stage)
            cu_describe._close_diff_stages(stage)
        for record in _rows(sidecar):
            self.assertEqual(record["attempted"], record["written"] + record["dropped"])
        rows = _rows(stage)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["schema"] == "toro.external.stage/v1" for row in rows))
        self.assertEqual(_rows(sidecar)[-1]["written"], len(rows))

    def test_sink_fork_resets_epoch_and_rotation_preserves_written_counts(self):
        sidecar = self.root / "loss.jsonl"
        stage = self.root / "stage.jsonl"
        rotated = self.root / "stage.rotated.jsonl"
        code = """
import os
import sys
from vadapt import cu_describe as stage
path, rotated = sys.argv[1:]
stage._stamp_diff_result_ready(path)
stage._flush_diff_stages(path)
os.rename(path, rotated)
stage._stamp_diff_result_ready(path)
child = os.fork()
if child == 0:
    stage._stamp_diff_result_ready(path)
    stage._flush_diff_stages(path)
    os._exit(0)
assert os.waitpid(child, 0)[1] == 0
"""
        subprocess.run([sys.executable, "-B", "-c", code, str(stage), str(rotated)],
                       cwd=_ROOT, env=dict(os.environ, VE_P2_LOSS_PATH=str(sidecar),
                                           VE_DIFF_STAGE_PATH=str(stage)), check=True, timeout=30)
        snapshots = {}
        for record in _rows(sidecar):
            self.assertEqual(record["attempted"], record["written"] + record["dropped"])
            snapshots[record["pid"], record["epoch"]] = record
        self.assertEqual(sorted(row["attempted"] for row in snapshots.values()), [1, 2])
        self.assertEqual(len({epoch for _, epoch in snapshots}), 2)
        records = _rows(rotated) + _rows(stage)
        self.assertEqual([row["schema"] for row in records], ["toro.external.stage/v1"] * 3)
        self.assertEqual(Counter(row["pid"] for row in records),
                         Counter({pid: row["written"] for (pid, _), row in snapshots.items()}))


if __name__ == "__main__":
    unittest.main()
