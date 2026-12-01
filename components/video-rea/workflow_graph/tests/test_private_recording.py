# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the private recording CLI with synthetic multi-cut W1 evidence."""

from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from test_timeline_annotation import (
    ANNOTATION, BANK, CLOCK, CUTS, GRAPH, MANIFEST, REPORT, SURFACE, bgra_digest, canonical, digest, png_rgb,
)
from test_timeline_readback import ANNOTATION_PIN
from test_workflow_graph import run


POLICY_SCHEMA = "rea.workflow_graph.recording_policy/v1"
PROFILE = {"origin": "recording", "visibility": "private", "promotion": False, "profile": "private_recording"}
MASK = [16, 12, 8, 8]


class RecordingCLI(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(TemporaryDirectory(dir=SURFACE)))
        self.private = self.scratch / "private"
        self.private.mkdir(mode=0o700)
        self.source = self.private / "closed"
        self.source.mkdir(mode=0o700)
        self.bank = self.private / "bank"
        self.output = self.private / "graph"
        self.policy_path = self.scratch / "approved-policy.json"
        self.state = self.scratch / "current-privacy.json"
        self.ranges = self.scratch / "cut-ranges.json"

    def designate(self, scope, session, clock, cuts):
        self.policy = {
            "schema": POLICY_SCHEMA, "scope": scope, "origin": "recording",
            "visibility": "private", "promotion": False, "session": session,
            "privacy_epoch": 17, "privacy_state": str(self.state), "private_root": str(self.private), "masks": [MASK],
            "clock": clock, "cuts": cuts,
        }
        self.policy_path.touch(mode=0o600)
        self.state.touch(mode=0o600)
        self.write(self.state, {"privacy_epoch": self.policy["privacy_epoch"]})
        self.seal_policy()

    @staticmethod
    def write(path, record):
        data = canonical(record)
        path.write_bytes(data)
        return digest(data)

    def seal_policy(self):
        self.pin = self.write(self.policy_path, self.policy)

    def authority(self):
        return ["--recording-policy", self.policy_path, "--policy-sha256", self.pin, "--privacy-state", self.state]

    def cli(self, module, *args, audited=False):
        env = os.environ.copy()
        env.pop("AF_PROC_BACKEND", None)
        if audited:
            bootstrap = """
import os
import runpy
import sys
from unittest.mock import patch

assert "AF_PROC_BACKEND" not in os.environ
module = sys.argv.pop(1)
with patch("segment.provider.open_ocr", side_effect=AssertionError("opened OCR backend")) as engine, \
        patch("segment.ocr.OCRProcess", side_effect=AssertionError("started OCR process")) as process:
    try:
        runpy.run_module(module, run_name="__main__", alter_sys=True)
    finally:
        engine.assert_not_called()
        process.assert_not_called()
"""
            command = ["-c", bootstrap, module]
        else:
            command = ["-m", module]
        return subprocess.run([sys.executable, "-B", *command, *args], cwd=SURFACE.parent,
                              env=env, text=True, capture_output=True, timeout=30)

    def segment(self, name, *extra, authority=None, out=None, **kwargs):
        source = self.source / name
        return self.cli("segment", source / "w1/frames.manifest.json", "--out", out or source / "gui",
                        *(self.authority() if authority is None else authority), *extra, **kwargs)

    def compose(self, *extra, authority=None, out=None, **kwargs):
        return self.cli("workflow_graph.compose", self.source, "--cut-ranges", self.ranges,
                        "--pin", self.ranges_pin, "--out", out or self.bank,
                        *(self.authority() if authority is None else authority), *extra, **kwargs)

    def graph(self, *extra, authority=None, out=None, manifests=None, **kwargs):
        manifests = self.manifests if manifests is None else manifests
        return self.cli("workflow_graph", *(path for path, _ in manifests),
                        *(arg for _, pin in manifests for arg in ("--pin", pin)), "--out", out or self.output,
                        *(self.authority() if authority is None else authority), *extra, **kwargs)

    def success(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def refused(self, result, diagnostic, code=1):
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(diagnostic, result.stderr)

    def prepare_cuts(self, *, audited=False):
        cuts = []
        for cut in self.policy["cuts"]:
            name = cut["id"]
            receipt = self.success(self.segment(name, audited=audited))["receipt"]
            data = (self.source / name / REPORT).read_bytes()
            self.assertEqual(digest(data), receipt["sha256"])
            cuts.append({**{key: cut[key] for key in ("id", "first", "stop", "gap_before")},
                         "segmentation_sha256": receipt["sha256"]})
        self.range_record = {
            "schema": "rea.workflow_graph.cut_ranges/v1", "origin": "recording", "visibility": "private",
            "promotion": False, "session": self.policy["session"], "epoch": self.policy["privacy_epoch"],
            "recording_policy_sha256": self.pin, "clock": self.policy["clock"], "cuts": cuts,
        }
        self.ranges_pin = self.write(self.ranges, self.range_record)

    def prepare_bank(self, *, audited=False):
        self.prepare_cuts(audited=audited)
        receipt = self.success(self.compose(audited=audited))
        self.assertEqual(receipt["recording_policy_sha256"], self.pin)
        self.assertEqual(receipt, json.loads((self.bank / "pins.json").read_bytes()))
        self.manifests = [(self.bank / entry["path"], entry["sha256"]) for entry in receipt["manifests"]]
        for cut in self.policy["cuts"]:
            self.assertFalse((self.bank / cut["id"] / "w1/ui-state-fixture.json").exists())

    def assert_profile(self, record):
        self.assertEqual(record["schema"], "rea.workflow_graph/v1")
        self.assertEqual({key: record[key] for key in PROFILE}, PROFILE)
        self.assertIs(record["promotion"], False)
        self.assertEqual(record["recording_policy_sha256"], self.pin)


class PrivateRecordingTests(RecordingCLI):
    def setUp(self):
        super().setUp()
        annotation = ANNOTATION.read_bytes()
        self.assertEqual(digest(annotation), ANNOTATION_PIN)
        self.annotation = json.loads(annotation)
        for name in CLOCK:
            shutil.copyfile(BANK / name, self.source / name)
        cuts = []
        for index, name in enumerate(CUTS):
            w1 = self.source / name / "w1"
            w1.parent.mkdir(mode=0o700)
            shutil.copytree(BANK / name / "w1", w1, ignore=shutil.ignore_patterns("ui-state-fixture.json"))
            w1.chmod(0o700)
            cuts.append({
                "id": name, "first": index * 4, "stop": index * 4 + 4, "gap_before": index == 2,
                "refs_sha256": digest((w1 / "refs.json").read_bytes()),
                "clip_sha256": digest((BANK / name / "cut.mkv").read_bytes()),
            })
        clock = {name: self.annotation["sources"][name] for name in CLOCK}
        self.designate("owned_synthetic_fixture", "private-synthetic", clock, cuts)

    def test_provider_refuses_recording_without_operator_authority(self):
        from segment.inputs import DirectoryInputs
        from segment.provider import segment

        inputs = DirectoryInputs(self.source / "cut-0/w1/frames.manifest.json")
        sink = Mock()
        with (
            patch("segment.provider.open_ocr", side_effect=AssertionError("opened OCR backend")) as engine,
            patch("segment.ocr.OCRProcess") as process,
            self.assertRaisesRegex(ValueError, "requires --recording-policy"),
        ):
            segment({"op": "rea.segment"}, inputs, sink)
        engine.assert_not_called()
        process.assert_not_called()
        sink.write.assert_not_called()

    def test_provider_publishes_admitted_recording_with_no_ocr(self):
        from segment.__main__ import LocalSink
        from segment.inputs import DirectoryInputs
        from segment.provider import segment

        cut = self.source / "cut-0"
        inputs = DirectoryInputs(cut / "w1/frames.manifest.json")
        options = {"op": "rea.segment", "recording_policy": self.policy_path,
                   "policy_sha256": self.pin, "privacy_state": self.state}
        sink = LocalSink(cut / "gui")
        with (
            patch.dict(os.environ),
            patch("segment.provider.open_ocr", side_effect=AssertionError("opened OCR backend")) as engine,
            patch("segment.ocr.OCRProcess") as process,
        ):
            os.environ.pop("AF_PROC_BACKEND", None)
            result = segment(options, inputs, sink)
        engine.assert_not_called()
        process.assert_not_called()
        data = (cut / REPORT).read_bytes()
        self.assertEqual(result["receipt"], {"path": "segmentation.json", "sha256": digest(data)})
        self.assertEqual(stat.S_IMODE((cut / "gui").stat().st_mode), 0o700)
        report = json.loads(data)
        self.assertEqual({key: report[key] for key in PROFILE}, PROFILE)
        self.assertEqual(report["ocr"]["reason"], "ocr_disabled_private_recording")
        self.assertNotIn("fixture_scope_sha256", report)
        self.assertTrue(all(element["record"]["text"] is None
                            for frame in report["frames"] for element in frame["elements"]))

    def test_no_ocr_with_pinned_tessdata_and_verified_masked_pixels(self):
        from segment.ocr import ENG_SHA256, TESSDATA

        candidates = (TESSDATA, Path("/usr/share/tesseract-ocr/5/tessdata"))
        tessdata = next((directory for directory in candidates if (directory / "eng.traineddata").is_file()
                         and digest((directory / "eng.traineddata").read_bytes()) == ENG_SHA256), None)
        self.assertIsNotNone(tessdata, "pinned English tessdata is required for this control")
        cut = "cut-1"
        result = self.success(self.segment(cut, "--tessdata-dir", tessdata, audited=True))
        gui = self.source / cut / "gui"
        self.assertEqual(stat.S_IMODE(gui.stat().st_mode), 0o700)
        data = (self.source / cut / REPORT).read_bytes()
        self.assertEqual(digest(data), result["receipt"]["sha256"])
        report = json.loads(data)
        self.assertEqual({key: report[key] for key in PROFILE}, PROFILE)
        self.assertEqual(report["recording_policy_sha256"], self.pin)
        self.assertEqual(report["cut_id"], cut)
        self.assertNotIn("fixture_scope_sha256", report)
        self.assertEqual(report["ocr"], {"engine": None, "reason": "ocr_disabled_private_recording",
                                         "reads": 0, "cache_hits": 0, "timeouts": 0})
        self.assertEqual(report["unavailable_regions"], [{"bbox": MASK, "reason": "privacy_mask"}])
        for frame in report["frames"]:
            png = self.source / cut / "w1/artifacts" / (frame["source"]["png_sha256"] + ".png")
            width, _, rgb = png_rgb(png.read_bytes(), str(png))
            masked = bytearray(rgb)
            x, y, w, h = MASK
            for row in range(y, y + h):
                start = 3 * (row * width + x)
                masked[start:start + w * 3] = bytes(w * 3)
            self.assertNotEqual(rgb, masked)
            self.assertEqual(frame["masked_rgb_sha256"], digest(masked))
            for element in frame["elements"]:
                self.assertIsNone(element["record"]["text"])

    def test_normal_graph_cli_and_all_selectors_cover_repeats_transition_and_gap(self):
        self.prepare_bank(audited=True)
        summary = self.success(self.graph())
        self.assert_profile(summary)
        data = (self.output / GRAPH).read_bytes()
        self.assertEqual(summary["sha256"], digest(data))
        graph = json.loads(data)
        self.assert_profile(graph)
        self.assertEqual(self.success(self.graph("--self-check")), summary)
        self.assertEqual(self.success(self.graph("--self-check", audited=True)), summary)
        results = {}
        for flag, args in (("--occurrence", ("sample-5",)), ("--timeline", ()), ("--screens", ()),
                           ("--elements", ()), ("--transition", ("sample-5", "sample-6"))):
            record = self.success(self.graph(flag, *args))
            self.assert_profile(record)
            self.assertEqual(record["graph_sha256"], digest(data))
            self.assertEqual(record["action"], "unknown")
            results[flag] = record
        timeline = results["--timeline"]
        self.assertEqual([(row["id"], row["parent_ordinal"], row["pts"]) for row in timeline["occurrences"]],
                         [(row[0], row[3], row[4]) for row in self.annotation["occurrences"]])
        self.assertEqual(timeline["starts_or_gaps"], ["sample-0", "sample-4", "sample-8"])
        self.assertEqual(timeline["transitions"], [
            {"before": f"sample-{before}", "after": f"sample-{after}"}
            for before, after, _ in self.annotation["transitions"] if (before, after) != (7, 8)
        ])
        first = self.success(self.graph("--occurrence", "sample-4"))
        repeat = results["--occurrence"]
        self.assertEqual(first["png"]["sha256"], repeat["png"]["sha256"])
        self.assertEqual(first["occurrence"]["state"], repeat["occurrence"]["state"])
        self.assertNotEqual(first["occurrence"]["parent_ordinal"], repeat["occurrence"]["parent_ordinal"])
        self.assertNotEqual(first["occurrence"]["pts"], repeat["occurrence"]["pts"])
        self.assertEqual(repeat["inventory"]["pointer"], "/frames/1")
        self.assertEqual({value for row in results["--screens"]["screens"] for value in row["occurrence_ids"]},
                         {row[0] for row in self.annotation["occurrences"]})
        elements = results["--elements"]["occurrences"]
        self.assertEqual([row["occurrence_id"] for row in elements], [row[0] for row in self.annotation["occurrences"]])
        self.assertTrue(any(row["elements"] for row in elements))
        self.assertTrue(all(item["text"] is None for row in elements for item in row["elements"]))
        transition = results["--transition"]
        self.assertEqual(transition["transition"]["action"], "unknown")
        self.assertEqual(transition["boundary"]["pointer"], "/boundaries/0")
        self.assertEqual(transition["witnesses"]["before"]["occurrence"]["id"], "sample-5")
        self.assertEqual(transition["witnesses"]["after"]["occurrence"]["id"], "sample-6")
        for before, after in (("sample-3", "sample-4"), ("sample-7", "sample-8")):
            self.refused(self.graph("--transition", before, after), "no verified transition")
        self.assertEqual((self.output / GRAPH).read_bytes(), data)

    def test_missing_policy_and_rotated_epoch_refuse_every_entry_point(self):
        self.refused(self.segment("cut-0", "--tessdata-dir", self.scratch / "no-tessdata", authority=[]),
                     "requires --recording-policy")
        self.refused(self.segment("cut-0", authority=self.authority()[:-2]), "requires --recording-policy")
        self.assertFalse((self.source / "cut-0/gui").exists())
        self.prepare_bank()
        self.success(self.graph())
        data = (self.output / GRAPH).read_bytes()
        self.refused(self.compose(authority=[]), "requires the operator policy")
        self.refused(self.graph(authority=[]), "requires the operator policy")
        self.write(self.state, {"privacy_epoch": self.policy["privacy_epoch"] + 1})
        stale_copy = self.scratch / "old-privacy.json"
        stale_copy.touch(mode=0o600)
        self.write(stale_copy, {"privacy_epoch": self.policy["privacy_epoch"]})
        self.refused(self.graph("--self-check", authority=[*self.authority()[:-1], stale_copy]),
                     "privacy state path disagrees with the recording policy")
        self.refused(self.segment("cut-0"), "PRIVACY_EPOCH_STALE")
        self.refused(self.compose(), "PRIVACY_EPOCH_STALE")
        self.refused(self.graph(), "PRIVACY_EPOCH_STALE")
        for flags in (("--self-check",), ("--occurrence", "sample-5"), ("--timeline",), ("--screens",),
                      ("--elements",), ("--transition", "sample-5", "sample-6")):
            with self.subTest(flags=flags):
                self.refused(self.graph(*flags, authority=[]), "requires the operator policy")
                self.refused(self.graph(*flags), "PRIVACY_EPOCH_STALE")
        self.assertEqual((self.output / GRAPH).read_bytes(), data)

    def test_wrong_clip_and_changed_clock_are_refused(self):
        self.policy["cuts"][0]["clip_sha256"] = self.policy["cuts"][1]["clip_sha256"]
        self.seal_policy()
        self.refused(self.segment("cut-0"), "recording clip digest mismatch")
        self.policy["cuts"][0]["clip_sha256"] = digest((BANK / "cut-0/cut.mkv").read_bytes())
        self.seal_policy()
        self.policy["clock"]["kept.tsv"] = "0" * 64
        self.seal_policy()
        self.refused(self.segment("cut-0"), "recording clock pin mismatch: kept.tsv")
        self.assertFalse((self.source / "cut-0/gui").exists())

    def test_correctly_pinned_clock_must_match_w1_before_publication(self):
        from workflow_graph.evidence import ParentClock

        original = {name: (self.source / name).read_text(encoding="ascii") for name in CLOCK}
        header = [line for line in original["pixels.framehash"].splitlines() if line.startswith("#")]
        rows = [line.split(",") for line in original["pixels.framehash"].splitlines() if not line.startswith("#")]

        def framehash(headers, data):
            return "\n".join([*headers, *(",".join(row) for row in data)]) + "\n"

        swapped = deepcopy(rows)
        swapped[1][-1] = rows[2][-1]
        self.assertNotEqual(swapped[1][-1], rows[1][-1])
        shifted = deepcopy(rows)
        for row in shifted:
            row[1] = row[2] = str(int(row[2]) * 100)
        shifted[1][1] = shifted[1][2] = "250"
        finer_clock = ["#tb 0: 1/1000" if line == "#tb 0: 1/10" else line for line in header]
        wrong_size = ["#dimensions 0: 64x96" if line == "#dimensions 0: 96x64" else line for line in header]
        cases = {
            "retained pixel witness mismatch": {"pixels.framehash": framehash(header, swapped)},
            "W1 PTS disagrees with retained clock": {
                "parent.tsv": original["parent.tsv"].replace("2 2 1200", "2 2 1250"),
                "kept.tsv": original["kept.tsv"].replace("1 2 1200", "1 2 1250"),
                "pixels.framehash": framehash(finer_clock, shifted),
            },
            "W1 source identity mismatch": {"pixels.framehash": framehash(wrong_size, rows)},
        }
        for diagnostic, changes in cases.items():
            with self.subTest(diagnostic=diagnostic):
                for name, text in (original | changes).items():
                    data = text.encode("ascii")
                    (self.source / name).write_bytes(data)
                    self.policy["clock"][name] = digest(data)
                self.seal_policy()
                self.assertEqual(len(ParentClock.reopen(self.source, self.policy["clock"]).kept),
                                 self.policy["cuts"][-1]["stop"])
                gui = self.source / "cut-0/gui"
                try:
                    self.refused(self.segment("cut-0", audited=True), diagnostic)
                    self.assertFalse(gui.exists())
                finally:
                    if gui.exists():
                        shutil.rmtree(gui)

    def test_output_and_operator_controls_must_respect_private_root(self):
        public = self.scratch / "gui"
        self.refused(self.segment("cut-0", out=public), "approved private root")
        self.assertFalse(public.exists())
        self.prepare_cuts()
        public = self.scratch / "public"
        self.refused(self.compose(out=public), "approved private root")
        copied_policy = self.source / self.policy_path.name
        shutil.copyfile(self.policy_path, copied_policy)
        copied_policy.chmod(0o600)
        self.refused(self.compose(authority=["--recording-policy", copied_policy, *self.authority()[2:]]),
                     "privacy state must be outside the bank")
        copied_policy.unlink()
        receipt = self.success(self.compose())
        self.manifests = [(self.bank / row["path"], row["sha256"]) for row in receipt["manifests"]]
        self.refused(self.graph(out=public), "approved private root")
        self.assertFalse(public.exists())
        self.output.mkdir(mode=0o755)
        self.refused(self.graph(), "directory is not private")
        self.assertEqual(list(self.output.iterdir()), [])
        symlink = self.private / "symlink"
        symlink.symlink_to(self.scratch, target_is_directory=True)
        self.refused(self.graph(out=symlink / "graph"), "not a regular directory")

    def test_public_and_promotable_bindings_refuse_even_when_repinned(self):
        self.prepare_cuts()
        for key, value in (("visibility", "public"), ("promotion", True), ("epoch", self.policy["privacy_epoch"] + 1)):
            with self.subTest(key=key):
                self.ranges_pin = self.write(self.ranges, {**self.range_record, key: value})
                self.refused(self.compose(), "recording policy binding mismatch")
                self.assertFalse(self.bank.exists())
        edited = deepcopy(self.range_record)
        edited["cuts"][2]["gap_before"] = False
        self.ranges_pin = self.write(self.ranges, edited)
        self.refused(self.compose(), "cut ranges disagree with the recording policy")

    def test_fixture_cut_and_recording_cut_from_another_bank_refuse(self):
        self.prepare_bank()
        name = "cut-1"
        path = self.bank / name / MANIFEST
        original = path.read_bytes()
        fixture = self.annotation["sources"][f"{name}/{MANIFEST}"]
        path.write_bytes((BANK / name / MANIFEST).read_bytes())
        self.refused(self.graph(manifests=[self.manifests[0], (path, fixture), self.manifests[2]]),
                     "recording policy binding mismatch")
        path.write_bytes(original)
        other = self.private / "other-bank"
        shutil.copytree(self.bank, other)
        self.refused(self.graph(manifests=[self.manifests[0], (other / name / MANIFEST, self.manifests[1][1]),
                                          self.manifests[2]]), "mixed recording banks")
        self.refused(self.graph(manifests=self.manifests[:2]), "do not cover the ordered approved recording cuts")
        self.assertFalse(self.output.exists())

    def test_resealed_text_mask_and_boundary_refuse_full_report_replay(self):
        self.prepare_bank()
        name = "cut-1"
        path = self.bank / name / REPORT
        original = json.loads(path.read_bytes())
        manifest, _ = self.manifests[1]
        initial = json.loads(manifest.read_bytes())
        for change in ("text", "mask", "boundary"):
            with self.subTest(change=change):
                report = deepcopy(original)
                if change == "text":
                    element = next(item for row in report["frames"] for item in row["elements"])
                    element["record"]["text"] = "sealed synthetic OCR"
                    element["sha256"] = digest(canonical(element["record"]))
                    for row in report["frames"]:
                        if element in row["elements"]:
                            row["screen"]["element_sha256"] = [item["sha256"] for item in row["elements"]]
                elif change == "mask":
                    report["frames"][0]["masked_rgb_sha256"] = report["frames"][0]["source"]["rgb_sha256"]
                else:
                    report["boundaries"][0]["before"] = report["frames"][0]["source"]
                pin = self.write(path, report)
                manifest_pin = self.write(manifest, {**initial, "inventory": f"af://sha256/{pin}"})
                self.refused(self.graph(manifests=[self.manifests[0], (manifest, manifest_pin), self.manifests[2]]),
                             "recording report disagrees with no-OCR replay")
                self.assertFalse(self.output.exists())

    def test_gap_spanning_predecessor_and_edge_refuse_with_resealed_bytes(self):
        self.prepare_bank()
        self.success(self.graph())
        path, _ = self.manifests[2]
        manifest = json.loads(path.read_bytes())
        self.assertIsNone(manifest["samples"][0]["prev"])
        manifest["samples"][0]["prev"] = "sample-7"
        forged = self.write(path, manifest)
        self.refused(self.graph("--self-check", manifests=[*self.manifests[:2], (path, forged)]),
                     "recording predecessor disagrees with approved gaps")
        manifest["samples"][0]["prev"] = None
        self.assertEqual(self.write(path, manifest), self.manifests[2][1])
        graph = self.output / GRAPH
        delivered = json.loads(graph.read_bytes())
        delivered["transitions"].append({**delivered["transitions"][0], "before": "sample-7", "after": "sample-8"})
        forged_graph = canonical(delivered)
        graph.write_bytes(forged_graph)
        self.refused(self.graph("--transition", "sample-7", "sample-8"), "workflow graph disagrees with replay")
        self.assertEqual(graph.read_bytes(), forged_graph)

    def test_live_exits_before_touching_missing_evidence_or_controls(self):
        missing = self.scratch / "absent"
        args = ["--recording-policy", missing, "--policy-sha256", "0" * 64, "--privacy-state", missing]
        for module, code in (("segment", 1), ("workflow_graph.compose", 3), ("workflow_graph", 3)):
            with self.subTest(module=module):
                self.refused(self.cli(module, missing, "--out", missing, *args, "--live"),
                             "LIVE_EXECUTION_PARKED", code)
        self.assertFalse(missing.exists())

    def test_legacy_fixture_reopens_byte_for_byte_after_recording_cli_use(self):
        self.success(self.segment("cut-0"))
        out = self.scratch / "fixture-graph"
        manifests = [(BANK / name / MANIFEST, self.annotation["sources"][f"{name}/{MANIFEST}"]) for name in CUTS]
        summary = self.success(self.graph(manifests=manifests, authority=[], out=out))
        data = (out / GRAPH).read_bytes()
        self.assertEqual(digest(data), "40e16d8a4c69e9bfaac7afe56712f7b76bf5f6fb1307960578c13dd4b22ed949")
        self.assertEqual(self.success(self.graph("--self-check", manifests=manifests, authority=[], out=out)), summary)
        self.assertEqual((out / GRAPH).read_bytes(), data)


class OwnerDesignatedPrivateFileTests(RecordingCLI):
    def setUp(self):
        super().setUp()
        self.cut = self.source / "cut-0"
        media = self.generate_w1(self.cut)
        parent = self.source / "parent.tsv"
        run(
            "ffmpeg", "-nostdin", "-v", "error", "-copyts", "-protocol_whitelist", "file", "-i", media,
            "-fps_mode", "passthrough", "-c:v", "rawvideo", "-pix_fmt", "bgra", "-threads", "1",
            "-stats_enc_pre", parent, "-stats_enc_pre_fmt", "{n} {ni} {ptsi} {tbi}",
            "-f", "framehash", "-hash", "sha256", self.source / "pixels.framehash",
        )
        # This single-cut fixture retains every source occurrence.
        shutil.copyfile(parent, self.source / "kept.tsv")
        clock = {name: digest((self.source / name).read_bytes()) for name in CLOCK}
        self.designate("owner_designated_private_file", "test-owner-designated", clock, [{
            "id": self.cut.name, "first": 0, "stop": 2, "gap_before": False,
            "clip_sha256": digest(media.read_bytes()),
            "refs_sha256": digest((self.cut / "w1/refs.json").read_bytes()),
        }])

    def generate_w1(self, directory, *, filter_name="null"):
        directory.mkdir(mode=0o700)
        media = directory / "cut.mkv"
        run(
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=96x64:rate=5:duration=0.4",
            "-vf", filter_name, "-c:v", "ffv1", "-pix_fmt", "bgr0", "-threads", "1", media,
        )
        # Finish sealing W1 before any policy consumer runs.
        w1 = directory / "w1"
        run(sys.executable, "-B", "-m", "source", media, "--out", w1)
        w1.chmod(0o700)
        return media

    def assert_refused_without_publication(self, diagnostic, *, authority=None, segment_diagnostic=None,
                                           compose_code=1):
        gui = self.cut / "gui"
        saved_gui = gui.rename(self.scratch / "admitted-gui")
        try:
            self.refused(self.segment(self.cut.name, authority=authority), segment_diagnostic or diagnostic)
            self.assertFalse(os.path.lexists(gui))
        finally:
            saved_gui.rename(gui)
        bank = self.private / "refused-bank"
        self.refused(self.compose(authority=authority, out=bank), diagnostic, compose_code)
        self.refused(self.graph(authority=authority), diagnostic)
        self.assertFalse(os.path.lexists(bank))
        self.assertFalse(os.path.lexists(self.output))
        self.assertEqual(list(self.private.glob(".compose-*")), [])

    def test_designated_media_segments_composes_and_reopens_with_mask_and_clock_bindings(self):
        self.prepare_bank(audited=True)
        report_bytes = (self.cut / REPORT).read_bytes()
        report = json.loads(report_bytes)
        self.assertEqual({key: report[key] for key in PROFILE}, PROFILE)
        self.assertEqual(report["recording_policy_sha256"], self.pin)
        self.assertEqual(report["cut_id"], self.cut.name)
        self.assertEqual(report["video_sha256"], self.policy["cuts"][0]["clip_sha256"])
        self.assertEqual(report["unavailable_regions"], [{"bbox": MASK, "reason": "privacy_mask"}])
        self.assertEqual(report["ocr"]["reason"], "ocr_disabled_private_recording")

        manifest_path, manifest_pin = self.manifests[0]
        manifest_bytes = manifest_path.read_bytes()
        self.assertEqual(digest(manifest_bytes), manifest_pin)
        manifest = json.loads(manifest_bytes)
        self.assertEqual(manifest["recording_policy_sha256"], self.pin)
        self.assertEqual(manifest["clock"], self.policy["clock"])
        self.assertEqual(manifest["session"], self.policy["session"])
        self.assertEqual(manifest["epoch"], self.policy["privacy_epoch"])
        self.assertEqual(manifest["inventory"], f"af://sha256/{digest(report_bytes)}")
        self.assertEqual([(row["parent_ordinal"], row["pts"]) for row in manifest["samples"]], [(0, 0), (1, 200)])
        for row, frame in zip(manifest["samples"], report["frames"], strict=True):
            png = self.cut / "w1/artifacts" / (frame["source"]["png_sha256"] + ".png")
            width, height, rgb = png_rgb(png.read_bytes(), str(png))
            pixels = bgra_digest(width, height, rgb, [MASK])
            self.assertNotEqual(pixels, bgra_digest(width, height, rgb))
            expected = digest(canonical([manifest["session"], manifest["epoch"], [MASK], [width, height], pixels]))
            self.assertEqual(row["state"], expected)

        summary = self.success(self.graph(audited=True))
        self.assert_profile(summary)
        graph = (self.output / GRAPH).read_bytes()
        self.assertEqual(summary["sha256"], digest(graph))
        self.assertEqual(self.success(self.graph("--self-check", audited=True)), summary)
        timeline = self.success(self.graph("--timeline", audited=True))
        self.assert_profile(timeline)
        self.assertEqual([(row["id"], row["parent_ordinal"], row["pts"]) for row in timeline["occurrences"]],
                         [("sample-0", 0, 0), ("sample-1", 1, 200)])
        self.assertEqual((self.output / GRAPH).read_bytes(), graph)

    def test_designation_pin_epoch_live_and_promotion_refuse_at_every_entry_point(self):
        self.prepare_bank()
        self.assert_refused_without_publication(
            "requires the operator policy", authority=[], segment_diagnostic="requires --recording-policy",
        )
        policy = self.policy.copy()
        original_pin = self.pin
        for key, value, diagnostic, code in (
            ("scope", None, "invalid recording policy", 1),
            ("scope", "unrecognized_scope", "invalid recording policy", 1),
            ("origin", "live", "LIVE_EXECUTION_PARKED", 3),
            ("promotion", True, "invalid recording policy", 1),
        ):
            with self.subTest(key=key, value=value):
                self.policy = {**policy, key: value}
                if value is None:
                    del self.policy[key]
                self.seal_policy()
                self.assert_refused_without_publication(diagnostic, compose_code=code)
        self.policy = policy
        self.seal_policy()
        self.assertEqual(self.pin, original_pin)
        bad_authority = [*self.authority()[:3], "0" * 64, *self.authority()[4:]]
        self.assert_refused_without_publication("recording policy digest mismatch", authority=bad_authority)
        self.write(self.state, {"privacy_epoch": policy["privacy_epoch"] + 1})
        self.assert_refused_without_publication("PRIVACY_EPOCH_STALE")
        self.write(self.state, {"privacy_epoch": policy["privacy_epoch"]})

        bank = self.private / "promoted-bank"
        self.ranges_pin = self.write(self.ranges, {**self.range_record, "promotion": True})
        self.refused(self.compose(out=bank), "recording policy binding mismatch")
        self.assertFalse(os.path.lexists(bank))
        path, _ = self.manifests[0]
        promoted_pin = self.write(path, {**json.loads(path.read_bytes()), "promotion": True})
        self.refused(self.graph(manifests=[(path, promoted_pin)]), "recording policy binding mismatch")
        self.assertFalse(os.path.lexists(self.output))

    def test_foreign_clip_and_sealed_w1_refuse_without_publication(self):
        foreign = self.private / "foreign"
        media = self.generate_w1(foreign, filter_name="negate")
        approved = self.policy["cuts"][0]
        foreign_pin = digest(media.read_bytes())
        self.assertNotEqual(approved["clip_sha256"], foreign_pin)
        self.policy["cuts"] = [{**approved, "clip_sha256": foreign_pin}]
        self.seal_policy()
        self.refused(self.segment(self.cut.name), "recording clip digest mismatch")
        self.assertFalse(os.path.lexists(self.cut / "gui"))

        self.policy["cuts"] = [approved]
        self.seal_policy()
        self.prepare_bank()
        for directory in (self.cut, self.manifests[0][0].parent):
            (directory / "w1").rename(directory / "admitted-w1")
            shutil.copytree(foreign / "w1", directory / "w1")
        self.assert_refused_without_publication("recording pin mismatch")
