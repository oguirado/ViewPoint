# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the fixture transition CLI against the independent Phase 0 timeline.

``TransitionReceiptTests`` reopens ``UNIT_RESULT.json`` as one document: its two
prior records against the git objects that hold them, and its recorded
``COMMITTED_MANIFEST_INTEGRATION`` against a fresh run of the ordinary entry
point on the committed bank. Each receipt comparison is exercised with an
in-memory change of the receipt, so it is shown to refuse and not merely to
accept.
"""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import test_timeline_readback as readback
from test_timeline_annotation import (
    ARTIFACTS, BANK, CUTS, GRAPH, HEX64, MANIFEST, PARKED, REPORT, SURFACE, Refused, canonical,
    digest, read_json, require, same,
)


class TransitionLookupTests(unittest.TestCase):
    cli = staticmethod(readback.TimelineReadbackTests.cli)

    @classmethod
    def setUpClass(cls):
        cls.scratch = Path(cls.enterClassContext(TemporaryDirectory(dir=SURFACE)))
        cls.out = cls.scratch / "graph"
        publication = cls.cli(*cls.args(), "--out", cls.out)
        if publication.returncode:
            raise AssertionError(publication.stderr)
        cls.graph_path = cls.out / GRAPH
        cls.graph_bytes = cls.graph_path.read_bytes()
        cls.oracle = readback.readback(cls.graph_path, BANK)
        cls.annotation = read_json(BANK / "timeline.json")
        cls.rows = {row[0]: row for row in cls.annotation["occurrences"]}

    @staticmethod
    def args(bank=BANK, pins=readback.PINS):
        return [bank / cut / MANIFEST for cut in CUTS] + [arg for pin in pins for arg in ("--pin", pin)]

    def setUp(self):
        self.addCleanup(self.assert_delivery_unchanged)

    def assert_delivery_unchanged(self):
        self.assertEqual(list(self.out.iterdir()), [self.graph_path])
        self.assertEqual(self.graph_path.read_bytes(), self.graph_bytes)

    def lookup(self, before, after, *, out=None, inputs=None, flags=()):
        return self.cli(*(self.args() if inputs is None else inputs), "--out",
                        self.out if out is None else out, "--transition", before, after, *flags)

    def assert_refused(self, result, diagnostic, status=1):
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(diagnostic, result.stderr)

    def read_lookup(self, edge):
        result = self.lookup(edge["before"], edge["after"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["origin"], "fixture")
        self.assertEqual(receipt["visibility"], "private")
        self.assertIs(receipt["promotion"], False)
        self.assertEqual(receipt["graph_sha256"], digest(self.graph_bytes))
        transition = receipt["transition"]
        self.assertEqual([transition["before"], transition["after"]], [edge["before"], edge["after"]])
        self.assertEqual(transition["scope"], edge["scope"])
        self.assertEqual(transition["action"], self.annotation["action"])
        self.assertEqual(set(receipt["witnesses"]), {"before", "after"})
        return receipt

    def assert_witness(self, witness, occurrence):
        _, cut, index, parent, pts, pixels, screen_id = self.rows[occurrence]
        relative = f"{CUTS[cut]}/{REPORT}"
        report_path = BANK / relative
        report_pin = self.annotation["sources"][relative]
        report_bytes = report_path.read_bytes()
        self.assertEqual(digest(report_bytes), report_pin)
        frame = json.loads(report_bytes)["frames"][index]
        png_sha = self.annotation["pixels"][pixels]["png"]
        png_path = BANK / CUTS[cut] / ARTIFACTS / f"{png_sha}.png"
        self.assertEqual(witness["png"], {"path": str(png_path), "sha256": png_sha})
        self.assertEqual(digest(Path(witness["png"]["path"]).read_bytes()), png_sha)
        self.assertEqual(witness["inventory"], {
            "path": str(report_path), "ref": f"af://sha256/{report_pin}", "pointer": f"/frames/{index}",
        })
        self.assertEqual(witness["manifest"], {
            "path": str(BANK / CUTS[cut] / MANIFEST), "sha256": readback.PINS[cut],
        })
        row = witness["occurrence"]
        self.assertEqual(row["id"], occurrence)
        self.assertEqual(row["frame_sha256"], png_sha)
        self.assertEqual(row["witness"], {"segment": CUTS[cut], "frame": index})
        self.assertIs(type(row["parent_ordinal"]), int)
        self.assertEqual(row["parent_ordinal"], parent)
        self.assertIs(type(row["pts"]), int)
        self.assertEqual(row["pts"], pts)
        self.assertEqual(canonical(row["time_base"]), canonical(self.annotation["time_base"]))
        for key in ("screen", "elements", "surfaces"):
            self.assertEqual(witness[key], frame[key])
        self.assertEqual(witness["screen"]["screen_id"], screen_id)
        self.assertEqual(witness["ocr_reason"], self.annotation["ocr"]["reason"])
        self.assertIn(witness["ocr_reason"], witness["screen"]["degraded_reasons"])
        return frame["source"]

    def test_cut_one_boundary_reopens_each_verified_endpoint(self):
        edge = next(row for row in self.oracle["transitions"]
                    if (row["before"], row["after"]) == ("sample-5", "sample-6"))
        receipt = self.read_lookup(edge)
        path = BANK / "cut-1" / REPORT
        boundary = receipt["boundary"]
        self.assertEqual(boundary["path"], str(path))
        self.assertEqual(boundary["pointer"], "/boundaries/0")
        self.assertEqual(boundary["sha256"], edge["boundary"])
        native = read_json(path)["boundaries"][0]
        self.assertEqual(boundary["record"], native)
        self.assertEqual(digest(canonical(native)), edge["boundary"])
        for side in ("before", "after"):
            with self.subTest(side=side):
                source = self.assert_witness(receipt["witnesses"][side], edge[side])
                self.assertEqual(source, native[side])
                self.assertEqual(source["provenance"], native["transition"][side])
                for key in ("frame_index", "pts_ms", "frame_sha256"):
                    self.assertEqual(source["provenance"][key], edge["endpoints"][side][key])

    def test_verified_visual_changes_reopen_without_an_inventory_boundary(self):
        edges = [row for row in self.oracle["transitions"] if row["boundary"] is None]
        self.assertEqual([(row["before"], row["after"]) for row in edges],
                         [("sample-1", "sample-2"), ("sample-7", "sample-8"), ("sample-9", "sample-10")])
        for edge in edges:
            with self.subTest(before=edge["before"], after=edge["after"]):
                receipt = self.read_lookup(edge)
                self.assertIsNone(receipt["boundary"])
                for side in ("before", "after"):
                    self.assert_witness(receipt["witnesses"][side], edge[side])

    def test_equal_pixels_cannot_select_a_different_occurrence(self):
        repeated, before = (self.rows[occurrence] for occurrence in ("sample-4", "sample-5"))
        self.assertEqual(repeated[5], before[5])
        self.assertNotEqual(repeated[2:5], before[2:5])
        for first, second in (("sample-4", "sample-6"), ("sample-6", "sample-5")):
            with self.subTest(first=first, second=second):
                self.assert_refused(self.lookup(first, second), "no verified transition for")

    def test_equal_pixel_coordinate_substitution_in_the_delivered_edge_refuses(self):
        out = self.scratch / "substituted"
        out.mkdir()
        graph = json.loads(self.graph_bytes)
        repeated, before = graph["occurrences"][4:6]
        self.assertEqual((repeated["id"], before["id"]), ("sample-4", "sample-5"))
        self.assertEqual(repeated["frame_sha256"], before["frame_sha256"])
        edge = next(edge for edge in graph["transitions"] if edge["before"] == before["id"])
        self.assertEqual(edge["witness"]["before"], before["witness"])
        edge["witness"]["before"] = repeated["witness"]
        substituted = canonical(graph)
        (out / GRAPH).write_bytes(substituted)
        self.assert_refused(self.lookup("sample-5", "sample-6", out=out), "disagrees with replay")
        self.assertEqual((out / GRAPH).read_bytes(), substituted)
        self.assertEqual(list(out.iterdir()), [out / GRAPH])

    def test_resealed_boundary_with_equal_pixel_neighbor_refuses(self):
        bank = shutil.copytree(BANK, self.scratch / "resealed")
        cut = bank / "cut-1"
        path = cut / REPORT
        report = read_json(path)
        boundary = report["boundaries"][0]
        repeated, before = (frame["source"] for frame in report["frames"][:2])
        self.assertEqual(boundary["before"], before)
        self.assertEqual(repeated["png_sha256"], before["png_sha256"])
        boundary["before"] = repeated
        boundary["transition"]["before"] = repeated["provenance"]
        report_bytes = canonical(report)
        path.write_bytes(report_bytes)
        manifest = read_json(cut / MANIFEST)
        manifest["inventory"] = f"af://sha256/{digest(report_bytes)}"
        manifest_bytes = canonical(manifest)
        (cut / MANIFEST).write_bytes(manifest_bytes)
        inputs = self.args(bank, (readback.PINS[0], digest(manifest_bytes), readback.PINS[2]))
        self.assert_refused(self.lookup("sample-5", "sample-6", inputs=inputs),
                            "fixture report disagrees with replay")

    def test_gap_refuses_without_emitting_a_pair(self):
        gap = self.annotation["gap"]
        before, after = (self.annotation["occurrences"][gap[side]][0] for side in ("before", "after"))
        self.assertEqual((before, after), ("sample-3", "sample-4"))
        self.assertIn(after, self.oracle["starts_or_gaps"])
        self.assert_refused(self.lookup(before, after), "no verified transition for")

    def test_live_flag_and_repinned_live_origin_refuse(self):
        self.assert_refused(self.lookup("sample-5", "sample-6", flags=("--live",)), PARKED, status=3)
        manifest = read_json(BANK / "cut-1" / MANIFEST)
        manifest["origin"] = "live"
        data = canonical(manifest)
        candidate = self.scratch / MANIFEST
        candidate.write_bytes(data)
        inputs = [candidate, "--pin", digest(data)]
        self.assert_refused(self.lookup("sample-5", "sample-6", inputs=inputs), PARKED)


RECEIPT = SURFACE / "UNIT_RESULT.json"
REPO = SURFACE.parents[2]
B9_UNIT = "LOINTAKE_TRANSITION_RECEIPTS_B9"
B10_UNIT = "LOINTAKE_OCCURRENCE_INVENTORY_B10"
B11_UNIT = "LOINTAKE_SELECTABLE_TIMELINE_B11"
B7_UNIT, B8_UNIT = "LOINTAKE_TIMELINE_READBACK_B7", "LOINTAKE_TRANSITION_WITNESSES_B8"
# unit -> the commit holding its accepted receipt, the git blob id of that receipt and the SHA-256 of its bytes.
ACCEPTED = {
    B7_UNIT: ("00beb18a7eb456255569e33233a5c5582a2609a5", "52f5b78eb41eec7446a90d423e9be8f3f10dd0e6",
              "16be149cbbe8b90f195fb0ad775aed0279d00e76d615d965d6225b40bab6fdd1"),
    B8_UNIT: ("17792966c3682bd24552d476b443c5629da0207f", "5e8385d12c4bf9b2372c99d936d0cb28350f1121",
              "5ee427ae8fc2a222c66b031e757a01b8df675d4841264387fe16b7e0bec0d23b"),
}
B7_ORACLES = ("fixture_pins", "independent_readback", "publication", "scoped_suite")
B7_NEGATIVES = ("dropped_equal_pixel_repeat", "edge_across_gap", "live_refusal", "manifest_integrity",
                "neighbor_pts")
B8_ORACLES = ("cut_boundary", "entry_points", "fixture_pins", "visual_changes")
B8_NEGATIVES = ("equal_pixel_occurrences", "gap", "live")
# B7 is carried verbatim. B8 keeps its measured candidate result; only these members differ from its git object.
AMENDMENTS = {B7_UNIT: (), B8_UNIT: ("oracles/scoped_suite", "baseline_run_receipt")}
B8_CANDIDATE = "PASS. 68 tests passed in 17.881 s [MEASURED]."
B8_BASELINE_CLAIM = ("All 7 new test methods failed on the accepted baseline before implementation "
                     "[MEASURED].")
B8_BASELINE_RUN_RECEIPT = {
    "status": "RECOVERED",
    "claim_not_carried": (
        "All 7 new test methods failed on the accepted baseline before implementation [MEASURED]."),
    "original_run": (
        "E/night-1125/u/LOINTAKE_TRANSITION_WITNESSES_B8/slots/slot_001.json, SHA-256 "
        "284cefc8a4236ef106dfe0ee4e1fca9d7b63a49e20a4033766d1ed5c507a3822, JSON list item 92 (zero-based): exit 1, "
        "Ran 61 tests in 15.257s, FAILED (errors=1), ERROR: setUpClass "
        "(test_transition_lookup.TransitionLookupTests). The seven methods did not run one by one, so B8's sentence "
        "is not carried as a measured fact."),
    "fresh_contrast": (
        "E/night-1125/u/LOINTAKE_TRANSITION_WITNESSES_B8-fix/slots/slot_001.json, SHA-256 "
        "9a856155209a901c1d7e939a4c20c0e571f9befe4ea403ca68c17bec2f17bcce, JSON list item 53 (zero-based): exit 0. "
        "7 B8 test methods failed on the accepted B7 entry point "
        "00beb18a7:components/video-rea/workflow_graph/__main__.py, SHA-256 "
        "34b64fa1ee951e0f9595760f1d23791cb5d0705c1daa9598773c005dee6b989c, with 10 assertion failures and 0 errors."),
    "b9_repeat": {
        "method": (
            "The fix-round script, run again at 68a6d66e8 inside the systemd scope and namespace of "
            "tests/run_scoped.sh with the committed test module."),
        "output": [
            "7 B8 test methods failed on the accepted B7 entry point, with 10 assertion failures and 0 errors.",
            "10 transition probes exited 2 with empty stdout and unrecognized arguments: --transition.",
            "Accepted B7 entry point SHA-256 34b64fa1ee951e0f9595760f1d23791cb5d0705c1daa9598773c005dee6b989c",
            "HEAD 68a6d66e82cbbae70caf9151ba0c363b52b9b232",
            "test_cut_one_boundary_reopens_each_verified_endpoint",
            "test_equal_pixel_coordinate_substitution_in_the_delivered_edge_refuses",
            "test_equal_pixels_cannot_select_a_different_occurrence",
            "test_gap_refuses_without_emitting_a_pair",
            "test_live_flag_and_repinned_live_origin_refuse",
            "test_resealed_boundary_with_equal_pixel_neighbor_refuses",
            "test_verified_visual_changes_reopen_without_an_inventory_boundary",
        ],
        "output_sha256": "e0f91f3c05d6c068b33ef0ac5375fde1bb13314f968d6d57aeb340d6de82527a",
    },
    "harness_capture": (
        "AUSENTE — no inventar: E/night-1125/u/LOINTAKE_TRANSITION_WITNESSES_B8.testout.txt is 0 bytes."),
}
MEMBERS = ("unit", "tests_cmd", "files", "oracles", "negatives", "notes")
TESTS_CMD = ("systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 env -u "
             "RF_V_PUBLIC_EVIDENCE bash components/video-rea/workflow_graph/tests/run_scoped.sh")
FILES = [f"{SURFACE.relative_to(REPO)}/{name}"
         for name in ("tests/test_transition_lookup.py", "UNIT_RESULT.json")]
INTEGRATION = "COMMITTED_MANIFEST_INTEGRATION"
ORACLES = ("baseline_contrast", "fixture_pins", "receipt_history", "scoped_suite", INTEGRATION)
NEGATIVES = ("b7_negative_removed", "b7_oracle_changed", "b8_dropped_or_baseline_claim_restored",
             "equal_pixel_sample4_substitution", "gap_sample3_sample4", "integration_record_changed", "live")
# A record carries no verdict: the compare carries it with both sides (architecture v5, section 8.4).
FACTS = ("origin", "scope", "action", "promotion", "inputs", "graph", "cut_boundary", "refusals")
SIDES = ("verdict", "recorded", "replayed")
# What the entry point answers for the committed bank and for its equal-pixel counterfeits, in lookup order.
REFUSALS = {
    "equal_pixel_lookup": "no verified transition for 'sample-4' -> 'sample-6'",
    "reversed_lookup": "no verified transition for 'sample-6' -> 'sample-5'",
    "substituted_edge_coordinate": "workflow graph disagrees with replay",
    "resealed_boundary_coordinate": "fixture report disagrees with replay",
    "neighbor_pts_manifest": "original PTS or retained ordinal mismatch",
    "changed_manifest_bytes": "digest mismatch for segment.json",
    "gap": "no verified transition for 'sample-3' -> 'sample-4'",
    "live_route": "LIVE_EXECUTION_PARKED",
}
SAMPLE4_SUBSTITUTIONS = tuple(name for name in REFUSALS if name not in ("gap", "live_route"))
MISSING = object()
_ACCEPTED = {}


def git_record(commit):
    """Reopen the accepted receipt at ``commit`` from the object database of this checkout."""
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(REPO), "show",
                             f"{commit}:{RECEIPT.relative_to(REPO)}"], capture_output=True, timeout=30)
    require(result.returncode == 0 and result.stdout,
            f"UNIT_RESULT.json@{commit[:9]}: AUSENTE — no inventar ({result.stderr.decode().strip()})")
    data = result.stdout
    return json.loads(data), digest(data), hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def accepted():
    """Both accepted receipts, each equal to the blob id and digest pinned for its commit."""
    if not _ACCEPTED:
        for unit, (commit, blob, sha256) in ACCEPTED.items():
            record, found_sha256, found_blob = git_record(commit)
            require((found_sha256, found_blob) == (sha256, blob),
                    f"UNIT_RESULT.json@{commit[:9]}: bytes are not the pinned blob {blob}")
            _ACCEPTED[unit] = record
    return _ACCEPTED


def compare_prior(entry, unit, record, where):
    """Refuse unless ``entry`` is the accepted ``record`` at its commit, amended only where B9 declares."""
    _, blob, sha256 = ACCEPTED[unit]
    require(type(entry) is dict, f"{where}: expected one object")
    same(entry.get("commit"), ACCEPTED[unit][0], f"{where}/commit")
    same(entry.get("git_blob"), blob, f"{where}/git_blob")
    same(entry.get("sha256"), sha256, f"{where}/sha256")
    amendments = readback.member(entry, "amendments", where)
    require(type(amendments) is dict, f"{where}/amendments: expected one object")
    same(sorted(amendments), sorted(AMENDMENTS[unit]), f"{where}/amendments")
    expected = deepcopy(record)
    for pointer, value in amendments.items():
        parent, _, leaf = pointer.rpartition("/")
        (expected if parent == "" else expected[parent])[leaf] = deepcopy(value)
    same(readback.member(entry, "record", where), expected, f"{where}/record")


def compare_amendments(amendments, record, where):
    """B8's two overrides are fixed: the candidate result without its baseline sentence, and the recovered receipt."""
    same(record["oracles"]["scoped_suite"], f"{B8_CANDIDATE} {B8_BASELINE_CLAIM}",
         f"{where}/git/oracles/scoped_suite")
    same(amendments["oracles/scoped_suite"], B8_CANDIDATE, f"{where}/amendments/oracles~1scoped_suite")
    same(amendments["baseline_run_receipt"], B8_BASELINE_RUN_RECEIPT,
         f"{where}/amendments/baseline_run_receipt")


