# SPDX-License-Identifier: AGPL-3.0-only
"""Pre-outcome fixture selections and rehashed policy substitution controls."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from ..kernel import KernelError, canonical_s
from ..playbox.test_playbox import digest, packets, vector
from . import LiveCaptureRefused, capture_live, replay, replay_fixture, verify_retained_receipt
from . import test_actuation
from .test_actuation import RECEIPT_RUNGS, SEQUENCES, fixture, mutate_readback, with_frames
from .test_retained_receipt import D3_PIN, published


# Independent pins for the synthetic plans. Selections are loaded before the
# observations are constructed and contain only the plan and schedule.
PINS = {
    "web_app": "0763343adfeb14a8fabec127efc982f1d9e3faf10a125bd68e3b6c5670bad9aa",
    "desktop_program": "afb000874d2c2c1a8434494a3a4594bfba6f31aa882c5d8ce9916f5b5735084f",
    "small_game": "6f764aa26251270f23f6634578b284576369e84e927dfab8192b524b5e3bcaf5",
    "web_app_d3": "46997870a2dc3e0a9a5aee7c6e6340c311e3a93495ab7bd25b2a31ce1c0ee376",
}


def selected(name):
    raw = Path(__file__).with_name("policy_selections").joinpath(name + ".json").read_bytes()
    return {"selection_bytes": raw, "selection_sha256": PINS[name]}


def pin_selection(plan):
    raw = canonical_s(plan)
    return {"selection_bytes": raw, "selection_sha256": digest(raw)}


class DeterminismPolicyTests(unittest.TestCase):
    def test_qualifies_published_receipts_and_reopens_qualified_receipts(self):
        for kind, rung in RECEIPT_RUNGS.items():
            with self.subTest(kind=kind):
                selection = selected(kind)
                args = fixture(kind, rung)
                raw, pin = published(kind)
                historical = verify_retained_receipt(raw, pin, *args, **selection)
                self.assertEqual(canonical_s(historical), raw)
                reopened = replay_fixture(*args, **selection)
                self.assertEqual(reopened, {
                    **historical, "qualification": {"policy_selection_sha256": PINS[kind]},
                })
                self.assertEqual(reopened["determinism"]["class"], rung)
                self.assertEqual(reopened["determinism"]["fidelity_ceiling"], "FL4")
                self.assertTrue(all(row["coverage_limit"] for row in reopened["determinism"]["rungs"].values()))
                new_raw = canonical_s(reopened)
                self.assertEqual(
                    verify_retained_receipt(new_raw, digest(new_raw), *args, **selection), reopened,
                )

    def test_qualifies_d3_with_fl2_ceiling_and_coverage_limits(self):
        selection = selected("web_app_d3")
        args = fixture("web_app", "D3")
        expected = verify_retained_receipt(canonical_s(replay_fixture(*args)), D3_PIN, *args)
        result = replay_fixture(*args, **selection)
        self.assertEqual(result["qualification"], {"policy_selection_sha256": PINS["web_app_d3"]})
        self.assertEqual(result["coverage"], expected["coverage"])
        comparison = result["determinism"]
        self.assertEqual(comparison, expected["determinism"])
        self.assertEqual((comparison["class"], comparison["fidelity_ceiling"]), ("D3", "FL2"))
        self.assertEqual(comparison["rungs"]["D3"]["status"], "UNSTABLE")

    def assert_policy_substitution_fails(
        self, args, edit, selection, original_rung, altered_rung, mismatch_path,
    ):
        case, playbox, journal, recordings = args
        original = replay_fixture(*args, **selection)
        self.assertEqual(original["determinism"]["class"], original_rung)
        changed = deepcopy(case)
        edit(changed)
        offered = (changed, playbox, journal, recordings)
        rehashed = replay_fixture(*offered)
        self.assertNotEqual(rehashed["case_sha256"], original["case_sha256"])
        self.assertEqual(rehashed["case_sha256"], digest(canonical_s(changed)))
        self.assertEqual(rehashed["journal"], original["journal"])
        self.assertEqual(rehashed["determinism"]["class"], altered_rung)
        self.assertNotIn("qualification", rehashed)
        raw = canonical_s(rehashed)
        pin = digest(raw)
        self.assertEqual(verify_retained_receipt(raw, pin, *offered), rehashed)
        claimed = canonical_s({**rehashed, "qualification": original["qualification"]})
        mismatch = ("determinism_policy_selection_mismatch", mismatch_path, 4)
        with patch.object(replay, "_actor", side_effect=AssertionError("actor entered")):
            with self.assertRaises(KernelError) as caught:
                replay_fixture(*offered, **selection)
            error = caught.exception
            self.assertEqual((error.code, error.path, error.rc), mismatch)
            for receipt_bytes, receipt_pin in ((raw, pin), (claimed, digest(claimed))):
                with self.assertRaises(KernelError) as caught:
                    verify_retained_receipt(receipt_bytes, receipt_pin, *offered, **selection)
                error = caught.exception
                self.assertEqual((error.code, error.path, error.rc), mismatch)

    def test_rejects_widened_mask_with_rehashed_case_and_receipt(self):
        selection = selected("desktop_program")

        def wide_frames(case, records, variant):
            records = with_frames(case, records, variant)
            predecessor = digest(canonical_s(case["frame_anchor"]))
            for index in (2, 3):
                kind, frame, payload = records[index]
                payload += b"\x60\x61\x62"
                frame.update(width=3, frame_sha256=digest(payload), prev_row_sha256=predecessor)
                predecessor = digest(canonical_s(frame))
                records[index] = (kind, frame, payload)
            return records

        with patch.object(test_actuation, "with_frames", wide_frames):
            args = fixture("desktop_program", "D1")
        self.assert_policy_substitution_fails(
            args, lambda case: case["masks"][0].update(w=2), selection, "D1", "D1",
            "$/selection",
        )

    def test_rejects_relaxed_tolerance_with_rehashed_case_and_receipt(self):
        selection = selected("web_app_d3")
        self.assert_policy_substitution_fails(
            fixture("web_app", "D3"), lambda case: case["distribution"].update(max_quantile_delta=100),
            selection, "D3", "D2", "$/selection/distribution/max_quantile_delta",
        )

    def test_rejects_another_terminal_metric_with_rehashed_case_and_receipt(self):
        selection = selected("web_app_d3")
        case, _, _, recordings = args = fixture("web_app", "D3")
        for index in range(len(case["samples"])):
            mutate_readback(case, recordings, lambda row: row["steps"][-1]["state"].update(alt_count=8),
                            sample_index=index)
        self.assert_policy_substitution_fails(
            args, lambda offered: offered["distribution"].update(metric_key="alt_count"), selection,
            "D3", "D2", "$/selection/distribution/metric_key",
        )

    def test_rejects_moved_sample_with_rehashed_case_and_receipt(self):
        plan = json.loads(selected("web_app")["selection_bytes"])
        plan["samples"] = [
            {"id": f"sample-{index}", "cohort": "reference" if index < 2 else "replay"}
            for index in range(4)
        ]
        selection = pin_selection(plan)
        with patch.dict(SEQUENCES, {"D0": ((0, 8),) * 4}):
            args = fixture("web_app", "D0")
        self.assert_policy_substitution_fails(
            args, lambda case: case["samples"][2].update(cohort="reference"), selection, "D0", "D0",
            "$/selection/samples/2/cohort",
        )

    def test_rejects_incorrect_target_journal_and_scheduled_ids(self):
        selection = selected("small_game")
        args = fixture("small_game", "D2")
        for field, edit in (
            ("target", lambda plan: plan.update(target_sha256=digest(b"another target"))),
            ("journal", lambda plan: plan["journal"].update(sha256=digest(b"another journal"))),
            ("sample", lambda plan: plan["samples"][0].update(id="another-sample")),
        ):
            with self.subTest(field=field):
                plan = json.loads(selection["selection_bytes"])
                edit(plan)
                with self.assertRaisesRegex(KernelError, "determinism_policy_selection_mismatch"):
                    replay_fixture(*args, **pin_selection(plan))

    def test_requires_both_selection_and_independent_pin(self):
        selection = selected("web_app")
        args = fixture("web_app", "D0")
        receipt = replay_fixture(*args, **selection)
        raw = canonical_s(receipt)
        self.assertNotIn("qualification", replay_fixture(*args))
        self.assertNotIn("qualification", verify_retained_receipt(*published("web_app"), *args))
        for incomplete in ({}, {"selection_bytes": selection["selection_bytes"]},
                           {"selection_sha256": selection["selection_sha256"]}):
            with self.subTest(incomplete=tuple(incomplete)):
                with self.assertRaisesRegex(KernelError, "determinism_policy_selection_absent"):
                    verify_retained_receipt(raw, digest(raw), *args, **incomplete)
        swapped = {**selection, "selection_sha256": PINS["desktop_program"]}
        with self.assertRaisesRegex(KernelError, "determinism_policy_selection_pin_mismatch"):
            replay_fixture(*args, **swapped)
        receipt["qualification"]["policy_selection_sha256"] = swapped["selection_sha256"]
        forged = canonical_s(receipt)
        with self.assertRaisesRegex(KernelError, "retained_receipt_replay_mismatch"):
            verify_retained_receipt(forged, digest(forged), *args, **selection)

    def test_qualified_replay_keeps_a1_and_actor_refusals(self):
        selection = selected("desktop_program")
        case, playbox, journal, recordings = args = fixture("desktop_program", "D1")
        sample = case["samples"][0]["id"]
        _, unsealed = vector("desktop_program")
        for code in ("restore_state_mismatch", "missing_frame"):
            with self.subTest(code=code):
                records = with_frames(playbox, unsealed, 0)
                if code == "restore_state_mismatch":
                    records[0][1]["state_digest_observed"] = digest(b"stale")
                else:
                    del records[-2]
                guest = b"".join(packets(playbox, records))
                offered = deepcopy(case)
                offered["samples"][0]["guest_sha256"] = digest(guest)
                with self.assertRaisesRegex(KernelError, code):
                    replay_fixture(offered, playbox, journal, {**recordings, sample: (guest, recordings[sample][1])},
                                   **selection)
        for limit in ("queue_bytes", "queue_messages"):
            with self.subTest(limit=limit):
                constrained = deepcopy(playbox)
                constrained["limits"][limit] = 1
                playbox_sha256 = digest(canonical_s(constrained))
                plan = json.loads(selection["selection_bytes"])
                plan["playbox_case_sha256"] = playbox_sha256
                with self.assertRaisesRegex(KernelError, "queue_overflow"):
                    replay_fixture({**case, "playbox_case_sha256": playbox_sha256}, constrained,
                                   journal, recordings, **pin_selection(plan))
        with replay._actor(playbox["actor"]["playbox_id"]):
            with self.assertRaisesRegex(KernelError, "second_actor"):
                replay_fixture(*args, **selection)
        self.assertEqual(replay_fixture(*args, **selection)["qualification"]["policy_selection_sha256"],
                         selection["selection_sha256"])

    def test_refuses_capsule_boot_and_live_capture_before_actor_acquisition(self):
        from . import boot_capsule

        with patch.object(replay, "_actor", side_effect=AssertionError("actor entered")):
            for entry in (boot_capsule, capture_live):
                with self.subTest(entry=entry.__name__):
                    with self.assertRaises(LiveCaptureRefused) as caught:
                        entry()
                    error = caught.exception
                    self.assertEqual((error.status, error.rc, error.firecracker_n1_product),
                                     ("INCOMPLETE", 3, "HOLD"))
                    self.assertTrue({
                        "Atalaya Unit 19 REA-CAPSULE (C4/C5)", "applicable Atalaya Unit 9 CKPT-RESTORE",
                        "admitted image", "qualified Q8 channel",
                    }.issubset(error.missing_gates))
