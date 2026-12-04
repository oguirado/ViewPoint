"""Reopen sealed F1 fixture bytes from CLI, MCP, or SDK transcripts.

Fixture receipts project B5 fields into a pinned offline evidence bundle. Its
external SHA-256 pin authenticates fixture bytes only. Installed signature and
kernel witness verification require a separately qualified reader.
"""

from dataclasses import replace

from engine.agent.f1_qemu_desk import (
    CELLS, EFFECT_STAGES, FACES, FixtureError, OfferResult, bound_observation, elapsed,
    fixture_digest, require, tick_chain, verify_control, verify_effect, verify_soak,
)
from engine.custody.archive import ArchiveError, _checked_digest, _digest, _integer, _parse
from engine.observation.stages import Tick, _opaque


FIXTURE_SCHEMA = "medicion.f1.fixture/v1"
REGISTRY_SHA256 = "0529f9d7f46b70c103f45a8f141df84dfa8a61e950be43ac2edff9c13b166b1c"
ROUTES = {"cli": ("mvctl capsule", "mvctl guest", "mvctl capture"),
          "mcp": ("vp_capsule_call", "vp_guest_call", "vp_capture_call")}
ADD = {"op": "add", "kind": "vm", "mode": "agent", "profile_id": "notepad-vm"}
OPEN_STAGES = ("offered", "dispatch", "admission", "spawn", "guest_ready")
SCOPE_HOLDERS = {"processes", "fds", "threads", "mappings", "sockets", "runtime", "overlay"}
STOP_CUSTODY = (
    ("LIVE_LINES.jsonl:START", "START", ("profile", "entry")),
    ("grant.json", "grant", ("ram_reservation_bytes",)),
    ("attempt.json", "attempt", ("request_sha256",)),
    ("launch-intent.json", "vp.desk_launch_intent_receipt/v1", ("launch_token",)),
    ("launch.json", "vp.desk_launch_receipt/v1",
     ("id", "launch_token", "intent_sha256", "evidence_sha256", "inventory")),
    ("terminal-open.json", "terminal-open", ("launch_id",)),
    ("launch.id", "launch.id", ("id",)),
    ("evidence_root/<launch id>.json", "launch-evidence", ("id", "payload")),
    ("stop-request.json", "stop-request", ("route", "public_op", "capsule_id", "operation", "request_id")),
    ("closure.json", "closure", ("census_sha256",)),
)
RETIREMENT_CUSTODY = (
    ("witness.json", "vp.reap_witness/v1", ("id", "closure_sha256")),
    ("release.json", "vp.slot_release_receipt/v1",
     ("disposition", "release_basis", "proof_ref", "refunded_bytes")),
    ("LIVE_LINES.jsonl:END", "END", ("rc",)),
    ("terminal-stop.json", "terminal-stop", ("release_sha256",)),
)
CUSTODY = (*STOP_CUSTODY, *RETIREMENT_CUSTODY)


def _mapping(value, reason):
    require(type(value) is dict, reason)
    return value


