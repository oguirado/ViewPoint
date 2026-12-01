# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen retained Phase 0 evidence through the workflow graph CLI."""

from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from source.records import canonical


SURFACE = Path(__file__).resolve().parents[1]
FIXTURE = SURFACE / "tests/fixtures/lointake"
CUTS = ("cut-0", "cut-1", "cut-2")
PINS = (
    "90e6fe9e16bd2efbb2f79cbf606b2d75d1642c8c746a4d9edc1003a17cb72717",
    "110c6e011618168b3a252d334043f89f7166582ebd404bf4a3e3c13b4d223ef5",
    "39146786ce36d611586ea80fdb6aa5dafeddbf3371950c57f2e70c9e7754697e",
)
GRAPH = "workflow_graph.json"
SCOPE = "w1/ui-state-fixture.json"
REPORT = "gui/segmentation.json"
REPEAT = 1  # cut-local sample that repeats the pixels of sample 0
GENUINE = {
    "schema": "rea.workflow_graph/v1",
    "sha256": "40e16d8a4c69e9bfaac7afe56712f7b76bf5f6fb1307960578c13dd4b22ed949",
    "promotion": False,
}


def read_json(path):
    return json.loads(path.read_bytes())


def file_sha(path):
    return sha256(path.read_bytes()).hexdigest()


