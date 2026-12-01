# SPDX-License-Identifier: AGPL-3.0-only
"""Evaluate, publish and independently reopen an owned fixture specification."""

from ...kernel import MAX_JSON_BYTES, STATUS, KernelError, canonical_s, publish
from ...kernel.profiles import is_sha256
from ..evidence import MAX_RECORD, SCOPE, ReceiptPin, Refusal, digest, directory, read_pinned, require
from .evidence import JournalPin, LIVE_PARKED, reopen_code, reopen_journal, reopen_video


SCHEMA = "re.live_observe.fixture_spec/v1"
RECEIPT_SCHEMA = "re.live_observe.fixture_spec_receipt/v1"
SPEC_NAME = "spec.json"
MODES = ("video-only", "code-only", "joined", "live")


def _attempt(pin, read, reason, *args):
    if pin is None:
        return None, {"status": "AUSENTE", "reason": "missing_" + reason}
    try:
        return read(pin, *args), {"status": "OK"}
    except Refusal as error:
        return None, error.disposition()
    except (KeyError, OSError, TypeError, ValueError, RuntimeError):
        return None, {"status": "REFUSED", "reason": "invalid_" + reason}


def _join(visual, facts, journal, parents):
    timeline = visual["timeline"]
    require(not visual["unknowns"], "unavailable_visual_occurrence")
    labels = {state["id"]: state["label"] for state in visual["states"]}
    panels = [labels[row["state_id"]] for row in timeline]
    require(journal["panels"] == panels, "journal_panel_sequence_mismatch")
    require("." in journal["inputs"] and visual["alternatives"], "fixture_repeat_or_branch_unavailable")
    edges = {(edge["before"], edge["after"]): edge for edge in visual["transitions"]}
    declarations = {(fact["from"], fact["action"]): fact for fact in facts["actions"]}
    require(len(declarations) == len(facts["actions"]), "ambiguous_handler")
    covered, links = set(), []
    for journal_index, (before, after, action) in enumerate(
        zip(timeline[:-1], timeline[1:], journal["inputs"], strict=True)
    ):
        pair = (before["id"], after["id"])
        source, target = panels[journal_index:journal_index + 2]
        if action == ".":
            require(after["repeat_of"] == before["id"] and pair not in edges,
                    "journal_repeat_mismatch")
            continue
        require(pair in edges and not after["gap_before"], "journal_edge_unavailable")
        key = (source, action)
        fact = declarations.get(key)
        require(fact is not None and fact["to"] == target, "journal_action_mismatch")
        covered.add(key)
        edge = edges[pair]
        links.append({
            "action": action,
            "transition": {field: edge[field] for field in ("before", "after", "from", "to")},
            "occurrences": [before, after],
            "graph_sha256": visual["graph_sha256"],
            "capture_sha256": visual["capture_sha256"],
            "archive_sha256": facts["archive_sha256"],
            "package_facts_sha256": parents["package_facts"],
            "member": facts["member"],
            "span": fact["span"],
            "same_build_receipt_sha256": parents["video"],
            "journal": {"sha256": parents["journal"], "input_index": journal_index},
        })
    require(links and len(links) == len(edges) and covered == declarations.keys(),
            "fixture_transition_coverage_mismatch")
    return links