def _wire_result(face, public, spec):
    require(public["route"] == ROUTES[face][0] and
            public["registry_sha256"] == REGISTRY_SHA256, "wrong_public_route")
    request = public["request"]
    require(request["request_id"] == spec["request_id"] and
            request["schema"] == "vp.control.req/v1" and request["args"] == ADD and
            request["session"] == spec["session"] and request["agent"] == spec["agent"] and
            fixture_digest(request) == spec["request_sha256"], "public_request_mismatch")
    if face == "cli":
        if public["returncode"] is None and public["stdout_hex"] is None:
            return ("timeout", "reply_missing", None)
        require(type(public["returncode"]) is int, "invalid_cli_status")
        if public["stdout_hex"] is None:
            require(public["returncode"] != 0, "missing_cli_reply")
            return ("unresolved", "cli_transport_failure", None)
        reply = _mapping(_parse(bytes.fromhex(public["stdout_hex"])), "invalid_cli_reply")
        refusal = reply.get("refusal")
    else:
        rpc_id = spec.get("rpc_id")
        require(type(rpc_id) is int or (type(rpc_id) is str and rpc_id), "mcp_correlation_mismatch")
        require(type(public.get("rpc_id")) is type(rpc_id) and public["rpc_id"] == rpc_id,
                "mcp_correlation_mismatch")
        if public["response_hex"] is None:
            return ("timeout", "reply_missing", None)
        response = _mapping(_parse(bytes.fromhex(public["response_hex"])), "invalid_mcp_response")
        require(response["jsonrpc"] == "2.0" and type(response.get("id")) is type(rpc_id) and
                response["id"] == rpc_id,
                "mcp_correlation_mismatch")
        if "error" in response:
            require("result" not in response, "invalid_mcp_response")
            return ("unresolved", "jsonrpc_error", None)
        result = _mapping(response["result"], "invalid_mcp_result")
        content = result["content"]
        require(type(content) is list and len(content) == 1 and content[0]["type"] == "text",
                "invalid_mcp_content")
        reply = _mapping(_parse(content[0]["text"].encode("utf-8")), "invalid_mcp_reply")
        refusal = result.get("_meta", {}).get("viewpoint/r34_refusal")
        require(type(result["isError"]) is bool and result["isError"] is (reply["ok"] is False),
                "mcp_error_flag_mismatch")
    require(reply["schema"] == "vp.control.reply/v1" and reply["request_id"] == spec["request_id"]
            and type(reply["ok"]) is bool, "core_reply_correlation_mismatch")
    if reply["ok"]:
        require(refusal is None and (face != "cli" or public["returncode"] == 0),
                "contradictory_public_reply")
        require(reply["core_route"] == "qemu-desk" and reply["operation"] == "open_desk",
                "wrong_core_route")
        return ("opened", None, reply)
    require(face != "cli" or public["returncode"] != 0, "contradictory_public_reply")
    require(_opaque(reply.get("code")) and
            _mapping(refusal, "unbound_refusal")["code"] == reply["code"] and
            isinstance(refusal["reason"], str) and bool(refusal["reason"]) and
            all(key in refusal for key in ("run", "retry_after", "retry_on", "next_command")),
            "unbound_refusal")
    if refusal["next_command"] is not None:
        command = _mapping(refusal["next_command"], "invalid_refusal_command")
        require(type(command.get("argv")) is list and command["argv"] and
                all(type(arg) is str for arg in command["argv"]) and
                _opaque(command.get("scope")), "invalid_refusal_command")
    status = "unresolved" if reply["code"] == "UNCERTAIN_OUTCOME" else "refused"
    return (status, reply["code"], refusal)


def _check_replays(spec, fixture, counts):
    replay = fixture.get("replay", [])
    require(type(replay) is list, "invalid_replay")
    for attempt in replay:
        require(type(attempt) is dict, "invalid_replay")
        require(attempt["request_id"] == attempt["request"]["request_id"] == spec["request_id"],
                "foreign_replay")
        identical = fixture_digest(attempt["request"]) == spec["request_sha256"]
        result = attempt["result"]
        if identical:
            require(result in ("stored", "UNCERTAIN_OUTCOME"), "duplicate_request_effect")
        else:
            require(result == "REQUEST_ID_CONFLICT", "request_conflict_not_refused")
        require(attempt["before"] == attempt["after"] == counts, "replay_accounting_changed")


def _check_custody_chain(records, definition, binding, prior_tick, prior=None):
    for name, kind, fields in definition:
        record = records[name]
        require(type(record) is dict and
                all(key in record for key in ("binding", "kind", "previous_sha256", "ns", *fields)),
                "custody_record_incomplete")
        require(record["binding"] == binding, "stale_invocation")
        require(record["kind"] == kind and record["previous_sha256"] == prior,
                "custody_chain_mismatch")
        tick_chain((prior_tick, record["ns"]), "custody_order")
        prior_tick = record["ns"]
        prior = fixture_digest(record)


def _verify_stop(face, custody, spec, binding, stages):
    records = custody.get("records")
    require(type(records) is dict and {name for name, _, _ in STOP_CUSTODY} <= records.keys(),
            "custody_chain_incomplete")
    _check_custody_chain(records, STOP_CUSTODY, binding, stages.get("admission"))
    stop = records["stop-request.json"]
    require(stop["route"] == ROUTES[face][0] and stop["public_op"] == "stop" and
            stop["capsule_id"] == binding["capsule_id"] and
            stop["operation"] == "stop_desk" and _opaque(stop["request_id"]) and
            stop["request_id"] != spec["request_id"], "stop_mismatch")
    return stop["ns"]


