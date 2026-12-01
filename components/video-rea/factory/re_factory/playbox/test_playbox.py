# SPDX-License-Identifier: AGPL-3.0-only

import json
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from struct import pack
from unittest.mock import patch

from .. import playbox
from ..kernel import KernelError
from . import LiveCaptureRefused, capture_live, frame_packet, replay_fixture

CAPSULE = Path(__file__).resolve().parents[1] / "capsule" / "fixtures"
STATE = b"fixture-state-at-checkpoint"
MAP = b"fixture-map"
PIXELS = (b"\x01\x02\x03", b"\x04\x05\x06")


def canonical(record):
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(raw):
    return sha256(raw).hexdigest()


def accepted(name, group="valid"):
    return json.loads((CAPSULE / group / (name + ".json")).read_bytes())


def fence(record):
    return {key: record[key] for key in ("capsule_session", "generation", "epoch")}


def seal_checkpoint(checkpoint):
    checkpoint.pop("checkpoint_id")
    checkpoint["checkpoint_id"] = digest(canonical(checkpoint))


def vector(kind="small_game"):
    placement_name, checkpoint_names, dropped = {
        "web_app": ("hostile_vm", ("checkpoint_journal",), 0),
        "desktop_program": ("hostile_vm", ("checkpoint_vm",), 1),
        "small_game": ("hostile_microvm", ("checkpoint_journal", "checkpoint_microvm"), 2),
    }[kind]
    placement = accepted(placement_name)
    actor = accepted("session_actor")
    actor["hostile_decision_id"] = placement["decision_id"]
    # Give each fixture its own target, playbox, boot and session.
    for field in ("capsule_session", "boot_id"):
        actor[field] = placement[field] = f"{kind}-{field}"
    actor["playbox_id"] = f"{kind}-playbox"
    target = digest(kind.encode())
    placement["target_sha256"] = target

    checkpoints = [accepted(name) for name in checkpoint_names]
    parent = None
    for checkpoint in checkpoints:
        checkpoint["playbox_id"] = actor["playbox_id"]
        checkpoint["session"]["capsule_session"] = actor["capsule_session"]
        checkpoint["state_digest"] = digest(STATE)
        checkpoint["parent"] = parent
        seal_checkpoint(checkpoint)
        parent = checkpoint["checkpoint_id"]
    restore = accepted("restore")
    restore.update(session=fence(actor), checkpoint_id=parent,
                   backend=checkpoint["backend"], state_digest_observed=digest(STATE))

    anchor = accepted("frame")
    anchor.update(capsule_session=actor["capsule_session"], boot_id=actor["boot_id"])
    first = {
        **anchor, "seq": 11, "width": 1, "height": 1, "ram_ref": "fixture-pixels-first",
        "frame_sha256": digest(PIXELS[0]), "prev_row_sha256": digest(canonical(anchor)),
    }
    gap = {"from_seq": 12, "to_seq": 11 + dropped, "reason": "fixture_dropped"} if dropped else None
    last = {
        **first, "seq": 12 + dropped, "gap": gap, "ram_ref": "fixture-pixels-last",
        "frame_sha256": digest(PIXELS[1]), "prev_row_sha256": digest(canonical(first)),
    }
    case = {
        "schema": "re.playbox_fixture/v1", "origin": "fixture",
        "target_kind": kind, "target_sha256": target,
        "context": {
            "image_sha256": digest(b"synthetic image"), "authority_epoch": 8,
            "clock_id": "fixture-clock", "observer_id": "fixture-observer",
        },
        "actor": actor, "placement": placement, "checkpoints": checkpoints,
        "frame_anchor": anchor, "last_seq": last["seq"], "gaps": [gap] if gap else [],
        "map_sha256": digest(MAP),
        "limits": {"packet_bytes": 1536, "stream_bytes": 4096,
                   "queue_bytes": 3840, "queue_messages": 8},
    }
    return case, [
        ("restore", restore, STATE), ("map", {}, MAP),
        ("frame", first, PIXELS[0]), ("frame", last, PIXELS[1]),
        ("stop", {"session": fence(actor), "context": deepcopy(case["context"])}, b""),
    ]


