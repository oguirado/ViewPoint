"""Recorded-shape B5 fixture cases. All times and held objects are synthetic."""

from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import pytest

from engine.agent.f1_qemu_desk import FixtureError
from engine.upstream import f1_b5_adapters as adapter


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest(value):
    return sha256(encode(value)).hexdigest()


def blob(data):
    return {"bytes_hex": data.hex(), "sha256": sha256(data).hexdigest()}


def sealed(fixture):
    encoded = encode(fixture)
    return encoded, sha256(encoded).hexdigest()


def run(fixture):
    encoded, seal = sealed(fixture)
    return adapter.replay_fixture(fixture["cell"], fixture["face"], encoded, expected_sha256=seal)


def public_reply(fixture, reply, refusal=None):
    face = fixture["face"]
    public = fixture["public"]
    reply = {"schema": "vp.control.reply/v1", "request_id": fixture["assignment"]["request_id"],
             **reply}
    if face == "cli":
        if refusal is not None:
            reply["refusal"] = refusal
        public.update(returncode=int(not reply["ok"]), stdout_hex=encode(reply).hex())
    else:
        body = {"content": [{"type": "text", "text": encode(reply).decode("ascii")}],
                "isError": not reply["ok"]}
        if refusal is not None:
            body["_meta"] = {"viewpoint/r34_refusal": refusal}
        response = {"jsonrpc": "2.0", "id": public["rpc_id"], "result": body}
        public["response_hex"] = encode(response).hex()


def refusal(fixture, code, *, run_id=None):
    public_reply(fixture, {"ok": False, "code": code},
                 {"code": code, "reason": "registered refusal fixture", "run": run_id,
                  "retry_after": None, "retry_on": None, "next_command": None})


def qualified(face, cell="admission", *, index=0, offset=0):
    suffix = f"{face}-{index}"
    request_id = "req-" + suffix
    run_id = sha256(f"qemu-desk-add:{request_id}".encode()).hexdigest()[:32]
    binding = {
        "run": run_id, "capsule_id": "desk-" + run_id, "profile": "notepad-vm",
        "grant": "slot-" + suffix, "attempt": "attempt-" + suffix, "backend": "qemu-desk",
        "host": "fixture-host", "boot": "fixture-boot", "incarnation": "current-" + suffix,
        "incarnation_schema": "vp.active_desk_incarnation/v1", "invocation": "scope-" + suffix,
        "session": "session-" + suffix, "surface": "surface-" + suffix, "launch_ref": "launch-" + suffix,
        "clock": "fixture-monotonic", "attachment": "attachment-" + suffix,
    }
    marker = "F1 " + suffix.upper()
    request = {
        "schema": "vp.control.req/v1", "request_id": request_id, "session": binding["session"],
        "agent": "fixture-agent", "args": {"op": "add", "kind": "vm", "mode": "agent",
                                         "profile_id": "notepad-vm"},
    }
    spec = {
        "assignment_id": "offer-" + suffix, "request_id": request_id, "request_sha256": digest(request),
        "rpc_id": "rpc-" + suffix, "profile": "notepad-vm", "route": "qemu-desk",
        "clock": binding["clock"], "session": binding["session"], "agent": request["agent"],
        "scheduled_ns": offset + 10, "deadline_ns": offset + 30, "stratum": "cold-serial",
        "artifact_sha256": digest("fixture-image"), "profile_sha256": digest("fixture-profile"),
        "workload_sha256": digest("saved-note-journey"), "binding": binding,
        "action_id": "action-" + suffix, "frame_request_id": "capture-" + suffix,
        "ipc_nonce": "nonce-" + suffix, "marker": marker, "after_occurrence": 11,
        "ui_sender": "fixture-ui", "restored_marker": marker + " AFTER", "forbidden_marker": "~DENIED",
    }
    stages = {name: ns + offset for name, ns in {
        "offered": 12, "dispatch": 14, "admission": 15, "spawn": 17, "guest_ready": 20,
        "ipc": 21, "focus": 22, "authorized": 23, "delivery": 24, "save": 25,
        "frame": 26, "readback": 30,
    }.items()}
    ipc = {"binding": binding, "issuer": "ipc_peer", "nonce": spec["ipc_nonce"],
           "echo": spec["ipc_nonce"], "observed_ns": stages["ipc"]}
    input_row = {
        "binding": binding, "issuer": "input_receiver", "focus_verified": True,
        "region": "document", "focus_probe": "FOCUS", "owner": "agent", "save_keys": ["ctrl", "s"],
        "proposal": spec["action_id"], "delivery_id": spec["action_id"], "focus_ns": stages["focus"],
        "authorized_ns": stages["authorized"], "delivered_ns": stages["delivery"],
        "save_ns": stages["save"],
    }
    frame = {"binding": binding, "issuer": "frame_reader", "observed_ns": stages["frame"],
             "occurrence": 12, "request_id": spec["frame_request_id"], "format": "RGB24",
             "width": 2, "height": 1, "document": marker, "filename": "note.txt",
             **blob(b"\x00\x10\x20\x30\x40\x50")}
    frame["document_sha256"] = frame["sha256"]
    note = {"binding": binding, "issuer": "file_reader", "name": "note.txt",
            "action_id": spec["action_id"], "observed_ns": stages["readback"],
            **blob(marker.encode("utf-8"))}
    fixture = {
        "schema": "medicion.f1.fixture/v1", "origin": "fixture", "face": face, "cell": cell,
        "assignment": spec, "stages": stages, "effect": {"ipc": ipc, "input": input_row,
                                                       "frame": frame, "note": note},
        "accounting": {"births": 1, "debits": 1, "refunds": 1, "issuer": "independent_accounting",
                       "binding": {"assignment_id": spec["assignment_id"], "face": face}},
        "headroom": {"available": 40 * 2**30, "floor": 32 * 2**30, "reservation": 8 * 2**30},
        "public": {"route": "mvctl capsule" if face == "cli" else "vp_capsule_call",
                   "registry_sha256": "0529f9d7f46b70c103f45a8f141df84dfa8a61e950be43ac2edff9c13b166b1c",
                   "request": request, "rpc_id": spec["rpc_id"]},
        "attachment": {k: binding[k] for k in ("attachment", "capsule_id", "surface", "incarnation", "session")},
        "guest_route": "mvctl guest" if face == "cli" else "vp_guest_call",
        "capture_route": "mvctl capture" if face == "cli" else "vp_capture_call",
    }
    public_reply(fixture, {"ok": True, "run": run_id, "capsule_id": binding["capsule_id"],
                           "surface_id": binding["launch_ref"], "core_route": "qemu-desk",
                           "operation": "open_desk"})
    _custody(fixture, offset, stop_delay=8 if cell == "g02_t20" else 0)
    return deepcopy(fixture)