def _verify_retirement(custody, spec, binding, stages, reservation, stop_ns):
    records, census = custody["records"], custody.get("census")
    require(records.keys() == {name for name, _, _ in CUSTODY},
            "custody_chain_incomplete")
    start, grant, attempt, intent, launch, terminal_open, launch_id, launch_evidence, _, closure = (
        records[name] for name, _, _ in STOP_CUSTODY
    )
    _check_custody_chain(records, RETIREMENT_CUSTODY, binding, closure["ns"], fixture_digest(closure))
    witness, release, end, terminal_stop = (records[name] for name, _, _ in RETIREMENT_CUSTODY)
    require(start["profile"] == ADD["profile_id"] and start["entry"] == "vm-desk:notepad-vm" and
            _integer(grant["ram_reservation_bytes"], 1) and
            grant["ram_reservation_bytes"] == reservation and
            attempt["request_sha256"] == spec["request_sha256"] and
            _opaque(intent["launch_token"]) and
            launch["launch_token"] == intent["launch_token"] and
            launch["intent_sha256"] == fixture_digest(intent), "original_grant_mismatch")
    payload = _mapping(launch_evidence["payload"], "launch_evidence_mismatch")
    inventory = launch["inventory"]
    require(type(inventory) is list and inventory and
            all(type(item) is dict and item.get("boot") == binding["boot"] and
                _integer(item.get("pid"), 1) and _integer(item.get("start_ticks"))
                for item in inventory), "launch_evidence_mismatch")
    spawn = stages.get("spawn")
    require(_opaque(launch["id"]) and
            launch["id"] == terminal_open["launch_id"] == launch_id["id"] == launch_evidence["id"] and
            launch["evidence_sha256"] == fixture_digest(payload) and
            inventory == payload.get("inventory") and payload.get("launch_ns") == spawn and
            start["ns"] == stages.get("admission"), "launch_evidence_mismatch")
    ready = stages.get("guest_ready")
    boot_ticks = (start["ns"], intent["ns"], spawn, launch["ns"], terminal_open["ns"])
    tick_chain(boot_ticks if ready is None else (*boot_ticks, ready), "launch_evidence_mismatch")
    tick_chain((ready if ready is not None else spawn, stop_ns), "stop_mismatch")
    effect_ticks = [stages[name] for name in EFFECT_STAGES if stages.get(name) is not None]
    if effect_ticks:
        require(ready is not None, "effect_without_guest_ready")
        tick_chain((ready, *effect_ticks, stop_ns), "stop_mismatch")
    require(type(census) is dict and all(key in census for key in
            ("binding", "issuer", "complete", "inventory", "ns", "holders", "populated")),
            "resource_census_incomplete")
    bound_observation(census, binding, "resource_census")
    require(census["complete"] is True and census["inventory"] == launch["inventory"] and
            _integer(census["ns"]) and census["ns"] == closure["ns"] and
            type(census["holders"]) is dict and census["holders"].keys() == SCOPE_HOLDERS and
            all(type(holders) is list for holders in census["holders"].values()) and
            type(census["populated"]) is int and census["populated"] in (0, 1),
            "resource_census_incomplete")
    require(census["populated"] == 0 and not any(census["holders"].values()), "retained_holder")
    require(closure["census_sha256"] == fixture_digest(census) and
            witness["closure_sha256"] == fixture_digest(closure) and
            _opaque(witness["id"]) and
            release["proof_ref"] == {"id": witness["id"], "sha256": fixture_digest(witness)},
            "release_proof_mismatch")
    require(release["disposition"] == "released" and release["release_basis"] == "reap_witness" and
            _integer(release["refunded_bytes"], 1) and release["refunded_bytes"] == reservation and
            _integer(end["rc"]) and end["rc"] == 0 and
            terminal_stop["release_sha256"] == fixture_digest(release), "original_refund_mismatch")
    drain_deadline = custody.get("drain_deadline_ns")
    tick_chain((stop_ns, drain_deadline), "invalid_drain_deadline")
    return elapsed(spec["clock"], stop_ns, terminal_stop["ns"]), drain_deadline