def packets(case, records):
    """Construct reference bytes independently of the playbox encoder."""
    previous = digest(canonical(case))
    result = []
    for kind, record, payload in records:
        metadata = canonical({
            "schema": "re.playbox_guest_fixture/v1", "kind": kind, "record": record,
            "prev_sha256": previous, "payload_bytes": len(payload),
            "payload_sha256": digest(payload),
        })
        packet = pack(">I", len(metadata)) + metadata + payload
        result.append(packet)
        previous = digest(packet)
    return result


def branch_vector(kind, journal):
    case, records = vector(kind)
    parent = case["checkpoints"][-1]
    leaf = {
        **parent, "parent": parent["checkpoint_id"], "tick": parent["tick"] + 1,
        "journal_sha256": digest(journal),
    }
    seal_checkpoint(leaf)
    selection = leaf["checkpoint_id"]
    case["checkpoints"].append(leaf)
    records[0][1]["checkpoint_id"] = selection
    return selection, case, records


class RestoreBranchTests(unittest.TestCase):
    def test_selected_siblings_reopen_their_own_streams(self):
        for kind in ("web_app", "desktop_program", "small_game"):
            terminal_digests = set()
            for journal in (b"original journal", b"sibling journal"):
                with self.subTest(kind=kind, journal=journal):
                    selection, case, records = branch_vector(kind, journal)
                    framed = packets(case, records)
                    stream = b"".join(framed)
                    receipt = playbox.replay_fixture_for_branch(
                        case, stream, expected_checkpoint_id=selection,
                    )
                    self.assertEqual(receipt, replay_fixture(case, stream))
                    self.assertEqual(receipt["schema"], "re.playbox_fixture_receipt/v1")
                    self.assertEqual((receipt["status"], receipt["rc"]), ("OK", 0))
                    self.assertEqual((receipt["origin"], receipt["promotion"]), ("fixture", False))
                    self.assertEqual(receipt["checkpoint_id"], selection)
                    self.assertEqual(receipt["terminal_packet_sha256"], digest(framed[-1]))
                    self.assertNotIn(receipt["terminal_packet_sha256"], terminal_digests)
                    terminal_digests.add(receipt["terminal_packet_sha256"])

    def test_refuses_fully_relinked_sibling_under_original_selection(self):
        for kind in ("web_app", "desktop_program", "small_game"):
            with self.subTest(kind=kind):
                selection, original, records = branch_vector(kind, b"original journal")
                sibling_id, sibling, sibling_records = branch_vector(kind, b"sibling journal")
                self.assertNotEqual(selection, sibling_id)
                self.assertEqual(original["checkpoints"][:-1], sibling["checkpoints"][:-1])
                self.assertEqual(original["target_sha256"], sibling["target_sha256"])
                for key in ("parent", "session", "state_digest"):
                    self.assertEqual(original["checkpoints"][-1][key], sibling["checkpoints"][-1][key])
                self.assertEqual(records[0][2], sibling_records[0][2])
                framed = packets(sibling, sibling_records)
                for original_packet, sibling_packet in zip(packets(original, records), framed):
                    self.assertNotEqual(original_packet, sibling_packet)
                stream = b"".join(framed)
                self.assertEqual(replay_fixture(sibling, stream)["checkpoint_id"], sibling_id)
                with self.assertRaises(KernelError) as caught:
                    playbox.replay_fixture_for_branch(sibling, stream, expected_checkpoint_id=selection)
                self.assertEqual((caught.exception.code, caught.exception.rc),
                                 ("restore_branch_mismatch", 4))

    def test_refuses_missing_selection_on_branch_entry_point(self):
        _, case, records = branch_vector("small_game", b"original journal")
        stream = b"".join(packets(case, records))
        for selection in ({}, {"expected_checkpoint_id": None}):
            with self.subTest(selection=selection):
                with self.assertRaises(KernelError) as caught:
                    playbox.replay_fixture_for_branch(case, stream, **selection)
                self.assertEqual((caught.exception.code, caught.exception.rc),
                                 ("missing_restore_branch_selection", 2))

    def test_refuses_malformed_selection(self):
        _, case, records = branch_vector("small_game", b"original journal")
        stream = b"".join(packets(case, records))
        for selection in ("", "f" * 63, ["f" * 64]):
            with self.subTest(selection=selection):
                with self.assertRaises(KernelError) as caught:
                    playbox.replay_fixture_for_branch(case, stream, expected_checkpoint_id=selection)
                self.assertEqual((caught.exception.code, caught.exception.rc),
                                 ("invalid_restore_branch_selection", 2))

    def test_branch_entry_point_refuses_live_origin(self):
        selection, case, records = branch_vector("small_game", b"original journal")
        case["origin"] = "live"
        stream = b"".join(packets(case, records))
        with self.assertRaises(KernelError) as caught:
            playbox.replay_fixture_for_branch(case, stream, expected_checkpoint_id=selection)
        self.assertEqual((caught.exception.code, caught.exception.path, caught.exception.rc),
                         ("schema_mismatch", "$/origin", 2))


