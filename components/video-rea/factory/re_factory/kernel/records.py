# SPDX-License-Identifier: AGPL-3.0-only
"""Exit-code law and native Profile S record primitives."""

import re
from graphlib import CycleError, TopologicalSorter

from .profiles import Digest, KernelError, check_json, is_sha256, pointer, sha256_strict, verify_digest

STATUS = {0: "OK", 2: "ERROR", 3: "INCOMPLETE", 4: "STALE", 5: "FAIL", 6: "BUDGET_EXCEEDED"}
_INCOMPLETE = frozenset({3, 4, 6})
_MUTABLE_REVISIONS = frozenset({"main", "master", "latest", "head", "unpinned"})
_STAGE_SCHEMA = re.compile(r"re\.[a-z][a-z0-9_.-]*/v1")


def worst_rc(rcs):
    """Apply the asset-factory precedence, including its empty-set result."""
    values = set()
    for rc in rcs:
        if type(rc) is not int or rc not in STATUS:
            return 2
        values.add(rc)
    if 2 in values:
        return 2
    if 5 in values:
        return 5
    if not values or values & _INCOMPLETE:
        return 3
    return 0


def _text(value):
    return type(value) is str and bool(value.strip())


def _uint(value):
    return type(value) is int and value >= 0


def _positive_int(value):
    return _uint(value) and value > 0


def _object(value):
    return type(value) is dict


def _array(value):
    return type(value) is list


def _require(predicate, path, code="schema_mismatch"):
    if not predicate:
        raise KernelError(code, path)


def _fields(value, path, /, **checks):
    _require(_object(value), path)
    for key, check in checks.items():
        child = pointer(path, key)
        _require(key in value, child, "missing_required")
        _require(check(value[key]), child)


def _record(record, schema):
    check_json(record, "S")
    _require(_object(record) and record.get("schema") == schema, "$/schema")


def compile_plan(plan):
    """Compile a plan in deterministic topological order without mutating the input.

    The plan ID is the strict digest of the compiled content without its ID
    field. A supplied ID is checked against the derived one.
    """
    _record(plan, "re.plan/v1")
    _fields(plan, "$", target=_object, goal_fl=_text, scope=_text, stages=_array,
            pins=_object, policy_sha256=is_sha256)
    _fields(plan["target"], "$/target", artifact_sha256=is_sha256, kind=_text)
    _fields(plan["pins"], "$/pins", contracts=is_sha256, deps_lock=is_sha256)
    _require(plan["stages"], "$/stages")

    stages = {}
    for index, stage in enumerate(plan["stages"]):
        path = pointer("$/stages", index)
        _fields(stage, path, stage_id=_text, role=_text, provider_or_slot=_text,
                mode=_text, budget=_object, parents=_array)
        _fields(stage["budget"], pointer(path, "budget"), wall_ms=_positive_int,
                rss_bytes=_positive_int)
        _require(is_sha256(stage.get("measure_contract_ref")),
                 pointer(path, "measure_contract_ref"), "missing_measure_contract")
        _require(all(map(_text, stage["parents"])), pointer(path, "parents"))
        parents = sorted(set(stage["parents"]))
        _require(len(parents) == len(stage["parents"]), pointer(path, "parents"), "duplicate_parent")
        stage_id = stage["stage_id"]
        _require(stage_id not in stages, pointer(path, "stage_id"), "duplicate_stage")
        stages[stage_id] = {**stage, "parents": parents}

    dependencies = {}
    for stage_id in sorted(stages):
        parents = stages[stage_id]["parents"]
        _require(stages.keys() >= set(parents), pointer("$/stages", stage_id), "unknown_parent")
        dependencies[stage_id] = parents
    try:
        order = list(TopologicalSorter(dependencies).static_order())
    except CycleError as error:
        raise KernelError("cyclic_plan", "$/stages") from error

    compiled = {key: value for key, value in plan.items() if key != "plan_id"}
    compiled["stages"] = [stages[stage_id] for stage_id in order]
    plan_digest = sha256_strict(compiled)
    if "plan_id" in plan:
        verify_digest(plan_digest, Digest("S", "sha256_strict", plan["plan_id"]))
    return {**compiled, "plan_id": plan_digest.sha256}


