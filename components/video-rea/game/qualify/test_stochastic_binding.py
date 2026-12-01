# SPDX-License-Identifier: AGPL-3.0-only
from collections import Counter
from contextlib import redirect_stdout
from dataclasses import asdict
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from game.fit.tests import test_v2 as fit_fixtures
from game.qualify.__main__ import main


# Raw digest frozen independently of the observation file and its mutations.
ASSIGNMENT_PIN = "567fb00ff6f9c4e45282c07f0149caba61b88d7da2dc2694056c86558bb6d8a2"


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _history(seed):
    return fit_fixtures.pin("retry history " + seed)


def _schedule(accepted):
    """Enumerate planned assignments directly from public fixture coordinates."""
    pin = fit_fixtures.pin
    rows = []
    for arm, context, index in product(("A", "B", "candidate"), ("first", "retry"), range(4096)):
        tag = f"{arm}/{context}/{index}"
        seed = pin("seed " + tag)
        rows.append({"arm": arm, "context": context,
                     "revision": pin("candidate" if arm == "candidate" else "reference"),
                     "session_sha256": pin("session " + tag), "seed_sha256": seed,
                     "reset_sha256": pin("reset " + tag),
                     "retry_history_sha256": _history(seed) if context == "retry" else None})
    return {"schema": "rea.rf-v.stochastic_assignment/v1", "origin": "fixture", "scope": "public",
            "design": asdict(accepted.design), "reference_revision": accepted.reference,
            "candidate_revision": accepted.candidate, "episodes": rows}


class StochasticBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        accepted = fit_fixtures.DistributionTests
        accepted.setUpClass()
        cls.accepted = accepted()
        cls.manifest = _schedule(accepted)
        cls.episodes = [dict(row, retry_history_sha256=_history(row["seed_sha256"]))
                        if row["context"] == "retry" else row for row in accepted.rows]
        cls.retry = [index for index, row in enumerate(cls.episodes) if row["context"] == "retry"]
        cls.baseline = cls.accepted.evaluate(accepted.rows)

        scratch = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        cls.addClassCleanup(scratch.cleanup)
        cls.directory = Path(scratch.name)
        cls.assignment = cls.directory / "assignment.json"
        cls.observations = cls.directory / "observations.json"
        cls.assignment.write_bytes(_encode(cls.manifest))
        cls.observations.write_bytes(_encode(cls.episodes))
        cls.default_args = {
            "--stochastic-assignment": str(cls.assignment),
            "--stochastic-assignment-sha256": ASSIGNMENT_PIN,
            "--stochastic-episodes": str(cls.observations),
            "--stochastic-elapsed-ns": "1",
        }

    def _qualify(self, *, origin="fixture", options=None, extra=()):
        args = ["--origin", origin, "--require-stochastic"]
        for flag, value in (self.default_args | (options or {})).items():
            if value is not None:
                args.extend((flag, value))
        with redirect_stdout(StringIO()) as output:
            rc = main([*args, *extra])
        self.assertEqual(3, rc)
        report = json.loads(output.getvalue())
        self.assertEqual({"G2", "G3A", "G3B"}, set(report["gates"]))
        for gate in report["gates"].values():
            self.assertEqual(("INCOMPLETE", 3, False), (gate["status"], gate["rc"], gate["promotion"]))
        self.assertFalse(report["stochastic"]["promotion"])
        return report["stochastic"]

    def _qualify_rows(self, rows):
        path = self.directory / "offered.json"
        path.write_bytes(_encode(rows))
        return self._qualify(options={"--stochastic-episodes": str(path)})

    def _assert_refused(self, status, reason, qualify):
        with patch("game.qualify.stochastic.score_distribution", side_effect=AssertionError("scored unbound rows")):
            result = qualify()
        self.assertEqual(status, result["status"])
        self.assertEqual([], result["comparisons"])
        self.assertIn(reason, result["reason"])

    def test_intact_schedule_reproduces_accepted_counts_and_score(self):
        self.assertEqual(ASSIGNMENT_PIN, sha256(self.assignment.read_bytes()).hexdigest())
        attempts = Counter(f"{row['arm']}/{row['context']}" for row in self.manifest["episodes"])
        self.assertEqual(24576, sum(attempts.values()))
        endpoint_names = ("pickup", "win", "walker_x", "firefly_x", "reaction_time", "path_error")
        expected_counts = {cell: {"attempted": count, "observed": dict.fromkeys(endpoint_names, count)}
                           for cell, count in attempts.items()}
        result = self._qualify()
        self.assertEqual(ASSIGNMENT_PIN, result.pop("assignment_manifest_sha256"))
        self.assertEqual("PASS", result["status"])
        self.assertEqual(expected_counts, result["counts"])
        self.assertEqual(self.baseline, result)

    def test_missing_endpoints_remain_in_the_scheduled_denominator(self):
        rows = self.episodes.copy()
        for index, row in enumerate(rows):
            if row["arm"] == "candidate" and row["context"] == "retry":
                rows[index] = dict(row, outcomes=dict(row["outcomes"], reaction_time=None))
        result = self._qualify_rows(rows)
        self.assertEqual("FAIL", result["status"])
        self.assertTrue(result["comparisons"][0]["passed"])
        self.assertFalse(result["comparisons"][1]["passed"])
        cell = result["counts"]["candidate/retry"]
        self.assertEqual(4096, cell["attempted"])
        self.assertEqual(4096, cell["observed"]["pickup"])
        self.assertEqual(0, cell["observed"]["reaction_time"])

    def test_swapping_valid_retry_history_digests_refuses_before_scoring(self):
        left, right = self.retry[:2]
        rows = self.episodes.copy()
        left_history, right_history = (rows[index]["retry_history_sha256"] for index in (left, right))
        self.assertNotEqual(left_history, right_history)
        rows[left] = dict(rows[left], retry_history_sha256=right_history)
        rows[right] = dict(rows[right], retry_history_sha256=left_history)
        self.assertEqual(self.baseline, self.accepted.evaluate(rows))
        self._assert_refused("FAIL", "assignment mismatch: retry_history_sha256", lambda: self._qualify_rows(rows))

    def test_fresh_episode_with_identical_scores_refuses_before_scoring(self):
        rows = self.episodes.copy()
        index = self.retry[0]
        rows[index] = dict(rows[index], **{field: fit_fixtures.pin("fresh " + field) for field in (
            "session_sha256", "seed_sha256", "reset_sha256", "retry_history_sha256")})
        self.assertEqual(self.baseline, self.accepted.evaluate(rows))
        self._assert_refused("FAIL", "unscheduled stochastic episode", lambda: self._qualify_rows(rows))

    def test_each_assignment_coordinate_is_bound(self):
        index = self.retry[0]
        for field, replacement in {"arm": "B", "context": "first", "revision": self.accepted.candidate,
                                   "seed_sha256": fit_fixtures.pin("fresh seed"),
                                   "reset_sha256": fit_fixtures.pin("fresh reset")}.items():
            with self.subTest(field=field):
                rows = self.episodes.copy()
                rows[index] = dict(rows[index], **{field: replacement})
                self._assert_refused("FAIL", f"assignment mismatch: {field}", lambda: self._qualify_rows(rows))

    def test_missing_manifest_pin_or_file_is_incomplete(self):
        for options in ({"--stochastic-assignment": None}, {"--stochastic-assignment-sha256": None},
                        {"--stochastic-assignment": str(self.directory / "absent.json")}):
            with self.subTest(options=options), patch.object(Path, "open", side_effect=AssertionError("opened input")):
                self._assert_refused("INCOMPLETE", "AUSENTE", lambda: self._qualify(options=options))

    def test_changed_manifest_cannot_reuse_the_runner_pin(self):
        changed = self.directory / "changed-assignment.json"
        rows = self.manifest["episodes"].copy()
        index = self.retry[0]
        rows[index] = dict(rows[index], retry_history_sha256=fit_fixtures.pin("new history"))
        changed.write_bytes(_encode(dict(self.manifest, episodes=rows)))
        self._assert_refused("FAIL", "assignment manifest digest mismatch",
                             lambda: self._qualify(options={"--stochastic-assignment": str(changed)}))

    def test_missing_retry_witness_or_episode_is_incomplete(self):
        index = self.retry[0]
        rows = self.episodes.copy()
        for field in ("retry_history_sha256", "reset_sha256"):
            with self.subTest(field=field):
                rows[index] = dict(self.episodes[index], **{field: None})
                self._assert_refused("INCOMPLETE", "assignment witness AUSENTE", lambda: self._qualify_rows(rows))
        rows.pop(index)
        self._assert_refused("INCOMPLETE", "scheduled episode evidence AUSENTE", lambda: self._qualify_rows(rows))

    def test_truncated_assignment_manifest_is_incomplete_even_with_a_pin(self):
        truncated = self.directory / "truncated-assignment.json"
        raw = _encode(dict(self.manifest, episodes=self.manifest["episodes"][:-1]))
        truncated.write_bytes(raw)
        options = {"--stochastic-assignment": str(truncated), "--stochastic-assignment-sha256": sha256(raw).hexdigest()}
        self._assert_refused("INCOMPLETE", "scheduled episode assignment witnesses AUSENTE",
                             lambda: self._qualify(options=options))

    def test_live_and_held_out_custody_inputs_refuse_before_file_reads(self):
        for origin, extra, reason in (
            ("live", ("--phase-verification", str(self.assignment)), "LIVE_EXECUTION_PARKED"),
            ("held-out", (), "LIVE_EXECUTION_PARKED"),
            ("fixture", ("--phase-verification", str(self.assignment)), "held-out custody"),
            ("fixture", ("--runner-verification-sha256", ASSIGNMENT_PIN), "held-out custody"),
        ):
            with self.subTest(origin=origin, extra=extra), patch.object(Path, "open", side_effect=AssertionError("opened input")):
                self._assert_refused("INCOMPLETE", reason, lambda: self._qualify(origin=origin, extra=extra))