def _offer(face, fixture):
    spec = fixture["assignment"]
    scheduled, deadline = spec["scheduled_ns"], spec["deadline_ns"]
    tick_chain((scheduled, deadline), "invalid_offer_window")
    require(scheduled < deadline and _opaque(spec.get("session"), spec.get("agent")) and
            all(type(spec[key]) is str and bool(spec[key])
                for key in ("assignment_id", "request_id", "stratum")),
            "invalid_assignment")
    elapsed(spec["clock"], scheduled, deadline)
    require(spec["profile"] == ADD["profile_id"] and spec["route"] == "qemu-desk" and
            spec["clock"] == spec["binding"]["clock"] and
            spec["session"] == spec["binding"]["session"], "assignment_route_mismatch")
    for field in ("artifact_sha256", "workload_sha256", "profile_sha256", "request_sha256"):
        _checked_digest(spec.get(field))

    counts = fixture["accounting"]
    bound_observation(counts, {"assignment_id": spec["assignment_id"], "face": face},
                      "independent_accounting")
    require(all(_integer(counts[key]) for key in ("births", "debits", "refunds")),
            "invalid_accounting")
    _check_replays(spec, fixture, {key: counts[key] for key in ("births", "debits", "refunds")})
    result = OfferResult(spec["assignment_id"], spec["request_id"], face, spec["clock"],
                         spec["stratum"], scheduled, deadline, "unresolved", None,
                         counts["births"], counts["debits"])
    headroom = fixture["headroom"]
    available, floor, reservation = (headroom[k] for k in ("available", "floor", "reservation"))
    require(_integer(available) and _integer(floor) and _integer(reservation, 1),
            "headroom_unproven")
    stages = fixture["stages"]
    if fixture["public"] is None:
        reason = fixture.get("no_dispatch_reason")
        require(all(stages.get(key) is None for key in (*OPEN_STAGES, *EFFECT_STAGES, "refusal", "timeout")) and
                counts["births"] == counts["debits"] == counts["refunds"] == 0 and
                fixture.get("custody") is None and type(reason) is str and reason,
                "missed_dispatch_unproven")
        return replace(result, disposition="missed_dispatch", reason=reason)

    outcome, reason, reply = _wire_result(face, fixture["public"], spec)
    if reason == "CAPACITY_BELOW_FLOOR":
        require(available < floor + reservation and
                counts["births"] == counts["debits"] == counts["refunds"] == 0,
                "preflight_side_effect_or_invalid_refusal")
    if counts["debits"] == 0:
        require(all(stages.get(key) is None for key in (*OPEN_STAGES[2:], *EFFECT_STAGES)),
                "preflight_has_lifecycle")
        require(counts["births"] == counts["refunds"] == 0 and fixture.get("custody") is None,
                "unaccounted_custody")
    offered, dispatch = stages.get("offered"), stages.get("dispatch")
    prior = dispatch if dispatch is not None else offered
    if prior is None:
        prior = scheduled
    if offered is not None:
        if dispatch is None:
            require(outcome != "opened" and counts["debits"] == 0, "dispatch_missing")
        tick_chain((scheduled, offered) if dispatch is None else
                   (scheduled, offered, dispatch), "offer_clock_order")
        result = replace(result, offer_lag_ns=offered - scheduled)
    else:
        require(dispatch is None, "dispatch_before_offer")

    if counts["debits"]:
        require(counts["debits"] == counts["births"] == 1, "duplicate_birth_or_grant")
        require(available >= floor + reservation, "opened_without_valid_admission")
        require(dispatch is not None, "dispatch_missing")
        tick_chain((dispatch, stages.get("admission")), "open_clock_order")

    run = _digest(("qemu-desk-add:" + spec["request_id"]).encode("utf-8"))[:32]
    if reply is not None and outcome != "opened":
        require(reply["run"] == (run if counts["debits"] == 1 else None), "refusal_run_mismatch")
    if outcome == "refused":
        refusal_ns = stages.get("refusal")
        tick_chain((prior, refusal_ns), "refusal_clock_order")
        result = replace(result, time_to_refusal_ns=refusal_ns - scheduled)
    if reason == "CAPACITY_BELOW_FLOOR":
        return replace(result, disposition="refused", reason=reason)

    binding = spec["binding"]
    require(binding["run"] == run and binding["capsule_id"] == "desk-" + run and
            binding["incarnation_schema"] == "vp.active_desk_incarnation/v1" and
            all(type(binding[k]) is str and bool(binding[k]) for k in (
                "grant", "attempt", "profile", "backend", "host", "boot", "incarnation",
                "invocation", "surface", "launch_ref", "attachment")) and
            binding["profile"] == spec["profile"] and binding["backend"] == "qemu-desk",
            "desk_binding_mismatch")

    if outcome == "opened":
        require(counts["debits"] == 1, "opened_without_valid_admission")
        require(reply["run"] == run and reply["capsule_id"] == binding["capsule_id"] and
                reply["surface_id"] == binding["launch_ref"] and
                fixture["attachment"] == {key: binding[key] for key in (
                    "attachment", "capsule_id", "surface", "incarnation", "session")},
                "public_desk_binding_mismatch")
        tick_chain((scheduled, *(stages.get(name) for name in OPEN_STAGES)), "open_clock_order")
        require(len({spec["request_id"], spec["action_id"], spec["frame_request_id"]}) == 3 and
                fixture["guest_route"] == ROUTES[face][1] and
                fixture["capture_route"] == ROUTES[face][2], "effect_route_or_request_mismatch")
    else:
        if outcome == "timeout":
            tick_chain((deadline, stages.get("timeout")), "timeout_before_deadline")
            tick_chain((prior, stages.get("timeout")), "timeout_clock_order")
        result = replace(result, disposition=outcome, reason=reason)

    if counts["debits"] == 0:
        return result
    try:
        custody = _mapping(fixture.get("custody"), "retirement_receipts_missing")
        stop_ns = _verify_stop(face, custody, spec, binding, stages)
    except FixtureError as exc:
        if outcome == "opened":
            result = replace(result, disposition="incorrect_effect", reason=exc.args[0])
        return replace(result, held_bytes=reservation, retirement_reason=exc.args[0])

    if outcome == "opened":
        try:
            focus, saved = verify_effect(spec, binding, stages, fixture.get("effect"))
            tick_chain((stages["readback"], stop_ns), "stop_mismatch")
        except FixtureError as exc:
            result = replace(result, disposition="incorrect_effect", reason=exc.args[0])
        else:
            readback = stages["readback"]
            result = replace(result, disposition="verified" if readback <= deadline else "late_verified",
                             effect_credit=1, offer_to_usable_ns=readback - scheduled,
                             dispatch_to_usable_ns=readback - stages["dispatch"],
                             focus_to_delivery_ns=focus, delivery_to_readback_ns=saved)
    try:
        retirement_ns, drain_deadline = _verify_retirement(
            custody, spec, binding, stages, reservation, stop_ns)
        if outcome == "refused":
            tick_chain((refusal_ns, stop_ns), "refusal_after_stop")
        if outcome == "timeout":
            tick_chain((stages["timeout"], stop_ns), "timeout_after_stop")
        require(counts["refunds"] == 1, "refund_census_mismatch")
    except FixtureError as exc:
        # Contradictory refund claims cannot clear the original grant.
        return replace(result, held_bytes=reservation, retirement_reason=exc.args[0])
    return replace(result, retired=True, refunded_bytes=reservation, stop_ns=stop_ns,
                   stop_to_retirement_ns=retirement_ns,
                   retirement_reason="late_retirement" if stop_ns + retirement_ns > drain_deadline else None)


