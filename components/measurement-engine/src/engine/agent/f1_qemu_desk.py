"""Offline F1 cell registration and independent fixture reduction."""

from dataclasses import dataclass
from fractions import Fraction

from engine.custody.archive import _digest, _integer, _json
from engine.observation.stages import Tick, _opaque, duration


@dataclass(frozen=True)
class Cell:
    id: str
    unit: str
    oracle: str
    installed_status: str
    installed_attendance: str


CELLS = (
    Cell("admission", "reset host window", "scheduled_offer_to_usable", "STANDBY", "L"),
    Cell("effect", "reset desk window", "fresh_frame_and_saved_note", "HOLD", "L"),
    Cell("sdk", "reset transport session", "bounded_correlated_reply", "HOLD", "L"),
    Cell("retirement", "original grant in reset lifecycle block", "reap_and_refund", "HOLD", "L"),
    Cell("g02_t20", "installed desk/control cycle", "take_release_resume", "HOLD", "H"),
    Cell("soak", "independent soak block", "scheduled_work_and_post_drain_slope", "HOLD", "L"),
)
FACES = ("cli", "mcp")
EFFECT_STAGES = ("ipc", "focus", "authorized", "delivery", "save", "frame", "readback")
INSTALLED_STATUS = (("ATA-A2", "STANDBY"), ("C01", "HOLD"), ("G02/T20", "HOLD"))
LEAK_SENSITIVITY_BYTES = 524_288
WARMUP_CYCLES = 24
MEASURED_CYCLES = 20


class FixtureError(ValueError):
    """Invalid or unbound evidence for an offline F1 fixture."""


def require(condition, reason):
    if not condition:
        raise FixtureError(reason)


def elapsed(clock, start, end):
    return duration(Tick(clock, start), Tick(clock, end)).ns


def tick_chain(ticks, reason):
    require(all(_integer(tick) for tick in ticks) and
            all(left <= right for left, right in zip(ticks, ticks[1:])), reason)


def reopen_bytes(witness):
    require(type(witness.get("bytes_hex")) is str and type(witness.get("sha256")) is str,
            "byte_witness_missing")
    try:
        data = bytes.fromhex(witness["bytes_hex"])
    except ValueError as exc:
        raise FixtureError("invalid_witness_bytes") from exc
    require(_digest(data) == witness["sha256"], "evidence_digest_mismatch")
    return data


def fixture_digest(value):
    return _digest(_json(value))


def bound_observation(row, binding, issuer):
    require(row["binding"] == binding and row["issuer"] == issuer,
            "foreign_observation")


def _effect_row(evidence, name, binding, issuer, fields, reason):
    row = evidence.get(name)
    require(type(row) is dict and all(field in row for field in ("binding", "issuer", *fields)),
            reason)
    bound_observation(row, binding, issuer)
    return row


