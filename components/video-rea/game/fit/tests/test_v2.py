# SPDX-License-Identifier: AGPL-3.0-only
import copy
from contextlib import redirect_stdout
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
from itertools import product
from io import StringIO
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from factory.re_factory.kernel.profiles import sha256_strict
from game.fit.clock import Clock, infer_clock
from game.fit.observations import state_observations
from game.fit.physics import Q, Sample, fit_dynamics, ruler_bounds, score_parameters
from game.fit.records import fit_records
from game.qualify.__main__ import main
from game.qualify.custody import (gate_dispositions, score_gated_fixture, score_sealed_fixture,
                                 seal_predictions)
from game.qualify.measure import compare_observations, readback_v1
from game.qualify.stochastic import ARMS, CONTEXTS, ENDPOINTS, Design, score_distribution
from game.replay.events import align_events, event_brackets, mine_rules, periodic_count
from game.replay.records import replay_metrics, replay_record, rule_records
from game.replay.scoring import score_exact_trajectory_report, score_trajectories
from game.replay.simulator import Action, State, World, first_divergence, replay
from game.scene.fixture_inputs import contract_catalog

GAME = Path(__file__).resolve().parents[2]
V1 = GAME / "scene/fixture_candidate"
V1_PIN = "023e986dc87a341e3641d714510a8ab3a0cc7e231207d0780da95766836a4d71"


def pin(label):
    return sha256(label.encode()).hexdigest()


def observed(g, run, jump, drag):
    rows = []
    horizontal = [0, run, 2 * run, 3 * run - drag, 4 * run - 3 * drag]
    for tick, x in enumerate(horizontal):
        y = jump * tick + g * tick * (tick + 1) // 2
        rows.append(Sample(tick, x, y, tick == 0, "right" if tick <= 2 else "coast",
                           tick == 1, "observed"))
    return rows