def validate_revision(revision, *, path="$/provider_revision"):
    _require(_text(revision) and revision == revision.strip()
             and revision.lower() not in _MUTABLE_REVISIONS, path, "unpinned_revision")


def validate_envelope(envelope):
    check_json(envelope, "S")
    _fields(envelope, "$", schema=lambda value: _text(value) and _STAGE_SCHEMA.fullmatch(value),
            kind=lambda value: value in ("request", "result"), slot=_text, request_id=_text)
    validate_revision(envelope.get("provider_revision"))
    if envelope["kind"] == "request":
        _fields(envelope, "$", context=_object)
        return
    if "context" in envelope:
        _require(_object(envelope["context"]), "$/context")

    rc = envelope.get("rc")
    _require(type(rc) is int and rc in STATUS and envelope.get("status") == STATUS[rc],
             "$/status", "rc_status_mismatch")
    receipts = envelope.get("receipts")
    _require(rc != 0 or receipts, "$/receipts", "ok_without_receipt")
    _fields(envelope, "$", receipts=_array, metrics=_object)
    for index, receipt in enumerate(receipts):
        path = pointer("$/receipts", index)
        _fields(receipt, path, schema=_text, path=_text, sha256=is_sha256)
        _require(_text(receipt.get("profile")), pointer(path, "profile"), "untagged_digest")
        Digest(receipt["profile"], receipt.get("digest_method"), receipt["sha256"])
    reasons = envelope.get("absence_reasons", {})
    _require(_object(reasons), "$/absence_reasons")
    for metric, value in envelope["metrics"].items():
        path = pointer("$/metrics", metric)
        if value is None:
            _require(_text(reasons.get(metric)), path, "null_metric_without_reason")
        else:
            _require(_uint(value), path)
    for metric, reason in reasons.items():
        _require(_text(reason), pointer("$/absence_reasons", metric))


def validate_claim(claim):
    _record(claim, "re.claim/v1")
    _fields(claim, "$", claim_id=is_sha256, level=_text, subject=_text,
            statement=_object, stream_support=_object, confidence_class=_text,
            authority=_text, coverage=_object, limitations=_array, residuals=_array,
            falsifiers=_array, support_n=_uint, oracle=_object, status=_text)
    _fields(claim["stream_support"], "$/stream_support", V=_array, A=_array, B=_array)
    _fields(claim["coverage"], "$/coverage", examined=_uint, total=_uint)
    _require(claim["coverage"]["examined"] <= claim["coverage"]["total"], "$/coverage")
    _fields(claim["oracle"], "$/oracle", id=_text, independent=lambda value: type(value) is bool)
    if claim["status"] == "admitted":
        _require(not claim["falsifiers"], "$/falsifiers", "claim_has_falsifiers")
        _require(claim["oracle"]["independent"], "$/oracle", "oracle_not_independent")


_COORDINATES = {
    "frame_sha256": is_sha256,
    "render_index": _uint,
    "grid_ident": _text,
    "tick": _uint,
    "episode_digest": is_sha256,
    "step": _uint,
    "state_id": _text,
    "artifact_sha256": is_sha256,
    "offset": _uint,
    "length": _positive_int,
    "function_id": is_sha256,
}


def validate_spine(row):
    _record(row, "re.spine/v1")
    _fields(row, "$", row_id=is_sha256, stream=lambda value: value in ("V", "A", "B"),
            coordinates=_object, source=_object, session=_object, converted=_array)
    coordinates = row["coordinates"]
    for field, value in coordinates.items():
        _require(field in _COORDINATES and (value is None or _COORDINATES[field](value)),
                 pointer("$/coordinates", field))
    _require((coordinates.get("offset") is None) == (coordinates.get("length") is None),
             "$/coordinates")
    source = row["source"]
    _fields(source, "$/source", schema=_text, sha256=is_sha256, profile=_text, digest_method=_text)
    Digest(source["profile"], source["digest_method"], source["sha256"])
    _fields(row["session"], "$/session", capsule_session=_text, generation=_uint)
    for index, item in enumerate(row["converted"]):
        _fields(item, pointer("$/converted", index), field=_text, rule=_text, source_repr=_text)