def compare_receipt(document, records):
    """Refuse unless ``document`` is one B9 receipt, readable as before, that still carries both records."""
    root = f"{RECEIPT.name}#"
    require(type(document) is dict, f"{root}: expected one JSON object")
    same(document.get("unit"), B9_UNIT, f"{root}/unit")
    same(sorted(document), sorted([*MEMBERS, "prior_receipts"]), root)
    same(document["tests_cmd"], TESTS_CMD, f"{root}/tests_cmd")
    same(document["files"], FILES, f"{root}/files")
    require(type(document["notes"]) is list and document["notes"]
            and all(type(note) is str for note in document["notes"]), f"{root}/notes: expected notes")
    for name in ("oracles", "negatives"):
        require(type(document[name]) is dict, f"{root}/{name}: expected one object")
    same(sorted(document["oracles"]), sorted(ORACLES), f"{root}/oracles")
    same(sorted(document["negatives"]), sorted(NEGATIVES), f"{root}/negatives")
    prior = document["prior_receipts"]
    require(type(prior) is dict, f"{root}/prior_receipts: expected one object per accepted unit")
    same(list(prior), list(ACCEPTED), f"{root}/prior_receipts")
    for unit, record in records.items():
        where = f"{root}/prior_receipts/{unit}"
        compare_prior(prior[unit], unit, record, where)
        if AMENDMENTS[unit]:
            compare_amendments(prior[unit]["amendments"], record, where)


