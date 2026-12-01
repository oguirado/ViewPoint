"""Render re.measure-contract/v1 through the read-only Medicion engine."""

from hashlib import sha256
import json
from pathlib import Path
import re

from engine.trials import pairs

SCHEMA = "re.measure-contract/v1"
PROFILE = "S"
MAX_CONTRACT_BYTES = 16 * 1024 * 1024

_INTEGER_DESIGN = (
    "horizon_ns", "arrival_tolerance_ns", "min_worthwhile_ns", "max_tail_harm_ns",
    "seed", "min_blocks", "resamples",
)
_TEXT_DESIGN = (
    "cell", "candidate_profile", "workload_sha256", "environment_sha256", "oracle_sha256",
    "stop_policy_sha256", "witness_id", "collector_id", "mode", "reference_profile",
    "baseline_id", "candidate_id",
)
_RENAME = {"medicion_path": "path", "question_id": "question"}
_PPM = {
    "min_coverage_ppm": ("min_coverage", 1_000_000),
    "max_overhead_ppm": ("max_overhead_pct", 10_000),
    "max_relative_ci_width_ppm": ("max_relative_ci_width_pct", 10_000),
}
_OPTIONAL_DESIGN = {"owner_binding_sha256", "native_capture", "main_milestones"}
_REQUIRED = {
    "schema", "stage_id", "function_id", "primary_endpoint", "secondary", "strata",
    "quality_guard", "language_nomination", "evidence_origin",
    *_INTEGER_DESIGN, *_TEXT_DESIGN, *_RENAME, *_PPM,
}
_OPTIONAL = _OPTIONAL_DESIGN | {"build_sha256", "offered_schedule"}
_SHA = re.compile(r"[0-9a-f]{64}")


class ContractError(ValueError):
    """Invalid factory measurement contract or ineligible calibration."""


def _fields(record, required, optional=()):
    if type(record) is not dict:
        raise ContractError("expected an object")
    missing = set(required) - record.keys()
    extra = record.keys() - set(required) - set(optional)
    if missing or extra:
        raise ContractError(f"invalid fields (missing={sorted(missing)}, extra={sorted(map(str, extra))})")


def _text(value, field):
    if type(value) is not str or not value.strip():
        raise ContractError(f"{field} must be a nonempty string")
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise ContractError(f"{field} must be UTF-8") from exc
    return value


def _integer(value, field):
    if type(value) is not int:
        raise ContractError(f"{field} must be an integer")
    return value


def _digest(value, field):
    if type(value) is not str or _SHA.fullmatch(value) is None:
        raise ContractError(f"{field} must be a SHA-256 digest")
    return value


def _strings(values, field):
    if type(values) is not list:
        raise ContractError(f"{field} must be an array")
    return [_text(value, field) for value in values]


def _blocks(schedule, strata):
    if type(schedule) is not list or not schedule:
        raise ContractError("offered_schedule must contain blocks")
    blocks = []
    for row in schedule:
        _fields(row, {"block_id", "session_id", "stratum", "offsets_ns"})
        if _text(row["stratum"], "stratum") not in strata:
            raise ContractError("block stratum is missing from the contract")
        if type(row["offsets_ns"]) is not list:
            raise ContractError("offsets_ns must be an array")
        offsets = tuple(_integer(offset, "offsets_ns") for offset in row["offsets_ns"])
        blocks.append(pairs.Block(
            _text(row["block_id"], "block_id"), _text(row["session_id"], "session_id"),
            row["stratum"], offsets,
        ))
    return blocks


def _render(record):
    _fields(record, _REQUIRED, _OPTIONAL)
    if record["schema"] != SCHEMA:
        raise ContractError("unexpected measurement contract schema")
    for field in ("stage_id", "function_id", "primary_endpoint"):
        _text(record[field], field)
    if _text(record["evidence_origin"], "evidence_origin") not in {"fixture", "live"}:
        raise ContractError("explicit evidence origin required")
    _strings(record["secondary"], "secondary")
    strata = _strings(record["strata"], "strata")
    if not strata or len(set(strata)) != len(strata):
        raise ContractError("strata must name distinct strata")

    guard = record["quality_guard"]
    _fields(guard, {"metric", "non_inferiority_margin_ppm", "oracle_sha256"})
    _text(guard["metric"], "metric")
    _integer(guard["non_inferiority_margin_ppm"], "non_inferiority_margin_ppm")
    _digest(guard["oracle_sha256"], "quality_guard.oracle_sha256")

    nomination = record["language_nomination"]
    _fields(nomination, {"current", "candidate", "reopen_trigger", "image_pin_receipt"})
    for field in nomination:
        if nomination[field] is not None or field in {"current", "reopen_trigger"}:
            _text(nomination[field], f"language_nomination.{field}")

    if "build_sha256" in record:
        _digest(record["build_sha256"], "build_sha256")
    blocks = _blocks(record["offered_schedule"], strata) if "offered_schedule" in record else None

    kwargs = {field: _text(record[field], field) for field in _TEXT_DESIGN}
    kwargs.update({field: _integer(record[field], field) for field in _INTEGER_DESIGN})
    kwargs.update({target: _text(record[source], source) for source, target in _RENAME.items()})
    for source, (target, divisor) in _PPM.items():
        value = _integer(record[source], source)
        try:
            kwargs[target] = value / divisor
        except OverflowError as exc:
            raise ContractError(f"{source} is outside the constructor's numeric range") from exc
    if record.get("owner_binding_sha256") is not None:
        _digest(record["owner_binding_sha256"], "owner_binding_sha256")
    kwargs.update({field: record[field] for field in _OPTIONAL_DESIGN if field in record})
    try:
        return pairs.Design(**kwargs), blocks
    except ValueError as exc:
        raise ContractError(str(exc)) from exc


