# SPDX-License-Identifier: AGPL-3.0-only
"""RF-A A1 fixture replay over accepted CKPT and MCAP contracts."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from ..capsule import validate_fence, validate_frame_link, validate_record, validate_restore
from ..capsule.validate import BINDING, CHECKPOINT, FENCE_FIELDS, FRAME_INDEX, HOSTILE_DECISION
from ..kernel import (
    MAX_JSON_BYTES, KernelError, canonical_s, decode_json, sha256_strict, validate_strict,
)
from ..kernel.profiles import is_sha256
from .framing import fixture_schema, read_packet

CASE_SCHEMA = "re.playbox_fixture/v1"
RECEIPT_SCHEMA = "re.playbox_fixture_receipt/v1"
AUSENTE = "AUSENTE — no inventar"
LIVE_GATES = (
    "Atalaya Unit 19 REA-CAPSULE (C4/C5)",
    "applicable Atalaya Unit 9 CKPT-RESTORE",
    "vp.capsule_profile/v1",
    "FC_BOOT_CONTRACT",
    "gb.decision/v1",
    "Tools grant_ref and MAIN checks",
    "admitted image",
    "qualified Q8 channel",
    "RF-V",
    "RF-Q",
)
MCAP_SEAL_SHA256 = "392955c09fb6ee077c024cbc64385a7709d44011996cff2b493c7e6ceaaa5776"
MCAP_CELLS = ("M-CAP-60FPS", "M-CAP-STOP", "M-CAP-RJOURNAL")


class LiveCaptureRefused(KernelError):
    """The fixture build has no owner-issued live admission or capture path."""

    status = "INCOMPLETE"
    missing_gates = LIVE_GATES
    firecracker_n1_product = "HOLD"

    def __init__(self):
        super().__init__("live_capture_parked", "$/live", rc=3)


def capture_live():
    """Refuse live capture before any side effects."""
    raise LiveCaptureRefused()


def _expect(record, schema, path):
    validate_record(record)
    if record["schema"] != schema:
        raise KernelError("unexpected_capsule_schema", path)


def _validate_placement(case):
    actor, placement = case["actor"], case["placement"]
    _expect(actor, BINDING, "$/actor")
    _expect(placement, HOSTILE_DECISION, "$/placement")
    if placement["target_sha256"] != case["target_sha256"]:
        raise KernelError("placement_target_mismatch", "$/target_sha256")
    if placement["outcome"] == "policy_denied":
        raise KernelError("placement_policy_denied", "$/placement/outcome", rc=5)
    if actor["role"] != "actor":
        raise KernelError("actor_required", "$/actor/role")
    for key in ("capsule_session", "boot_id", "grant_ref", "profile_digest"):
        if placement[key] != actor[key]:
            raise KernelError("placement_binding_mismatch", "$/placement/" + key)
    if placement["decision_id"] != actor["hostile_decision_id"]:
        raise KernelError("placement_binding_mismatch", "$/placement/decision_id")


def _validate_checkpoints(case):
    actor, placement = case["actor"], case["placement"]
    parent_id = None
    for checkpoint in case["checkpoints"]:
        _expect(checkpoint, CHECKPOINT, "$/checkpoints")
        if checkpoint["parent"] != parent_id:
            raise KernelError("checkpoint_parent_mismatch", "$/checkpoints/parent")
        if (checkpoint["playbox_id"] != actor["playbox_id"]
                or checkpoint["session"]["capsule_session"] != actor["capsule_session"]
                or checkpoint["session"]["generation"] >= actor["generation"]):
            raise KernelError("checkpoint_binding_mismatch", "$/checkpoints/session", rc=4)
        if checkpoint["backend"] not in ("journal", placement["backend"]):
            raise KernelError("checkpoint_placement_mismatch", "$/checkpoints/backend")
        parent_id = checkpoint["checkpoint_id"]


def _validate_window(case):
    actor, anchor = case["actor"], case["frame_anchor"]
    _expect(anchor, FRAME_INDEX, "$/frame_anchor")
    for key in ("capsule_session", "generation", "boot_id"):
        if anchor[key] != actor[key]:
            raise KernelError("frame_anchor_binding_mismatch", "$/frame_anchor/" + key)
    first, last = anchor["seq"] + 1, case["last_seq"]
    if last < first:
        raise KernelError("unchecked_frame_window", "$/last_seq")
    next_seq = first
    dropped = 0
    for gap in case["gaps"]:
        if not (next_seq <= gap["from_seq"] <= gap["to_seq"] < last and gap["reason"].strip()):
            raise KernelError("unchecked_frame_window", "$/gaps")
        dropped += gap["to_seq"] - gap["from_seq"] + 1
        # CKPT attaches each gap to its next delivered frame.
        next_seq = gap["to_seq"] + 2
    return last - first + 1, dropped


def _validate_case(case):
    validate_strict(case, fixture_schema(CASE_SCHEMA))
    context = case["context"]
    if (not is_sha256(context["image_sha256"])
            or context["authority_epoch"] < 0
            or not context["clock_id"].strip() or not context["observer_id"].strip()):
        raise KernelError("unchecked_placement_context", "$/context")
    for key in ("target_sha256", "map_sha256"):
        if not is_sha256(case[key]):
            raise KernelError("invalid_fixture_digest", "$/" + key)
    limits = case["limits"]
    if not (0 < limits["packet_bytes"] <= limits["stream_bytes"] <= MAX_JSON_BYTES
            and 0 < limits["queue_bytes"] <= limits["stream_bytes"]
            and 0 < limits["queue_messages"] <= limits["stream_bytes"]):
        raise KernelError("invalid_fixture_limits", "$/limits")
    _validate_placement(case)
    _validate_checkpoints(case)
    return _validate_window(case)


def _validate_stopped(case, record, payload):
    if payload or set(record) != {"context", "session"}:
        raise KernelError("invalid_guest_stop", "$/stop")
    if canonical_s(record["context"]) != canonical_s(case["context"]):
        raise KernelError("stopped_context_mismatch", "$/stop/context")
    validate_fence(record["session"], case["actor"], operation="stop")


def _mcap_bytes(path, expected, code):
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_JSON_BYTES + 1)
    except OSError as error:
        raise KernelError("file_read_error", str(path)) from error
    if len(raw) > MAX_JSON_BYTES or sha256(raw).hexdigest() != expected:
        raise KernelError(code, str(path), rc=4)
    return raw


def _mcap_contract_refs():
    directory = Path(__file__).resolve().parents[1] / "measure_pilot" / "sealed"
    raw = _mcap_bytes(directory / "receipt.json", MCAP_SEAL_SHA256, "mcap_seal_mismatch")
    receipt = decode_json(raw, profile="S")
    refs = {}
    for cell in MCAP_CELLS:
        digest = receipt["cells"][cell]["measure_contract_ref"]
        _mcap_bytes(directory / (cell + ".contract.json"), digest, "mcap_contract_mismatch")
        refs[cell] = digest
    return refs


def replay_fixture(case, stream):
    """Verify one independently specified fixture window and return its receipt."""
    return _replay_fixture(case, stream, expected_checkpoint_id=None)


def replay_fixture_for_branch(case, stream, *, expected_checkpoint_id=None):
    """Verify a fixture against the caller's pre-restore checkpoint selection."""
    _validate_branch_selection(expected_checkpoint_id)
    return _replay_fixture(case, stream, expected_checkpoint_id=expected_checkpoint_id)


