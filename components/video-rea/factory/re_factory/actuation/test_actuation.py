# SPDX-License-Identifier: AGPL-3.0-only
"""Independent recorded vectors and refusal controls for RF-A A2."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Event
from unittest.mock import patch

from ..kernel import KernelError, canonical_s
from ..playbox.test_playbox import canonical, digest, fence, packets, vector
from . import LiveCaptureRefused, capture_live, replay_fixture
from . import replay

# Synthetic recordings, in checkpoint-relative tick order. No fixture invokes
# a provider to determine the next action, pixel, outcome or state.
PROGRAMS = {
    "web_app": (
        (("select", "fixture-tab", {"value": "queue"}, False), ("api", "ax", "coordinates"), "api", None),
        (("click", "fixture-confirm", {}, True), ("ax", "coordinates"), "ax", "L1"),
    ),
    "desktop_program": (
        (("focus", "fixture-panel", {}, False), ("ax", "coordinates"), "ax", None),
        (("click", "fixture-canvas", {}, False), ("coordinates",), "coordinates", None),
    ),
    "small_game": (
        (("press", "fixture-player", {"key": "right"}, False), ("coordinates",), "coordinates", None),
        (("press", "fixture-player", {"key": "jump"}, False), ("coordinates",), "coordinates", None),
    ),
}
PIXELS = (bytes.fromhex("202122303132"), bytes.fromhex("414243515253"))
RECEIPT_RUNGS = {"web_app": "D0", "desktop_program": "D1", "small_game": "D2"}
SEQUENCES = {
    "D0": ((0, 8), (0, 8)),
    "D1": ((0, 8), (1, 8)),
    "D2": ((0, 7), (0, 10), (0, 8), (0, 11)),
    "D3": ((0, 7), (0, 10), (0, 80), (0, 110)),
}


def with_frames(case, records, variant):
    records = deepcopy(records)
    predecessor = digest(canonical(case["frame_anchor"]))
    for index, original in enumerate(PIXELS):
        kind, frame, _ = records[index + 2]
        payload = original[:3] + bytes([original[3] + variant]) + original[4:]
        frame.update(
            width=2, height=1, tick=case["checkpoints"][-1]["tick"] + index + 1,
            frame_sha256=digest(payload),
            prev_row_sha256=predecessor,
        )
        predecessor = digest(canonical(frame))
        records[index + 2] = (kind, frame, payload)
    return records


def description(frame, index, attempt):
    box = {"x": 0, "y": 0, "w": 1, "h": 1}
    observation = {
        "schema": "ve.cu_describe/v1",
        **{field: frame[field] for field in ("frame_sha256", "width", "height")},
        "changed": True, "changed_regions": [{**box, "score": 0.75}],
        "crops": [{**box, "reason": "changed"}], "timing_us": 10 + attempt,
    }
    if index == 0:
        observation["marks"] = [{**box, "id": 1, "kind": "button", "score": 0.5}]
        observation["marks_png"] = "/dev/shm/vqa-cu/fixture/marks.png"
    return json.dumps(observation, sort_keys=True, separators=(",", ":"))


def fixture(kind, rung, *, run_nonce=None, repeat_last_frame=False):
    playbox, packets_unsealed = vector(kind)
    if repeat_last_frame:
        playbox["last_seq"] += 1
    case = {
        "schema": "re.actuation_fixture/v1", "origin": "fixture",
        "playbox_case_sha256": digest(canonical(playbox)),
        "run_nonce": f"fixture-{kind}-{rung}" if run_nonce is None else run_nonce,
        "masks": [{"x": 1, "y": 0, "w": 1, "h": 1}] if rung == "D1" else [],
        "distribution": {"metric_key": "count", "max_quantile_delta": 1} if rung in ("D2", "D3") else None,
        "samples": [],
    }
    program = PROGRAMS[kind]
    predecessor = digest(canonical({key: case[key] for key in ("playbox_case_sha256", "run_nonce")}))
    inputs = []
    for step, ((op, target, args, irreversible), _, _, _) in enumerate(program):
        tick = playbox["checkpoints"][-1]["tick"] + step + 1
        line = canonical({
            "schema": "re.actuation_input/v1", "step": step, "tick": tick,
            "prev_sha256": predecessor,
            "action": {"op": op, "target": target, "args": args, "irreversible": irreversible},
        })
        predecessor = digest(line)
        inputs.append(line)
    journal = b"".join(inputs)
    case["journal"] = {"count": len(inputs), "last_tick": tick, "sha256": digest(journal),
                       "head_sha256": predecessor}

    recordings = {}
    for index, (variant, metric) in enumerate(SEQUENCES[rung]):
        sample_id = f"sample-{index}"
        cohort = "reference" if index < len(SEQUENCES[rung]) // 2 else "replay"
        records = with_frames(playbox, packets_unsealed, variant)
        if repeat_last_frame:
            _, last, payload = records[-2]
            repeated = {
                **last, "seq": playbox["last_seq"], "gap": None,
                "ram_ref": "fixture-pixels-repeated", "prev_row_sha256": digest(canonical(last)),
            }
            records.insert(-1, ("frame", repeated, payload))
        steps = []
        for step, (_, available, path, level) in enumerate(program):
            frame = records[step + 2][1]
            steps.append({
                "step": step, "frame_seq": frame["seq"], "available_paths": list(available),
                "path": path, "match_level": level, "unique_match": level is not None,
                "state": {"scene": f"{kind}-state-{step}", "count": metric if step else 0},
                "outcome": "applied", "vision_json": description(frame, step, index),
            })
        readback = {
            "schema": "re.actuation_readback/v1", "origin": "fixture", "id": sample_id,
            "journal_sha256": case["journal"]["sha256"], "session": fence(playbox["actor"]),
            "released_all": True if kind == "desktop_program" else None, "steps": steps,
        }
        guest = b"".join(packets(playbox, records))
        readback_raw = canonical(readback)
        case["samples"].append({"id": sample_id, "cohort": cohort, "guest_sha256": digest(guest),
                                "readback_sha256": digest(readback_raw)})
        recordings[sample_id] = (guest, readback_raw)
    return case, playbox, journal, recordings


def mutate_readback(case, recordings, edit, *, repin=True, sample_index=0):
    witness = case["samples"][sample_index]
    guest, raw = recordings[witness["id"]]
    readback = json.loads(raw)
    edit(readback)
    raw = canonical(readback)
    if repin:
        witness["readback_sha256"] = digest(raw)
    recordings[witness["id"]] = guest, raw


class ActuationTests(unittest.TestCase):
    def refuses(self, code, args, *, rc=2):
        with self.assertRaises(KernelError) as raised:
            replay_fixture(*args)
        self.assertEqual((raised.exception.code, raised.exception.rc), (code, rc))

    def test_reopens_per_target_post_states_generation_frames_gaps_and_queue(self):
        for kind, rung, dropped in (
            ("web_app", "D0", 0), ("desktop_program", "D1", 1), ("small_game", "D2", 2),
        ):
            with self.subTest(kind=kind):
                case, playbox, journal, recordings = args = fixture(kind, rung)
                receipt = replay_fixture(*args)
                self.assertEqual((receipt["status"], receipt["origin"], receipt["promotion"]),
                                 ("OK", "fixture", False))
                self.assertEqual(receipt["target_kind"], kind)
                self.assertEqual(receipt["target_sha256"], playbox["target_sha256"])
                self.assertEqual(receipt["capsule_backend"], playbox["placement"]["backend"])
                self.assertEqual(receipt["rewind_backend"], playbox["checkpoints"][-1]["backend"])
                self.assertEqual(receipt["journal"]["sha256"], digest(journal))
                self.assertEqual(receipt["journal"]["head_sha256"], case["journal"]["head_sha256"])
                self.assertEqual(receipt["determinism"]["class"], rung)
                self.assertEqual(receipt["coverage"]["post_states"]["reopened"], 2 * len(recordings))
                self.assertEqual(receipt["coverage"]["post_states"]["expected"], 2 * len(recordings))
                self.assertIsNone(receipt["coverage"]["code"]["observed"])
                self.assertIsNone(receipt["coverage"]["aa_floor"])
                for sample in receipt["samples"]:
                    a1 = sample["playbox"]
                    guest, readback_raw = recordings[sample["id"]]
                    state = json.loads(readback_raw)["steps"]
                    self.assertEqual(sample["guest_sha256"], digest(guest))
                    self.assertEqual(sample["readback_sha256"], digest(readback_raw))
                    self.assertEqual((a1["generation_before"], a1["generation"], a1["epoch"]), (7, 8, 12))
                    self.assertEqual(a1["state_digest_observed"], playbox["checkpoints"][-1]["state_digest"])
                    self.assertEqual(a1["frames"]["gaps"], playbox["gaps"])
                    self.assertEqual(a1["frames"]["payloads_reopened"], 2)
                    self.assertEqual(a1["frames"]["eligible"], 2 + dropped)
                    self.assertEqual(a1["frames"]["accounted"], 2 + dropped)
                    self.assertEqual(a1["frames"]["declared_dropped"], dropped)
                    self.assertEqual(a1["queue"], {
                        "eligible_messages": 5, "reopened_messages": 5,
                        "offered_bytes": len(guest), "reopened_bytes": len(guest),
                        "max_bytes": playbox["limits"]["queue_bytes"],
                        "max_messages": playbox["limits"]["queue_messages"],
                    })
                    self.assertEqual([row["post_state_sha256"] for row in sample["post_states"]],
                                     [digest(canonical(row["state"])) for row in state])
                    self.assertEqual([row["path"] for row in sample["post_states"]],
                                     [program[2] for program in PROGRAMS[kind]])
                    self.assertEqual(sample["post_states"][0]["vision"]["marks"], 1)
                    self.assertEqual(sample["post_states"][1]["vision"]["marks"], 0)
                    self.assertEqual(sample["post_states"][0]["vision"]["sha256"],
                                     digest(state[0]["vision_json"].encode()))
                self.assertEqual(receipt["mcap"]["run_status"], "queued")
                self.assertEqual(set(receipt["mcap"]["contract_refs"]),
                                 {"M-CAP-60FPS", "M-CAP-STOP", "M-CAP-RJOURNAL"})

    def test_closes_each_rung_with_discriminating_ground_truth(self):
        for rung in SEQUENCES:
            with self.subTest(rung=rung):
                receipt = replay_fixture(*fixture("web_app", rung))
                comparison = receipt["determinism"]
                self.assertEqual(comparison["class"], rung)
                self.assertEqual(comparison["fidelity_ceiling"], "FL2" if rung == "D3" else "FL4")
                self.assertEqual(set(comparison["rungs"]), set(SEQUENCES))
                self.assertTrue(all(row["coverage_limit"] for row in comparison["rungs"].values()))
                if rung in ("D2", "D3"):
                    self.assertEqual(comparison["distribution"]["reference_samples"], 2)
                    self.assertEqual(comparison["distribution"]["replay_samples"], 2)
                    self.assertEqual(comparison["distribution"]["max_quantile_delta_observed"],
                                     1 if rung == "D2" else 100)
                else:
                    self.assertIsNone(comparison["distribution"])
                exact = {sample["exact_sha256"] for sample in receipt["samples"]}
                if rung == "D0":
                    self.assertEqual(len(exact), 1)
                    self.assertEqual([run["post_states"][0]["vision"]["timing_us"] for run in receipt["samples"]],
                                     [10, 11])
                if rung == "D1":
                    self.assertEqual(len(exact), 2)
                    self.assertEqual(len({run["masked_sha256"] for run in receipt["samples"]}), 1)

    def test_reopens_published_per_target_receipts(self):
        directory = Path(__file__).with_name("receipts")
        for kind, rung in RECEIPT_RUNGS.items():
            with self.subTest(kind=kind):
                receipt = replay_fixture(*fixture(kind, rung))
                self.assertEqual((directory / (kind + ".json")).read_bytes(), canonical_s(receipt))

    def test_refuses_unmasked_variation_without_a_distribution_policy(self):
        case, _, _, _ = args = fixture("desktop_program", "D1")
        # Only the first pixel is masked. The recordings vary the second.
        case["masks"][0]["x"] = 0
        self.refuses("determinism_policy_absent", args, rc=3)

    def test_d2_requires_equal_action_timeline_even_when_metric_is_within_tolerance(self):
        case, _, _, recordings = args = fixture("small_game", "D2")
        mutate_readback(case, recordings, lambda row: row["steps"][0].update(outcome="no_effect"))
        comparison = replay_fixture(*args)["determinism"]
        self.assertEqual(comparison["class"], "D3")
        self.assertEqual(comparison["rungs"]["D2"]["status"], "TIMELINE_DIFFERS")
        self.assertEqual(comparison["distribution"]["max_quantile_delta_observed"], 1)

    def test_refuses_second_actor_on_same_surface_and_releases(self):
        args = fixture("web_app", "D0")
        other_surface = fixture("desktop_program", "D0")
        challenger = deepcopy(args)
        challenger[1]["actor"]["epoch"] += 1
        challenger[0]["playbox_case_sha256"] = digest(canonical(challenger[1]))
        held, release = Event(), Event()
        original = replay.replay_playbox

        def parked(playbox, guest):
            if playbox["target_kind"] == "web_app":
                held.set()
                if not release.wait(5):
                    raise AssertionError("test never released actor")
            return original(playbox, guest)

        with patch.object(replay, "replay_playbox", side_effect=parked), ThreadPoolExecutor() as pool:
            first = pool.submit(replay_fixture, *args)
            try:
                self.assertTrue(held.wait(5))
                self.refuses("second_actor", args, rc=5)
                self.refuses("second_actor", challenger, rc=5)
                self.assertEqual(replay_fixture(*other_surface)["status"], "OK")
            finally:
                release.set()
            self.assertEqual(first.result(timeout=5)["status"], "OK")
        self.assertEqual(replay_fixture(*args)["status"], "OK")

    def test_refuses_stale_restore_and_releases_actor(self):
        case, playbox, journal, recordings = fixture("web_app", "D0")
        _, records = vector("web_app")
        records = with_frames(playbox, records, 0)
        kind, restore, payload = records[0]
        restore["state_digest_observed"] = digest(b"stale")
        records[0] = kind, restore, payload
        sample = case["samples"][0]["id"]
        valid = recordings[sample]
        recordings[sample] = b"".join(packets(playbox, records)), valid[1]
        self.refuses("restore_state_mismatch", (case, playbox, journal, recordings), rc=4)
        recordings[sample] = valid
        self.assertEqual(replay_fixture(case, playbox, journal, recordings)["status"], "OK")

    def test_refuses_stale_action_generation(self):
        case, playbox, journal, recordings = args = fixture("web_app", "D0")
        mutate_readback(case, recordings, lambda row: row["session"].update(generation=7))
        self.refuses("stale_generation", args)

    def test_refuses_missing_guest_frame(self):
        case, playbox, journal, recordings = args = fixture("desktop_program", "D1")
        _, records = vector("desktop_program")
        records = with_frames(playbox, records, 0)
        del records[-2]
        sample = case["samples"][0]["id"]
        recordings[sample] = b"".join(packets(playbox, records)), recordings[sample][1]
        self.refuses("missing_frame", args)

    def test_refuses_action_pointing_to_declared_drop(self):
        case, playbox, journal, recordings = args = fixture("desktop_program", "D1")
        dropped = playbox["gaps"][0]["from_seq"]
        mutate_readback(case, recordings, lambda row: row["steps"][1].update(frame_seq=dropped))
        self.refuses("missing_action_frame", args)

    def test_refuses_byte_and_message_queue_overflow(self):
        for limit in ("queue_bytes", "queue_messages"):
            with self.subTest(limit=limit):
                case, playbox, journal, recordings = args = fixture("desktop_program", "D1")
                playbox["limits"][limit] = 1
                case["playbox_case_sha256"] = digest(canonical(playbox))
                self.refuses("queue_overflow", args, rc=6)

    def test_refuses_truncated_and_renumbered_journals(self):
        case, playbox, journal, recordings = fixture("web_app", "D0")
        first, last = journal.splitlines(keepends=True)
        self.refuses("journal_gap", (case, playbox, first, recordings))
        revised = json.loads(last)
        revised["step"] = 2
        revised_bytes = canonical(revised)
        case["journal"].update(sha256=digest(first + revised_bytes), head_sha256=digest(revised_bytes))
        self.refuses("journal_gap", (case, playbox, first + revised_bytes, recordings))

    def test_refuses_journal_with_wrong_predecessor_even_when_repinned(self):
        case, playbox, journal, recordings = fixture("web_app", "D0")
        first, last = journal.splitlines(keepends=True)
        revised = json.loads(last)
        revised["prev_sha256"] = "0" * 64
        revised_bytes = canonical(revised)
        case["journal"].update(sha256=digest(first + revised_bytes), head_sha256=digest(revised_bytes))
        self.refuses("journal_predecessor_mismatch", (case, playbox, first + revised_bytes, recordings))

    def test_refuses_tampered_or_missing_action_readback(self):
        case, _, _, recordings = args = fixture("web_app", "D0")
        mutate_readback(case, recordings, lambda row: row["steps"][0]["state"].update(count=99), repin=False)
        self.refuses("readback_witness_mismatch", args, rc=4)
        case, _, _, recordings = args = fixture("web_app", "D0")
        mutate_readback(case, recordings, lambda row: row["steps"].pop())
        self.refuses("missing_post_state", args)

    def test_refuses_substituted_c2_frame_and_excess_regions(self):
        for alteration, code, rc in (
            (lambda vision: vision.update(frame_sha256="0" * 64), "vision_frame_mismatch", 5),
            (lambda vision: vision["changed_regions"].extend(vision["changed_regions"] * 16),
             "invalid_vision_entries", 2),
        ):
            with self.subTest(code=code):
                case, _, _, recordings = args = fixture("web_app", "D0")

                def edit(row):
                    step = row["steps"][0]
                    vision = json.loads(step["vision_json"])
                    alteration(vision)
                    step["vision_json"] = json.dumps(vision)

                mutate_readback(case, recordings, edit)
                self.refuses(code, args, rc=rc)

    def test_refuses_path_downgrade_and_irreversible_coordinates(self):
        case, _, _, recordings = args = fixture("web_app", "D0")
        mutate_readback(case, recordings, lambda row: row["steps"][0].update(path="ax"))
        self.refuses("actuation_path_order", args, rc=5)
        case, _, _, recordings = args = fixture("web_app", "D0")
        mutate_readback(case, recordings, lambda row: row["steps"][1].update(
            path="coordinates", available_paths=["coordinates"], unique_match=False, match_level=None))
        self.refuses("irreversible_action_refused", args, rc=5)

    def test_refuses_missing_desktop_release_all(self):
        case, _, _, recordings = args = fixture("desktop_program", "D1")
        mutate_readback(case, recordings, lambda row: row.update(released_all=False))
        self.refuses("release_all_missing", args, rc=5)

    def test_refuses_mask_covering_all_pixels_and_inadequate_d2_sample(self):
        case, _, _, _ = args = fixture("desktop_program", "D1")
        case["masks"][0].update(x=0, w=2)
        self.refuses("no_unmasked_pixels", args, rc=3)
        case, _, _, recordings = args = fixture("small_game", "D2")
        sample = case["samples"].pop()
        del recordings[sample["id"]]
        self.refuses("insufficient_determinism_samples", args, rc=3)

    def test_live_path_parks_before_any_provider_activity(self):
        with patch.object(replay, "replay_playbox", side_effect=AssertionError("fixture replay entered")):
            with self.assertRaises(LiveCaptureRefused) as raised:
                capture_live()
            with self.assertRaises(KernelError) as rejected:
                case, playbox, journal, recordings = fixture("web_app", "D0")
                replay_fixture({**case, "origin": "live"}, playbox, journal, recordings)
        self.assertEqual((rejected.exception.code, rejected.exception.path),
                         ("schema_mismatch", "$/origin"))
        self.assertEqual((raised.exception.status, raised.exception.rc), ("INCOMPLETE", 3))
        self.assertEqual(raised.exception.firecracker_n1_product, "HOLD")
        self.assertIn("qualified Q8 channel", raised.exception.missing_gates)
        receipt = replay_fixture(*fixture("web_app", "D0"))
        self.assertEqual(receipt["live"]["route"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(receipt["live"]["gates"],
                         {gate: "AUSENTE — no inventar" for gate in raised.exception.missing_gates})
        self.assertIsNone(receipt["coverage"]["live"])


if __name__ == "__main__":
    unittest.main()