def render_design(record):
    """Validate Profile S and pass only constructor fields to the real Design."""
    design, _ = _render(record)
    return design


def contract_bytes(record):
    """Encode a constructor-valid contract as Profile S canonical bytes."""
    render_design(record)
    data = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False) + "\n").encode("utf-8")
    if len(data) > MAX_CONTRACT_BYTES:
        raise ContractError("measurement contract exceeds byte limit")
    return data


def _unique_object(pairs_of_fields):
    record = {}
    for key, value in pairs_of_fields:
        if key in record:
            raise ContractError(f"duplicate field: {key}")
        record[key] = value
    return record


def _reject_number(_token):
    raise ContractError("non_integer_number")


def read_contract(path: Path):
    """Read a bounded UTF-8 Profile S contract and validate its constructor binding."""
    with path.open("rb") as stream:
        data = stream.read(MAX_CONTRACT_BYTES + 1)
    if len(data) > MAX_CONTRACT_BYTES:
        raise ContractError("measurement contract exceeds byte limit")
    try:
        record = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object,
                            parse_float=_reject_number, parse_constant=_reject_number)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as exc:
        raise ContractError("invalid measurement contract JSON") from exc
    render_design(record)
    return record


def validate_plan(plan, contracts):
    """Check each re.plan/v1 stage's Profile S reference against its bound contract."""
    if type(plan) is not dict or plan.get("schema") != "re.plan/v1":
        raise ContractError("unexpected plan schema")
    if type(plan.get("stages")) is not list or not plan["stages"]:
        raise ContractError("plan must contain stages")
    for stage in plan["stages"]:
        if type(stage) is not dict:
            raise ContractError("expected a plan stage object")
        stage_id = _text(stage.get("stage_id"), "stage_id")
        reference = stage.get("measure_contract_ref")
        if type(reference) is not str or reference not in contracts:
            raise ContractError(f"{stage_id}: missing measure_contract_ref")
        record = contracts[reference]
        if sha256(contract_bytes(record)).hexdigest() != reference:
            raise ContractError(f"{stage_id}: measurement contract digest mismatch")
        if record["stage_id"] != stage_id:
            raise ContractError(f"{stage_id}: measurement contract stage mismatch")


def register(record):
    """Seal preregistration and AB/BA assignment with the explicit offered blocks."""
    design, blocks = _render(record)
    if "build_sha256" not in record or blocks is None:
        raise ContractError("registration requires build_sha256 and offered_schedule")
    if len(blocks) < design.min_blocks:
        raise ContractError("offered_schedule has too few blocks")
    registration = pairs.preregister(design, blocks)
    return registration, pairs.assign(registration)


def seal_evidence(record, assignments, *, arrivals, finishes, windows, drains, capture=None):
    """Seal the full factory contract and the byte-exact Medicion evidence together."""
    from .seals import EVIDENCE_SCHEMA, FactoryEvidence, OpaqueSeal

    _, registered_assignments = register(record)
    if assignments != registered_assignments:
        raise ContractError("assignments disagree with measurement contract")
    contract_sha256 = sha256(contract_bytes(record)).hexdigest()
    evidence = pairs.seal_evidence(registered_assignments, arrivals=arrivals, finishes=finishes,
                                   windows=windows, drains=drains, origin=record["evidence_origin"],
                                   capture=capture)
    receipt = {
        "schema": EVIDENCE_SCHEMA,
        "contract_sha256": contract_sha256,
        "assignments_sha256": registered_assignments.digest,
        "medicion_evidence_sha256": evidence.digest,
    }
    data = (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    return FactoryEvidence(OpaqueSeal(data, sha256(data).hexdigest()), evidence)


def require_noise_floor(record, registration, assignments, evidence, *, archive=None,
                        verified_owner_binding_sha256=None):
    """Require an eligible A/A floor from evidence bound to the expected contract."""
    from .seals import verify_evidence_binding

    medicion, _ = verify_evidence_binding(record, assignments, evidence)
    if record["mode"] != "aa":
        raise ContractError("A/A required")
    expected_registration, expected_assignments = register(record)
    if (type(registration) is not pairs.Seal or registration != expected_registration
            or assignments != expected_assignments):
        raise ContractError("registration disagrees with measurement contract")
    summary = pairs.summarize(
        registration, assignments, medicion, archive=archive,
        verified_owner_binding_sha256=verified_owner_binding_sha256,
    )
    result = summary.record(pairs.SUMMARY)
    if result["resolution"] != "NOISE_FLOOR":
        raise ContractError(result["resolution"])
    if any(result["intervals"].get(metric, {}).get("interval") is None
           for metric in pairs.BUDGET_METRICS):
        raise ContractError("UNDEFINED_EFFECT")
    if ((record["evidence_origin"] == "live" or result["origin"] == "live")
            and not result["live_workflow_verified"]):
        raise ContractError("UNVERIFIED_CUSTODY")
    return summary
