# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the producer from uncommitted W1/GUI inputs through graph readback."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory.re_factory.kernel import publication
from workflow_graph import compose

from test_timeline_annotation import (
    ANNOTATION, BANK, CLOCK, CUTS, GRAPH, MANIFEST, REPORT, SURFACE, canonical, digest, read_json, reopen,
)
from test_timeline_readback import ANNOTATION_PIN, expected_occurrences, expected_transitions


class ComposeTests(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(TemporaryDirectory(dir=SURFACE)))
        self.source = self.scratch / "closed"
        self.source.mkdir()
        self.bank = self.scratch / "bank"
        self.cut_ranges = self.scratch / "cut-ranges.json"
        data = ANNOTATION.read_bytes()
        self.assertEqual(digest(data), ANNOTATION_PIN)
        self.annotation = json.loads(data)
        pins = self.annotation["sources"]

        for name in CLOCK:
            shutil.copyfile(BANK / name, self.source / name)
        for name in CUTS:
            shutil.copytree(BANK / name / "w1", self.source / name / "w1")
            (self.source / name / "gui").mkdir()
            shutil.copyfile(BANK / name / REPORT, self.source / name / REPORT)
        self.ranges = {
            "schema": "rea.workflow_graph.cut_ranges/v1", "origin": "fixture", "visibility": "private",
            "promotion": False, "session": self.annotation["session"], "epoch": self.annotation["epoch"],
            "clock": {name: pins[name] for name in CLOCK},
            "cuts": [{"id": cut, "first": first, "stop": stop, "gap_before": False,
                      "segmentation_sha256": pins[f"{cut}/{REPORT}"]}
                     for cut, (first, stop) in zip(CUTS, [(0, 4), (4, 8), (8, 12)], strict=True)],
        }
        self.seal_ranges()

    def seal_ranges(self):
        data = canonical(self.ranges)
        self.cut_ranges.write_bytes(data)
        self.pin = digest(data)

    def reseal_clock(self):
        self.ranges["clock"] = {name: digest((self.source / name).read_bytes()) for name in CLOCK}
        self.seal_ranges()

    def cli(self, module, *args):
        return subprocess.run([sys.executable, "-B", "-m", module, *args], cwd=SURFACE.parent,
                              text=True, capture_output=True, timeout=30)

    def compose(self, *args):
        return self.cli("workflow_graph.compose", self.source, "--cut-ranges", self.cut_ranges,
                        "--pin", self.pin, "--out", self.bank, *args)

    def success(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def refused(self, reason, *args, code=1):
        result = self.compose(*args)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertIn(reason, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertFalse(os.path.lexists(self.bank))
        self.assertEqual(list(self.scratch.glob(".compose-*")), [])

    def graph_args(self, receipt, out):
        return [*(self.bank / row["path"] for row in receipt["manifests"]),
                *(arg for row in receipt["manifests"] for arg in ("--pin", row["sha256"])), "--out", out]

    def test_complete_bank_and_independent_graph_readback(self):
        inputs = {path.relative_to(self.source): path.read_bytes()
                  for path in self.source.rglob("*") if path.is_file()}
        self.assertFalse(any(path.name == MANIFEST for path in inputs))
        receipt = self.success(self.compose())
        self.assertEqual(receipt, read_json(self.bank / "pins.json"))
        self.assertEqual(receipt["cut_ranges_sha256"], self.pin)
        paths = [f"{cut}/{MANIFEST}" for cut in CUTS]
        self.assertEqual(receipt["manifests"], [{"path": name, "sha256": self.annotation["sources"][name]}
                                               for name in paths])
        self.assertEqual({path.relative_to(self.bank) for path in self.bank.rglob("*") if path.is_file()},
                         set(inputs) | {Path(name) for name in [*paths, "pins.json"]})
        for relative, data in inputs.items():
            with self.subTest(member=relative):
                original, copied = self.source / relative, self.bank / relative
                self.assertEqual(original.read_bytes(), data)
                self.assertEqual(copied.read_bytes(), data)
                self.assertFalse(copied.is_symlink())
                self.assertFalse(copied.samefile(original))
        self.assertFalse(any((self.source / path).exists() for path in paths))
        self.assertFalse((self.bank / GRAPH).exists())

        graph_dir = self.scratch / "graph"
        graph_dir.mkdir()
        args = self.graph_args(receipt, graph_dir)
        saved = self.success(self.cli("workflow_graph", *args))
        graph_path = graph_dir / GRAPH
        graph_data = graph_path.read_bytes()
        self.assertEqual(saved["sha256"], digest(graph_data))
        self.assertEqual(self.success(self.cli("workflow_graph", *args, "--self-check")), saved)
        self.assertEqual(graph_path.read_bytes(), graph_data)

        # The frozen annotation predates the composer and its stdlib reader admits
        # pinned clocks, reports, manifests and PNGs without the graph producer.
        timeline = reopen(self.bank, self.annotation)
        graph = json.loads(graph_data)
        reports = [read_json(self.bank / cut / REPORT) for cut in CUTS]
        occurrences = list(expected_occurrences(self.annotation, reports))
        self.assertEqual(graph["occurrences"], occurrences)
        self.assertEqual(graph["starts_or_gaps"], timeline["starts"])
        self.assertEqual(graph["transitions"], list(expected_transitions(self.annotation, timeline, occurrences)))
        start, repeat = (graph["occurrences"][index] for index in self.annotation["repeat"])
        self.assertEqual(start["frame_sha256"], repeat["frame_sha256"])
        self.assertEqual(start["state"], repeat["state"])
        self.assertNotEqual(start["parent_ordinal"], repeat["parent_ordinal"])
        self.assertNotEqual(start["pts"], repeat["pts"])

        annotated = next(row for row in timeline["transitions"] if row["boundary"])
        transition = self.success(self.cli("workflow_graph", *args, "--transition",
                                           annotated["before"], annotated["after"]))
        self.assertEqual(transition["boundary"]["pointer"], "/boundaries/0")
        self.assertEqual(transition["boundary"]["sha256"], annotated["boundary"])
        for side, endpoint in annotated["endpoints"].items():
            witness = transition["witnesses"][side]
            self.assertEqual(witness["occurrence"]["id"], endpoint["occurrence"])
            self.assertEqual(witness["occurrence"]["witness"]["frame"], endpoint["frame_index"])
            self.assertEqual(witness["png"]["sha256"], endpoint["frame_sha256"])

    def test_independently_pinned_gap_breaks_a_regular_cut_boundary(self):
        self.ranges["cuts"][2]["gap_before"] = True
        self.seal_ranges()
        receipt = self.success(self.compose())
        graph_dir = self.scratch / "graph"
        self.success(self.cli("workflow_graph", *self.graph_args(receipt, graph_dir)))
        graph = read_json(graph_dir / GRAPH)
        self.assertEqual(graph["starts_or_gaps"], [*self.annotation["starts"], "sample-8"])
        self.assertIsNone(graph["occurrences"][8]["prev"])
        self.assertNotIn(("sample-7", "sample-8"), {(row["before"], row["after"]) for row in graph["transitions"]})

    def test_shifted_equal_pixel_pts_refuses_even_with_resealed_clocks(self):
        for name, index in (("parent.tsv", 2), ("kept.tsv", 1)):
            path = self.source / name
            lines = path.read_text().splitlines()
            row = lines[index].split()
            row[2] = str(int(row[2]) + 100)
            lines[index] = " ".join(row)
            path.write_text("\n".join(lines) + "\n")
        path = self.source / "pixels.framehash"
        lines = path.read_text().splitlines()
        data_rows = [i for i, line in enumerate(lines) if not line.startswith("#")]
        first, repeat = (lines[i].split(",") for i in data_rows[:2])
        self.assertEqual(first[-1], repeat[-1])
        repeat[1:3] = [" 3", " 3"]
        lines[data_rows[1]] = ",".join(repeat)
        path.write_text("\n".join(lines) + "\n")
        self.reseal_clock()
        self.refused("W1 PTS disagrees with retained clock")

    def test_removed_repeat_refuses_even_with_resealed_ranges(self):
        path = self.source / "kept.tsv"
        rows = [line.split() for line in path.read_text().splitlines()]
        del rows[1]
        path.write_text("".join(f"{i} {' '.join(row[1:])}\n" for i, row in enumerate(rows)))
        path = self.source / "pixels.framehash"
        lines = path.read_text().splitlines()
        data_rows = [i for i, line in enumerate(lines) if not line.startswith("#")]
        first_pixel, repeat_pixel = (lines[i].rsplit(",", 1)[-1] for i in data_rows[:2])
        self.assertEqual(first_pixel, repeat_pixel)
        del lines[data_rows[1]]
        path.write_text("\n".join(lines) + "\n")
        for cut in self.ranges["cuts"]:
            cut["first"] = max(0, cut["first"] - 1)
            cut["stop"] -= 1
        self.reseal_clock()
        self.refused("cut range, W1 and GUI occurrence counts disagree")

    def test_swapped_gui_reports_refuse_with_original_and_substituted_pins(self):
        first, second = (self.source / cut / REPORT for cut in CUTS[:2])
        a, b = first.read_bytes(), second.read_bytes()
        first.write_bytes(b)
        second.write_bytes(a)
        self.refused("digest mismatch for segmentation.json")
        self.ranges["cuts"][0]["segmentation_sha256"] = digest(b)
        self.ranges["cuts"][1]["segmentation_sha256"] = digest(a)
        self.seal_ranges()
        self.refused("fixture scope pin mismatch")

    def test_requires_parent_timing_and_an_independent_range_pin(self):
        self.cut_ranges.write_bytes(self.cut_ranges.read_bytes() + b"\n")
        self.refused("digest mismatch for cut-ranges.json")
        self.seal_ranges()
        (self.source / "parent.tsv").unlink()
        self.refused("parent.tsv")
        del self.ranges["clock"]["parent.tsv"]
        self.seal_ranges()
        self.refused("missing parent clock pins")

    def test_no_input_symlinks(self):
        artifact = next((self.source / CUTS[1] / "w1/artifacts").glob("*.png"))
        for path in (self.cut_ranges, self.source / "parent.tsv", self.source / CUTS[1],
                     self.source / CUTS[1] / REPORT, artifact):
            with self.subTest(path=path):
                moved = path.with_name(path.name + ".real")
                path.rename(moved)
                path.symlink_to(moved)
                try:
                    self.refused(path.name)
                finally:
                    path.unlink()
                    moved.rename(path)

    def test_requires_fixture_scope_and_uncommitted_cut(self):
        cut = self.source / CUTS[1]
        (cut / MANIFEST).write_bytes((BANK / CUTS[1] / MANIFEST).read_bytes())
        self.refused("cut already has segment.json")
        (cut / MANIFEST).unlink()
        (cut / "w1/ui-state-fixture.json").unlink()
        self.refused("ui-state-fixture.json")

    def test_existing_bank_is_never_replaced(self):
        receipt = self.success(self.compose())
        original_pins = (self.bank / "pins.json").read_bytes()
        result = self.compose()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("output bank already exists", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual((self.bank / "pins.json").read_bytes(), original_pins)
        self.assertEqual(read_json(self.bank / "pins.json"), receipt)

    def test_empty_destination_created_at_publication_is_never_replaced(self):
        original = None

        def with_collision(rename):
            def rename_after_collision(staged, destination):
                nonlocal original
                self.assertEqual(destination, self.bank)
                self.assertTrue((staged / "pins.json").is_file())
                destination.mkdir()
                original = destination.stat()
                return rename(staged, destination)

            return rename_after_collision

        args = [str(self.source), "--cut-ranges", str(self.cut_ranges), "--pin", self.pin,
                "--out", str(self.bank)]
        stdout, stderr = StringIO(), StringIO()
        # Inject at the rename boundary for both publication implementations.
        with (patch.object(publication, "_rename_directory", with_collision(publication._rename_directory)),
              patch.object(Path, "rename", with_collision(Path.rename)),
              redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as result):
            raise SystemExit(compose.main(args))

        self.assertEqual(result.exception.code, 1, stderr.getvalue())
        self.assertIn("output bank already exists", stderr.getvalue())
        self.assertEqual(stdout.getvalue(), "")
        self.assertIsNotNone(original)
        self.assertTrue(os.path.samestat(original, self.bank.stat()))
        self.assertEqual(list(self.bank.iterdir()), [])
        self.assertEqual(list(self.scratch.glob(".compose-*")), [])

    def test_live_route_and_live_records_are_parked(self):
        self.refused("LIVE_EXECUTION_PARKED", "--live", code=3)
        self.ranges["origin"] = "live"
        self.seal_ranges()
        self.refused("LIVE_EXECUTION_PARKED", code=3)
        self.ranges["origin"] = "fixture"
        report = self.source / CUTS[1] / REPORT
        candidate = read_json(report)
        candidate["origin"] = "live"
        data = canonical(candidate)
        report.write_bytes(data)
        self.ranges["cuts"][1]["segmentation_sha256"] = digest(data)
        self.seal_ranges()
        self.refused("LIVE_EXECUTION_PARKED", code=3)