def committed(path):
    return str(Path(path).relative_to(REPO))


def projected(value):
    """A lookup receipt whose bank paths are reduced to ``<bank>``, so its digest survives another checkout."""
    if isinstance(value, dict):
        return {key: projected(item) for key, item in value.items()}
    if isinstance(value, list):
        return [projected(item) for item in value]
    if isinstance(value, str) and value.startswith(f"{BANK}/"):
        return "<bank>" + value[len(str(BANK)):]
    return value


def integration_record(bank, publication, lookup, refusals):
    """What the entry point must reproduce from ``bank``: the inputs, the graph, the cut boundary and every refusal."""
    transition, boundary = lookup["transition"], lookup["boundary"]
    witnesses = {}
    for side in ("before", "after"):
        witness, row = lookup["witnesses"][side], lookup["witnesses"][side]["occurrence"]
        witnesses[side] = {
            "occurrence": row["id"], "segment": row["witness"]["segment"], "frame": row["witness"]["frame"],
            "parent_ordinal": row["parent_ordinal"], "pts": row["pts"], "time_base": row["time_base"],
            "frame_sha256": row["frame_sha256"],
            "manifest": {"path": committed(witness["manifest"]["path"]), "sha256": witness["manifest"]["sha256"]},
            "inventory": {"path": committed(witness["inventory"]["path"]), "ref": witness["inventory"]["ref"],
                          "pointer": witness["inventory"]["pointer"]},
            "screen_id": witness["screen"]["screen_id"],
            "elements": [[element["record"]["kind"], element["record"]["bbox"]] for element in witness["elements"]],
            "ocr_reason": witness["ocr_reason"],
        }
    sources = sorted([*read_json(bank / "timeline.json")["sources"], "timeline.json"])
    return {
        "origin": lookup["origin"], "scope": lookup["origin"], "action": transition["action"],
        "promotion": lookup["promotion"],
        "inputs": {committed(bank / name): f"{digest((bank / name).read_bytes())} [MEASURED]"
                   for name in sources},
        "graph": {"schema": publication["schema"], "sha256": publication["sha256"]},
        "cut_boundary": {
            "before": transition["before"], "after": transition["after"], "action": transition["action"],
            "scope": transition["scope"], "kind": transition["kind"],
            "boundary": {"path": committed(boundary["path"]), "pointer": boundary["pointer"],
                         "sha256": boundary["sha256"]},
            "witnesses": witnesses,
            "lookup_projection_sha256": digest(canonical(projected(lookup))),
        },
        "refusals": refusals,
    }


