# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen a recorded RF-A action journal and its fixture observations."""

import socket
from contextlib import ExitStack, contextmanager
from errno import EADDRINUSE
from functools import lru_cache
from hashlib import sha256
from os import register_at_fork
from pathlib import Path
from threading import Lock

from ..capsule import validate_fence, validate_record
from ..capsule.validate import BINDING
from ..kernel import MAX_JSON_BYTES, KernelError, canonical_s, decode_json, load_json, validate_strict
from ..kernel.profiles import is_sha256
from ..playbox import replay_fixture as replay_playbox
from ..playbox.framing import read_packet
from ..playbox.replay import LIVE_GATES
from .bridge import reopen_vision, verify_route
from .determinism import AUSENTE, classify, masked_rgb_digest

CASE = "re.actuation_fixture/v1"
INPUT = "re.actuation_input/v1"
READBACK = "re.actuation_readback/v1"
RECEIPT = "re.actuation_fixture_receipt/v1"
POLICY_SELECTION = "re.actuation_policy_selection/v1"
MAX_SAMPLES = 16
MAX_MASKS = 16

_actor_lock = Lock()
_actor_sockets = set()


def _close_inherited_actor_sockets():
    try:
        for claim in _actor_sockets:
            claim.close()
        _actor_sockets.clear()
    finally:
        _actor_lock.release()


# A forked reader must not extend the lifetime of its parent's actor claim.
register_at_fork(
    before=_actor_lock.acquire,
    after_in_parent=_actor_lock.release,
    after_in_child=_close_inherited_actor_sockets,
)


@contextmanager
def _actor(surface):
    # Linux abstract AF_UNIX binds are exclusive within a network namespace.
    # Binding uses only the playbox ID and leaves no filesystem state to recover.
    address = b"\0rea.actuation.actor.v1." + sha256(surface.encode("utf-8")).hexdigest().encode("ascii")
    with _actor_lock, ExitStack() as pending:
        try:
            claim = pending.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM))
            claim.bind(address)
        except OSError as error:
            if error.errno == EADDRINUSE:
                raise KernelError("second_actor", "$/actor", rc=5) from error
            raise KernelError("actor_lock_unavailable", "$/actor", rc=3) from error
        _actor_sockets.add(claim)
        pending.pop_all()
    try:
        yield
    finally:
        with _actor_lock:
            _actor_sockets.discard(claim)
            claim.close()


@lru_cache(maxsize=5)
def _schema(name):
    path = Path(__file__).with_name("schemas") / (name.replace("/", "_") + ".schema.json")
    return load_json(path, profile="S")


def _digest(value):
    return sha256(canonical_s(value)).hexdigest()


def _record(raw, schema):
    row = decode_json(raw, profile="S")
    validate_strict(row, _schema(schema))
    if canonical_s(row) != raw:
        raise KernelError("noncanonical_actuation_record")
    return row


def _validate_case(case):
    validate_strict(case, _schema(CASE))
    journal = case["journal"]
    for value in (case["playbox_case_sha256"], journal["sha256"], journal["head_sha256"]):
        if not is_sha256(value):
            raise KernelError("invalid_actuation_digest", "$/journal")
    if not case["run_nonce"].strip() or journal["count"] < 1:
        raise KernelError("invalid_journal_witness", "$/journal")
    if len(case["samples"]) > MAX_SAMPLES or len(case["masks"]) > MAX_MASKS:
        raise KernelError("actuation_case_limit", rc=6)
    policy = case["distribution"]
    if policy is not None and (not policy["metric_key"].strip() or policy["max_quantile_delta"] < 0):
        raise KernelError("invalid_distribution_policy", "$/distribution")
    ids = set()
    cohorts = set()
    for sample in case["samples"]:
        if not sample["id"].strip() or sample["id"] in ids:
            raise KernelError("invalid_sample_id", "$/samples")
        if not all(is_sha256(sample[key]) for key in ("guest_sha256", "readback_sha256")):
            raise KernelError("invalid_sample_digest", "$/samples")
        ids.add(sample["id"])
        cohorts.add(sample["cohort"])
    if cohorts != {"reference", "replay"}:
        raise KernelError("missing_replay_cohort", "$/samples", rc=3)
    return ids