def fixture_bytes(root=FIXTURE):
    return {path.relative_to(root): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def changed_files(before, after):
    """Relative paths whose bytes differ between two file maps."""
    return {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}


def kept_clock(inputs):
    """Retained clock rows keyed by original parent ordinal: number, original PTS and time base."""
    return {int(parent): (int(number), int(pts), base) for number, parent, pts, base in
            (line.split() for line in inputs[Path("kept.tsv")].decode("ascii").splitlines())}


def retained_pixels(inputs):
    """BGRA digests of the retained frames in kept-clock order."""
    return [row.rsplit(",", 1)[-1].strip()
            for row in inputs[Path("pixels.framehash")].decode("ascii").splitlines()
            if not row.startswith("#")]


def time_base(sample):
    """The retained clock spelling of a sample's rational time base."""
    return f'{sample["time_base"]["numerator"]}/{sample["time_base"]["denominator"]}'


def shift_pts(manifest):
    """Claim the repeated occurrence one tick later, on identical pixels."""
    manifest["samples"][REPEAT]["pts"] += 1


def drop_repeat(manifest):
    """Omit the repeated occurrence while its W1 frame and clock row stay in the bank."""
    del manifest["samples"][REPEAT]


def relocated(report_sha):
    """Point a cut manifest's inventory locator at a given report digest."""
    def relocate(manifest):
        manifest["inventory"] = f"af://sha256/{report_sha}"
    return relocate


class CommittedIntakeTests(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(TemporaryDirectory(dir=SURFACE)))
        self.out = self.scratch / "graph"

    def graph_cli(self, *flags, root=FIXTURE, pins=PINS):
        manifests = [root / cut / "segment.json" for cut in CUTS]
        pin_args = [arg for pin in pins for arg in ("--pin", pin)]
        return subprocess.run(
            [sys.executable, "-B", "-m", "workflow_graph", *manifests,
             *pin_args, "--out", self.out, *flags],
            cwd=SURFACE.parent, text=True, capture_output=True, timeout=30,
        )

    def require_refusal(self, result, error, code=1):
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertIn(error, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertFalse(self.out.exists())

    def require_semantic_refusal(self, result, reason):
        """Name the broken claim exactly; a carrier digest refusal is not this refusal."""
        self.require_refusal(result, reason)
        self.assertEqual(result.stderr, f"workflow graph refused: {reason}\n")

    def copy_fixture(self):
        """Copy the bank into a fresh TemporaryDirectory and return its root."""
        root = Path(self.enterContext(TemporaryDirectory(dir=SURFACE)))
        return shutil.copytree(FIXTURE, root / "bank")

    def fresh_out(self):
        """Give the next CLI call a destination of its own that does not exist yet."""
        self.out = Path(self.enterContext(TemporaryDirectory(dir=SURFACE))) / "graph"

    def repin(self, path, manifest):
        path.write_bytes(canonical(manifest))
        return file_sha(path)

    @staticmethod
    def pins_for(*replacements):
        """PINS with each (cut, pin) replacement applied, in cut order."""
        pins = dict(zip(CUTS, PINS, strict=True))
        pins.update(replacements)
        return [pins[cut] for cut in CUTS]

    def reseat(self, root, cut, change):
        """Change one claim of a copied cut manifest and return its recomputed outer pin."""
        path = root / cut / "segment.json"
        manifest = read_json(path)
        change(manifest)
        return self.repin(path, manifest)

    def forged(self, root, cut, change, rebind):
        """Reseat one cut manifest; publish with its recomputed pin or the stale genuine one."""
        pins = self.pins_for((cut, self.reseat(root, cut, change)))
        return pins if rebind else list(PINS)

    def swapped(self, root, first, second, rebind):
        """Exchange two sealed segmentation reports; rebind or keep both inventory locators."""
        reports = [root / cut / REPORT for cut in (first, second)]
        genuine = [file_sha(path) for path in reports]
        for path, data in zip(reports, (reports[1].read_bytes(), reports[0].read_bytes())):
            path.write_bytes(data)
        if not rebind:
            return list(PINS)
        return self.pins_for(*[(cut, self.reseat(root, cut, relocated(report_sha)))
                               for cut, report_sha in zip((first, second), genuine[::-1])])

    def assert_carriers_bound(self, root, pins):
        """Outer manifest pins, inventory locators and clock digests all match the copied bank."""
        for cut, pin in zip(CUTS, pins, strict=True):
            path = root / cut / "segment.json"
            manifest = read_json(path)
            self.assertEqual(file_sha(path), pin)
            self.assertEqual(manifest["inventory"], f"af://sha256/{file_sha(root / cut / REPORT)}")
            for name, clock_pin in manifest["clock"].items():
                self.assertEqual(file_sha(root / name), clock_pin)

    def reopen_genuine(self, inputs):
        """Publish and then reopen the committed bank again in separate fresh processes."""
        self.fresh_out()
        publication = self.graph_cli()
        self.assertEqual(publication.returncode, 0, publication.stderr)
        self.assertEqual(json.loads(publication.stdout), GENUINE)
        published = (self.out / GRAPH).read_bytes()
        self.assertEqual(sha256(published).hexdigest(), GENUINE["sha256"])
        replay = self.graph_cli("--self-check")
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertEqual(json.loads(replay.stdout), GENUINE)
        self.assertEqual((self.out / GRAPH).read_bytes(), published)
        self.assertEqual(fixture_bytes(), inputs)

    def assert_private(self, record, origin):
        self.assertEqual(record["origin"], origin)
        self.assertEqual(record["visibility"], "private")
        self.assertIs(record["promotion"], False)

    def test_committed_graph_reopens_without_writes(self):
        inputs = fixture_bytes()
        self.assertEqual(tuple(file_sha(FIXTURE / cut / "segment.json") for cut in CUTS), PINS)
        publication = self.graph_cli()
        self.assertEqual(publication.returncode, 0, publication.stderr)
        graph_path = self.out / GRAPH
        graph_bytes = graph_path.read_bytes()
        graph = json.loads(graph_bytes)
        terminal = {"schema": "rea.workflow_graph/v1", "sha256": sha256(graph_bytes).hexdigest(),
                    "promotion": False}
        self.assertEqual(json.loads(publication.stdout), terminal)
        self.assertEqual(graph["schema"], terminal["schema"])
        self.assert_private(graph, "private")
        self.assertEqual(graph["profile"], "offline_fixture")
        self.assertEqual(fixture_bytes(), inputs)

        before_check = graph_path.stat()
        replay = self.graph_cli("--self-check")
        self.assertEqual(replay.returncode, 0, replay.stderr)
        self.assertEqual(json.loads(replay.stdout), terminal)
        self.assertEqual(graph_path.read_bytes(), graph_bytes)
        after_check = graph_path.stat()
        self.assertEqual((after_check.st_ino, after_check.st_mtime_ns),
                         (before_check.st_ino, before_check.st_mtime_ns))
        self.assertEqual(fixture_bytes(), inputs)

        occurrences = graph["occurrences"]
        self.assertEqual([row["id"] for row in occurrences], [f"sample-{i}" for i in range(12)])
        self.assertEqual([row["parent_ordinal"] for row in occurrences], list(range(0, 24, 2)))
        self.assertEqual([row["pts"] for row in occurrences],
                         [1000, 1200, 1400, 1600, 1900, 2100, 2300, 2500, 2700, 2900, 3100, 3300])
        self.assertEqual([row["time_base"] for row in occurrences],
                         [{"numerator": 1, "denominator": 1000}] * 12)
        retained = {}

        for ordinal, (cut_id, pin, inventory) in enumerate(zip(
            CUTS, PINS, graph["inventory_reports"], strict=True
        )):
            cut = FIXTURE / cut_id
            manifest = read_json(cut / "segment.json")
            report_path = cut / "gui/segmentation.json"
            scope_path = cut / "w1/ui-state-fixture.json"
            scope = read_json(scope_path)
            report = read_json(report_path)
            for record in (manifest, scope, report):
                self.assert_private(record, "fixture")
            self.assertEqual(manifest["schema"], "vp.live_observe.segment/v1")
            self.assertEqual((manifest["session"], manifest["epoch"], manifest["ordinal"]),
                             ("lointake-synthetic", 0, ordinal))
            self.assertEqual(scope["masks"], [[16, 12, 8, 8]])
            self.assertEqual(report["schema"], "rea.segmentation/v1")
            self.assertEqual(report["fixture_scope_sha256"], file_sha(scope_path))
            self.assertIsNone(report["ocr"]["engine"])
            self.assertEqual(report["ocr"]["reason"], "tessdata_absent")
            ref = f"af://sha256/{file_sha(report_path)}"
            self.assertEqual(manifest["inventory"], ref)
            self.assertEqual(graph["inventories"][ordinal], [cut_id, ref])
            self.assertEqual(inventory, {"segment": cut_id, "manifest_sha256": pin, "ref": ref,
                                         "report": report})
            retained[cut_id] = report

            cut_sha = file_sha(cut / "cut.mkv")
            video_source = read_json(cut / "w1/video_source.json")
            self.assertEqual(video_source["provenance"]["video_sha256"], cut_sha)
            start = ordinal * 4
            for index, (occurrence, frame) in enumerate(zip(
                occurrences[start:start + 4], report["frames"], strict=True
            )):
                self.assertEqual(occurrence["witness"], {"segment": cut_id, "frame": index})
                png = frame["source"]["png_sha256"]
                self.assertEqual(occurrence["frame_sha256"], png)
                self.assertEqual(file_sha(cut / "w1/artifacts" / f"{png}.png"), png)

        pixels = [row.rsplit(",", 1)[-1].strip()
                  for row in (FIXTURE / "pixels.framehash").read_text().splitlines()
                  if not row.startswith("#")]
        repeated = (0, 1, 6, 7, 10, 11)
        self.assertEqual({pixels[i] for i in repeated},
                         {"ba9b1976b6426ce363caa59187235c48b80043ac4ef60e5da6a4e04248c273d0"})
        common_state = occurrences[0]["state"]
        node = next(node for node in graph["nodes"] if node["id"] == common_state)
        self.assertEqual(node["occurrences"], [f"sample-{i}" for i in repeated])
        self.assertEqual({occurrences[i]["frame_sha256"] for i in repeated},
                         {occurrences[0]["frame_sha256"]})

        edges = graph["transitions"]
        self.assertEqual([(edge["before"], edge["after"]) for edge in edges],
                         [("sample-1", "sample-2"), ("sample-5", "sample-6"),
                          ("sample-7", "sample-8"), ("sample-9", "sample-10")])
        self.assertEqual([edge["action"] for edge in edges], ["unknown"] * 4)
        edge = edges[1]
        self.assertEqual(edge["kind"], "inventory_boundary")
        self.assertEqual(edge["witness"], {
            "before": {"segment": "cut-1", "frame": 1},
            "after": {"segment": "cut-1", "frame": 2},
            "before_sha256": occurrences[5]["frame_sha256"],
            "after_sha256": occurrences[6]["frame_sha256"],
            "inventory_boundary_sha256": sha256(canonical(retained["cut-1"]["boundaries"][0])).hexdigest(),
        })
        self.assertEqual(edges[2]["scope"], "between_cuts")
        self.assertEqual(graph["starts_or_gaps"], ["sample-0", "sample-4"])
        self.assertIsNone(occurrences[4]["prev"])
        self.assertNotEqual(occurrences[3]["state"], occurrences[4]["state"])

    def test_wrong_external_pin_refuses_publication(self):
        self.require_refusal(self.graph_cli(pins=(PINS[1], *PINS[1:])),
                             "digest mismatch for segment.json")

    def test_swapped_cut_w1_refuses_publication(self):
        root = self.copy_fixture()
        first, second = (root / cut / "w1" for cut in CUTS[:2])
        scope = "ui-state-fixture.json"
        self.assertNotEqual(file_sha(first / scope), file_sha(second / scope))
        parked = first.rename(self.scratch / "w1")
        second.rename(first)
        parked.rename(second)
        self.require_refusal(self.graph_cli(root=root), "fixture scope pin mismatch")

    def test_resealed_predecessor_across_sampling_gap_refuses_publication(self):
        root = self.copy_fixture()
        path = root / "cut-1/segment.json"
        manifest = read_json(path)
        manifest["samples"][0]["prev"] = "sample-3"
        self.require_refusal(self.graph_cli(root=root, pins=(PINS[0], self.repin(path, manifest), PINS[2])),
                             "predecessor crosses an evidence gap")

    def test_resealed_wrong_pixel_checksum_refuses_publication(self):
        root = self.copy_fixture()
        path = root / "pixels.framehash"
        rows = path.read_bytes().splitlines(keepends=True)
        fields, _ = rows[-1].rsplit(b",", 1)
        rows[-1] = fields + b", " + b"0" * 64 + b"\n"
        path.write_bytes(b"".join(rows))
        pins = []
        for cut in CUTS:
            manifest_path = root / cut / "segment.json"
            manifest = read_json(manifest_path)
            manifest["clock"][path.name] = file_sha(path)
            pins.append(self.repin(manifest_path, manifest))
        self.require_refusal(self.graph_cli(root=root, pins=pins), "retained pixel witness mismatch")

    def test_live_flag_and_resealed_live_origin_refuse_publication(self):
        self.require_refusal(self.graph_cli("--live"), "LIVE_EXECUTION_PARKED", code=3)
        root = self.copy_fixture()
        path = root / "cut-0/segment.json"
        manifest = read_json(path)
        manifest["origin"] = "live"
        self.require_refusal(self.graph_cli(root=root, pins=(self.repin(path, manifest), *PINS[1:])),
                             "LIVE_EXECUTION_PARKED")

    def test_shifted_pts_on_identical_pixels_refuses_publication(self):
        inputs = fixture_bytes()
        rows, pixels = kept_clock(inputs), retained_pixels(inputs)
        for cut in CUTS:
            with self.subTest(cut=cut):
                root = self.copy_fixture()
                genuine = read_json(root / cut / "segment.json")
                first, shifted = genuine["samples"][0], genuine["samples"][REPEAT]
                self.assertEqual(pixels[rows[shifted["parent_ordinal"]][0]],
                                 pixels[rows[first["parent_ordinal"]][0]])
                pins = self.forged(root, cut, shift_pts, rebind=True)
                altered = read_json(root / cut / "segment.json")
                self.assertEqual(altered["samples"][REPEAT]["pts"], shifted["pts"] + 1)
                altered["samples"][REPEAT]["pts"] = shifted["pts"]
                self.assertEqual(altered, genuine)
                self.assertEqual(changed_files(inputs, fixture_bytes(root)), {Path(cut) / "segment.json"})
                self.assert_carriers_bound(root, pins)
                self.fresh_out()
                self.require_semantic_refusal(
                    self.graph_cli(root=root, pins=pins), "original PTS or retained ordinal mismatch")
        self.reopen_genuine(inputs)

    def test_removed_repeated_occurrence_refuses_publication(self):
        inputs = fixture_bytes()
        rows, pixels = kept_clock(inputs), retained_pixels(inputs)
        for cut in CUTS:
            with self.subTest(cut=cut):
                root = self.copy_fixture()
                genuine = read_json(root / cut / "segment.json")
                dropped = genuine["samples"][REPEAT]
                report = read_json(root / cut / REPORT)
                self.assertEqual(report["frames"][REPEAT]["source"]["duplicate_of"], 0)
                self.assertEqual(len(read_json(root / cut / "w1/frames.json")), len(genuine["samples"]))
                number, pts, base = rows[dropped["parent_ordinal"]]
                self.assertEqual((pts, base), (dropped["pts"], time_base(dropped)))
                self.assertLess(number, len(pixels))
                pins = self.forged(root, cut, drop_repeat, rebind=True)
                altered = read_json(root / cut / "segment.json")
                altered["samples"].insert(REPEAT, dropped)
                self.assertEqual(altered, genuine)
                self.assertEqual(changed_files(inputs, fixture_bytes(root)), {Path(cut) / "segment.json"})
                self.assert_carriers_bound(root, pins)
                self.fresh_out()
                self.require_semantic_refusal(
                    self.graph_cli(root=root, pins=pins), "incomplete cut inventory")
        self.reopen_genuine(inputs)

    def test_swapped_segmentation_report_with_genuine_pin_refuses_publication(self):
        inputs = fixture_bytes()
        for first, second in combinations(CUTS, 2):
            with self.subTest(first=first, second=second):
                root = self.copy_fixture()
                scopes = [file_sha(root / cut / SCOPE) for cut in (first, second)]
                self.assertNotEqual(*scopes)
                for cut, scope in zip((first, second), scopes):
                    self.assertEqual(read_json(root / cut / REPORT)["fixture_scope_sha256"], scope)
                pins = self.swapped(root, first, second, rebind=True)
                for cut, other in ((first, second), (second, first)):
                    report_sha = file_sha(FIXTURE / other / REPORT)
                    self.assertEqual(file_sha(root / cut / REPORT), report_sha)
                    self.assertEqual(read_json(root / cut / REPORT)["fixture_scope_sha256"],
                                     file_sha(FIXTURE / other / SCOPE))
                    self.assertEqual(read_json(root / cut / "segment.json")["inventory"],
                                     f"af://sha256/{report_sha}")
                self.assertEqual(changed_files(inputs, fixture_bytes(root)),
                                 {Path(cut) / name for cut in (first, second)
                                  for name in ("segment.json", REPORT)})
                self.assert_carriers_bound(root, pins)
                self.fresh_out()
                self.require_semantic_refusal(
                    self.graph_cli(root=root, pins=pins), "fixture scope pin mismatch")
        self.reopen_genuine(inputs)

    def test_carrier_digest_refusal_fails_a_semantic_assertion(self):
        """Left on stale carriers, the same forgeries refuse on a digest a semantic test rejects."""
        first, second = CUTS[:2]
        forges = (
            ("original PTS or retained ordinal mismatch", "digest mismatch for segment.json",
             lambda root: self.forged(root, first, shift_pts, rebind=False)),
            ("incomplete cut inventory", "digest mismatch for segment.json",
             lambda root: self.forged(root, first, drop_repeat, rebind=False)),
            ("fixture scope pin mismatch", "digest mismatch for segmentation.json",
             lambda root: self.swapped(root, first, second, rebind=False)),
        )
        inputs = fixture_bytes()
        for reason, carrier, forge in forges:
            with self.subTest(reason=reason):
                root = self.copy_fixture()
                self.fresh_out()
                result = self.graph_cli(root=root, pins=forge(root))
                self.require_refusal(result, carrier)
                self.assertNotIn(reason, result.stderr)
                with self.assertRaises(AssertionError):
                    self.require_semantic_refusal(result, reason)
        self.reopen_genuine(inputs)
