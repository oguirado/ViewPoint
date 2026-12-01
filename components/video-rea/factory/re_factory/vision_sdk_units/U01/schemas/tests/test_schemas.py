# SPDX-License-Identifier: AGPL-3.0-only
"""Scoped tests for U01 wire bindings. Offline and fixture-only."""

import copy
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import jsonschema

HERE = Path(__file__).resolve()
UNIT = HERE.parents[1]
FIXTURE = UNIT / "fixtures" / "operation_ids.json"

from viewpoint_vision.schemas.wire import wire_checks as wire

WIRE = wire.load_wire()
OPS = wire.load_operations()
FROZEN = wire.load_json(FIXTURE)


def sha(seed):
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def ref(name):
    return {"path": name, "sha256": sha(name), "media_type": "application/json"}


def pin():
    return {
        "name": "viewpoint-vision",
        "version": "0.1.0-fixture",
        "commit": None,
        "artifact_sha256": sha("pin"),
    }


def target():
    return {"environment": "media", "target_id": "tgt-fixture", "generation": 3, "epoch": 7}


def binding():
    return {
        "session_id": "sess-fixture-1",
        "target": target(),
        "capabilities_sha256": sha("capabilities"),
    }


def occurrence(ordinal, pts=100, frame="0001", camera="cam-a", source="source-a", stream="beauty"):
    return {
        "source_sha256": sha(source),
        "stream": stream,
        "ordinal": ordinal,
        "frame": frame,
        "pts": pts,
        "time_base": [1, 1000],
        "camera_id": camera,
    }


def repeated_observation():
    """Three reads of one raster plus three independent groups, all starting at zero.

    The first three samples carry the same frame label, PTS and source reference and
    differ only in their ordinal; the last three share ordinal 0 across a second
    camera, a second stream and a second source, because each group numbers its own
    occurrences [CITED: VISION_SDK_CONTRACT.md:15].
    """
    samples = []
    for ordinal in (0, 1, 2):
        samples.append(
            {
                "occurrence": occurrence(ordinal, pts=100, frame="0001"),
                "channel": "rgb",
                "value": 0.25,
                "unit": "luma",
                "bbox": [0, 0, 64, 64],
                "source_ref": ref("frames/0001.png"),
            }
        )
    for camera, stream, source in (
        ("cam-b", "beauty", "source-a"),
        ("cam-a", "id_pass", "source-a"),
        ("cam-a", "beauty", "source-b"),
    ):
        samples.append(
            {
                "occurrence": occurrence(0, pts=100, frame="0001", camera=camera, source=source, stream=stream),
                "channel": "rgb",
                "value": 0.25,
                "unit": "luma",
                "bbox": [0, 0, 64, 64],
                "source_ref": ref("frames/0001.png"),
            }
        )
    return {
        "schema": "vp.vision.observation/v1",
        "observation_id": "obs-repeat",
        "binding": binding(),
        "source": [invocation()],
        "samples": samples,
        "missing": [],
        "tools": [pin()],
        "receipt_ref": ref("receipt.json"),
    }


def sample_legs(payload):
    """Frame, PTS and source reference of every sample, leg by leg."""
    return [
        (row["occurrence"]["frame"], row["occurrence"]["pts"], row["source_ref"])
        for row in payload["samples"]
    ]


def question(question_id="q1", kind="face_centred"):
    return {
        "id": question_id,
        "kind": kind,
        "kind_version": 1,
        "subject": {},
        "selector": {},
        "params": {},
    }


def invocation(root="in-root"):
    return {"role": "frames", "root_id": root, "ref": ref("frames/0001.png")}


def manifest_members():
    """Three distinct frames below one read-only root, already in the admitted order.

    The beauty pass runs at ordinals 0 and 1 and the id pass restarts at ordinal 0, so
    every member keeps its own path and the whole list is ordered by path alone
    [CITED: VISION_SDK_CONTRACT.md:14].
    """
    return [
        {"ref": ref("frames/0001.png"), "role": "beauty", "frame": "0001", "ordinal": 0, "camera_id": "cam-a"},
        {"ref": ref("frames/0002.png"), "role": "beauty", "frame": "0002", "ordinal": 1, "camera_id": "cam-a"},
        {"ref": ref("frames/id-0001.png"), "role": "id_pass", "frame": "0001", "ordinal": 0, "camera_id": "cam-a"},
    ]


def manifest_observation(members=None):
    """An observation whose source names a directory manifest under one input root.

    The samples are the single sample of ``observation()`` and never move: every
    polarity below changes the manifest alone [CITED: VISION_SDK_CONTRACT.md:14,28].
    """
    record = observation()
    record["observation_id"] = "obs-manifest"
    record["source"] = [
        {
            "role": "frames",
            "root_id": "in-root",
            "ref": {
                "schema": "vp.vision.input_manifest/v1",
                "members": manifest_members() if members is None else members,
            },
        }
    ]
    return record


def member_keys(payload):
    """Path, ordinal and camera of every manifest member an observation names."""
    return [
        (member["ref"]["path"], member.get("ordinal"), member.get("camera_id"))
        for entry in payload["source"]
        for member in entry["ref"]["members"]
    ]


def coverage():
    seen = occurrence(0)
    return {"required": [seen], "examined": [seen], "missing": [], "activations": 1}


def evidence():
    return {
        "occurrence": occurrence(0),
        "role": "rgb",
        "observation_id": "obs-1",
        "source_ref": ref("frames/0001.png"),
        "decoded_sha256": sha("decoded"),
        "bbox": [0, 0, 64, 64],
        "image": None,
        "metric": "angle_deg",
        "value": 0.5,
        "unit": "deg",
        "comparison": "lt",
        "threshold": 3.0,
    }


def crosscheck():
    return {
        "occurrence": occurrence(0),
        "subject_id": "char-1",
        "fact": "camera.forward",
        "facts_ref": ref("facts/0001.json"),
        "view_ref": ref("view.py"),
        "camera_id": "cam-a",
        "space": "world",
        "world_xyz_m": [0.0, 0.0, 1.0],
        "projected_px": [32.0, 32.0],
        "observed_px": [32.5, 31.5],
        "error_px": 0.7071067811865476,
        "tolerance_px": 4.0,
        "projection_status": "ok",
        "observation_id": "obs-1",
    }


def finding(question_id="q1", verdict="pass"):
    return {
        "id": question_id,
        "kind": "face_centred",
        "kind_version": 1,
        "verdict": verdict,
        "reason": None if verdict == "pass" else "visor angle 4.2 deg",
        "confidence": None,
        "coverage": coverage(),
        "evidence": [evidence()],
        "facts_crosscheck": [crosscheck()],
    }


def result(verdict="pass", findings=None, refusals=None):
    return {
        "schema": "vp.vision.result/v1",
        "level": "quick",
        "binding": binding(),
        "inputs_sha256": sha("inputs"),
        "questions_sha256": sha("questions"),
        "profile_sha256": sha("profile"),
        "verdict": verdict,
        "results": [finding()] if findings is None else findings,
        "refusals": [] if refusals is None else refusals,
        "receipt_ref": ref("receipt.json"),
    }


def capability(availability="ready", reason=None, capability_id="pixels.read"):
    return {
        "id": capability_id,
        "operations": ["read"],
        "availability": availability,
        "reason": reason,
        "origin": "viewpoint_vision.media",
        "version": "0.1.0-fixture",
        "request_schema": "vp.vision.observe/v1",
        "result_schema": "vp.vision.observation/v1",
        "requires": [],
        "modes": ["read_only"],
        "evidence_roles": ["rgb"],
        "limits": {"max_frames": 100, "max_bytes": None},
    }


def native_operation(availability="ready", reason=None, name="vcore selftest"):
    route = None
    if availability == "ready":
        route = {
            "verb": "capabilities",
            "capability": None,
            "suboperation": None,
            "mode": "read_only",
            "pin": pin(),
            "schema_sha256": sha("route"),
        }
    return {
        "producer": "ve",
        "native_name": name,
        "availability": availability,
        "reason": reason,
        "route": route,
    }


def capabilities():
    return {
        "schema": "vp.vision.capabilities/v1",
        "environment": "media",
        "target_id": "tgt-fixture",
        "adapter": pin(),
        "major": 1,
        "limits": {"max_frames": 100, "max_bytes": None},
        "entries": [
            capability(),
            capability("unavailable", "perception_dependency_missing", "ve.ocr"),
        ],
        "native_operations": [
            native_operation(),
            native_operation("policy_denied", "memory_store_write_not_granted", "vmem rollback"),
        ],
        "manifest_sha256": sha("manifest"),
    }


def session():
    return {
        "schema": "vp.vision.session/v1",
        "binding": binding(),
        "mode": "read_only",
        "granted": ["pixels.read"],
        "unavailable": [{"id": "ui.act", "reason": "actuator_unqualified"}],
        "profile_sha256": sha("profile"),
        "expires_at": "2026-11-30T12:00:00Z",
        "inputs_sha256": sha("inputs"),
    }


def observation():
    return {
        "schema": "vp.vision.observation/v1",
        "observation_id": "obs-1",
        "binding": binding(),
        "source": [invocation()],
        "samples": [
            {
                "occurrence": occurrence(0),
                "channel": "rgb",
                "value": 0.25,
                "unit": "luma",
                "bbox": [0, 0, 64, 64],
                "source_ref": ref("frames/0001.png"),
            }
        ],
        "missing": [{"role": "ultra_wide", "occurrence": occurrence(1), "reason": "channel_unavailable"}],
        "tools": [pin()],
        "receipt_ref": ref("receipt.json"),
    }


def action_result():
    return {
        "schema": "vp.vision.action_result/v1",
        "action_id": "act-1",
        "binding": binding(),
        "before_id": "obs-1",
        "delivery": "applied",
        "after_id": "obs-2",
        "verification": result(),
        "trace_ref": ref("trace.json"),
        "receipt_ref": ref("receipt.json"),
    }


def reopened():
    return {
        "schema": "vp.vision.reopened/v1",
        "result_sha256": sha("result"),
        "receipt_sha256": sha("receipt"),
        "verified_refs": [ref("result.json"), ref("receipt.json")],
        "verdict": "pass",
        "scope": {"origin": "fixture", "level": "quick"},
    }


def status_replay_record(original):
    return {
        "schema": "vp.vision.status_replay/v1",
        "op": original["op"],
        "status": original["status"],
        "rc": original["rc"],
        "data": original["data"],
        "refusal": original["refusal"],
    }


def queued(job_id="job-1", out_root="out-root"):
    """The resume binding a durable pending job owes the next status request [CITED]."""
    return {
        "schema": FROZEN["pending_schema_id"],
        "job_id": job_id,
        "out_root_id": out_root,
        "request_sha256": sha("request"),
    }


def closed():
    return {
        "schema": "vp.vision.closed/v1",
        "binding": binding(),
        "cleanup": "retired",
        "receipt_ref": ref("receipt.json"),
    }


BODIES = {
    "capabilities": {
        "schema": "vp.vision.capabilities_query/v1",
        "environment": "media",
        "target_id": "tgt-fixture",
        "accept_major": [1],
        "profile_id": "studio-default",
    },
    "open": {
        "schema": "vp.vision.session_open/v1",
        "environment": "media",
        "target_id": "tgt-fixture",
        "mode": "read_only",
        "accept_major": [1],
        "required": ["pixels.read"],
        "optional": ["ui.act"],
        "inputs": [invocation()],
        "out_root_id": "out-root",
        "profile_id": "studio-default",
        "capabilities_sha256": sha("capabilities"),
    },
    "observe": {
        "schema": "vp.vision.observe/v1",
        "binding": binding(),
        "capability": "pixels.read",
        "selector": {"occurrence": "0001"},
        "channels": ["rgb"],
        "camera_ids": ["cam-a"],
        "operation": None,
        "params": None,
        "baseline_observation_id": None,
    },
    "act": {
        "schema": "vp.vision.act/v1",
        "binding": binding(),
        "action_id": "act-1",
        "observation_id": "obs-1",
        "frame_sha256": sha("frame"),
        "capability": "ui.act",
        "operation": "click",
        "args": {"x": 10, "y": 20},
        "expect": [question("q-act")],
    },
    "verify": {
        "schema": "vp.vision.verify/v1",
        "binding": binding(),
        "observation_ids": ["obs-1"],
        "questions": {
            "schema": "vp.vision.questions/v1",
            "questions": [question("q1"), question("q2", "eye_symmetry")],
        },
        "level": "quick",
        "profile_sha256": sha("profile"),
    },
    "reopen": {
        "schema": "vp.vision.reopen/v1",
        "out_root_id": "out-root",
        "result_ref": ref("result.json"),
        "receipt_ref": ref("receipt.json"),
    },
    "status": {
        "schema": "vp.vision.status/v1",
        "job_id": "job-1",
        "out_root_id": "out-root",
        "request_sha256": sha("request"),
    },
    "close": {"schema": "vp.vision.session_close/v1", "binding": binding()},
}

DATA = {
    "capabilities": capabilities,
    "open": session,
    "observe": observation,
    "act": action_result,
    "verify": result,
    "reopen": reopened,
    "status": lambda: status_replay_record(reply("verify", "ok", 0, result())),
    "close": closed,
}


def request(op, body=None, request_id="req-1"):
    return {
        "schema": "vp.vision.request/v1",
        "request_id": request_id,
        "op": op,
        "body": BODIES[op] if body is None else body,
    }


