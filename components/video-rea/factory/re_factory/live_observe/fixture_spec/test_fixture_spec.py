# SPDX-License-Identifier: AGPL-3.0-only
"""Run the accepted owned fixture and exercise occurrence and provenance contrasts."""

import copy
from contextlib import ExitStack
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import call, patch
from zipfile import ZipFile

from demo.owned_workflow import verifier
from demo.owned_workflow.capture import APPLICATION, CAPTURE, archive_path, build_archive
from demo.owned_workflow.package_facts import MEMBER, reopen_package
from demo.owned_workflow.verifier import FACTS, JOURNAL, RECEIPT, Trial, exercise
from source.records import canonical, digest
from workflow_graph import build_graph

from ...kernel import canonical_s, validate_envelope
from .. import ReceiptPin as PilotReceiptPin
from .. import evaluate as evaluate_pilot
from .. import publish_pilot, reopen_pilot
from ..evidence import MAX_RECORD, directory, read_pinned, reopen_binding, reopen_package as reopen_pilot_package
from ..evidence import reopen_video as reopen_pilot_video
from ..test_live_observe import create_binding, create_package, create_video, read_pins
from . import JournalPin, ReceiptPin, Refusal, evaluate, publish_spec, reopen_spec


MODULE = "re_factory.live_observe.fixture_spec"
HERE = Path(__file__).resolve().parent
LEGACY_PIN = "2a0d981b8a36f9757d1df604fd4a9391255603884e26b41dadab51b2776c6afb"
LEGACY_PILOT_PIN = "fcaed9b9d8eb238529adcd5de9b4cf0773de5c385916ec9336c3cc6f79962f2f"
TRIAL = Trial(b".1b2b2b", ("Start", "Start", "Details", "Start", "Options", "Start", "Options", "Start"))

UNIT = "SPEC_GIT_READER_ISOLATION_B21"
TESTS_CMD = ("systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- bash "
             "components/video-rea/factory/re_factory/live_observe/fixture_spec/run_scoped.sh")
SURFACE = "components/video-rea/factory/re_factory/live_observe/fixture_spec"
RESULT_PATH = f"{SURFACE}/UNIT_RESULT.json"
RESULT = HERE / "UNIT_RESULT.json"
LAYOUT = ["unit", "tests_cmd", "prior_results", "files", "oracles", "negatives", "notes"]
PARENT_LAYOUT = ["unit", "revision", "sha256", "result"]
# Stored parents in receipt order: unit, revision and the fixed SHA-256 of the preserved object.
PARENTS = (
    ("RFJ_FIXTURE_SPEC", "30bcfe72f", "01c4e7ca420cae75beb4bcf79d18026ef7ed2c0f1ba5ba48cc14b4d2e4c36a03"),
    ("JOINED_SPEC_SUITE_B14", "8d04064c9", "70ba41bcfdffbd7583dec8d4f842e9a1a212aa832b7d85953d393c00921c5268"),
    ("SPEC_LEGACY_AND_FRESH_READBACK_B18", "5b0ae11ca",
     "d9b088ae3fa1dab1104f46e945321b894bb0f4616dab54a981453f3833a40f3e"),
)
B18_READBACK_PINS = (("legacy_readback", "LEGACY_PIN"), ("legacy_readback", "pilot_sha256"),
                     ("fresh_readback", "receipt_sha256"), ("fresh_readback", "pilot_sha256"))


def load(path):
    return json.loads(path.read_bytes())


def seal(path, record):
    data = canonical(record)
    path.write_bytes(data)
    return digest(data)