def _reopen_policy_selection(case, playbox, selection_bytes, selection_sha256):
    if selection_bytes is None or selection_sha256 is None:
        raise KernelError("determinism_policy_selection_absent", "$/selection", rc=3)
    if not is_sha256(selection_sha256):
        raise KernelError("invalid_determinism_policy_selection_pin", "$/selection_sha256")
    if type(selection_bytes) is not bytes:
        raise KernelError("invalid_determinism_policy_selection", "$/selection")
    if len(selection_bytes) > MAX_JSON_BYTES:
        raise KernelError("determinism_policy_selection_size_limit", "$/selection", rc=6)
    if sha256(selection_bytes).hexdigest() != selection_sha256:
        raise KernelError("determinism_policy_selection_pin_mismatch", "$/selection_sha256", rc=4)
    selected = _record(selection_bytes, POLICY_SELECTION)
    offered = {
        "schema": POLICY_SELECTION,
        "target_kind": playbox.get("target_kind"),
        "target_sha256": playbox.get("target_sha256"),
        **{field: case[field] for field in
           ("origin", "playbox_case_sha256", "run_nonce", "journal", "masks", "distribution")},
        "samples": [{"id": row["id"], "cohort": row["cohort"]} for row in case["samples"]],
    }
    if selected != offered:
        code = "determinism_policy_selection_mismatch"
        selected_distribution = selected["distribution"]
        offered_distribution = offered["distribution"]
        if selected_distribution is not None and offered_distribution is not None:
            for field in ("metric_key", "max_quantile_delta"):
                if selected_distribution[field] != offered_distribution[field]:
                    raise KernelError(code, f"$/selection/distribution/{field}", rc=4)
        for index, (selected_sample, offered_sample) in enumerate(zip(selected["samples"], offered["samples"])):
            if selected_sample["id"] == offered_sample["id"] and selected_sample["cohort"] != offered_sample["cohort"]:
                raise KernelError(code, f"$/selection/samples/{index}/cohort", rc=4)
        raise KernelError(code, "$/selection", rc=4)


def _journal(raw, case, checkpoint_tick):
    """Reopen the exact canonical suffix after the independently checked checkpoint."""
    witness = case["journal"]
    if type(raw) is not bytes:
        raise KernelError("invalid_journal", "$/journal")
    if len(raw) > MAX_JSON_BYTES:
        raise KernelError("journal_size_limit", "$/journal", rc=6)
    if not raw.endswith(b"\n") or raw.count(b"\n") != witness["count"]:
        raise KernelError("journal_gap", "$/journal")
    seed = _digest({key: case[key] for key in ("playbox_case_sha256", "run_nonce")})
    rows = []
    previous, tick = seed, checkpoint_tick
    for index, line in enumerate(raw.splitlines(keepends=True)):
        row = _record(line, INPUT)
        if row["step"] != index:
            raise KernelError("journal_gap", "$/journal/step")
        if row["prev_sha256"] != previous:
            raise KernelError("journal_predecessor_mismatch", "$/journal/prev_sha256")
        if row["tick"] <= checkpoint_tick or row["tick"] < tick:
            raise KernelError("journal_tick_order", "$/journal/tick")
        if not row["action"]["op"].strip() or not row["action"]["target"].strip():
            raise KernelError("invalid_actuation_action", "$/journal/action")
        previous, tick = sha256(line).hexdigest(), row["tick"]
        rows.append(row)
    if tick != witness["last_tick"]:
        raise KernelError("journal_terminal_tick_mismatch", "$/journal/last_tick")
    if previous != witness["head_sha256"] or sha256(raw).hexdigest() != witness["sha256"]:
        raise KernelError("journal_witness_mismatch", "$/journal", rc=4)
    return seed, rows


def _frames(guest, a1, packet_limit, masks):
    """Index occurrences from the already reopened A1 packet chain."""
    timeline, exact, masked, frames = [], [], [], {}
    offset, predecessor = 0, a1["case_sha256"]
    while offset < len(guest):
        kind, frame, payload, pixels, predecessor, offset = read_packet(
            guest, offset, predecessor, packet_limit
        )
        if kind != "frame":
            continue
        timeline.append({
            field: frame[field] for field in ("seq", "tick", "width", "height", "gap")
        })
        exact.append(pixels)
        if masks:
            masked.append(masked_rgb_digest(frame, payload, masks))
        frames[frame["seq"]] = frame
    return frames, timeline, exact, masked


