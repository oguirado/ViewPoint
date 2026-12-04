"""Cell acceptance and mutation controls for deterministic F1 replay."""

from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from functools import partial
from inspect import getsource

import pytest

from engine.agent import f1_qemu_desk as desk
from engine.agent.f1_qemu_desk import FixtureError
from engine.upstream import f1_b5_adapters as adapter
from engine.upstream import test_f1_b5_adapters as adapter_tests
from engine.upstream.test_f1_b5_adapters import (
    below_floor, blob, digest, encode, qualified, rechain, refusal, replay_attempts, run, sdk_fixture,
)


def test_cell_registry_and_installed_status():
    assert [cell.id for cell in desk.CELLS] == [
        "admission", "effect", "sdk", "retirement", "g02_t20", "soak",
    ]
    assert desk.FACES == ("cli", "mcp")
    assert dict(desk.INSTALLED_STATUS) == {
        "ATA-A2": "STANDBY", "C01": "HOLD", "G02/T20": "HOLD",
    }


def stale_frame(fixture):
    fixture["effect"]["frame"]["occurrence"] = fixture["assignment"]["after_occurrence"]


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_effect_positive_and_exact_byte_control(face):
    fixture = qualified(face, "effect")
    result = run(fixture)
    assert (result.effect_credit, result.focus_to_delivery_ns, result.delivery_to_readback_ns) == (1, 2, 6)
    assert run(deepcopy(fixture)) == result


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant,reason", [
    ("stale", "stale_frame"), ("filename", "filename_only_marker"),
    ("bytes", "saved_bytes_mismatch"), ("digest", "evidence_digest_mismatch"),
    ("absent_note", "note_readback_unproven"), ("absent_note_bytes", "byte_witness_missing"),
    ("partial_stages", "effect_clock_order"), ("pre_ready_save", "effect_clock_order"),
    ("echo", "ipc_roundtrip_unproven"),
    ("focus", "input_delivery_unproven"), ("rgb24", "invalid_rgb24"),
    ("nonce", "ipc_roundtrip_unproven"), ("ipc_tick", "ipc_roundtrip_unproven"),
    ("frame_at_save", "stale_frame"), ("document_digest", "document_marker_missing"),
    ("note_name", "note_readback_unproven"), ("note_action", "note_readback_unproven"),
    ("note_tick", "note_readback_unproven"), ("empty_filename", "frame_evidence_missing"),
    ("empty_ids", "ipc_roundtrip_unproven"), ("empty_action", "input_delivery_unproven"),
    ("null_frame_request", "stale_frame"),
])
def test_effect_failures_preserve_retirement(face, variant, reason):
    fixture = qualified(face, "effect")
    if variant == "stale":
        stale_frame(fixture)
    elif variant == "filename":
        fixture["effect"]["frame"].update(document="", filename=fixture["assignment"]["marker"])
        del fixture["effect"]["note"]["bytes_hex"]
    elif variant == "bytes":
        fixture["effect"]["note"].update(blob(b"wrong marker despite a correct frame"))
    elif variant == "digest":
        fixture["effect"]["note"]["bytes_hex"] = b"changed after witness".hex()
    elif variant == "absent_note":
        fixture["effect"]["note"] = None
    elif variant == "absent_note_bytes":
        del fixture["effect"]["note"]["bytes_hex"]
    elif variant == "partial_stages":
        fixture["stages"]["save"] = None
        del fixture["stages"]["frame"], fixture["stages"]["readback"]
    elif variant == "pre_ready_save":
        fixture["stages"]["save"] = fixture["stages"]["guest_ready"] - 1
    elif variant == "echo":
        fixture["effect"]["ipc"]["echo"] = "foreign-nonce"
    elif variant == "focus":
        fixture["effect"]["input"]["focus_verified"] = False
    elif variant == "rgb24":
        fixture["effect"]["frame"].update(blob(b"wrong size"))
        fixture["effect"]["frame"]["document_sha256"] = fixture["effect"]["frame"]["sha256"]
    elif variant == "nonce":
        fixture["effect"]["ipc"]["nonce"] = "foreign-nonce"
    elif variant == "ipc_tick":
        fixture["effect"]["ipc"]["observed_ns"] += 1
    elif variant == "frame_at_save":
        fixture["effect"]["frame"]["observed_ns"] = fixture["stages"]["frame"] = fixture["stages"]["save"]
    elif variant == "document_digest":
        fixture["effect"]["frame"]["document_sha256"] = digest("foreign pixels")
    elif variant == "note_name":
        fixture["effect"]["note"]["name"] = "other.txt"
    elif variant == "note_action":
        fixture["effect"]["note"]["action_id"] = "foreign-action"
    elif variant == "note_tick":
        fixture["effect"]["note"]["observed_ns"] += 1
    elif variant == "empty_filename":
        fixture["effect"]["frame"]["filename"] = ""
    if variant == "empty_ids":
        fixture["assignment"]["ipc_nonce"] = ""
        fixture["effect"]["ipc"].update(nonce="", echo="")
    if variant in ("empty_ids", "empty_action"):
        fixture["assignment"]["action_id"] = ""
        fixture["effect"]["input"].update(proposal="", delivery_id="")
        fixture["effect"]["note"]["action_id"] = ""
    if variant in ("empty_ids", "null_frame_request"):
        fixture["assignment"]["frame_request_id"] = fixture["effect"]["frame"]["request_id"] = None
    result = run(fixture)
    assert (result.disposition, result.reason, result.effect_credit) == ("incorrect_effect", reason, 0)
    assert result.offer_to_usable_ns is None
    if variant == "pre_ready_save":
        assert not result.retired and result.retirement_reason == "stop_mismatch"
        assert result.refunded_bytes == 0
    else:
        assert result.retired and result.refunded_bytes == 8 * 2**30


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("field,value", [
    ("region", "toolbar"), ("focus_probe", "other"), ("owner", "human"),
    ("save_keys", ["ctrl", "p"]), ("proposal", "foreign"), ("delivery_id", "foreign"), ("focus_ns", 21),
    ("authorized_ns", 22), ("delivered_ns", 23), ("save_ns", 24),
])
def test_saved_input_requires_correlated_document_delivery(face, field, value):
    fixture = qualified(face, "effect")
    fixture["effect"]["input"][field] = value
    result = run(fixture)
    assert (result.disposition, result.reason, result.effect_credit) == (
        "incorrect_effect", "input_delivery_unproven", 0,
    )
    assert result.retired


def retain_holder(fixture):
    fixture["custody"]["census"]["holders"]["fds"] = ["overlay:inode-123"]
    rechain(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_retirement_releases_only_original_grant_once(face):
    fixture = qualified(face, "retirement")
    replay_attempts(fixture)
    result = run(fixture)
    assert (result.retired, result.refunded_bytes, result.held_bytes) == (True, 8 * 2**30, 0)
    assert (result.births, result.debits, result.stop_to_retirement_ns) == (1, 1, 5)
    assert run(deepcopy(fixture)) == result


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant,reason", [
    ("retained", "retained_holder"), ("invocation", "stale_invocation"),
    ("refund", "original_refund_mismatch"), ("populated", "retained_holder"),
])
def test_retirement_holds_on_survivor_foreign_scope_or_wrong_refund(face, variant, reason):
    fixture = qualified(face, "retirement")
    records = fixture["custody"]["records"]
    if variant == "retained":
        retain_holder(fixture)
    elif variant == "invocation":
        records["witness.json"]["binding"] = {**records["witness.json"]["binding"], "invocation": "earlier"}
        rechain(fixture)
    elif variant == "refund":
        records["release.json"]["refunded_bytes"] -= 1
        rechain(fixture)
    else:
        fixture["custody"]["census"]["populated"] = 1
        rechain(fixture)
    result = run(fixture)
    assert (result.retired, result.refunded_bytes, result.held_bytes) == (False, 0, 8 * 2**30)
    assert result.retirement_reason == reason
    assert result.effect_credit == 1