def verify_effect(spec, binding, stages, evidence):
    """Return focus-to-delivery and delivery-to-readback on verified effects."""
    tick_chain((stages["guest_ready"], *(stages.get(name) for name in EFFECT_STAGES)),
               "effect_clock_order")
    require(type(evidence) is dict, "effect_evidence_missing")
    ipc = _effect_row(evidence, "ipc", binding, "ipc_peer", ("nonce", "echo", "observed_ns"),
                      "ipc_roundtrip_unproven")
    require(type(spec.get("ipc_nonce")) is str and spec["ipc_nonce"] and
            ipc["nonce"] == spec["ipc_nonce"] == ipc["echo"] and
            ipc["observed_ns"] == stages["ipc"], "ipc_roundtrip_unproven")
    input_row = _effect_row(evidence, "input", binding, "input_receiver",
                            ("focus_verified", "region", "focus_probe", "owner", "save_keys",
                             "proposal", "delivery_id", "focus_ns", "authorized_ns",
                             "delivered_ns", "save_ns"), "input_delivery_unproven")
    require(input_row["focus_verified"] is True and input_row["region"] == "document" and
            input_row["focus_probe"] == "FOCUS" and input_row["owner"] == "agent" and
            input_row["save_keys"] == ["ctrl", "s"] and
            type(spec.get("action_id")) is str and spec["action_id"] and
            input_row["proposal"] == spec["action_id"] == input_row["delivery_id"] and
            [input_row[name] for name in ("focus_ns", "authorized_ns", "delivered_ns", "save_ns")]
            == [stages[name] for name in ("focus", "authorized", "delivery", "save")],
            "input_delivery_unproven")

    marker = spec["marker"]
    require(type(marker) is str and bool(marker), "invalid_marker")
    frame = _effect_row(evidence, "frame", binding, "frame_reader",
                        ("occurrence", "request_id", "observed_ns", "format", "width", "height",
                         "document", "document_sha256", "filename"), "frame_evidence_missing")
    require(type(frame["filename"]) is str, "frame_evidence_missing")
    require(_integer(frame["occurrence"], 1) and _integer(spec["after_occurrence"]) and
            frame["occurrence"] > spec["after_occurrence"] and
            type(spec.get("frame_request_id")) is str and spec["frame_request_id"] and
            frame["request_id"] == spec["frame_request_id"] and
            frame["observed_ns"] == stages["frame"] > stages["save"], "stale_frame")
    pixels = reopen_bytes(frame)
    require(frame["format"] == "RGB24" and _integer(frame["width"], 1) and
            _integer(frame["height"], 1) and len(pixels) == frame["width"] * frame["height"] * 3,
            "invalid_rgb24")
    require(frame["document"] == marker and frame["document_sha256"] == frame["sha256"],
            "filename_only_marker" if marker in frame["filename"] else "document_marker_missing")
    require(frame["filename"] == "note.txt", "frame_evidence_missing")
    note = _effect_row(evidence, "note", binding, "file_reader",
                       ("name", "action_id", "observed_ns"), "note_readback_unproven")
    require(note["name"] == "note.txt" and note["action_id"] == spec["action_id"] and
            note["observed_ns"] == stages["readback"],
            "note_readback_unproven")
    require(reopen_bytes(note) == marker.encode("utf-8"), "saved_bytes_mismatch")
    return (elapsed(spec["clock"], stages["focus"], stages["delivery"]),
            elapsed(spec["clock"], stages["delivery"], stages["readback"]))


@dataclass(frozen=True)
class OfferResult:
    assignment_id: str
    request_id: str
    face: str
    clock: str
    stratum: str
    scheduled_ns: int
    deadline_ns: int
    disposition: str
    reason: str | None
    births: int
    debits: int
    effect_credit: int = 0
    offer_to_usable_ns: int | None = None
    offer_lag_ns: int | None = None
    dispatch_to_usable_ns: int | None = None
    focus_to_delivery_ns: int | None = None
    delivery_to_readback_ns: int | None = None
    retired: bool = False
    refunded_bytes: int = 0
    held_bytes: int = 0
    stop_ns: int | None = None
    stop_to_retirement_ns: int | None = None
    retirement_reason: str | None = None
    time_to_refusal_ns: int | None = None


def summarize_offers(results, *, assigned, window_start_ns, window_end_ns):
    """Reconcile a frozen offered roster against one face, clock and stratum.

    The roster maps each assignment ID to its scheduled tick and deadline.
    The fixed window includes the full follow-up of its final assignment.
    """
    tick_chain((window_start_ns, window_end_ns), "invalid_offer_window")
    require(window_end_ns > window_start_ns and bool(assigned), "invalid_offer_window")
    by_id = {row.assignment_id: row for row in results}
    require(by_id.keys() == assigned.keys() and len(by_id) == len(results),
            "assignment_coverage_mismatch")
    require(len({(row.face, row.clock, row.stratum) for row in results}) == 1 and
            len({row.request_id for row in results}) == len(results), "mixed_or_duplicate_offers")
    for row in results:
        registered = tuple(assigned[row.assignment_id])
        tick_chain(registered, "assignment_window_mismatch")
        tick_chain((row.scheduled_ns, row.deadline_ns), "assignment_window_mismatch")
        require(registered == (row.scheduled_ns, row.deadline_ns) and
                window_start_ns <= row.scheduled_ns < row.deadline_ns <= window_end_ns,
                "assignment_window_mismatch")
    horizons = {row.deadline_ns - row.scheduled_ns for row in results}
    require(len(horizons) == 1, "mixed_offer_horizons")
    horizon, = horizons
    for row in results:
        if row.disposition in ("verified", "late_verified"):
            latency = row.offer_to_usable_ns
            require(_integer(latency) and
                    (latency <= horizon) == (row.disposition == "verified"),
                    "offer_latency_outside_horizon")
        else:
            require(row.disposition in ("refused", "timeout", "missed_dispatch", "owner_stop",
                                        "incorrect_effect", "unresolved") and
                    row.offer_to_usable_ns is None, "invalid_offer_disposition")
    timely = sorted((row.offer_to_usable_ns, row.assignment_id.encode("utf-8"))
                    for row in results if row.disposition == "verified")
    n = len(assigned)
    rank = (95 * n + 99) // 100
    return {
        "assigned": n,
        "verified": len(timely),
        "opens_per_assigned": Fraction(len(timely), n),
        "verified_opens_per_second": Fraction(len(timely) * 10**9, window_end_ns - window_start_ns),
        "assigned_p95_ns": timely[rank - 1][0] if len(timely) >= rank else None,
        "assigned_p95_reason": None if len(timely) >= rank else "unseen_assigned_rank",
        "late_verified": sum(row.disposition == "late_verified" for row in results),
    }