class PlayboxTests(unittest.TestCase):
    def refusal(self, code, case, offered, *, rc=2, path=None):
        stream = offered if type(offered) is bytes else b"".join(packets(case, offered))
        with self.assertRaises(KernelError) as caught:
            replay_fixture(case, stream)
        self.assertEqual((caught.exception.code, caught.exception.rc), (code, rc))
        if path is not None:
            self.assertEqual(caught.exception.path, path)

    def test_three_targets_reopen_state_generation_frame_gaps_and_queue(self):
        for kind, drops in (("web_app", 0), ("desktop_program", 1), ("small_game", 2)):
            with self.subTest(kind=kind):
                case, records = vector(kind)
                framed = packets(case, records)
                stream = b"".join(framed)
                receipt = replay_fixture(case, stream)
                self.assertEqual((receipt["origin"], receipt["promotion"]), ("fixture", False))
                self.assertEqual((receipt["target_kind"], receipt["target_sha256"]),
                                 (kind, digest(kind.encode())))
                self.assertEqual(
                    (receipt["generation_before"], receipt["generation"], receipt["epoch"]),
                    (7, 8, 12),
                )
                self.assertEqual(receipt["context"], case["context"])
                self.assertEqual(receipt["checkpoint_tick"], 120)
                self.assertEqual(receipt["checkpoint_id"], case["checkpoints"][-1]["checkpoint_id"])
                self.assertEqual(receipt["state_digest_observed"], digest(STATE))
                self.assertEqual(receipt["map_sha256"], digest(MAP))
                self.assertEqual(receipt["case_sha256"], digest(canonical(case)))
                self.assertEqual(receipt["placement_sha256"], digest(canonical(case["placement"])))
                self.assertEqual(receipt["terminal_packet_sha256"], digest(framed[-1]))
                self.assertEqual(receipt["frames"], {
                    "first_seq": 11, "last_seq": 12 + drops,
                    "eligible": 2 + drops, "accounted": 2 + drops,
                    "payloads_reopened": 2, "declared_dropped": drops,
                    "gaps": [{"from_seq": 12, "to_seq": 11 + drops, "reason": "fixture_dropped"}]
                    if drops else [],
                    "head_sha256": digest(canonical(records[-2][1])),
                })
                self.assertEqual(receipt["queue"], {
                    "eligible_messages": 5, "reopened_messages": 5,
                    "offered_bytes": len(stream), "reopened_bytes": len(stream),
                    "max_bytes": 3840, "max_messages": 8,
                })
                self.assertEqual(receipt["coverage_limits"], {
                    "anchor_frame_payload": None, "determinism_class": None, "live_coverage": None,
                    "physical_retirement": None, "live_timing": None, "aa_floor": None,
                    "status": "AUSENTE — no inventar",
                })
                self.assertEqual(canonical(replay_fixture(deepcopy(case), stream)), canonical(receipt))

    def test_encoder_matches_reference_bytes_at_exact_limits(self):
        case, records = vector()
        reference = packets(case, records)
        size = sum(map(len, reference))
        case["limits"] = {
            "packet_bytes": max(map(len, reference)), "stream_bytes": size,
            "queue_bytes": size, "queue_messages": len(reference),
        }
        reference = packets(case, records)
        previous = digest(canonical(case))
        encoded = []
        for kind, record, payload in records:
            packet = frame_packet(kind, record, payload, previous)
            encoded.append(packet)
            previous = digest(packet)
        self.assertEqual(encoded, reference)
        self.assertEqual(replay_fixture(case, b"".join(encoded))["status"], "OK")

    def test_reopens_pinned_mcap_contracts_as_queued(self):
        case, records = vector()
        actual = replay_fixture(case, b"".join(packets(case, records)))["mcap"]
        self.assertEqual(actual, {
            "run_status": "queued",
            "seal_sha256": "392955c09fb6ee077c024cbc64385a7709d44011996cff2b493c7e6ceaaa5776",
            "contract_refs": {
                "M-CAP-60FPS": "58314bf90845c4b2115752400486250ad516f2bc3ddae5f94f384d26398222d9",
                "M-CAP-STOP": "fc5d7db7102f50e3cd38ace5f44aec23dd7ad5c925ba23178ac323c6ef856110",
                "M-CAP-RJOURNAL": "e47ec47f76c97d46b12db9fc24d1456eb5b17d95afd102db83148ae00c181f61",
            },
        })
        with patch("factory.re_factory.playbox.replay.MCAP_SEAL_SHA256", "0" * 64):
            self.refusal("mcap_seal_mismatch", case, records, rc=4)

    def test_live_capture_refuses_and_fixture_contract_rejects_live_origin(self):
        with self.assertRaises(LiveCaptureRefused) as caught:
            capture_live()
        error = caught.exception
        self.assertEqual((error.code, error.status, error.rc, error.firecracker_n1_product),
                         ("live_capture_parked", "INCOMPLETE", 3, "HOLD"))
        self.assertEqual(set(error.missing_gates), {
            "Atalaya Unit 19 REA-CAPSULE (C4/C5)", "applicable Atalaya Unit 9 CKPT-RESTORE",
            "vp.capsule_profile/v1", "FC_BOOT_CONTRACT", "gb.decision/v1",
            "Tools grant_ref and MAIN checks", "admitted image", "qualified Q8 channel",
            "RF-V", "RF-Q",
        })
        case, records = vector()
        case["origin"] = "live"
        self.refusal("schema_mismatch", case, records, path="$/origin")

    def test_refuses_denied_placement_and_substituted_grant(self):
        case, records = vector()
        case["placement"] = accepted("hostile_denied")
        case["placement"]["target_sha256"] = case["target_sha256"]
        self.refusal("placement_policy_denied", case, records, rc=5)

        case, records = vector()
        case["placement"]["grant_ref"]["id"] = "different-grant"
        self.refusal("placement_binding_mismatch", case, records, path="$/placement/grant_ref")

    def test_refuses_reader_and_second_actor_binding_in_fixture_case(self):
        case, records = vector()
        case["actor"]["role"] = "reader"
        self.refusal("actor_required", case, records, path="$/actor/role")
        case, records = vector()
        case["second_actor"] = deepcopy(case["actor"])
        self.refusal("unknown_property", case, records, path="$/second_actor")

    def test_refuses_wrong_image_unqualified_observer_and_unchecked_window(self):
        for name, replacement in (("image_sha256", "0" * 64), ("observer_id", "other-observer"),
                                  ("clock_id", "other-clock"), ("authority_epoch", 0)):
            with self.subTest(name=name):
                case, records = vector()
                records[-1][1]["context"][name] = replacement
                self.refusal("stopped_context_mismatch", case, records, path="$/stop/context")
        case, records = vector()
        case["last_seq"] = case["frame_anchor"]["seq"]
        self.refusal("unchecked_frame_window", case, records)

    def test_refuses_broken_parent_or_stale_restore_readback(self):
        case, records = vector()
        case["checkpoints"] = case["checkpoints"][1:]
        self.refusal("checkpoint_parent_mismatch", case, records)
        case, records = vector()
        records[0][1]["state_digest_observed"] = accepted(
            "restore_mismatched_state", "invalid"
        )["state_digest_observed"]
        self.refusal("restore_state_mismatch", case, records, rc=4)
        case, records = vector()
        records[0] = ("restore", records[0][1], b"stale state payload")
        self.refusal("restore_state_mismatch", case, records, rc=4)
        case, records = vector()
        records[0][1]["session"]["epoch"] = accepted("stale_epoch", "invalid")["epoch"]
        self.refusal("stale_epoch", case, records, path="$/epoch")
        case, records = vector()
        restore = records[0][1]
        restore["session"]["generation"] = restore["generation_after"] = 7
        restore["generation_before"] = 6
        self.refusal("stale_generation", case, records, path="$/generation")

    def test_refuses_missing_frame_or_altered_gap(self):
        case, records = vector()
        self.refusal("missing_frame", case, records[:-2] + records[-1:])
        records[-2][1]["gap"] = accepted("frame_undeclared_gap", "invalid")["gap"]
        self.refusal("undeclared_frame_gap", case, records, path="$/gap")
        case, records = vector()
        records[-2][1]["gap"] = {**records[-2][1]["gap"], "reason": "unwitnessed"}
        self.refusal("frame_gap_witness_mismatch", case, records)
        case, records = vector()
        records[-2][1]["prev_row_sha256"] = accepted(
            "frame_wrong_predecessor", "invalid"
        )["prev_row_sha256"]
        self.refusal("frame_chain_mismatch", case, records, path="$/prev_row_sha256")

    def test_refuses_queue_overflow_and_encoded_limits(self):
        case, records = vector()
        framed = packets(case, records)
        size = sum(map(len, framed))
        for field, limit, code in (
            ("queue_bytes", size - 1, "queue_overflow"),
            ("queue_messages", len(framed) - 1, "queue_overflow"),
            ("packet_bytes", max(map(len, framed)) - 1, "packet_size_limit"),
        ):
            with self.subTest(field=field):
                altered = deepcopy(case)
                altered["limits"][field] = limit
                self.refusal(code, altered, records, rc=6)
        case["limits"]["stream_bytes"] = case["limits"]["queue_bytes"] = size - 1
        self.refusal("stream_size_limit", case, records, rc=6)

    def test_refuses_torn_surplus_swapped_or_unstopped_guest_data(self):
        case, records = vector()
        framed = packets(case, records)
        stream = b"".join(framed)
        self.refusal("torn_guest_packet", case, stream[:-1])
        self.refusal("surplus_guest_data", case, stream + b"x")
        self.refusal("guest_predecessor_mismatch", case,
                     b"".join(framed[:2] + framed[2:4][::-1] + framed[-1:]))
        self.refusal("missing_guest_stop", case, records[:-1])
        other_case, other_records = vector("desktop_program")
        self.refusal("guest_predecessor_mismatch", case, b"".join(packets(other_case, other_records)))

    def test_refuses_framed_map_or_frame_payload_substitution(self):
        case, records = vector()
        records[1] = ("map", {}, b"other map")
        self.refusal("fixture_map_mismatch", case, records)
        case, records = vector()
        records[-2] = ("frame", records[-2][1], PIXELS[0])
        self.refusal("frame_payload_mismatch", case, records)
        case, records = vector()
        framed = packets(case, records)
        framed[2] = framed[2][:-1] + b"\xff"
        self.refusal("guest_payload_digest_mismatch", case, b"".join(framed))