def evaluate(mode, *, video=None, code=None, journal=None):
    """Evaluate only selected input roles and return a path-free fixture spec."""
    require(type(mode) is str and mode in MODES, "unsupported_mode")
    report = {
        "schema": SCHEMA, **SCOPE, "visibility": "private", "mode": mode,
        "status": "INCOMPLETE", "rc": 3, "parents": {}, "outcomes": {},
        "visual": None, "static_facts": None, "links": [], "unknowns": [],
    }
    outcomes, parents = report["outcomes"], report["parents"]
    if mode == "live":
        report["status"] = LIVE_PARKED
        outcomes["live"] = {"status": "AUSENTE", "reason": "live_admission_absent"}
        return report

    visual_parent = code_parent = None
    if mode in ("video-only", "joined"):
        visual_parent, outcomes["video"] = _attempt(video, reopen_video, "video_evidence")
        if visual_parent is not None:
            report["visual"], video_receipt = visual_parent
            parents["video"] = video.sha256
            report["unknowns"].extend(report["visual"]["unknowns"])
    if mode in ("code-only", "joined"):
        code_parent, outcomes["code"] = _attempt(code, reopen_code, "code_evidence")
        if code_parent is not None:
            report["static_facts"], code_receipt = code_parent
            parents["code"] = code.sha256
            parents["package_facts"] = code_receipt["package_facts_sha256"]

    if mode == "joined":
        try:
            require(visual_parent is not None and code_parent is not None, "modalities_unavailable")
            require(all(video_receipt[key] == code_receipt[key]
                        for key in ("archive_sha256", "package_facts_sha256")), "same_build_mismatch")
            evidence, outcomes["journal"] = _attempt(journal, reopen_journal, "action_journal", video.sha256)
            require(evidence is not None, "journal_unavailable")
            parents["journal"] = journal.sha256
            report["links"] = _join(report["visual"], report["static_facts"], evidence, parents)
            outcomes["join"] = {"status": "OK"}
        except Refusal as error:
            outcomes["join"] = error.disposition()

    if report["static_facts"] and report["static_facts"]["unsupported_ranges"]:
        report["unknowns"].append({"reason": "unsupported_member_ranges"})
    if report["visual"] and report["visual"]["transitions"] and not report["links"]:
        report["unknowns"].append({"reason": "unbound_transition_actions"})
    # Stated limits coexist with a completed unimodal readback.
    if all(row["status"] == "OK" for row in outcomes.values()):
        report["status"], report["rc"] = "OK", 0
    return report


def _bundle(mode, evidence):
    require(mode != "live", LIVE_PARKED)
    report = evaluate(mode, **evidence)
    payload = canonical_s(report)
    require(len(payload) <= MAX_JSON_BYTES, "spec_extent")
    selected = {"video-only": ("video",), "code-only": ("code",), "joined": ("video", "code", "journal")}
    requested = {}
    for role in selected[mode]:
        pin = evidence.get(role)
        if isinstance(pin, ReceiptPin) and is_sha256(pin.sha256):
            requested[role] = pin.sha256
        if role == "journal" and isinstance(pin, JournalPin) and is_sha256(pin.fixture_receipt_sha256):
            requested["journal_fixture_receipt"] = pin.fixture_receipt_sha256
    receipt = {
        "schema": RECEIPT_SCHEMA, **SCOPE, "visibility": "private", "kind": "result",
        "slot": "RFJ_FIXTURE_SPEC", "provider_revision": "rfj-fixture-spec-v1", "mode": mode,
        "request_id": digest(canonical_s({"mode": mode, "parents": requested})),
        "parents": report["parents"], "requested_parents": requested,
        "status": STATUS[report["rc"]], "rc": report["rc"], "terminal": report["status"],
        "metrics": {}, "receipts": [{
            "schema": SCHEMA, "path": SPEC_NAME, "profile": "S",
            "digest_method": "sha256_strict", "sha256": digest(payload),
        }],
    }
    return report, payload, receipt


def publish_spec(destination, mode, **evidence):
    """Publish a fresh private spec and return its receipt SHA-256."""
    _, payload, receipt = _bundle(mode, evidence)
    try:
        publish(destination, {SPEC_NAME: payload}, receipt)
    except KernelError as error:
        raise Refusal(error.code) from None
    return digest(canonical_s(receipt))


def reopen_spec(destination, receipt_sha256, mode, **evidence):
    """Recompute the spec from external pins and compare it with the retained result."""
    require(mode != "live", LIVE_PARKED)
    require(is_sha256(receipt_sha256), "invalid_spec_receipt_pin")
    with directory(destination) as root:
        raw = read_pinned(root, "receipt.json", MAX_RECORD, receipt_sha256)
        report, payload, receipt = _bundle(mode, evidence)
        require(raw == canonical_s(receipt), "spec_receipt_replay_mismatch")
        retained = read_pinned(root, SPEC_NAME, MAX_JSON_BYTES, digest(payload))
        require(retained == payload, "spec_replay_mismatch")
    return report


__all__ = ["JournalPin", "ReceiptPin", "Refusal", "evaluate", "publish_spec", "reopen_spec"]