def compare_integration(record, replayed, where):
    """Refuse at the first fact where the recorded integration departs from the replayed one."""
    require(type(record) is dict, f"{where}: expected one object")
    same(sorted(record), sorted([*FACTS, *SIDES]), where)
    for name in FACTS:
        same(record[name], replayed[name], f"{where}/{name}")
    for name in SIDES:
        require(type(record[name]) is str and record[name], f"{where}/{name}: expected a non-empty string")
    require(record["verdict"].startswith("PASS. "), f"{where}/verdict: {record['verdict']!r}")


def substituted_delivery(source, destination):
    """A copy of the delivery whose sample-5 → sample-6 edge cites the equal-pixel sample-4 coordinate."""
    graph = read_json(source / GRAPH)
    repeated, before = graph["occurrences"][4:6]
    edge = next(edge for edge in graph["transitions"] if edge["before"] == before["id"])
    require(repeated["frame_sha256"] == before["frame_sha256"] and edge["witness"]["before"] == before["witness"],
            "the delivered edge does not join the annotated equal-pixel pair")
    edge["witness"]["before"] = repeated["witness"]
    destination.mkdir()
    (destination / GRAPH).write_bytes(canonical(graph))
    return destination


def seal_manifest(cut):
    """Write the changed report of ``cut`` into its manifest and return the three lookup pins."""
    manifest = read_json(cut / MANIFEST)
    manifest["inventory"] = f"af://sha256/{digest((cut / REPORT).read_bytes())}"
    data = canonical(manifest)
    (cut / MANIFEST).write_bytes(data)
    pins = list(readback.PINS)
    pins[CUTS.index(cut.name)] = digest(data)
    return tuple(pins)