def control_fixture(face):
    fixture = qualified(face, "g02_t20")
    spec = fixture["assignment"]
    binding = spec["binding"]

    def transition(gesture, owner, request_id, ns):
        return {"binding": binding, "issuer": "authority_observer", "request_id": request_id,
                "begin_request": request_id, "finish_request": request_id,
                "begin_op": "BeginRoleSwitch", "finish_op": "FinishRoleSwitch",
                "gesture": gesture, "gesture_ns": ns, "settled_ns": ns + 1,
                "gesture_schema": "metaviewer.role_switch/v0.3",
                "result_schema": "metaviewer.role_switch_result/v0.3", "ui_sender": "fixture-ui",
                "owner": owner, "fenced": True, "success": True}

    fixture["control"] = {
        "take": transition("Take control", "human", "take", 30),
        "role_denial": {"binding": binding, "issuer": "authority_observer", "request_id": "denied",
                        "actor": "agent", "code": "policy_denied", "ns": 32},
        "held": {"binding": binding, "issuer": "file_and_frame_reader", "request_id": "forbidden",
                 "code": "CONTROL_REVOKED", "filename": "note.txt", "document": spec["marker"],
                 "forbidden_marker": "~DENIED", "occurrence": 13, "ns": 33,
                 **blob(spec["marker"].encode())},
        "release": transition("Release control", "agent", "release", 34),
        "resumed": {"binding": binding, "issuer": "file_and_frame_reader", "request_id": "resume",
                    "pre_occurrence": 14, "pre_frame_ns": 36, "input_ns": 37,
                    "occurrence": 15, "frame_ns": 38, "readback_ns": 38,
                    "filename": "note.txt", "document": spec["restored_marker"],
                    **blob(spec["restored_marker"].encode())},
    }
    return fixture


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_control_cycle_and_healthy_same_fixture_control(face):
    case = control_fixture(face)
    expected = {"verified": True, "take_to_human_ns": 1, "release_to_agent_ns": 1,
                "release_to_verified_input_ns": 3, "held_effect_credit": 0, "resumed_effect_credit": 1}
    assert run(case) == run(deepcopy(case)) == expected
    case["assignment"]["forbidden_marker"] = case["control"]["held"]["forbidden_marker"] = (
        "FORBIDDEN_INPUT"
    )
    case["control"]["resumed"]["input_ns"] = 36
    case["control"]["resumed"]["frame_ns"] = 37
    assert run(case) == expected


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant,reason", [("role", "agent_role_not_denied"),
                                          ("held", "human_held_input_effect"),
                                          ("resumed", "stale_resumed_frame"),
                                          ("baseline", "stale_resumed_frame"),
                                          ("causality", "stale_resumed_frame"),
                                          ("fence", "control_transition_unproven"),
                                          ("prefix", "forbidden_marker_prefix"),
                                          ("restored_empty", "resumed_save_unproven"),
                                          ("forbidden_baseline", "invalid_forbidden_marker"),
                                          ("forbidden_filename", "invalid_forbidden_marker"),
                                          ("empty_sender", "control_transition_unproven"),
                                          ("reused_request", "reused_control_request"),
                                          ("held_code", "human_held_input_effect"),
                                          ("frame_at_release", "stale_resumed_frame"),
                                          ("late_retirement", "control_lifecycle_unsettled")])
def test_control_negative(face, variant, reason):
    case = control_fixture(face)
    if variant == "role":
        case["control"]["role_denial"]["code"] = "ok"
    elif variant == "held":
        case["control"]["held"].update(blob(b"modified document despite CONTROL_REVOKED"))
    elif variant == "resumed":
        case["control"]["resumed"]["occurrence"] = case["control"]["held"]["occurrence"]
    elif variant == "baseline":
        case["control"]["held"]["occurrence"] = 1
        case["control"]["resumed"].update(pre_occurrence=2, occurrence=3)
    elif variant == "causality":
        case["control"]["resumed"]["frame_ns"] = case["control"]["resumed"]["input_ns"]
    elif variant == "fence":
        case["control"]["take"]["fenced"] = False
    elif variant == "prefix":
        case["control"]["held"]["document"] += "~DEN"
    elif variant == "restored_empty":
        case["assignment"]["restored_marker"] = case["control"]["resumed"]["document"] = ""
        case["control"]["resumed"].update(blob(b""))
    elif variant in ("forbidden_baseline", "forbidden_filename"):
        marker = case["assignment"]["marker"] if variant == "forbidden_baseline" else "note.txt"
        case["assignment"]["forbidden_marker"] = case["control"]["held"]["forbidden_marker"] = marker
    elif variant == "empty_sender":
        case["assignment"]["ui_sender"] = case["control"]["take"]["ui_sender"] = ""
        case["control"]["release"]["ui_sender"] = ""
    elif variant == "reused_request":
        case["control"]["held"]["request_id"] = case["control"]["role_denial"]["request_id"]
    elif variant == "held_code":
        case["control"]["held"]["code"] = "ok"
    elif variant == "frame_at_release":
        case["control"]["resumed"]["pre_frame_ns"] = case["control"]["release"]["settled_ns"]
    else:
        case["custody"]["records"]["terminal-stop.json"]["ns"] = 99
        assert adapter_tests.run({**case, "cell": "admission"}).retirement_reason == "late_retirement"
    with pytest.raises(FixtureError, match=reason):
        run(case)


def soak_fixture(face, *, increment):
    rows = []
    offers = []
    assigned = {}
    for cycle in range(44):
        base = cycle * 100
        fixture = qualified(face, index=cycle, offset=base)
        spec = fixture["assignment"]
        offers.append(fixture)
        assigned[spec["assignment_id"]] = [spec["scheduled_ns"], spec["deadline_ns"]]
        retained = increment * max(0, cycle - 24)
        rows.append({"assignment_id": spec["assignment_id"], "cycle": cycle, "stop_ns": base + 32,
                     "drain_ns": base + 37, "sample_ns": base + 38, "complete": True,
                     "clock": "fixture-monotonic", "issuer": "soak_census", "holders": [],
                     "tree_pss": 2**24 + retained, "rss_anon": 2**22 + retained, "qemu_peak": 2**25})
    return {"schema": "medicion.f1.fixture/v1", "origin": "fixture", "cell": "soak", "face": face,
            "soak_spec": {"census_issuer": "soak_census", "assigned": assigned, "drain_ns": 5,
                          "sample_slack_ns": 1, "window_start_ns": 0, "window_end_ns": 4400},
            "samples": {"baseline": {"issuer": "soak_census", "holders": []}, "cycles": rows},
            "offers": offers}


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_soak_growth_plant_and_clean_drain_sham(face):
    plant = run(soak_fixture(face, increment=2**20))
    sham = run(soak_fixture(face, increment=0))
    assert plant["census_verified"] and plant["growth_detected"]
    assert plant["rss_anon_bytes_per_cycle"] == plant["tree_pss_bytes_per_cycle"] == 2**20
    assert plant["assigned"] == plant["verified"] == 44 and plant["opens_per_assigned"] == 1
    assert plant["verified_opens_per_second"] == Fraction(44 * 10**9, 4400)
    assert sham["census_verified"] and not sham["growth_detected"]
    assert sham["rss_anon_bytes_per_cycle"] == sham["tree_pss_bytes_per_cycle"] == 0


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant", ("drop", "retained", "incomplete"))
def test_soak_faults_cannot_qualify(face, variant):
    fixture = soak_fixture(face, increment=0)
    if variant == "retained":
        fixture["samples"]["cycles"][-1]["holders"] = ["retained-map"]
        actual = run(fixture)
        assert not actual["census_verified"] and actual["unexpected_holders"] == ["retained-map"]
    else:
        if variant == "drop":
            fixture["samples"]["cycles"].pop()
        else:
            fixture["samples"]["cycles"][-1]["complete"] = False
        with pytest.raises(FixtureError, match="incomplete_cycle_census"):
            run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant", ("late", "past_drain", "unretired"))