def preserved(record):
    """Serialize a parsed result exactly as its fixed digest was measured."""
    return (json.dumps(record, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def changed_pin(pin):
    """Replace the first character of a pinned digest."""
    return ("0" if pin[0] != "0" else "1") + pin[1:]


def parent_legs(entry, parent, original=None):
    """Name each comparison where a stored parent differs from its pin or its parsed Git original."""
    unit, revision, pinned = parent
    result = entry.get("result", {})
    legs = []
    if (list(entry) != PARENT_LAYOUT
            or (entry.get("unit"), entry.get("revision"), result.get("unit")) != (unit, revision, unit)):
        legs.append("identity")
    if (entry.get("sha256"), digest(preserved(result))) != (pinned, pinned):
        legs.append("digest")
    if original is not None and result != original:
        legs.append("git")
    return legs


def history_legs(record):
    """Name each comparison where the result stops being this unit's receipt over its three parents."""
    legs = []
    if list(record) != LAYOUT:
        legs.append("layout")
    if record.get("unit") != UNIT:
        legs.append("unit")
    if record.get("tests_cmd") != TESTS_CMD:
        legs.append("tests_cmd")
    stored = [(entry.get("unit"), entry.get("revision")) for entry in record.get("prior_results", [])]
    if stored != [(unit, revision) for unit, revision, _ in PARENTS]:
        legs.append("parents")
    return legs


def git_run(*arguments, cwd=HERE, env=None):
    """Run Git in the selected directory, or return None if the process cannot start."""
    try:
        return subprocess.run(["git", *arguments], cwd=cwd, env=env, capture_output=True, timeout=60)
    except OSError:  # Without a Git executable the fixed digests still run.
        return None


def git_stores(specifier):
    """Report whether Git stores an object or a revision path. This never asks `git_original`."""
    process = git_run("cat-file", "-e", specifier)
    return process is not None and process.returncode == 0


def git_original(revision):
    """Parse the result Git stores at `revision`, or None where Git returned nothing.

    The answer is only a comparison input. For a parent Git does store, None is a failed
    comparison and never a skip: `git_stores` alone says what is accessible.
    """
    process = git_run("show", f"{revision}:{RESULT_PATH}")
    if process is None or process.returncode != 0:
        return None
    return json.loads(process.stdout)


def unstored(index):
    """The reason one parent's Git comparison is skipped."""
    unit, revision, _ = PARENTS[index]
    return f"Git does not store {unit}@{revision}; only its Git comparison is skipped"


def failed(result):
    """Name each test or subtest a run failed."""
    return sorted({getattr(test, "test_case", test).id().rsplit(".", 1)[-1]
                   for test, _ in result.failures + result.errors})


def skipped(result):
    """List each reason a run skipped."""
    return sorted(reason for _, reason in result.skipped)


# The subjects of each optional Git comparison, in probe order.
GIT_COMPARISONS = {
    "test_stored_parents_equal_the_git_objects_where_accessible": (0, 1, 2),
    "test_deleted_b14_negative_fails_only_the_b14_comparison": (1,),
    "test_changed_b18_readback_pin_fails_only_the_b18_comparison": (2,),
    "test_repinned_mutation_is_refused_by_the_parsed_original": (2,),
}


class FixtureSpecTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The runner puts TMPDIR under this unit's exclusive surface.
        scratch = TemporaryDirectory(prefix="fixture-spec-")
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.original, cls.custody = cls.root / "original", cls.root / "custody"
        with patch.object(Trial, "issue", return_value=TRIAL):
            cls.original_receipt = exercise(cls.original, cls.custody)
        cls.pin = ReceiptPin(cls.original, digest((cls.original / RECEIPT).read_bytes()))
        cls.journal = JournalPin(cls.custody, digest((cls.custody / JOURNAL).read_bytes()), cls.pin.sha256)
        cls.evidence = {"video": cls.pin, "code": cls.pin, "journal": cls.journal}
        cls.joined = evaluate("joined", **cls.evidence)

    def setUp(self):
        scratch = TemporaryDirectory(dir=self.root, prefix="contrast-")
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)

    def graph_pins(self, root):
        return [(root / f"cut-{index}" / f"{pin}.json", pin)
                for index, pin in enumerate(self.original_receipt["manifest_sha256"])]

    def incomplete(self, evidence):
        report = evaluate("joined", **evidence)
        self.assertEqual((report["status"], report["rc"], report["links"]), ("INCOMPLETE", 3, []))
        return report

    def test_joined_layout_repeat_alternatives_and_exact_byte_spans(self):
        joined = self.joined
        self.assertEqual((joined["status"], joined["rc"]), ("OK", 0), joined["outcomes"])
        self.assertEqual((joined["origin"], joined["profile"], joined["visibility"], joined["promotion"]),
                         ("private_fixture", "offline_fixture", "private", False))
        visual = joined["visual"]
        timeline = visual["timeline"]
        self.assertEqual([row["ordinal"] for row in timeline], list(range(len(TRIAL.panels))))
        capture = load(self.original / CAPTURE)
        self.assertEqual([row["pts"] for row in timeline], [row["pts"] for row in capture["frames"]])
        self.assertTrue(all(row["time_base"] == capture["time_base"] for row in timeline))
        self.assertEqual([row["pixel_witness"]["bgra_sha256"] for row in timeline],
                         [row["bgra_sha256"] for row in capture["frames"]])
        self.assertEqual(timeline[0]["state_id"], timeline[1]["state_id"])
        self.assertNotEqual(timeline[0]["id"], timeline[1]["id"])
        self.assertEqual(timeline[1]["repeat_of"], timeline[0]["id"])
        self.assertEqual(timeline[0]["pixel_witness"]["png_sha256"], timeline[1]["pixel_witness"]["png_sha256"])
        states = {state["id"]: state for state in visual["states"]}
        self.assertEqual([states[row["state_id"]]["label"] for row in timeline], list(TRIAL.panels))
        start = states[timeline[0]["state_id"]]
        self.assertEqual(start["layout"]["canvas"], capture["size"])
        self.assertEqual(start["layout"]["regions"][1]["bbox"], [7, 39, 146, 47])
        self.assertEqual(start["layout"]["regions"][1]["text"][1]["value"], "[1] Details   [2] Options")
        self.assertEqual(start["occurrences"][:2], [row["id"] for row in timeline[:2]])
        alternative, = visual["alternatives"]
        self.assertEqual(alternative["from"], start["id"])
        self.assertEqual({states[choice["to"]]["label"] for choice in alternative["choices"]}, {"Details", "Options"})
        self.assertEqual({edge["action"] for edge in visual["transitions"]}, {"unknown"})
        self.assertEqual(joined["static_facts"], load(self.original / FACTS))
        self.assertIn({"reason": "unsupported_member_ranges"}, joined["unknowns"])

        archive_sha = self.original_receipt["archive_sha256"]
        archive = archive_path(self.original, archive_sha)
        self.assertEqual(digest(archive.read_bytes()), archive_sha)
        with ZipFile(archive) as package:
            member = package.read(MEMBER)
        self.assertEqual([link["action"] for link in joined["links"]], list("1b2b2b"))
        self.assertEqual(len(joined["links"]), len(visual["transitions"]))
        for link in joined["links"]:
            index = link["journal"]["input_index"]
            self.assertEqual(link["journal"]["sha256"], self.journal.sha256)
            self.assertEqual(link["action"], chr(TRIAL.inputs[index]))
            self.assertEqual(link["occurrences"], timeline[index:index + 2])
            self.assertEqual(link["transition"]["before"], timeline[index]["id"])
            self.assertEqual(link["transition"]["after"], timeline[index + 1]["id"])
            self.assertEqual(link["graph_sha256"], self.original_receipt["graph_sha256"])
            self.assertEqual(link["same_build_receipt_sha256"], self.pin.sha256)
            self.assertEqual(link["archive_sha256"], archive_sha)
            self.assertEqual(link["member"], {"path": MEMBER, "sha256": digest(member), "bytes": len(member)})
            span = link["span"]
            raw = member[span["offset"]:span["offset"] + span["length"]]
            self.assertEqual(digest(raw), span["sha256"])
            self.assertIn(repr(link["action"]).replace("'", '"').encode(), raw)

    def test_video_only_and_code_only_are_exact_withdrawals(self):
        video_root = self.scratch / "video"
        shutil.copytree(self.original, video_root, ignore=shutil.ignore_patterns("*.pyz", FACTS))
        code_root = self.scratch / "code"
        code_root.mkdir()
        archive = archive_path(self.original, self.original_receipt["archive_sha256"])
        for source in (archive, self.original / FACTS, self.original / RECEIPT):
            shutil.copyfile(source, code_root / source.name)
        poison = ReceiptPin(self.scratch / "nonexistent", "0" * 64)
        video = evaluate("video-only", video=replace(self.pin, root=video_root), code=poison, journal=poison)
        code = evaluate("code-only", video=poison, code=replace(self.pin, root=code_root), journal=poison)
        self.assertEqual(video["status"], "OK", video["outcomes"])
        self.assertEqual(code["status"], "OK", code["outcomes"])
        self.assertEqual(video["visual"], self.joined["visual"])
        self.assertEqual(code["static_facts"], self.joined["static_facts"])
        self.assertIsNone(video["static_facts"])
        self.assertIsNone(code["visual"])
        self.assertEqual(video["links"], [])
        self.assertEqual(code["links"], [])
        self.assertIn({"reason": "unbound_transition_actions"}, video["unknowns"])

    def test_repinned_capture_array_refuses_video_and_preserves_static_facts(self):
        video_root = self.scratch / "video"
        shutil.copytree(self.original, video_root)
        capture_sha256 = seal(video_root / CAPTURE, [])
        receipt = {**self.original_receipt, "capture_sha256": capture_sha256}
        pin = ReceiptPin(video_root, seal(video_root / RECEIPT, receipt))

        report = self.incomplete({**self.evidence, "video": pin})
        self.assertEqual(report["outcomes"]["video"],
                         {"status": "REFUSED", "reason": "invalid_capture_witness"})
        self.assertIsNone(report["visual"])
        self.assertEqual(report["outcomes"]["code"]["status"], "OK")
        self.assertEqual(report["static_facts"], self.joined["static_facts"])

    def test_journal_withheld_wrong_action_wrong_run_or_bad_pin_removes_action_links(self):
        withheld = self.incomplete({**self.evidence, "journal": None})
        self.assertEqual(withheld["outcomes"]["journal"]["status"], "AUSENTE")
        self.assertEqual(withheld["visual"], self.joined["visual"])
        self.assertEqual(withheld["static_facts"], self.joined["static_facts"])
        wrong_run = self.incomplete({**self.evidence, "journal": replace(
            self.journal, fixture_receipt_sha256="0" * 64)})
        self.assertEqual(wrong_run["outcomes"]["journal"]["reason"], "journal_fixture_mismatch")
        unpinned = self.incomplete({**self.evidence, "journal": replace(self.journal, sha256="0" * 64)})
        self.assertEqual(unpinned["outcomes"]["journal"]["reason"], "pin_mismatch")
        altered = seal(self.scratch / JOURNAL, {"inputs": ".2b2b2b", "panels": TRIAL.panels})
        wrong_action = self.incomplete({**self.evidence, "journal": replace(
            self.journal, root=self.scratch, sha256=altered)})
        self.assertEqual(wrong_action["outcomes"]["join"]["reason"], "journal_action_mismatch")
        missing_repeat = seal(self.scratch / JOURNAL, {"inputs": "b1b2b2b", "panels": TRIAL.panels})
        no_observation = self.incomplete({**self.evidence, "journal": replace(
            self.journal, root=self.scratch, sha256=missing_repeat)})
        self.assertEqual(no_observation["outcomes"]["join"]["reason"], "fixture_repeat_or_branch_unavailable")

    def test_independently_reopened_same_label_wrong_build_cannot_join(self):
        source = self.scratch / MEMBER
        source.write_bytes(APPLICATION.read_bytes() + b"\n# Another executed fixture build.\n")
        root, custody = self.scratch / "alternate", self.scratch / "custody"
        with patch.object(Trial, "issue", return_value=TRIAL), patch.object(
            verifier, "build_archive", side_effect=lambda destination: build_archive(destination, source)
        ):
            receipt = exercise(root, custody)
        self.assertNotEqual(receipt["archive_sha256"], self.original_receipt["archive_sha256"])
        self.assertEqual(load(root / CAPTURE)["frames"], load(self.original / CAPTURE)["frames"])
        alternate_pin = ReceiptPin(root, digest((root / RECEIPT).read_bytes()))
        report = self.incomplete({**self.evidence, "code": alternate_pin})
        self.assertEqual(report["outcomes"]["join"]["reason"], "same_build_mismatch")
        self.assertEqual(report["static_facts"]["label"], self.joined["static_facts"]["label"])
        self.assertEqual(report["visual"], self.joined["visual"])

    def test_duplicate_literal_handler_refuses_even_with_reissued_archive_pin(self):
        source = self.scratch / MEMBER
        original = APPLICATION.read_bytes()
        key = b'    ("Start", "1"): "Details",'
        self.assertIn(key, original)
        source.write_bytes(original.replace(key, key + b"\n" + key))
        alternate = build_archive(self.scratch, source)
        record = {**self.original_receipt, "archive_sha256": alternate}
        pin = ReceiptPin(self.scratch, seal(self.scratch / RECEIPT, record))
        shutil.copyfile(self.original / FACTS, self.scratch / FACTS)
        report = self.incomplete({**self.evidence, "code": pin})
        self.assertEqual(report["outcomes"]["code"]["status"], "REFUSED")
        self.assertIsNone(report["static_facts"])
        self.assertEqual(report["visual"], self.joined["visual"])
        with self.assertRaisesRegex(ValueError, "^duplicate literal action$"):
            reopen_package(archive_path(self.scratch, alternate), alternate)

    def test_reissued_package_fact_pin_does_not_admit_tampered_span(self):
        archive = archive_path(self.original, self.original_receipt["archive_sha256"])
        shutil.copyfile(archive, self.scratch / archive.name)
        facts = load(self.original / FACTS)
        facts["actions"][0]["span"]["offset"] += 1
        facts_pin = seal(self.scratch / FACTS, facts)
        pin = ReceiptPin(self.scratch, seal(self.scratch / RECEIPT, {
            **self.original_receipt, "package_facts_sha256": facts_pin,
        }))
        report = self.incomplete({**self.evidence, "code": pin})
        self.assertEqual(report["outcomes"]["code"]["reason"], "package_facts_replay_mismatch")

    def test_reissued_graph_pin_cannot_hide_a_repeat(self):
        root = self.scratch / "no-repeat"
        shutil.copytree(self.original, root)
        graph_path = root / "graph" / "workflow_graph.json"
        graph = load(graph_path)
        repeat = graph["occurrences"].pop(1)
        graph["occurrences"][1]["prev"] = graph["occurrences"][0]["id"]
        for node in graph["nodes"]:
            if repeat["id"] in node["occurrences"]:
                node["occurrences"].remove(repeat["id"])
                node["screens"].pop(1)
        graph_pin = seal(graph_path, graph)
        pin = ReceiptPin(root, seal(root / RECEIPT, {**self.original_receipt, "graph_sha256": graph_pin}))
        report = self.incomplete({**self.evidence, "video": pin})
        self.assertEqual(report["outcomes"]["video"]["reason"], "workflow_graph_replay_mismatch")
        self.assertEqual(report["static_facts"], self.joined["static_facts"])

    def test_independently_reopened_gap_never_gets_an_action_edge(self):
        root = self.scratch / "gap"
        shutil.copytree(self.original, root)
        pins = self.graph_pins(root)
        manifest = load(pins[1][0])
        first = manifest["samples"][0]
        first["prev"] = None
        data = canonical(manifest)
        sha256 = digest(data)
        replacement = pins[1][0].with_name(f"{sha256}.json")
        replacement.write_bytes(data)
        pins[1] = replacement, sha256
        graph_path = root / "graph" / "workflow_graph.json"
        graph = build_graph(pins)
        changed = {**self.original_receipt, "manifest_sha256": [sha for _, sha in pins],
                   "graph_sha256": seal(graph_path, graph)}
        video = ReceiptPin(root, seal(root / RECEIPT, changed))
        report = self.incomplete({**self.evidence, "video": video, "journal": replace(
            self.journal, fixture_receipt_sha256=video.sha256)})
        self.assertEqual(len(report["visual"]["timeline"]), len(TRIAL.panels))
        self.assertTrue(report["visual"]["timeline"][first["parent_ordinal"]]["gap_before"])
        self.assertEqual(report["outcomes"]["join"]["reason"], "unavailable_visual_occurrence")
        self.assertFalse(any(edge["after"] == first["id"] for edge in report["visual"]["transitions"]))
        original_graph = load(self.original / "graph" / "workflow_graph.json")
        graph["transitions"].append(next(edge for edge in original_graph["transitions"]
                                         if edge["after"] == first["id"]))
        video = replace(video, sha256=seal(root / RECEIPT, {**changed, "graph_sha256": seal(graph_path, graph)}))
        forged = self.incomplete({**self.evidence, "video": video})
        self.assertEqual(forged["outcomes"]["video"]["reason"], "workflow_graph_replay_mismatch")

    def test_shifted_pts_with_identical_pixels_fails_capture_identity(self):
        root = self.scratch / "shifted"
        shutil.copytree(self.original, root)
        clock_pins = {}
        for name in ("parent.tsv", "kept.tsv"):
            path = root / name
            shifted = []
            for line in path.read_text().splitlines():
                n, ordinal, pts, base = line.split()
                shifted.append(f"{n} {ordinal} {int(pts) + 1000} {base}\n")
            path.write_text("".join(shifted))
            clock_pins[name] = digest(path.read_bytes())
        self.assertEqual((root / "pixels.framehash").read_bytes(),
                         (self.original / "pixels.framehash").read_bytes())
        manifests = []
        for path, _ in self.graph_pins(root):
            document = load(path)
            document["clock"].update(clock_pins)
            for occurrence in document["samples"]:
                occurrence["pts"] += 1000
            raw = canonical(document)
            sha256 = digest(raw)
            replacement = path.with_name(f"{sha256}.json")
            replacement.write_bytes(raw)
            manifests.append((replacement, sha256))
        shifted_graph = build_graph(manifests)
        original = self.joined["visual"]["timeline"]
        self.assertEqual([row["pts"] for row in shifted_graph["occurrences"]],
                         [row["pts"] + 1000 for row in original])
        self.assertEqual([row["frame_sha256"] for row in shifted_graph["occurrences"]],
                         [row["pixel_witness"]["png_sha256"] for row in original])
        graph_sha = seal(root / "graph" / "workflow_graph.json", shifted_graph)
        receipt = {**self.original_receipt, "manifest_sha256": [sha for _, sha in manifests],
                   "graph_sha256": graph_sha}
        video = ReceiptPin(root, seal(root / RECEIPT, receipt))
        report = self.incomplete({**self.evidence, "video": video})
        self.assertEqual(report["outcomes"]["video"]["reason"], "invalid_video_evidence")
        self.assertEqual(report["static_facts"], self.joined["static_facts"])

    def test_published_receipt_reopens_in_a_fresh_process_and_rejects_modified_spec(self):
        target = self.scratch / "result"
        receipt_pin = publish_spec(target, "joined", **self.evidence)
        self.assertEqual(receipt_pin, digest((target / RECEIPT).read_bytes()))
        receipt = load(target / RECEIPT)
        validate_envelope(receipt)
        self.assertEqual(receipt["schema"], "re.live_observe.fixture_spec_receipt/v1")
        self.assertEqual((receipt["slot"], receipt["terminal"], receipt["rc"]), ("RFJ_FIXTURE_SPEC", "OK", 0))
        self.assertEqual(receipt["receipts"][0]["sha256"], digest((target / "spec.json").read_bytes()))
        process = subprocess.run([
            sys.executable, "-B", "-m", MODULE, "joined", "--out", target,
            "--receipt-sha256", receipt_pin, "--video-root", self.original, "--video-sha256", self.pin.sha256,
            "--code-root", self.original, "--code-sha256", self.pin.sha256, "--journal-root", self.custody,
            "--journal-sha256", self.journal.sha256, "--journal-fixture-receipt-sha256", self.pin.sha256,
        ], capture_output=True, check=True, timeout=60)
        self.assertEqual(json.loads(process.stdout), self.joined)
        with self.assertRaisesRegex(Refusal, "^publication_conflict$"):
            publish_spec(target, "joined", **self.evidence)
        (target / "spec.json").write_bytes(b"{}\n")
        with self.assertRaisesRegex(Refusal, "^pin_mismatch$"):
            reopen_spec(target, receipt_pin, "joined", **self.evidence)

    def test_live_parks_before_touching_inputs_or_output(self):
        with patch(f"{MODULE}.reopen_video", side_effect=AssertionError), patch(
            f"{MODULE}.reopen_code", side_effect=AssertionError
        ):
            report = evaluate("live", video=object(), code=object(), journal=object())
        self.assertEqual((report["status"], report["rc"], report["links"]), ("LIVE_EXECUTION_PARKED", 3, []))
        target = self.scratch / "live"
        with self.assertRaisesRegex(Refusal, "^LIVE_EXECUTION_PARKED$"):
            publish_spec(target, "live", **self.evidence)
        process = subprocess.run(
            [sys.executable, "-B", "-m", MODULE, "live", "--out", target, "--video-root", "missing"],
            capture_output=True, timeout=10,
        )
        self.assertEqual(process.returncode, 3)
        self.assertEqual(json.loads(process.stdout), report)
        self.assertFalse(target.exists())

        with patch("re_factory.live_observe.pilot.reopen_video", side_effect=AssertionError), patch(
            "re_factory.live_observe.pilot.reopen_package", side_effect=AssertionError
        ):
            pilot = evaluate_pilot("live", video=object(), package=object(), binding=object())
        self.assertEqual((pilot["status"], pilot["rc"], pilot["links"]), ("LIVE_EXECUTION_PARKED", 3, []))
        self.assertEqual(pilot["outcomes"], {"live": {"status": "AUSENTE", "reason": "live_admission_absent"}})

    def expected_fresh_pilot_video(self, fresh, archived_clip):
        video_pin = fresh["video"]
        self.assertIsInstance(video_pin, PilotReceiptPin)
        verified = reopen_pilot_video(
            video_pin, fresh["recording_sha256"], fresh["clip_receipt_sha256"], fresh["fixture_scope_sha256"],
            fresh["annotations_sha256"], fresh["dependency_pins"], fresh["fixture_admission_sha256"],
            fresh["obs_preflight_sha256"],
        )
        with directory(video_pin.root) as root:
            clip = json.loads(read_pinned(root, "clip_receipt.json", MAX_RECORD, fresh["clip_receipt_sha256"]))
            admission = json.loads(read_pinned(root, "approval.json", MAX_RECORD, fresh["fixture_admission_sha256"]))
            annotations = json.loads(read_pinned(root, "annotations.json", MAX_RECORD, fresh["annotations_sha256"]))
            segmentation = json.loads(read_pinned(root, "segmentation.json", MAX_RECORD, video_pin.sha256))
            clock = json.loads(read_pinned(root, "recording/clock.json", MAX_RECORD, clip["artifacts"]["clock.json"]))

        self.assertEqual(clip["source_sha256"], archived_clip["source_sha256"])
        self.assertEqual(clip["occurrences"], archived_clip["occurrences"])
        self.assertEqual(admission["sha256"], clip["source_sha256"])
        self.assertEqual(clip["unavailable"], admission["unavailable"])
        self.assertEqual((admission["mask"], segmentation["unavailable_regions"], segmentation["clock_gaps"],
                          annotations["holds"]), ([], [], [], []))
        stream = clip["stream"]
        self.assertEqual(segmentation["reference_size"], [stream["width"], stream["height"]])
        self.assertEqual(segmentation["time_base"], stream["time_base"])

        timeline = []
        for witness, occurrence, frame, annotation in zip(
            clip["occurrences"], clock["occurrences"], segmentation["frames"], annotations["occurrences"], strict=True
        ):
            identity = {"ordinal": witness["frame_index"], "pts_ticks": witness["pts"],
                        "png_sha256": witness["png_sha256"], "rgb_sha256": witness["rgb_sha256"]}
            self.assertEqual({key: annotation[key] for key in identity}, identity)
            self.assertEqual(frame["source"]["duplicate_of"], occurrence["duplicate_of"])
            timeline.append({**identity, "visible": annotation["visible"], "duplicate_of": occurrence["duplicate_of"],
                             "gap_before": None, "screen_id": frame["screen"]["screen_id"],
                             "degraded_reasons": frame["screen"]["degraded_reasons"]})
        self.assertEqual([row["ordinal"] for row in timeline], [0, 1, 2, 3])
        self.assertEqual([row["pts_ticks"] for row in timeline], [0, 250, 500, 750])
        self.assertEqual([row["duplicate_of"] for row in timeline], [None, 0, None, 2])

        expected = {
            "workflow": annotations["workflow"], "session": annotations["session"],
            "generation": annotations["generation"], "stream": stream["stream_index"],
            "source_sha256": clip["source_sha256"], "recording_sha256": clip["artifacts"]["refs.json"],
            "time_base": stream["time_base"], "geometry": segmentation["reference_size"], "timeline": timeline,
            "segmentation_schema": segmentation["schema"], "segmentation_sha256": video_pin.sha256,
            "unavailable_regions": segmentation["unavailable_regions"], "clip_receipt_sha256": fresh["clip_receipt_sha256"],
            "unavailable": admission["unavailable"],
        }
        self.assertEqual(verified, expected)
        return expected

    def expected_fresh_pilot(self, video, package):
        timeline = video["timeline"]
        panels = [{key: row["visible"][key] for key in ("label", "bbox")} for row in timeline]
        home, settings = panels[0], panels[2]
        self.assertEqual([panel["label"] for panel in panels], ["HOME", "HOME", "SETTINGS", "SETTINGS"])
        self.assertEqual(panels, [home, home, settings, settings])
        transition = {"before": 1, "after": 2, "from": home, "to": settings, "trigger": "unknown"}
        rebuild = {"workflow": video["workflow"], "basis": "synthetic_visible_observations",
                   "states": [{**home, "occurrences": [0, 1]}, {**settings, "occurrences": [2, 3]}],
                   "transitions": [transition], "discontinuities": [], "verified_prefix_through": 3}

        route, call, handler = package["facts"]
        self.assertEqual([fact["kind"] for fact in (route, call, handler)],
                         ["renderer_transition", "ipc_call", "ipc_handler"])
        self.assertEqual([fact["channel"] for fact in (route, call, handler)], ["fixture:open-settings"] * 3)
        self.assertEqual((route["from_label"], route["from_bbox"]), (home["label"], home["bbox"]))
        self.assertEqual((route["to_label"], route["to_bbox"], handler["to_label"]),
                         (settings["label"], settings["bbox"], settings["label"]))
        witnesses = [{key: row[key] for key in ("ordinal", "pts_ticks", "png_sha256", "rgb_sha256")}
                     for row in timeline[1:3]]
        link = {"kind": "static_correspondence", "occurrences": witnesses, "build_sha256": package["build_sha256"],
                "member_sha256": route["source"]["member_sha256"], "facts": [route, call, handler],
                "runtime_ipc": "AUSENTE", "trigger": "unknown"}
        return {"schema": "re.live_observe.pilot/v1", "origin": "private_fixture", "profile": "offline_fixture",
                "promotion": False, "mode": "joined", "status": "OK", "rc": 0,
                "outcomes": {role: {"status": "OK"} for role in ("video", "package", "binding")},
                "video": video, "package": package, "rebuild_spec": rebuild, "links": [link], "residuals": []}

    def assert_pilot_controls(self, current, stale_binding, expected):
        with self.subTest(control="stale_binding"):
            report = evaluate_pilot("joined", **{**current, "binding": stale_binding})
            self.assertEqual(report, {
                **expected, "status": "INCOMPLETE", "rc": 3, "links": [],
                "outcomes": {**expected["outcomes"], "binding": {"status": "REFUSED", "reason": "foreign_recording"}},
            })

        with self.subTest(control="changed_package"):
            _, changed = create_package(self.scratch / "changed-package", target_box=[9, 12, 64, 24])
            self.assertNotEqual(changed["package_sha256"], current["package_sha256"])
            package = reopen_pilot_package(changed["package"], changed["package_sha256"], changed["workflow_members"], None)
            target = self.scratch / "changed-binding"
            target.mkdir()
            binding = create_binding(target, expected["video"], package)
            report = evaluate_pilot("joined", **{**current, **changed, "binding": binding})
            self.assertEqual(report, {
                **expected, "status": "INCOMPLETE", "rc": 3, "package": package, "links": [],
                "residuals": [{"before": 1, "after": 2, "reason": "unmatched_renderer"}],
            })

        withheld = PilotReceiptPin(self.scratch / "withheld", "f" * 64)
        with self.subTest(control="video-only"):
            report = evaluate_pilot("video-only", **{**current, "package": withheld, "binding": withheld})
            self.assertEqual(report, {**expected, "mode": "video-only", "outcomes": {"video": {"status": "OK"}},
                                      "package": None, "links": []})
        with self.subTest(control="code-only"):
            report = evaluate_pilot("code-only", **{**current, "video": withheld, "binding": withheld})
            self.assertEqual(report, {**expected, "mode": "code-only", "outcomes": {"package": {"status": "OK"}},
                                      "video": None, "rebuild_spec": None, "links": []})

    def test_legacy_receipt_pin_and_behavior_reopen(self):
        example = HERE.parent / "fixture_example"
        pin, inputs = read_pins(example)
        self.assertEqual(pin, LEGACY_PIN)
        with directory(example / "result") as root:
            legacy = json.loads(read_pinned(root, RECEIPT, MAX_RECORD, LEGACY_PIN))
            validate_envelope(legacy)
            self.assertEqual((legacy["slot"], legacy["terminal"], legacy["rc"], legacy["schema"]),
                             ("LV_WORKFLOW_JOIN", "OK", 0, "re.live_observe.receipt/v1"))
            ref, = legacy["receipts"]
            self.assertEqual(ref["sha256"], LEGACY_PILOT_PIN)
            self.assertEqual((ref["schema"], ref["path"], ref["profile"], ref["digest_method"]),
                             ("re.live_observe.pilot/v1", "pilot.json", "S", "sha256_strict"))
            historical = json.loads(read_pinned(root, ref["path"], MAX_RECORD, ref["sha256"]))
        self.assertEqual((historical["schema"], historical["status"], historical["rc"]), (ref["schema"], "OK", 0))

        package = reopen_pilot_package(inputs["package"], inputs["package_sha256"], inputs["workflow_members"], None)
        self.assertEqual(package, historical["package"])

        # The archived parents predate mandatory OBS preflight.
        archived = evaluate_pilot("joined", **inputs)
        self.assertEqual((archived["status"], archived["rc"], archived["links"]), ("INCOMPLETE", 3, []))
        self.assertEqual(archived["outcomes"], {
            "video": {"status": "REFUSED", "reason": "video_pins_required"}, "package": {"status": "OK"},
            "binding": {"status": "INCOMPLETE", "reason": "parents_unavailable"},
        })
        self.assertIsNone(archived["video"])
        self.assertIsNone(archived["rebuild_spec"])
        self.assertEqual(archived["package"], package)

        old_video = inputs["video"].root
        with directory(old_video) as root:
            old_clip = json.loads(read_pinned(root, "clip_receipt.json", MAX_RECORD, inputs["clip_receipt_sha256"]))
        _, fresh = create_video(self.scratch / "video", existing_clip=old_video / "clip.mkv")
        video = self.expected_fresh_pilot_video(fresh, old_clip)
        binding = create_binding(self.scratch, video, package)
        reopen_binding(binding, video, package)
        current = {**inputs, **fresh, "binding": binding}
        expected = self.expected_fresh_pilot(video, package)

        target = self.scratch / "current-result"
        result = publish_pilot(target, "joined", **current)
        self.assertNotEqual(result, LEGACY_PIN)
        payload = canonical_s(expected)
        self.assertEqual((target / "pilot.json").read_bytes(), payload)
        self.assertEqual(reopen_pilot(target, result, "joined", **current), expected)

        # Every pilot field outside the four regenerated video fields is stable.
        changed_video = {key for key in video if video[key] != historical["video"][key]}
        self.assertEqual(changed_video, {"recording_sha256", "segmentation_sha256", "clip_receipt_sha256", "unavailable"})
        self.assertEqual(expected, {**historical, "video": {**historical["video"],
                                                            **{key: video[key] for key in changed_video}}})

        # The envelope binds the changed lineage, including the new preflight parent.
        parents = {"video": fresh["video"].sha256, "binding": binding.sha256, "package": inputs["package"].sha256,
                   "package_bytes": package["package_sha256"], "obs_dependencies": digest(fresh["dependency_pins"])}
        for role in ("recording", "clip_receipt", "fixture_scope", "annotations", "fixture_admission", "obs_preflight"):
            parents[role] = fresh[f"{role}_sha256"]
        self.assertEqual({role for role in parents if parents[role] != legacy["parents"].get(role)},
                         {"video", "binding", "recording", "clip_receipt", "fixture_scope", "annotations",
                          "fixture_admission", "obs_preflight"})
        self.assertEqual(parents.keys() - legacy["parents"].keys(), {"obs_preflight"})
        self.assertFalse(legacy["parents"].keys() - parents.keys())
        request_id = digest(canonical_s({"mode": "joined", "parents": parents}))
        self.assertNotEqual(request_id, legacy["request_id"])
        self.assertNotEqual(digest(payload), ref["sha256"])
        with directory(target) as root:
            receipt = json.loads(read_pinned(root, RECEIPT, MAX_RECORD, result))
        validate_envelope(receipt)
        self.assertEqual(receipt, {**legacy, "parents": parents, "request_id": request_id,
                                   "receipts": [{**ref, "sha256": digest(payload)}]})

        # This run's fresh readback equals the stored B18 parent wherever the value is not run-scoped.
        self.assertTrue(RESULT.is_file(), f"{RESULT.name} is absent from {RESULT.parent}")
        stored = load(RESULT).get("prior_results") or []
        self.assertEqual(len(stored), len(PARENTS), f"{RESULT.name} does not store three parent results")
        timeline = video["timeline"]
        parent = stored[2]["result"]["oracles"]["fresh_readback"]
        self.assertEqual(parent, {
            **parent, "pilot_sha256": digest(payload),
            "repeat_origins": [row["duplicate_of"] for row in timeline],
            "pts_ticks": [row["pts_ticks"] for row in timeline],
            "changed_pilot_fields": [f"video.{key}" for key in video if key in changed_video],
            "changed_receipt_fields": ["request_id", "receipts[0].sha256"] + [
                f"parents.{role}" for role in parents
                if role in legacy["parents"] and parents[role] != legacy["parents"][role]],
            "added_receipt_fields": [f"parents.{role}" for role in parents.keys() - legacy["parents"].keys()],
        })
        # The fresh receipt digest and request id bind this run's scratch approval and never repeat.
        self.assertNotEqual(result, parent["receipt_sha256"])
        self.assertNotEqual(receipt["request_id"], parent["request_id"])

        self.assert_pilot_controls(current, inputs["binding"], expected)


class ReceiptParentEqualityTest(unittest.TestCase):
    """The result is this unit's receipt only while every stored parent equals its original."""

    def original(self, index):
        # A stored parent whose reader returns nothing fails the comparison. It never skips one.
        unit, revision, _ = PARENTS[index]
        if not git_stores(f"{revision}:{RESULT_PATH}"):
            self.skipTest(unstored(index))
        original = git_original(revision)
        self.assertIsInstance(original, dict, f"Git stores {unit}@{revision} and the reader "
                            f"returned {type(original).__name__}, not a parsed object")
        return original

    def rerun(self, name, **replaced):
        # One comparison on a fresh test, with the named Git functions replaced meanwhile.
        result = unittest.TestResult()
        with ExitStack() as stack:
            for function, stand_in in replaced.items():
                stack.enter_context(patch(f"{__name__}.{function}", stand_in))
            ReceiptParentEqualityTest(name).run(result)
        return result

    def read_result(self):
        self.assertTrue(RESULT.is_file(), f"{RESULT.name} is absent from {RESULT.parent}")
        return json.loads(RESULT.read_bytes())

    def stored_parents(self):
        entries = self.read_result().get("prior_results")
        self.assertEqual(len(entries or []), len(PARENTS), f"{RESULT.name} does not store three parent results")
        return entries

    def test_availability_probe_reads_git_and_never_the_reader(self):
        specifiers = [f"{revision}:{RESULT_PATH}" for _, revision, _ in PARENTS]
        with patch(f"{__name__}.git_original", side_effect=AssertionError("availability called the reader")):
            self.assertFalse(git_stores("0" * 40))
            head = git_run("rev-parse", "--verify", "HEAD^{commit}")
            if head is not None and head.returncode == 0:
                self.assertTrue(git_stores("HEAD^{commit}"))
            for specifier in specifiers:
                with self.subTest(parent=specifier.partition(":")[0]):
                    kind = git_run("cat-file", "-t", specifier)
                    available = kind is not None and kind.returncode == 0 and kind.stdout == b"blob\n"
                    self.assertEqual(git_stores(specifier), available)
                    if available:
                        self.assertFalse(git_stores(f"{specifier}.absent"))

    def test_result_keeps_the_active_command_and_three_pinned_parents_in_order(self):
        record = self.read_result()
        self.assertEqual(history_legs(record), [])
        self.assertEqual(record["files"], [f"{SURFACE}/test_fixture_spec.py", RESULT_PATH])
        self.assertEqual([type(record[key]).__name__ for key in ("oracles", "negatives", "notes")],
                         ["dict", "dict", "list"])
        self.assertTrue(all(record[key] for key in ("oracles", "negatives", "notes")))
        # The fixed digests run everywhere, whether or not Git can supply the originals.
        for index, parent in enumerate(PARENTS):
            with self.subTest(parent=parent[0]):
                self.assertEqual(parent_legs(record["prior_results"][index], parent), [])

    def test_stored_parents_equal_the_git_objects_where_accessible(self):
        entries = self.stored_parents()
        for index, parent in enumerate(PARENTS):
            subject = f"{parent[0]}@{parent[1]}"
            with self.subTest(parent=subject, leg="fixed"):
                self.assertEqual(parent_legs(entries[index], parent), [])
            with self.subTest(parent=subject, leg="git"):
                original = self.original(index)
                self.assertEqual(entries[index]["result"], original)
                self.assertEqual(digest(preserved(original)), parent[2])

    def test_git_reader_returning_nothing_fails_each_comparison_of_a_stored_parent(self):
        available = {f"{revision}:{RESULT_PATH}" for _, revision, _ in PARENTS}
        for name, subjects in GIT_COMPARISONS.items():
            with self.subTest(comparison=name):
                result = self.rerun(name, git_stores=available.__contains__, git_original=lambda _: None)
                self.assertEqual((failed(result), skipped(result)), ([name], []))
                self.assertEqual(len(result.failures), len(subjects))
                self.assertTrue(all("returned NoneType" in detail for _, detail in result.failures))

    def test_unavailable_parent_skips_only_its_own_git_comparison(self):
        self.assertEqual(unstored(0),
                         "Git does not store RFJ_FIXTURE_SPEC@30bcfe72f; only its Git comparison is skipped")
        entries = self.stored_parents()
        for denied, (unit, revision, _) in enumerate(PARENTS):
            with self.subTest(parent=f"{unit}@{revision}"):
                originals = {entry["revision"]: entry["result"] for entry in entries if entry["revision"] != revision}
                available = {f"{present}:{RESULT_PATH}" for present in originals}
                for name, subjects in GIT_COMPARISONS.items():
                    with self.subTest(comparison=name):
                        result = self.rerun(name, git_stores=available.__contains__, git_original=originals.__getitem__)
                        self.assertEqual((failed(result), skipped(result)),
                                         ([], [unstored(denied)] if denied in subjects else []))

    def test_fixed_comparisons_run_with_git_disabled(self):
        def forbidden(*args, **kwargs):
            self.fail("a fixed comparison consulted Git")

        for name in (
            "test_result_keeps_the_active_command_and_three_pinned_parents_in_order",
            "test_mislabelled_parent_fails_only_its_own_comparison",
            "test_overwritten_or_reordered_history_fails_only_the_history_comparison",
            "test_fixed_digests_need_original_key_order_indent_2_and_the_trailing_newline",
            "test_ascii_escaped_serialization_fails_only_the_b18_digest",
            "test_retained_legacy_readback_pins_equal_the_stored_b18_parent",
        ):
            with self.subTest(comparison=name):
                result = self.rerun(name, git_run=forbidden, git_stores=forbidden, git_original=forbidden)
                self.assertEqual((failed(result), skipped(result)), ([], []))

    def test_malformed_b14_blob_fails_only_its_git_comparisons(self):
        entries = self.stored_parents()
        paths = [f"{revision}:{RESULT_PATH}" for _, revision, _ in PARENTS]
        blobs = dict(zip(paths, (preserved(entry["result"]) for entry in entries), strict=True))
        blobs[paths[1]] = b"{"

        def available_blob(*command):
            if command[:2] == ("cat-file", "-e"):
                return subprocess.CompletedProcess(command, 0 if command[2] in blobs else 1)
            self.assertEqual(command[0], "show")
            return subprocess.CompletedProcess(command, 0, stdout=blobs[command[1]])

        for name, subjects in GIT_COMPARISONS.items():
            with self.subTest(comparison=name):
                with patch(f"{__name__}.git_run", side_effect=available_blob) as queries:
                    result = self.rerun(name)
                expected = [command for index in subjects
                            for command in (call("cat-file", "-e", paths[index]), call("show", paths[index]))]
                self.assertEqual(queries.call_args_list, expected)
                self.assertEqual((result.failures, skipped(result)), ([], []))
                if 1 in subjects:
                    (_, detail), = result.errors
                    self.assertIn("json.decoder.JSONDecodeError", detail)
                else:
                    self.assertEqual(result.errors, [])

    def test_unborn_checkout_keeps_fixed_checks_and_skips_only_git_comparisons(self):
        with TemporaryDirectory(prefix="unborn-git-") as scratch:
            worktree = Path(scratch).resolve()
            env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            env.update(GIT_DIR=str(worktree / ".git"), GIT_WORK_TREE=str(worktree),
                       GIT_CEILING_DIRECTORIES=str(worktree.parent), GIT_CONFIG_NOSYSTEM="1",
                       GIT_CONFIG_GLOBAL=os.devnull)

            run = git_run

            def isolated_git(*command):
                return run(*command, cwd=worktree, env=env)

            initialized = isolated_git("init", "--quiet", "--template=", "--initial-branch=fixture")
            self.assertIsNotNone(initialized, "the unborn checkout requires a Git executable")
            self.assertEqual(initialized.returncode, 0, initialized.stderr)
            head = isolated_git("symbolic-ref", "HEAD")
            self.assertEqual((head.returncode, head.stdout), (0, b"refs/heads/fixture\n"))
            self.assertNotEqual(isolated_git("rev-parse", "--verify", "HEAD^{commit}").returncode, 0)

            def forbidden_reader(_):
                self.fail("an unavailable blob reached the Git reader")

            paths = [f"{revision}:{RESULT_PATH}" for _, revision, _ in PARENTS]
            with patch(f"{__name__}.git_run", side_effect=isolated_git):
                self.assertFalse(git_stores("HEAD^{commit}"))
                for path in paths:
                    self.assertFalse(git_stores(path), path)
                probe = self.rerun("test_availability_probe_reads_git_and_never_the_reader")
                self.assertEqual((failed(probe), skipped(probe)), ([], []))

            for name, subjects in GIT_COMPARISONS.items():
                with self.subTest(comparison=name):
                    with patch(f"{__name__}.git_run", side_effect=isolated_git) as queries:
                        result = self.rerun(name, git_original=forbidden_reader)
                    self.assertEqual(queries.call_args_list, [call("cat-file", "-e", paths[i]) for i in subjects])
                    self.assertEqual((failed(result), skipped(result)), ([], sorted(unstored(i) for i in subjects)))

            changed = self.read_result()
            del changed["prior_results"][1]["result"]["negatives"]["live"]
            receipt = worktree / RESULT.name
            receipt.write_bytes(preserved(changed))
            name = "test_stored_parents_equal_the_git_objects_where_accessible"
            with patch(f"{__name__}.RESULT", receipt):
                result = self.rerun(name, git_run=isolated_git, git_original=forbidden_reader)
            self.assertEqual((failed(result), result.errors), ([name], []))
            (subtest, detail), = result.failures
            self.assertIn(PARENTS[1][0], subtest.id())
            self.assertIn("['digest']", detail)
            self.assertEqual(skipped(result), sorted(unstored(i) for i in range(len(PARENTS))))

    def test_deleted_b14_negative_fails_only_the_b14_comparison(self):
        entries = self.stored_parents()
        raw = RESULT.read_bytes()
        negatives = entries[1]["result"]["negatives"]
        self.assertEqual(list(negatives), [
            "original_selection", "archived_video_without_preflight", "same_label_wrong_build",
            "gap_crossing_action", "remaining_controls", "live",
        ])
        for with_git in (False, True):
            with self.subTest(git=with_git):
                original = self.original(1) if with_git else None
                for negative in negatives:
                    with self.subTest(deleted=negative):
                        mutated = copy.deepcopy(entries)
                        del mutated[1]["result"]["negatives"][negative]
                        self.assertEqual(parent_legs(mutated[1], PARENTS[1], original),
                                         ["digest"] + (["git"] if with_git else []))
                        self.assertEqual(parent_legs(mutated[0], PARENTS[0]), [])
                        self.assertEqual(parent_legs(mutated[2], PARENTS[2]), [])
        self.assertEqual(RESULT.read_bytes(), raw)

    def test_changed_b18_readback_pin_fails_only_the_b18_comparison(self):
        entries = self.stored_parents()
        raw = RESULT.read_bytes()
        for with_git in (False, True):
            with self.subTest(git=with_git):
                original = self.original(2) if with_git else None
                for oracle, pin in B18_READBACK_PINS:
                    with self.subTest(pin=f"oracles.{oracle}.{pin}"):
                        mutated = copy.deepcopy(entries)
                        readback = mutated[2]["result"]["oracles"][oracle]
                        readback[pin] = changed_pin(readback[pin])
                        self.assertEqual(parent_legs(mutated[2], PARENTS[2], original),
                                         ["digest"] + (["git"] if with_git else []))
                        self.assertEqual(parent_legs(mutated[0], PARENTS[0]), [])
                        self.assertEqual(parent_legs(mutated[1], PARENTS[1]), [])
        self.assertEqual(RESULT.read_bytes(), raw)

    def test_repinned_mutation_is_refused_by_the_parsed_original(self):
        entries = self.stored_parents()
        # A re-pinned label and pin hide one changed digit from the digest comparison.
        mutated = copy.deepcopy(entries[2])
        readback = mutated["result"]["oracles"]["fresh_readback"]
        readback["pilot_sha256"] = changed_pin(readback["pilot_sha256"])
        unit, revision, _ = PARENTS[2]
        repinned = (unit, revision, digest(preserved(mutated["result"])))
        mutated["sha256"] = repinned[2]
        self.assertEqual(parent_legs(mutated, repinned), [])
        self.assertEqual(parent_legs(entries[2], repinned), ["digest"])
        with self.subTest(parent=unit, leg="git"):
            original = self.original(2)
            self.assertEqual(parent_legs(mutated, repinned, original), ["git"])
            self.assertEqual(parent_legs(entries[2], PARENTS[2], original), [])

    def test_mislabelled_parent_fails_only_its_own_comparison(self):
        entries = self.stored_parents()
        for index, parent in enumerate(PARENTS):
            for field, label in (("unit", UNIT), ("revision", PARENTS[(index + 1) % len(PARENTS)][1])):
                with self.subTest(parent=parent[0], field=field):
                    mutated = copy.deepcopy(entries)
                    mutated[index][field] = label
                    self.assertEqual(parent_legs(mutated[index], parent), ["identity"])
                    self.assertEqual([parent_legs(mutated[other], PARENTS[other])
                                      for other in range(len(PARENTS)) if other != index], [[], []])

    def test_overwritten_or_reordered_history_fails_only_the_history_comparison(self):
        record = self.read_result()
        entries = self.stored_parents()
        # 5b0ae11ca stored one bare parent under its own unit instead of appending it.
        bare = {key: value for key, value in record.items() if key != "prior_results"}
        self.assertEqual(history_legs({**bare, "unit": PARENTS[2][0]}), ["layout", "unit", "parents"])
        for mutation, changed, leg in (
            ("parent_unit", {**record, "unit": PARENTS[2][0]}, "unit"),
            ("inactive_command", {**record, "tests_cmd": TESTS_CMD.replace(" -- ", " ")}, "tests_cmd"),
            ("founding_parent_dropped", {**record, "prior_results": entries[1:]}, "parents"),
            ("parents_reordered", {**record, "prior_results": [entries[0], entries[2], entries[1]]}, "parents"),
        ):
            with self.subTest(mutation=mutation):
                self.assertEqual(history_legs(changed), [leg])
                if leg != "parents":
                    self.assertEqual([parent_legs(entry, parent) for entry, parent in
                                      zip(changed["prior_results"], PARENTS, strict=True)], [[], [], []])

    def test_fixed_digests_need_original_key_order_indent_2_and_the_trailing_newline(self):
        entries = self.stored_parents()
        for entry, (unit, _, pinned) in zip(entries, PARENTS, strict=True):
            result = entry["result"]
            # The parents were written in this order, which is not sorted.
            self.assertEqual(list(result), ["unit", "tests_cmd", "files", "oracles", "negatives", "notes"])
            for serialization, data in (
                ("preserved", preserved(result)),
                ("sorted_keys", (json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()),
                ("indent_4", (json.dumps(result, indent=4, ensure_ascii=False) + "\n").encode()),
                ("no_trailing_newline", json.dumps(result, indent=2, ensure_ascii=False).encode()),
            ):
                with self.subTest(parent=unit, serialization=serialization):
                    self.assertEqual(digest(data) == pinned, serialization == "preserved")

    def test_ascii_escaped_serialization_fails_only_the_b18_digest(self):
        entries = self.stored_parents()
        # json.dumps escapes non-ASCII by default. That keeps the two ASCII parents and loses B18's em dash.
        escaped = [digest((json.dumps(entry["result"], indent=2) + "\n").encode()) for entry in entries]
        self.assertEqual(escaped[:2], [pinned for _, _, pinned in PARENTS[:2]])
        self.assertNotEqual(escaped[2], PARENTS[2][2])

    def test_retained_legacy_readback_pins_equal_the_stored_b18_parent(self):
        stored = self.stored_parents()[2]["result"]["oracles"]["legacy_readback"]
        example = HERE.parent / "fixture_example"
        pin, _ = read_pins(example)
        self.assertEqual((pin, stored["LEGACY_PIN"]), (LEGACY_PIN, LEGACY_PIN))
        with directory(example / "result") as root:
            legacy = json.loads(read_pinned(root, RECEIPT, MAX_RECORD, LEGACY_PIN))
            ref, = legacy["receipts"]
            historical = json.loads(read_pinned(root, ref["path"], MAX_RECORD, ref["sha256"]))
        self.assertEqual((stored["slot"], stored["terminal"], stored["rc"], stored["receipt_schema"]),
                         (legacy["slot"], legacy["terminal"], legacy["rc"], legacy["schema"]))
        self.assertEqual((stored["receipt"], stored["pilot"]), (
            "components/video-rea/factory/re_factory/live_observe/fixture_example/result/receipt.json",
            "components/video-rea/factory/re_factory/live_observe/fixture_example/result/pilot.json",
        ))
        self.assertEqual((ref["path"], ref["sha256"], historical["schema"]),
                         ("pilot.json", LEGACY_PILOT_PIN, stored["pilot_schema"]))
        self.assertEqual(stored["pilot_sha256"], LEGACY_PILOT_PIN)