def resealed_bank(source, destination):
    """A copy of the bank whose cut-1 boundary names sample-4, sealed again under a new report and manifest digest."""
    bank = shutil.copytree(source, destination)
    cut = bank / "cut-1"
    report = read_json(cut / REPORT)
    boundary = report["boundaries"][0]
    repeated, before = (frame["source"] for frame in report["frames"][:2])
    require(repeated["png_sha256"] == before["png_sha256"] and boundary["before"] == before,
            "the sealed boundary does not join the annotated equal-pixel pair")
    boundary["before"] = repeated
    boundary["transition"]["before"] = repeated["provenance"]
    (cut / REPORT).write_bytes(canonical(report))
    return bank, seal_manifest(cut)


def retimed_bank(source, destination):
    """A copy of the bank whose cut-1 manifest gives sample-5 the PTS of the equal-pixel sample-4."""
    bank = shutil.copytree(source, destination)
    cut = bank / "cut-1"
    manifest = read_json(cut / MANIFEST)
    first, second = manifest["samples"][:2]
    require((first["id"], second["id"]) == ("sample-4", "sample-5") and first["pts"] != second["pts"],
            "cut-1 does not open with the annotated equal-pixel pair")
    second["pts"] = first["pts"]
    data = canonical(manifest)
    (cut / MANIFEST).write_bytes(data)
    pins = list(readback.PINS)
    pins[1] = digest(data)
    return bank, tuple(pins)


