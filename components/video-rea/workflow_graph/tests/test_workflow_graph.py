# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the graph CLI against freshly generated W1 and GUI evidence."""

from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from source.records import canonical, digest


ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT.parent


def run(*args, check=True):
    result = subprocess.run(args, cwd=COMPONENT, text=True, capture_output=True, timeout=30)
    if check and result.returncode != 0:
        raise AssertionError(f"{args}: {result.stderr}")
    return result


def module(name, *args, check=True):
    return run(sys.executable, "-B", "-m", name, *args, check=check)


def seal(root, manifest):
    data = canonical(manifest)
    path = root / f"{digest(data)}.json"
    path.write_bytes(data)
    return path


def prepare_fixture(root, *, boundary_gap=False):
    media = root / "parent.mkv"
    ffmpeg = ("ffmpeg", "-nostdin", "-v", "error")
    changes = ("tpad=stop=23:stop_mode=clone,hflip=enable='between(n,4,7)+between(n,16,19)',"
               "vflip=enable='between(n,8,11)'")
    if boundary_gap:
        changes += ",setpts='PTS+gte(N,8)'"
    run(
        *ffmpeg, "-f", "lavfi", "-i", "testsrc=size=96x64:rate=10:duration=0.1",
        "-vf", changes, "-fps_mode", "passthrough",
        "-c:v", "ffv1", "-pix_fmt", "bgr0", "-threads", "1", "-output_ts_offset", "1", media,
    )
    stats = "{n} {ni} {ptsi} {tbi}"
    run(
        *ffmpeg, "-copyts", "-noautorotate", "-protocol_whitelist", "file", "-i", media,
        "-filter_complex", "[0:v]split[p][q];[q]select='not(mod(n,2))',format=bgra,"
        "setpts=PTS-STARTPTS,split[m][h]",
        "-map", "[p]", "-fps_mode", "passthrough", "-c:v", "wrapped_avframe",
        "-stats_enc_pre", root / "parent.tsv", "-stats_enc_pre_fmt", stats, "-f", "null", "/dev/null",
        "-map", "[m]", "-fps_mode", "passthrough", "-enc_time_base", "1:1000",
        "-c:v", "ffv1", "-threads", "1", "-g", "1",
        "-stats_enc_pre", root / "kept.tsv", "-stats_enc_pre_fmt", stats,
        "-f", "segment", "-segment_format", "matroska", "-segment_frames", "4,8",
        "-reset_timestamps", "1", root / "cut-%d.mkv",
        "-map", "[h]", "-fps_mode", "passthrough", "-c:v", "rawvideo", "-pix_fmt", "bgra",
        "-threads", "1", "-f", "framehash", "-hash", "sha256", root / "pixels.framehash",
    )
    pins = {name: digest((root / name).read_bytes()) for name in ("parent.tsv", "kept.tsv", "pixels.framehash")}
    clock = [line.split() for line in (root / "kept.tsv").read_text().splitlines()]
    pixels = [row.split(",")[-1].strip() for row in (root / "pixels.framehash").read_text().splitlines()
              if not row.startswith("#")]
    manifests = []
    position = 0
    for ordinal in range(3):
        directory = root / f"cut-{ordinal}"
        directory.mkdir()
        w1 = directory / "w1"
        module("source", root / f"cut-{ordinal}.mkv", "--out", w1)
        scope = {
            "origin": "fixture", "visibility": "private", "promotion": False,
            "refs_sha256": digest((w1 / "refs.json").read_bytes()), "masks": [],
        }
        scope_bytes = canonical(scope)
        (w1 / "ui-state-fixture.json").write_bytes(scope_bytes)
        result = module(
            "segment", w1 / "frames.manifest.json", "--out", directory / "gui",
            "--fixture-scope-sha256", digest(scope_bytes), "--tessdata-dir", root / "no-tessdata",
        )
        receipt = json.loads(result.stdout)["receipt"]
        report = json.loads((directory / "gui" / receipt["path"]).read_bytes())
        samples = []
        for index in range(len(report["frames"])):
            _, original, pts, base = clock[position]
            numerator, denominator = map(int, base.split("/"))
            state = digest(canonical(["synthetic", 0, [], [96, 64], pixels[position]]))
            samples.append({
                "id": f"sample-{position}", "prev": f"sample-{position - 1}" if position else None,
                "state": state, "parent_ordinal": int(original), "pts": int(pts),
                "time_base": {"numerator": numerator, "denominator": denominator},
                "witness": {"segment": f"cut-{ordinal}", "frame": index},
            })
            position += 1
        manifests.append(seal(directory, {
            "schema": "vp.live_observe.segment/v1", "origin": "fixture", "visibility": "private",
            "promotion": False, "session": "synthetic", "epoch": 0, "ordinal": ordinal,
            "id": f"cut-{ordinal}", "inventory": f"af://sha256/{receipt['sha256']}",
            "clock": pins, "samples": samples,
        }))
    if position != len(clock) or len(clock) != 12:
        raise AssertionError("fixture cut counts disagree")
    return manifests


class WorkflowGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(dir=ROOT, prefix=".fixtures-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.manifests = prepare_fixture(cls.root)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=ROOT, prefix=".test-")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.out = self.work / "out"

    def graph(self, *manifests, check=True, options=()):
        return module("workflow_graph", *manifests, "--out", self.out, *options, check=check)

    def refuse(self, message, *manifests, options=()):
        result = self.graph(*manifests, check=False, options=options)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(message, result.stderr)
        self.assertFalse(self.out.exists())

    def changed_manifest(self, index, change):
        original = self.manifests[index]
        manifest = json.loads(original.read_bytes())
        change(manifest)
        return seal(original.parent, manifest)

    def test_inventories_occurrences_and_witnessed_transitions(self):
        result = self.graph(*reversed(self.manifests))
        data = (self.out / "workflow_graph.json").read_bytes()
        graph = json.loads(data)
        self.assertEqual(json.loads(result.stdout)["sha256"], digest(data))
        self.assertEqual(graph["schema"], "rea.workflow_graph/v1")
        self.assertEqual((graph["origin"], graph["visibility"], graph["promotion"]), ("private", "private", False))
        self.assertEqual(graph["starts_or_gaps"], ["sample-0"])
        self.assertEqual(graph["inventories"],
                         [[item["segment"], item["ref"]] for item in graph["inventory_reports"]])
        for path, item in zip(self.manifests, graph["inventory_reports"], strict=True):
            native = (path.parent / "gui/segmentation.json").read_bytes()
            self.assertEqual(item["ref"], f"af://sha256/{digest(native)}")
            self.assertEqual(canonical(item["report"]), native)
        self.assertTrue(any(frame["elements"] for item in graph["inventory_reports"] for frame in item["report"]["frames"]))
        occurrences = graph["occurrences"]
        self.assertEqual([row["id"] for row in occurrences], [f"sample-{i}" for i in range(12)])
        self.assertEqual([row["pts"] for row in occurrences], list(range(1000, 3400, 200)))
        self.assertEqual([row["parent_ordinal"] for row in occurrences], list(range(0, 24, 2)))
        self.assertEqual(occurrences[0]["frame_sha256"], occurrences[1]["frame_sha256"])
        self.assertEqual(occurrences[0]["state"], occurrences[6]["state"])
        node = next(node for node in graph["nodes"] if node["id"] == occurrences[0]["state"])
        self.assertEqual(node["occurrences"], ["sample-0", "sample-1", "sample-6", "sample-7", "sample-10", "sample-11"])
        self.assertEqual(len(graph["nodes"]), 3)
        pairs = {(row["before"], row["after"]): row for row in graph["transitions"]}
        self.assertEqual(set(pairs), {("sample-1", "sample-2"), ("sample-3", "sample-4"),
                                     ("sample-5", "sample-6"), ("sample-7", "sample-8"),
                                     ("sample-9", "sample-10")})
        self.assertEqual(pairs["sample-3", "sample-4"]["scope"], "between_cuts")
        self.assertEqual(pairs["sample-7", "sample-8"]["scope"], "between_cuts")
        self.assertTrue(all(row["action"] == "unknown" for row in pairs.values()))
        native_boundaries = [row for row in pairs.values() if row["kind"] == "inventory_boundary"]
        self.assertTrue(native_boundaries)
        for edge in native_boundaries:
            witness = edge["witness"]
            item = next(item for item in graph["inventory_reports"] if item["segment"] == witness["after"]["segment"])
            boundary = next(row for row in item["report"]["boundaries"]
                            if row["after"]["occurrence"] == witness["after"]["frame"])
            self.assertEqual(witness["inventory_boundary_sha256"], digest(canonical(boundary)))
            self.assertEqual(witness["before_sha256"], boundary["before"]["png_sha256"])
            self.assertEqual(witness["after_sha256"], boundary["after"]["png_sha256"])

    def test_single_cut_and_read_only_self_check(self):
        manifest = self.manifests[1]
        output = self.graph(manifest).stdout
        path = self.out / "workflow_graph.json"
        original = path.read_bytes()
        graph = json.loads(original)
        self.assertEqual(graph["starts_or_gaps"], ["sample-4"])
        self.assertEqual([row["id"] for row in graph["occurrences"]],
                         ["sample-4", "sample-5", "sample-6", "sample-7"])
        stamp = path.stat().st_mtime_ns
        self.assertEqual(self.graph(manifest, options=("--self-check",)).stdout, output)
        self.assertEqual(self.graph(manifest).stdout, output)
        self.assertEqual(path.stat().st_mtime_ns, stamp)
        path.write_bytes(original + b" ")
        result = self.graph(manifest, check=False, options=("--self-check",))
        self.assertEqual(result.returncode, 1)
        self.assertIn("workflow graph disagrees with replay", result.stderr)
        self.assertEqual(path.read_bytes(), original + b" ")

    def test_tampered_png(self):
        original = self.manifests[0]
        for name in ("parent.tsv", "kept.tsv", "pixels.framehash"):
            shutil.copyfile(self.root / name, self.work / name)
        cut = self.work / "cut-0"
        shutil.copytree(original.parent, cut)
        frame = next((cut / "w1/artifacts").glob("*.png"))
        with frame.open("ab") as stream:
            stream.write(b"tampered")
        self.refuse("PNG file pin mismatch", cut / original.name)

    def test_rehashed_wrong_pts(self):
        def alter(manifest):
            manifest["samples"][1]["pts"] += 1

        wrong = self.changed_manifest(0, alter)
        self.refuse("original PTS or retained ordinal mismatch", wrong)

    def test_conflicting_occurrence_replay(self):
        def alter(manifest):
            manifest["samples"][0]["id"] = "sample-0"

        wrong = self.changed_manifest(1, alter)
        self.refuse("conflicting occurrence replay", self.manifests[0], wrong)

    def test_internal_snapshot_predecessor(self):
        def alter(manifest):
            manifest["samples"][0]["prev"] = "sample-5"

        wrong = self.changed_manifest(1, alter)
        self.refuse("snapshot start names an internal predecessor", wrong)

    def test_duplicate_cut_replay(self):
        self.refuse("conflicting cut replay", self.manifests[0], self.manifests[0])

    def test_missing_interval(self):
        self.refuse("missing or unverified cut interval", self.manifests[0], self.manifests[2])

        def hide_interval(manifest):
            manifest["ordinal"] = 1
            manifest["samples"][0]["prev"] = "sample-3"

        renumbered = self.changed_manifest(2, hide_interval)
        self.refuse("missing or unverified cut interval", self.manifests[0], renumbered)

    def test_cross_cut_sampling_gap(self):
        fixture = self.work / "gap-fixture"
        fixture.mkdir()
        paths = prepare_fixture(fixture, boundary_gap=True)[:2]
        first, second = (json.loads(path.read_bytes()) for path in paths)
        before, after = first["samples"][-1], second["samples"][0]
        rows = [line.split() for line in (fixture / "kept.tsv").read_text().splitlines()]
        boundary = len(first["samples"])
        left, right = rows[boundary - 1:boundary + 1]
        self.assertEqual(int(right[0]), int(left[0]) + 1)
        self.assertEqual((int(left[1]), int(right[1])), (before["parent_ordinal"], after["parent_ordinal"]))
        elapsed_ms = (int(right[2]) * Fraction(right[3]) - int(left[2]) * Fraction(left[3])) * 1000
        for path in paths:
            clock = json.loads((path.parent / "w1/clock.json").read_bytes())
            report = json.loads((path.parent / "gui/segmentation.json").read_bytes())
            self.assertGreater(elapsed_ms, clock["sample_period_ms"])
            self.assertFalse(any(gap["kind"] == "sampling_gap" for gap in report["clock_gaps"]))
        self.assertNotEqual(before["state"], after["state"])
        self.assertEqual(after["prev"], before["id"])
        self.refuse("predecessor crosses an evidence gap", *paths)

        after["prev"] = None
        restarted = seal(paths[1].parent, second)
        self.graph(paths[0], restarted)
        graph = json.loads((self.out / "workflow_graph.json").read_bytes())
        self.assertIn(after["id"], graph["starts_or_gaps"])
        self.assertFalse(any(edge["scope"] == "between_cuts" for edge in graph["transitions"]))

    def test_explicit_boundary_chain_break(self):
        def set_predecessor(manifest, predecessor):
            manifest["samples"][0]["prev"] = predecessor

        first = self.manifests[0]
        conflict = self.changed_manifest(1, lambda manifest: set_predecessor(manifest, "sample-2"))
        self.refuse("missing or conflicting predecessor", first, conflict)

        restarted = self.changed_manifest(1, lambda manifest: set_predecessor(manifest, None))
        result = self.graph(first, restarted)
        graph = json.loads((self.out / "workflow_graph.json").read_bytes())
        self.assertEqual(graph["starts_or_gaps"], ["sample-0", "sample-4"])
        self.assertEqual([row["id"] for row in graph["occurrences"]], [f"sample-{i}" for i in range(8)])
        self.assertEqual([report["manifest_sha256"] for report in graph["inventory_reports"]],
                         [first.stem, restarted.stem])
        self.assertEqual([edge["after"] for edge in graph["transitions"]], ["sample-2", "sample-6"])
        self.assertEqual(self.graph(first, restarted, options=("--self-check",)).stdout, result.stdout)

    def test_rehashed_transition_witness(self):
        original = next(path for path in self.manifests
                        if json.loads((path.parent / "gui/segmentation.json").read_bytes())["boundaries"])
        for name in ("parent.tsv", "kept.tsv", "pixels.framehash"):
            shutil.copyfile(self.root / name, self.work / name)
        cut = self.work / "cut-0"
        shutil.copytree(original.parent, cut)
        report_path = cut / "gui/segmentation.json"
        report = json.loads(report_path.read_bytes())
        boundary = report["boundaries"][0]
        boundary["transition"]["before"]["pts_ms"] += 1
        forged = canonical(report)
        report_path.write_bytes(forged)
        record = json.loads(original.read_bytes())
        record["inventory"] = f"af://sha256/{digest(forged)}"
        self.refuse("fixture report disagrees with replay", seal(cut, record))

    def test_unpinned_and_live(self):
        manifest = self.manifests[0]
        self.refuse("digest mismatch", manifest, options=("--pin", "0" * 64))
        result = self.graph(options=("--live",), check=False)
        self.assertEqual(result.returncode, 3)
        self.assertIn("LIVE_EXECUTION_PARKED", result.stderr)
        self.assertFalse(self.out.exists())

        live = self.changed_manifest(0, lambda manifest: manifest.update(origin="live"))
        self.refuse("LIVE_EXECUTION_PARKED", live)