class FitTests(unittest.TestCase):
    def test_clock_recovers_clamps_and_exact_pts(self):
        wanted = Clock(10_000_000, 30_000_000, 2)
        pts = [4, 14, 14, 94, 95, 105, 115]
        effects = ["normal", "normal", "normal", "normal", "hit_stop", "shake", "easing"]
        clock, rows = infer_clock(pts, Fraction(1, 1000), effects, {0: 0, 1: 1, 3: 3, 4: 3},
                                  [wanted, replace(wanted, step_ns=20_000_000)])
        self.assertEqual(wanted, clock)
        self.assertEqual(pts, [row["pts_ticks"] for row in rows])
        self.assertEqual([0, 1, 1, 3, 3, None, None], [row["tick"] for row in rows])
        self.assertEqual(["observed", "observed", "inferred", "observed", "observed", "occluded",
                          "occluded"], [row["status"] for row in rows])
        with self.assertRaisesRegex(ValueError, "anchors AUSENTE"):
            infer_clock(pts, Fraction(1, 1000), effects, {0: 0}, [wanted])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            infer_clock(pts, Fraction(1, 1000), effects, {0: 0, 1: 1},
                        [wanted, replace(wanted, max_frame_ns=40_000_000)])

    def test_tiny_world_exhaustive_identifies_parameters(self):
        for g, run, jump, drag in product((Q, 2 * Q), (6 * Q, 8 * Q), (-20 * Q, -24 * Q), (Q, 2 * Q)):
            with self.subTest(g=g, run=run, jump=jump, drag=drag):
                fit = fit_dynamics([observed(g, run, jump, drag)])
                self.assertEqual({"gravity": g, "run_speed": run, "jump_velocity": jump, "friction": drag},
                                 fit.parameters)
                self.assertEqual(4, fit.rank)
                self.assertTrue(all(fit.support.values()))

    def test_regime_abstention_lag_and_scale(self):
        rows = observed(Q, 6 * Q, -20 * Q, Q)
        fit = fit_dynamics([[replace(row, status="occluded") if row.tick >= 2 else row for row in rows]])
        self.assertIsNone(fit.parameters["gravity"])
        self.assertIsNone(fit.parameters["jump_velocity"])
        self.assertIsNone(fit.parameters["friction"])
        corrupt = list(rows)
        corrupt[2] = replace(corrupt[2], x=corrupt[1].x)
        with self.assertRaisesRegex(ValueError, "contradicted"):
            fit_dynamics([corrupt])
        recording = pin("ruler recording")
        reliable = {"recording_sha256": recording, "geometry_epoch": 3, "coplanar": True,
                    "world_um": [900_000, 1_100_000], "projected_q16": [9 * Q, 11 * Q]}
        expected = sha256_strict(reliable).sha256
        self.assertEqual((Fraction(9, 110), Fraction(11, 90)),
                         ruler_bounds(reliable, expected, recording_sha256=recording, geometry_epoch=3))
        self.assertIsNone(ruler_bounds(None, None, recording_sha256=recording, geometry_epoch=3))
        for bad in ({**reliable, "world_um": [1, 1]}, {**reliable, "geometry_epoch": 4}, {**reliable, "coplanar": False}):
            with self.assertRaisesRegex(ValueError, "fabricated scale"):
                ruler_bounds(bad, expected, recording_sha256=recording, geometry_epoch=3)

    def test_same_apex_wrong_dynamics_and_uncertainty(self):
        truth = {"gravity": 4, "jump_velocity": -16}
        limits = {"gravity": Fraction(2, 100), "jump_velocity": Fraction(2, 100)}
        bounds = {"gravity": (4, 4), "jump_velocity": (-16, -16)}
        self.assertEqual([], score_parameters(truth, truth, limits, bounds, Fraction(1, 4)))
        alternative = {"gravity": 1, "jump_velocity": -8}
        self.assertEqual(Fraction(truth["jump_velocity"]**2, 2 * truth["gravity"]),
                         Fraction(alternative["jump_velocity"]**2, 2 * alternative["gravity"]))
        self.assertEqual(list(truth), score_parameters(alternative, truth, limits, bounds, Fraction(1, 4)))
        wrong_jump = {**truth, "jump_velocity": Fraction(-1744, 100)}
        self.assertEqual(["jump_velocity"], score_parameters(
            wrong_jump, truth, limits, {**bounds, "jump_velocity": (-18, -16)}, Fraction(1, 4)))
        self.assertEqual(["gravity"], score_parameters(
            truth, truth, limits, {**bounds, "gravity": (0, 8)}, Fraction(1, 4)))

    def test_contract_physics_records_and_disjoint_fit(self):
        case = readback_v1(V1, V1_PIN, origin="fixture")[0]
        witnesses = [case["events"][0]["witness"]["occurrence"]]
        fit = fit_dynamics([observed(Q, 6 * Q, -20 * Q, Q)])
        inputs = {"family": "synth_game", "fit_episodes": [pin("train")],
                  "held_out_episodes": [pin("heldout")], "witnesses": witnesses,
                  "residuals": [{"metric": "controlled trajectory", "value": 0, "unit": "px"}],
                  "clock": Clock(10_000_000, 30_000_000, 2),
                  "scale": {"value": None, "reason": "ruler AUSENTE"},
                  "intervals": {**{key: (value, value) for key, value in fit.parameters.items()},
                                "tick_hz": (100, 100)}, "catalog": contract_catalog()}
        physics, record = fit_records(fit, **inputs)
        self.assertEqual(10_000, physics["gravity"]["value"])
        self.assertEqual(600, physics["run_speed"]["value"])
        self.assertEqual(["pixel_to_world"], record["uncertainty"]["unresolved"])
        with self.assertRaisesRegex(ValueError, "overlapping split"):
            fit_records(fit, **{**inputs, "held_out_episodes": inputs["fit_episodes"]})
        with self.assertRaisesRegex(ValueError, "separately authenticated"):
            fit_records(fit, **{**inputs, "scale": {"value": 0.2}})
        recording = witnesses[0]["video_sha256"]
        ruler = {"recording_sha256": recording, "geometry_epoch": 0, "coplanar": True,
                 "world_um": [1_000_000, 1_000_000], "projected_q16": [10 * Q, 10 * Q]}
        trusted_ruler = {"witness": ruler, "expected_sha256": sha256_strict(ruler).sha256,
                         "recording_sha256": recording, "geometry_epoch": 0}
        metric = {"value": .1, "lower": .1, "upper": .1, "world_unit": "m", "per": "px",
                  "provenance": {**witnesses[0], "label": "inferred"}}
        result, _ = fit_records(fit, **{**inputs, "scale": metric}, ruler=trusted_ruler)
        self.assertEqual(.1, result["pixel_to_world"]["value"])
        with self.assertRaisesRegex(ValueError, "disagrees"):
            fit_records(fit, **{**inputs, "scale": {**metric, "value": .2}}, ruler=trusted_ruler)