def replay_fixture_chunks(case, chunks, *, expected_checkpoint_id=None):
    """Verify a selected fixture branch from a finite iterable of bytes chunks."""
    _validate_branch_selection(expected_checkpoint_id)
    return _replay_fixture(case, chunks, expected_checkpoint_id=expected_checkpoint_id, fragmented=True)


def _validate_branch_selection(expected_checkpoint_id):
    if expected_checkpoint_id is None:
        raise KernelError("missing_restore_branch_selection", "$/expected_checkpoint_id")
    if not is_sha256(expected_checkpoint_id):
        raise KernelError("invalid_restore_branch_selection", "$/expected_checkpoint_id")


def _collect_chunks(chunks, stream_limit, queue_limit):
    stream = bytearray()
    for chunk in chunks:
        if type(chunk) is not bytes:
            raise KernelError("invalid_fixture_chunk")
        offered = len(stream) + len(chunk)
        if offered > stream_limit:
            raise KernelError("stream_size_limit", rc=6)
        if offered > queue_limit:
            raise KernelError("queue_overflow", "$/queue", rc=6)
        stream.extend(chunk)
    return bytes(stream)


def _replay_fixture(case, stream, *, expected_checkpoint_id, fragmented=False):
    eligible, dropped = _validate_case(case)
    if fragmented:
        # An iterable can execute caller code. Replay the case validated before iteration.
        case = deepcopy(case)
    checkpoint = case["checkpoints"][-1]
    # CKPT hashes each record with its parent ID, so a verified leaf binds the lineage.
    if expected_checkpoint_id is not None and checkpoint["checkpoint_id"] != expected_checkpoint_id:
        raise KernelError("restore_branch_mismatch", "$/checkpoints", rc=4)

    limits = case["limits"]
    expected_frames = eligible - dropped
    expected_packets = expected_frames + 3  # restore, map and stop
    if fragmented:
        stream = _collect_chunks(stream, limits["stream_bytes"], limits["queue_bytes"])
    if type(stream) is not bytes:
        raise KernelError("invalid_fixture_stream")
    if len(stream) > limits["stream_bytes"]:
        raise KernelError("stream_size_limit", rc=6)
    if len(stream) > limits["queue_bytes"] or expected_packets > limits["queue_messages"]:
        raise KernelError("queue_overflow", "$/queue", rc=6)

    case_sha256 = sha256_strict(case).sha256
    previous_frame = case["frame_anchor"]
    previous_packet = case_sha256
    offset, packets, frames = 0, 0, 0
    gaps = []
    stopped = False
    restore = None
    while offset < len(stream):
        if packets == limits["queue_messages"]:
            raise KernelError("queue_overflow", "$/queue", rc=6)
        kind, record, payload, digest, previous_packet, offset = read_packet(
            stream, offset, previous_packet, limits["packet_bytes"]
        )
        packets += 1
        if packets == 1:
            if kind != "restore":
                raise KernelError("missing_restore")
            validate_restore(record, checkpoint, case["actor"])
            if digest != record["state_digest_observed"]:
                raise KernelError("restore_state_mismatch", "$/state_digest_observed", rc=4)
            restore = record
        elif packets == 2:
            if kind != "map" or record or digest != case["map_sha256"]:
                raise KernelError("fixture_map_mismatch")
        elif kind == "frame":
            validate_frame_link(record, previous_frame)
            if record["seq"] > case["last_seq"] or frames == expected_frames:
                raise KernelError("surplus_frame", "$/seq")
            if (record["pix_fmt"] != "rgb24"
                    or len(payload) != record["width"] * record["height"] * 3
                    or digest != record["frame_sha256"]):
                raise KernelError("frame_payload_mismatch", "$/frame_sha256")
            if record["gap"] is not None:
                gaps.append(record["gap"])
            previous_frame = record
            frames += 1
        elif kind == "stop":
            _validate_stopped(case, record, payload)
            if offset != len(stream):
                raise KernelError("surplus_guest_data", "$/stop")
            stopped = True
            break
        else:
            raise KernelError("unexpected_guest_packet")

    if not stopped:
        raise KernelError("missing_guest_stop")
    if frames != expected_frames or previous_frame["seq"] != case["last_seq"]:
        raise KernelError("missing_frame", "$/frames")
    if gaps != case["gaps"]:
        raise KernelError("frame_gap_witness_mismatch", "$/gaps")

    actor = case["actor"]
    return {
        "schema": RECEIPT_SCHEMA, "status": "OK", "rc": 0,
        "origin": "fixture", "promotion": False,
        "target_kind": case["target_kind"], "target_sha256": case["target_sha256"],
        "case_sha256": case_sha256, "terminal_packet_sha256": previous_packet,
        "placement_sha256": sha256_strict(case["placement"]).sha256,
        "playbox_id": actor["playbox_id"],
        "capsule_session": actor["capsule_session"], "epoch": actor["epoch"],
        "generation_before": restore["generation_before"],
        "generation": actor["generation"], "boot_id": actor["boot_id"],
        "context": dict(case["context"]),
        "checkpoint_id": checkpoint["checkpoint_id"], "checkpoint_tick": checkpoint["tick"],
        "state_digest_observed": restore["state_digest_observed"], "map_sha256": case["map_sha256"],
        "frames": {
            "first_seq": case["frame_anchor"]["seq"] + 1, "last_seq": case["last_seq"],
            "eligible": eligible, "accounted": frames + dropped,
            "payloads_reopened": frames, "declared_dropped": dropped, "gaps": gaps,
            "head_sha256": sha256_strict(previous_frame).sha256,
        },
        "queue": {
            "eligible_messages": expected_packets, "reopened_messages": packets,
            "offered_bytes": len(stream), "reopened_bytes": offset,
            "max_bytes": limits["queue_bytes"], "max_messages": limits["queue_messages"],
        },
        "mcap": {
            "seal_sha256": MCAP_SEAL_SHA256, "run_status": "queued",
            "contract_refs": _mcap_contract_refs(),
        },
        "coverage_limits": {
            "anchor_frame_payload": None, "determinism_class": None,
            "live_coverage": None, "physical_retirement": None,
            "live_timing": None, "aa_floor": None, "status": AUSENTE,
        },
    }