def verify_control(spec, binding, control, *, usable_ns, baseline_occurrence, stop_ns):
    take, denied, held, release, resumed = (control[key] for key in
                                            ("take", "role_denial", "held", "release", "resumed"))
    for row in (take, release):
        bound_observation(row, binding, "authority_observer")
    take_ns, release_ns = take["settled_ns"], release["settled_ns"]
    tick_chain((usable_ns, take["gesture_ns"], take_ns, denied["ns"], held["ns"],
                release["gesture_ns"], release_ns, resumed["pre_frame_ns"], resumed["input_ns"],
                resumed["frame_ns"], resumed["readback_ns"], stop_ns),
               "control_order")
    require(type(spec.get("ui_sender")) is str and spec["ui_sender"], "control_transition_unproven")
    for row, operation, owner in ((take, "Take control", "human"),
                                  (release, "Release control", "agent")):
        require(row["gesture"] == operation and row["owner"] == owner and
                row["ui_sender"] == spec["ui_sender"] and
                row["request_id"] == row["begin_request"] == row["finish_request"] and
                row["begin_op"] == "BeginRoleSwitch" and row["finish_op"] == "FinishRoleSwitch" and
                row["gesture_schema"] == "metaviewer.role_switch/v0.3" and
                row["result_schema"] == "metaviewer.role_switch_result/v0.3" and
                row["fenced"] is True and row["success"] is True, "control_transition_unproven")
    request_ids = [spec["request_id"], spec["action_id"], spec["frame_request_id"],
                   *(row["request_id"] for row in (take, denied, held, release, resumed))]
    require(all(type(value) is str and value for value in request_ids) and
            len(set(request_ids)) == len(request_ids), "reused_control_request")
    bound_observation(denied, binding, "authority_observer")
    require(denied["actor"] == "agent" and denied["code"] == "policy_denied", "agent_role_not_denied")
    bound_observation(held, binding, "file_and_frame_reader")
    old_note = spec["marker"].encode("utf-8")
    forbidden = spec["forbidden_marker"]
    require(type(forbidden) is str and forbidden and forbidden not in (spec["marker"], "note.txt") and
            forbidden == held["forbidden_marker"],
            "invalid_forbidden_marker")
    for observed, baseline in ((held["filename"], "note.txt"), (held["document"], spec["marker"])):
        require(type(observed) is str, "human_held_input_effect")
        require(observed == baseline or not any(
            observed.count(forbidden[:end]) > baseline.count(forbidden[:end])
            for end in range(1, min(len(forbidden), len(observed)) + 1)
        ), "forbidden_marker_prefix")
    require(held["code"] == "CONTROL_REVOKED" and reopen_bytes(held) == old_note and
            held["filename"] == "note.txt" and held["document"] == spec["marker"],
            "human_held_input_effect")
    bound_observation(resumed, binding, "file_and_frame_reader")
    held_frame, pre_frame, post_frame = (held["occurrence"], resumed["pre_occurrence"],
                                        resumed["occurrence"])
    require(all(_integer(value, 1) for value in (held_frame, pre_frame, post_frame)) and
            baseline_occurrence < held_frame < pre_frame < post_frame and take_ns < held["ns"] and
            release_ns < resumed["pre_frame_ns"] and resumed["input_ns"] < resumed["frame_ns"],
            "stale_resumed_frame")
    restored = spec["restored_marker"]
    require(type(restored) is str and restored and
            restored not in (spec["marker"], held["forbidden_marker"]) and
            resumed["filename"] == "note.txt" and resumed["document"] == restored and
            reopen_bytes(resumed) == restored.encode("utf-8"), "resumed_save_unproven")
    return {"verified": True, "take_to_human_ns": take_ns - take["gesture_ns"],
            "release_to_agent_ns": release_ns - release["gesture_ns"],
            "release_to_verified_input_ns": resumed["readback_ns"] - release_ns,
            "held_effect_credit": 0, "resumed_effect_credit": 1}