def _custody(fixture, offset, *, stop_delay):
    spec = fixture["assignment"]
    binding = spec["binding"]
    reservation = fixture["headroom"]["reservation"]
    inventory = [{"boot": binding["boot"], "pid": 42, "start_ticks": 101, "role": "qemu"}]
    census = {"issuer": "resource_census", "ns": offset + 33 + stop_delay, "binding": binding, "complete": True,
              "populated": 0, "inventory": inventory, "holders": {
                  key: [] for key in ("processes", "fds", "threads", "mappings", "sockets", "runtime", "overlay")}}
    fixture["custody"] = {"census": census, "records": {}, "drain_deadline_ns": offset + 37 + stop_delay}
    records = fixture["custody"]["records"]
    prior = None

    def add(name, kind, ns, **fields):
        nonlocal prior
        records[name] = row = {"kind": kind, "binding": binding, "ns": offset + ns,
                               "previous_sha256": prior, **fields}
        prior = digest(row)
        return prior

    add("LIVE_LINES.jsonl:START", "START", 15, entry="vm-desk:notepad-vm", profile="notepad-vm")
    add("grant.json", "grant", 15, ram_reservation_bytes=reservation)
    add("attempt.json", "attempt", 15, request_sha256=spec["request_sha256"])
    intent_sha = add("launch-intent.json", "vp.desk_launch_intent_receipt/v1", 16,
                     launch_token="fixture-launch-token")
    payload = {"inventory": inventory, "launch_ns": offset + 17}
    add("launch.json", "vp.desk_launch_receipt/v1", 17, launch_token="fixture-launch-token",
        intent_sha256=intent_sha, id="launch-evidence-id", inventory=inventory, evidence_sha256=digest(payload))
    add("terminal-open.json", "terminal-open", 18, launch_id="launch-evidence-id")
    add("launch.id", "launch.id", 18, id="launch-evidence-id")
    add("evidence_root/<launch id>.json", "launch-evidence", 18, id="launch-evidence-id", payload=payload)
    add("stop-request.json", "stop-request", 32 + stop_delay, operation="stop_desk",
        request_id="close-" + binding["run"], route=fixture["public"]["route"], public_op="stop",
        capsule_id=binding["capsule_id"])
    closure_sha = add("closure.json", "closure", 33 + stop_delay, census_sha256=digest(census))
    witness_sha = add("witness.json", "vp.reap_witness/v1", 34 + stop_delay, id="original-reap",
                      closure_sha256=closure_sha)
    release_sha = add("release.json", "vp.slot_release_receipt/v1", 35 + stop_delay, disposition="released",
                      release_basis="reap_witness", proof_ref={"id": "original-reap", "sha256": witness_sha},
                      refunded_bytes=reservation)
    add("LIVE_LINES.jsonl:END", "END", 36 + stop_delay, rc=0)
    add("terminal-stop.json", "terminal-stop", 37 + stop_delay, release_sha256=release_sha)


def rechain(fixture, *, bind_intent=False, forged_link=None):
    """Seal constructed fixture rows after planting a semantic custody fault."""
    custody = fixture["custody"]
    records = custody["records"]
    if forged_link != "closure.json":
        records["closure.json"]["census_sha256"] = digest(custody["census"])
    previous = None
    for name in records:
        row = records[name]
        row["previous_sha256"] = previous
        if name == "launch.json" and bind_intent:
            row["intent_sha256"] = digest(records["launch-intent.json"])
        elif name == "witness.json" and name != forged_link:
            row["closure_sha256"] = digest(records["closure.json"])
        elif name == "release.json":
            row["proof_ref"]["sha256"] = digest(records["witness.json"])
        elif name == "terminal-stop.json":
            row["release_sha256"] = digest(records["release.json"])
        previous = digest(row)


def below_floor(face, *, index=0, offset=0):
    fixture = qualified(face, index=index, offset=offset)
    refusal(fixture, "CAPACITY_BELOW_FLOOR")
    fixture.update(stages={"refusal": offset + 17}, custody=None)
    fixture["headroom"]["available"] = 41_299_390_464 if face == "cli" else 41_287_008_256
    fixture["accounting"].update(births=0, debits=0, refunds=0)
    return fixture


def replay_attempts(fixture):
    counters = {"births": 1, "debits": 1, "refunds": 1}
    request = fixture["public"]["request"]
    changed = deepcopy(request)
    changed["args"]["mode"] = "human"
    fixture["replay"] = [
        {"request_id": request["request_id"], "request": request, "result": "stored",
         "before": counters.copy(), "after": counters.copy()},
        {"request_id": request["request_id"], "request": request, "result": "UNCERTAIN_OUTCOME",
         "before": counters.copy(), "after": counters.copy()},
        {"request_id": request["request_id"], "request": changed, "result": "REQUEST_ID_CONFLICT",
         "before": counters.copy(), "after": counters.copy()},
    ]