def _observations(readback, playbox, a1, journal_rows, frames, seed):
    """Reopen the post-action state and C2 record for each witnessed occurrence."""
    actor = playbox["actor"]
    validate_fence(readback["session"], actor, operation="inject")
    desktop = a1["target_kind"] == "desktop_program"
    if desktop and readback["released_all"] is not True:
        raise KernelError("release_all_missing", "$/released_all", rc=5)
    if len(readback["steps"]) != len(journal_rows):
        raise KernelError("missing_post_state", "$/steps")

    steps, timeline = [], []
    previous = seed
    previous_seq = a1["frames"]["first_seq"] - 1
    for row, observed in zip(journal_rows, readback["steps"]):
        if row["step"] != observed["step"] or not observed["state"]:
            raise KernelError("missing_post_state", "$/steps")
        verify_route(row["action"], observed)
        seq = observed["frame_seq"]
        if seq not in frames or seq <= previous_seq:
            raise KernelError("missing_action_frame", "$/steps/frame_seq")
        frame = frames[seq]
        tick = frame["tick"]
        if tick is None and a1["target_kind"] == "small_game":
            raise KernelError("missing_game_frame_tick", "$/frames/tick")
        if tick is not None and tick < row["tick"]:
            raise KernelError("frame_before_action", "$/frames/tick", rc=5)
        transition = {
            "step": row["step"], "tick": row["tick"], "frame_seq": seq,
            "path": observed["path"], "outcome": observed["outcome"],
        }
        timeline.append(transition)
        state_sha256 = _digest(observed["state"])
        previous = _digest({
            **transition, "action": row["action"], "prev_sha256": previous,
            "state_sha256": state_sha256, "session": readback["session"],
            "target_sha256": a1["target_sha256"],
        })
        steps.append({
            **transition, "frame_sha256": frame["frame_sha256"],
            "post_state_sha256": state_sha256, "trace_sha256": previous,
            "vision": reopen_vision(observed["vision_json"], frame),
        })
        previous_seq = seq
    return steps, timeline


def _sample(case, playbox, a1, witness, recording, journal_rows, seed):
    guest, readback_raw = recording
    if sha256(guest).hexdigest() != witness["guest_sha256"]:
        raise KernelError("guest_witness_mismatch", "$/samples", rc=4)
    readback = _record(readback_raw, READBACK)
    if readback["id"] != witness["id"] or readback["journal_sha256"] != case["journal"]["sha256"]:
        raise KernelError("readback_binding_mismatch", "$/samples", rc=4)
    if sha256(readback_raw).hexdigest() != witness["readback_sha256"]:
        raise KernelError("readback_witness_mismatch", "$/samples", rc=4)
    frames, frame_timeline, exact, masked = _frames(
        guest, a1, playbox["limits"]["packet_bytes"], case["masks"]
    )
    steps, action_timeline = _observations(readback, playbox, a1, journal_rows, frames, seed)
    metric = None
    if case["distribution"] is not None:
        metric = readback["steps"][-1]["state"].get(case["distribution"]["metric_key"])
        if type(metric) is not int:
            raise KernelError("determinism_metric_absent", "$/steps/state", rc=3)
    timeline = _digest({
        "actions": action_timeline, "frames": frame_timeline, "released_all": readback["released_all"],
    })
    comparison = {"trace_sha256": steps[-1]["trace_sha256"], "timeline_sha256": timeline}
    return {
        **witness, **comparison, "playbox": a1, "post_states": steps,
        "released_all": readback["released_all"], "metric": metric,
        "exact_sha256": _digest({**comparison, "frames": exact}),
        "masked_sha256": _digest({**comparison, "frames": masked}) if masked else None,
    }