def _slope(values):
    n = len(values)
    sum_x = sum(range(n))
    sum_xx = sum(index * index for index in range(n))
    sum_xy = sum(index * value for index, value in enumerate(values))
    return Fraction(n * sum_xy - sum_x * sum(values), n * sum_xx - sum_x * sum_x)


def verify_soak(spec, samples, offers, *, timeout_ticks):
    """Check coverage before deriving a slope from the post-warm-up census."""
    require(_integer(spec.get("drain_ns"), 1) and _integer(spec.get("sample_slack_ns")),
            "invalid_soak_window")
    require(_opaque(spec.get("census_issuer")) and samples.keys() == {"baseline", "cycles"} and
            samples["baseline"]["issuer"] == spec["census_issuer"], "invalid_soak_census")
    rows = samples["cycles"]
    require(len(rows) == WARMUP_CYCLES + MEASURED_CYCLES and
            [row["cycle"] for row in rows] == list(range(len(rows))), "incomplete_cycle_census")
    require([row.assignment_id for row in offers] == [row["assignment_id"] for row in rows],
            "soak_assignment_mismatch")
    baseline = samples["baseline"]["holders"]
    require(type(baseline) is list and all(type(item) is str and item.strip() for item in baseline) and
            len(set(baseline)) == len(baseline), "invalid_soak_census")
    previous_drain = spec["window_start_ns"]
    retirement_verified = True
    for row, offer, timeout_ns in zip(rows, offers, timeout_ticks, strict=True):
        tick_chain((previous_drain, offer.scheduled_ns, row["stop_ns"],
                    row["drain_ns"], row["sample_ns"]), "soak_clock_order")
        require(row["issuer"] == spec["census_issuer"] and row["clock"] == offer.clock and
                row["complete"] is True and
                row["drain_ns"] - row["stop_ns"] == spec["drain_ns"] and
                row["sample_ns"] - row["drain_ns"] <= spec["sample_slack_ns"],
                "incomplete_cycle_census")
        holders = row["holders"]
        require(all(_integer(row[key]) for key in ("rss_anon", "tree_pss", "qemu_peak")) and
                type(holders) is list and all(type(item) is str and item.strip() for item in holders) and
                len(set(holders)) == len(holders),
                "incomplete_cycle_census")
        if offer.offer_lag_ns is not None:
            require(offer.scheduled_ns + offer.offer_lag_ns <= row["stop_ns"],
                    "soak_offer_after_stop")
        if offer.offer_to_usable_ns is not None:
            require(offer.scheduled_ns + offer.offer_to_usable_ns <= row["stop_ns"],
                    "soak_readback_after_stop")
        if offer.disposition == "timeout":
            tick_chain((offer.deadline_ns, timeout_ns, row["stop_ns"]), "soak_timeout_after_stop")
        if offer.time_to_refusal_ns is not None:
            require(offer.scheduled_ns + offer.time_to_refusal_ns <= row["stop_ns"],
                    "soak_refusal_after_stop")
        if offer.debits:
            retirement_verified &= (
                offer.retired and offer.held_bytes == 0 and offer.retirement_reason is None and
                row["stop_ns"] == offer.stop_ns and
                offer.stop_ns + offer.stop_to_retirement_ns <= row["drain_ns"]
            )
        else:
            retirement_verified &= offer.disposition in ("refused", "missed_dispatch")
        previous_drain = row["sample_ns"]
    measured = rows[WARMUP_CYCLES:]
    slopes = {name: _slope([row[name] for row in measured]) for name in ("rss_anon", "tree_pss")}
    survivors = sorted(set().union(*(set(row["holders"]) - set(baseline) for row in rows)))
    rate = summarize_offers(offers, assigned=spec["assigned"],
                            window_start_ns=spec["window_start_ns"], window_end_ns=spec["window_end_ns"])
    return {**rate, "rss_anon_bytes_per_cycle": slopes["rss_anon"],
            "tree_pss_bytes_per_cycle": slopes["tree_pss"], "unexpected_holders": survivors,
            "qemu_peak_bytes": max(row["qemu_peak"] for row in measured),
            "growth_detected": max(slopes.values()) >= LEAK_SENSITIVITY_BYTES,
            "census_verified": retirement_verified and not survivors}