def sdk_fixture(face, *, reused=False):
    request = {"schema": "vp.control.req/v1", "request_id": "sdk-" + face}
    response = {"schema": "vp.control.reply/v1", "request_id": request["request_id"], "ok": True}
    frame = encode(response) + b"\n"
    event = encode({"schema": "event", "request_id": request["request_id"]}) + b"\n"
    shared = {"issuer": "sdk_transcript_reader", "clock": "fixture-monotonic", "session": "sdk-" + face}
    ticks = {"start": 10, "connected": 11, "hello": 12, "sent": 13, "reply": 15,
             "frame": 16, "decoded": 17, "timeout": 17}
    if reused:
        del ticks["connected"], ticks["hello"]
    return {
        "schema": "medicion.f1.fixture/v1", "origin": "fixture", "cell": "sdk", "face": face,
        "transport_spec": {**shared, "connection": "reused" if reused else "cold",
                           "request_id": request["request_id"], "request_sha256": digest(request),
                           "effective_reply_sha256": digest(response),
                           "frame_cap_bytes": len(frame), "deadline_ns": 17},
        "trace": {**shared, "ticks": ticks, "request_hex": encode(request).hex(),
                  "frames_hex": [event.hex(), frame.hex()]},
    }


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_admission_positive_and_preflight(face):
    positive = run(qualified(face))
    assert (positive.disposition, positive.births, positive.debits) == ("verified", 1, 1)
    assert (positive.offer_to_usable_ns, positive.offer_lag_ns, positive.dispatch_to_usable_ns) == (20, 2, 16)
    preflight = run(below_floor(face))
    assert (preflight.disposition, preflight.reason) == ("refused", "CAPACITY_BELOW_FLOOR")
    assert (preflight.births, preflight.debits, preflight.refunded_bytes, preflight.effect_credit) == (0, 0, 0, 0)
    assert preflight.offer_lag_ns is preflight.offer_to_usable_ns is None
    assert preflight.time_to_refusal_ns == 7


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("bad", ("birth", "debit", "at_floor"))
def test_preflight_bad_accounting_or_boundary_is_rejected(face, bad):
    fixture = below_floor(face)
    if bad == "at_floor":
        fixture["headroom"]["available"] = fixture["headroom"]["floor"] + fixture["headroom"]["reservation"]
    else:
        fixture["accounting"][bad + "s"] = 1
    with pytest.raises(FixtureError, match="preflight_side_effect_or_invalid_refusal"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_same_request_replay_and_changed_arguments(face):
    fixture = qualified(face)
    replay_attempts(fixture)
    assert run(fixture) == run(fixture)
    fixture["replay"][-1]["result"] = "stored"
    with pytest.raises(FixtureError, match="request_conflict_not_refused"):
        run(fixture)
    replay_attempts(fixture)
    fixture["replay"][0]["after"]["births"] = 2
    with pytest.raises(FixtureError, match="replay_accounting_changed"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("save", ("witnessed", "null", "missing"))
def test_timeout_keeps_original_run_custody_and_deadline(face, save):
    fixture = qualified(face)
    if face == "cli":
        fixture["public"].update(returncode=None, stdout_hex=None)
    else:
        fixture["public"]["response_hex"] = None
    fixture["stages"]["timeout"] = fixture["assignment"]["deadline_ns"]
    if save == "null":
        fixture["stages"]["save"] = None
    elif save == "missing":
        del fixture["stages"]["save"]
    result = run(fixture)
    assert (result.disposition, result.offer_to_usable_ns) == ("timeout", None)
    assert result.retired and result.refunded_bytes == 8 * 2**30
    fixture["stages"]["timeout"] -= 1
    with pytest.raises(FixtureError, match="timeout_before_deadline"):
        run(fixture)


@pytest.mark.parametrize("stage", ("guest_ready", *adapter.EFFECT_STAGES))
def test_timeout_stop_must_follow_witnessed_interaction(stage):
    fixture = qualified("cli")
    fixture["public"].update(returncode=None, stdout_hex=None)
    fixture["stages"].update(timeout=30, save=None)
    fixture["stages"][stage] = 33
    result = run(fixture)
    assert (result.disposition, result.retired, result.retirement_reason) == ("timeout", False, "stop_mismatch")
    assert result.refunded_bytes == 0 and result.held_bytes == 8 * 2**30


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_post_stop_frame_and_readback_cannot_credit_effect_or_refund(face):
    fixture = qualified(face)
    fixture["assignment"]["deadline_ns"] = 40
    fixture["stages"]["frame"] = fixture["effect"]["frame"]["observed_ns"] = 38
    fixture["stages"]["readback"] = fixture["effect"]["note"]["observed_ns"] = 39
    result = run(fixture)
    assert (result.disposition, result.reason, result.effect_credit) == ("incorrect_effect", "stop_mismatch", 0)
    assert result.offer_to_usable_ns is None and not result.retired
    assert (result.retirement_reason, result.refunded_bytes, result.held_bytes) == (
        "stop_mismatch", 0, 8 * 2**30,
    )


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("ready", ("null", "missing"))
def test_boot_timeout_can_retire_before_guest_ready(face, ready):
    fixture = qualified(face)
    if face == "cli":
        fixture["public"].update(returncode=None, stdout_hex=None)
    else:
        fixture["public"]["response_hex"] = None
    fixture["stages"].update(timeout=30, guest_ready=None, save=None)
    if ready == "missing":
        del fixture["stages"]["guest_ready"]
    contradictory = run(fixture)
    assert contradictory.retirement_reason == "effect_without_guest_ready"
    assert not contradictory.retired and contradictory.held_bytes == 8 * 2**30
    for stage in adapter.EFFECT_STAGES:
        fixture["stages"].pop(stage, None)
    clean = run(fixture)
    assert (clean.disposition, clean.retired, clean.retirement_reason, clean.effect_credit) == (
        "timeout", True, None, 0,
    )
    assert clean.refunded_bytes == 8 * 2**30


@pytest.mark.parametrize("variant,reason", [
    ("custody", "retirement_receipts_missing"), ("records", "custody_chain_incomplete"),
    ("record", "custody_record_incomplete"), ("field", "custody_record_incomplete"),
    ("missing_stop", "custody_chain_incomplete"),
    ("census", "resource_census_incomplete"), ("holders", "resource_census_incomplete"),
    ("drain", "invalid_drain_deadline"),
])
def test_malformed_custody_holds_grant_with_domain_reason(variant, reason):
    fixture = qualified("cli")
    custody = fixture["custody"]
    if variant == "custody":
        fixture["custody"] = []
    elif variant == "records":
        del custody["records"]
    elif variant == "record":
        custody["records"]["witness.json"] = []
    elif variant == "field":
        del custody["records"]["stop-request.json"]["route"]
    elif variant == "missing_stop":
        del custody["records"]["stop-request.json"]
    elif variant == "census":
        del custody["census"]
    elif variant == "holders":
        custody["census"]["holders"] = []
    else:
        del custody["drain_deadline_ns"]
    result = run(fixture)
    assert not result.retired and result.held_bytes == 8 * 2**30
    assert (result.refunded_bytes, result.retirement_reason) == (0, reason)
    if variant in ("custody", "records", "missing_stop", "field"):
        assert (result.effect_credit, result.reason) == (0, reason)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant,reason", [
    ("intent", "original_grant_mismatch"), ("evidence", "launch_evidence_mismatch"),
    ("complete", "resource_census_incomplete"), ("proof", "release_proof_mismatch"),
    ("end", "original_refund_mismatch"), ("release", "original_refund_mismatch"),
])
def test_retirement_requires_bound_receipts_and_complete_census(face, variant, reason):
    fixture = qualified(face, "retirement")
    records = fixture["custody"]["records"]
    if variant == "intent":
        records["launch.json"]["intent_sha256"] = digest("foreign intent")
    elif variant == "evidence":
        records["launch.json"]["evidence_sha256"] = digest("foreign launch evidence")
    elif variant == "complete":
        fixture["custody"]["census"]["complete"] = False
    elif variant == "proof":
        records["release.json"]["proof_ref"]["id"] = "foreign-reap"
    elif variant == "end":
        records["LIVE_LINES.jsonl:END"]["rc"] = 1
    rechain(fixture)
    if variant == "release":
        records["terminal-stop.json"]["release_sha256"] = digest("foreign release")
    result = run(fixture)
    assert (result.retired, result.retirement_reason, result.refunded_bytes, result.held_bytes) == (
        False, reason, 0, 8 * 2**30,
    )


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_scheduled_offer_without_dispatch_has_explicit_disposition(face):
    fixture = below_floor(face)
    fixture.update(public=None, stages={}, no_dispatch_reason="generator_stopped")
    result = run(fixture)
    assert (result.disposition, result.reason) == ("missed_dispatch", "generator_stopped")
    assert result.scheduled_ns == 10 and result.offer_lag_ns is None and result.effect_credit == 0
    fixture["stages"]["dispatch"] = 14
    with pytest.raises(FixtureError, match="missed_dispatch_unproven"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant", ("nonstring_reason", "custody"))
def test_missed_dispatch_needs_text_reason_and_no_custody(face, variant):
    fixture = below_floor(face)
    fixture.update(public=None, stages={}, no_dispatch_reason="generator_stopped")
    if variant == "nonstring_reason":
        fixture["no_dispatch_reason"] = True
    else:
        fixture["custody"] = qualified(face)["custody"]
    with pytest.raises(FixtureError, match="missed_dispatch_unproven"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_preflight_times_refusal_from_offer_without_dispatch(face):
    fixture = below_floor(face)
    fixture["stages"]["offered"] = 12
    actual = run(fixture)
    assert (actual.disposition, actual.offer_lag_ns, actual.time_to_refusal_ns) == ("refused", 2, 7)
    assert (actual.births, actual.debits, actual.effect_credit) == (0, 0, 0)
    fixture["stages"]["offered"] = 18
    with pytest.raises(FixtureError, match="refusal_clock_order"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("code", ("DESK_STALE_OPEN", "DESK_GUARDIAN_POLICY_MISMATCH"))
def test_product_refusal_times_and_binds_original_run(face, code):
    fixture = qualified(face)
    refusal(fixture, code, run_id=fixture["assignment"]["binding"]["run"])
    fixture["stages"]["refusal"] = 22
    del fixture["stages"]["save"]
    result = run(fixture)
    assert (result.disposition, result.reason, result.time_to_refusal_ns) == ("refused", code, 12)
    assert result.effect_credit == 0 and result.retired and result.refunded_bytes == 8 * 2**30
    for wrong_run in (None, "foreign"):
        refusal(fixture, code, run_id=wrong_run)
        with pytest.raises(FixtureError, match="refusal_run_mismatch"):
            run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_unspawned_product_refusal_cannot_claim_a_run(face):
    fixture = below_floor(face)
    refusal(fixture, "DESK_GUARDIAN_POLICY_MISMATCH")
    result = run(fixture)
    assert (result.disposition, result.time_to_refusal_ns, result.debits) == ("refused", 7, 0)
    refusal(fixture, "DESK_GUARDIAN_POLICY_MISMATCH", run_id=fixture["assignment"]["binding"]["run"])
    with pytest.raises(FixtureError, match="refusal_run_mismatch"):
        run(fixture)


@pytest.mark.parametrize("face,field,reason", [
    ("cli", "returncode", "contradictory_public_reply"), ("cli", "route", "wrong_public_route"),
    ("mcp", "route", "wrong_public_route"), ("cli", "registry_sha256", "wrong_public_route"),
    ("mcp", "registry_sha256", "wrong_public_route"), ("cli", "core_route", "wrong_core_route"),
    ("mcp", "core_route", "wrong_core_route"), ("cli", "operation", "wrong_core_route"),
    ("mcp", "operation", "wrong_core_route"),
])
def test_open_reply_requires_route_status_and_binding(face, field, reason):
    fixture = qualified(face)
    if field in ("returncode", "route", "registry_sha256"):
        fixture["public"][field] = 1 if field == "returncode" else "foreign"
    else:
        binding = fixture["assignment"]["binding"]
        reply = {"ok": True, "run": binding["run"], "capsule_id": binding["capsule_id"],
                 "surface_id": binding["launch_ref"], "core_route": "qemu-desk", "operation": "open_desk"}
        reply[field] = "foreign"
        public_reply(fixture, reply)
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("code", (None, ""))
@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_refusal_requires_nonempty_code(face, code):
    fixture = below_floor(face)
    refusal(fixture, code)
    with pytest.raises(FixtureError, match="unbound_refusal"):
        run(fixture)


@pytest.mark.parametrize("code", ("CAPACITY_BELOW_FLOOR", None))
def test_cli_refusal_cannot_report_success(code):
    fixture = below_floor("cli")
    refusal(fixture, code)
    fixture["public"]["returncode"] = 0
    with pytest.raises(FixtureError, match="contradictory_public_reply"):
        run(fixture)


@pytest.mark.parametrize("field,value", [
    ("session", ""), ("session", None), ("agent", ""), ("agent", None),
])
def test_offer_requires_bound_session_and_agent(field, value):
    fixture = qualified("mcp")
    spec = fixture["assignment"]
    request = fixture["public"]["request"]
    spec[field] = request[field] = value
    spec["request_sha256"] = digest(request)
    fixture["custody"]["records"]["attempt.json"]["request_sha256"] = spec["request_sha256"]
    if field == "session":
        spec["binding"]["session"] = fixture["attachment"]["session"] = value
    rechain(fixture)
    with pytest.raises(FixtureError, match="invalid_assignment"):
        run(fixture)


@pytest.mark.parametrize("rpc_id", (None, "", False, 1.0, 0, "valid"))
def test_mcp_rpc_id_is_nonempty_string_or_integer(rpc_id):
    fixture = qualified("mcp")
    fixture["assignment"]["rpc_id"] = fixture["public"]["rpc_id"] = rpc_id
    response = json.loads(bytes.fromhex(fixture["public"]["response_hex"]))
    response["id"] = rpc_id
    fixture["public"]["response_hex"] = encode(response).hex()
    if type(rpc_id) is int or (type(rpc_id) is str and rpc_id):
        assert run(fixture).effect_credit == 1
    else:
        with pytest.raises(FixtureError, match="mcp_correlation_mismatch"):
            run(fixture)


def test_cli_transport_failure_and_mcp_jsonrpc_error_remain_distinct():
    cli, mcp = qualified("cli"), qualified("mcp")
    cli["public"].update(returncode=2, stdout_hex=None)
    mcp["public"]["response_hex"] = encode({"jsonrpc": "2.0", "id": mcp["public"]["rpc_id"],
                                            "error": {"code": -32603}}).hex()
    assert run(cli).reason == "cli_transport_failure"
    assert run(mcp).reason == "jsonrpc_error"


def test_replay_checks_external_pin_and_foreign_face():
    fixture = qualified("cli")
    encoded, seal = sealed(fixture)
    with pytest.raises(FixtureError, match="fixture_seal_mismatch"):
        adapter.replay_fixture("admission", "cli", encoded + b" ", expected_sha256=seal)
    with pytest.raises(FixtureError, match="fixture_registration_mismatch"):
        adapter.replay_fixture("admission", "mcp", encoded, expected_sha256=seal)
    fixture["origin"] = "live"
    with pytest.raises(FixtureError, match="fixture_registration_mismatch"):
        run(fixture)


@pytest.mark.parametrize("field,reason", [("id", "mcp_correlation_mismatch"),
                                          ("isError", "mcp_error_flag_mismatch"),
                                          ("refusal", "unbound_refusal")])
def test_mcp_checks_wrapper_fields(field, reason):
    fixture = below_floor("mcp")
    response = json.loads(bytes.fromhex(fixture["public"]["response_hex"]))
    if field == "id":
        response["id"] = "foreign"
    elif field == "isError":
        response["result"]["isError"] = False
    else:
        response["result"]["_meta"]["viewpoint/r34_refusal"]["code"] = "foreign"
    fixture["public"]["response_hex"] = encode(response).hex()
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("reused", (False, True))
def test_sdk_correlated_roundtrip_and_same_transcript_control(face, reused):
    fixture = sdk_fixture(face, reused=reused)
    result = run(fixture)
    assert result["verified"] and result["roundtrip_ns"] == 7
    assert sum(result["spans"].values()) == 7
    assert ("start_to_connected_ns" in result["spans"]) is not reused
    assert run(deepcopy(fixture)) == result


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant", ("drop", "oversize", "incomplete"))
def test_sdk_separates_reply_loss_and_framing(face, variant):
    fixture = sdk_fixture(face)
    frames = fixture["trace"]["frames_hex"]
    if variant == "drop":
        frames.pop()
        assert run(fixture)["reason"] == "reply_timeout_unresolved"
    elif variant == "oversize":
        frames[-1] = (bytes.fromhex(frames[-1])[:-1] + b" \n").hex()
        assert run(fixture) == {"verified": False, "reason": "oversize_frame",
                                "frame_bytes": fixture["transport_spec"]["frame_cap_bytes"] + 1}
    else:
        frames[-1] = bytes.fromhex(frames[-1])[:-1].hex()
        with pytest.raises(FixtureError, match="incomplete_sdk_frame"):
            run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant", ("incomplete", "invalid_json", "oversize", "duplicate"))
def test_sdk_validates_frames_after_correlated_reply(face, variant):
    fixture = sdk_fixture(face)
    frames = fixture["trace"]["frames_hex"]
    if variant == "oversize":
        frames.append((b"x" * fixture["transport_spec"]["frame_cap_bytes"] + b"\n").hex())
        assert run(fixture)["reason"] == "oversize_frame"
    else:
        tail, reason = {
            "incomplete": (b"not-json-and-no-newline".hex(), "incomplete_sdk_frame"),
            "invalid_json": (b"not-json\n".hex(), "invalid_json"),
            "duplicate": (frames[-1], "duplicate_sdk_reply"),
        }[variant]
        frames.append(tail)
        with pytest.raises(FixtureError, match=reason):
            run(fixture)


@pytest.mark.parametrize("field,reason", [("clock", "invalid monotonic tick"),
                                         ("session", "invalid_transport_session")])
def test_sdk_requires_nonempty_transport_identity(field, reason):
    fixture = sdk_fixture("cli")
    fixture["transport_spec"][field] = fixture["trace"][field] = ""
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("variant,reason", [
    ("missing_request_id", "invalid_transport_request_id"),
    ("mapping_frames", "invalid_sdk_frames"),
    ("nonstring_frame", "invalid_sdk_frames"),
    ("deadline", "sdk_deadline_exceeded"),
    ("reply_digest", "sdk_effective_reply_mismatch"),
])
def test_sdk_requires_bounded_correlated_framing(face, variant, reason):
    fixture = sdk_fixture(face)
    spec, trace = fixture["transport_spec"], fixture["trace"]
    if variant == "missing_request_id":
        request = {"schema": "vp.control.req/v1", "request_id": None}
        reply = {"schema": "vp.control.reply/v1", "ok": True}
        spec.update(request_id=None, request_sha256=digest(request), effective_reply_sha256=digest(reply))
        trace.update(request_hex=encode(request).hex(), frames_hex=[(encode(reply) + b"\n").hex()])
    elif variant == "mapping_frames":
        trace["frames_hex"] = {trace["frames_hex"][-1]: 1}
    elif variant == "nonstring_frame":
        trace["frames_hex"].append(None)
    elif variant == "deadline":
        spec["deadline_ns"] = trace["ticks"]["decoded"] - 1
    else:
        spec["effective_reply_sha256"] = digest("foreign reply")
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


FIXTURE_ROOT = Path(__file__).resolve().parents[3] / "fixtures/units/COV-C2-F1"


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_reopen_pinned_disk_fixture(face):
    manifest = json.loads((FIXTURE_ROOT / "fixture_receipts.json").read_bytes())
    assert manifest["schema"] == "medicion.f1.fixture-receipts/v1"
    assert manifest["origin"] == "fixture"
    receipt = manifest["receipts"][face]
    assert receipt["artifact"] == f"fixtures/{face}.json"
    encoded = (FIXTURE_ROOT / receipt["artifact"]).read_bytes()
    actual = adapter.replay_fixture(manifest["cell"], face, encoded, expected_sha256=receipt["sha256"])
    assert asdict(actual) == receipt["expected"]
    fixture = json.loads(encoded)
    note = fixture["effect"]["note"]
    records = fixture["custody"]["records"]
    assert sha256(bytes.fromhex(note["bytes_hex"])).hexdigest() == receipt["note_sha256"]
    assert digest(records["witness.json"]) == receipt["reap_witness_sha256"]
    assert digest(records["release.json"]) == receipt["release_sha256"]
    with pytest.raises(FixtureError, match="fixture_seal_mismatch"):
        adapter.replay_fixture(manifest["cell"], face, encoded + b" ", expected_sha256=receipt["sha256"])


def test_report_preserves_historical_cedar_release_digest():
    cedar, = (line for line in (FIXTURE_ROOT / "REPORT.md").read_text().splitlines()
              if line.startswith("| MCP") and "ATALAYA CEDAR" in line)
    assert "Release `edec50117bc7d2fb2aff58485b9fd37f234e9a432eec5f1e40fb3cfbc7577f3e`." in cedar


def test_report_reconciles_first_fix_mutant_count():
    report = (FIXTURE_ROOT / "REPORT.md").read_text()
    assert "The first fix round killed 13 weakened rules [MEASURED]" in report
    assert "Fix round 1 recorded 147 passed" in report


def non_open_reply(fixture, outcome):
    if outcome == "timeout":
        if fixture["face"] == "cli":
            fixture["public"].update(returncode=None, stdout_hex=None)
        else:
            fixture["public"]["response_hex"] = None
        fixture["stages"]["timeout"] = fixture["assignment"]["deadline_ns"]
    else:
        run_id = fixture["assignment"]["binding"]["run"] if fixture["accounting"]["debits"] else None
        refusal(fixture, "DESK_STALE_OPEN" if outcome == "refused" else "UNCERTAIN_OUTCOME",
                run_id=run_id)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("outcome", ("timeout", "refused", "unresolved"))
@pytest.mark.parametrize("fault,reason", [
    ("headroom", "opened_without_valid_admission"),
    ("missing_dispatch", "dispatch_missing"),
    ("late_dispatch", "open_clock_order"),
])
def test_charged_non_open_requires_admission(face, outcome, fault, reason):
    fixture = qualified(face)
    fixture["stages"]["refusal"] = 22
    non_open_reply(fixture, outcome)
    if fault == "headroom":
        fixture["headroom"]["available"] = 0
    elif fault == "missing_dispatch":
        del fixture["stages"]["offered"], fixture["stages"]["dispatch"]
    else:
        fixture["stages"]["dispatch"] = fixture["stages"]["admission"] + 1
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("delta", (-1, 0, 1))
def test_charged_refusal_must_arrive_by_stop(face, delta):
    fixture = qualified(face)
    non_open_reply(fixture, "refused")
    stop_ns = fixture["custody"]["records"]["stop-request.json"]["ns"]
    fixture["stages"]["refusal"] = stop_ns + delta
    result = run(fixture)
    assert result.disposition == "refused" and result.effect_credit == 0
    if delta > 0:
        assert (result.retired, result.retirement_reason, result.refunded_bytes,
                result.held_bytes) == (False, "refusal_after_stop", 0, 8 * 2**30)
    else:
        assert result.retired and result.refunded_bytes == 8 * 2**30


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("transport", ("timeout", "unresolved", "error"))
def test_unspawned_offer_can_record_offer_without_dispatch(face, transport):
    fixture = below_floor(face)
    fixture["stages"] = {"offered": 12}
    if transport != "error":
        non_open_reply(fixture, transport)
        reason = "reply_missing" if transport == "timeout" else "UNCERTAIN_OUTCOME"
    elif face == "cli":
        fixture["public"].update(returncode=2, stdout_hex=None)
        reason = "cli_transport_failure"
    else:
        fixture["public"]["response_hex"] = encode({
            "jsonrpc": "2.0", "id": fixture["public"]["rpc_id"], "error": {"code": -32603},
        }).hex()
        reason = "jsonrpc_error"
    result = run(fixture)
    assert (result.disposition, result.reason, result.offer_lag_ns) == (
        "timeout" if transport == "timeout" else "unresolved", reason, 2,
    )
    assert result.births == result.debits == result.refunded_bytes == result.effect_credit == 0


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("charged", (False, True))
def test_uncertain_outcome_binds_run(face, charged):
    fixture = qualified(face) if charged else below_floor(face)
    non_open_reply(fixture, "unresolved")
    result = run(fixture)
    assert (result.disposition, result.reason, result.retired) == ("unresolved", "UNCERTAIN_OUTCOME", charged)
    wrong_run = None if charged else fixture["assignment"]["binding"]["run"]
    for run_id in (wrong_run, "foreign-run"):
        refusal(fixture, "UNCERTAIN_OUTCOME", run_id=run_id)
        with pytest.raises(FixtureError, match="refusal_run_mismatch"):
            run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("fault,reason", [
    ("mapping", "invalid_replay"), ("entry", "invalid_replay"),
    ("foreign_id", "foreign_replay"), ("foreign_request", "foreign_replay"),
    ("second_effect", "duplicate_request_effect"),
])
def test_replay_checks_shape_and_identity(face, fault, reason):
    fixture = qualified(face)
    replay_attempts(fixture)
    attempt = fixture["replay"][0]
    if fault == "mapping":
        fixture["replay"] = {}
    elif fault == "entry":
        fixture["replay"] = [[]]
    elif fault == "foreign_id":
        attempt["request_id"] = "foreign"
    elif fault == "foreign_request":
        attempt["request"] = {**attempt["request"], "request_id": "foreign"}
    else:
        attempt["result"] = "opened"
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("fault,reason", [
    ("args", "public_request_mismatch"), ("digest", "public_request_mismatch"),
    ("success_refusal", "contradictory_public_reply"), ("headroom", "opened_without_valid_admission"),
    ("attachment", "public_desk_binding_mismatch"), ("guest_route", "effect_route_or_request_mismatch"),
    ("capture_route", "effect_route_or_request_mismatch"),
    ("profile", "assignment_route_mismatch"), ("route", "assignment_route_mismatch"),
    ("capsule_id", "public_desk_binding_mismatch"), ("surface_id", "public_desk_binding_mismatch"),
    ("action_id", "effect_route_or_request_mismatch"),
    ("frame_request_id", "effect_route_or_request_mismatch"),
])
def test_open_requires_registered_evidence(face, fault, reason):
    fixture = qualified(face)
    spec = fixture["assignment"]
    if fault == "args":
        request = fixture["public"]["request"]
        request["args"]["mode"] = "human"
        spec["request_sha256"] = digest(request)
    elif fault == "digest":
        spec["request_sha256"] = digest("foreign request")
    elif fault in ("success_refusal", "capsule_id", "surface_id"):
        binding = spec["binding"]
        reply = {
            "ok": True, "run": binding["run"], "capsule_id": binding["capsule_id"],
            "surface_id": binding["launch_ref"], "core_route": "qemu-desk", "operation": "open_desk",
        }
        if fault == "success_refusal":
            public_reply(fixture, reply, refusal={"code": "DESK_STALE_OPEN"})
        else:
            public_reply(fixture, {**reply, fault: "foreign"})
    elif fault == "headroom":
        fixture["headroom"]["available"] -= 1
    elif fault in ("profile", "route"):
        spec[fault] = "foreign"
    elif fault in ("action_id", "frame_request_id"):
        spec[fault] = spec["request_id"]
        if fault == "action_id":
            fixture["effect"]["input"]["proposal"] = spec[fault]
            fixture["effect"]["input"]["delivery_id"] = spec[fault]
            fixture["effect"]["note"]["action_id"] = spec[fault]
        else:
            fixture["effect"]["frame"]["request_id"] = spec[fault]
    else:
        fixture[fault] = "foreign"
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("record,field,value,reason", [
    ("grant.json", "ram_reservation_bytes", 1, "original_grant_mismatch"),
    ("attempt.json", "request_sha256", digest("foreign request"), "original_grant_mismatch"),
    ("launch.json", "id", "foreign-launch", "launch_evidence_mismatch"),
    ("stop-request.json", "request_id", True, "stop_mismatch"),
    ("LIVE_LINES.jsonl:START", "profile", "foreign", "original_grant_mismatch"),
    ("LIVE_LINES.jsonl:START", "entry", "foreign", "original_grant_mismatch"),
    ("census", "inventory", [], "resource_census_incomplete"),
    ("census", "ns", 34, "resource_census_incomplete"),
    ("release.json", "disposition", "held", "original_refund_mismatch"),
    ("release.json", "release_basis", "unbound", "original_refund_mismatch"),
    ("accounting", "refunds", 0, "refund_census_mismatch"),
])
def test_retirement_rejects_mismatched_join(face, record, field, value, reason):
    fixture = qualified(face, "retirement")
    custody = fixture["custody"]
    row = fixture["accounting"] if record == "accounting" else (
        custody["census"] if record == "census" else custody["records"][record]
    )
    row[field] = value
    rechain(fixture, bind_intent=True)
    result = run(fixture)
    assert (result.retired, result.retirement_reason, result.refunded_bytes, result.held_bytes) == (
        False, reason, 0, 8 * 2**30,
    )


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("fault,reason", [
    ("token", "original_grant_mismatch"), ("mapping", "launch_evidence_mismatch"),
    ("empty", "launch_evidence_mismatch"), ("entry", "launch_evidence_mismatch"),
    ("boot", "launch_evidence_mismatch"), ("pid", "launch_evidence_mismatch"),
    ("start_ticks", "launch_evidence_mismatch"),
])
def test_resealed_custody_still_requires_typed_boot_evidence(face, fault, reason):
    fixture = qualified(face, "retirement")
    custody = fixture["custody"]
    records = custody["records"]
    launch = records["launch.json"]
    if fault == "token":
        intent = records["launch-intent.json"]
        intent["launch_token"] = launch["launch_token"] = True
        launch["intent_sha256"] = digest(intent)
    else:
        item = launch["inventory"][0]
        inventory = {
            "mapping": item, "empty": [], "entry": [True],
            "boot": [{**item, "boot": "foreign-boot"}],
            "pid": [{**item, "pid": True}], "start_ticks": [{**item, "start_ticks": 101.5}],
        }[fault]
        payload = records["evidence_root/<launch id>.json"]["payload"]
        launch["inventory"] = payload["inventory"] = custody["census"]["inventory"] = inventory
        launch["evidence_sha256"] = digest(payload)
    rechain(fixture)
    result = run(fixture)
    assert (result.retired, result.retirement_reason, result.refunded_bytes, result.held_bytes) == (
        False, reason, 0, 8 * 2**30,
    )


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("reused", (False, True))
@pytest.mark.parametrize("fault,reason", [
    ("digest", "invalid_digest"), ("missing_tick", "sdk_clock_order"),
    ("reordered_tick", "sdk_clock_order"),
])
def test_sdk_oversize_requires_valid_presend_evidence(face, reused, fault, reason):
    fixture = sdk_fixture(face, reused=reused)
    spec, trace = fixture["transport_spec"], fixture["trace"]
    trace["frames_hex"] = [(b"x" * (spec["frame_cap_bytes"] + 1)).hex()]
    assert run(fixture)["reason"] == "oversize_frame"
    if fault == "digest":
        spec["effective_reply_sha256"] = "not-a-digest"
    elif fault == "missing_tick":
        trace["ticks"] = {"start": 10}
    else:
        trace["ticks"]["sent"] = 9
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("field,value", [
    ("argv", []), ("argv", "inspect"), ("argv", [1]), ("scope", ""), ("scope", "   "),
])
def test_refusal_next_command_requires_argv_and_scope(face, field, value):
    fixture = below_floor(face)
    code = "CAPACITY_BELOW_FLOOR"
    command = {"argv": ["mvctl", "capsule"], "scope": "fixture"}
    metadata = {"code": code, "reason": "registered refusal fixture", "run": None,
                "retry_after": None, "retry_on": None, "next_command": command}
    reply = {"ok": False, "code": code}
    public_reply(fixture, reply, refusal=metadata)
    assert run(fixture).reason == code
    command[field] = value
    public_reply(fixture, reply, refusal=metadata)
    with pytest.raises(FixtureError, match="invalid_refusal_command"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("field,value,reason", [
    ("route", "foreign", "stop_mismatch"), ("public_op", "add", "stop_mismatch"),
    ("capsule_id", "foreign", "stop_mismatch"), ("operation", "open_desk", "stop_mismatch"),
    ("request_id", None, "stop_mismatch"), ("binding", {}, "stale_invocation"),
    ("kind", "other", "custody_chain_mismatch"), ("previous_sha256", None, "custody_chain_mismatch"),
    ("ns", 39, "custody_order"), ("ns", 39, "custody_chain_mismatch"),
])
def test_stop_evidence_gates_effect_credit(face, field, value, reason):
    fixture = qualified(face)
    assert run(fixture).effect_credit == 1
    records = fixture["custody"]["records"]
    if field == "ns":
        fixture["assignment"]["deadline_ns"] = 40
        fixture["stages"]["frame"] = fixture["effect"]["frame"]["observed_ns"] = 36
        fixture["stages"]["readback"] = fixture["effect"]["note"]["observed_ns"] = 38
    if field == "request_id":
        value = fixture["assignment"]["request_id"]
    records["stop-request.json"][field] = value
    if field != "previous_sha256" and (field != "ns" or reason == "custody_order"):
        rechain(fixture)
    result = run(fixture)
    assert (result.disposition, result.reason, result.effect_credit, result.offer_to_usable_ns) == (
        "incorrect_effect", reason, 0, None,
    )
    assert not result.retired and result.held_bytes == fixture["headroom"]["reservation"]


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("fault", ("launch_ns", "start_ns"))
def test_resealed_custody_requires_launch_stage_join(face, fault):
    fixture = qualified(face)
    records = fixture["custody"]["records"]
    if fault == "launch_ns":
        payload = records["evidence_root/<launch id>.json"]["payload"]
        payload["launch_ns"] += 1
        records["launch.json"]["evidence_sha256"] = digest(payload)
    else:
        for name in ("LIVE_LINES.jsonl:START", "grant.json", "attempt.json"):
            records[name]["ns"] += 1
    rechain(fixture, bind_intent=True)
    result = run(fixture)
    assert not result.retired and result.retirement_reason == "launch_evidence_mismatch"


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("record,field", [
    ("closure.json", "census_sha256"), ("witness.json", "closure_sha256"),
])
def test_resealed_retirement_requires_semantic_digest_links(face, record, field):
    fixture = qualified(face)
    fixture["custody"]["records"][record][field] = digest("foreign operand")
    rechain(fixture, forged_link=record)
    result = run(fixture)
    assert (result.effect_credit, result.retired, result.retirement_reason) == (
        1, False, "release_proof_mismatch",
    )


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("record,value", [
    ("launch", ""), ("launch", None), ("launch", True),
    ("witness", ""), ("witness", "   "), ("witness", None),
])
def test_resealed_retirement_requires_opaque_ids(face, record, value):
    fixture = qualified(face)
    records = fixture["custody"]["records"]
    if record == "launch":
        for name in ("launch.json", "launch.id", "evidence_root/<launch id>.json"):
            records[name]["id"] = value
        records["terminal-open.json"]["launch_id"] = value
    else:
        records["witness.json"]["id"] = value
        records["release.json"]["proof_ref"]["id"] = value
    rechain(fixture)
    result = run(fixture)
    reason = "launch_evidence_mismatch" if record == "launch" else "release_proof_mismatch"
    assert (result.retired, result.refunded_bytes, result.retirement_reason) == (False, 0, reason)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("stage", ("connected", "hello"))
def test_reused_sdk_session_cannot_claim_setup(face, stage):
    fixture = sdk_fixture(face, reused=True)
    assert run(fixture)["verified"]
    fixture["trace"]["ticks"][stage] = fixture["trace"]["ticks"]["start"]
    with pytest.raises(FixtureError, match="reused_session_setup"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_timeout_must_follow_unspawned_offer(face):
    fixture = below_floor(face)
    non_open_reply(fixture, "timeout")
    fixture["stages"]["offered"] = 30
    assert run(fixture).offer_lag_ns == 20
    fixture["stages"]["offered"] = 99999
    with pytest.raises(FixtureError, match="timeout_clock_order"):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
def test_timeout_after_stop_holds_grant(face):
    fixture = qualified(face)
    non_open_reply(fixture, "timeout")
    fixture["stages"].update(timeout=32, save=None)
    assert run(fixture).retired
    fixture["stages"]["timeout"] = 99999
    result = run(fixture)
    assert (result.disposition, result.retired, result.refunded_bytes, result.retirement_reason) == (
        "timeout", False, 0, "timeout_after_stop",
    )


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("outcome", ("timeout", "refused", "unresolved"))
@pytest.mark.parametrize("ticks", [{"ipc": 0, "focus": 1}, {"ipc": 1}, {"ipc": 23, "focus": 22}])
def test_charged_non_open_effect_ticks_follow_readiness(face, outcome, ticks):
    fixture = qualified(face)
    fixture["stages"].update(refusal=22, save=None)
    non_open_reply(fixture, outcome)
    assert run(fixture).retired
    fixture["stages"].update(ticks)
    result = run(fixture)
    assert (result.disposition, result.retired, result.refunded_bytes, result.retirement_reason) == (
        outcome, False, 0, "stop_mismatch",
    )


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("outcome", ("missed_dispatch", "refused", "timeout", "unresolved"))
@pytest.mark.parametrize("ticks", [
    {"admission": 15, "spawn": 17, "guest_ready": 20, "save": 25, "readback": 30},
    {"spawn": 17}, {"readback": 30},
])
def test_uncharged_offer_rejects_lifecycle(face, outcome, ticks):
    fixture = below_floor(face)
    if outcome == "missed_dispatch":
        fixture.update(public=None, stages={}, no_dispatch_reason="generator_stopped")
    elif outcome == "refused":
        refusal(fixture, "DESK_GUARDIAN_POLICY_MISMATCH")
        fixture["stages"]["offered"] = 12
    else:
        non_open_reply(fixture, outcome)
    result = run(fixture)
    assert (result.disposition, result.births, result.debits) == (outcome, 0, 0)
    fixture["stages"].update(ticks)
    reason = "missed_dispatch_unproven" if outcome == "missed_dispatch" else "preflight_has_lifecycle"
    with pytest.raises(FixtureError, match=reason):
        run(fixture)


@pytest.mark.parametrize("face", ("cli", "mcp"))
@pytest.mark.parametrize("fault", ("digest", "refusal", "timeout"))
def test_missed_dispatch_requires_registered_request_and_no_outcome_ticks(face, fault):
    fixture = below_floor(face)
    fixture.update(public=None, stages={}, no_dispatch_reason="generator_stopped")
    if fault == "digest":
        fixture["assignment"]["request_sha256"] = "invalid"
    else:
        fixture["stages"][fault] = 30
    with pytest.raises(FixtureError, match="invalid_digest" if fault == "digest" else "missed_dispatch_unproven"):
        run(fixture)