def replay_fixture(case, playbox_case, journal_bytes, recordings, *, selection_bytes=None, selection_sha256=None):
    """Return a fixture receipt after reopening all preregistered recordings.

    The caller supplies the independent case witness and A1 case separately
    from the input journal and the mapping of sample IDs to (guest, readback)
    bytes. Qualification also requires the canonical pre-outcome selection and
    its independently retained SHA-256 pin.
    """
    case = _record(canonical_s(case), CASE)
    ids = _validate_case(case)
    playbox_raw = canonical_s(playbox_case)
    if sha256(playbox_raw).hexdigest() != case["playbox_case_sha256"]:
        raise KernelError("playbox_case_mismatch", "$/playbox_case_sha256", rc=4)
    playbox = decode_json(playbox_raw, profile="S")
    actor = playbox.get("actor") if type(playbox) is dict else None
    validate_record(actor)
    if actor["schema"] != BINDING or actor["role"] != "actor":
        raise KernelError("actor_required", "$/actor")
    if selection_bytes is not None or selection_sha256 is not None:
        _reopen_policy_selection(case, playbox, selection_bytes, selection_sha256)
    if type(recordings) is not dict:
        raise KernelError("invalid_recordings", "$/samples")
    recordings = recordings.copy()
    if set(recordings) != ids:
        raise KernelError("sample_set_mismatch", "$/samples")
    for recording in recordings.values():
        if (
            type(recording) is not tuple or len(recording) != 2
            or any(type(raw) is not bytes for raw in recording)
        ):
            raise KernelError("invalid_recording", "$/samples")
    with _actor(actor["playbox_id"]):
        # The accepted A1 replay validates the case shape, restore and fixture
        # window before A2 reads any checkpoint or consumes any journal row.
        first = case["samples"][0]
        first_a1 = replay_playbox(playbox, recordings[first["id"]][0])
        seed, journal_rows = _journal(journal_bytes, case, first_a1["checkpoint_tick"])
        samples = []
        for index, witness in enumerate(case["samples"]):
            recording = recordings[witness["id"]]
            a1 = first_a1 if index == 0 else replay_playbox(playbox, recording[0])
            samples.append(_sample(case, playbox, a1, witness, recording, journal_rows, seed))

    comparison = classify(samples, case["masks"], case["distribution"])
    coverage = {
        "input_programs": {"reopened": 1, "planned": 1, "unknown_scope": "other programs"},
        "post_states": {
            "reopened": sum(len(sample["post_states"]) for sample in samples),
            "expected": len(journal_rows) * len(samples),
            "unknown_scope": "states outside the offered journal",
        },
        "screen": {
            "nodes_visited": None, "nodes_discovered": None,
            "edges_visited": None, "edges_discovered": None, "reason": "fixture frontier AUSENTE",
        },
        "rules": {"exercised": None, "declared": None, "reason": "fixture rule inventory AUSENTE"},
        "code": {"observed": None, "discovered": None, "reason": "trace qualification AUSENTE"},
        "presentation_timestamps": None,
        "live": None,
        "aa_floor": None,
        "physical_retirement": None,
    }
    result = {
        "schema": RECEIPT, "status": "OK", "rc": 0, "origin": "fixture", "promotion": False,
        "target_kind": first_a1["target_kind"], "target_sha256": first_a1["target_sha256"],
        "case_sha256": _digest(case), "run_nonce": case["run_nonce"],
        "capsule_backend": playbox["placement"]["backend"],
        "rewind_backend": playbox["checkpoints"][-1]["backend"],
        "journal": {**case["journal"], "seed_sha256": seed, "eligible_actions": len(journal_rows)},
        "samples": samples, "determinism": comparison, "coverage": coverage,
        "mcap": first_a1["mcap"],
        "live": {
            "status": "INCOMPLETE", "rc": 3, "route": "LIVE_EXECUTION_PARKED",
            "gates": {gate: AUSENTE for gate in LIVE_GATES},
            "firecracker_n1_product": "HOLD",
        },
    }
    if selection_sha256 is not None:
        result["qualification"] = {"policy_selection_sha256": selection_sha256}
    validate_strict(result, _schema(RECEIPT))
    return result


def verify_retained_receipt(
    receipt_bytes, receipt_sha256, case, playbox_case, journal_bytes, recordings, *,
    selection_bytes=None, selection_sha256=None,
):
    """Verify an independently pinned receipt against the original fixture inputs.

    The caller supplies the SHA-256 pin from independent custody of the exact
    receipt bytes. A qualified receipt also requires the original selection
    and its separate pin. Return the recomputed receipt after full byte equality.
    """
    if not is_sha256(receipt_sha256):
        raise KernelError("invalid_retained_receipt_pin", "$/receipt_sha256")
    if type(receipt_bytes) is not bytes:
        raise KernelError("invalid_retained_receipt", "$/receipt")
    if len(receipt_bytes) > MAX_JSON_BYTES:
        raise KernelError("retained_receipt_size_limit", "$/receipt", rc=6)
    if sha256(receipt_bytes).hexdigest() != receipt_sha256:
        raise KernelError("retained_receipt_pin_mismatch", "$/receipt_sha256", rc=4)
    retained = _record(receipt_bytes, RECEIPT)
    if "qualification" in retained and (selection_bytes is None or selection_sha256 is None):
        raise KernelError("determinism_policy_selection_absent", "$/selection", rc=3)
    reopened = replay_fixture(
        case, playbox_case, journal_bytes, recordings,
        selection_bytes=selection_bytes, selection_sha256=selection_sha256,
    )
    if "qualification" not in retained:
        # Keep the original byte contract when checking a historical receipt.
        reopened.pop("qualification", None)
    if canonical_s(reopened) != receipt_bytes:
        raise KernelError("retained_receipt_replay_mismatch", "$/receipt", rc=4)
    return reopened
