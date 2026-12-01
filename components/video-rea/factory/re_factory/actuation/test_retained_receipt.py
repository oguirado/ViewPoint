# SPDX-License-Identifier: AGPL-3.0-only
"""Independent receipt pins and adverse controls for the RF-A journal readback."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Event
from unittest.mock import patch

from .. import actuation
from ..kernel import KernelError, canonical_s
from ..playbox.test_playbox import canonical, digest, packets, vector
from . import replay
from .test_actuation import RECEIPT_RUNGS, fixture, mutate_readback, with_frames


# SHA-256 pins from the accepted be664ad35 receipts and its D3 fixture replay.
PINS = {
    "web_app": "51df336b0b83aded94cfad4159018e5a04f3741bdb5bb6d1127f11251bafa553",
    "desktop_program": "2262c4cf54fce0da8774bb37e442531bc162606fcedfa5b90394d83735f793c6",
    "small_game": "ca1951ea8e9297563f8b8bac08acf615d92b6849296c982f1cda2bbf3d4033fe",
}
D3_PIN = "f205822fc6bfb441164413e96eefce1a1dd8da11bd973021eb3e94decf579385"


def published(kind):
    return Path(__file__).with_name("receipts").joinpath(kind + ".json").read_bytes(), PINS[kind]


class RetainedReceiptTests(unittest.TestCase):
    def refuses(self, code, rc, receipt, args):
        with self.assertRaises(KernelError) as raised:
            actuation.verify_retained_receipt(*receipt, *args)
        self.assertEqual((raised.exception.code, raised.exception.rc), (code, rc))

    def test_reopens_each_published_target_and_checks_each_sample(self):
        for kind, rung in RECEIPT_RUNGS.items():
            with self.subTest(kind=kind):
                case, playbox, journal, recordings = args = fixture(kind, rung)
                raw, pin = published(kind)
                receipt = actuation.verify_retained_receipt(raw, pin, *args)
                self.assertEqual(canonical_s(receipt), raw)
                self.assertEqual((receipt["target_kind"], receipt["target_sha256"]),
                                 (kind, digest(kind.encode())))
                self.assertEqual(receipt["run_nonce"], case["run_nonce"])
                self.assertEqual(receipt["journal"]["sha256"], digest(journal))
                self.assertIsNone(receipt["coverage"]["presentation_timestamps"])
                self.assertEqual(receipt["determinism"]["class"], rung)
                self.assertEqual(receipt["determinism"]["fidelity_ceiling"], "FL4")
                self.assertEqual(receipt["mcap"]["run_status"], "queued")
                self.assertEqual(receipt["live"]["route"], "LIVE_EXECUTION_PARKED")
                self.assertEqual(receipt["live"]["firecracker_n1_product"], "HOLD")
                inputs = [json.loads(line) for line in journal.splitlines()]
                frame_seqs = (playbox["frame_anchor"]["seq"] + 1, playbox["last_seq"])
                self.assertEqual([sample["id"] for sample in receipt["samples"]], list(recordings))
                for sample in receipt["samples"]:
                    guest, raw = recordings[sample["id"]]
                    readback = json.loads(raw)
                    a1 = sample["playbox"]
                    for field, expected in readback["session"].items():
                        self.assertEqual(a1[field], expected)
                    self.assertEqual((a1["generation_before"], a1["generation"]), (7, 8))
                    self.assertEqual(a1["target_sha256"], receipt["target_sha256"])
                    self.assertEqual(a1["frames"]["gaps"], playbox["gaps"])
                    self.assertEqual(a1["frames"]["eligible"], frame_seqs[-1] - frame_seqs[0] + 1)
                    self.assertEqual(a1["queue"], {
                        "eligible_messages": 5, "reopened_messages": 5,
                        "offered_bytes": len(guest), "reopened_bytes": len(guest),
                        "max_bytes": playbox["limits"]["queue_bytes"],
                        "max_messages": playbox["limits"]["queue_messages"],
                    })
                    self.assertEqual(
                        [(step["step"], step["tick"], step["frame_seq"], step["frame_sha256"],
                          step["post_state_sha256"])
                         for step in sample["post_states"]],
                        [(row["step"], row["tick"], seq, json.loads(state["vision_json"])["frame_sha256"],
                          digest(canonical(state["state"])))
                         for row, seq, state in zip(inputs, frame_seqs, readback["steps"])],
                    )

    def test_reopens_d3_fixture_with_fl2_ceiling_and_scoped_limits(self):
        args = fixture("web_app", "D3")
        raw = canonical_s(actuation.replay_fixture(*args))
        result = actuation.verify_retained_receipt(raw, D3_PIN, *args)
        comparison = result["determinism"]
        self.assertEqual((comparison["class"], comparison["fidelity_ceiling"]), ("D3", "FL2"))
        self.assertEqual(comparison["rungs"]["D3"]["status"], "UNSTABLE")
        self.assertTrue(all(row["coverage_limit"] for row in comparison["rungs"].values()))

    def test_requires_a_valid_separate_pin_and_canonical_fixture_bytes(self):
        raw, pin = published("web_app")
        args = fixture("web_app", "D0")
        noncanonical = b" " + raw
        with patch.object(replay, "replay_fixture", side_effect=AssertionError("fixture replay entered")):
            self.refuses("invalid_retained_receipt_pin", 2, (raw, None), args)
            self.refuses("invalid_retained_receipt", 2, (raw.decode(), pin), args)
            self.refuses("retained_receipt_pin_mismatch", 4, (raw, PINS["desktop_program"]), args)
            self.refuses("retained_receipt_pin_mismatch", 4, (noncanonical, pin), args)
            self.refuses("noncanonical_actuation_record", 2, (noncanonical, digest(noncanonical)), args)
            with patch.object(replay, "MAX_JSON_BYTES", len(raw) - 1):
                self.refuses("retained_receipt_size_limit", 6, (raw, pin), args)

    def test_rejects_a_genuine_receipt_from_another_run_nonce(self):
        original = fixture("web_app", "D0")
        foreign = fixture("web_app", "D0", run_nonce="independent-other-run")
        raw = canonical_s(actuation.replay_fixture(*foreign))
        foreign_pin = digest(raw)
        receipt = actuation.verify_retained_receipt(raw, foreign_pin, *foreign)
        self.assertEqual(receipt["run_nonce"], foreign[0]["run_nonce"])
        self.assertEqual(foreign[1], original[1])
        self.refuses("retained_receipt_replay_mismatch", 4, (raw, foreign_pin), original)

    def test_distinguishes_reassigned_occurrences_with_identical_pixels(self):
        original = fixture("web_app", "D0", repeat_last_frame=True)
        raw = canonical_s(actuation.replay_fixture(*original))
        retained = raw, digest(raw)
        expected = actuation.verify_retained_receipt(*retained, *original)
        changed = deepcopy(original)
        case, playbox, _, recordings = changed
        for index in range(len(case["samples"])):
            mutate_readback(case, recordings,
                            lambda row: row["steps"][-1].update(frame_seq=playbox["last_seq"]),
                            sample_index=index)
        reassigned = actuation.replay_fixture(*changed)
        self.assertEqual(reassigned["determinism"]["class"], "D0")
        for was, now in zip(expected["samples"], reassigned["samples"]):
            before, after = was["post_states"][-1], now["post_states"][-1]
            self.assertEqual((before["frame_seq"], after["frame_seq"]),
                             (playbox["last_seq"] - 1, playbox["last_seq"]))
            self.assertEqual(before["frame_sha256"], after["frame_sha256"])
            self.assertEqual(before["post_state_sha256"], after["post_state_sha256"])
            self.assertEqual(was["guest_sha256"], now["guest_sha256"])
        self.refuses("retained_receipt_replay_mismatch", 4, retained, changed)

    def test_rejects_altered_retained_claims_even_with_matching_hashes(self):
        retained = published("desktop_program")
        args = fixture("desktop_program", "D1")
        for path, value in (
            (("target_sha256",), PINS["small_game"]),
            (("samples", 0, "playbox", "capsule_session"), "other-session"),
            (("samples", 1, "playbox", "generation"), 7),
            (("samples", 0, "playbox", "frames", "gaps"), []),
            (("samples", 0, "playbox", "queue", "eligible_messages"), 4),
            (("samples", 1, "playbox", "queue", "offered_bytes"), 1),
            (("samples", 1, "post_states", 0, "post_state_sha256"), PINS["web_app"]),
            (("determinism", "rungs", "D1", "coverage_limit"), "all pixels verified"),
            (("coverage", "presentation_timestamps"), 0),
        ):
            with self.subTest(path=path):
                altered = json.loads(retained[0])
                parent = altered
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = value
                raw = canonical_s(altered)
                self.refuses("retained_receipt_replay_mismatch", 4, (raw, digest(raw)), args)

    def test_rejects_a_removed_journal_step(self):
        case, playbox, journal, recordings = fixture("web_app", "D0")
        self.refuses("journal_gap", 2, published("web_app"),
                     (case, playbox, journal.splitlines(keepends=True)[-1], recordings))

    def test_rejects_substituted_playbox_case_and_unregistered_recording(self):
        case, _, journal, recordings = args = fixture("web_app", "D0")
        retained = published("web_app")
        other, _ = vector("desktop_program")
        self.refuses("playbox_case_mismatch", 4, retained, (case, other, journal, recordings))
        self.refuses("sample_set_mismatch", 2, retained,
                     (*args[:3], {**recordings, "unregistered": next(iter(recordings.values()))}))

    def test_rejects_stale_generation_in_preregistered_readback(self):
        case, playbox, _, recordings = args = fixture("web_app", "D0")
        stale = playbox["actor"]["generation"] - 1
        mutate_readback(case, recordings, lambda row: row["session"].update(generation=stale))
        self.refuses("stale_generation", 2, published("web_app"), args)

    def test_rejects_stale_restore_and_missing_frame_in_preregistered_guest(self):
        for error, rc in (("restore_state_mismatch", 4), ("missing_frame", 2)):
            with self.subTest(error=error):
                case, playbox, _, recordings = args = fixture("desktop_program", "D1")
                _, records = vector("desktop_program")
                records = with_frames(playbox, records, 0)
                if error == "restore_state_mismatch":
                    records[0][1]["state_digest_observed"] = digest(b"stale restore state")
                else:
                    del records[-2]
                sample = case["samples"][0]
                guest = b"".join(packets(playbox, records))
                sample["guest_sha256"] = digest(guest)
                recordings[sample["id"]] = guest, recordings[sample["id"]][1]
                self.refuses(error, rc, published("desktop_program"), args)

    def test_rejects_queue_overflow_on_each_denominator(self):
        for limit in ("queue_bytes", "queue_messages"):
            with self.subTest(limit=limit):
                case, playbox, _, _ = args = fixture("desktop_program", "D1")
                playbox["limits"][limit] = 1
                case["playbox_case_sha256"] = digest(canonical(playbox))
                self.refuses("queue_overflow", 6, published("desktop_program"), args)

    def test_rejects_second_actor_and_allows_readback_after_release(self):
        args = fixture("web_app", "D0")
        retained = published("web_app")
        held, release = Event(), Event()
        reopen_playbox = replay.replay_playbox

        def hold_actor(case, guest):
            held.set()
            if not release.wait(5):
                raise AssertionError("test did not release the held actor")
            return reopen_playbox(case, guest)

        with patch.object(replay, "replay_playbox", side_effect=hold_actor), ThreadPoolExecutor() as pool:
            first = pool.submit(actuation.replay_fixture, *args)
            try:
                self.assertTrue(held.wait(5))
                self.refuses("second_actor", 5, retained, args)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=5)["status"], "OK")
        self.assertEqual(actuation.verify_retained_receipt(*retained, *args)["status"], "OK")

    def test_rejects_live_receipt_and_live_case_before_reopening_playbox(self):
        retained = published("web_app")
        case, playbox, journal, recordings = args = fixture("web_app", "D0")
        claimed = json.loads(retained[0])
        claimed["origin"] = "live"
        raw = canonical_s(claimed)
        with patch.object(replay, "replay_playbox", side_effect=AssertionError("playbox replay entered")):
            self.refuses("schema_mismatch", 2, (raw, digest(raw)), args)
            self.refuses("schema_mismatch", 2, retained,
                         ({**case, "origin": "live"}, playbox, journal, recordings))
            with self.assertRaises(actuation.LiveCaptureRefused) as raised:
                actuation.capture_live()
        self.assertEqual((raised.exception.status, raised.exception.rc), ("INCOMPLETE", 3))
        self.assertEqual(raised.exception.firecracker_n1_product, "HOLD")
