# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the offline fixture and reject substituted run evidence."""

from dataclasses import replace
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from source.records import canonical, digest
from workflow_graph.evidence import SEGMENT_SCHEMA

from . import verifier
from .capture import APPLICATION, CAPTURE, COMPONENT, archive_path, build_archive, launch, module
from .package_facts import MEMBER, reopen_package
from .verifier import FACTS, JOURNAL, RECEIPT, Trial, verify_run


class OwnedWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = TemporaryDirectory(prefix="owned-workflow-")
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.evidence = cls.root / "evidence"
        cls.custody = cls.root / "custody"
        output = module("demo.owned_workflow", "--out", cls.evidence, "--custody", cls.custody)
        cls.receipt = json.loads(output)
        cls.witness = json.loads((cls.evidence / CAPTURE).read_bytes())
        journal = json.loads((cls.custody / JOURNAL).read_bytes())
        cls.trial = Trial(journal["inputs"].encode("ascii"), tuple(journal["panels"]))
        cls.manifest_pins = cls.receipt["manifest_sha256"]
        cls.build_sha256 = cls.receipt["archive_sha256"]
        cls.capture_sha256 = cls.receipt["capture_sha256"]

    def setUp(self):
        work = TemporaryDirectory(prefix="contrast-", dir=self.root)
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)

    def test_capture_cuts_and_independent_graph_reopen(self):
        self.assertEqual(digest((self.evidence / CAPTURE).read_bytes()), self.capture_sha256)
        self.assertEqual(self.witness["archive_sha256"], self.build_sha256)
        self.assertEqual(self.witness["source"], "zipapp_stdout_bgra")
        self.assertEqual(self.witness["renderer"], {"name": "Pillow", "version": "10.2.0"})
        self.assertEqual(self.receipt, json.loads((self.evidence / RECEIPT).read_bytes()))
        for index, pin in enumerate(self.manifest_pins):
            cut = self.evidence / f"cut-{index}"
            data = (cut / f"{pin}.json").read_bytes()
            manifest = json.loads(data)
            self.assertEqual(digest(data), pin)
            self.assertEqual(manifest["schema"], SEGMENT_SCHEMA)
            self.assertEqual(manifest["origin"], "fixture")
            self.assertEqual(manifest["visibility"], "private")
            self.assertIs(manifest["promotion"], False)
            self.assertEqual(set(manifest["clock"]), {"parent.tsv", "kept.tsv", "pixels.framehash"})
            self.assertEqual(manifest["inventory"],
                             f"af://sha256/{digest((cut / 'gui' / 'segmentation.json').read_bytes())}")
            self.assertTrue((cut / "w1" / "frames.manifest.json").is_file())
        facts, graph_sha256 = verify_run(self.evidence, self.manifest_pins, self.capture_sha256, self.trial)
        self.assertEqual(graph_sha256, self.receipt["graph_sha256"])
        self.assertEqual(digest(canonical(facts)), self.receipt["package_facts_sha256"])
        graph = json.loads((self.evidence / "graph" / "workflow_graph.json").read_bytes())
        self.assertEqual(len(graph["occurrences"]), 8)
        self.assertEqual(len(graph["nodes"]), 3)
        self.assertEqual(len(graph["transitions"]), 6)
        self.assertTrue(any(edge["scope"] == "between_cuts" for edge in graph["transitions"]))
        branch_from = graph["occurrences"][0]["state"]
        self.assertEqual(len({edge["to"] for edge in graph["transitions"] if edge["from"] == branch_from}), 2)
        self.assertEqual(graph["occurrences"][0]["state"], graph["occurrences"][1]["state"])
        self.assertNotEqual(graph["occurrences"][0]["id"], graph["occurrences"][1]["id"])
        self.assertTrue(all(edge["action"] == "unknown" for edge in graph["transitions"]))
        self.assertEqual((self.custody / JOURNAL).stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.evidence / JOURNAL).exists())
        self.assertFalse(any("journal" in path.name for path in self.evidence.rglob("*")))
        self.assertNotIn("inputs", self.witness)
        self.assertNotIn("panels", self.witness)

    def test_package_facts_tile_the_executed_member(self):
        path = archive_path(self.evidence, self.build_sha256)
        self.assertEqual(digest(path.read_bytes()), self.build_sha256)
        with ZipFile(path) as archive:
            self.assertEqual(archive.namelist(), [MEMBER])
            source = archive.read(MEMBER)
        facts = reopen_package(path, self.build_sha256)
        self.assertEqual(canonical(facts), (self.evidence / FACTS).read_bytes())
        self.assertEqual(facts["member"], {"path": MEMBER, "bytes": len(source), "sha256": digest(source)})
        self.assertEqual((facts["origin"], facts["visibility"], facts["promotion"]), ("fixture", "private", False))
        self.assertEqual(
            [(row["from"], row["action"], row["to"]) for row in facts["actions"]],
            [("Start", "1", "Details"), ("Start", "2", "Options"), ("Details", "b", "Start"),
             ("Options", "b", "Start")],
        )
        covered = [row["span"] for row in facts["actions"]]
        self.assertEqual(
            [source[span["offset"]:span["offset"] + span["length"]] for span in covered],
            [b'("Start", "1"): "Details"', b'("Start", "2"): "Options"',
             b'("Details", "b"): "Start"', b'("Options", "b"): "Start"'],
        )
        self.assertTrue(facts["unsupported_ranges"])
        position = 0
        for span in sorted(covered + facts["unsupported_ranges"], key=lambda span: span["offset"]):
            self.assertEqual(span["offset"], position)
            self.assertGreater(span["length"], 0)
            end = position + span["length"]
            self.assertEqual(span["sha256"], digest(source[position:end]))
            position = end
        self.assertEqual(position, len(source))

    def test_same_label_and_pixels_cannot_replace_launched_archive(self):
        alternative_source = self.work / MEMBER
        alternative_source.write_bytes(APPLICATION.read_bytes() + b"\n# Repacked owned build.\n")
        alternative_sha = build_archive(self.work, alternative_source)
        alternative = archive_path(self.work, alternative_sha)
        original = archive_path(self.evidence, self.build_sha256)
        self.assertNotEqual(alternative_sha, self.build_sha256)
        self.assertEqual(reopen_package(alternative, alternative_sha)["label"],
                         reopen_package(original, self.build_sha256)["label"])
        self.assertEqual(launch(alternative.read_bytes(), self.trial.inputs),
                         launch(original.read_bytes(), self.trial.inputs))
        evidence = self.work / "substituted"
        copytree(self.evidence, evidence)
        archive_path(evidence, self.build_sha256).write_bytes(alternative.read_bytes())
        with self.assertRaisesRegex(ValueError, "digest mismatch for .*pyz"):
            verify_run(evidence, self.manifest_pins, self.capture_sha256, self.trial)

    def test_uniform_pts_shift_with_identical_pixels_refused_at_capture_binding(self):
        evidence = self.work / "pts"
        copytree(self.evidence, evidence)
        pins = {}
        for name in ("parent.tsv", "kept.tsv"):
            path = evidence / name
            shifted = []
            for line in path.read_text().splitlines():
                n, ni, pts, base = line.split()
                shifted.append(f"{n} {ni} {int(pts) + 1000} {base}\n")
            path.write_text("".join(shifted))
            pins[name] = digest(path.read_bytes())
        self.assertEqual((self.evidence / "pixels.framehash").read_bytes(),
                         (evidence / "pixels.framehash").read_bytes())
        forged = []
        for index, pin in enumerate(self.manifest_pins):
            cut = evidence / f"cut-{index}"
            manifest = json.loads((cut / f"{pin}.json").read_bytes())
            manifest["clock"].update(pins)
            for sample in manifest["samples"]:
                sample["pts"] += 1000
            data = canonical(manifest)
            path = cut / f"{digest(data)}.json"
            path.write_bytes(data)
            forged.append(path)
        shifted_graph = evidence / "shifted-graph"
        module("workflow_graph", *forged, "--out", shifted_graph)
        module("workflow_graph", *forged, "--out", shifted_graph, "--self-check")
        with self.assertRaisesRegex(ValueError, "absolute PTS disagrees with captured run"):
            verify_run(evidence, [path.stem for path in forged], self.capture_sha256, self.trial)

    def test_foreign_member_and_nonliteral_action_refused(self):
        path = self.work / "foreign.pyz"
        with ZipFile(path, "w") as archive:
            archive.writestr(MEMBER, APPLICATION.read_bytes())
            archive.writestr("foreign.py", "")
        with self.assertRaisesRegex(ValueError, "member allowlist mismatch"):
            reopen_package(path, digest(path.read_bytes()))
        path = self.work / "dynamic.pyz"
        source = APPLICATION.read_bytes().replace(b'("Start", "1"): "Details"', b'("Start", "1"): str("Details")')
        with ZipFile(path, "w") as archive:
            archive.writestr(MEMBER, source)
        with self.assertRaisesRegex(ValueError, "expected a nonempty Python string literal"):
            reopen_package(path, digest(path.read_bytes()))

    def test_wrong_journal_and_incomplete_cuts_refused(self):
        alternate = "Options" if self.trial.panels[2] == "Details" else "Details"
        wrong = replace(self.trial, panels=(*self.trial.panels[:2], alternate, *self.trial.panels[3:]))
        with self.assertRaisesRegex(ValueError, "visible panel disagrees with verifier journal"):
            verify_run(self.evidence, self.manifest_pins, self.capture_sha256, wrong)
        with self.assertRaisesRegex(ValueError, "cuts omit captured occurrences"):
            verify_run(self.evidence, self.manifest_pins[:-1], self.capture_sha256, self.trial)

    def test_same_color_swapped_titles_and_controls_refused(self):
        original = APPLICATION.read_bytes()
        for swapped in ("title", "controls", "title-and-controls"):
            with self.subTest(swapped=swapped):
                work = self.work / swapped
                work.mkdir()
                source_path = work / MEMBER
                source = original.replace(
                    b"    color, hint = PANELS[panel]\n",
                    b"    color, hint = PANELS[panel]\n"
                    b'    other = {"Details": "Options", "Options": "Details"}.get(panel, panel)\n',
                )
                if swapped != "controls":
                    source = source.replace(b"draw.text((13, 44), panel,", b"draw.text((13, 44), other,")
                if swapped != "title":
                    source = source.replace(b"draw.text((13, 64), hint,", b"draw.text((13, 64), PANELS[other][1],")
                source_path.write_bytes(source)
                with patch.object(verifier, "build_archive", side_effect=lambda out: build_archive(out, source_path)):
                    with self.assertRaisesRegex(ValueError, "visible panel disagrees with verifier journal"):
                        verifier.exercise(work / "evidence", work / "custody")
                self.assertFalse((work / "evidence" / RECEIPT).exists())
                self.assertFalse((work / "custody" / JOURNAL).exists())

    def test_journal_absent_during_production_and_reopened_from_custody(self):
        evidence, custody = self.work / "evidence", self.work / "custody"
        journal_path = custody / JOURNAL
        source_path = self.work / MEMBER
        # The launched app has the verifier's UID and attempts to read the exact journal path.
        probe = (
            "    try:\n"
            f"        with open({str(journal_path)!r}, 'rb') as journal:\n"
            "            journal.read()\n"
            "    except FileNotFoundError:\n"
            "        pass\n"
            "    else:\n"
            "        raise SystemExit('journal was readable during capture')\n"
        )
        source_path.write_bytes(APPLICATION.read_bytes().replace(b"    main()\n", probe.encode() + b"    main()\n"))

        def checked_build(out):
            self.assertFalse(journal_path.exists(), "journal present during build")
            sha256 = build_archive(out, source_path)
            self.assertFalse(journal_path.exists(), "journal published during build")
            return sha256

        real_run = subprocess.run
        producer_modules = []
        capture_inputs = []

        def checked_run(argv, **kwargs):
            self.assertFalse(journal_path.exists(), f"journal present before {argv[:4]}")
            result = real_run(argv, **kwargs)
            self.assertFalse(journal_path.exists(), f"journal present after {argv[:4]}")
            if argv[1:3] == ("-B", "-m"):
                producer_modules.append((argv[3], "--self-check" in argv))
            if argv[1:3] == ("-I", "-B"):
                capture_inputs.append(kwargs["input"])
            return result

        with (patch.object(verifier, "build_archive", side_effect=checked_build),
              patch.object(subprocess, "run", side_effect=checked_run)):
            receipt = verifier.exercise(evidence, custody)

        self.assertEqual(
            producer_modules,
            [("source", False), ("segment", False)] * len(receipt["manifest_sha256"])
            + [("workflow_graph", False), ("workflow_graph", True)],
        )
        journal = json.loads(journal_path.read_bytes())
        self.assertEqual(journal_path.stat().st_mode & 0o777, 0o600)
        reopened = Trial(journal["inputs"].encode("ascii"), tuple(journal["panels"]))
        self.assertEqual(capture_inputs, [reopened.inputs])
        graph = (evidence / "graph" / "workflow_graph.json").read_bytes()
        self.assertEqual(digest(graph), receipt["graph_sha256"])
        facts = (evidence / FACTS).read_bytes()
        self.assertEqual(digest(facts), receipt["package_facts_sha256"])
        verifier.verify_trial(evidence, json.loads(graph), json.loads(facts), reopened)

    def test_live_refused_before_creating_output_or_custody(self):
        out, custody = self.work / "out", self.work / "custody"
        result = subprocess.run(
            [sys.executable, "-B", "-m", "demo.owned_workflow", "--live", "--out", out,
             "--custody", custody], cwd=COMPONENT, capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 3)
        self.assertIn(b"LIVE_EXECUTION_PARKED", result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertFalse(out.exists())
        self.assertFalse(custody.exists())
