# SPDX-License-Identifier: AGPL-3.0-only
"""Derive occurrence-scoped correspondences and publish a reopenable pilot."""

from pathlib import Path

from jsonschema import Draft202012Validator

from ..kernel import STATUS, KernelError, canonical_s, load_json, publish
from ..kernel.profiles import is_sha256
from .evidence import (
    MAX_RECORD,
    SCOPE,
    ReceiptPin,
    Refusal,
    digest,
    directory,
    read_pinned,
    reopen_binding,
    reopen_package,
    reopen_video,
    require,
)

PILOT_SCHEMA = "re.live_observe.pilot/v1"
RECEIPT_SCHEMA = "re.live_observe.receipt/v1"
REPORT_NAME = "pilot.json"
ROLES = {
    "joined": ("video", "package", "binding"),
    "video-only": ("video",),
    "code-only": ("package",),
    "live": (),
}
_SCHEMA = Draft202012Validator(load_json(
    Path(__file__).with_name("pilot.schema.json"), profile="S"
))


def _attempt(pin, reader, *args):
    if pin is None:
        return None, {"status": "AUSENTE", "reason": "missing_modality"}
    try:
        require(isinstance(pin, ReceiptPin) and is_sha256(pin.sha256), "invalid_receipt_pin")
        return reader(pin, *args), {"status": "OK"}
    except Refusal as error:
        return None, error.disposition()


def _rebuild(video):
    timeline = video["timeline"]
    states = {}
    transitions = []
    discontinuities = []
    for index, item in enumerate(timeline):
        visible = item["visible"]
        if visible is not None:
            label, bbox = visible["label"], visible["bbox"]
            key = (label, tuple(bbox))
            state = states.setdefault(key, {"label": label, "bbox": bbox, "occurrences": []})
            state["occurrences"].append(index)
        if index == 0:
            continue
        previous = timeline[index - 1]["visible"]
        gap = item["gap_before"]
        if gap in ("privacy_hold", "sampling_gap") or previous is None or visible is None:
            reason = gap if gap in ("privacy_hold", "sampling_gap") else "unavailable_region"
            discontinuities.append({"before": index - 1, "after": index, "reason": reason})
            continue
        before = {"label": previous["label"], "bbox": previous["bbox"]}
        after = {"label": visible["label"], "bbox": visible["bbox"]}
        if before != after:
            transitions.append({"before": index - 1, "after": index, "from": before, "to": after,
                                "trigger": "unknown"})
    prefix = discontinuities[0]["before"] if discontinuities else len(timeline) - 1
    if timeline[0]["visible"] is None:
        prefix = None
    return {"workflow": video["workflow"], "basis": "synthetic_visible_observations",
            "states": list(states.values()), "transitions": transitions,
            "discontinuities": discontinuities, "verified_prefix_through": prefix}


def _match(transition, package):
    facts = package["facts"]
    before, after = transition["from"], transition["to"]
    routes = [fact for fact in facts if fact["kind"] == "renderer_transition"
              and fact["from_label"] == before["label"] and fact["to_label"] == after["label"]
              and fact["from_bbox"] == before["bbox"] and fact["to_bbox"] == after["bbox"]]
    if len(routes) != 1:
        return None, "ambiguous_renderer" if routes else "unmatched_renderer"
    route = routes[0]
    member = route["source"]["member_id"]
    if any(row["kind"] == "unresolved_ipc" and row["source"]["member_id"] == member
           for row in package["unresolved"]):
        return None, "unresolved_ipc"
    candidates = [fact for fact in facts if fact["channel"] == route["channel"]]
    handlers = [fact for fact in candidates if fact["kind"] == "ipc_handler"]
    if len(handlers) != 1:
        return None, "ambiguous_handler" if handlers else "missing_handler"
    if handlers[0]["to_label"] != after["label"]:
        return None, "conflicting_handler"
    calls = [fact for fact in candidates if fact["kind"] == "ipc_call"]
    if len(calls) != 1:
        return None, "ambiguous_call" if calls else "missing_call"
    call = calls[0]
    if call["source"]["member_id"] != member:
        return None, "unsupported_call_member"
    return [route, call, handlers[0]], None


def _links(video, package, rebuild):
    links, residuals = [], []
    for transition in rebuild["transitions"]:
        first, last = transition["before"], transition["after"]
        facts, reason = _match(transition, package)
        if reason is not None:
            residuals.append({"before": first, "after": last, "reason": reason})
            continue
        evidence = [
            {key: video["timeline"][index][key] for key in
             ("ordinal", "pts_ticks", "png_sha256", "rgb_sha256")}
            for index in (first, last)
        ]
        links.append({"kind": "static_correspondence", "occurrences": evidence,
                      "build_sha256": package["build_sha256"], "member_sha256": facts[0]["source"]["member_sha256"],
                      "facts": facts, "runtime_ipc": "AUSENTE", "trigger": "unknown"})
    if not rebuild["transitions"]:
        residuals.append({"reason": "no_supported_visible_transition"})
    return links, residuals