def test_soak_requires_retirement_by_drain(face, variant):
    fixture = soak_fixture(face, increment=0)
    offer = fixture["offers"][-1]
    custody = offer["custody"]
    if variant == "late":
        custody["records"]["terminal-stop.json"]["ns"] = 4399
    elif variant == "past_drain":
        custody["records"]["terminal-stop.json"]["ns"] = 4338
        custody["drain_deadline_ns"] = 4338
    else:
        retain_holder(offer)
    assert not run(fixture)["census_verified"]
    if variant == "late":
        assert run(offer).retirement_reason == "late_retirement"


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("field,value", [
    ("schema", "foreign"), ("origin", "live"), ("face", "foreign"), ("cell", "sdk"),
])
def test_soak_checks_nested_offer_registration(face, field, value):
    fixture = soak_fixture(face, increment=0)
    fixture["offers"][-1][field] = value
    with pytest.raises(FixtureError, match="fixture_registration_mismatch"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("disposition", ("refused", "missed_dispatch"))
def test_soak_preserves_settled_unspawned_offers_in_roster(face, disposition):
    fixture = soak_fixture(face, increment=0)
    offer = below_floor(face, index=43, offset=4300)
    if disposition == "missed_dispatch":
        offer.update(public=None, stages={}, no_dispatch_reason="generator_stopped")
    fixture["offers"][-1] = offer
    assert run(offer).disposition == disposition
    result = run(fixture)
    assert result["census_verified"]
    assert (result["assigned"], result["verified"], result["opens_per_assigned"]) == (44, 43, Fraction(43, 44))


@pytest.mark.parametrize("metric", ("rss_anon", "tree_pss"))
def test_soak_detects_single_metric_at_sensitivity(metric):
    fixture = soak_fixture("cli", increment=0)
    for index, row in enumerate(fixture["samples"]["cycles"][24:]):
        row[metric] += index * 524_288
    result = run(fixture)
    assert result[f"{metric}_bytes_per_cycle"] == 524_288
    assert result["growth_detected"]


def test_complete_offered_roster_prevents_survivor_only_p95():
    timely = qualified("cli")
    refused = below_floor("cli")
    refused["assignment"].update(assignment_id="refused", request_id="refused-request")
    refused["accounting"]["binding"]["assignment_id"] = "refused"
    refused["public"]["request"]["request_id"] = "refused-request"
    refused["assignment"]["request_sha256"] = digest(refused["public"]["request"])
    refusal(refused, "CAPACITY_BELOW_FLOOR")
    late = qualified("cli", index=2)
    late["stages"]["readback"] = late["effect"]["note"]["observed_ns"] = 31
    rows = [run(timely), run(refused), run(late)]
    assigned = {row.assignment_id: (row.scheduled_ns, row.deadline_ns) for row in rows}
    summary = desk.summarize_offers(rows, assigned=assigned, window_start_ns=0, window_end_ns=40)
    assert summary["opens_per_assigned"] == Fraction(1, 3)
    assert summary["late_verified"] == 1 and summary["assigned_p95_ns"] is None
    assert rows[-1].offer_to_usable_ns == 21
    with pytest.raises(FixtureError, match="assignment_coverage_mismatch"):
        desk.summarize_offers(rows[:1], assigned=assigned, window_start_ns=0, window_end_ns=40)


@pytest.mark.parametrize("face,reason", [
    ("cli", "UNCERTAIN_OUTCOME"), ("mcp", "UNCERTAIN_OUTCOME"),
    ("cli", "cli_transport_failure"), ("mcp", "jsonrpc_error"),
])
def test_soak_withholds_census_for_unsettled_offer(face, reason):
    fixture = soak_fixture(face, increment=0)
    offer = below_floor(face, index=43, offset=4300)
    fixture["offers"][-1] = offer
    if reason == "UNCERTAIN_OUTCOME":
        refusal(offer, reason)
    elif face == "cli":
        offer["public"].update(returncode=2, stdout_hex=None)
    else:
        rpc_id = offer["public"]["rpc_id"]
        offer["public"]["response_hex"] = encode({
            "jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32603},
        }).hex()
    result = run(offer)
    assert (result.disposition, result.reason, result.debits) == ("unresolved", reason, 0)
    assert not run(fixture)["census_verified"]


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("charged", (False, True))
def test_soak_bounds_timeout_by_stop(face, charged):
    fixture = soak_fixture(face, increment=0)
    if not charged:
        fixture["offers"][-1] = below_floor(face, index=43, offset=4300)
    offer = fixture["offers"][-1]
    adapter_tests.non_open_reply(offer, "timeout")
    stop_ns = fixture["samples"]["cycles"][-1]["stop_ns"]
    assert run(offer).disposition == "timeout"
    for timeout_ns in (offer["assignment"]["deadline_ns"], stop_ns):
        offer["stages"]["timeout"] = timeout_ns
        assert run(fixture)["census_verified"] is charged
    offer["stages"]["timeout"] = stop_ns + 1
    with pytest.raises(FixtureError, match="soak_timeout_after_stop"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("cycle", (0, 24, 43))
def test_soak_census_rejects_duplicate_baseline_holders(face, cycle):
    fixture = soak_fixture(face, increment=0)
    samples = fixture["samples"]
    samples["baseline"]["holders"] = ["h0"]
    row = samples["cycles"][cycle]
    row["holders"] = ["h0"]
    assert run(fixture)["census_verified"]
    row["holders"].append("h0")
    with pytest.raises(FixtureError, match="incomplete_cycle_census"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_soak_rejects_readback_after_sample_stop(face):
    fixture = soak_fixture(face, increment=0)
    fixture["samples"]["cycles"][-1].update(stop_ns=4329, drain_ns=4334, sample_ns=4335)
    with pytest.raises(FixtureError, match="soak_readback_after_stop"):
        run(fixture)


def test_soak_requires_offer_array():
    fixture = soak_fixture("cli", increment=0)
    fixture["offers"] = {}
    with pytest.raises(FixtureError, match="invalid_soak_offers"):
        run(fixture)


def test_soak_withholds_census_for_readback_after_reap():
    fixture = soak_fixture("cli", increment=0)
    offer = fixture["offers"][0]
    offer["assignment"]["deadline_ns"] = 4400
    fixture["soak_spec"]["assigned"]["offer-cli-0"] = [10, 4400]
    offer["stages"]["readback"] = offer["effect"]["note"]["observed_ns"] = 4399
    assert run(offer).effect_credit == 0
    with pytest.raises(FixtureError, match="mixed_offer_horizons"):
        run(fixture)
    offer["assignment"]["deadline_ns"] = 30
    fixture["soak_spec"]["assigned"]["offer-cli-0"] = [10, 30]
    summary = run(fixture)
    assert (summary["verified"], summary["census_verified"]) == (43, False)


@pytest.mark.parametrize("field,value", [
    ("drain_ns", 0), ("drain_ns", 5.0), ("sample_slack_ns", -1), ("sample_slack_ns", 1.5),
])
def test_soak_requires_integer_drain_and_slack(field, value):
    fixture = soak_fixture("cli", increment=0)
    fixture["soak_spec"][field] = value
    if field == "drain_ns" and value == 0:
        for row in fixture["samples"]["cycles"]:
            row["drain_ns"] = row["stop_ns"]
            row["sample_ns"] = row["stop_ns"] + 1
    with pytest.raises(FixtureError, match="invalid_soak_window"):
        run(fixture)


def _summarize(rows):
    assigned = {row.assignment_id: (row.scheduled_ns, row.deadline_ns) for row in rows}
    return desk.summarize_offers(rows, assigned=assigned, window_start_ns=0, window_end_ns=40)


def test_assigned_p95_is_inclusive_nearest_rank():
    base = run(qualified("cli"))
    rows = [replace(base, assignment_id=f"offer-{latency}", request_id=f"req-{latency}",
                    offer_to_usable_ns=latency) for latency in range(20, 0, -1)]
    summary = _summarize(rows)
    assert (summary["verified"], summary["assigned_p95_ns"], summary["assigned_p95_reason"]) == (
        20, 19, None,
    )


@pytest.mark.parametrize("horizon", (30, 31))
def test_assigned_p95_depends_on_rank_support_at_common_horizon(horizon):
    base = run(qualified("cli"))
    rows = [replace(base, assignment_id=f"offer-{index}", request_id=f"req-{index}",
                    scheduled_ns=index % 10, deadline_ns=index % 10 + horizon,
                    offer_to_usable_ns=index + 1) for index in range(20)]
    rows[-1] = replace(rows[-1], disposition="timeout", offer_to_usable_ns=None)
    assert _summarize(rows)["assigned_p95_ns"] == _summarize(rows[::-1])["assigned_p95_ns"] == 19
    rows[-2] = replace(rows[-2], disposition="late_verified", offer_to_usable_ns=horizon + 1)
    summary = _summarize(rows)
    assert (summary["assigned_p95_ns"], summary["assigned_p95_reason"]) == (
        None, "unseen_assigned_rank",
    )


@pytest.mark.parametrize("disposition,latency", [("late_verified", 22), ("timeout", None)])
def test_assigned_p95_refuses_incompatible_censoring_horizons(disposition, latency):
    base = run(qualified("cli"))
    rows = [replace(base, assignment_id=f"offer-{index}", request_id=f"req-{index}",
                    offer_to_usable_ns=15 if index < 18 else 25,
                    scheduled_ns=0, deadline_ns=30) for index in range(19)]
    rows.append(replace(base, disposition=disposition, offer_to_usable_ns=latency,
                        scheduled_ns=0, deadline_ns=20))
    with pytest.raises(FixtureError, match="mixed_offer_horizons"):
        _summarize(rows)


@pytest.mark.parametrize("disposition,latency", [
    ("verified", -1), ("verified", 21), ("verified", None), ("verified", 1.5), ("late_verified", 20),
])
def test_assigned_p95_checks_latency_bounds(disposition, latency):
    row = replace(run(qualified("cli")), disposition=disposition, offer_to_usable_ns=latency)
    with pytest.raises(FixtureError, match="offer_latency_outside_horizon"):
        _summarize([row])


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("field,value,reason", [
    ("binding", {}, "foreign_observation"), ("issuer", "foreign", "foreign_observation"),
    ("request_id", "foreign", "stale_frame"), ("format", "BGR24", "invalid_rgb24"),
    ("bytes_hex", "not hex", "invalid_witness_bytes"),
])
def test_effect_requires_bound_frame_and_bytes(face, field, value, reason):
    fixture = qualified(face, "effect")
    assert run(fixture).effect_credit == 1
    fixture["effect"]["frame"][field] = value
    result = run(fixture)
    assert (result.disposition, result.reason, result.effect_credit) == ("incorrect_effect", reason, 0)
    assert result.retired


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("transition", ("take", "release"))
@pytest.mark.parametrize("field,value", [
    ("gesture", "foreign"), ("owner", "foreign"), ("ui_sender", "foreign"),
    ("request_id", "foreign"), ("begin_op", "foreign"), ("finish_op", "foreign"),
    ("gesture_schema", "foreign"), ("result_schema", "foreign"), ("success", False),
])
def test_control_requires_each_bound_transition(face, transition, field, value):
    fixture = control_fixture(face)
    fixture["control"][transition][field] = value
    with pytest.raises(FixtureError, match="control_transition_unproven"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("row,field,value,reason", [
    ("role_denial", "actor", "human", "agent_role_not_denied"),
    ("held", "forbidden_marker", "foreign", "invalid_forbidden_marker"),
    ("held", "filename", "other.txt", "human_held_input_effect"),
    ("held", "document", "unrelated", "human_held_input_effect"),
    ("resumed", "filename", "other.txt", "resumed_save_unproven"),
    ("resumed", "document", "unrelated", "resumed_save_unproven"),
])
def test_control_requires_bound_denial_and_markers(face, row, field, value, reason):
    fixture = control_fixture(face)
    fixture["control"][row][field] = value
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("field", ("marker", "forbidden_marker"))
def test_restored_marker_must_be_distinct(face, field):
    fixture = control_fixture(face)
    spec = fixture["assignment"]
    spec["restored_marker"] = spec[field]
    fixture["control"]["resumed"].update(document=spec[field], **blob(spec[field].encode()))
    with pytest.raises(FixtureError, match="resumed_save_unproven"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("fault", ("old_occurrence", "take_tick"))
def test_held_frame_is_fresh_under_human_authority(face, fault):
    fixture = control_fixture(face)
    assert run(fixture)["verified"]
    control = fixture["control"]
    if fault == "old_occurrence":
        control["held"]["occurrence"] = fixture["effect"]["frame"]["occurrence"]
    else:
        control["role_denial"]["ns"] = control["held"]["ns"] = control["take"]["settled_ns"]
    with pytest.raises(FixtureError, match="stale_resumed_frame"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("fault,reason", [
    ("baseline_issuer", "invalid_soak_census"), ("cycle_issuer", "incomplete_cycle_census"),
    ("clock", "incomplete_cycle_census"), ("drain", "incomplete_cycle_census"),
    ("slack", "incomplete_cycle_census"), ("stop", None),
    ("refusal", "soak_refusal_after_stop"), ("offered", "soak_offer_after_stop"),
    ("uncharged_birth", "preflight_has_lifecycle"),
])
def test_soak_reconciles_census_and_offer_clocks(face, fault, reason):
    fixture = soak_fixture(face, increment=0)
    assert run(fixture)["census_verified"]
    samples = fixture["samples"]
    row = samples["cycles"][-1]
    if fault == "baseline_issuer":
        samples["baseline"]["issuer"] = "foreign"
    elif fault == "cycle_issuer":
        row["issuer"] = "foreign"
    elif fault == "clock":
        row["clock"] = "foreign"
    elif fault == "drain":
        row.update(drain_ns=row["drain_ns"] + 1, sample_ns=row["sample_ns"] + 1)
    elif fault == "slack":
        row["sample_ns"] += 1
    elif fault == "stop":
        for field in ("stop_ns", "drain_ns", "sample_ns"):
            row[field] += 1
    elif fault == "uncharged_birth":
        offer = fixture["offers"][-1]
        offer["accounting"].update(births=0, debits=0, refunds=0)
        offer["custody"] = None
        refusal(offer, "DESK_GUARDIAN_POLICY_MISMATCH")
        offer["stages"]["refusal"] = 4322
    else:
        offer = below_floor(face, index=43, offset=4300)
        fixture["offers"][-1] = offer
        if fault == "refusal":
            offer["stages"]["refusal"] = row["stop_ns"] + 1
        else:
            refusal(offer, "UNCERTAIN_OUTCOME")
            offer["stages"]["offered"] = row["stop_ns"] + 1
    if reason is None:
        assert not run(fixture)["census_verified"]
    else:
        with pytest.raises(FixtureError, match=reason):
            run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("guest_ready", (4331, 4332))
def test_soak_timeout_cannot_precede_charged_offer(face, guest_ready):
    fixture = soak_fixture(face, increment=0)
    offer = fixture["offers"][-1]
    adapter_tests.non_open_reply(offer, "timeout")
    offer["stages"] = dict.fromkeys(adapter.OPEN_STAGES, 4331)
    offer["stages"].update(guest_ready=guest_ready, timeout=4332)
    records = offer["custody"]["records"]
    for name in records:
        if name == "stop-request.json":
            break
        records[name]["ns"] = 4331
    payload = records["evidence_root/<launch id>.json"]["payload"]
    payload["launch_ns"] = 4331
    records["launch.json"]["evidence_sha256"] = digest(payload)
    rechain(offer, bind_intent=True)
    assert run(fixture)["census_verified"]
    offer["stages"]["timeout"] = offer["assignment"]["deadline_ns"]
    with pytest.raises(FixtureError, match="timeout_clock_order"):
        run(fixture)


@pytest.mark.parametrize("field,value,reason", [
    ("issuer", "", "invalid_soak_census"), ("issuer", True, "invalid_soak_census"),
    ("baseline", "", "invalid_soak_census"), ("cycle", "", "incomplete_cycle_census"),
])
def test_soak_rejects_empty_or_nonstring_census_ids(field, value, reason):
    fixture = soak_fixture("cli", increment=0)
    samples = fixture["samples"]
    if field == "issuer":
        fixture["soak_spec"]["census_issuer"] = value
        for row in (samples["baseline"], *samples["cycles"]):
            row["issuer"] = value
    elif field == "baseline":
        samples["baseline"]["holders"] = [value]
    else:
        samples["cycles"][-1]["holders"] = [value]
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("field,value", [
    ("face", "mcp"), ("clock", "foreign"), ("stratum", "warm"), ("request_id", "req-cli-0"),
])
def test_summary_rejects_mixed_and_duplicate_offers(field, value):
    rows = [run(qualified("cli", index=index)) for index in range(2)]
    assert _summarize(rows)["verified"] == 2
    rows[-1] = replace(rows[-1], **{field: value})
    with pytest.raises(FixtureError, match="mixed_or_duplicate_offers"):
        _summarize(rows)


def test_summary_breaks_latency_ties_by_utf8_assignment_id():
    base = run(qualified("cli"))
    rows = [replace(base, assignment_id=key, request_id=key) for key in ("é", "a")]
    ordered = []

    def record_order(values):
        result = sorted(values)
        ordered.extend(result)
        return result

    # The returned p95 contains only the latency, so observe ordering at the sort.
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(desk, "sorted", record_order, raising=False)
        assert _summarize(rows)["assigned_p95_ns"] == base.offer_to_usable_ns
    assert ordered == [(base.offer_to_usable_ns, key.encode("utf-8")) for key in ("a", "é")]


@pytest.mark.parametrize("fault", ("result_bool", "result_float", "roster_float", "unknown", "loss_latency"))
def test_summary_rejects_untyped_ticks_and_dispositions(fault):
    row = run(qualified("cli"))
    if fault == "result_bool":
        row = replace(row, scheduled_ns=False, deadline_ns=True, offer_to_usable_ns=1)
    elif fault == "result_float":
        row = replace(row, scheduled_ns=10.0, deadline_ns=30.0)
    elif fault == "unknown":
        row = replace(row, disposition="bogus_disposition", offer_to_usable_ns=5)
        with pytest.raises(FixtureError, match="invalid_offer_disposition"):
            _summarize([replace(row, offer_to_usable_ns=None)])
    elif fault == "loss_latency":
        assert _summarize([replace(row, disposition="owner_stop", offer_to_usable_ns=None)])["verified"] == 0
        row = replace(row, disposition="refused")
    ticks = {
        "result_bool": (0, 1), "result_float": (10, 30), "roster_float": (10.0, 30.0),
    }.get(fault, (row.scheduled_ns, row.deadline_ns))
    reason = "invalid_offer_disposition" if fault in ("unknown", "loss_latency") else "assignment_window_mismatch"
    with pytest.raises(FixtureError, match=reason):
        desk.summarize_offers([row], assigned={row.assignment_id: ticks}, window_start_ns=0, window_end_ns=40)


def _assert_admission_discriminates():
    fixture = below_floor("cli")
    fixture["accounting"]["births"] = 1
    with pytest.raises(FixtureError, match="preflight_side_effect_or_invalid_refusal"):
        run(fixture)


def _assert_effect_discriminates():
    fixture = qualified("mcp", "effect")
    stale_frame(fixture)
    assert run(fixture).effect_credit == 0


def _assert_sdk_discriminates():
    fixture = sdk_fixture("mcp")
    frame = fixture["trace"]["frames_hex"][-1]
    fixture["trace"]["frames_hex"][-1] = frame[:-2] + "20" + frame[-2:]
    assert run(fixture).get("reason") == "oversize_frame"


def _assert_retirement_discriminates():
    fixture = qualified("cli", "retirement")
    retain_holder(fixture)
    assert run(fixture).refunded_bytes == 0


def _assert_control_discriminates():
    fixture = control_fixture("cli")
    fixture["control"]["role_denial"]["code"] = "ok"
    with pytest.raises(FixtureError, match="agent_role_not_denied"):
        run(fixture)


def _assert_soak_discriminates():
    fixture = soak_fixture("mcp", increment=0)
    fixture["samples"]["cycles"][-1]["complete"] = False
    with pytest.raises(FixtureError, match="incomplete_cycle_census"):
        run(fixture)


ROUND_FOUR_MUTANTS = [
    (f"transition-{field}", desk, "verify_control", predicate, "True",
     partial(test_control_requires_each_bound_transition, "cli", "take", field, value))
    for field, predicate, value in (
        ("gesture", 'row["gesture"] == operation', "foreign"),
        ("owner", 'row["owner"] == owner', "foreign"),
        ("ui_sender", 'row["ui_sender"] == spec["ui_sender"]', "foreign"),
        ("request_id", 'row["request_id"] == row["begin_request"] == row["finish_request"]', "foreign"),
        ("begin_op", 'row["begin_op"] == "BeginRoleSwitch"', "foreign"),
        ("finish_op", 'row["finish_op"] == "FinishRoleSwitch"', "foreign"),
        ("gesture_schema", 'row["gesture_schema"] == "metaviewer.role_switch/v0.3"', "foreign"),
        ("result_schema", 'row["result_schema"] == "metaviewer.role_switch_result/v0.3"', "foreign"),
        ("success", 'row["success"] is True', False),
    )
] + [
    (f"control-{row}-{field}", desk, "verify_control", predicate, "True",
     partial(test_control_requires_bound_denial_and_markers, "cli", row, field, value, reason))
    for row, field, predicate, value, reason in (
        ("role_denial", "actor", 'denied["actor"] == "agent"', "human", "agent_role_not_denied"),
        ("held", "forbidden_marker", 'forbidden == held["forbidden_marker"]', "foreign", "invalid_forbidden_marker"),
        ("held", "filename", 'held["filename"] == "note.txt"', "other.txt", "human_held_input_effect"),
        ("held", "document", 'held["document"] == spec["marker"]', "unrelated", "human_held_input_effect"),
        ("resumed", "filename", 'resumed["filename"] == "note.txt"', "other.txt", "resumed_save_unproven"),
        ("resumed", "document", 'resumed["document"] == restored', "unrelated", "resumed_save_unproven"),
    )
] + [
    (f"soak-{fault}", desk, "verify_soak", predicate, replacement,
     partial(test_soak_reconciles_census_and_offer_clocks, "cli", fault, reason))
    for fault, predicate, replacement, reason in (
        ("baseline_issuer", 'samples["baseline"]["issuer"] == spec["census_issuer"]', "True", "invalid_soak_census"),
        ("cycle_issuer", 'row["issuer"] == spec["census_issuer"]', "True", "incomplete_cycle_census"),
        ("clock", 'row["clock"] == offer.clock', "True", "incomplete_cycle_census"),
        ("drain", 'row["drain_ns"] - row["stop_ns"] == spec["drain_ns"]', "True", "incomplete_cycle_census"),
        ("slack", 'row["sample_ns"] - row["drain_ns"] <= spec["sample_slack_ns"]', "True", "incomplete_cycle_census"),
        ("stop", 'row["stop_ns"] == offer.stop_ns', "True", None),
        ("refusal", 'if offer.time_to_refusal_ns is not None:', "if False:", "soak_refusal_after_stop"),
        ("offered", 'if offer.offer_lag_ns is not None:', "if False:", "soak_offer_after_stop"),
    )
] + [
    (f"custody-stop-{field}", adapter, function, predicate, "True",
     partial(adapter_tests.test_stop_evidence_gates_effect_credit, "cli", field, value, reason))
    for function, field, predicate, value, reason in (
        ("_verify_stop", "route", 'stop["route"] == ROUTES[face][0]', "foreign", "stop_mismatch"),
        ("_verify_stop", "public_op", 'stop["public_op"] == "stop"', "add", "stop_mismatch"),
        ("_verify_stop", "capsule_id", 'stop["capsule_id"] == binding["capsule_id"]', "foreign", "stop_mismatch"),
        ("_verify_stop", "operation", 'stop["operation"] == "stop_desk"', "open_desk", "stop_mismatch"),
        ("_verify_stop", "request_id", 'stop["request_id"] != spec["request_id"]', None, "stop_mismatch"),
        ("_check_custody_chain", "binding", 'record["binding"] == binding', {}, "stale_invocation"),
        ("_check_custody_chain", "kind", 'record["kind"] == kind', "other", "custody_chain_mismatch"),
        ("_check_custody_chain", "previous_sha256", 'record["previous_sha256"] == prior', None, "custody_chain_mismatch"),
    )
] + [
    (f"offer-{field}", adapter, "_offer", predicate, "True",
     partial(adapter_tests.test_open_requires_registered_evidence, "cli", field, reason))
    for field, predicate, reason in (
        ("profile", 'spec["profile"] == ADD["profile_id"]', "assignment_route_mismatch"),
        ("route", 'spec["route"] == "qemu-desk"', "assignment_route_mismatch"),
        ("capsule_id", 'reply["capsule_id"] == binding["capsule_id"]', "public_desk_binding_mismatch"),
        ("surface_id", 'reply["surface_id"] == binding["launch_ref"]', "public_desk_binding_mismatch"),
        ("action_id", 'len({spec["request_id"], spec["action_id"], spec["frame_request_id"]}) == 3',
         "effect_route_or_request_mismatch"),
    )
] + [
    ("input-delivery-id", desk, "verify_effect", ' == input_row["delivery_id"]', "",
     partial(test_saved_input_requires_correlated_document_delivery, "cli", "delivery_id", "foreign")),
    ("frame-request-id", desk, "verify_effect", 'frame["request_id"] == spec["frame_request_id"]', "True",
     partial(test_effect_requires_bound_frame_and_bytes, "cli", "request_id", "foreign", "stale_frame")),
    ("frame-format", desk, "verify_effect", 'frame["format"] == "RGB24"', "True",
     partial(test_effect_requires_bound_frame_and_bytes, "cli", "format", "BGR24", "invalid_rgb24")),
    ("witness-hex", desk, "reopen_bytes", 'raise FixtureError("invalid_witness_bytes") from exc', 'return b""',
     partial(test_effect_requires_bound_frame_and_bytes, "cli", "bytes_hex", "not hex", "invalid_witness_bytes")),
    ("foreign-observation-binding", desk, "bound_observation", 'row["binding"] == binding', "True",
     partial(test_effect_requires_bound_frame_and_bytes, "cli", "binding", {}, "foreign_observation")),
    ("foreign-observation-issuer", desk, "bound_observation", 'row["issuer"] == issuer', "True",
     partial(test_effect_requires_bound_frame_and_bytes, "cli", "issuer", "foreign", "foreign_observation")),
    ("restored-distinct", desk, "verify_control", 'restored not in (spec["marker"], held["forbidden_marker"])', "True",
     partial(test_restored_marker_must_be_distinct, "cli", "marker")),
    ("held-occurrence", desk, "verify_control", "baseline_occurrence < held_frame", "baseline_occurrence <= held_frame",
     partial(test_held_frame_is_fresh_under_human_authority, "cli", "old_occurrence")),
    ("held-clock", desk, "verify_control", 'take_ns < held["ns"]', "True",
     partial(test_held_frame_is_fresh_under_human_authority, "cli", "take_tick")),
    ("offer-group", desk, "summarize_offers", 'len({(row.face, row.clock, row.stratum) for row in results}) == 1', "True",
     partial(test_summary_rejects_mixed_and_duplicate_offers, "clock", "foreign")),
    ("offer-request-unique", desk, "summarize_offers", 'len({row.request_id for row in results}) == len(results)', "True",
     partial(test_summary_rejects_mixed_and_duplicate_offers, "request_id", "req-cli-0")),
    ("offer-utf8-tie", desk, "summarize_offers", 'row.assignment_id.encode("utf-8")', "0",
     test_summary_breaks_latency_ties_by_utf8_assignment_id),
    ("offer-registered-ticks", desk, "summarize_offers", 'tick_chain(registered, "assignment_window_mismatch")', "pass",
     partial(test_summary_rejects_untyped_ticks_and_dispositions, "roster_float")),
    ("offer-result-ticks", desk, "summarize_offers",
     'tick_chain((row.scheduled_ns, row.deadline_ns), "assignment_window_mismatch")', "pass",
     partial(test_summary_rejects_untyped_ticks_and_dispositions, "result_bool")),
    ("offer-disposition", desk, "summarize_offers", 'row.disposition in ("refused", "timeout", "missed_dispatch", "owner_stop",\n'
     '                                        "incorrect_effect", "unresolved")', "True",
     partial(test_summary_rejects_untyped_ticks_and_dispositions, "unknown")),
    ("offer-loss-latency", desk, "summarize_offers", 'row.offer_to_usable_ns is None, "invalid_offer_disposition"',
     'True, "invalid_offer_disposition"',
     partial(test_summary_rejects_untyped_ticks_and_dispositions, "loss_latency")),
    ("empty-soak-issuer", desk, "verify_soak", '_opaque(spec.get("census_issuer"))', "True",
     partial(test_soak_rejects_empty_or_nonstring_census_ids, "issuer", "", "invalid_soak_census")),
    ("empty-soak-baseline-holder", desk, "verify_soak", 'type(item) is str and item.strip() for item in baseline',
     'type(item) is str for item in baseline',
     partial(test_soak_rejects_empty_or_nonstring_census_ids, "baseline", "", "invalid_soak_census")),
    ("empty-soak-cycle-holder", desk, "verify_soak", 'type(item) is str and item.strip() for item in holders',
     'type(item) is str for item in holders',
     partial(test_soak_rejects_empty_or_nonstring_census_ids, "cycle", "", "incomplete_cycle_census")),
    ("stop-custody-clock", adapter, "_check_custody_chain", 'tick_chain((prior_tick, record["ns"]), "custody_order")', "pass",
     partial(adapter_tests.test_stop_evidence_gates_effect_credit, "cli", "ns", 39, "custody_order")),
    ("start-profile", adapter, "_verify_retirement", 'start["profile"] == ADD["profile_id"]', "True",
     partial(adapter_tests.test_retirement_rejects_mismatched_join, "cli", "LIVE_LINES.jsonl:START",
             "profile", "foreign", "original_grant_mismatch")),
    ("start-entry", adapter, "_verify_retirement", 'start["entry"] == "vm-desk:notepad-vm"', "True",
     partial(adapter_tests.test_retirement_rejects_mismatched_join, "cli", "LIVE_LINES.jsonl:START",
             "entry", "foreign", "original_grant_mismatch")),
    ("launch-tick", adapter, "_verify_retirement", 'payload.get("launch_ns") == spawn', "True",
     partial(adapter_tests.test_resealed_custody_requires_launch_stage_join, "cli", "launch_ns")),
    ("start-tick", adapter, "_verify_retirement", 'start["ns"] == stages.get("admission")', "True",
     partial(adapter_tests.test_resealed_custody_requires_launch_stage_join, "cli", "start_ns")),
    ("closure-census-digest", adapter, "_verify_retirement", 'closure["census_sha256"] == fixture_digest(census)', "True",
     partial(adapter_tests.test_resealed_retirement_requires_semantic_digest_links, "cli", "closure.json", "census_sha256")),
    ("witness-closure-digest", adapter, "_verify_retirement", 'witness["closure_sha256"] == fixture_digest(closure)', "True",
     partial(adapter_tests.test_resealed_retirement_requires_semantic_digest_links, "cli", "witness.json", "closure_sha256")),
    ("launch-id-domain", adapter, "_verify_retirement", '_opaque(launch["id"])', "True",
     partial(adapter_tests.test_resealed_retirement_requires_opaque_ids, "cli", "launch", None)),
    ("witness-id-domain", adapter, "_verify_retirement", '_opaque(witness["id"])', "True",
     partial(adapter_tests.test_resealed_retirement_requires_opaque_ids, "cli", "witness", "   ")),
    ("reused-connect", adapter, "_sdk", 'ticks.get("connected") is None', "True",
     partial(adapter_tests.test_reused_sdk_session_cannot_claim_setup, "cli", "connected")),
    ("reused-hello", adapter, "_sdk", 'ticks.get("hello") is None', "True",
     partial(adapter_tests.test_reused_sdk_session_cannot_claim_setup, "cli", "hello")),
    ("refusal-command", adapter, "_wire_result", 'if refusal["next_command"] is not None:', "if False:",
     partial(adapter_tests.test_refusal_next_command_requires_argv_and_scope, "cli", "scope", "")),
    ("refusal-command-argv", adapter, "_wire_result", 'and command["argv"] and', "and",
     partial(adapter_tests.test_refusal_next_command_requires_argv_and_scope, "cli", "argv", [])),
    ("refusal-command-scope", adapter, "_wire_result", '_opaque(command.get("scope"))', "True",
     partial(adapter_tests.test_refusal_next_command_requires_argv_and_scope, "cli", "scope", "   ")),
    ("timeout-after-offer", adapter, "_offer", 'tick_chain((prior, stages.get("timeout")), "timeout_clock_order")', "pass",
     partial(test_soak_timeout_cannot_precede_charged_offer, "cli", 4331)),
    ("timeout-before-stop", adapter, "_offer", 'tick_chain((stages["timeout"], stop_ns), "timeout_after_stop")', "pass",
     partial(adapter_tests.test_timeout_after_stop_holds_grant, "cli")),
    ("effect-after-ready", adapter, "_verify_retirement", 'tick_chain((ready, *effect_ticks, stop_ns), "stop_mismatch")',
     'tick_chain((*effect_ticks, stop_ns), "stop_mismatch")',
     partial(adapter_tests.test_charged_non_open_effect_ticks_follow_readiness, "cli", "timeout", {"ipc": 0, "focus": 1})),
    ("uncharged-lifecycle", adapter, "_offer",
     'all(stages.get(key) is None for key in (*OPEN_STAGES[2:], *EFFECT_STAGES))', "True",
     partial(test_soak_reconciles_census_and_offer_clocks, "cli", "uncharged_birth", "preflight_has_lifecycle")),
    ("undispatched-lifecycle", adapter, "_offer",
     'all(stages.get(key) is None for key in (*OPEN_STAGES, *EFFECT_STAGES, "refusal", "timeout"))', "True",
     partial(adapter_tests.test_uncharged_offer_rejects_lifecycle, "cli", "missed_dispatch", {"spawn": 17})),
    ("undispatched-digest", adapter, "_offer", ', "request_sha256"):', '):',
     partial(adapter_tests.test_missed_dispatch_requires_registered_request_and_no_outcome_ticks, "cli", "digest")),
]


@pytest.mark.parametrize("source_module,function,old,new,control", [
    (adapter, "_offer", 'counts["births"] == counts["debits"] == counts["refunds"] == 0,\n                "preflight',
     'counts["debits"] == counts["refunds"] == 0,\n                "preflight', _assert_admission_discriminates),
    (desk, "verify_effect", 'frame["occurrence"] > spec["after_occurrence"]',
     'frame["occurrence"] >= spec["after_occurrence"]', _assert_effect_discriminates),
    (adapter, "_sdk", "if len(frame) > cap:", "if len(frame) > cap + 1:", _assert_sdk_discriminates),
    (adapter, "_verify_retirement", 'and not any(census["holders"].values())',
     "", _assert_retirement_discriminates),
    (desk, "verify_control", 'and denied["code"] == "policy_denied"',
     "", _assert_control_discriminates),
    (desk, "verify_soak", 'row["complete"] is True and', "", _assert_soak_discriminates),
    (desk, "verify_effect", 'ipc["nonce"] == spec["ipc_nonce"] == ipc["echo"]', "True",
     lambda: test_effect_failures_preserve_retirement("cli", "echo", "ipc_roundtrip_unproven")),
    (desk, "verify_effect", 'input_row["focus_verified"] is True', "True",
     lambda: test_effect_failures_preserve_retirement("cli", "focus", "input_delivery_unproven")),
    (desk, "verify_effect", 'len(pixels) == frame["width"] * frame["height"] * 3', "True",
     lambda: test_effect_failures_preserve_retirement("mcp", "rgb24", "invalid_rgb24")),
    (desk, "verify_control", 'row["fenced"] is True', "True",
     lambda: test_control_negative("mcp", "fence", "control_transition_unproven")),
    (desk, "verify_control", "observed == baseline or not any(", "True or not any(",
     lambda: test_control_negative("cli", "prefix", "forbidden_marker_prefix")),
    (desk, "verify_soak", "max(slopes.values()) >= LEAK_SENSITIVITY_BYTES",
     "min(slopes.values()) > LEAK_SENSITIVITY_BYTES",
     lambda: test_soak_detects_single_metric_at_sensitivity("rss_anon")),
    (adapter, "_verify_retirement", 'census["populated"] == 0', "True",
     lambda: test_retirement_holds_on_survivor_foreign_scope_or_wrong_refund(
         "mcp", "populated", "retained_holder")),
    (desk, "verify_effect", 'ipc["nonce"] == spec["ipc_nonce"] == ipc["echo"]',
     'spec["ipc_nonce"] == ipc["echo"]',
     lambda: test_effect_failures_preserve_retirement("cli", "nonce", "ipc_roundtrip_unproven")),
    (desk, "verify_effect", 'ipc["observed_ns"] == stages["ipc"]', "True",
     lambda: test_effect_failures_preserve_retirement("cli", "ipc_tick", "ipc_roundtrip_unproven")),
    (desk, "verify_effect", 'stages["frame"] > stages["save"]', 'stages["frame"] >= stages["save"]',
     lambda: test_effect_failures_preserve_retirement("cli", "frame_at_save", "stale_frame")),
    (desk, "verify_effect", 'frame["document_sha256"] == frame["sha256"]', "True",
     lambda: test_effect_failures_preserve_retirement("cli", "document_digest", "document_marker_missing")),
    (desk, "verify_effect", 'note["name"] == "note.txt" and note["action_id"] == spec["action_id"] and\n'
     '            note["observed_ns"] == stages["readback"]', "True",
     lambda: test_effect_failures_preserve_retirement("cli", "note_name", "note_readback_unproven")),
    (desk, "verify_control", "len(set(request_ids)) == len(request_ids)", "True",
     lambda: test_control_negative("cli", "reused_request", "reused_control_request")),
    (desk, "verify_control", 'held["code"] == "CONTROL_REVOKED"', "True",
     lambda: test_control_negative("cli", "held_code", "human_held_input_effect")),
    (desk, "verify_control", 'release_ns < resumed["pre_frame_ns"]', "True",
     lambda: test_control_negative("cli", "frame_at_release", "stale_resumed_frame")),
    (desk, "summarize_offers", "timely[rank - 1][0]", "0", test_assigned_p95_is_inclusive_nearest_rank),
    (desk, "summarize_offers", "timely[rank - 1][0]", "timely[0][0]", test_assigned_p95_is_inclusive_nearest_rank),
    (desk, "summarize_offers", "rank = (95 * n + 99) // 100", "rank = n", test_assigned_p95_is_inclusive_nearest_rank),
    (adapter, "_wire_result", 'public["route"] == ROUTES[face][0]', "True",
     lambda: adapter_tests.test_open_reply_requires_route_status_and_binding("cli", "route", "wrong_public_route")),
    (adapter, "_wire_result", 'public["registry_sha256"] == REGISTRY_SHA256', "True",
     lambda: adapter_tests.test_open_reply_requires_route_status_and_binding("mcp", "registry_sha256", "wrong_public_route")),
    (adapter, "_wire_result", '(face != "cli" or public["returncode"] == 0)', "True",
     lambda: adapter_tests.test_open_reply_requires_route_status_and_binding("cli", "returncode", "contradictory_public_reply")),
    (adapter, "_wire_result", 'reply["core_route"] == "qemu-desk" and reply["operation"] == "open_desk"', "True",
     lambda: adapter_tests.test_open_reply_requires_route_status_and_binding("cli", "operation", "wrong_core_route")),
    (adapter, "_verify_retirement", 'launch["intent_sha256"] == fixture_digest(intent)', "True",
     lambda: adapter_tests.test_retirement_requires_bound_receipts_and_complete_census("cli", "intent", "original_grant_mismatch")),
    (adapter, "_verify_retirement", 'launch["evidence_sha256"] == fixture_digest(payload)', "True",
     lambda: adapter_tests.test_retirement_requires_bound_receipts_and_complete_census("cli", "evidence", "launch_evidence_mismatch")),
    (adapter, "_verify_retirement", 'census["complete"] is True', "True",
     lambda: adapter_tests.test_retirement_requires_bound_receipts_and_complete_census("mcp", "complete", "resource_census_incomplete")),
    (adapter, "_verify_retirement", 'release["proof_ref"] == {"id": witness["id"], "sha256": fixture_digest(witness)}', "True",
     lambda: adapter_tests.test_retirement_requires_bound_receipts_and_complete_census("cli", "proof", "release_proof_mismatch")),
    (adapter, "_verify_retirement", 'end["rc"] == 0', "True",
     lambda: adapter_tests.test_retirement_requires_bound_receipts_and_complete_census("cli", "end", "original_refund_mismatch")),
    (adapter, "_verify_retirement", 'terminal_stop["release_sha256"] == fixture_digest(release)', "True",
     lambda: adapter_tests.test_retirement_requires_bound_receipts_and_complete_census("mcp", "release", "original_refund_mismatch")),
    (adapter, "_sdk", 'ticks["decoded"] <= deadline', "True",
     lambda: adapter_tests.test_sdk_requires_bounded_correlated_framing("mcp", "deadline", "sdk_deadline_exceeded")),
    (adapter, "_sdk", 'fixture_digest(correlated) == spec["effective_reply_sha256"]', "True",
     lambda: adapter_tests.test_sdk_requires_bounded_correlated_framing("cli", "reply_digest", "sdk_effective_reply_mismatch")),
    (adapter, "_verify_retirement", 'tick_chain((ready, *effect_ticks, stop_ns), "stop_mismatch")', "pass",
     lambda: adapter_tests.test_post_stop_frame_and_readback_cannot_credit_effect_or_refund("cli")),
    (adapter, "replay_fixture", ' and offer.retirement_reason is None', '',
     lambda: test_control_negative("cli", "late_retirement", "control_lifecycle_unsettled")),
    (desk, "verify_soak", 'retirement_verified &= offer.disposition in ("refused", "missed_dispatch")', "pass",
     lambda: test_soak_withholds_census_for_unsettled_offer("cli", "UNCERTAIN_OUTCOME")),
    (desk, "summarize_offers", 'require(len(horizons) == 1, "mixed_offer_horizons")\n    horizon, = horizons',
     "horizon = max(horizons)", lambda: test_assigned_p95_refuses_incompatible_censoring_horizons("timeout", None)),
    (desk, "summarize_offers", "_integer(latency) and", "",
     lambda: test_assigned_p95_checks_latency_bounds("verified", -1)),
    (desk, "verify_soak", "if offer.offer_to_usable_ns is not None:", "if False:",
     lambda: test_soak_rejects_readback_after_sample_stop("cli")),
    (desk, "verify_soak", 'if offer.disposition == "timeout":', "if False:",
     lambda: test_soak_bounds_timeout_by_stop("cli", True)),
    (desk, "verify_soak", 'and _integer(spec.get("sample_slack_ns"))', "",
     lambda: test_soak_requires_integer_drain_and_slack("sample_slack_ns", 1.5)),
    (desk, "verify_soak", '_integer(spec.get("drain_ns"), 1)', '_integer(spec.get("drain_ns"))',
     lambda: test_soak_requires_integer_drain_and_slack("drain_ns", 0)),
    (desk, "verify_soak", "len(set(holders)) == len(holders)", "True",
     lambda: test_soak_census_rejects_duplicate_baseline_holders("cli", 0)),
    (desk, "verify_control", 'forbidden not in (spec["marker"], "note.txt")', 'forbidden != spec["marker"]',
     lambda: test_control_negative("cli", "forbidden_filename", "invalid_forbidden_marker")),
    (desk, "verify_effect", 'input_row["region"] == "document"', "True",
     lambda: test_saved_input_requires_correlated_document_delivery("cli", "region", "toolbar")),
    (desk, "verify_effect", 'input_row["focus_probe"] == "FOCUS"', "True",
     lambda: test_saved_input_requires_correlated_document_delivery("cli", "focus_probe", "other")),
    (desk, "verify_effect", 'input_row["owner"] == "agent"', "True",
     lambda: test_saved_input_requires_correlated_document_delivery("cli", "owner", "human")),
    (desk, "verify_effect", 'input_row["save_keys"] == ["ctrl", "s"]', "True",
     lambda: test_saved_input_requires_correlated_document_delivery("cli", "save_keys", ["ctrl", "p"])),
    (desk, "verify_effect", 'input_row["proposal"] == spec["action_id"] == input_row["delivery_id"]',
     'spec["action_id"] == input_row["delivery_id"]',
     lambda: test_saved_input_requires_correlated_document_delivery("cli", "proposal", "foreign")),
    (desk, "verify_effect", '[input_row[name] for name in ("focus_ns", "authorized_ns", "delivered_ns", "save_ns")]\n'
     '            == [stages[name] for name in ("focus", "authorized", "delivery", "save")]',
     "True", lambda: test_saved_input_requires_correlated_document_delivery("cli", "focus_ns", 21)),
    (desk, "verify_effect", 'note["name"] == "note.txt"', "True",
     lambda: test_effect_failures_preserve_retirement("cli", "note_name", "note_readback_unproven")),
    (desk, "verify_effect", 'note["action_id"] == spec["action_id"]', "True",
     lambda: test_effect_failures_preserve_retirement("cli", "note_action", "note_readback_unproven")),
    (desk, "verify_effect", 'note["observed_ns"] == stages["readback"]', "True",
     lambda: test_effect_failures_preserve_retirement("cli", "note_tick", "note_readback_unproven")),
    (adapter, "_check_replays", 'attempt["request_id"] == attempt["request"]["request_id"] == spec["request_id"]',
     "True", lambda: adapter_tests.test_replay_checks_shape_and_identity("cli", "foreign_id", "foreign_replay")),
    (adapter, "_check_replays", 'result in ("stored", "UNCERTAIN_OUTCOME")', "True",
     lambda: adapter_tests.test_replay_checks_shape_and_identity("cli", "second_effect", "duplicate_request_effect")),
    (adapter, "_check_replays", 'require(type(replay) is list, "invalid_replay")', "pass",
     lambda: adapter_tests.test_replay_checks_shape_and_identity("cli", "mapping", "invalid_replay")),
    (adapter, "_offer", 'if reply is not None and outcome != "opened":', 'if outcome == "refused":',
     lambda: adapter_tests.test_uncertain_outcome_binds_run("cli", True)),
    (adapter, "_offer", 'tick_chain((dispatch, stages.get("admission")), "open_clock_order")', "pass",
     lambda: adapter_tests.test_charged_non_open_requires_admission("cli", "refused", "late_dispatch", "open_clock_order")),
    (adapter, "_offer", 'tick_chain((refusal_ns, stop_ns), "refusal_after_stop")', "pass",
     lambda: adapter_tests.test_charged_refusal_must_arrive_by_stop("cli", 1)),
    (adapter, "_wire_result", 'request["args"] == ADD', "True",
     lambda: adapter_tests.test_open_requires_registered_evidence("cli", "args", "public_request_mismatch")),
    (adapter, "_wire_result", 'fixture_digest(request) == spec["request_sha256"]', "True",
     lambda: adapter_tests.test_open_requires_registered_evidence("cli", "digest", "public_request_mismatch")),
    (adapter, "_wire_result", "refusal is None and ", "",
     lambda: adapter_tests.test_open_requires_registered_evidence("mcp", "success_refusal", "contradictory_public_reply")),
    (adapter, "_offer", "available >= floor + reservation", "True",
     lambda: adapter_tests.test_open_requires_registered_evidence("cli", "headroom", "opened_without_valid_admission")),
    (adapter, "_offer", 'fixture["attachment"] == {key: binding[key] for key in (\n'
     '                    "attachment", "capsule_id", "surface", "incarnation", "session")}', "True",
     lambda: adapter_tests.test_open_requires_registered_evidence("cli", "attachment", "public_desk_binding_mismatch")),
    (adapter, "_offer", 'fixture["guest_route"] == ROUTES[face][1]', "True",
     lambda: adapter_tests.test_open_requires_registered_evidence("cli", "guest_route", "effect_route_or_request_mismatch")),
    (adapter, "_offer", 'fixture["capture_route"] == ROUTES[face][2]', "True",
     lambda: adapter_tests.test_open_requires_registered_evidence("mcp", "capture_route", "effect_route_or_request_mismatch")),
    (adapter, "_offer", 'counts["refunds"] == 1', "True",
     lambda: adapter_tests.test_retirement_rejects_mismatched_join("cli", "accounting", "refunds", 0, "refund_census_mismatch")),
    (adapter, "_verify_retirement", 'grant["ram_reservation_bytes"] == reservation', "True",
     lambda: adapter_tests.test_retirement_rejects_mismatched_join("cli", "grant.json", "ram_reservation_bytes", 1, "original_grant_mismatch")),
    (adapter, "_verify_retirement", 'attempt["request_sha256"] == spec["request_sha256"]', "True",
     lambda: adapter_tests.test_retirement_rejects_mismatched_join("cli", "attempt.json", "request_sha256", digest("foreign request"), "original_grant_mismatch")),
    (adapter, "_verify_retirement", 'launch["id"] == terminal_open["launch_id"] == launch_id["id"] == launch_evidence["id"]', "True",
     lambda: adapter_tests.test_retirement_rejects_mismatched_join("cli", "launch.json", "id", "foreign-launch", "launch_evidence_mismatch")),
    (adapter, "_verify_retirement", 'census["inventory"] == launch["inventory"]', "True",
     lambda: adapter_tests.test_retirement_rejects_mismatched_join("cli", "census", "inventory", [], "resource_census_incomplete")),
    (adapter, "_verify_retirement", 'census["ns"] == closure["ns"]', "True",
     lambda: adapter_tests.test_retirement_rejects_mismatched_join("cli", "census", "ns", 34, "resource_census_incomplete")),
    (adapter, "_verify_retirement", 'release["disposition"] == "released" and release["release_basis"] == "reap_witness"', "True",
     lambda: adapter_tests.test_retirement_rejects_mismatched_join("cli", "release.json", "disposition", "held", "original_refund_mismatch")),
    (adapter, "_verify_retirement", '_opaque(intent["launch_token"])', 'bool(intent["launch_token"])',
     lambda: adapter_tests.test_resealed_custody_still_requires_typed_boot_evidence("cli", "token", "original_grant_mismatch")),
    (adapter, "_verify_stop", '_opaque(stop["request_id"])', 'bool(stop["request_id"])',
     lambda: adapter_tests.test_retirement_rejects_mismatched_join("cli", "stop-request.json", "request_id", True, "stop_mismatch")),
    (adapter, "_verify_retirement", 'item.get("boot") == binding["boot"]', "True",
     lambda: adapter_tests.test_resealed_custody_still_requires_typed_boot_evidence("cli", "boot", "launch_evidence_mismatch")),
    (adapter, "_sdk", '_checked_digest(spec.get("effective_reply_sha256"))', "pass",
     lambda: adapter_tests.test_sdk_oversize_requires_valid_presend_evidence("cli", False, "digest", "invalid_digest")),
    (adapter, "_sdk", 'tick_chain([ticks.get(name) for name in setup], "sdk_clock_order")', "pass",
     lambda: adapter_tests.test_sdk_oversize_requires_valid_presend_evidence("cli", False, "missing_tick", "sdk_clock_order")),
] + [mutant[1:] for mutant in ROUND_FOUR_MUTANTS],
    ids=("preflight-birth", "stale-occurrence", "frame-cap", "retained-holder", "role-denial",
        "incomplete-census", "ipc-echo", "focus", "rgb24-length", "fence", "forbidden-prefix",
        "single-metric-slope", "populated-cgroup", "ipc-nonce", "ipc-tick", "strict-frame-order",
        "frame-document-digest", "note-correlation", "unique-control-request", "held-code",
        "strict-release-order", "p95-constant", "p95-first", "p95-max", "public-route",
        "public-registry", "cli-ok-status", "core-route-operation", "intent-binding",
        "launch-evidence-binding", "complete-resource-census", "release-proof", "end-status",
        "release-binding", "sdk-deadline", "sdk-reply-binding", "post-stop-observation",
        "control-drain-deadline", "unsettled-soak-offer", "p95-mixed-horizons", "p95-latency-type",
        "soak-readback-bound", "soak-timeout-bound", "soak-slack", "soak-drain", "soak-duplicate-holder",
        "forbidden-filename", "input-region", "input-probe", "input-owner", "input-save-keys",
        "input-proposal", "input-ticks", "note-name", "note-action", "note-tick", "replay-id",
        "replay-effect", "replay-array", "uncertain-run", "admission-order", "refusal-after-stop",
        "request-args", "request-digest", "contradictory-refusal", "headroom", "attachment",
        "guest-route", "capture-route", "refund-count", "grant-reservation", "custody-attempt",
        "launch-id", "census-inventory", "census-tick", "release-disposition", "launch-token",
         "stop-request-id", "launch-inventory-boot", "sdk-effective-digest", "sdk-presend-order",
         *(mutant[0] for mutant in ROUND_FOUR_MUTANTS)))
def test_negative_control_kills_weakened_rule(monkeypatch, source_module, function, old, new, control):
    control()
    source = getsource(getattr(source_module, function))
    assert source.count(old) == 1
    namespace = vars(source_module).copy()
    exec(compile(source.replace(old, new), f"<f1 mutant {function}>", "exec"), namespace)
    monkeypatch.setattr(source_module, function, namespace[function])
    if source_module is not adapter and hasattr(adapter, function):
        monkeypatch.setattr(adapter, function, namespace[function])
    with pytest.raises((AssertionError, pytest.fail.Exception)):
        control()