def reply(op, status, rc, data=None, refusal=None, request_id="req-1"):
    return {
        "schema": "vp.vision.reply/v1",
        "request_id": request_id,
        "op": op,
        "status": status,
        "rc": rc,
        "data": data,
        "refusal": refusal,
    }


def refusal(code, literal="provider refused", upstream_rc=2):
    return {
        "schema": "vp.vision.refusal/v1",
        "code": code,
        "literal": literal,
        "stage": "dispatch",
        "origin": "viewpoint_vision.fixture",
        "retry": "never",
        "request_id": "req-1",
        "target": target(),
        "upstream_rc": upstream_rc,
    }


REFUSALS = []


def expect_refusal(expected_code, fragment, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except wire.WireError as err:
        assert err.code == expected_code, f"{err.code} != {expected_code}: {err.literal}"
        assert fragment in err.literal, f"{fragment!r} not in {err.literal!r}"
        REFUSALS.append({"code": err.code, "literal": err.literal})
        return err
    raise AssertionError(f"expected {expected_code} containing {fragment!r}")


# ---------------------------------------------------------------- positives


def test_pinned_validator():
    assert wire.require_pinned_jsonschema() == "4.10.3"
    assert wire.installed_jsonschema_version() == wire.PINNED_JSONSCHEMA == "4.10.3"


def test_public_decoder_pin_mismatch():
    admitted = request("capabilities")
    assert wire.check_request(WIRE, OPS, admitted)["body"] == admitted["body"]
    with patch.object(wire, "installed_jsonschema_version", return_value="4.26.0"):
        err = expect_refusal(
            "PIN_MISMATCH", "jsonschema 4.10.3 is pinned, found 4.26.0",
            wire.check_request, WIRE, OPS, admitted,
        )
    assert (err.status, err.rc) == ("invalid", 3)


def test_wire_document():
    summary = wire.check_wire_document(WIRE)
    assert WIRE["$id"] == "urn:vp.vision.wire:v1"
    assert WIRE["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert WIRE["supported_major"] == 1
    recorded = sum(
        1 for definition in WIRE["$defs"].values() if "schema" in definition.get("properties", {})
    )
    assert summary["consts"] == recorded
    assert summary["defs"] > recorded
    assert summary["refs"] > 100


def test_frozen_bindings():
    summary = wire.check_bindings(WIRE, OPS, FROZEN)
    assert summary["verbs"] == 8
    assert summary["bodies"] == 8
    assert summary["data"] == 8
    assert summary["outcomes"] == 13
    assert summary["rows_sha256"] == wire.rows_digest(FROZEN["verbs"])
    assert [row["op"] for row in FROZEN["verbs"]] == list(WIRE["$defs"]["op"]["enum"])


def test_independent_triples():
    bodies = set()
    data = set()
    for row in OPS["verbs"]:
        op = row["op"]
        bodies.add(row["body"])
        data.add(row["data"])
        assert WIRE["$defs"][row["body"]]["properties"]["schema"]["const"] == row["body_schema_id"]
        assert WIRE["$defs"][row["data"]]["properties"]["schema"]["const"] == row["data_schema_id"]
        wire.validate(WIRE, row["body"], BODIES[op])
        wire.validate(WIRE, row["data"], DATA[op]())
    assert len(bodies) == len(OPS["verbs"]) == 8
    assert len(data) == len(OPS["verbs"]) == 8
    assert bodies.isdisjoint(data)


def test_requests():
    seen = []
    for row in OPS["verbs"]:
        op = row["op"]
        validated = wire.check_request(WIRE, OPS, request(op))
        assert validated["op"] == op
        assert validated["body"]["schema"] == row["body_schema_id"]
        wire.validator(WIRE, "request").validate(request(op))
        seen.append(op)
    assert seen == [row["op"] for row in FROZEN["verbs"]]


def test_replies():
    for row in OPS["verbs"]:
        op = row["op"]
        validated = wire.check_reply(WIRE, OPS, reply(op, "ok", 0, DATA[op]()))
        assert validated["status"] == "ok" and validated["rc"] == 0
        if op == "status":
            failed = reply("verify", "fail", 1, result("fail", [finding(verdict="fail")]))
            wire.check_reply(WIRE, OPS, reply("status", "fail", 1, status_replay_record(failed)))
        elif op == "verify":
            wire.check_reply(WIRE, OPS, reply(op, "fail", 1, result("fail", [finding(verdict="fail")])))
        else:
            wire.check_reply(WIRE, OPS, reply(op, "fail", 1, DATA[op]()))
    pending = reply("verify", "pending", 75, queued())
    replayed = reply("status", "pending", 75, status_replay_record(pending))
    assert wire.check_reply(WIRE, OPS, replayed)["rc"] == 75


def test_outcome_table():
    rows = [row for row in OPS["outcomes"] if row["code"] is not None]
    assert len(rows) == 10
    for index, row in enumerate(rows):
        payload = refusal(row["code"], upstream_rc=index)
        validated = wire.check_reply(
            WIRE, OPS, reply("capabilities", row["status"], row["rc"], None, payload)
        )
        assert validated["refusal"]["code"] == row["code"]
        assert validated["refusal"]["literal"] == "provider refused"
        assert validated["refusal"]["upstream_rc"] == index
        assert validated["status"] == row["status"] and validated["rc"] == row["rc"]
    for row in OPS["outcomes"]:
        if row["code"] is None:
            assert wire.check_outcome(OPS, None, row["status"], row["rc"])["rc"] == row["rc"]


def test_status_replay():
    originals = [
        reply("verify", "ok", 0, result()),
        reply("verify", "fail", 1, result("fail", [finding(verdict="fail")])),
        reply("capabilities", "invalid", 3, None, refusal("INPUT_INVALID", upstream_rc=254)),
        reply("open", "refused", 5, None, refusal("POLICY_DENIED", upstream_rc=0)),
        reply("status", "pending", 75, None),
    ]
    for original in originals:
        record = status_replay_record(original)
        replay = reply("status", original["status"], original["rc"], record)
        wire.check_reply(WIRE, OPS, replay)
        assert replay["refusal"] is None
        assert wire.status_replay(original, replay) == original
        assert replay["rc"] == original["rc"] == record["rc"]
        assert record["refusal"] == original["refusal"]
        assert record["data"] == original["data"]
    replayed = wire.status_replay(originals[2], reply("status", "invalid", 3, status_replay_record(originals[2])))
    assert replayed["refusal"]["literal"] == "provider refused"
    assert replayed["refusal"]["upstream_rc"] == 254


def test_envelope_extensions():
    extension = {"vp.vision.ext.clock/v1": {"monotonic_ms": 42}}
    payload = request("capabilities")
    payload["extensions"] = extension
    assert wire.check_request(WIRE, OPS, payload)["op"] == "capabilities"
    answer = reply("capabilities", "ok", 0, capabilities())
    answer["extensions"] = extension
    wire.check_reply(WIRE, OPS, answer)

    sampler = {"vp.vision.ext.sampler/v1": {"rule": "every_second_native_frame"}}
    full = request("verify")
    full["extensions"] = sampler
    assert wire.check_request(WIRE, OPS, full, profile="full")["op"] == "verify"
    full_reply = reply("verify", "ok", 0, result())
    full_reply["extensions"] = sampler
    wire.check_reply(WIRE, OPS, full_reply, profile="full")


def test_repeated_pixels():
    frames = [
        occurrence(0, pts=100, frame="0001"),
        occurrence(1, pts=100, frame="0001"),
        occurrence(2, pts=100, frame="0001"),
        occurrence(0, pts=100, frame="0001", camera="cam-b"),
        occurrence(3, pts=140, frame="0002"),
    ]
    assert len(wire.check_occurrences(WIRE, frames)) == 5
    same_stream = [row for row in frames if row["camera_id"] == "cam-a" and row["stream"] == "beauty"]
    assert [row["ordinal"] for row in same_stream] == [0, 1, 2, 3]
    assert len({row["pts"] for row in same_stream[:3]}) == 1


def test_observe_sample_order():
    """Repeated pixels and PTS are admitted at distinct increasing ordinals.

    The direct observation and the status replay that returns it must publish the same
    sample sequence, so both entrances are driven here against a snapshot of the
    expected payload taken before either one runs: each keeps frame, PTS and source
    reference leg by leg while the ordinal of each group advances [CITED:
    VISION_SDK_CONTRACT.md:15,28,90].
    """
    record = repeated_observation()
    expected = copy.deepcopy(record)
    repeated = [row["occurrence"] for row in record["samples"][:3]]
    assert [row["ordinal"] for row in repeated] == [0, 1, 2]
    assert len({row["frame"] for row in repeated}) == 1
    assert len({row["pts"] for row in repeated}) == 1
    assert len({row["source_sha256"] for row in repeated}) == 1
    groups = [
        (
            row["occurrence"]["source_sha256"],
            row["occurrence"]["stream"],
            row["occurrence"]["camera_id"],
            row["occurrence"]["ordinal"],
        )
        for row in record["samples"][3:]
    ]
    assert [ordinal for *_, ordinal in groups] == [0, 0, 0], "the independent groups do not restart at ordinal 0"
    assert len({group[:3] for group in groups}) == 3

    direct = wire.check_reply(WIRE, OPS, reply("observe", "ok", 0, record))
    assert direct["data"] is not expected, "the direct payload cannot be its own oracle"
    assert direct["data"] == expected
    assert [row["occurrence"]["ordinal"] for row in direct["data"]["samples"]] == [0, 1, 2, 0, 0, 0]
    assert wire.check_samples(WIRE, record["samples"]) == [row["occurrence"] for row in record["samples"]]

    # The replay entrance receives its own object graph, so every comparison below is a
    # value comparison against the snapshot and not one object against itself.
    original = reply("observe", "ok", 0, record)
    replayed = wire.check_reply(WIRE, OPS, reply("status", "ok", 0, status_replay_record(copy.deepcopy(original))))
    assert (replayed["data"]["op"], replayed["data"]["status"], replayed["data"]["rc"]) == ("observe", "ok", 0)
    replayed_record = replayed["data"]["data"]
    assert replayed_record is not record and replayed_record is not expected, "the replay aliased the direct payload"
    assert sample_legs(replayed_record) == sample_legs(expected), "the status replay changed frames, PTS or refs"
    assert [row["occurrence"]["ordinal"] for row in replayed_record["samples"]] == [0, 1, 2, 0, 0, 0]
    assert replayed_record == expected, "the status replay changed the observation it returns"
    assert record == expected, "check_reply mutated the caller's payload"
    retained = copy.deepcopy(original)
    assert wire.status_replay(retained, reply("status", "ok", 0, status_replay_record(copy.deepcopy(original)))) == retained


def test_observe_sample_order_duplicate():
    """Only the second ordinal moves onto the first, and both entrances refuse it.

    The outer replay bindings stay frozen at the original terminal ``observe`` op,
    status and rc, so the status entrance is not stopped by a replay-binding guard: it
    reaches the shared occurrence rule and returns that rule's own literal. Restoring
    the ordinal restores both entrances.
    """
    pristine = reply("observe", "ok", 0, repeated_observation())
    record = repeated_observation()
    expected = copy.deepcopy(record)
    record["samples"][1]["occurrence"]["ordinal"] = record["samples"][0]["occurrence"]["ordinal"]
    assert record["samples"][1]["occurrence"]["ordinal"] == 0
    assert [row["occurrence"]["pts"] for row in record["samples"][:3]] == [100, 100, 100]

    direct = reply("observe", "ok", 0, record)
    err = expect_refusal("INPUT_INVALID", "duplicate ordinal: 0", wire.check_reply, WIRE, OPS, direct)
    assert (err.status, err.rc) == ("invalid", 3)

    replayed = reply("status", pristine["status"], pristine["rc"], status_replay_record(copy.deepcopy(direct)))
    assert (replayed["status"], replayed["rc"]) == ("ok", 0)
    assert (replayed["data"]["op"], replayed["data"]["status"], replayed["data"]["rc"]) == ("observe", "ok", 0)
    err = expect_refusal("INPUT_INVALID", "duplicate ordinal: 0", wire.check_reply, WIRE, OPS, replayed)
    assert (err.status, err.rc) == ("invalid", 3)

    record["samples"][1]["occurrence"]["ordinal"] = 1
    restored = reply("observe", "ok", 0, record)
    assert wire.check_reply(WIRE, OPS, restored)["data"] == expected, "restoring the ordinal did not restore the payload"
    restored_replay = reply("status", "ok", 0, status_replay_record(copy.deepcopy(restored)))
    assert wire.check_reply(WIRE, OPS, restored_replay)["data"]["data"] == expected


def test_observation_source_members():
    """A manifest an observation names is admitted ordered, on both entrances.

    The observation keeps the single sample of ``observation()`` and swaps in a
    directory manifest of three distinct frames, ordered by path with the id pass
    restarting its own ordinal at zero. A direct ``observe`` reply and the ``status``
    replay that returns it must both admit it and hand back the same members, and the
    payload must survive the check unchanged [CITED: VISION_SDK_CONTRACT.md:14,28].
    """
    record = manifest_observation()
    expected = copy.deepcopy(record)
    keys = member_keys(record)
    assert keys == [
        ("frames/0001.png", 0, "cam-a"),
        ("frames/0002.png", 1, "cam-a"),
        ("frames/id-0001.png", 0, "cam-a"),
    ]
    assert len(set(keys)) == len(keys) == 3, "the admitted members are not distinct"
    assert record["samples"] == observation()["samples"], "the manifest moved the samples"

    direct = wire.check_reply(WIRE, OPS, reply("observe", "ok", 0, record))
    assert direct["data"] is not expected, "the direct payload cannot be its own oracle"
    assert direct["data"] == expected, "the direct observation changed the manifest it admits"
    assert member_keys(direct["data"]) == keys
    assert wire.check_inputs(WIRE, record["source"]) == record["source"]

    original = reply("observe", "ok", 0, record)
    replayed = wire.check_reply(WIRE, OPS, reply("status", "ok", 0, status_replay_record(copy.deepcopy(original))))
    assert (replayed["data"]["op"], replayed["data"]["status"], replayed["data"]["rc"]) == ("observe", "ok", 0)
    assert replayed["data"]["data"] is not record, "the replay aliased the direct payload"
    assert member_keys(replayed["data"]["data"]) == keys
    assert replayed["data"]["data"] == expected
    assert record == expected, "check_reply mutated the caller's payload"

    # Polarity control, so admission and refusal are read at the same entrance: two
    # witnesses of one path and ordinal are ordered by camera, and this pair is not.
    control = manifest_observation(
        [
            {"ref": ref("frames/0001.png"), "role": "beauty", "frame": "0001", "ordinal": 0, "camera_id": "cam-b"},
            {"ref": ref("frames/0001.png"), "role": "id_pass", "frame": "0001", "ordinal": 0, "camera_id": "cam-a"},
        ]
    )
    assert control["samples"] == expected["samples"], "the control moved the samples"
    err = expect_refusal(
        "INPUT_INVALID",
        "input manifest is not sorted by path, ordinal and camera",
        wire.check_reply,
        WIRE,
        OPS,
        reply("observe", "ok", 0, control),
    )
    assert (err.status, err.rc) == ("invalid", 3)

    control["source"][0]["ref"]["members"].reverse()
    assert member_keys(control) == [("frames/0001.png", 0, "cam-a"), ("frames/0001.png", 0, "cam-b")]
    admitted = wire.check_reply(WIRE, OPS, reply("observe", "ok", 0, control))
    assert member_keys(admitted["data"]) == [("frames/0001.png", 0, "cam-a"), ("frames/0001.png", 0, "cam-b")]
    assert control["samples"] == expected["samples"], "the control moved the samples"


def test_observation_source_members_duplicate():
    """Only one member is repeated in place, and both entrances refuse it.

    The repeat sits next to its twin, so the list stays sorted and the refusal comes
    from the distinctness rule rather than from the order rule behind it. The outer
    replay bindings keep the original terminal ``observe`` op, status and rc, so the
    status entrance reaches that rule and not a replay-binding guard. Removing the
    repeat restores both entrances.
    """
    pristine = reply("observe", "ok", 0, manifest_observation())
    record = manifest_observation()
    expected = copy.deepcopy(record)
    members = record["source"][0]["ref"]["members"]
    members.insert(2, copy.deepcopy(members[1]))
    keys = member_keys(record)
    assert [key[0] for key in keys] == [
        "frames/0001.png",
        "frames/0002.png",
        "frames/0002.png",
        "frames/id-0001.png",
    ]
    assert keys[1] == keys[2], "the repeated member is not an exact repeat of its twin"
    assert keys == sorted(keys, key=lambda key: (key[0], -1 if key[1] is None else key[1], key[2] or "")), (
        "the repeat left the manifest out of order, so the control would prove the wrong rule"
    )
    assert len(set(keys)) == 3, "the repeat did not collapse one member key onto another"
    assert record["samples"] == expected["samples"], "the duplicate moved the samples"

    direct = reply("observe", "ok", 0, record)
    err = expect_refusal("INPUT_INVALID", "duplicate input manifest member", wire.check_reply, WIRE, OPS, direct)
    assert (err.status, err.rc) == ("invalid", 3)

    replayed = reply("status", pristine["status"], pristine["rc"], status_replay_record(copy.deepcopy(direct)))
    assert (replayed["status"], replayed["rc"]) == ("ok", 0)
    assert (replayed["data"]["op"], replayed["data"]["status"], replayed["data"]["rc"]) == ("observe", "ok", 0)
    err = expect_refusal("INPUT_INVALID", "duplicate input manifest member", wire.check_reply, WIRE, OPS, replayed)
    assert (err.status, err.rc) == ("invalid", 3)

    del members[2]
    assert member_keys(record) == member_keys(expected), "removing the repeat did not restore the members"
    restored = reply("observe", "ok", 0, record)
    assert wire.check_reply(WIRE, OPS, restored)["data"] == expected, "restoring the member did not restore the payload"
    restored_replay = reply("status", "ok", 0, status_replay_record(copy.deepcopy(restored)))
    assert wire.check_reply(WIRE, OPS, restored_replay)["data"]["data"] == expected


def test_observation_source_members_order():
    """The same three distinct members, reversed, are refused on both entrances.

    Nothing is added, removed or repeated, so the paths are the admission rule's own
    sort key and the reversal breaks the order alone. Restoring the original order
    restores both entrances.
    """
    pristine = reply("observe", "ok", 0, manifest_observation())
    record = manifest_observation()
    expected = copy.deepcopy(record)
    members = record["source"][0]["ref"]["members"]
    members.reverse()
    keys = member_keys(record)
    assert [key[0] for key in keys] == ["frames/id-0001.png", "frames/0002.png", "frames/0001.png"]
    assert len(set(keys)) == len(keys) == 3, "the reversed members are not distinct"
    assert keys != sorted(keys, key=lambda key: (key[0], -1 if key[1] is None else key[1], key[2] or ""))
    assert record["samples"] == expected["samples"], "the reversal moved the samples"

    direct = reply("observe", "ok", 0, record)
    err = expect_refusal(
        "INPUT_INVALID",
        "input manifest is not sorted by path, ordinal and camera",
        wire.check_reply,
        WIRE,
        OPS,
        direct,
    )
    assert (err.status, err.rc) == ("invalid", 3)

    replayed = reply("status", pristine["status"], pristine["rc"], status_replay_record(copy.deepcopy(direct)))
    assert (replayed["status"], replayed["rc"]) == ("ok", 0)
    assert (replayed["data"]["op"], replayed["data"]["status"], replayed["data"]["rc"]) == ("observe", "ok", 0)
    err = expect_refusal(
        "INPUT_INVALID",
        "input manifest is not sorted by path, ordinal and camera",
        wire.check_reply,
        WIRE,
        OPS,
        replayed,
    )
    assert (err.status, err.rc) == ("invalid", 3)

    members.reverse()
    assert record == expected, "restoring the order did not restore the bytes"
    restored = reply("observe", "ok", 0, record)
    assert wire.check_reply(WIRE, OPS, restored)["data"] == expected, "restoring the order did not restore the payload"
    restored_replay = reply("status", "ok", 0, status_replay_record(copy.deepcopy(restored)))
    assert wire.check_reply(WIRE, OPS, restored_replay)["data"]["data"] == expected


def test_input_manifest():
    manifest = {
        "schema": "vp.vision.input_manifest/v1",
        "members": [
            {"ref": ref("frames/0001.png"), "role": "beauty", "frame": "0001", "ordinal": 0, "camera_id": "cam-a"},
            {"ref": ref("frames/0002.png"), "role": "beauty", "frame": "0002", "ordinal": 1, "camera_id": "cam-a"},
            {"ref": ref("frames/id-0001.png"), "role": "id_pass", "frame": "0001", "ordinal": 0, "camera_id": "cam-a"},
        ],
    }
    entry = {"role": "frames", "root_id": "in-root", "ref": manifest}
    assert wire.check_inputs(WIRE, [entry])[0]["ref"]["members"][1]["ordinal"] == 1


def test_roundtrip():
    vectors = 0
    for row in OPS["verbs"]:
        op = row["op"]
        payload = DATA[op]()
        pair = {"request": request(op), "reply": reply(op, "ok", 0, payload)}
        wire.check_request(WIRE, OPS, pair["request"])
        wire.check_reply(WIRE, OPS, pair["reply"])
        decoded = json.loads(json.dumps(pair, sort_keys=True, allow_nan=False))
        assert decode_request(decoded["request"]) == pair["request"]
        assert decode_reply(decoded["reply"]) == pair["reply"]
        assert decoded["reply"]["status"] == "ok" and decoded["reply"]["rc"] == 0
        assert decoded["reply"]["refusal"] is None
        vectors += 1
    for row in OPS["outcomes"]:
        if row["code"] is None:
            continue
        payload = refusal(row["code"], upstream_rc=7)
        answer = reply("capabilities", row["status"], row["rc"], None, payload)
        wire.check_reply(WIRE, OPS, answer)
        decoded = decode_reply(json.loads(json.dumps(answer, sort_keys=True, allow_nan=False)))
        assert decoded["refusal"]["literal"] == "provider refused"
        assert decoded["refusal"]["upstream_rc"] == 7
        assert decoded["refusal"]["code"] == row["code"]
        assert decoded["status"] == row["status"] and decoded["rc"] == row["rc"]
        vectors += 1
    assert vectors == 18


def decode_request(value):
    return wire.check_request(WIRE, OPS, value)["body"] and value


def decode_reply(value):
    wire.check_reply(WIRE, OPS, value)
    return value


# ---------------------------------------------------------------- negatives


def test_boolean_ordinal():
    bad = occurrence(0)
    bad["ordinal"] = True
    expect_refusal("INPUT_INVALID", "is not of type 'integer'", wire.check_occurrences, WIRE, [bad])
    expect_refusal(
        "INPUT_INVALID",
        "is not of type 'integer'",
        wire.validate,
        WIRE,
        "input_manifest_member",
        {"ref": ref("a.png"), "role": "beauty", "ordinal": False},
    )


def test_duplicate_question_id():
    body = copy.deepcopy(BODIES["verify"])
    body["questions"]["questions"] = [question("q1"), question("q1", "eye_symmetry")]
    expect_refusal("INPUT_INVALID", "duplicate question ID: q1", wire.check_request, WIRE, OPS, request("verify", body))
    act = copy.deepcopy(BODIES["act"])
    act["expect"] = [question("q-act"), question("q-act", "eye_symmetry")]
    expect_refusal("INPUT_INVALID", "duplicate question ID: q-act", wire.check_request, WIRE, OPS, request("act", act))


def test_unsupported_major():
    bad = request("capabilities")
    bad["schema"] = "vp.vision.request/v2"
    expect_refusal("REQUEST_INVALID", "unsupported major: 2", wire.check_request, WIRE, OPS, bad)
    answer = reply("capabilities", "ok", 0, capabilities())
    answer["schema"] = "vp.vision.reply/v2"
    expect_refusal("REQUEST_INVALID", "unsupported major: 2", wire.check_reply, WIRE, OPS, answer)
    expect_refusal("REQUEST_INVALID", "malformed wire ID", wire.check_request, WIRE, OPS, dict(request("capabilities"), schema="vp.vision.request"))
    expect_refusal(
        "UNSUPPORTED_CAPABILITY",
        "unsupported major",
        wire.negotiate_major,
        [2, 3],
    )


def test_unknown_keys():
    bad = request("capabilities")
    bad["trace"] = {"stage": "dispatch"}
    expect_refusal("REQUEST_INVALID", "unknown envelope key: trace", wire.check_request, WIRE, OPS, bad)
    answer = reply("capabilities", "ok", 0, capabilities())
    answer["attempt"] = "a-1"
    expect_refusal("INPUT_INVALID", "unknown reply key: attempt", wire.check_reply, WIRE, OPS, answer)
    body = copy.deepcopy(BODIES["capabilities"])
    body["major"] = 1
    expect_refusal(
        "INPUT_INVALID",
        "Additional properties are not allowed",
        wire.check_request,
        WIRE,
        OPS,
        request("capabilities", body),
    )


def test_unknown_verb():
    bad = request("capabilities")
    bad["op"] = "capture"
    expect_refusal("REQUEST_INVALID", "unknown envelope verb", wire.check_request, WIRE, OPS, bad)


def test_misplaced_extensions():
    body = copy.deepcopy(BODIES["verify"])
    body["extensions"] = {"vp.vision.ext.clock/v1": {"monotonic_ms": 1}}
    expect_refusal("INPUT_INVALID", "Additional properties are not allowed", wire.check_request, WIRE, OPS, request("verify", body))

    for target_def, record in (
        ("finding", finding()),
        ("refusal", refusal("INPUT_INVALID")),
        ("question", question("q1")),
        ("status_replay", status_replay_record(reply("verify", "ok", 0, result()))),
        ("closed", closed()),
    ):
        mutated = copy.deepcopy(record)
        mutated["extensions"] = {"vp.vision.ext.clock/v1": {"monotonic_ms": 1}}
        expect_refusal("INPUT_INVALID", "Additional properties are not allowed", wire.validate, WIRE, target_def, mutated)


def test_unnegotiated_extensions():
    for profile, key in (("default", "vp.vision.ext.sampler/v1"), ("quick", "vp.vision.clock/v1")):
        payload = request("capabilities")
        payload["extensions"] = {key: {"monotonic_ms": 1}}
        expect_refusal("INPUT_INVALID", "unnegotiated extension", wire.check_request, WIRE, OPS, payload, profile=profile)
    payload = request("capabilities")
    payload["extensions"] = {"vp.vision.ext.clock/v1": {"monotonic_ms": 1}}
    expect_refusal("INPUT_INVALID", "unnegotiated extension profile: live", wire.check_request, WIRE, OPS, payload, profile="live")
    payload["extensions"] = {"vp.vision.ext.clock/v1": {"monotonic_ms": -1}}
    expect_refusal("INPUT_INVALID", "less than the minimum", wire.check_request, WIRE, OPS, payload)


def test_unknown_domain_code():
    expect_refusal(
        "INPUT_INVALID",
        "is not one of",
        wire.check_reply,
        WIRE,
        OPS,
        reply("capabilities", "refused", 5, None, refusal("FOREIGN_CODE")),
    )
    bad = refusal("INPUT_INVALID")
    bad["code"] = "SCHEMA"
    expect_refusal("INPUT_INVALID", "is not one of", wire.check_refusal, WIRE, OPS, bad)
    expect_refusal("INPUT_INVALID", "unknown domain code: FOREIGN_CODE", wire.check_outcome, OPS, "FOREIGN_CODE", "refused", 5)


def test_illegal_pairings():
    for code, status, rc in (
        ("INTERNAL_ERROR", "refused", 5),
        ("POOL_TIMEOUT", "error", 3),
        ("UNCERTAIN_OUTCOME", "incomplete", 3),
        ("POLICY_DENIED", "invalid", 3),
        ("PIN_MISMATCH", "usage", 2),
    ):
        expect_refusal(
            "INPUT_INVALID",
            "illegal",
            wire.check_reply,
            WIRE,
            OPS,
            reply("capabilities", status, rc, None, refusal(code)),
        )
    expect_refusal(
        "INPUT_INVALID", "illegal status/rc pairing: ok/1", wire.check_reply, WIRE, OPS, reply("capabilities", "ok", 1, capabilities())
    )
    expect_refusal(
        "INPUT_INVALID",
        "invalid reply requires a refusal record",
        wire.check_reply,
        WIRE,
        OPS,
        reply("capabilities", "invalid", 3, None),
    )
    expect_refusal(
        "INPUT_INVALID",
        "both data and refusal",
        wire.check_reply,
        WIRE,
        OPS,
        reply("capabilities", "invalid", 3, capabilities(), refusal("INPUT_INVALID")),
    )


def test_non_finite_numbers():
    record = observation()
    record["samples"][0]["value"] = math.nan
    expect_refusal("INPUT_INVALID", "non-finite number at $/data/samples/0/value", wire.check_reply, WIRE, OPS, reply("observe", "ok", 0, record))
    record = observation()
    record["samples"][0]["value"] = math.inf
    expect_refusal("INPUT_INVALID", "non-finite number", wire.check_reply, WIRE, OPS, reply("observe", "ok", 0, record))
    crossing = crosscheck()
    crossing["error_px"] = math.nan
    bad_result = result(findings=[dict(finding(), facts_crosscheck=[crossing])])
    expect_refusal("INPUT_INVALID", "non-finite number", wire.validate, WIRE, "result", bad_result)


def test_ordinal_rules():
    duplicate = [occurrence(2, pts=100), occurrence(2, pts=140)]
    expect_refusal("INPUT_INVALID", "duplicate ordinal: 2", wire.check_occurrences, WIRE, duplicate)
    regression = [occurrence(3), occurrence(2)]
    expect_refusal("INPUT_INVALID", "ordinal regression: 2 after 3", wire.check_occurrences, WIRE, regression)
    negative = occurrence(-1)
    expect_refusal("INPUT_INVALID", "less than the minimum", wire.check_occurrences, WIRE, [negative])


def test_illegal_paths():
    for path in ("/etc/passwd", "../escape.png", "frames/../../escape.png", "frames//x.png", "./x.png"):
        entry = {"path": path, "sha256": sha("x"), "media_type": "image/png"}
        expect_refusal("INPUT_INVALID", "does not match", wire.validate, WIRE, "ref", entry)


def test_input_manifest_order():
    members = [
        {"ref": ref("frames/0002.png"), "role": "beauty", "ordinal": 1},
        {"ref": ref("frames/0001.png"), "role": "beauty", "ordinal": 0},
    ]
    entry = {"role": "frames", "root_id": "in-root", "ref": {"schema": "vp.vision.input_manifest/v1", "members": members}}
    expect_refusal("INPUT_INVALID", "not sorted", wire.check_inputs, WIRE, [entry])
    duplicated = [
        {"ref": ref("frames/0001.png"), "role": "beauty", "ordinal": 0},
        {"ref": ref("frames/0001.png"), "role": "beauty", "ordinal": 0},
    ]
    entry["ref"]["members"] = duplicated
    expect_refusal("INPUT_INVALID", "duplicate input manifest member", wire.check_inputs, WIRE, [entry])


def test_status_replay_mismatch():
    original = reply("verify", "ok", 0, result())
    record = status_replay_record(original)
    record["rc"] = 1
    expect_refusal("INPUT_INVALID", "status replay changes rc", wire.status_replay, original, reply("status", "ok", 0, record))
    record = status_replay_record(original)
    record["data"] = result("fail", [finding(verdict="fail")])
    expect_refusal("INPUT_INVALID", "status replay changes data", wire.status_replay, original, reply("status", "ok", 0, record))
    record = status_replay_record(original)
    expect_refusal("INPUT_INVALID", "does not return the original terminal rc", wire.status_replay, original, reply("status", "fail", 1, record))
    refused_original = reply("capabilities", "invalid", 3, None, refusal("INPUT_INVALID", upstream_rc=9))
    changed = status_replay_record(refused_original)
    changed["refusal"] = dict(changed["refusal"], literal="different")
    expect_refusal("INPUT_INVALID", "status replay changes refusal", wire.status_replay, refused_original, reply("status", "invalid", 3, changed))


def test_wire_document_mutations():
    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["request"]["properties"]["schema"] = {"enum": ["vp.vision.request/v1"]}
    expect_refusal("PIN_MISMATCH", "wire ID is not const", wire.check_wire_document, mutated)

    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["binding"]["properties"]["target"] = {"$ref": "https://example.invalid/target.json"}
    expect_refusal("PIN_MISMATCH", "remote reference", wire.check_wire_document, mutated)

    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["binding"]["properties"]["target"] = {"$ref": "urn:vp:vision:foreign:v1#/$defs/target"}
    expect_refusal("PIN_MISMATCH", "non-local $ref", wire.check_wire_document, mutated)

    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["refusal"]["additionalProperties"] = True
    expect_refusal("PIN_MISMATCH", "not a closed boundary", wire.check_wire_document, mutated)

    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["closed"]["properties"]["schema"]["const"] = "vp.vision.close/v1"
    expect_refusal("PIN_MISMATCH", "does not match $defs/closed", wire.check_wire_document, mutated)

    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["closed"]["additionalProperties"] = True
    expect_refusal("PIN_MISMATCH", "$defs/closed is not a closed boundary", wire.check_wire_document, mutated)

    mutated = copy.deepcopy(WIRE)
    mutated["supported_major"] = 2
    expect_refusal("PIN_MISMATCH", "does not declare major", wire.check_wire_document, mutated)

    mutated = copy.deepcopy(WIRE)
    del mutated["$defs"]["timestamp"]["format"]
    expect_refusal("PIN_MISMATCH", "does not declare the date-time format", wire.check_wire_document, mutated)


def test_removed_verb():
    operations = copy.deepcopy(OPS)
    document = copy.deepcopy(WIRE)
    operations["verbs"] = [row for row in operations["verbs"] if row["op"] != "reopen"]
    document["$defs"]["op"]["enum"] = [op for op in document["$defs"]["op"]["enum"] if op != "reopen"]
    document["$defs"]["request"]["allOf"] = [
        clause
        for clause in document["$defs"]["request"]["allOf"]
        if clause.get("if", {}).get("properties", {}).get("op", {}).get("const") != "reopen"
    ]
    expect_refusal("PIN_MISMATCH", "missing ['reopen']", wire.check_bindings, document, operations, FROZEN)

    only_product = copy.deepcopy(OPS)
    only_product["verbs"] = [row for row in only_product["verbs"] if row["op"] != "close"]
    expect_refusal("PIN_MISMATCH", "verb table mismatch in operations.json", wire.check_bindings, WIRE, only_product, FROZEN)

    only_wire = copy.deepcopy(WIRE)
    only_wire["$defs"]["op"]["enum"] = [op for op in only_wire["$defs"]["op"]["enum"] if op != "status"]
    expect_refusal("PIN_MISMATCH", "verb table mismatch in op enum", wire.check_bindings, only_wire, OPS, FROZEN)


def test_data_identity():
    operations = copy.deepcopy(OPS)
    wire.row_for(operations, "verify")["data"] = "capabilities"
    expect_refusal(
        "INPUT_INVALID",
        "verify data does not carry vp.vision.result/v1",
        wire.check_reply,
        WIRE,
        operations,
        reply("verify", "ok", 0, capabilities()),
    )


def test_operations_wire_binding():
    operations = copy.deepcopy(OPS)
    operations["wire"]["reply"] = "vp.vision.reply/v2"
    expect_refusal("PIN_MISMATCH", "operations wire IDs", wire.check_bindings, WIRE, operations, FROZEN)
    operations = copy.deepcopy(OPS)
    operations["wire"]["major"] = 2
    expect_refusal("PIN_MISMATCH", "operations wire binding", wire.check_bindings, WIRE, operations, FROZEN)
    operations = copy.deepcopy(OPS)
    operations["extensions"]["major"] = 2
    expect_refusal("PIN_MISMATCH", "extension allowlist major", wire.check_bindings, WIRE, operations, FROZEN)


def test_tampered_fixture():
    tampered = copy.deepcopy(FROZEN)
    tampered["verbs"][0]["data_schema_id"] = "vp.vision.session/v1"
    expect_refusal("PIN_MISMATCH", "frozen fixture digest mismatch", wire.check_bindings, WIRE, OPS, tampered)


def test_non_independent_triples():
    operations = copy.deepcopy(OPS)
    operations["verbs"][1]["data"] = "capabilities"
    operations["verbs"][1]["data_schema_id"] = "vp.vision.capabilities/v1"
    expect_refusal("PIN_MISMATCH", "not independent on the data side", wire.check_bindings, WIRE, operations, FROZEN)


def test_body_dispatch():
    expect_refusal(
        "INPUT_INVALID",
        "'observation_ids' is a required property",
        wire.check_request,
        WIRE,
        OPS,
        request("verify", BODIES["close"]),
    )
    body = copy.deepcopy(BODIES["verify"])
    body["observation_ids"] = []
    expect_refusal("INPUT_INVALID", "is too short", wire.check_request, WIRE, OPS, request("verify", body))
    body = copy.deepcopy(BODIES["verify"])
    body["questions"]["questions"] = []
    expect_refusal("INPUT_INVALID", "is too short", wire.check_request, WIRE, OPS, request("verify", body))


def test_refusal_record_shape():
    bad = refusal("INPUT_INVALID")
    bad["retry"] = "later"
    expect_refusal("INPUT_INVALID", "is not one of", wire.check_refusal, WIRE, OPS, bad)
    bad = refusal("INPUT_INVALID")
    bad["literal"] = ""
    expect_refusal("INPUT_INVALID", "too short", wire.check_refusal, WIRE, OPS, bad)
    bad = refusal("INPUT_INVALID")
    bad["upstream_rc"] = 2.5
    expect_refusal("INPUT_INVALID", "is not of type 'integer'", wire.check_refusal, WIRE, OPS, bad)
    assert wire.check_refusal(WIRE, OPS, refusal("INPUT_INVALID", upstream_rc=None))["upstream_rc"] is None


def test_action_and_capability_rules():
    bad = action_result()
    bad["after_id"] = None
    expect_refusal("INPUT_INVALID", "None is not of type 'string'", wire.validate, WIRE, "action_result", bad)

    admitted = action_result()
    admitted["delivery"] = "admitted"
    admitted["after_id"] = None
    admitted["verification"] = None
    assert wire.validate(WIRE, "action_result", admitted)["delivery"] == "admitted"

    for defname, record, fragment in (
        ("capability", capability("ready", "perception_dependency_missing"), "is not of type 'null'"),
        ("capability", capability("unavailable", None), "None is not of type 'string'"),
        ("native_operation", native_operation("ready", "operation_probe_missing"), "is not of type 'null'"),
        ("native_operation", native_operation("unavailable", None, "deploy"), "None is not of type 'string'"),
    ):
        expect_refusal("INPUT_INVALID", fragment, wire.validate, WIRE, defname, record)


def test_timestamp_and_binding():
    bad = session()
    bad["expires_at"] = "2026-11-30 12:00:00"
    expect_refusal("INPUT_INVALID", "does not match", wire.validate, WIRE, "session", bad)
    bad = binding()
    bad["target"]["generation"] = -1
    expect_refusal("INPUT_INVALID", "less than the minimum", wire.validate, WIRE, "binding", bad)
    bad = status_replay_record(reply("verify", "ok", 0, result()))
    bad["status"] = "done"
    expect_refusal("INPUT_INVALID", "is not one of", wire.validate, WIRE, "status_replay", bad)


def test_frozen_marker():
    for mutated in (
        dict(FROZEN, frozen=False),
        dict(FROZEN, schema="vp.vision.operations/v1"),
        dict(FROZEN, wire_schema_ids=["vp.vision.request/v2", "vp.vision.reply/v1", "vp.vision.refusal/v1"]),
    ):
        fragment = "frozen wire schema IDs" if "wire_schema_ids" in mutated and mutated["wire_schema_ids"][0].endswith("v2") else "frozen fixture"
        expect_refusal("PIN_MISMATCH", fragment, wire.check_bindings, WIRE, OPS, mutated)


# ---------------------------------------------------------------- fix round


def test_request_envelope_required():
    for member, fragment in (
        ("request_id", "envelope request_id is not a nonempty string"),
        ("op", "unknown envelope verb"),
        ("body", "envelope body is not an object"),
        ("schema", "malformed wire ID"),
    ):
        payload = request("capabilities")
        del payload[member]
        expect_refusal("REQUEST_INVALID", fragment, wire.check_request, WIRE, OPS, payload)
    empty_id = request("capabilities")
    empty_id["request_id"] = ""
    expect_refusal("REQUEST_INVALID", "envelope request_id is not a nonempty string", wire.check_request, WIRE, OPS, empty_id)
    for wire_id in ("vp.vision.request/v01", "vp.vision.request/v0x", "vp.vision.request/v1 ", "vp.vision.requestv1"):
        payload = request("capabilities")
        payload["schema"] = wire_id
        expect_refusal("REQUEST_INVALID", "wire ID", wire.check_request, WIRE, OPS, payload)
        assert wire.wire_major(wire_id) is None
    canonical = request("capabilities")
    expect_refusal(
        "REQUEST_INVALID",
        "noncanonical wire ID",
        wire.check_request,
        WIRE,
        OPS,
        dict(canonical, schema="vp.vision.request/v01"),
    )
    payload = request("capabilities")
    payload["extensions"] = None
    expect_refusal("REQUEST_INVALID", "is not of type 'object'", wire.check_request, WIRE, OPS, payload)
    answer = reply("capabilities", "ok", 0, capabilities())
    answer["extensions"] = None
    expect_refusal("INPUT_INVALID", "is not of type 'object'", wire.check_reply, WIRE, OPS, answer)
    assert wire.wire_major("vp.vision.request/v1") == 1
    assert WIRE["$defs"]["request"]["properties"]["schema"] == {"const": "vp.vision.request/v1"}


def test_empty_request_id():
    """A reply and a refusal carry an ID or null, never the empty string."""
    expect_refusal(
        "INPUT_INVALID",
        "is not valid under any of the given schemas at /request_id",
        wire.check_reply,
        WIRE,
        OPS,
        reply("capabilities", "ok", 0, capabilities(), request_id=""),
    )
    blank_refusal = refusal("INPUT_INVALID")
    blank_refusal["request_id"] = ""
    expect_refusal("INPUT_INVALID", "is not valid under any of the given schemas", wire.check_refusal, WIRE, OPS, blank_refusal)
    expect_refusal(
        "INPUT_INVALID",
        "is not valid under any of the given schemas",
        wire.check_reply,
        WIRE,
        OPS,
        reply("capabilities", "invalid", 3, None, blank_refusal),
    )
    assert wire.check_reply(WIRE, OPS, reply("capabilities", "ok", 0, capabilities(), request_id=None))["request_id"] is None
    unknown_refusal = refusal("INPUT_INVALID")
    unknown_refusal["request_id"] = None
    assert wire.check_refusal(WIRE, OPS, unknown_refusal)["request_id"] is None
    assert WIRE["$defs"]["reply"]["properties"]["request_id"]["anyOf"] == [
        {"$ref": "urn:vp.vision.wire:v1#/$defs/id"},
        {"type": "null"},
    ]
    assert WIRE["$defs"]["refusal"]["properties"]["request_id"]["anyOf"] == [
        {"$ref": "urn:vp.vision.wire:v1#/$defs/id"},
        {"type": "null"},
    ]


def test_reply_envelope_required():
    bare = {"schema": "vp.vision.reply/v1", "status": "ok", "rc": 0}
    expect_refusal("INPUT_INVALID", "'request_id' is a required property", wire.check_reply, WIRE, OPS, bare)
    for member in ("request_id", "op", "data", "refusal"):
        answer = reply("capabilities", "ok", 0, capabilities())
        del answer[member]
        expect_refusal("INPUT_INVALID", f"'{member}' is a required property", wire.check_reply, WIRE, OPS, answer)
    for member, fragment in (
        ("status", "unknown status"),
        ("rc", "illegal status/rc pairing"),
    ):
        answer = reply("capabilities", "ok", 0, capabilities())
        del answer[member]
        expect_refusal("INPUT_INVALID", fragment, wire.check_reply, WIRE, OPS, answer)
    answer = reply("capabilities", "ok", 0, capabilities())
    del answer["schema"]
    expect_refusal("REQUEST_INVALID", "malformed wire ID", wire.check_reply, WIRE, OPS, answer)
    answer = reply("capabilities", "ok", 0, capabilities())
    answer["schema"] = "vp.vision.reply/v01"
    expect_refusal("REQUEST_INVALID", "noncanonical wire ID", wire.check_reply, WIRE, OPS, answer)
    assert WIRE["$defs"]["reply"]["required"] == [
        "schema",
        "request_id",
        "op",
        "status",
        "rc",
        "data",
        "refusal",
    ]


def test_reply_status_type():
    """A status that is not a string is supplied data, so it gets a coded refusal."""
    for status in ([], ["ok"], {}, {"a": 1}, True, 1):
        answer = reply("capabilities", "ok", 0, capabilities())
        answer["status"] = status
        expect_refusal(
            "INPUT_INVALID", f"unknown status: {status!r}", wire.check_reply, WIRE, OPS, answer
        )


def test_pending_resume_binding():
    binding_record = queued()
    assert binding_record["schema"] == FROZEN["pending_schema_id"]
    assert wire.validate(WIRE, "queued", binding_record)["job_id"] == "job-1"
    expect_refusal(
        "PIN_MISMATCH",
        "frozen pending schema ID",
        wire.check_bindings,
        WIRE,
        OPS,
        dict(FROZEN, pending_schema_id="vp.vision.queued/v2"),
    )
    answer = reply("verify", "pending", 75, binding_record)
    assert wire.check_reply(WIRE, OPS, answer)["rc"] == 75
    expect_refusal(
        "INPUT_INVALID",
        "carries no vp.vision.queued/v1 resume binding",
        wire.check_reply,
        WIRE,
        OPS,
        reply("verify", "pending", 75, None),
    )
    expect_refusal(
        "INPUT_INVALID",
        "is a required property",
        wire.check_reply,
        WIRE,
        OPS,
        reply("open", "pending", 75, {"schema": "vp.vision.queued/v1"}),
    )
    expect_refusal(
        "INPUT_INVALID",
        "carries a success record",
        wire.check_reply,
        WIRE,
        OPS,
        reply("status", "pending", 75, result()),
    )
    body = {key: value for key, value in binding_record.items() if key != "schema"}
    status_body = {"schema": "vp.vision.status/v1", **body}
    validated = wire.check_request(WIRE, OPS, request("status", status_body))
    assert validated["body"]["job_id"] == binding_record["job_id"]
    assert validated["body"]["request_sha256"] == binding_record["request_sha256"]
    expect_refusal(
        "INPUT_INVALID",
        "too short",
        wire.check_request,
        WIRE,
        OPS,
        request("status", dict(status_body, job_id="")),
    )
    assert wire.check_reply(WIRE, OPS, reply("status", "pending", 75, None))["rc"] == 75
    queued_replay = reply("status", "pending", 75, status_replay_record(answer))
    wire.check_reply(WIRE, OPS, queued_replay)
    assert wire.status_replay(answer, queued_replay) == answer
    done = reply("verify", "ok", 0, result())
    replayed = reply("status", "ok", 0, status_replay_record(done))
    wire.check_reply(WIRE, OPS, replayed)
    assert wire.status_replay(done, replayed) == done


def test_status_replay_payload_shape():
    original = reply("verify", "ok", 0, result())
    hollow = status_replay_record(original)
    hollow["data"] = {}
    expect_refusal("INPUT_INVALID", "is a required property", wire.check_reply, WIRE, OPS, reply("status", "ok", 0, hollow))
    expect_refusal(
        "INPUT_INVALID",
        "status replay changes data",
        wire.status_replay,
        original,
        reply("status", "ok", 0, dict(status_replay_record(original), data={})),
    )
    stripped = status_replay_record(original)
    stripped["data"] = {"schema": "vp.vision.result/v1"}
    expect_refusal("INPUT_INVALID", "is a required property", wire.check_reply, WIRE, OPS, reply("status", "ok", 0, stripped))
    swapped = status_replay_record(original)
    swapped["data"] = dict(result(), schema="vp.vision.session/v1")
    expect_refusal("INPUT_INVALID", "vp.vision.result/v1", wire.check_reply, WIRE, OPS, reply("status", "ok", 0, swapped))
    both = status_replay_record(original)
    both["refusal"] = refusal("INPUT_INVALID")
    expect_refusal("INPUT_INVALID", "both data and refusal", wire.check_reply, WIRE, OPS, reply("status", "ok", 0, both))
    missing = status_replay_record(original)
    missing["data"] = None
    expect_refusal("INPUT_INVALID", "carries no success record", wire.check_reply, WIRE, OPS, reply("status", "ok", 0, missing))
    mislabelled = status_replay_record(reply("capabilities", "refused", 5, None, refusal("POLICY_DENIED")))
    mislabelled["refusal"] = dict(mislabelled["refusal"], code="INTERNAL_ERROR")
    expect_refusal("INPUT_INVALID", "illegal", wire.check_reply, WIRE, OPS, reply("status", "refused", 5, mislabelled))


def test_status_replay_json_types():
    original = reply("verify", "ok", 0, result())
    tampered = status_replay_record(original)
    tampered["data"] = json.loads(json.dumps(original["data"]))
    tampered["data"]["results"][0]["coverage"]["activations"] = True
    replay = reply("status", "ok", 0, tampered)
    expect_refusal("INPUT_INVALID", "is not of type 'integer'", wire.check_reply, WIRE, OPS, replay)
    expect_refusal("INPUT_INVALID", "status replay changes data", wire.status_replay, original, replay)
    assert not wire.json_equal({"n": True}, {"n": 1})
    assert not wire.json_equal({"n": 1}, {"n": 1.0})
    assert not wire.json_equal([1], [True])
    assert not wire.json_equal({"n": 1}, {"n": 1, "m": None})
    assert wire.json_equal({"n": [1, 1.0, None]}, {"n": [1, 1.0, None]})


def test_dispatch_body_pin():
    mutated = copy.deepcopy(WIRE)
    for clause in mutated["$defs"]["request"]["allOf"]:
        if clause["if"]["properties"]["op"]["const"] == "capabilities":
            clause["then"]["properties"]["body"]["$ref"] = "urn:vp.vision.wire:v1#/$defs/session_open"
    assert [clause["if"]["properties"]["op"]["const"] for clause in mutated["$defs"]["request"]["allOf"]] == [
        row["op"] for row in FROZEN["verbs"]
    ]
    expect_refusal("PIN_MISMATCH", "request dispatch binds capabilities", wire.check_bindings, mutated, OPS, FROZEN)
    mutated = copy.deepcopy(WIRE)
    for clause in mutated["$defs"]["request"]["allOf"]:
        if clause["if"]["properties"]["op"]["const"] == "close":
            clause["then"]["properties"]["body"]["$ref"] = "urn:vp.vision.wire:v1#/$defs/session_open"
    expect_refusal("PIN_MISMATCH", "request dispatch binds close", wire.check_bindings, mutated, OPS, FROZEN)
    assert wire.check_bindings(WIRE, OPS, FROZEN)["dispatch"] == 8


def test_adverse_outcomes():
    vectors = [
        ("malformed envelope", {"envelope_unparsed": True}, "REQUEST_INVALID", "usage", 2, "never"),
        ("unsupported verb", {"unknown_verb": True}, "REQUEST_INVALID", "usage", 2, "never"),
        ("invalid flags", {"flags_invalid": True}, "REQUEST_INVALID", "usage", 2, "never"),
        ("malformed typed input", {"body_invalid": True}, "INPUT_INVALID", "invalid", 3, "never"),
        (
            "altered bytes under the declared digest",
            {"declared_sha256": sha("declared"), "computed_sha256": sha("observed")},
            "PIN_MISMATCH",
            "invalid",
            3,
            "never",
        ),
        ("required operation absent", {"capability_absent": True}, "UNSUPPORTED_CAPABILITY", "refused", 5, "never"),
        ("known operation on an operator display", {"policy_denied": True}, "POLICY_DENIED", "refused", 5, "never"),
        ("valid handle with a superseded frame", {"frame_superseded": True}, "STALE_OBSERVATION", "refused", 5, "new_observation"),
        ("terminal full-batch wait expires", {"lease_expired": True}, "POOL_TIMEOUT", "incomplete", 3, "tail_resubmit"),
        ("required retained witness expires", {"witness_expired": True}, "EVIDENCE_MISSING", "incomplete", 3, "new_observation"),
        ("delivery acknowledgement lost after send", {"sent": True, "acknowledged": False}, "UNCERTAIN_OUTCOME", "refused", 5, "reconcile"),
        ("provider exception with safe diagnostic", {"provider_exception": True}, "INTERNAL_ERROR", "error", 3, "never"),
    ]
    table = {row["code"]: row for row in OPS["outcomes"]}
    for index, (label, evidence, code, status, rc, retry) in enumerate(vectors):
        record = {
            "op": "verify",
            "request_id": f"req-{index}",
            "stage": "dispatch",
            "literal": label,
            "upstream_rc": index,
            "target": target(),
        }
        record.update(evidence)
        answer = wire.classify_failure(OPS, record)
        assert answer["schema"] == "vp.vision.reply/v1"
        assert (answer["op"], answer["status"], answer["rc"]) == ("verify", status, rc), label
        assert answer["data"] is None
        produced = answer["refusal"]
        assert produced["schema"] == "vp.vision.refusal/v1"
        assert produced["code"] == code, label
        assert produced["literal"] == label
        assert produced["retry"] == retry
        assert produced["upstream_rc"] == index
        assert produced["stage"] == "dispatch"
        assert produced["request_id"] == f"req-{index}"
        assert produced["target"] == target()
        assert (table[code]["status"], table[code]["rc"], table[code]["retry"]) == (status, rc, retry)
        wire.check_reply(WIRE, OPS, answer)
    completed = {
        "op": "verify",
        "request_id": "req-ok",
        "stage": "verify",
        "literal": "completed operation",
        "completed": True,
        "success_data": result(),
    }
    assert wire.classify_failure(OPS, completed)["status"] == "ok"
    wire.check_reply(WIRE, OPS, wire.classify_failure(OPS, completed))
    failed = dict(completed, literal="witnessed semantic failure", completed=None, semantic_fail=True, success_data=result("fail", [finding(verdict="fail")]))
    answer = wire.classify_failure(OPS, failed)
    assert (answer["status"], answer["rc"], answer["refusal"]) == ("fail", 1, None)
    wire.check_reply(WIRE, OPS, answer)
    pending = dict(completed, literal="durable queued job", completed=None, success_data=None, queued_job=queued())
    answer = wire.classify_failure(OPS, pending)
    assert (answer["status"], answer["rc"], answer["data"]) == ("pending", 75, queued())
    wire.check_reply(WIRE, OPS, answer)
    for record, fragment in (
        ({"op": "verify", "request_id": "req-x", "stage": "verify", "literal": "nothing observed"}, "describes no legal outcome"),
        ({"op": "verify", "request_id": "req-x", "stage": "verify", "literal": "x", "body_invalid": 1}, "is not a boolean"),
        ({"op": "verify", "request_id": "req-x", "stage": "verify", "literal": "x", "upstream_rc": True}, "upstream_rc"),
    ):
        expect_refusal("INPUT_INVALID", fragment, wire.classify_failure, OPS, record)


def test_terminal_reply_payload():
    """A terminal reply owes the typed success record of the verb it names.

    classify_failure output is passed to check_reply for both terminal null-code
    outcomes, so a completed operation and a witnessed semantic failure are each
    admitted only with the original typed success_data under exactly ok/0 or fail/1.
    """
    typed_session = session()
    completed = {
        "op": "open",
        "request_id": "req-ok",
        "stage": "open",
        "literal": "completed operation",
        "completed": True,
        "success_data": typed_session,
    }
    answer = wire.classify_failure(OPS, completed)
    assert (answer["status"], answer["rc"], answer["refusal"]) == ("ok", 0, None)
    assert answer["op"] == "open"
    assert answer["data"] is typed_session, "completed operation lost the original success_data"
    admitted = wire.check_reply(WIRE, OPS, answer)
    assert admitted["data"] == typed_session
    assert wire.validate(WIRE, "session", admitted["data"])["expires_at"] == typed_session["expires_at"]

    typed_result = result("fail", [finding(verdict="fail")])
    failed = {
        "op": "verify",
        "request_id": "req-fail",
        "stage": "verify",
        "literal": "witnessed semantic failure",
        "semantic_fail": True,
        "success_data": typed_result,
    }
    answer = wire.classify_failure(OPS, failed)
    assert (answer["status"], answer["rc"], answer["refusal"]) == ("fail", 1, None)
    assert answer["op"] == "verify"
    assert answer["data"] is typed_result, "witnessed failure lost the original success_data"
    admitted = wire.check_reply(WIRE, OPS, answer)
    assert admitted["data"] == typed_result
    assert admitted["data"]["verdict"] == "fail"
    assert admitted["data"]["results"][0]["verdict"] == "fail"

    for label, record in (("completed", completed), ("witnessed failure", failed)):
        stripped = {key: value for key, value in record.items() if key != "success_data"}
        assert "success_data" not in stripped
        err = expect_refusal(
            "INPUT_INVALID",
            "carries no typed success record",
            wire.classify_failure,
            OPS,
            stripped,
        )
        assert (err.status, err.rc) == ("invalid", 3), label
        expect_refusal(
            "INPUT_INVALID",
            "carries no typed success record",
            wire.classify_failure,
            OPS,
            dict(record, success_data=None),
        )
        expect_refusal(
            "INPUT_INVALID",
            "carries no typed success record",
            wire.classify_failure,
            OPS,
            dict(record, success_data=[]),
        )

    for status, rc in (("ok", 0), ("fail", 1)):
        err = expect_refusal("INPUT_INVALID", "names no verb", wire.check_reply, WIRE, OPS, reply(None, status, rc))
        assert (err.status, err.rc) == ("invalid", 3)
        assert OPS["status_rc"][status] == rc
        expect_refusal("INPUT_INVALID", "carries no success record", wire.check_reply, WIRE, OPS, reply("verify", status, rc))

    verdict = result("fail", [finding(verdict="fail")])
    expect_refusal("INPUT_INVALID", "names no verb", wire.check_reply, WIRE, OPS, reply(None, "ok", 0, verdict))

    # Preserved from before this extraction: a malformed envelope is refused as
    # REQUEST_INVALID before any body is read, and a pending reply keeps its binding.
    err = expect_refusal(
        "REQUEST_INVALID",
        "envelope body is not an object",
        wire.check_request,
        WIRE,
        OPS,
        {"schema": "vp.vision.request/v1", "request_id": "req-1", "op": "open", "body": None},
    )
    assert (err.status, err.rc) == ("usage", 2)
    err = expect_refusal(
        "REQUEST_INVALID",
        "unknown envelope key: trace",
        wire.check_request,
        WIRE,
        OPS,
        {"schema": "vp.vision.request/v1", "request_id": "req-1", "op": "open", "body": None, "trace": 1},
    )
    assert (err.status, err.rc) == ("usage", 2)
    binding_record = queued()
    assert wire.check_reply(WIRE, OPS, reply("verify", "pending", 75, binding_record))["data"] == binding_record
    expect_refusal(
        "INPUT_INVALID",
        "carries no vp.vision.queued/v1 resume binding",
        wire.check_reply,
        WIRE,
        OPS,
        reply("verify", "pending", 75),
    )
    assert wire.check_reply(WIRE, OPS, reply("status", "pending", 75))["rc"] == 75


def test_terminal_payload_schema():
    completed = {
        "op": "open", "request_id": "req-open", "stage": "open",
        "literal": "completed operation", "completed": True,
    }
    for payload, fragment in (
        ({}, "'schema' is a required property"),
        ({"schema": "vp.vision.session/v1"}, "'binding' is a required property"),
        (reopened(), "session:"),
    ):
        err = expect_refusal(
            "INPUT_INVALID", fragment, wire.classify_failure, OPS,
            dict(completed, success_data=payload),
        )
        assert (err.status, err.rc) == ("invalid", 3)
    answer = wire.classify_failure(OPS, dict(completed, success_data=session()))
    assert wire.check_reply(WIRE, OPS, answer) == answer


def test_terminal_verdict_fold():
    passing = result()
    failing = result("fail", [finding("q1", "fail")])
    assert wire.check_reply(WIRE, OPS, reply("verify", "ok", 0, passing))["data"] is passing
    assert wire.check_reply(WIRE, OPS, reply("verify", "fail", 1, failing))["data"] is failing

    for status, rc, payload, code, fragment in (
        ("ok", 0, failing, "INPUT_INVALID", "folds to fail"),
        ("fail", 1, passing, "INPUT_INVALID", "folds to pass"),
        ("ok", 0, dict(passing, verdict="fail"), "INPUT_INVALID", "reports verdict fail"),
        ("ok", 0, result("incomplete", [finding("q1", "unknown")]),
         "EVIDENCE_MISSING", "incomplete fold"),
        ("ok", 0, result("pass", [finding("q1", "unknown")]),
         "EVIDENCE_MISSING", "incomplete fold"),
        ("ok", 0, result("incomplete", []), "EVIDENCE_MISSING", "incomplete fold"),
        ("ok", 0, result("pass", [finding("q1", "pass"), finding("q1", "pass")]),
         "INPUT_INVALID", "duplicate finding ID: q1"),
        ("fail", 1, result("fail", [finding("q1", "fail"), finding("q1", "unknown")]),
         "INPUT_INVALID", "duplicate finding ID: q1"),
        ("ok", 0, result("pass", [dict(finding(), coverage=dict(coverage(), required=[]))]),
         "EVIDENCE_MISSING", "incomplete fold"),
    ):
        direct = reply("verify", status, rc, payload)
        replay = reply("status", status, rc, status_replay_record(direct))
        for candidate in (direct, replay):
            err = expect_refusal(code, fragment, wire.check_reply, WIRE, OPS, candidate)
            expected = "invalid" if code == "INPUT_INVALID" else "incomplete"
            assert (err.status, err.rc) == (expected, 3)


def test_classification_completed_verification():
    missing = dict(refusal("EVIDENCE_MISSING", "required frame missing", 7), stage="evidence")
    timeout = dict(refusal("POOL_TIMEOUT", "full leg lease expired", 3), stage="pool")
    failing = result("fail", [finding("q1", "fail"), finding("q2", "unknown")], [timeout])
    completed = {
        "op": "verify", "request_id": "req-1", "stage": "verify",
        "literal": "completed verification", "completed": True, "lease_expired": True,
    }

    answer = wire.classify_failure(OPS, dict(completed, success_data=failing))
    assert (answer["status"], answer["rc"], answer["refusal"]) == ("fail", 1, None)
    assert answer["data"] is failing
    assert answer["data"]["refusals"] == [timeout]
    assert wire.check_reply(WIRE, OPS, answer) == answer
    replay = reply("status", "fail", 1, status_replay_record(answer))
    assert wire.check_reply(WIRE, OPS, replay) == replay

    for first, second, retry in (
        (missing, timeout, "new_observation"),
        (timeout, missing, "tail_resubmit"),
    ):
        unsettled = result("incomplete", [finding("q1", "unknown"), finding("q2", "unknown")],
                           [first, second])
        answer = wire.classify_failure(OPS, dict(
            completed, success_data=unsettled, witness_expired=True,
        ))
        assert (answer["status"], answer["rc"], answer["data"]) == ("incomplete", 3, None)
        assert answer["refusal"] == dict(first, retry=retry)
        assert wire.check_reply(WIRE, OPS, answer) == answer
        replay = reply("status", "incomplete", 3, status_replay_record(answer))
        assert wire.check_reply(WIRE, OPS, replay) == replay
        err = expect_refusal(
            first["code"], "incomplete fold", wire.check_reply, WIRE, OPS,
            reply("verify", "ok", 0, unsettled),
        )
        assert (err.status, err.rc) == ("incomplete", 3)

    for flag, code, status, rc in (
        ("policy_denied", "POLICY_DENIED", "refused", 5),
        ("body_invalid", "INPUT_INVALID", "invalid", 3),
        ("provider_exception", "INTERNAL_ERROR", "error", 3),
    ):
        blocked = wire.classify_failure(OPS, dict(completed, success_data=failing, **{flag: True}))
        assert (blocked["status"], blocked["rc"], blocked["refusal"]["code"]) == (status, rc, code)
        assert wire.check_reply(WIRE, OPS, blocked) == blocked


def test_classification_verify_fold_without_adapter_flags():
    timeout = refusal("POOL_TIMEOUT", "full leg lease expired", 3)
    passing = result()
    failing = result("fail", [finding("q1", "fail"), finding("q2", "unknown")], [timeout])
    unsettled = result("incomplete", [finding("q1", "unknown")])
    for payload, flags, status, rc, code in (
        (passing, {}, "ok", 0, None),
        (failing, {"lease_expired": True}, "fail", 1, None),
        (unsettled, {"lease_expired": True}, "incomplete", 3, "EVIDENCE_MISSING"),
    ):
        answer = wire.classify_failure(OPS, {
            "op": "verify",
            "request_id": "req-fold",
            "literal": "completed verification",
            "success_data": payload,
            **flags,
        })
        assert (answer["status"], answer["rc"]) == (status, rc)
        if code is None:
            assert answer["data"] is payload
            assert answer["refusal"] is None
        else:
            assert answer["data"] is None
            assert answer["refusal"]["code"] == code
        assert wire.check_reply(WIRE, OPS, answer) == answer
        replay = reply("status", status, rc, status_replay_record(answer))
        assert wire.check_reply(WIRE, OPS, replay) == replay
        assert wire.status_replay(answer, replay) == answer


def test_verify_verdict_pin():
    widened = copy.deepcopy(WIRE)
    widened["$defs"]["result"]["properties"]["verdict"]["enum"].append("unknown")
    optional = copy.deepcopy(WIRE)
    optional["$defs"]["result"]["required"].remove("verdict")
    unknown_result = dict(result(), verdict="unknown")
    missing_verdict = result()
    del missing_verdict["verdict"]

    for document, payload, fragment in (
        (widened, unknown_result, "verdict enum must contain exactly"),
        (optional, missing_verdict, "must require verdict"),
    ):
        err = expect_refusal("PIN_MISMATCH", fragment, wire.check_bindings, document, OPS, FROZEN)
        assert (err.status, err.rc) == ("invalid", 3)
        direct = reply("verify", "ok", 0, payload)
        replay = reply("status", "ok", 0, status_replay_record(direct))
        for candidate in (direct, replay):
            err = expect_refusal(
                "INPUT_INVALID", "invalid or missing verification verdict",
                wire.check_reply, document, OPS, candidate,
            )
            assert (err.status, err.rc) == ("invalid", 3)


def test_timestamp_calendar():
    """A leap second is legal only at the end of a minute, never at a stray second."""
    for stamp in (
        "2026-11-30T12:00:00Z",
        "2024-02-29T00:00:00Z",
        "2026-02-28T23:59:59.500Z",
        "2026-06-30T23:59:60Z",
    ):
        record = session()
        record["expires_at"] = stamp
        assert wire.validate(WIRE, "session", record)["expires_at"] == stamp
    for stamp in (
        "2026-02-31T12:00:00Z",
        "2025-02-29T12:00:00Z",
        "2026-13-01T12:00:00Z",
        "2026-11-30T25:00:00Z",
        "2026-11-30T12:60:00Z",
        "2026-04-31T00:00:00Z",
        "2026-11-30T12:00:61Z",
        "2026-11-30T12:00:99Z",
        "2026-11-30T12:00:60Z",
        "2026-11-30T00:00:60Z",
        "2026-11-30T23:58:60Z",
        "2026-01-15T12:34:60Z",
    ):
        record = session()
        record["expires_at"] = stamp
        expect_refusal("INPUT_INVALID", "is not a 'date-time'", wire.validate, WIRE, "session", record)
    out_of_range = session()
    out_of_range["expires_at"] = "2026-11-30T12:00:99Z"
    expect_refusal(
        "INPUT_INVALID",
        "is not a 'date-time'",
        wire.check_reply,
        WIRE,
        OPS,
        reply("open", "ok", 0, out_of_range),
    )
    stray_leap = session()
    stray_leap["expires_at"] = "2026-11-30T12:00:60Z"
    expect_refusal(
        "INPUT_INVALID",
        "is not a 'date-time'",
        wire.check_reply,
        WIRE,
        OPS,
        reply("open", "ok", 0, stray_leap),
    )
    assert WIRE["$defs"]["timestamp"]["format"] == "date-time"
    assert wire.is_rfc3339_instant("2026-06-30T23:59:60Z") is True
    assert wire.is_rfc3339_instant("2026-12-31T23:59:60Z") is True
    assert wire.is_rfc3339_instant("2026-11-30T12:00:60Z") is False
    assert wire.is_rfc3339_instant("2026-11-30T00:00:60Z") is False
    assert wire.is_rfc3339_instant("2026-11-30T23:58:60Z") is False
    assert wire.is_rfc3339_instant("2026-01-15T12:34:60Z") is False
    assert wire.is_rfc3339_instant("2026-11-30T12:00:61Z") is False
    assert wire.is_rfc3339_instant("2026-06-30T23:59:99Z") is False
    assert wire.is_rfc3339_instant("2026-02-31T23:59:60Z") is False
    assert wire.is_rfc3339_instant("2026-06-31T23:59:60Z") is False
    assert wire.is_rfc3339_instant(17) is True


def test_replay_envelope_status_rc():
    """The replay envelope returns the retained terminal status and rc of the original.

    Driven through check_reply, so the guard that binds a status replay to its own
    envelope is exercised on the public path rather than through the helper alone.
    """
    original = reply("verify", "ok", 0, result())
    expect_refusal(
        "INPUT_INVALID",
        "status replay status/rc mismatch: ok/0 against fail/1",
        wire.check_reply,
        WIRE,
        OPS,
        reply("status", "fail", 1, status_replay_record(original)),
    )
    pending = reply("verify", "pending", 75, queued())
    expect_refusal(
        "INPUT_INVALID",
        "status replay status/rc mismatch: pending/75 against ok/0",
        wire.check_reply,
        WIRE,
        OPS,
        reply("status", "ok", 0, status_replay_record(pending)),
    )
    assert wire.check_reply(WIRE, OPS, reply("status", "ok", 0, status_replay_record(original)))["rc"] == 0
    assert wire.check_reply(WIRE, OPS, reply("status", "pending", 75, status_replay_record(pending)))["rc"] == 75


def test_replay_envelope_refusal():
    """A replay envelope states its one outcome in the record, never beside it."""
    original = reply("verify", "ok", 0, result())
    expect_refusal(
        "INPUT_INVALID",
        "status replay carries both a replay record and a refusal",
        wire.check_reply,
        WIRE,
        OPS,
        reply("status", "ok", 0, status_replay_record(original), refusal("INTERNAL_ERROR")),
    )
    refused = reply("capabilities", "invalid", 3, None, refusal("INPUT_INVALID", upstream_rc=9))
    expect_refusal(
        "INPUT_INVALID",
        "status replay carries both a replay record and a refusal",
        wire.check_reply,
        WIRE,
        OPS,
        reply("status", "invalid", 3, status_replay_record(refused), refusal("POLICY_DENIED")),
    )
    admitted = reply("status", "invalid", 3, status_replay_record(refused))
    assert wire.check_reply(WIRE, OPS, admitted)["refusal"] is None
    assert admitted["data"]["refusal"]["code"] == "INPUT_INVALID"


def test_nested_status_replay():
    """A replay of a status reply re-validates the record it carries, level by level."""
    failed = reply("verify", "fail", 1, result("fail", [finding(verdict="fail")]))
    inner = status_replay_record(failed)
    expect_refusal(
        "INPUT_INVALID",
        "status replay status/rc mismatch: fail/1 against ok/0",
        wire.check_reply,
        WIRE,
        OPS,
        reply("status", "ok", 0, status_replay_record(reply("status", "ok", 0, inner))),
    )
    refused = reply("open", "refused", 5, None, refusal("POLICY_DENIED"))
    middle = status_replay_record(refused)
    expect_refusal(
        "INPUT_INVALID",
        "status replay status/rc mismatch: refused/5 against ok/0",
        wire.check_reply,
        WIRE,
        OPS,
        reply("status", "ok", 0, status_replay_record(reply("status", "ok", 0, middle))),
    )
    consistent = reply("status", "fail", 1, status_replay_record(reply("status", "fail", 1, inner)))
    assert wire.check_reply(WIRE, OPS, consistent)["data"]["data"]["rc"] == 1
    assert consistent["data"]["data"]["status"] == "fail"


def test_live_path_refused():
    marker = UNIT / "tests" / "run_scoped.sh"
    text = marker.read_text(encoding="utf-8")
    assert "--live" not in text
    assert "Live execution is AUSENTE" in text


# ------------------------------------------- schema resources and exact integers


def test_schema_resource_mapping():
    """Every named record carries its urn resource beside the wire ID it hashes."""
    records = wire.record_ids(WIRE)
    mapping = wire.check_schema_ids(WIRE)
    assert len(records) == len(mapping) == 22
    assert wire.urn_for_record("result") == "urn:vp:vision:result:v1"
    assert wire.record_for_urn("urn:vp:vision:result:v1") == "result"
    for name, schema_id in records.items():
        urn = wire.urn_for_record(name)
        assert schema_id == f"vp.vision.{name}/v1"
        assert WIRE["$defs"][name]["$id"] == urn
        assert WIRE["$defs"][name]["properties"]["schema"]["const"] == schema_id
        assert mapping[schema_id] == urn
    for name in ("request", "reply", "refusal"):
        assert mapping[f"vp.vision.{name}/v1"] == wire.urn_for_record(name)
    for row in OPS["verbs"]:
        assert mapping[row["body_schema_id"]] == wire.urn_for_record(row["body"])
        assert mapping[row["data_schema_id"]] == wire.urn_for_record(row["data"])
    summary = wire.check_wire_document(WIRE)
    assert summary["schema_ids"] == len(records)
    assert summary["consts"] == len(records)
    assert wire.WIRE_SCHEMA_ID not in mapping.values()


def test_schema_validation_by_urn():
    resources = {
        definition["$id"]: definition
        for definition in WIRE["$defs"].values()
        if "$id" in definition
    }
    resources[WIRE["$id"]] = WIRE
    examples = {
        "request": request("open"),
        "reply": reply("open", "ok", 0, session()),
        "refusal": refusal("INPUT_INVALID"),
    }
    for row in OPS["verbs"]:
        examples[row["body"]] = BODIES[row["op"]]
        examples[row["data"]] = DATA[row["op"]]()
    for name, value in examples.items():
        urn = wire.urn_for_record(name)
        schema = resources[urn]
        resolver = jsonschema.RefResolver(urn, schema, store=resources)
        validator = jsonschema.Draft202012Validator(schema, resolver=resolver)
        with patch.object(resolver, "resolve_remote", side_effect=AssertionError("retrieval attempted")):
            validator.validate(value)
            assert not validator.is_valid(dict(value, schema="vp.vision.foreign/v1"))
        assert wire.validator(WIRE, urn).is_valid(value)
    fractional = session()
    fractional["binding"]["target"]["generation"] = 3.0
    expect_refusal(
        "INPUT_INVALID", "generation is not an exact integer",
        wire.validate, WIRE, "urn:vp:vision:session:v1", fractional,
    )


def test_dangling_local_reference():
    mutated = copy.deepcopy(WIRE)
    target_ref = mutated["$defs"]["session_open"]["properties"]["environment"]
    target_ref["$ref"] = target_ref["$ref"].rsplit("/", 1)[0] + "/missing_environment"
    err = expect_refusal(
        "PIN_MISMATCH", "dangling local $ref", wire.check_bindings, mutated, OPS, FROZEN,
    )
    assert (err.status, err.rc) == ("invalid", 3)
    assert "missing_environment" in err.literal


def test_local_reference_cycles():
    self_cycle = copy.deepcopy(WIRE)
    self_cycle["$defs"]["id"] = {"$ref": f"{wire.WIRE_DEFINITION_PREFIX}id"}
    indirect_cycle = copy.deepcopy(WIRE)
    indirect_cycle["$defs"]["id"] = {"allOf": [{"$ref": f"{wire.WIRE_DEFINITION_PREFIX}sha256"}]}
    indirect_cycle["$defs"]["sha256"] = {"$ref": f"{wire.WIRE_DEFINITION_PREFIX}id"}
    for document in (self_cycle, indirect_cycle):
        err = expect_refusal(
            "PIN_MISMATCH", "local $ref cycle", wire.check_bindings, document, OPS, FROZEN,
        )
        assert (err.status, err.rc) == ("invalid", 3)
        with patch.object(jsonschema, "Draft202012Validator", side_effect=AssertionError("constructed a validator")):
            err = expect_refusal(
                "PIN_MISMATCH", "local $ref cycle", wire.check_request,
                document, OPS, request("capabilities"),
            )
        assert (err.status, err.rc) == ("invalid", 3)
        assert "$defs/id" in err.literal


def test_wire_metaschema_guard():
    document = copy.deepcopy(WIRE)
    document["$defs"]["id"]["minLength"] = "1"
    err = expect_refusal(
        "PIN_MISMATCH", "invalid Draft 2020-12 wire schema", wire.check_bindings, document, OPS, FROZEN,
    )
    assert (err.status, err.rc) == ("invalid", 3)
    assert "$defs/id/minLength" in err.literal


def test_wire_enum_type_guard():
    document = copy.deepcopy(WIRE)
    document["$defs"]["rc"]["enum"].append(True)
    # A JSON Schema enum permits a boolean alongside integer members. The SDK
    # pins its rc enum more tightly even when no frozen row uses the extra value.
    jsonschema.Draft202012Validator.check_schema(document)
    err = expect_refusal(
        "PIN_MISMATCH", "malformed $defs/rc/enum", wire.check_bindings, document, OPS, FROZEN,
    )
    assert (err.status, err.rc) == ("invalid", 3)


def test_schema_retrieval_disabled():
    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["session_open"]["properties"]["environment"]["$ref"] = (
        "https://example.invalid/environment"
    )
    with patch.object(jsonschema.RefResolver, "resolve_remote",
                      side_effect=AssertionError("retrieval attempted")):
        expect_refusal("PIN_MISMATCH", "environment", wire.check_request,
                       mutated, OPS, request("open"))


def test_schema_resource_mutations():
    """A record with a drifted, foreign, borrowed or missing resource is refused."""
    mutated = copy.deepcopy(WIRE)
    del mutated["$defs"]["result"]["$id"]
    expect_refusal(
        "PIN_MISMATCH",
        "$defs/result carries vp.vision.result/v1 without a schema resource",
        wire.check_wire_document,
        mutated,
    )

    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["session"]["$id"] = "urn:vp:vision:sessions:v1"
    expect_refusal(
        "PIN_MISMATCH",
        "maps vp.vision.session/v1 to urn:vp:vision:sessions:v1, not urn:vp:vision:session:v1",
        wire.check_wire_document,
        mutated,
    )

    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["closed"]["$id"] = wire.WIRE_SCHEMA_ID
    expect_refusal(
        "PIN_MISMATCH",
        "$defs/closed claims the wire document resource",
        wire.check_wire_document,
        mutated,
    )

    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["observe"]["$id"] = "https://example.invalid/observe.json"
    expect_refusal(
        "PIN_MISMATCH",
        "remote reference at $defs/observe/$id",
        wire.check_wire_document,
        mutated,
    )

    mutated = copy.deepcopy(WIRE)
    mutated["$defs"]["finding"]["$id"] = wire.urn_for_record("finding")
    expect_refusal(
        "PIN_MISMATCH",
        "$defs/finding carries the resource urn:vp:vision:finding:v1 without a wire ID const",
        wire.check_wire_document,
        mutated,
    )


def test_exact_integer_admission():
    """A record whose integers are integers is admitted on every verb."""
    schema_only = wire.validator(WIRE, "occurrence")
    assert schema_only.is_valid(occurrence(0)) is True
    loosened = occurrence(0)
    loosened["ordinal"] = 2.0
    # Draft 2020-12 reads 2.0 as an integer: that is the gap this guard closes.
    assert schema_only.is_valid(loosened) is True
    assert wire.validate(WIRE, "occurrence", occurrence(7))["ordinal"] == 7
    for row in OPS["verbs"]:
        assert wire.check_request(WIRE, OPS, request(row["op"]))["op"] == row["op"]
        assert wire.check_reply(WIRE, OPS, reply(row["op"], "ok", 0, DATA[row["op"]]()))["rc"] == 0
    assert wire.check_reply(WIRE, OPS, reply("verify", "ok", 0, result()))["data"]["verdict"] == "pass"
    assert "ordinal" in wire.EXACT_INTEGER_MEMBERS and "generation" in wire.EXACT_INTEGER_MEMBERS


def test_exact_integer_negatives():
    """A zero-fraction number, a boolean or a wrapped float never passes as an integer."""
    body = copy.deepcopy(BODIES["observe"])
    body["binding"]["target"]["generation"] = 3.0
    expect_refusal(
        "INPUT_INVALID",
        "$/body/binding/target/generation is not an exact integer: 3.0",
        wire.check_request,
        WIRE,
        OPS,
        request("observe", body),
    )

    body = copy.deepcopy(BODIES["open"])
    body["accept_major"] = [1, 2.0]
    expect_refusal(
        "INPUT_INVALID",
        "$/body/accept_major/1 is not an exact integer",
        wire.check_request,
        WIRE,
        OPS,
        request("open", body),
    )

    observed = observation()
    observed["samples"][0]["occurrence"]["pts"] = 100.0
    expect_refusal(
        "INPUT_INVALID",
        "observation/samples/0/occurrence/pts is not an exact integer",
        wire.check_reply,
        WIRE,
        OPS,
        reply("observe", "ok", 0, observed),
    )

    measured = result()
    measured["results"][0]["evidence"][0]["bbox"] = [0, 0, 64.0, 64]
    expect_refusal(
        "INPUT_INVALID",
        "result/results/0/evidence/0/bbox/2 is not an exact integer: 64.0",
        wire.check_reply,
        WIRE,
        OPS,
        reply("verify", "ok", 0, measured),
    )

    advertised = capabilities()
    advertised["limits"]["max_frames"] = 100.0
    expect_refusal(
        "INPUT_INVALID",
        "capabilities/limits/max_frames is not an exact integer",
        wire.check_reply,
        WIRE,
        OPS,
        reply("capabilities", "ok", 0, advertised),
    )

    timed = request("capabilities")
    timed["extensions"] = {"vp.vision.ext.clock/v1": {"monotonic_ms": 42.0}}
    expect_refusal(
        "INPUT_INVALID",
        "is not an exact integer: 42.0",
        wire.check_request,
        WIRE,
        OPS,
        timed,
    )


def test_frozen_outcome_triples():
    """The frozen fixture is the independent record of the contract's 13 triples."""
    expected = FROZEN["outcomes"]
    assert wire.check_frozen_outcomes(OPS, FROZEN) == 13
    assert wire.check_bindings(WIRE, OPS, FROZEN)["frozen_outcomes"] == 13
    assert len(expected) == 13
    assert FROZEN["contract"].startswith("VISION_SDK_CONTRACT.md")
    assert wire.rows_digest(expected) == FROZEN["outcomes_sha256"]
    assert all(type(row["rc"]) is int for row in expected)
    assert all(set(row) == {"code", "status", "rc"} for row in expected)
    frozen = {(row["code"], row["status"], row["rc"]) for row in expected}
    table = {(row["code"], row["status"], row["rc"]) for row in wire.outcome_tuples(OPS["outcomes"])}
    assert table == frozen
    assert (None, "ok", 0) in frozen and (None, "fail", 1) in frozen and (None, "pending", 75) in frozen
    assert ("REQUEST_INVALID", "usage", 2) in frozen and ("INTERNAL_ERROR", "error", 3) in frozen
    assert ("STALE_OBSERVATION", "refused", 5) in frozen


def test_frozen_outcome_mutations():
    """A dropped, re-paired, repeated or appended row no longer matches the fixture."""
    operations = copy.deepcopy(OPS)
    operations["outcomes"] = [
        row for row in operations["outcomes"] if row["code"] != "STALE_OBSERVATION"
    ]
    expect_refusal(
        "PIN_MISMATCH",
        "frozen outcome missing: STALE_OBSERVATION/refused",
        wire.check_bindings,
        WIRE,
        operations,
        FROZEN,
    )

    operations = copy.deepcopy(OPS)
    for row in operations["outcomes"]:
        if row["code"] == "POOL_TIMEOUT":
            row["rc"] = 5
    expect_refusal(
        "PIN_MISMATCH",
        "frozen outcome POOL_TIMEOUT/incomplete requires rc 3, candidate has rc 5",
        wire.check_bindings,
        WIRE,
        operations,
        FROZEN,
    )

    operations = copy.deepcopy(OPS)
    for row in operations["outcomes"]:
        if row["code"] == "INTERNAL_ERROR":
            row["rc"] = True
    expect_refusal(
        "PIN_MISMATCH",
        "frozen outcome INTERNAL_ERROR/error requires rc 3, candidate has rc True",
        wire.check_bindings,
        WIRE,
        operations,
        FROZEN,
    )

    operations = copy.deepcopy(OPS)
    operations["outcomes"].append(
        {"code": "NATIVE_FAILURE", "status": "refused", "rc": 5, "retry": "never", "vector": "invented"}
    )
    expect_refusal(
        "PIN_MISMATCH",
        "outcome not frozen: NATIVE_FAILURE/refused",
        wire.check_bindings,
        WIRE,
        operations,
        FROZEN,
    )

    tampered = copy.deepcopy(FROZEN)
    tampered["outcomes"][0]["rc"] = 3
    expect_refusal(
        "PIN_MISMATCH",
        "frozen outcome digest mismatch",
        wire.check_frozen_outcomes,
        OPS,
        tampered,
    )


def test_removed_verb_from_both_tables():
    """Deleting one op from both candidate tables leaves the fixture comparison short."""
    document = copy.deepcopy(WIRE)
    operations = copy.deepcopy(OPS)
    operations["verbs"] = [row for row in operations["verbs"] if row["op"] != "act"]
    document["$defs"]["request"]["allOf"] = [
        clause
        for clause in document["$defs"]["request"]["allOf"]
        if clause["if"]["properties"]["op"]["const"] != "act"
    ]
    # Only the two candidate tables lost the op; the op enum and the fixture still have it.
    assert "act" in document["$defs"]["op"]["enum"]
    assert "act" in [row["op"] for row in FROZEN["verbs"]]
    expect_refusal(
        "PIN_MISMATCH",
        "missing ['act']",
        wire.check_bindings,
        document,
        operations,
        FROZEN,
    )

    operations = copy.deepcopy(OPS)
    operations["verbs"] = [row for row in operations["verbs"] if row["op"] != "close"]
    expect_refusal(
        "PIN_MISMATCH",
        "verb table mismatch in operations.json",
        wire.check_bindings,
        WIRE,
        operations,
        FROZEN,
    )
    summary = wire.check_bindings(WIRE, OPS, FROZEN)
    assert summary["verbs"] == 8
    assert summary["frozen_outcomes"] == len(FROZEN["outcomes"]) == 13


def test_status_replay_original_outcome():
    """Status returns the retained outcome itself, never a repaired version of it."""
    failed = reply("verify", "fail", 1, result("fail", [finding(verdict="fail")]))
    replayed = reply("status", "fail", 1, status_replay_record(failed))
    validated = wire.check_reply(WIRE, OPS, replayed)
    assert (validated["status"], validated["rc"]) == ("fail", 1)
    assert validated["data"]["data"]["verdict"] == "fail"
    assert wire.status_replay(failed, replayed) == failed

    laundered = status_replay_record(failed)
    laundered["data"] = result()
    expect_refusal(
        "INPUT_INVALID",
        "status replay changes data",
        wire.status_replay,
        failed,
        reply("status", "fail", 1, laundered),
    )

    promoted = reply("status", "ok", 0, status_replay_record(failed))
    expect_refusal(
        "INPUT_INVALID",
        "status replay status/rc mismatch: fail/1 against ok/0",
        wire.check_reply,
        WIRE,
        OPS,
        promoted,
    )

    # The retained outcome keeps its own integers: a replay may not restate the
    # original kind version as a zero-fraction number either.
    retyped = status_replay_record(failed)
    retyped["data"]["results"][0]["kind_version"] = 1.0
    expect_refusal(
        "INPUT_INVALID",
        "kind_version is not an exact integer: 1.0",
        wire.check_reply,
        WIRE,
        OPS,
        reply("status", "fail", 1, retyped),
    )


WRAPPER = UNIT / "tests" / "run_scoped.sh"
CHILD_SENTINEL = "U01_WRAPPER_CHILD"


def run_wrapper(command, timeout=180):
    """Run the scoped wrapper as a real process and return (rc, stdout, stderr).

    The child carries a sentinel, so a wrapper whose guard has been removed re-enters
    the suite once instead of without bound; the nested suite then fails at this
    assertion rather than spawning a grandchild, and the control reports the missing
    refusal. The sentinel is checked before it is set and never skipped: an inherited
    value would make a passing control and a nested run indistinguishable, which is
    the failure mode these controls exist to catch.
    """
    assert shutil.which("systemd-run") is not None, "systemd-run is required for the wrapper controls"
    assert CHILD_SENTINEL not in os.environ, (
        f"{CHILD_SENTINEL} is already set, so a nested run cannot be told apart from this "
        "one; unset it to exercise the wrapper refusals"
    )
    environment = dict(os.environ)
    environment[CHILD_SENTINEL] = "1"
    completed = subprocess.run(
        command, capture_output=True, text=True, timeout=timeout, env=environment
    )
    return completed.returncode, completed.stdout, completed.stderr


def assert_no_run(stdout, stderr):
    seen = stdout + stderr
    # The wrapper writes only to stderr, so any standard output means it reached the
    # suite. rc alone no longer separates the two: a nested run that fails on the
    # sentinel assertion also exits 1.
    assert stdout.strip() == "", f"the wrapper wrote to stdout instead of refusing: {stdout[:200]!r}"
    assert "PASS test_" not in seen, "the wrapper ran the suite instead of refusing"
    assert "U01 cgroup memory limits" not in seen, "the wrapper admitted the run"


def test_wrapper_refusal_argument():
    """Any argument reaches the live path, so the wrapper refuses before anything else."""
    for argument in ("--live", "live", "fixture-only"):
        rc, out, err = run_wrapper(["bash", str(WRAPPER), argument])
        assert rc == 2, f"{argument}: rc {rc} is not the refusal code"
        assert "Live execution is AUSENTE." in err, f"{argument}: {err!r}"
        assert_no_run(out, err)


def test_wrapper_refusal_memory_limits():
    """A scope that omits the declared swap ceiling is refused by the effective limits."""
    rc, out, err = run_wrapper(
        [
            "systemd-run",
            "--user",
            "--scope",
            "-p",
            "MemoryHigh=6G",
            "-p",
            "MemoryMax=8G",
            "--",
            "bash",
            str(WRAPPER),
        ]
    )
    assert rc == 1, f"rc {rc} is not the refusal code"
    assert "require MemoryHigh=6G, MemoryMax=8G and MemorySwapMax=0." in err, repr(err)
    assert_no_run(out, err)


def test_wrapper_refusal_scope():
    """A service unit is not the declared user scope, so the wrapper refuses there too."""
    rc, out, err = run_wrapper(
        [
            "systemd-run",
            "--user",
            "--quiet",
            "--wait",
            "--pipe",
            "--collect",
            f"--setenv={CHILD_SENTINEL}=1",
            f"--unit=u01-wrapper-scope-{os.getpid()}",
            "bash",
            str(WRAPPER),
        ]
    )
    assert rc == 1, f"rc {rc} is not the refusal code"
    assert "require the declared systemd user scope." in err, repr(err)
    assert_no_run(out, err)


TESTS = [name for name in sorted(globals()) if name.startswith("test_")]


def main():
    failures = []
    for name in TESTS:
        try:
            globals()[name]()
        except Exception as err:  # noqa: BLE001 - report the exact failing control
            failures.append((name, f"{type(err).__name__}: {err}"))
            print(f"FAIL {name}: {type(err).__name__}: {err}")
        else:
            print(f"PASS {name}")
    summary = {
        "tests": len(TESTS),
        "passed": len(TESTS) - len(failures),
        "failed": len(failures),
        "verified_refusals": len(REFUSALS),
        "refusal_codes": sorted({row["code"] for row in REFUSALS}),
        "verbs": len(OPS["verbs"]),
        "outcomes": len(OPS["outcomes"]),
        "python": sys.version.split()[0],
        "jsonschema": wire.installed_jsonschema_version(),
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