class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.physics = {"gravity": Q, "run_speed": Q, "jump_velocity": -4 * Q, "friction": Q}
        self.reset = State(0, 0, 0, 0, 0, True, 0, True, None)
        self.world = World(0, (Q, 0), (2 * Q, 0), (3 * Q, 0))

    def test_all_ticks_against_closed_form_heldout_jump(self):
        journal = [Action("right", i == 1, False) for i in range(1, 6)]
        trace = replay(self.reset, journal, self.world, self.physics)
        self.assertEqual([0, -3 * Q, -5 * Q, -6 * Q, -6 * Q, -5 * Q],
                         [row["y"] for row in trace["states"]])
        self.assertEqual([i * Q for i in range(6)], [row["x"] for row in trace["states"]])
        self.assertEqual([{"tick": 1, "kind": "jump", "entity": "player"}], trace["events"])
        self.assertEqual(6, len(set(trace["state_digests"])))

    def test_guarded_pickup_win_loss_and_first_divergence(self):
        yes = Action("right", False, True)
        no = Action("right", False, False)
        win = replay(self.reset, [yes, yes, yes], self.world, self.physics)
        lose = replay(self.reset, [no, yes, yes, yes], self.world, self.physics)
        self.assertEqual(["pickup", "win"], [row["kind"] for row in win["events"]])
        self.assertEqual([0, 1, 1, 1], [row["inventory"] for row in win["states"]])
        self.assertEqual("win", win["terminal"])
        self.assertEqual(["lose"], [row["kind"] for row in lose["events"]])
        self.assertEqual("lose", lose["states"][-1]["terminal"])
        self.assertIsNone(first_divergence(win, copy.deepcopy(win)))
        missing = copy.deepcopy(lose)
        missing["events"].clear()
        missing["states"][-1]["terminal"] = None
        self.assertEqual({"tick": 3, "field": "event"}, first_divergence(lose, missing))
        transient = copy.deepcopy(win)
        transient["states"][1]["inventory"] = 5
        self.assertEqual({"tick": 1, "field": "state"}, first_divergence(win, transient))
        short = copy.deepcopy(win)
        short["states"].pop()
        self.assertEqual({"tick": 3, "field": "tick_coverage"}, first_divergence(win, short))
        swapped = copy.deepcopy(win)
        swapped["events"][0]["kind"] = "win"
        self.assertEqual({"tick": 1, "field": "event"}, first_divergence(win, swapped))

    def test_bracket_loss_alignment_and_dropped_cycle(self):
        rows = [(Fraction(t, 1000), "player", "loss", flag) for t, flag in
                [(0, False), (10, None), (20, True)]]
        brackets = event_brackets(rows)
        self.assertEqual([(0, Fraction(1, 50), "player", "lose", True)], brackets)
        self.assertEqual(1, align_events(brackets, [(Fraction(1, 50), "player", "lose", True)])["matched"])
        self.assertEqual(brackets, align_events(brackets, [(Fraction(0), "player", "lose", True)])["misses"])
        self.assertEqual(3, periodic_count(10, 40, 0, 10))
        cycles = [(Fraction(i - 10), Fraction(i), "player", "cycle", True) for i in (20, 30, 40)]
        self.assertEqual([cycles[1]], align_events(cycles, [
            (Fraction(i), "player", "cycle", True) for i in (20, 40)])["misses"])

    def test_heldout_trajectory_guard_per_role_and_pts(self):
        def sample(index, label, role, x):
            return {"frame_index": index, "track_id": label, "role": role,
                    "pts": Fraction(index, 25), "camera_sha256": pin("camera"),
                    "position_q16": None if x is None else [x * Q, 0]}
        truth = [sample(0, "runner", "player", 10), sample(1, "runner", "player", 15),
                 sample(0, "enemy", "other", 6), sample(1, "enemy", "other", None)]
        floor = {"expected_roles": ["player", "other"], "minimum_coverage": .95,
                 "median_limit": 3, "p95_limit": 8}
        report = score_trajectories(truth, copy.deepcopy(truth))
        self.assertTrue(score_exact_trajectory_report(report, **floor))
        self.assertEqual(1, report["roles"]["other"]["eligible"])
        shifted = copy.deepcopy(truth)
        shifted[1]["pts"] += Fraction(1, 1000)
        shifted[-1]["position_q16"] = [7 * Q, 0]
        report = score_trajectories(truth, shifted)
        self.assertEqual(.5, report["roles"]["player"]["coverage"])
        self.assertEqual([(1, "enemy")], report["roles"]["other"]["binding_failures"])
        self.assertFalse(score_exact_trajectory_report(report, **floor))

    def test_rule_support_and_observed_counterexample(self):
        rows = [("playing", "interact", "contact", "pickup")] * 2
        rows += [("playing", "interact", "no_contact", "unchanged")] * 2
        rules = mine_rules(rows, 2)
        self.assertEqual("pickup", rules["playing", "interact", "contact"]["effect"])
        wrong = mine_rules(rows + [("playing", "interact", "contact", "unchanged")], 2)
        self.assertEqual({"pickup": 2, "unchanged": 1},
                         wrong["playing", "interact", "contact"]["counterexamples"])
        self.assertIsNone(wrong["playing", "interact", "contact"]["effect"])

    def test_contract_rule_and_replay_records(self):
        catalog = contract_catalog()
        case = readback_v1(V1, V1_PIN, origin="fixture")[0]
        from contracts.ext.verify import canonical_digest
        event = case["events"][0]["record"]
        event_id = canonical_digest(event)
        model = {"schema": "rea.game.model/v1", "scene_ids": ["local-world"],
                 "level_maps": [], "entities": [], "events": [event_id], "physics": None,
                 "rules": [], "hud_and_menus": [], "derived_from": [event["provenance"]["frame_sha256"]],
                 "evidence": [event["provenance"]]}
        rules = rule_records(model, [{"id": "pickup", "prestate": "playing", "action": "interact",
                                      "guard": "contact and pickup_present", "effect": "pickup",
                                      "observability": "hypothesis",
                                      "event_refs": [{"schema": event["schema"], "sha256": event_id}],
                                      "counterexamples": []}], catalog, {event_id: event})
        trace = replay(self.reset, [Action("right", False, True)], self.world, self.physics)
        record = replay_record(trace, rules, scope="fixture", unresolved=["F release AUSENTE"], catalog=catalog)
        self.assertEqual("incomplete", record["status"])
        self.assertEqual(trace["state_digests"], record["state_digests"])
        self.assertIsNone(record["metrics"])
        inputs = {"held_out": [event["provenance"]], "event_errors_ms": [0, 4],
                  "rule_outcomes": [True, True], "catalog": catalog,
                  "trajectory": {"roles": {"player": {"matched": 1, "mean_px": 2.5}}}}
        metrics = replay_metrics(**inputs)
        self.assertEqual((2.5, 2, 1), (metrics["path_position_error_px"],
                                      metrics["event_timing_error_ms"], metrics["rule_agreement"]))
        with self.assertRaisesRegex(ValueError, "stochastic failure"):
            replay_metrics(**inputs, distribution={"status": "FAIL"})