def evaluate(mode, *, video=None, recording_sha256=None, clip_receipt_sha256=None,
             fixture_scope_sha256=None, annotations_sha256=None, dependency_pins=None,
             fixture_admission_sha256=None, obs_preflight_sha256=None,
             package=None, package_sha256=None, workflow_members=None, source_maps=None,
             binding=None):
    """Read selected evidence and return the scoped, path-free pilot report."""
    require(type(mode) is str and mode in ROLES, "unsupported_mode")
    outcomes = {}
    observed = static = rebuild = None
    links, residuals = [], []
    if mode == "live":
        status = "LIVE_EXECUTION_PARKED"
        outcomes["live"] = {"status": "AUSENTE", "reason": "live_admission_absent"}
    else:
        if "video" in ROLES[mode]:
            observed, outcomes["video"] = _attempt(
                video, reopen_video, recording_sha256, clip_receipt_sha256,
                fixture_scope_sha256, annotations_sha256, dependency_pins, fixture_admission_sha256,
                obs_preflight_sha256,
            )
        if "package" in ROLES[mode]:
            static, outcomes["package"] = _attempt(
                package, reopen_package, package_sha256, workflow_members, source_maps,
            )
        if observed is not None:
            rebuild = _rebuild(observed)
        if mode == "joined":
            if observed is None or static is None:
                outcomes["binding"] = {"status": "INCOMPLETE", "reason": "parents_unavailable"}
            else:
                _, outcomes["binding"] = _attempt(binding, reopen_binding, observed, static)
                if outcomes["binding"]["status"] == "OK":
                    links, residuals = _links(observed, static, rebuild)
        complete = all(row["status"] == "OK" for row in outcomes.values()) and not residuals
        status = "OK" if complete else "INCOMPLETE"
    return {"schema": PILOT_SCHEMA, **SCOPE, "mode": mode, "status": status,
            "rc": 0 if status == "OK" else 3, "outcomes": outcomes, "video": observed,
            "package": static, "rebuild_spec": rebuild, "links": links, "residuals": residuals}


def _receipt(report, payload, evidence):
    mode = report["mode"]
    parents = {}
    for role in ROLES[mode]:
        pin = evidence.get(role)
        if isinstance(pin, ReceiptPin) and is_sha256(pin.sha256):
            parents[role] = pin.sha256
    if "video" in ROLES[mode]:
        for name in ("recording", "clip_receipt", "fixture_scope", "annotations",
                     "fixture_admission", "obs_preflight"):
            value = evidence.get(f"{name}_sha256")
            if is_sha256(value):
                parents[name] = value
        dependencies = evidence.get("dependency_pins")
        if type(dependencies) is bytes:
            parents["obs_dependencies"] = digest(dependencies)
    if "package" in ROLES[mode] and is_sha256(evidence.get("package_sha256")):
        parents["package_bytes"] = evidence["package_sha256"]
    return {"schema": RECEIPT_SCHEMA, **SCOPE, "kind": "result", "slot": "LV_WORKFLOW_JOIN",
            "request_id": digest(canonical_s({"mode": mode, "parents": parents})),
            "provider_revision": "lv-workflow-join-fixture-v1", "mode": mode,
            "status": STATUS[report["rc"]], "rc": report["rc"], "terminal": report["status"],
            "parents": parents,
            "metrics": {"wall_ms": None, "peak_rss_bytes": None},
            "absence_reasons": {"wall_ms": "fixture_verification_only",
                                "peak_rss_bytes": "fixture_verification_only"},
            "receipts": [{"schema": PILOT_SCHEMA, "path": REPORT_NAME, "profile": "S",
                          "digest_method": "sha256_strict", "sha256": digest(payload)}]}


def _bundle(mode, evidence):
    report = evaluate(mode, **evidence)
    require(_SCHEMA.is_valid(report), "pilot_contract")
    payload = canonical_s(report)
    receipt = _receipt(report, payload, evidence)
    require(len(payload) <= MAX_RECORD and _SCHEMA.is_valid(receipt), "pilot_contract")
    return report, payload, receipt


def publish_pilot(destination, mode, **evidence):
    """Atomically publish pilot.json and receipt.json under a private parent."""
    _, payload, receipt = _bundle(mode, evidence)
    try:
        publish(destination, {REPORT_NAME: payload}, receipt)
    except KernelError as error:
        raise Refusal(error.code) from None
    return digest(canonical_s(receipt))


def reopen_pilot(destination, receipt_sha256, mode, **evidence):
    """Verify the externally pinned receipt and recompute from external parent pins."""
    require(is_sha256(receipt_sha256), "invalid_receipt_pin")
    with directory(destination) as root_fd:
        sealed_receipt = read_pinned(root_fd, "receipt.json", MAX_RECORD, receipt_sha256)
        report, payload, receipt = _bundle(mode, evidence)
        require(sealed_receipt == canonical_s(receipt), "receipt_replay_mismatch")
        retained = read_pinned(root_fd, REPORT_NAME, MAX_RECORD, digest(payload))
        require(retained == payload, "pilot_replay_mismatch")
    return report