def _sdk(fixture):
    spec, trace = fixture["transport_spec"], fixture["trace"]
    require(trace["issuer"] == spec["issuer"] and trace["issuer"] == "sdk_transcript_reader" and
            trace["clock"] == spec["clock"] and trace["session"] == spec["session"],
            "transport_binding_mismatch")
    require(spec["connection"] in ("cold", "reused"), "invalid_transport_stratum")
    request = _mapping(_parse(bytes.fromhex(trace["request_hex"])), "sdk_request_invalid")
    require(request["schema"] == "vp.control.req/v1" and request["request_id"] == spec["request_id"]
            and fixture_digest(request) == spec["request_sha256"], "sdk_request_mismatch")
    ticks = trace["ticks"]
    require(_opaque(spec.get("session")), "invalid_transport_session")
    require(_opaque(spec.get("request_id")), "invalid_transport_request_id")
    setup = ("start", "connected", "hello", "sent")
    if spec["connection"] == "reused":
        setup = ("start", "sent")
        require(ticks.get("connected") is None and ticks.get("hello") is None, "reused_session_setup")
    cap, deadline = spec["frame_cap_bytes"], spec["deadline_ns"]
    require(_integer(cap, 1) and _integer(deadline), "invalid_sdk_registration")
    _checked_digest(spec.get("effective_reply_sha256"))
    tick_chain([ticks.get(name) for name in setup], "sdk_clock_order")
    Tick(spec["clock"], ticks["start"])
    cursor = 0
    correlated = None
    frames = trace.get("frames_hex")
    require(type(frames) is list and all(type(data) is str for data in frames), "invalid_sdk_frames")
    for data in frames:
        frame = bytes.fromhex(data)
        cursor += len(frame)
        if len(frame) > cap:
            return {"verified": False, "reason": "oversize_frame", "frame_bytes": len(frame)}
        require(frame.endswith(b"\n") and b"\n" not in frame[:-1], "incomplete_sdk_frame")
        reply = _mapping(_parse(frame[:-1]), "invalid_sdk_frame")
        if reply.get("schema") != "vp.control.reply/v1" or reply.get("request_id") != spec["request_id"]:
            continue
        require(correlated is None, "duplicate_sdk_reply")
        correlated = reply
    if correlated is not None:
        reply_stages = ("reply", "frame", "decoded")
        tick_chain((ticks["sent"], *(ticks.get(name) for name in reply_stages)), "sdk_clock_order")
        require(ticks["decoded"] <= deadline, "sdk_deadline_exceeded")
        require(type(correlated["ok"]) is bool and
                fixture_digest(correlated) == spec["effective_reply_sha256"],
                "sdk_effective_reply_mismatch")
        names = (*setup, *reply_stages)
        spans = {f"{left}_to_{right}_ns": ticks[right] - ticks[left]
                 for left, right in zip(names, names[1:])}
        return {"verified": True, "roundtrip_ns": ticks["decoded"] - ticks["start"],
                "bytes_read": cursor, "spans": spans}
    tick_chain((ticks["sent"], deadline, ticks["timeout"]), "sdk_timeout_before_deadline")
    return {"verified": False, "reason": "reply_timeout_unresolved", "bytes_read": cursor}


