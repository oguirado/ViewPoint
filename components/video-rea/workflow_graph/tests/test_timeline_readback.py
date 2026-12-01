# SPDX-License-Identifier: AGPL-3.0-only
"""Compare a delivered graph with the independently frozen Phase 0 timeline."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from test_timeline_annotation import (
    BANK, CUTS, GRAPH, MANIFEST, REPORT, SURFACE, NoProducer, Refused, canonical,
    digest, read_json, reopen, require, require_member, same,
)


ANNOTATION_PIN = "08a3042aefd2ebba3485c9df94ad8d03fe3caecb0e2888091f4ed550fd8ce9c8"
PINS = (
    "90e6fe9e16bd2efbb2f79cbf606b2d75d1642c8c746a4d9edc1003a17cb72717",
    "110c6e011618168b3a252d334043f89f7166582ebd404bf4a3e3c13b4d223ef5",
    "39146786ce36d611586ea80fdb6aa5dafeddbf3371950c57f2e70c9e7754697e",
)
GRAPH_HEADER = {
    "schema": "rea.workflow_graph/v1", "origin": "private", "profile": "offline_fixture",
    "visibility": "private", "promotion": False,
}


def member(record, key, coordinate):
    require_member(record, key, coordinate)
    return record[key]


def fields(found, expected, coordinate):
    for key, value in expected.items():
        where = f"{coordinate}/{key}"
        same(member(found, key, where), value, where)


def ordered(found, expected, coordinate):
    """Check common rows first so a dropped or inserted row names the first shifted row."""
    require(isinstance(found, list), f"{coordinate}: expected an array")
    for index, (row, model) in enumerate(zip(found, expected)):
        where = f"{coordinate}/{index}"
        fields(row, model, where)
        same(row, model, where)
    same(len(found), len(expected), f"{coordinate}/{min(len(found), len(expected))}")


def screens_and_inventory(graph, annotation, bank, root):
    reports = []
    inventories = []
    delivered = member(graph, "inventory_reports", f"{root}/inventory_reports")
    require(isinstance(delivered, list), f"{root}/inventory_reports: expected an array")
    same(len(delivered), len(CUTS), f"{root}/inventory_reports")
    for cut, (name, pin, item) in enumerate(zip(CUTS, PINS, delivered, strict=True)):
        where = f"{root}/inventory_reports/{cut}"
        same(annotation["sources"][f"{name}/{MANIFEST}"], pin, f"timeline.json#/sources/{name}~1{MANIFEST}")
        relative = f"{name}/{REPORT}"
        data = (bank / relative).read_bytes()
        report_pin = annotation["sources"][relative]
        same(digest(data), report_pin, f"{relative}#sha256")
        report = json.loads(data)
        ref = f"af://sha256/{report_pin}"
        inventories.append([name, ref])
        fields(item, {"segment": name, "manifest_sha256": pin, "ref": ref}, where)
        retained = member(item, "report", f"{where}/report")
        frames = member(retained, "frames", f"{where}/report/frames")
        require(isinstance(frames, list), f"{where}/report/frames: expected an array")
        same(len(frames), len(report["frames"]), f"{where}/report/frames")
        for frame, (found, native) in enumerate(zip(frames, report["frames"], strict=True)):
            fields(found, {key: native[key] for key in ("screen", "elements", "surfaces")},
                   f"{where}/report/frames/{frame}")
        reports.append(report)
    same(member(graph, "inventories", f"{root}/inventories"), inventories, f"{root}/inventories")

    nodes = {}
    for occurrence, cut, frame, _, _, pixels, screen in annotation["occurrences"]:
        state = annotation["pixels"][pixels]["state"]
        node = nodes.setdefault(state, {"id": state, "screens": [], "occurrences": []})
        native_screen = reports[cut]["frames"][frame]["screen"]
        node["screens"].append({"segment": CUTS[cut], "screen_id": screen,
                                "sha256": digest(canonical(native_screen))})
        node["occurrences"].append(occurrence)
    found_nodes = member(graph, "nodes", f"{root}/nodes")
    require(isinstance(found_nodes, list), f"{root}/nodes: expected an array")
    same(len(found_nodes), len(nodes), f"{root}/nodes")
    for index, (found, expected) in enumerate(zip(found_nodes, nodes.values(), strict=True)):
        fields(found, {key: expected[key] for key in ("id", "screens")}, f"{root}/nodes/{index}")
    return reports, list(nodes.values())


def expected_occurrences(annotation, reports):
    previous = None
    for occurrence, cut, frame, parent, pts, pixels, screen in annotation["occurrences"]:
        pixel = annotation["pixels"][pixels]
        yield {
            "id": occurrence, "parent_ordinal": parent, "pts": pts, "time_base": annotation["time_base"],
            "frame_sha256": pixel["png"], "state": pixel["state"], "screen_id": screen,
            "screen_sha256": digest(canonical(reports[cut]["frames"][frame]["screen"])),
            "prev": None if occurrence in annotation["starts"] else previous,
            "witness": {"segment": CUTS[cut], "frame": frame},
            "session": annotation["session"], "epoch": annotation["epoch"],
        }
        previous = occurrence


def expected_transitions(annotation, timeline, occurrences):
    for (before, after, _), resolved in zip(annotation["transitions"], timeline["transitions"], strict=True):
        first, second = occurrences[before], occurrences[after]
        witness = {"before": first["witness"], "after": second["witness"],
                   "before_sha256": first["frame_sha256"], "after_sha256": second["frame_sha256"]}
        boundary = resolved["boundary"]
        if boundary is not None:
            witness["inventory_boundary_sha256"] = boundary
        yield {
            "before": first["id"], "after": second["id"], "from": first["state"], "to": second["state"],
            "action": annotation["action"], "scope": resolved["scope"],
            "kind": "inventory_boundary" if boundary is not None else "visual_change",
            "witness": witness, "session": annotation["session"], "epoch": annotation["epoch"],
        }


def readback(path, bank):
    """Open the publication and its native witnesses without running the producer."""
    root = f"{path.name}#"
    graph = read_json(path)
    fields(graph, GRAPH_HEADER, root)

    annotation_bytes = (bank / "timeline.json").read_bytes()
    same(digest(annotation_bytes), ANNOTATION_PIN, "timeline.json#sha256")
    annotation = json.loads(annotation_bytes)
    timeline = reopen(bank, annotation)
    reports, nodes = screens_and_inventory(graph, annotation, bank, root)

    occurrences = list(expected_occurrences(annotation, reports))
    ordered(member(graph, "occurrences", f"{root}/occurrences"), occurrences, f"{root}/occurrences")
    same(graph["nodes"], nodes, f"{root}/nodes")
    for cut, report in enumerate(reports):
        same(graph["inventory_reports"][cut]["report"]["frames"], report["frames"],
             f"{root}/inventory_reports/{cut}/report/frames")

    starts = timeline["starts"]
    same(member(graph, "starts_or_gaps", f"{root}/starts_or_gaps"), starts, f"{root}/starts_or_gaps")
    transitions = list(expected_transitions(annotation, timeline, occurrences))
    ordered(member(graph, "transitions", f"{root}/transitions"), transitions, f"{root}/transitions")
    for cut, report in enumerate(reports):
        same(graph["inventory_reports"][cut]["report"], report, f"{root}/inventory_reports/{cut}/report")
    return {"schema": GRAPH_HEADER["schema"], "occurrences": len(occurrences),
            "starts_or_gaps": starts, "transitions": timeline["transitions"]}


class TimelineReadbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = Path(cls.enterClassContext(TemporaryDirectory(dir=SURFACE)))
        cls.delivered = cls.scratch / "delivered"
        cls.manifests = [BANK / cut / MANIFEST for cut in CUTS]
        cls.manifest_bytes = tuple(path.read_bytes() for path in cls.manifests)
        pin_args = [arg for pin in PINS for arg in ("--pin", pin)]
        cls.publication = cls.cli(*cls.manifests, *pin_args, "--out", cls.delivered)

    @staticmethod
    def cli(*args):
        return subprocess.run([sys.executable, "-B", "-m", "workflow_graph", *args],
                              cwd=SURFACE.parent, capture_output=True, text=True, timeout=30)

    def setUp(self):
        self.assertEqual(tuple(map(digest, self.manifest_bytes)), PINS)
        self.assertEqual(self.publication.returncode, 0, self.publication.stderr)
        self.addCleanup(self.assert_manifests_unchanged)

    def assert_manifests_unchanged(self):
        self.assertEqual(tuple(path.read_bytes() for path in self.manifests), self.manifest_bytes)

    def reader(self, delivered):
        return subprocess.run([sys.executable, "-B", Path(__file__).resolve(), delivered / GRAPH, BANK],
                              cwd=SURFACE.parent, capture_output=True, text=True, timeout=30)

    def copy_delivery(self):
        destination = Path(self.enterContext(TemporaryDirectory(dir=self.scratch))) / "delivered"
        return shutil.copytree(self.delivered, destination)

    def assert_refused(self, delivered, graph, where):
        (delivered / GRAPH).write_bytes(canonical(graph))
        refusal = self.reader(delivered)
        self.assertEqual(refusal.returncode, 1, refusal.stderr)
        self.assertEqual(refusal.stdout, "")
        self.assertEqual(refusal.stderr.partition(": ")[0], f"{GRAPH}#{where}")

    def test_fresh_reader_reopens_delivered_graph_and_native_witnesses(self):
        path = self.delivered / GRAPH
        data = path.read_bytes()
        self.assertEqual(json.loads(self.publication.stdout),
                         {"schema": "rea.workflow_graph/v1", "promotion": False, "sha256": digest(data)})
        result = self.reader(self.delivered)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["occurrences"], 12)
        self.assertEqual(receipt["starts_or_gaps"], ["sample-0", "sample-4"])
        self.assertEqual([(edge["before"], edge["after"]) for edge in receipt["transitions"]],
                         [("sample-1", "sample-2"), ("sample-5", "sample-6"),
                          ("sample-7", "sample-8"), ("sample-9", "sample-10")])
        boundary = receipt["transitions"][1]
        report = read_json(BANK / "cut-1" / REPORT)
        self.assertEqual(boundary["boundary"], digest(canonical(report["boundaries"][0])))
        self.assertEqual(boundary["scope"], "within_cut")
        self.assertEqual([boundary["endpoints"][side]["pts_ms"] for side in ("before", "after")], [200, 400])
        self.assertEqual(path.read_bytes(), data)

    def test_dropped_equal_pixel_repeat_names_first_shifted_occurrence(self):
        delivered = self.copy_delivery()
        graph = read_json(delivered / GRAPH)
        first, repeat = graph["occurrences"][:2]
        self.assertEqual((first["id"], repeat["id"]), ("sample-0", "sample-1"))
        self.assertEqual(first["frame_sha256"], repeat["frame_sha256"])
        del graph["occurrences"][1]
        self.assert_refused(delivered, graph, "/occurrences/1/id")

    def test_repeat_with_neighbor_pts_names_the_pts_coordinate(self):
        delivered = self.copy_delivery()
        graph = read_json(delivered / GRAPH)
        first, repeat = graph["occurrences"][:2]
        self.assertEqual(first["frame_sha256"], repeat["frame_sha256"])
        self.assertNotEqual(first["pts"], repeat["pts"])
        repeat["pts"] = first["pts"]
        self.assert_refused(delivered, graph, "/occurrences/1/pts")

    def test_edge_across_sampling_gap_names_first_shifted_transition(self):
        delivered = self.copy_delivery()
        graph = read_json(delivered / GRAPH)
        first, second = graph["occurrences"][3:5]
        self.assertEqual((first["id"], second["id"]), ("sample-3", "sample-4"))
        edge = graph["transitions"][2].copy()  # an otherwise valid between-cuts visual change
        edge.update({"before": first["id"], "after": second["id"], "from": first["state"], "to": second["state"]})
        edge["witness"] = {"before": first["witness"], "after": second["witness"],
                           "before_sha256": first["frame_sha256"], "after_sha256": second["frame_sha256"]}
        graph["transitions"].insert(1, edge)
        self.assert_refused(delivered, graph, "/transitions/1/before")


def main(path, bank):
    require(not any(name == "workflow_graph" or name.startswith("workflow_graph.") for name in sys.modules),
            "the reader already imported the graph producer")
    sys.meta_path.insert(0, NoProducer())
    try:
        receipt = readback(Path(path), Path(bank))
    except (OSError, Refused, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(receipt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
