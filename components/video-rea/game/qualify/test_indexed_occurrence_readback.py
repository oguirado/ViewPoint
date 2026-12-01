# SPDX-License-Identifier: AGPL-3.0-only
"""Check every public index boundary and reject independently resealed mutations."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory.re_factory.kernel import canonical_s
from game.qualify.indexed_occurrence_readback import read_indexed_occurrences
from game.qualify import test_modality_controls as fixture


INDEX_BUILD_SCHEMA = "rea.game.modality_index_build/v1"
RESULT_SCHEMA = "rea.game.modality_result/v1"


class IndexedOccurrenceReadbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixture.ModalityControlsTests()
        cls.fixture.setUpClass()

    def setUp(self):
        self.scratch = Path(self.enterContext(TemporaryDirectory(dir=fixture.HERE)))
        self.bundle = self.fixture.fixture()

    def write(self, name, document):
        path = self.scratch / f"{name}.json"
        raw = canonical_s(document)
        path.write_bytes(raw)
        return str(path), sha256(raw).hexdigest()

    def sources(self):
        assignment, *journals = self.bundle
        for journal in journals:
            journal["assignment_sha256"] = fixture.digest(assignment)
        names = ("assignment", *fixture.SIDES)
        sources = tuple(self.write(name, doc) for name, doc in zip(names, self.bundle, strict=True))
        args = ["--modality-canary", fixture.CANARY]
        for name, (path, pin) in zip(names, sources, strict=True):
            args.extend((f"--modality-{name}", path, f"--modality-{name}-sha256", pin))
        return sources, args

    def build(self, args):
        report = self.fixture.command(*args, "--build-modality-index")
        self.assertEqual((INDEX_BUILD_SCHEMA, "fixture", "PASS"),
                         (report["schema"], report["origin"], report["status"]))
        index = report["index"]
        self.assertEqual(("rea.game.modality_occurrence_index/v1", "fixture", False),
                         (index["schema"], index["origin"], index["promotion"]))
        source = self.write("index", index)
        self.assertEqual(source[1], report["index_sha256"])
        return index, source

    @staticmethod
    def seek_options(index, identity, boundary):
        return ("--modality-index", index[0], "--modality-index-sha256", index[1],
                "--modality-assignment-id", identity, "--modality-boundary", str(boundary))

    def assert_case(self, readback, sequential):
        for field in ("assignment_id", "fixture", "resets", "terminals", "verdict",
                      "first_divergence", "verified_prefix_occurrences"):
            self.assertEqual(sequential[field], readback[field], field)

    def test_every_boundary_of_the_public_bank_reopens_in_order(self):
        sources, args = self.sources()
        sequential = self.fixture.command(*args)
        self.fixture.assert_complete_match(sequential)
        index, index_source = self.build(args)
        self.assertEqual(dict(zip(("assignment", *fixture.SIDES), [source[1] for source in sources], strict=True)),
                         index["input_sha256"])
        selected = "v1-cross-001/a/vision-only"
        report = self.fixture.command(*args, *self.seek_options(index_source, selected, 3))
        self.assertEqual((RESULT_SCHEMA, "PASS"), (report["schema"], report["status"]))
        self.assert_case(report["indexed_readback"], self.fixture.case(sequential, fixture.CROSS, "vision-only"))
        self.assertEqual(21, len(index["cases"]))
        by_side = {side: {row["assignment_id"]: row for row in doc["replays"]}
                   for side, doc in zip(fixture.SIDES, self.bundle[1:], strict=True)}
        checked = 0
        for arm, scope in sequential["arms"].items():
            for case in scope["cases"]:
                identity = case["assignment_id"]
                positions = [*range(case["scheduled_occurrences"]), None]
                self.assertEqual(positions, [pos["tick"] for pos in index["cases"][identity]["boundaries"]])
                for ordinal, tick in enumerate(positions):
                    with self.subTest(assignment=identity, boundary=ordinal):
                        result = read_indexed_occurrences(*sources, index_source, identity, ordinal,
                                                          origin="fixture", canary=fixture.CANARY)
                        self.assert_case(result, case)
                        self.assertEqual(arm, result["modality"])
                        expected_boundary = {"ordinal": ordinal, "tick": tick,
                                             "offsets": dict.fromkeys(fixture.SIDES, ordinal)}
                        self.assertEqual(expected_boundary, result["boundary"])
                        for side in fixture.SIDES:
                            expected = by_side[side][identity]["occurrences"]
                            self.assertEqual(expected[:ordinal], result["occurrences_before_boundary"][side])
                            self.assertEqual(expected[ordinal:], result["occurrences_from_boundary"][side])
                        checked += 1
        self.assertEqual(129, checked)

    def test_both_seeks_preserve_the_bank_failure_and_selected_branch_verdict(self):
        arm = "vision-only"
        replay = self.fixture.row(self.bundle[2], fixture.CROSS, arm)
        replay["occurrences"][3]["vision"]["presentation"]["pts_ticks"] += 1
        self.fixture.row(self.bundle[2], fixture.CROSS, "binary-only")["terminal"] = "unknown"
        _, args = self.sources()

        sequential = self.fixture.command(*args)
        self.assertEqual((RESULT_SCHEMA, "FAIL"), (sequential["schema"], sequential["status"]))
        self.assertEqual("abstain", self.fixture.case(sequential, fixture.CROSS, "binary-only")["verdict"])

        index, source = self.build(args)
        for branch, verdict in (("a", "mismatch"), ("b", "match")):
            with self.subTest(branch=branch):
                identity = f"v1-cross-001/{branch}/{arm}"
                self.assertEqual(verdict, index["cases"][identity]["verdict"])
                indexed = self.fixture.command(*args, *self.seek_options(source, identity, 3))
                self.assertEqual((RESULT_SCHEMA, "FAIL"), (indexed["schema"], indexed["status"]))
                readback = indexed["indexed_readback"]
                self.assert_case(readback, self.fixture.case(sequential, (*fixture.CROSS[:-1], branch), arm))
                self.assertEqual(verdict, readback["verdict"])
                self.assertEqual(source[1], readback["index_sha256"])
                self.assertEqual(sequential["input_sha256"], readback["input_sha256"])
                self.assertEqual({"ordinal": 3, "tick": 3, "offsets": dict.fromkeys(fixture.SIDES, 3)},
                                 readback["boundary"])
                issue = readback["first_divergence"]
                if verdict == "mismatch":
                    self.assertEqual((3, "presentation.pts_ticks", 60, 61),
                                     tuple(issue[key] for key in ("tick", "field", "expected", "observed")))
                else:
                    self.assertIsNone(issue)

    def test_index_build_error_keeps_the_build_schema(self):
        _, args = self.sources()
        args[args.index("--modality-assignment-sha256") + 1] = "f" * 64
        report = self.fixture.command(*args, "--build-modality-index")
        self.assertEqual((INDEX_BUILD_SCHEMA, "fixture", "FAIL"),
                         (report["schema"], report["origin"], report["status"]))
        self.assertIn("digest mismatch", report["reason"])
        self.assertTrue({"index", "index_sha256", "indexed_readback"}.isdisjoint(report))

    def test_fresh_cli_keeps_earliest_divergence_unknown_terminal_and_tied_occurrences(self):
        arm = "joined"
        original, reconstruction = [self.fixture.row(doc, fixture.CROSS, arm) for doc in self.bundle[1:]]
        for replay in (original, reconstruction):
            replay["terminal"] = "unknown"
            for occurrence in replay["occurrences"][1:4]:
                occurrence["event_t_us"] = 25
        reconstruction["occurrences"][3]["vision"]["presentation"]["pts_ticks"] = 61
        reconstruction["occurrences"][4]["event_t_us"] = 26
        sources, args = self.sources()
        sequential = self.fixture.case(self.fixture.command(*args), fixture.CROSS, arm)
        index, index_source = self.build(args)
        identity = original["assignment_id"]
        positions = [0, 1, 2, 3, 4, None]
        self.assertEqual(positions, [pos["tick"] for pos in index["cases"][identity]["boundaries"]])
        for ordinal, tick in enumerate(positions):
            with self.subTest(boundary=ordinal):
                report = self.fixture.command(*args, *self.seek_options(index_source, identity, ordinal))
                self.assertEqual(("fixture", "FAIL"), (report["origin"], report["status"]))
                result = report["indexed_readback"]
                self.assert_case(result, sequential)
                self.assertEqual(sources[2][1], result["input_sha256"]["reconstruction"])
                self.assertEqual(tick, result["boundary"]["tick"])
                self.assertEqual(dict.fromkeys(fixture.SIDES, "unknown"), result["terminals"])
                divergence = result["first_divergence"]
                self.assertEqual((3, "presentation.pts_ticks", 60, 61, "reconstruction"),
                                 tuple(divergence[key] for key in ("tick", "field", "expected", "observed", "side")))
                self.assertEqual(3, divergence["scheduled_presentation"]["frame_index"])
                for side, shifted_pts in zip(fixture.SIDES, (60, 61), strict=True):
                    rows = result["occurrences_before_boundary"][side] + result["occurrences_from_boundary"][side]
                    self.assertEqual(positions[:-1], [row["tick"] for row in rows])
                    repeated = [rows[i] for i in (1, 3)]
                    self.assertEqual((25, 25), tuple(row["event_t_us"] for row in repeated))
                    visuals = [row["vision"] for row in repeated]
                    self.assertEqual(visuals[0]["rgb_sha256"], visuals[1]["rgb_sha256"])
                    self.assertEqual((20, shifted_pts), tuple(row["presentation"]["pts_ticks"] for row in visuals))

    def test_missing_repeat_in_journal_keeps_the_scheduled_boundary_and_side_offsets(self):
        arm = "vision-only"
        row = self.fixture.row(self.bundle[2], fixture.CROSS, arm)
        identity = row["assignment_id"]
        del row["occurrences"][3]
        _, args = self.sources()
        sequential = self.fixture.case(self.fixture.command(*args), fixture.CROSS, arm)
        _, index_source = self.build(args)
        for ordinal, reconstruction_offset, expected_ticks in ((3, 3, [4]), (4, 3, [4]), (5, 4, [])):
            with self.subTest(boundary=ordinal):
                report = self.fixture.command(*args, *self.seek_options(index_source, identity, ordinal))
                result = report["indexed_readback"]
                self.assertEqual("FAIL", report["status"])
                self.assert_case(result, sequential)
                self.assertEqual({"original": ordinal, "reconstruction": reconstruction_offset},
                                 result["boundary"]["offsets"])
                suffix = result["occurrences_from_boundary"]["reconstruction"]
                self.assertEqual(expected_ticks, [event["tick"] for event in suffix])
                issue = result["first_divergence"]
                self.assertEqual((3, "missing_occurrence", ["reconstruction"]),
                                 (issue["tick"], issue["field"], issue["missing_sides"]))

    def test_terminal_only_divergence_reopens_at_end(self):
        arm = "binary-only"
        row = self.fixture.row(self.bundle[2], fixture.CROSS, arm)
        row["terminal"] = "unknown"
        _, args = self.sources()
        sequential = self.fixture.command(*args)
        self.assertEqual((RESULT_SCHEMA, "INCOMPLETE"), (sequential["schema"], sequential["status"]))
        _, index_source = self.build(args)
        report = self.fixture.command(*args, *self.seek_options(index_source, row["assignment_id"], 5))
        result = report["indexed_readback"]
        self.assertEqual("INCOMPLETE", report["status"])
        self.assert_case(result, self.fixture.case(sequential, fixture.CROSS, arm))
        self.assertEqual("abstain", result["verdict"])
        self.assertEqual({"original": "completed", "reconstruction": "unknown"}, result["terminals"])
        self.assertEqual({"tick": 4, "field": "terminal", "expected": "completed", "observed": "unknown"},
                         result["first_divergence"])
        self.assertEqual(dict.fromkeys(fixture.SIDES, []), result["occurrences_from_boundary"])

        selected = "v1-cross-001/a/vision-only"
        report = self.fixture.command(*args, *self.seek_options(index_source, selected, 5))
        self.assertEqual((RESULT_SCHEMA, "INCOMPLETE"), (report["schema"], report["status"]))
        self.assert_case(report["indexed_readback"], self.fixture.case(sequential, fixture.CROSS, "vision-only"))
        self.assertEqual("match", report["indexed_readback"]["verdict"])

    def test_missing_replay_retains_absence_and_frozen_reset_binding(self):
        arm = "binary-only"
        row = self.fixture.row(self.bundle[2], fixture.CROSS, arm)
        self.bundle[2]["replays"].remove(row)
        _, args = self.sources()
        sequential = self.fixture.case(self.fixture.command(*args), fixture.CROSS, arm)
        index, index_source = self.build(args)
        identity = row["assignment_id"]
        self.assertEqual(row["reset"], index["cases"][identity]["resets"]["reconstruction"])
        report = self.fixture.command(*args, *self.seek_options(index_source, identity, 5))
        result = report["indexed_readback"]
        self.assertEqual("INCOMPLETE", report["status"])
        self.assert_case(result, sequential)
        self.assertEqual({"original": True, "reconstruction": False}, result["replay_present"])
        self.assertEqual("missing_replay", result["terminals"]["reconstruction"])
        self.assertEqual((0, "missing_replay"), (result["first_divergence"]["tick"], result["first_divergence"]["field"]))
        self.assertEqual({"original": 5, "reconstruction": 0}, result["boundary"]["offsets"])

    def test_resealed_index_mutations_are_refused_even_outside_requested_branch(self):
        row = self.fixture.row(self.bundle[2], fixture.CROSS, "vision-only")
        row["occurrences"][3]["vision"]["presentation"]["pts_ticks"] = 61
        _, args = self.sources()
        index, _ = self.build(args)
        selected = "v1-cross-001/a/binary-only"
        attacked = "v1-cross-001/a/vision-only"
        for mutation in ("foreign journal", "omitted repeat", "reordered entry", "changed reset", "changed side",
                         "changed branch", "changed modality", "changed assignment", "erased divergence",
                         "changed verdict", "wrong type"):
            with self.subTest(mutation=mutation):
                suspect = deepcopy(index)
                entry = suspect["cases"][attacked]
                boundaries = entry["boundaries"]
                if mutation == "foreign journal":
                    suspect["input_sha256"]["original"] = "a" * 64
                elif mutation == "omitted repeat":
                    self.assertEqual(3, boundaries.pop(3)["tick"])
                elif mutation == "reordered entry":
                    boundaries[1], boundaries[3] = boundaries[3], boundaries[1]
                elif mutation == "changed reset":
                    entry["resets"]["reconstruction"]["generation"] += 1
                elif mutation == "changed side":
                    resets = entry["resets"]
                    resets["original"], resets["reconstruction"] = resets["reconstruction"], resets["original"]
                elif mutation == "changed branch":
                    entry["fixture"]["arm"] = "b"
                elif mutation == "changed modality":
                    entry["modality"] = "joined"
                elif mutation == "changed assignment":
                    suspect["input_sha256"]["assignment"] = "b" * 64
                elif mutation == "erased divergence":
                    self.assertEqual(3, entry["first_divergence"]["tick"])
                    entry["first_divergence"] = None
                elif mutation == "changed verdict":
                    self.assertEqual("mismatch", entry["verdict"])
                    entry["verdict"] = "match"
                else:
                    boundaries[1]["offsets"]["original"] = True
                repinned = self.write("mutated-index", suspect)
                report = self.fixture.command(*args, *self.seek_options(repinned, selected, 0))
                self.assertEqual("FAIL", report["status"])
                self.assertIn("does not match the pinned assignment and journals", report["reason"])
                self.assertNotIn("indexed_readback", report)

    def test_index_from_a_distinct_valid_journal_is_refused(self):
        _, original_args = self.sources()
        arm = "vision-only"
        row = self.fixture.row(self.bundle[2], fixture.CROSS, arm)
        row["occurrences"][0]["event_t_us"] += 1
        _, foreign_args = self.sources()
        _, foreign_index = self.build(foreign_args)
        row["occurrences"][0]["event_t_us"] -= 1
        self.assertEqual(original_args, self.sources()[1])
        report = self.fixture.command(*original_args, *self.seek_options(foreign_index, row["assignment_id"], 0))
        self.assertEqual("FAIL", report["status"])
        self.assertIn("does not match the pinned assignment and journals", report["reason"])

    def test_index_pin_and_cursor_are_required_to_match(self):
        _, args = self.sources()
        _, source = self.build(args)
        identity = "v1-cross-001/a/vision-only"
        for pin, assigned, ordinal, reason in (
            ("f" * 64, identity, 0, "digest mismatch"),
            (source[1], "foreign-assignment", 0, "unknown indexed assignment"),
            (source[1], identity, -1, "boundary is out of range"),
            (source[1], identity, 6, "boundary is out of range"),
        ):
            with self.subTest(assignment=assigned, boundary=ordinal, reason=reason):
                report = self.fixture.command(*args, *self.seek_options((source[0], pin), assigned, ordinal))
                self.assertEqual("FAIL", report["status"])
                self.assertIn(reason, report["reason"])

    def test_live_and_heldout_modes_refuse_before_opening_inputs(self):
        seek = self.seek_options((str(self.scratch / "absent-index.json"), "a" * 64), "absent", 0)
        for mode in (("--build-modality-index",), seek):
            with self.subTest(mode=mode[0]):
                live = self.fixture.command(*mode, origin="live")
                heldout = self.fixture.command(*mode, "--phase-verification", str(self.scratch / "absent-phase"))
                self.assertEqual("INCOMPLETE", live["status"])
                self.assertIn("LIVE_EXECUTION_PARKED", live["reason"])
                self.assertEqual("INCOMPLETE", heldout["status"])
                self.assertIn("held-out custody inputs", heldout["reason"])
                schema = INDEX_BUILD_SCHEMA if mode[0] == "--build-modality-index" else RESULT_SCHEMA
                for report in (live, heldout):
                    self.assertEqual(schema, report["schema"])
                    self.assertTrue({"index", "index_sha256", "indexed_readback"}.isdisjoint(report))