class TransitionReceiptTests(unittest.TestCase):
    """Reopen the receipt history against its git objects and the committed bank through the entry point."""

    cli = staticmethod(readback.TimelineReadbackTests.cli)

    @classmethod
    def setUpClass(cls):
        cls.scratch = Path(cls.enterClassContext(TemporaryDirectory(dir=SURFACE)))
        cls.annotation = read_json(BANK / "timeline.json")
        cls.rows = {row[0]: row for row in cls.annotation["occurrences"]}
        cls.delivery = cls.scratch / "graph"
        cls.publication = cls.cli(*TransitionLookupTests.args(), "--out", cls.delivery)
        if cls.publication.returncode:
            raise AssertionError(cls.publication.stderr)
        cls.graph_path, cls.graph_bytes = cls.delivery / GRAPH, (cls.delivery / GRAPH).read_bytes()
        cls.replayed = integration_record(BANK, json.loads(cls.publication.stdout),
                                          json.loads(cls.lookup("sample-5", "sample-6").stdout), cls.refusals())

    @classmethod
    def lookup(cls, before, after, *, inputs=None, out=None, flags=()):
        args = TransitionLookupTests.args() if inputs is None else inputs
        return cls.cli(*args, "--out", cls.delivery if out is None else out, "--transition", before, after, *flags)

    @classmethod
    def refusals(cls):
        """Ask the entry point for every refusal and keep its exit status, stdout and diagnostic."""
        rows = []

        def refuse(name, fixture, before, after, result, live=False):
            rows.append({"name": name, "fixture": fixture, "before": before, "after": after, "live": live,
                         "exit": result.returncode, "stdout": result.stdout, "diagnostic": result.stderr.strip()})

        pair = ("sample-5", "sample-6")
        refuse("equal_pixel_lookup", "committed", "sample-4", "sample-6", cls.lookup("sample-4", "sample-6"))
        refuse("reversed_lookup", "committed", "sample-6", "sample-5", cls.lookup("sample-6", "sample-5"))
        out = substituted_delivery(cls.delivery, cls.scratch / "substituted")
        refuse("substituted_edge_coordinate", "substituted_edge", *pair, cls.lookup(*pair, out=out))
        bank, pins = resealed_bank(BANK, cls.scratch / "resealed")
        refuse("resealed_boundary_coordinate", "resealed_boundary", *pair,
               cls.lookup(*pair, inputs=TransitionLookupTests.args(bank, pins)))
        bank, pins = retimed_bank(BANK, cls.scratch / "retimed")
        refuse("neighbor_pts_manifest", "neighbor_pts_manifest", *pair,
               cls.lookup(*pair, inputs=TransitionLookupTests.args(bank, pins)))
        refuse("changed_manifest_bytes", "changed_manifest_bytes", *pair,
               cls.lookup(*pair, inputs=TransitionLookupTests.args(bank, readback.PINS)))
        refuse("gap", "committed", "sample-3", "sample-4", cls.lookup("sample-3", "sample-4"))
        refuse("live_route", "committed", *pair, cls.lookup(*pair, flags=("--live",)), live=True)
        return rows

    def setUp(self):
        self.addCleanup(self.assert_delivery_unchanged)

    def assert_delivery_unchanged(self):
        self.assertEqual(list(self.delivery.iterdir()), [self.graph_path])
        self.assertEqual(self.graph_path.read_bytes(), self.graph_bytes)

    def compare(self, document):
        try:
            compare_receipt(document, accepted())
        except Refused as error:
            self.fail(str(error))

    def document(self):
        try:
            document = read_json(RECEIPT)
        except (OSError, ValueError) as error:
            self.fail(f"{RECEIPT.name}: AUSENTE — no inventar ({error})")
        if isinstance(document, dict) and document.get("unit") == B11_UNIT:
            document = document["prior_receipts"][B10_UNIT]["record"]
        if isinstance(document, dict) and document.get("unit") == B10_UNIT:
            document = document["prior_receipts"][B9_UNIT]["record"]
        self.compare(document)
        return document

    def assert_refused(self, document, coordinate):
        with self.assertRaises(Refused) as refused:
            compare_receipt(document, accepted())
        self.assertIn(coordinate, str(refused.exception))

    def integration(self, document):
        where = f"oracles/{INTEGRATION}"
        record = document["oracles"][INTEGRATION]
        try:
            compare_integration(record, self.replayed, where)
        except Refused as error:
            self.fail(str(error))
        return record

    def test_receipt_is_one_consumer_document_with_both_prior_records(self):
        document = self.document()
        self.assertEqual([name for name in document if name != "prior_receipts"], list(MEMBERS))
        self.assertEqual([type(document[name]) for name in ("oracles", "negatives")], [dict, dict])
        # A reader that classifies a UNIT_RESULT.json by its members still sees prose, never a run receipt.
        self.assertTrue({"unit", "oracles"} <= document.keys())
        for unit, (commit, blob, sha256) in ACCEPTED.items():
            with self.subTest(unit=unit):
                entry = document["prior_receipts"][unit]
                self.assertEqual([name for name in entry], ["commit", "git_blob", "sha256", "amendments", "record"])
                self.assertEqual((entry["commit"], entry["git_blob"], entry["sha256"]), (commit, blob, sha256))
                self.assertEqual(entry["record"]["unit"], unit)
        self.assertEqual(list(document["prior_receipts"]), [B7_UNIT, B8_UNIT])

    def test_b7_record_equals_its_git_object_in_every_oracle_and_adverse_case(self):
        record = self.document()["prior_receipts"][B7_UNIT]["record"]
        accepted_b7 = accepted()[B7_UNIT]
        self.assertEqual(record, accepted_b7)
        self.assertEqual(record["unit"], B7_UNIT)
        self.assertEqual(sorted(record), sorted(MEMBERS))
        for name, expected in (("oracles", B7_ORACLES), ("negatives", B7_NEGATIVES)):
            self.assertEqual(sorted(accepted_b7[name]), sorted(expected))
            self.assertEqual(sorted(record[name]), sorted(expected))
            for member in expected:
                with self.subTest(member=f"{name}/{member}"):
                    self.assertEqual(record[name][member], accepted_b7[name][member])
        self.assertTrue(all(value.startswith("PASS. ") for value in record["negatives"].values()))
        for path, value in record["oracles"]["fixture_pins"].items():
            with self.subTest(pin=path):
                self.assertEqual(value, f"{digest((REPO / path).read_bytes())} [MEASURED]")

    def test_removing_a_b7_negative_fails_the_receipt_comparison(self):
        document = self.document()
        where = f"prior_receipts/{B7_UNIT}/record/negatives"
        for name in B7_NEGATIVES:
            with self.subTest(negative=name):
                damaged = deepcopy(document)
                del damaged["prior_receipts"][B7_UNIT]["record"]["negatives"][name]
                self.assert_refused(damaged, f"{where}/{name}")
                damaged = deepcopy(document)
                damaged["prior_receipts"][B7_UNIT]["record"]["negatives"][name] = (
                    "FAIL. " + damaged["prior_receipts"][B7_UNIT]["record"]["negatives"][name][len("PASS. "):])
                self.assert_refused(damaged, f"{where}/{name}")
        with self.subTest(negative="the whole member"):
            damaged = deepcopy(document)
            del damaged["prior_receipts"][B7_UNIT]["record"]["negatives"]
            self.assert_refused(damaged, where)

    def test_removing_or_changing_a_b7_oracle_fails_the_receipt_comparison(self):
        document = self.document()
        where = f"prior_receipts/{B7_UNIT}/record"
        for name in B7_ORACLES:
            with self.subTest(oracle=name):
                damaged = deepcopy(document)
                del damaged["prior_receipts"][B7_UNIT]["record"]["oracles"][name]
                self.assert_refused(damaged, f"{where}/oracles/{name}")
        path = sorted(document["prior_receipts"][B7_UNIT]["record"]["oracles"]["fixture_pins"])[0]
        damaged = deepcopy(document)
        damaged["prior_receipts"][B7_UNIT]["record"]["oracles"]["fixture_pins"][path] = f"{'0' * 64} [MEASURED]"
        self.assert_refused(damaged, f"{where}/oracles/fixture_pins/{path}")
        for name, value in (("independent_readback", "PASS. 3 transitions [MEASURED]."), ("extra_oracle", "PASS.")):
            with self.subTest(oracle=name):
                damaged = deepcopy(document)
                damaged["prior_receipts"][B7_UNIT]["record"]["oracles"][name] = value
                self.assert_refused(damaged, f"{where}/oracles/{name}")
        with self.subTest(change="empty oracles"):
            damaged = deepcopy(document)
            damaged["prior_receipts"][B7_UNIT]["record"]["oracles"] = {}
            self.assert_refused(damaged, f"{where}/oracles/")
        with self.subTest(change="Git coordinate instead of the record"):
            damaged = deepcopy(document)
            damaged["prior_receipts"][B7_UNIT]["record"] = f"{RECEIPT.relative_to(REPO)}@{ACCEPTED[B7_UNIT][0][:9]}"
            self.assert_refused(damaged, where)

    def test_b8_candidate_result_equals_its_git_object_with_only_the_declared_amendments(self):
        entry = self.document()["prior_receipts"][B8_UNIT]
        record, accepted_b8 = entry["record"], accepted()[B8_UNIT]
        self.assertEqual(sorted(entry["amendments"]), sorted(AMENDMENTS[B8_UNIT]))
        for name in ("unit", "tests_cmd", "files", "negatives", "notes"):
            with self.subTest(member=name):
                self.assertEqual(record[name], accepted_b8[name])
        self.assertEqual(sorted(record["negatives"]), sorted(B8_NEGATIVES))
        for name in B8_NEGATIVES:
            self.assertEqual(record["negatives"][name], accepted_b8["negatives"][name])
        self.assertEqual(sorted(record["oracles"]), sorted([*B8_ORACLES, "scoped_suite"]))
        for name in B8_ORACLES:
            with self.subTest(oracle=name):
                self.assertEqual(record["oracles"][name], accepted_b8["oracles"][name])
        self.assertEqual(accepted_b8["oracles"]["scoped_suite"], f"{B8_CANDIDATE} {B8_BASELINE_CLAIM}")
        self.assertEqual(record["oracles"]["scoped_suite"], B8_CANDIDATE)
        carried = {name: value for name, value in record.items() if name != "baseline_run_receipt"}
        self.assertNotIn(B8_BASELINE_CLAIM, json.dumps(carried))
        self.assertEqual(entry["amendments"]["baseline_run_receipt"], B8_BASELINE_RUN_RECEIPT)
        self.assertEqual(record["baseline_run_receipt"], B8_BASELINE_RUN_RECEIPT)
        self.assertEqual(record["baseline_run_receipt"]["status"], "RECOVERED")
        self.assertTrue(record["baseline_run_receipt"]["harness_capture"].startswith("AUSENTE — no inventar"))
        repeat = record["baseline_run_receipt"]["b9_repeat"]
        self.assertEqual(digest(("\n".join(repeat["output"]) + "\n").encode()), repeat["output_sha256"])

    def test_dropping_b8_or_restoring_its_baseline_claim_fails_the_receipt_comparison(self):
        document = self.document()
        accepted_b8 = accepted()[B8_UNIT]
        where = f"prior_receipts/{B8_UNIT}"
        claimed = accepted_b8["oracles"]["scoped_suite"]

        def forged(name, value):
            """Drop one amendment, or replace it in the entry and in the record where the comparator applies it."""
            damaged = deepcopy(document)
            entry = damaged["prior_receipts"][B8_UNIT]
            if value is MISSING:
                del entry["amendments"][name]
            else:
                entry["amendments"][name] = deepcopy(value)
                parent, _, leaf = name.rpartition("/")
                (entry["record"] if parent == "" else entry["record"][parent])[leaf] = deepcopy(value)
            return damaged

        damaged = deepcopy(document)
        del damaged["prior_receipts"][B8_UNIT]
        self.assert_refused(damaged, "prior_receipts")
        damaged = deepcopy(document)
        damaged["prior_receipts"] = {unit: damaged["prior_receipts"][unit] for unit in (B8_UNIT, B7_UNIT)}
        self.assert_refused(damaged, "prior_receipts")
        damaged = deepcopy(document)
        damaged["prior_receipts"][f"{B7_UNIT}-fix"] = deepcopy(damaged["prior_receipts"][B7_UNIT])
        self.assert_refused(damaged, "prior_receipts")
        self.assert_refused(deepcopy(accepted_b8), f"{RECEIPT.name}#/unit")
        restored = deepcopy(document)
        restored["prior_receipts"][B8_UNIT]["record"]["oracles"]["scoped_suite"] = claimed
        self.assert_refused(restored, f"{where}/record/oracles/scoped_suite")
        self.assert_refused(forged("oracles/scoped_suite", claimed), f"{where}/amendments/oracles~1scoped_suite")
        restored = deepcopy(document)
        restored["prior_receipts"][B8_UNIT]["record"]["notes"].append(B8_BASELINE_CLAIM)
        self.assert_refused(restored, f"{where}/record/notes")
        for name, value in (("baseline_run_receipt", MISSING), ("baseline_run_receipt", {"status": "PASS"}),
                            ("negatives/gap", "PASS. edited"), ("oracles/visual_changes", "PASS. edited")):
            with self.subTest(amendment=name, value=value):
                self.assert_refused(forged(name, value), f"{where}/amendments")
        with self.subTest(change="B7 declared amended"):
            damaged = deepcopy(document)
            damaged["prior_receipts"][B7_UNIT]["amendments"]["notes"] = []
            self.assert_refused(damaged, f"prior_receipts/{B7_UNIT}/amendments")
        with self.subTest(change="B8 candidate pin edited"):
            damaged = deepcopy(document)
            path = sorted(accepted_b8["oracles"]["fixture_pins"])[0]
            damaged["prior_receipts"][B8_UNIT]["record"]["oracles"]["fixture_pins"][path] = f"{'0' * 64} [MEASURED]"
            self.assert_refused(damaged, f"{where}/record/oracles/fixture_pins/{path}")
        with self.subTest(change="B8 held at another commit"):
            damaged = deepcopy(document)
            damaged["prior_receipts"][B8_UNIT]["commit"] = ACCEPTED[B7_UNIT][0]
            self.assert_refused(damaged, f"{where}/commit")

    def test_committed_manifest_integration_reopens_the_cut_boundary_and_both_witnesses(self):
        document = self.document()
        record = self.integration(document)
        self.assertEqual((record["origin"], record["scope"], record["action"]), ("fixture", "fixture", "unknown"))
        self.assertIs(record["promotion"], False)
        pins = {name: value for name, value in record["inputs"].items() if name in document["oracles"]["fixture_pins"]}
        self.assertEqual(pins, document["oracles"]["fixture_pins"])
        self.assertEqual(pins, accepted()[B8_UNIT]["oracles"]["fixture_pins"])
        for name, value in record["inputs"].items():
            with self.subTest(input=name):
                self.assertEqual(value, f"{digest((REPO / name).read_bytes())} [MEASURED]")
        timeline = readback.readback(self.graph_path, BANK)["transitions"]
        self.assertEqual([(row["before"], row["after"]) for row in timeline],
                         [("sample-1", "sample-2"), ("sample-5", "sample-6"),
                          ("sample-7", "sample-8"), ("sample-9", "sample-10")])
        edge, boundary = timeline[1], record["cut_boundary"]
        self.assertEqual([boundary[name] for name in ("before", "after", "scope", "kind", "action")],
                         ["sample-5", "sample-6", "within_cut", "inventory_boundary", "unknown"])
        self.assertEqual((boundary["boundary"]["path"], boundary["boundary"]["pointer"]),
                         (f"{BANK.relative_to(REPO)}/{CUTS[1]}/{REPORT}", "/boundaries/0"))
        self.assertEqual(boundary["boundary"]["sha256"], edge["boundary"])
        native = read_json(REPO / boundary["boundary"]["path"])["boundaries"][0]
        self.assertEqual(digest(canonical(native)), edge["boundary"])
        self.assertEqual([native["transition"][side]["pts_ms"] for side in ("before", "after")], [200, 400])
        receipt = json.loads(self.lookup("sample-5", "sample-6").stdout)
        for side in ("before", "after"):
            with self.subTest(witness=side):
                witness = boundary["witnesses"][side]
                _, cut, frame, parent, pts, pixels, screen_id = self.rows[boundary[side]]
                pixel = self.annotation["pixels"][pixels]
                self.assertEqual((witness["occurrence"], witness["segment"], witness["frame"]),
                                 (boundary[side], CUTS[cut], frame))
                self.assertEqual((witness["parent_ordinal"], witness["pts"], witness["screen_id"]),
                                 (parent, pts, screen_id))
                self.assertEqual(canonical(witness["time_base"]), canonical(self.annotation["time_base"]))
                self.assertEqual((witness["frame_sha256"], witness["elements"], witness["ocr_reason"]),
                                 (pixel["png"], pixel["elements"], self.annotation["ocr"]["reason"]))
                self.assertEqual((witness["inventory"]["path"], witness["inventory"]["pointer"]),
                                 (boundary["boundary"]["path"], f"/frames/{frame}"))
                self.assertEqual((witness["manifest"]["path"], witness["manifest"]["sha256"]),
                                 (f"{BANK.relative_to(REPO)}/{CUTS[cut]}/{MANIFEST}", readback.PINS[cut]))
                self.assertEqual(edge["endpoints"][side], {
                    "occurrence": boundary[side], "frame_index": frame, "pts_ms": native["transition"][side]["pts_ms"],
                    "frame_sha256": pixel["png"]})
                TransitionLookupTests.assert_witness(self, receipt["witnesses"][side], boundary[side])
        self.assertEqual(digest(canonical(projected(receipt))), boundary["lookup_projection_sha256"])

    def test_equal_pixel_substitution_and_gap_refuse_through_the_entry_point(self):
        document = self.document()
        self.integration(document)
        refusals = {row["name"]: row for row in self.replayed["refusals"]}
        self.assertEqual(list(refusals), list(REFUSALS))
        repeated, before = (self.rows[name] for name in ("sample-4", "sample-5"))
        self.assertEqual(repeated[5], before[5])
        self.assertNotEqual(repeated[2:5], before[2:5])
        gap = self.annotation["gap"]
        self.assertEqual([self.annotation["occurrences"][gap[side]][0] for side in ("before", "after")],
                         ["sample-3", "sample-4"])
        for name, diagnostic in REFUSALS.items():
            with self.subTest(refusal=name):
                row = refusals[name]
                self.assertEqual(row["diagnostic"], f"workflow graph refused: {diagnostic}")
                self.assertEqual((row["exit"], row["stdout"]), (3 if name == "live_route" else 1, ""))
        self.assertEqual([(row["fixture"], row["before"], row["after"])
                          for row in map(refusals.__getitem__, SAMPLE4_SUBSTITUTIONS)],
                         [("committed", "sample-4", "sample-6"), ("committed", "sample-6", "sample-5")]
                         + [(fixture, "sample-5", "sample-6") for fixture in (
                             "substituted_edge", "resealed_boundary", "neighbor_pts_manifest",
                             "changed_manifest_bytes")])
        self.assertEqual((refusals["gap"]["fixture"], refusals["gap"]["before"], refusals["gap"]["after"]),
                         ("committed", "sample-3", "sample-4"))
        self.assertIs(refusals["live_route"]["live"], True)
        negatives = document["negatives"]
        for name, terms in (("equal_pixel_sample4_substitution", ("sample-4",)),
                            ("gap_sample3_sample4", ("sample-3", "sample-4")),
                            ("live", ("LIVE_EXECUTION_PARKED",))):
            with self.subTest(negative=name):
                for term in terms:
                    self.assertIn(term, negatives[name])

    def test_changed_integration_record_fails_the_comparison(self):
        record = self.document()["oracles"][INTEGRATION]
        where = f"oracles/{INTEGRATION}"
        compare_integration(record, self.replayed, where)
        zero, bank = "0" * 64, str(BANK.relative_to(REPO))
        gap = [row["name"] for row in record["refusals"]].index("gap")
        changes = (
            ("promotion", ("promotion",), True, f"{where}/promotion"),
            ("action", ("action",), "click", f"{where}/action"),
            ("origin", ("origin",), "live", f"{where}/origin"),
            ("scope", ("scope",), "live", f"{where}/scope"),
            ("manifest pin", ("inputs", f"{bank}/{CUTS[1]}/{MANIFEST}"), f"{zero} [MEASURED]",
             f"{where}/inputs/{bank}/{CUTS[1]}/{MANIFEST}"),
            ("framehash pin", ("inputs", f"{bank}/pixels.framehash"), f"{readback.PINS[0]} [MEASURED]",
             f"{where}/inputs/{bank}/pixels.framehash"),
            ("annotation pin", ("inputs", f"{bank}/timeline.json"), f"{zero} [MEASURED]",
             f"{where}/inputs/{bank}/timeline.json"),
            ("graph digest", ("graph", "sha256"), zero, f"{where}/graph/sha256"),
            ("boundary pointer", ("cut_boundary", "boundary", "pointer"), "/boundaries/1",
             f"{where}/cut_boundary/boundary/pointer"),
            ("boundary digest", ("cut_boundary", "boundary", "sha256"), zero,
             f"{where}/cut_boundary/boundary/sha256"),
            ("equal-pixel coordinate", ("cut_boundary", "witnesses", "before", "frame"), 0,
             f"{where}/cut_boundary/witnesses/before/frame"),
            ("neighbor PTS", ("cut_boundary", "witnesses", "before", "pts"), 1900,
             f"{where}/cut_boundary/witnesses/before/pts"),
            ("swapped sides", ("cut_boundary", "witnesses", "before"), record["cut_boundary"]["witnesses"]["after"],
             f"{where}/cut_boundary/witnesses/before"),
            ("lookup projection", ("cut_boundary", "lookup_projection_sha256"), zero,
             f"{where}/cut_boundary/lookup_projection_sha256"),
            ("dropped gap refusal", ("refusals", gap), MISSING, f"{where}/refusals"),
            ("passing refusal", ("refusals", gap - 1, "exit"), 0, f"{where}/refusals/{gap - 1}/exit"),
            ("refusal stdout", ("refusals", gap - 1, "stdout"), "{}", f"{where}/refusals/{gap - 1}/stdout"),
            ("extra member", ("extra",), "PASS.", f"{where}:"),
        )
        for name, path, value, coordinate in changes:
            with self.subTest(change=name):
                damaged = deepcopy(record)
                at = damaged
                for step in path[:-1]:
                    at = at[step]
                if value is MISSING:
                    del at[path[-1]]
                else:
                    at[path[-1]] = deepcopy(value)
                with self.assertRaises(Refused) as refused:
                    compare_integration(damaged, self.replayed, where)
                self.assertIn(coordinate, str(refused.exception))

    def test_baseline_contrast_names_every_new_test_method(self):
        contrast = self.document()["oracles"]["baseline_contrast"]
        names = unittest.defaultTestLoader.getTestCaseNames(TransitionReceiptTests)
        self.assertEqual(len(names), 10)
        self.assertEqual(sorted(contrast["failed"]), sorted(names))
        self.assertEqual(contrast["outcome"], f"FAILED (failures={len(names)})")
        self.assertEqual(contrast["baseline_commit"], "68a6d66e82cbbae70caf9151ba0c363b52b9b232")
        # The baseline receipt is the accepted B8 document, byte for byte.
        self.assertEqual(contrast["baseline_receipt_sha256"], ACCEPTED[B8_UNIT][2])
        self.assertEqual(contrast["selection"], "test_transition_lookup.TransitionReceiptTests")
        self.assertRegex(contrast["output_sha256"], HEX64)
        self.assertRegex(contrast["test_file_sha256"], HEX64)