def _registered_fixture(fixture, cell, face):
    require(type(fixture) is dict and fixture.get("schema") == FIXTURE_SCHEMA and
            fixture.get("origin") == "fixture" and fixture.get("cell") == cell and
            fixture.get("face") == face, "fixture_registration_mismatch")


def replay_fixture(cell, face, encoded, *, expected_sha256):
    """Public offline entry point. The caller supplies the independent fixture pin."""
    try:
        require(cell in {item.id for item in CELLS} and face in FACES, "unregistered_cell_or_face")
        require(type(encoded) is bytes and _digest(encoded) == _checked_digest(expected_sha256),
                "fixture_seal_mismatch")
        fixture = _mapping(_parse(encoded), "invalid_fixture")
        _registered_fixture(fixture, cell, face)
        if cell == "sdk":
            return _sdk(fixture)
        if cell == "soak":
            offers = fixture.get("offers")
            require(type(offers) is list, "invalid_soak_offers")
            for offer in offers:
                _registered_fixture(offer, "admission", face)
            results = [_offer(face, offer) for offer in offers]
            return verify_soak(fixture["soak_spec"], fixture["samples"], results,
                               timeout_ticks=[offer["stages"].get("timeout") for offer in offers])
        offer = _offer(face, fixture)
        if cell == "g02_t20":
            require(offer.disposition == "verified", "control_baseline_unverified")
            require(offer.retired and offer.held_bytes == 0 and offer.retirement_reason is None,
                    "control_lifecycle_unsettled")
            return verify_control(fixture["assignment"], fixture["assignment"]["binding"],
                                  fixture["control"], usable_ns=fixture["stages"]["readback"],
                                  baseline_occurrence=fixture["effect"]["frame"]["occurrence"],
                                  stop_ns=offer.stop_ns)
        return offer
    except FixtureError:
        raise
    except (ArchiveError, KeyError, TypeError, AttributeError, ValueError, RecursionError) as exc:
        raise FixtureError(f"invalid_fixture_evidence: {exc}") from exc