class CustodyTests(unittest.TestCase):
    def test_missing_oracle_and_live_refuse_every_gate(self):
        for origin, reason in (("fixture", "released ORACLE-F digest AUSENTE"),
                               ("live", "LIVE_EXECUTION_PARKED")):
            reports = gate_dispositions(origin=origin)
            self.assertEqual({"G2", "G3A", "G3B"}, set(reports))
            for row in reports.values():
                self.assertEqual(("INCOMPLETE", 3, False), (row["status"], row["rc"], row["promotion"]))
                self.assertIn(reason, row["reason"])

    def test_refused_gates_do_not_run_fixture_truth_or_scorer(self):
        def uncalled(*_):
            self.fail("blocked gate accessed fixture truth or scorer")
        for gate in ("G2", "G3A", "G3B"):
            with self.assertRaisesRegex(ValueError, "released ORACLE-F digest AUSENTE"):
                score_gated_fixture(gate, None, origin="fixture", verification_path=None,
                                    runner_verification_sha256=None, receipt_pin=None,
                                    freeze_sha256=None, canary=None, regenerate_truth=uncalled, score=uncalled)

    def test_policy_self_attestation_and_tampered_verifier_refuse(self):
        with TemporaryDirectory(dir=GAME / "fit") as scratch:
            path = Path(scratch) / "policy.json"
            path.write_text('{"phase":"F","status":"PASS"}')
            for digest in (sha256(path.read_bytes()).hexdigest(), pin("different bytes")):
                rows = gate_dispositions(origin="fixture", verification_path=path, runner_verification_sha256=digest)
                self.assertTrue(all(row["rc"] == 3 and not row["promotion"] for row in rows.values()))

    def test_seal_reopens_before_regenerating_truth(self):
        with TemporaryDirectory(dir=GAME / "fit") as scratch:
            dest = Path(scratch) / "sealed"
            freeze = pin("frozen")
            options = {"origin": "fixture", "freeze_sha256": freeze, "revision": pin("revision"),
                       "train_seeds": [pin("train")], "heldout_seeds": [pin("test")], "canary": "private-canary"}
            calls = []
            def truth():
                self.assertTrue((dest / "receipt.json").is_file())
                calls.append("truth")
                return {"episode": {"outcome": "win"}}
            kwargs = {"freeze_sha256": freeze, "canary": options["canary"], "regenerate_truth": truth,
                      "score": lambda p, t: p == t}
            with self.assertRaises(ValueError):
                score_sealed_fixture(dest, receipt_pin=pin("false receipt"), **kwargs)
            self.assertEqual([], calls)
            digest = seal_predictions(dest, {"episode": {"outcome": "win"}}, **options)
            self.assertEqual({"origin": "fixture", "promotion": False, "scores": True},
                             score_sealed_fixture(dest, receipt_pin=digest, **kwargs))
            (dest / "predictions.json").write_text('{"value":"changed"}')
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                score_sealed_fixture(dest, receipt_pin=digest, **kwargs)
            self.assertEqual(["truth"], calls)

    def test_frozen_fit_predicts_independent_heldout_trajectory_after_seal(self):
        with TemporaryDirectory(dir=GAME / "fit") as scratch:
            root = Path(scratch)
            design = root / "design.json"
            design.write_text('{"family":"synth_game","origin":"fixture","ticks":5}\n')
            freeze = sha256(design.read_bytes()).hexdigest()
            rng = Random(freeze)
            training_seed, heldout_seed = [rng.getrandbits(128) for _ in range(2)]
            train = Random(training_seed)
            run = train.choice([6, 7, 8]) * Q
            fit = fit_dynamics([observed(Q, run, -20 * Q, Q)])
            period = 5
            public_start = Random(heldout_seed).randrange(3) * Q
            reset = State(0, public_start, 0, 0, 0, True, 0, False, None)
            world = World(0, (20 * Q, 0), (30 * Q, 0), (60 * Q, 0))
            inputs = [Action("right", tick == 0, False) for tick in range(period)]
            prediction = replay(reset, inputs, world, fit.parameters)
            destination = root / "prediction"
            receipt = seal_predictions(destination, {"holdout": prediction}, origin="fixture",
                                       freeze_sha256=freeze, revision=pin("v2"),
                                       train_seeds=[pin(str(training_seed))],
                                       heldout_seeds=[pin(str(heldout_seed))], canary="holdout private canary")

            def truth():
                self.assertTrue((destination / "receipt.json").is_file())
                hidden_start = Random(heldout_seed).randrange(3) * Q
                return {"holdout": [(hidden_start + tick * run, -20 * Q * tick + Q * tick * (tick + 1) // 2)
                                    for tick in range(period + 1)]}

            diagnostic = score_sealed_fixture(
                destination, receipt_pin=receipt, freeze_sha256=freeze, canary="holdout private canary",
                regenerate_truth=truth, score=lambda p, t: [(i["x"], i["y"]) for i in p["holdout"]["states"]]
                == t["holdout"])
            self.assertTrue(diagnostic["scores"])
            self.assertFalse(diagnostic["promotion"])

    def test_seal_refuses_shared_seed_leaked_canary_and_live(self):
        with TemporaryDirectory(dir=GAME / "fit") as scratch:
            path = Path(scratch) / "sealed"
            settings = {"origin": "fixture", "freeze_sha256": pin("frozen"), "revision": pin("revision"),
                        "train_seeds": [pin("train")], "heldout_seeds": [pin("test")], "canary": "private-canary"}
            with self.assertRaisesRegex(ValueError, "shared fixture seed"):
                seal_predictions(path, {"case": {}}, **{**settings, "heldout_seeds": [pin("train")]})
            with self.assertRaisesRegex(ValueError, "binary canary leakage"):
                seal_predictions(path, {"case": {"events": ["prefix-private-canary"]}}, **settings)
            with self.assertRaisesRegex(ValueError, "LIVE_EXECUTION_PARKED"):
                seal_predictions(path, {"case": {}}, **{**settings, "origin": "live"})
            self.assertFalse(path.exists())


class MeasurementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = readback_v1(V1, V1_PIN, origin="fixture")

    def test_v1_spine_readback_and_scope(self):
        report = compare_observations(self.rows, copy.deepcopy(self.rows), origin="fixture")
        self.assertEqual(["Q-REA-4", "Q-REA-6", "Q-REA-7"], report["cells"])
        self.assertEqual({"WIDE", "synth_game", "synth_gui"}, {row["family"] for row in report["strata"]})
        self.assertEqual(len(self.rows), sum(row["oracle_verified"] for row in report["strata"]))
        self.assertEqual("OPEN", report["performance_disposition"])
        self.assertEqual("AUSENTE", report["calibrated_floor"])
        for case in self.rows:
            spine = state_observations(case)
            self.assertEqual(len(case["occurrences"]), len(spine))
            self.assertEqual(len(case["events"]), sum(len(row["events"]) for row in spine.values()))

    def test_cli_reports_floors_open_and_refuses_live_before_readback(self):
        out = StringIO()
        with redirect_stdout(out):
            rc = main(["--origin", "fixture", "--v1", str(V1), "--v1-receipt-sha256", V1_PIN,
                       "--candidate-v1", str(V1), "--candidate-v1-receipt-sha256", V1_PIN])
        report = json.loads(out.getvalue())
        self.assertEqual(3, rc)
        self.assertEqual("OPEN", report["measurement"]["performance_disposition"])
        self.assertEqual(len(self.rows), sum(row["oracle_verified"] for row in report["measurement"]["strata"]))
        out = StringIO()
        with redirect_stdout(out):
            rc = main(["--origin", "live", "--v1", "/path/which/must/not/be/read"])
        self.assertEqual(3, rc)
        self.assertIn("LIVE_EXECUTION_PARKED", out.getvalue())
        self.assertNotIn("measurement", json.loads(out.getvalue()))

    def test_replay_divergence_counts_in_measurement_denominator(self):
        clip = self.rows[0]
        key = (clip["family"], *clip["resolution_px"], clip["case_id"], clip["arm"])
        trace = replay(State(0, 0, 0, 0, 0, True, 0, True, None), [Action("right", False, True)],
                       World(0, (Q, 0), (2 * Q, 0), (3 * Q, 0)),
                       {"gravity": Q, "run_speed": Q, "jump_velocity": -4 * Q, "friction": Q})
        altered = {**trace, "events": []}
        report = compare_observations([clip], [clip], origin="fixture",
                                      replay_reference={key: trace}, replay_candidate={key: altered})
        stratum, = report["strata"]
        self.assertEqual((1, 0), (stratum["scheduled"], stratum["oracle_verified"]))
        self.assertEqual({"tick": 1, "field": "event"}, stratum["cases"][0]["first_replay_divergence"])

    def test_swapped_crossing_camera_pts_events_fabricated_scale_and_missing_cell(self):
        offered = copy.deepcopy(self.rows)
        movement = offered[0]["trajectories"]
        movement[0]["track_id"], movement[1]["track_id"] = movement[1]["track_id"], movement[0]["track_id"]
        offered[0]["occurrences"][0]["pts_ticks"] += 1
        offered[0]["events"].pop()
        offered[0]["world_scale"] = {"status": "ACCEPTED", "value": 2}
        valid = copy.deepcopy(self.rows[0])
        valid["occurrences"][0]["transform"]["camera_offset_px"] = [1, 0]
        with self.assertRaisesRegex(ValueError, "camera or PTS"):
            state_observations(valid)
        offered.pop()
        measured = compare_observations(self.rows, offered, origin="fixture")
        cases = [case for row in measured["strata"] for case in row["cases"]]
        crossed = next(case for case in cases if case["case_id"] == self.rows[0]["case_id"]
                       and case["arm"] == self.rows[0]["arm"])
        self.assertEqual({"unwitnessed_scale", "occurrences", "events", "trajectories"},
                         set(crossed["failed_guards"]))
        self.assertEqual(len(self.rows), sum(row["scheduled"] for row in measured["strata"]))
        self.assertTrue(any(case["failed_guards"] == ["missing_case"] for case in cases))
        with self.assertRaisesRegex(ValueError, "LIVE_EXECUTION_PARKED"):
            compare_observations(self.rows, offered, origin="live")


class DistributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.design = Design(4096, .02, .01, .15, .25, .15, .80, 1000)
        cls.reference = pin("reference")
        cls.candidate = pin("candidate")
        cls.rows = []
        for arm, context, index in product(ARMS, CONTEXTS, range(cls.design.n_per_arm_context)):
            tag = f"{arm}/{context}/{index}"
            revision = cls.candidate if arm == "candidate" else cls.reference
            seed = pin("seed " + tag)
            rng = Random(seed)
            offset = 20 if context == "retry" else 0
            cls.rows.append({"arm": arm, "context": context, "revision": revision,
                             "session_sha256": pin("session " + tag), "seed_sha256": seed,
                             "reset_sha256": pin("reset " + tag),
                             "retry_history_sha256": pin("history") if context == "retry" else None,
                              "outcomes": dict(zip(ENDPOINTS, (rng.randrange(2), rng.randrange(2),
                                                              offset + rng.randrange(7), rng.randrange(5),
                                                              rng.randrange(11), rng.randrange(17))))})

    def evaluate(self, rows, design=None):
        return score_distribution(rows, design or self.design, elapsed_ns=1,
                                  reference_revision=self.reference, candidate_revision=self.candidate)

    def test_all_six_powered_cells_and_comparisons(self):
        report = self.evaluate(self.rows)
        self.assertEqual("PASS", report["status"])
        self.assertFalse(report["promotion"])
        self.assertEqual(6, len(report["counts"]))
        self.assertEqual([["A", "B"], ["A", "candidate"]], [item["arms"] for item in report["comparisons"]])
        witness = readback_v1(V1, V1_PIN, origin="fixture")[0]["events"][0]["witness"]["occurrence"]
        metrics = replay_metrics(held_out=[witness], trajectory={"roles": {}}, event_errors_ms=[],
                                 rule_outcomes=[], distribution=report, catalog=contract_catalog())
        self.assertEqual("distribution", metrics["mode"])
        self.assertEqual(len(self.rows), metrics["distribution"]["sample_count"])

    def test_underpowered_shared_and_retryless(self):
        result = self.evaluate(self.rows[:3])
        self.assertEqual("INCOMPLETE", result["status"])
        self.assertEqual(3, result["counts"]["A/first"]["attempted"])
        with self.assertRaisesRegex(ValueError, "shared seed_sha256"):
            self.evaluate([self.rows[0], {**self.rows[1], "seed_sha256": self.rows[0]["seed_sha256"]}])
        with self.assertRaisesRegex(ValueError, "retry support"):
            self.evaluate([{**self.rows[0], "context": "retry"}])
        with self.assertRaisesRegex(ValueError, "unqualified stochastic power"):
            self.evaluate(self.rows[:3], replace(self.design, joint_power=.79))

    def test_conditional_swap_forced_spawn_majority_and_missing_outcomes(self):
        for changes in ({"pickup": 0}, {"walker_x": 3}, {"walker_x": 99}, {"win": 1},
                        {"reaction_time": None}):
            with self.subTest(changes=changes):
                offers = [{**row, "outcomes": {**row["outcomes"], **changes}}
                          if row["arm"] == "candidate" and row["context"] == "retry" else row
                          for row in self.rows]
                report = self.evaluate(offers)
                self.assertEqual("FAIL", report["status"])
                self.assertTrue(report["comparisons"][0]["passed"])
                self.assertFalse(report["comparisons"][1]["passed"])


if __name__ == "__main__":
    unittest.main()
