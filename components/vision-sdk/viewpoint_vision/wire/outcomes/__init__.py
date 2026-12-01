# SPDX-License-Identifier: AGPL-3.0-only
"""Primary outcome selection, refusal records and reply checks for the Vision SDK wire.

The dispatcher selects exactly one primary outcome before transport encoding
(VISION_SDK_CONTRACT.md:135) from the closed table at :137-151.  This module owns
that table, the ``vp.vision.refusal/v1`` record that carries the adapter
diagnostic (:133) and the ``vp.vision.reply/v1`` envelope checks (:9).

Verdict folding over ordered findings belongs to U01F.  This module accepts only
an already folded verdict plus the ordered blocking legs U01F selected, and never
aggregates findings; it retains the leg diagnostics that accompany a valid fail
so a consumer can place them in ``result.refusals``.

Retention is the receiver's own knowledge (:155).  A pending 75 needs a job the
receiver actually retained, bound to this job ID, this output root and this
canonical request digest; the lookup is injected so the fixture exercises the
candidate without importing a sibling lane.

The unit is fixture-only.  Selecting an outcome for a live origin is refused:
the live gates named by the plan are AUSENTE and no live pass may be fabricated.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

REQUEST_SCHEMA = "vp.vision.request/v1"
REPLY_SCHEMA = "vp.vision.reply/v1"
REFUSAL_SCHEMA = "vp.vision.refusal/v1"
STATUS_SCHEMA = "vp.vision.status/v1"
QUEUED_SCHEMA = "vp.vision.queued/v1"
RESULT_SCHEMA = "vp.vision.result/v1"

WITHHELD_LITERAL = "diagnostic withheld"
ACTUATOR_REASON = "actuator_unqualified"

# The eight wire verbs of VISION_SDK_CONTRACT.md:26-33.  Callers inject the verb
# set and the body validator; this constant only documents the contract list so a
# fixture can prove the injected set is the contracted one.
CONTRACT_VERBS = (
    "capabilities",
    "open",
    "observe",
    "act",
    "verify",
    "reopen",
    "status",
    "close",
)

FIELDS = ("code", "status", "rc", "literal", "upstream_rc")

RETRY_VALUES = ("never", "new_observation", "tail_resubmit", "resume", "reconcile")
ORIGIN_VALUES = ("platform", "fixture", "studio", "live")
ADMITTED_ORIGINS = ("fixture",)

REQUIRED_CAPABILITY = ("ready",)

REFUSAL_MEMBERS = (
    "schema",
    "code",
    "literal",
    "stage",
    "origin",
    "retry",
    "request_id",
    "target",
    "upstream_rc",
)
REPLY_MEMBERS = ("schema", "request_id", "op", "status", "rc", "data", "refusal")
REQUEST_MEMBERS = ("schema", "request_id", "op", "body")
TARGET_MEMBERS = ("environment", "target_id", "generation", "epoch")

# The queued reply and status request share binding members and have distinct IDs.
QUEUED_MEMBERS = ("schema", "job_id", "out_root_id", "request_sha256")
STATUS_MEMBERS = QUEUED_MEMBERS
RESULT_MEMBERS = (
    "schema", "level", "binding", "inputs_sha256", "questions_sha256",
    "profile_sha256", "verdict", "results", "refusals", "receipt_ref",
)

STATUS_RC = MappingProxyType(
    {
        "ok": 0,
        "fail": 1,
        "usage": 2,
        "invalid": 3,
        "incomplete": 3,
        "error": 3,
        "refused": 5,
        "pending": 75,
    }
)


@dataclass(frozen=True)
class Outcome:
    """One row of the closed primary table.  ``code`` is null for ok/fail/pending."""

    code: str | None
    status: str
    rc: int
    contract_line: int


PRIMARY_OUTCOMES = (
    Outcome("REQUEST_INVALID", "usage", 2, 139),
    Outcome("INPUT_INVALID", "invalid", 3, 140),
    Outcome("PIN_MISMATCH", "invalid", 3, 141),
    Outcome("UNSUPPORTED_CAPABILITY", "refused", 5, 142),
    Outcome("POLICY_DENIED", "refused", 5, 143),
    Outcome("STALE_OBSERVATION", "refused", 5, 144),
    Outcome("POOL_TIMEOUT", "incomplete", 3, 145),
    Outcome("EVIDENCE_MISSING", "incomplete", 3, 146),
    Outcome("UNCERTAIN_OUTCOME", "refused", 5, 147),
    Outcome("INTERNAL_ERROR", "error", 3, 148),
    Outcome(None, "ok", 0, 149),
    Outcome(None, "fail", 1, 150),
    Outcome(None, "pending", 75, 151),
)

_BY_CODE = MappingProxyType({row.code: row for row in PRIMARY_OUTCOMES if row.code})
_BY_STATUS = MappingProxyType(
    {row.status: row for row in PRIMARY_OUTCOMES if row.code is None}
)
_REFUSAL_STATUSES = frozenset(row.status for row in PRIMARY_OUTCOMES if row.code)

# The contract fixes the ``retry`` enumeration (:133) but not its distribution
# over codes.  U01 chooses one value per code; the unit fixture records the same
# expectation so a reader can see it is a fixture decision, not a citation.
RETRY_BY_CODE = MappingProxyType(
    {
        "REQUEST_INVALID": "never",
        "INPUT_INVALID": "never",
        "PIN_MISMATCH": "new_observation",
        "UNSUPPORTED_CAPABILITY": "never",
        "POLICY_DENIED": "never",
        "STALE_OBSERVATION": "new_observation",
        "POOL_TIMEOUT": "tail_resubmit",
        "EVIDENCE_MISSING": "reconcile",
        "UNCERTAIN_OUTCOME": "reconcile",
        "INTERNAL_ERROR": "never",
    }
)

# Stage of the refusal, keyed by the blocking leg that produced it.  U01 chooses
# the code each leg maps to (:153); a reader can swap them to see that only the
# code moves.
STAGE_CODES = MappingProxyType(
    {"lease_expired": "POOL_TIMEOUT", "unknown_evidence": "EVIDENCE_MISSING"}
)

# A blocking leg is a named part of the frozen question/occurrence order that
# U01F folded.  Each leg owns one stage key, so an injected stage map still owns
# the code.
LEG_STAGES = MappingProxyType(
    {"lease": "lease_expired", "evidence": "unknown_evidence"}
)
TERMINAL_LEASES = ("expired", "timed_out")

_OBSERVED_KEYS = frozenset(
    {
        "literal",
        "upstream_rc",
        "sensitive",
        "target",
        "out_root_id",
        "digest",
        "capability",
        "policy",
        "frame",
        "provider",
        "delivery",
        "job",
        "lease",
        "evidence",
        "folded",
        "result",
    }
)

# A condition key with an unrecognised value is invalid: an unread condition
# must never fall through to a pass (VISION_SDK_CONTRACT.md:131,135,153).
_CONDITION_VALUES = MappingProxyType(
    {
        "digest": ("match", "mismatch"),
        "frame": ("current", "superseded", "expired", "stale"),
        "policy": ("allow", "deny"),
        "delivery": ("acked", "lost"),
        "lease": ("held", *TERMINAL_LEASES),
        "evidence": ("retained", "expired", "missing", "unknown"),
    }
)

_HEX64 = re.compile(r"[0-9a-f]{64}")
_SCHEMA_ID = re.compile(r"[a-z][a-z0-9]*(\.[a-z0-9-]+)*/v[0-9]+")
_MEDIA_TYPE = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*")
_REF_PATH = re.compile(r"(?!/)(?!.*//)(?!.*(?:^|/)\.\.?(?:/|$)).+")

# A diagnostic is sensitive when the producer says so or when it carries a
# credential shape.  The last two patterns are what a bare credential looks like
# without its ``token=`` label, so a payload cannot slip past on wording alone.
_SECRET_PATTERNS = (
    re.compile(r"(?i)\b(?:token|secret|password|passwd|api[_-]?key|authorization)\b\s*[:=]\s*\S"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}"),
)


class OutcomeError(ValueError):
    """A value outside the closed outcome domain."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class LivePathRefused(RuntimeError):
    """A live origin has no admitted gate in this fixture unit."""


@dataclass(frozen=True)
class Decision:
    """The single primary outcome selected for one request."""

    code: str | None
    status: str
    rc: int
    literal: str | None
    upstream_rc: int | None
    stage: str
    retry: str | None
    origin: str
    refusal: dict | None = None
    leg_refusals: tuple = ()
    job: dict | None = None
    data: dict | None = None


def _is_int(value: object) -> bool:
    return type(value) is int


def _is_text(value: object) -> bool:
    return type(value) is str and bool(value)


def outcome_for_code(code: object) -> Outcome:
    """Return the table row for a refusal code; unknown codes are invalid."""
    if type(code) is not str:
        raise OutcomeError("unknown_code", f"Expected a code string, got {code!r}.")
    row = _BY_CODE.get(code)
    if row is None:
        raise OutcomeError("unknown_code", f"Unknown primary code {code!r}.")
    return row


def outcome_for_status(status: object) -> Outcome:
    """Return the null-code row for ok, fail or pending."""
    if type(status) is not str:
        raise OutcomeError("unknown_status", f"Expected a status string, got {status!r}.")
    row = _BY_STATUS.get(status)
    if row is None:
        raise OutcomeError("unknown_status", f"Unknown null-code status {status!r}.")
    return row


def parse_outcome(code: object, status: object, rc: object) -> Outcome:
    """Verify a wire triple against the closed table and return its row."""
    if type(status) is not str:
        raise OutcomeError("illegal_pairing", f"Expected a status string, got {status!r}.")
    if not _is_int(rc):
        raise OutcomeError("illegal_pairing", f"SDK rc must be an integer, got {rc!r}.")
    if code is None:
        if status in _REFUSAL_STATUSES:
            raise OutcomeError(
                "illegal_pairing", f"Status {status!r} requires a non-null primary code."
            )
        row = outcome_for_status(status)
    else:
        row = outcome_for_code(code)
    if status != row.status or rc != row.rc:
        raise OutcomeError(
            "illegal_pairing",
            f"{code!r} pairs with {row.status}/{row.rc}, not {status}/{rc}.",
        )
    return row


def validate_table(table: object = PRIMARY_OUTCOMES) -> tuple:
    """Verify a primary table is closed and pairs every row with its status rc."""
    if type(table) not in (tuple, list):
        raise OutcomeError("illegal_pairing", "A primary table is an ordered row list.")
    seen_codes = set()
    seen_status = set()
    rows = tuple(table)
    for row in rows:
        if type(row) is not Outcome:
            raise OutcomeError("illegal_pairing", "Table rows are Outcome values.")
        if row.status not in STATUS_RC:
            raise OutcomeError("unknown_status", f"Unknown status {row.status!r}.")
        if not _is_int(row.rc):
            raise OutcomeError("illegal_pairing", f"SDK rc must be an integer, got {row.rc!r}.")
        if row.rc != STATUS_RC[row.status]:
            raise OutcomeError(
                "illegal_pairing", f"{row.status} pairs with rc {STATUS_RC[row.status]}."
            )
        if row.code is None:
            if row.status in _REFUSAL_STATUSES:
                raise OutcomeError(
                    "illegal_pairing", f"Status {row.status!r} requires a code."
                )
            if row.status in seen_status:
                raise OutcomeError("illegal_pairing", f"Duplicate status {row.status!r}.")
            seen_status.add(row.status)
        else:
            if row.code in seen_codes:
                raise OutcomeError("illegal_pairing", f"Duplicate code {row.code!r}.")
            contracted = _BY_CODE.get(row.code)
            if contracted is None:
                raise OutcomeError("unknown_code", f"Unknown primary code {row.code!r}.")
            if row.status != contracted.status or row.rc != contracted.rc:
                raise OutcomeError(
                    "illegal_pairing",
                    f"{row.code} pairs with {contracted.status}/{contracted.rc}.",
                )
            seen_codes.add(row.code)
    if seen_codes != set(_BY_CODE) or seen_status != set(_BY_STATUS):
        raise OutcomeError("illegal_pairing", "The table is not the closed 13-row set.")
    return rows


def table_digest(table: object = PRIMARY_OUTCOMES) -> str:
    """Verify a table against the closed set, then hash its canonical spelling."""
    rows = validate_table(table)
    payload = [[row.code, row.status, row.rc, row.contract_line] for row in rows]
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def field_mismatches(decision: Decision, expected: Mapping) -> dict:
    """Compare a decision with an independently labelled expectation.

    The label must carry all five fields explicitly, including a null.  An
    absent field is a labelling defect, never an implicit null, so an oracle
    cannot pass by omitting what it did not check.  Returns one entry per
    mismatched field among code, status, SDK rc, safe literal and upstream rc.
    """
    if not isinstance(expected, Mapping):
        raise OutcomeError("missing_label", "An expectation is a five-field object.")
    missing = [name for name in FIELDS if name not in expected]
    if missing:
        raise OutcomeError(
            "missing_label",
            f"The expectation must label {missing} explicitly; an absent field is not null.",
        )
    actual = {
        "code": decision.code,
        "status": decision.status,
        "rc": decision.rc,
        "literal": decision.literal,
        "upstream_rc": decision.upstream_rc,
    }
    return {
        name: {"expected": expected[name], "got": actual[name]}
        for name in FIELDS
        if expected[name] != actual[name]
    }


def canonical_bytes(value: object) -> bytes:
    """Spell a value canonically and return its UTF-8 bytes.

    U01 records a fixture decision: sorted members, no insignificant whitespace
    and no NaN.  RFC 8785 is the contract target (:131) and its encoder belongs
    to the SDK wire-encoding lane, which this unit does not import.
    """
    try:
        text = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as error:
        raise OutcomeError(
            "invalid_request", f"The request is not canonically encodable: {error}"
        ) from error
    return text.encode("utf-8")


def request_digest(envelope: object) -> str:
    """Hash the work a request names, with the call identifier omitted.

    A resume is a fresh call for the same work (:155), so ``request_id`` is not
    part of the digest; the schema, operation, body and negotiated extension
    payloads are.  Two calls naming identical work therefore share a digest and a
    different body refuses.
    """
    if not isinstance(envelope, Mapping):
        raise OutcomeError("invalid_request", "The request digest covers an envelope object.")
    work = {key: value for key, value in envelope.items() if key != "request_id"}
    return hashlib.sha256(canonical_bytes(work)).hexdigest()


def withhold(literal: object, *, sensitive: bool = False) -> tuple:
    """Replace a sensitive adapter diagnostic with the platform literal.

    Returns ``(literal, withheld)``.  ``sensitive`` is the diagnostic producer's
    trusted mark; a bare credential also matches on shape, so withholding does
    not depend on the label a message happens to carry.  ``actuator_unqualified``
    is a manifest reason, never a secret, so it survives unchanged.
    """
    if not _is_text(literal):
        raise OutcomeError("invalid_literal", f"Expected a diagnostic string, got {literal!r}.")
    if type(sensitive) is not bool:
        raise OutcomeError("invalid_sensitivity", "The sensitivity mark is a boolean.")
    if sensitive:
        return WITHHELD_LITERAL, True
    for pattern in _SECRET_PATTERNS:
        if pattern.search(literal):
            return WITHHELD_LITERAL, True
    return literal, False


def build_refusal(
    code,
    *,
    literal,
    stage,
    request_id=None,
    target=None,
    upstream_rc=None,
    sensitive=False,
    origin="platform",
):
    """Build and validate one ``vp.vision.refusal/v1`` record."""
    row = outcome_for_code(code)
    safe, withheld = withhold(literal, sensitive=sensitive)
    record = {
        "schema": REFUSAL_SCHEMA,
        "code": row.code,
        "literal": safe,
        "stage": stage,
        "origin": "platform" if withheld else origin,
        "retry": RETRY_BY_CODE[row.code],
        "request_id": request_id,
        "target": target,
        "upstream_rc": upstream_rc,
    }
    validate_refusal(record)
    return record


def validate_refusal(record: object) -> dict:
    """Verify a refusal record at the closed boundary."""
    if not isinstance(record, dict):
        raise OutcomeError("invalid_refusal", "A refusal is an object.")
    if set(record) != set(REFUSAL_MEMBERS):
        raise OutcomeError(
            "invalid_refusal", f"Refusal members are exactly {REFUSAL_MEMBERS}."
        )
    if record["schema"] != REFUSAL_SCHEMA:
        raise OutcomeError("invalid_refusal", "Unsupported refusal schema.")
    row = outcome_for_code(record["code"])
    if not _is_text(record["literal"]):
        raise OutcomeError("invalid_refusal", "A refusal carries a literal diagnostic.")
    if withhold(record["literal"])[1]:
        raise OutcomeError(
            "invalid_refusal", "A sensitive diagnostic must be withheld, not carried."
        )
    if record["literal"] == WITHHELD_LITERAL and record["origin"] != "platform":
        raise OutcomeError(
            "invalid_refusal", "A withheld payload is emitted as a platform refusal."
        )
    if not _is_text(record["stage"]):
        raise OutcomeError("invalid_refusal", "A refusal carries a stage.")
    if record["origin"] not in ORIGIN_VALUES:
        raise OutcomeError("invalid_refusal", f"Unknown origin {record['origin']!r}.")
    if record["retry"] not in RETRY_VALUES:
        raise OutcomeError("invalid_refusal", f"Unknown retry {record['retry']!r}.")
    if record["request_id"] is not None and not _is_text(record["request_id"]):
        raise OutcomeError("invalid_refusal", "request_id is a string or null.")
    target = record["target"]
    if target is not None:
        if not isinstance(target, dict) or set(target) != set(TARGET_MEMBERS):
            raise OutcomeError("invalid_refusal", f"Target members are {TARGET_MEMBERS}.")
        if not _is_text(target["environment"]) or not _is_text(target["target_id"]):
            raise OutcomeError("invalid_refusal", "Target names are strings.")
        if not _is_int(target["generation"]) or not _is_int(target["epoch"]):
            raise OutcomeError("invalid_refusal", "Target generation and epoch are integers.")
    upstream_rc = record["upstream_rc"]
    if upstream_rc is not None and not _is_int(upstream_rc):
        raise OutcomeError("invalid_refusal", "upstream_rc is an integer or null.")
    if row.code is None:
        raise OutcomeError("illegal_pairing", "A refusal cannot carry a null code.")
    return record


def job_record(record: object) -> dict:
    """Verify one pending job against the closed queued reply schema."""
    if not isinstance(record, Mapping) or set(record) != set(QUEUED_MEMBERS):
        raise OutcomeError("illegal_pairing", f"Pending data members are {QUEUED_MEMBERS}.")
    if record["schema"] != QUEUED_SCHEMA:
        raise OutcomeError("illegal_pairing", "Pending data requires the queued schema.")
    if not _is_text(record["job_id"]) or not _is_text(record["out_root_id"]):
        raise OutcomeError("illegal_pairing", "A pending job carries identifiers.")
    if type(record["request_sha256"]) is not str or not _HEX64.fullmatch(
        record["request_sha256"]
    ):
        raise OutcomeError("illegal_pairing", "request_sha256 is a lowercase SHA-256.")
    return dict(record)


def retained_job(retained: object, job_id: object) -> dict:
    """Read the receiver-side retained-job lookup for one identifier.

    ``retained`` is what the receiver actually holds, injected by the caller
    (:155).  A record the receiver never retained cannot produce 75, however
    well formed the reported one is.
    """
    if not isinstance(retained, Mapping):
        raise OutcomeError("invalid_retained", "The retained-job lookup is a mapping.")
    if not _is_text(job_id):
        raise OutcomeError("illegal_pairing", "A pending job carries a job identifier.")
    record = retained.get(job_id)
    if record is None:
        raise OutcomeError("job_not_retained", f"The receiver retained no job {job_id!r}.")
    stored = job_record(record)
    if stored["job_id"] != job_id:
        raise OutcomeError("job_not_retained", "The retained record names a different job.")
    return stored


def _binding_mismatch(stored: Mapping, *, envelope, out_root_id) -> str | None:
    """Return why this call cannot resume the retained work, or None."""
    if not _is_text(out_root_id):
        return "A pending job is bound to one output root."
    if stored["out_root_id"] != out_root_id:
        return "This retained work belongs to a different output root."
    if stored["request_sha256"] != request_digest(envelope):
        return "A different request cannot resume this output."
    return None


def pending_record(record, *, retained, envelope, out_root_id) -> dict:
    """Bind a reported pending job to the receiver's record and to this call.

    The reported record must be the one the receiver retained, and the retained
    record must name this output root and this canonical request digest.  Only
    then may the reply report 75.
    """
    reported = job_record(record)
    stored = retained_job(retained, reported["job_id"])
    if stored != reported:
        raise OutcomeError(
            "job_not_retained",
            "The receiver's record for this job is not the reported one.",
        )
    problem = _binding_mismatch(stored, envelope=envelope, out_root_id=out_root_id)
    if problem is not None:
        raise OutcomeError("resume_conflict", problem)
    return stored


def resume(retained, job_id, *, envelope, out_root_id):
    """Read the retained work for an identical resume; refuse anything else.

    Returns the retained record, so the caller reads existing work instead of
    trusting a true.  A missing record, a different output root or a different
    canonical request digest refuses (:155).
    """
    stored = retained_job(retained, job_id)
    problem = _binding_mismatch(stored, envelope=envelope, out_root_id=out_root_id)
    if problem is not None:
        raise OutcomeError("resume_conflict", problem)
    return stored


def _negotiated(negotiated: object) -> Mapping:
    """Verify the injected extension validators for one envelope direction."""
    if negotiated is None:
        return MappingProxyType({})
    if not isinstance(negotiated, Mapping):
        raise OutcomeError("invalid_negotiator", "Negotiated extensions are a mapping.")
    for key, validator in negotiated.items():
        if not _is_text(key) or not _SCHEMA_ID.fullmatch(key) or not callable(validator):
            raise OutcomeError(
                "invalid_negotiator", "Each negotiated schema ID maps to a validator."
            )
    return negotiated


def _extension_problem(extensions: object, negotiated: Mapping, *, side: str) -> str | None:
    """Return the extension diagnostic literal, or None for negotiated payloads."""
    if not isinstance(extensions, Mapping) or not extensions:
        return f"malformed {side} extensions"
    for key, value in extensions.items():
        validator = negotiated.get(key) if _is_text(key) else None
        if validator is None:
            return f"unnegotiated extension {key!r}"
        try:
            accepted = validator(value)
        except ValueError:  # The documented way for a validator to reject a value.
            accepted = False
        except Exception:  # An unreadable payload is still a malformed payload.
            accepted = False
        if accepted is not True:
            return f"malformed extension payload {key!r}"
    return None


def _record_members(record, required, optional=()):
    if not isinstance(record, Mapping):
        return False
    required = set(required)
    return required <= record.keys() <= required.union(optional)


def _wire_id(value):
    return _is_text(value) and len(value) <= 512


def _wire_digest(value):
    return _is_text(value) and _HEX64.fullmatch(value) is not None


def _wire_ref(record):
    if not _record_members(record, ("path", "sha256", "media_type")):
        return False
    path, media = record["path"], record["media_type"]
    return (
        _is_text(path) and len(path) <= 4096 and _REF_PATH.fullmatch(path) is not None
        and _wire_digest(record["sha256"])
        and _is_text(media) and _MEDIA_TYPE.fullmatch(media) is not None
    )


def _wire_binding(record):
    if not _record_members(record, ("session_id", "target", "capabilities_sha256")):
        return False
    target = record["target"]
    return (
        _wire_id(record["session_id"]) and _wire_digest(record["capabilities_sha256"])
        and _record_members(target, TARGET_MEMBERS)
        and _is_text(target["environment"]) and _wire_id(target["target_id"])
        and all(_is_int(target[key]) and target[key] >= 0 for key in ("generation", "epoch"))
    )


def _record_array(items, check):
    return isinstance(items, list) and all(check(item) for item in items)


def _wire_occurrence(record):
    members = ("source_sha256", "stream", "ordinal", "frame", "pts", "time_base", "camera_id")
    if not _record_members(record, members):
        return False
    time_base = record["time_base"]
    return (
        _wire_digest(record["source_sha256"])
        and all(_is_text(record[key]) for key in ("stream", "frame", "camera_id"))
        and _is_int(record["ordinal"]) and record["ordinal"] >= 0
        and _is_int(record["pts"])
        and isinstance(time_base, list) and len(time_base) == 2
        and all(_is_int(term) and term > 0 for term in time_base)
    )


def _wire_missing_evidence(record):
    return (
        _record_members(record, ("role", "reason"), ("occurrence",))
        and _wire_id(record["role"]) and _is_text(record["reason"])
        and (record.get("occurrence") is None or _wire_occurrence(record["occurrence"]))
    )


def _wire_coverage(record):
    return (
        _record_members(record, ("required", "examined", "missing", "activations"))
        and all(_record_array(record[key], _wire_occurrence) for key in ("required", "examined"))
        and _record_array(record["missing"], _wire_missing_evidence)
        and _is_int(record["activations"]) and record["activations"] >= 0
    )


def _wire_number(value):
    return _is_int(value) or (type(value) is float and math.isfinite(value))


def _wire_evidence(record):
    members = (
        "occurrence", "role", "observation_id", "source_ref", "decoded_sha256",
        "bbox", "image", "metric", "value", "unit", "comparison", "threshold",
    )
    if not _record_members(record, members):
        return False
    bbox = record["bbox"]
    return (
        _wire_occurrence(record["occurrence"])
        and _wire_id(record["role"]) and _wire_id(record["observation_id"])
        and _wire_ref(record["source_ref"]) and _wire_digest(record["decoded_sha256"])
        and isinstance(bbox, list) and len(bbox) == 4
        and all(_is_int(coordinate) and coordinate >= 0 for coordinate in bbox)
        and (record["image"] is None or _wire_ref(record["image"]))
        and _is_text(record["metric"]) and (record["unit"] is None or type(record["unit"]) is str)
        and record["comparison"] in ("lt", "le", "gt", "ge", "eq", "inside")
        and all(record[key] is None or _wire_number(record[key]) for key in ("value", "threshold"))
    )


def _wire_crosscheck(record):
    coordinates = {"world_xyz_m": 3, "projected_px": 2, "observed_px": 2}
    members = (
        "occurrence", "subject_id", "fact", "facts_ref", "view_ref", "camera_id",
        "space", *coordinates, "error_px", "tolerance_px", "projection_status", "observation_id",
    )
    return (
        _record_members(record, members)
        and _wire_occurrence(record["occurrence"])
        and _wire_id(record["subject_id"]) and _wire_id(record["observation_id"])
        and all(_is_text(record[key]) for key in ("fact", "camera_id", "projection_status"))
        and _wire_ref(record["facts_ref"]) and _wire_ref(record["view_ref"])
        and record["space"] == "world"
        and all(
            record[key] is None
            or (_record_array(record[key], _wire_number) and len(record[key]) == length)
            for key, length in coordinates.items()
        )
        and all(record[key] is None or _wire_number(record[key]) for key in ("error_px", "tolerance_px"))
    )


def _wire_finding(record):
    members = (
        "id", "kind", "kind_version", "verdict", "reason", "confidence",
        "coverage", "evidence", "facts_crosscheck",
    )
    if not _record_members(record, members, ("advisory_delta",)):
        return False
    confidence = record["confidence"]
    return (
        _wire_id(record["id"]) and _wire_id(record["kind"])
        and _is_int(record["kind_version"]) and record["kind_version"] >= 1
        and record["verdict"] in ("pass", "fail", "unknown")
        and (record["reason"] is None or type(record["reason"]) is str)
        and (confidence is None or (_wire_number(confidence) and 0 <= confidence <= 1))
        and _wire_coverage(record["coverage"])
        and _record_array(record["evidence"], _wire_evidence)
        and _record_array(record["facts_crosscheck"], _wire_crosscheck)
        and (record.get("advisory_delta") is None or isinstance(record["advisory_delta"], Mapping))
    )


def _verify_result(record, status, leg_refusals=()) -> dict:
    """Check the verify result envelope and include the selected leg diagnostics."""
    if (
        not _record_members(record, RESULT_MEMBERS)
        or record["schema"] != RESULT_SCHEMA
    ):
        raise OutcomeError("illegal_pairing", f"{status} verify needs a {RESULT_SCHEMA} record.")
    verdict = "pass" if status == "ok" else "fail"
    if record["verdict"] != verdict:
        raise OutcomeError("illegal_pairing", f"{status} verify needs verdict {verdict}.")
    if (
        record["level"] not in ("quick", "full")
        or not _wire_binding(record["binding"])
        or not all(
            _wire_digest(record[key]) for key in ("inputs_sha256", "questions_sha256", "profile_sha256")
        )
        or not _wire_ref(record["receipt_ref"])
        or not _record_array(record["results"], _wire_finding)
        or not isinstance(record["refusals"], list)
    ):
        raise OutcomeError("illegal_pairing", "Verify data contains an invalid typed result.")
    refusals = list(record["refusals"])
    for refusal in (*refusals, *leg_refusals):
        validate_refusal(refusal)
        if refusal not in refusals:
            refusals.append(refusal)
    return dict(record, refusals=refusals)


def validate_reply(reply: object, *, negotiated=None) -> dict:
    """Verify a ``vp.vision.reply/v1`` envelope at the closed boundary.

    An extension is accepted only when this direction negotiated its schema ID
    and its validator returns exactly true (:7, UNITS_VISION_SDK.md:17).  The
    validators are injected so the check can run without a sibling lane.
    """
    validators = _negotiated(negotiated)
    if not isinstance(reply, dict):
        raise OutcomeError("invalid_reply", "A reply is an object.")
    if set(reply) - {"extensions"} != set(REPLY_MEMBERS):
        raise OutcomeError("invalid_reply", f"Reply members are exactly {REPLY_MEMBERS}.")
    if reply["schema"] != REPLY_SCHEMA:
        raise OutcomeError("invalid_reply", "Unsupported reply schema.")
    request_id = reply["request_id"]
    if request_id is not None and not _is_text(request_id):
        raise OutcomeError("invalid_reply", "request_id is a string or null.")
    op = reply["op"]
    if op is not None and not _is_text(op):
        raise OutcomeError("invalid_reply", "op is a string or null.")
    refusal = reply["refusal"]
    data = reply["data"]
    if data is not None and not isinstance(data, Mapping):
        raise OutcomeError("invalid_reply", "data is an object or null.")
    if "extensions" in reply:
        problem = _extension_problem(reply["extensions"], validators, side="reply")
        if problem is not None:
            raise OutcomeError("invalid_reply", problem)
    if type(reply["status"]) is not str:
        raise OutcomeError(
            "illegal_pairing", f"Expected a status string, got {reply['status']!r}."
        )
    if refusal is None:
        if reply["status"] in _REFUSAL_STATUSES:
            raise OutcomeError(
                "illegal_pairing", "A refusal status requires a refusal record."
            )
        row = outcome_for_status(reply["status"])
    else:
        if data is not None:
            raise OutcomeError("illegal_pairing", "A reply carries both data and a refusal.")
        validate_refusal(refusal)
        row = parse_outcome(refusal["code"], reply["status"], reply["rc"])
    if reply["status"] != row.status or not _is_int(reply["rc"]) or reply["rc"] != row.rc:
        raise OutcomeError(
            "illegal_pairing",
            f"{reply['status']}/{reply['rc']} does not match {row.status}/{row.rc}.",
        )
    if row.status == "pending":
        if op is None:
            raise OutcomeError("illegal_pairing", "A pending reply names its operation.")
        if op == "status":
            if data is not None:
                raise OutcomeError("illegal_pairing", "A pending status reply carries no data.")
        else:
            job_record(data)
    elif row.status in ("ok", "fail"):
        if op is None or data is None or not _is_text(data.get("schema")):
            raise OutcomeError("illegal_pairing", f"{row.status} needs a verb and typed data.")
        if op == "verify":
            _verify_result(data, row.status)
    return reply


def outcome_of_reply(reply: object, *, negotiated=None) -> Outcome:
    """Return the table row a reply reports."""
    validate_reply(reply, negotiated=negotiated)
    if reply["refusal"] is None:
        return outcome_for_status(reply["status"])
    return outcome_for_code(reply["refusal"]["code"])


def reply_for(
    decision: Decision,
    *,
    request_id=None,
    op=None,
    data=None,
    extensions=None,
    negotiated=None,
    retained=None,
    envelope=None,
    out_root_id=None,
):
    """Build the reply envelope for a decision and verify it.

    Pending emission reopens the receiver's retained lookup using the original
    request envelope and caller's output root. A pending status poll reports
    that retained work with null data. Completed verify replies carry the
    supplied result and the selected leg refusals.
    """
    if decision.refusal is not None and data is not None:
        raise OutcomeError("reply_override", "A refusal reply carries no data.")
    if decision.status == "pending":
        if decision.job is None:
            raise OutcomeError(
                "illegal_pairing", "A pending decision carries the retained job."
            )
        if (
            not isinstance(envelope, Mapping)
            or op is None or (op != "status" and op != envelope.get("op"))
            or request_id is None or request_id != envelope.get("request_id")
        ):
            raise OutcomeError("resume_conflict", "Pending reply identifiers must match the request.")
        job = pending_record(
            decision.job, retained=retained, envelope=envelope, out_root_id=out_root_id
        )
        if op == "status":
            if data is not None:
                raise OutcomeError("reply_override", "A pending status reply carries no data.")
        elif data is not None and (not isinstance(data, Mapping) or dict(data) != job):
            raise OutcomeError(
                "reply_override", "Pending data is the retained job this receiver selected."
            )
        else:
            data = job
    elif decision.status in ("ok", "fail"):
        if decision.data is not None:
            if data is not None and data != decision.data:
                raise OutcomeError("reply_override", "Completed data is the selected result.")
            data = decision.data
        if op == "verify":
            data = _verify_result(data, decision.status, decision.leg_refusals)
    if decision.code == "REQUEST_INVALID" and op not in CONTRACT_VERBS:
        op = None
    reply = {
        "schema": REPLY_SCHEMA,
        "request_id": request_id,
        "op": op,
        "status": decision.status,
        "rc": decision.rc,
        "data": data,
        "refusal": None if decision.refusal is None else dict(decision.refusal),
    }
    if extensions is not None:
        reply["extensions"] = extensions
    validate_reply(reply, negotiated=negotiated)
    return reply


def _envelope_problem(envelope: object, verbs: Mapping, negotiated: Mapping) -> str | None:
    """Return the envelope diagnostic literal, or None for a well-formed request."""
    if not isinstance(envelope, dict):
        return "malformed envelope"
    flags = [name for name in envelope if name not in REQUEST_MEMBERS + ("extensions",)]
    if flags:
        return f"unsupported request flags {sorted(flags)}"
    if envelope.get("schema") != REQUEST_SCHEMA:
        return "unsupported request schema"
    if not _is_text(envelope.get("request_id")):
        return "malformed request id"
    if not _is_text(envelope.get("op")):
        return "malformed operation"
    if "body" not in envelope:
        return "malformed envelope"
    if envelope["op"] not in verbs:
        return "unsupported envelope verb"
    if "extensions" in envelope:
        return _extension_problem(envelope["extensions"], negotiated, side="request")
    return None


def _stages(stages: object) -> Mapping:
    if not isinstance(stages, Mapping) or set(stages) != set(STAGE_CODES):
        raise OutcomeError(
            "invalid_stage_map", f"Stage keys are exactly {tuple(STAGE_CODES)}."
        )
    for name, code in stages.items():
        row = outcome_for_code(code)
        if row.status != "incomplete":
            raise OutcomeError(
                "illegal_pairing", f"Stage {name!r} must map to an incomplete code."
            )
    return stages


def _decision(
    row: Outcome,
    *,
    literal,
    upstream_rc,
    stage,
    origin,
    refusal=None,
    leg_refusals=(),
    job=None,
    data=None,
) -> Decision:
    return Decision(
        code=row.code,
        status=row.status,
        rc=row.rc,
        literal=literal,
        upstream_rc=upstream_rc,
        stage=stage,
        retry=None if row.code is None else RETRY_BY_CODE[row.code],
        origin=origin,
        refusal=refusal,
        leg_refusals=tuple(leg_refusals),
        job=job,
        data=data,
    )


def _sensitivity(observed: Mapping) -> bool:
    """Read the trusted sensitivity marks the diagnostic producer supplied."""
    provider = observed.get("provider")
    nested = provider.get("sensitive") if isinstance(provider, Mapping) else None
    marks = (observed.get("sensitive"), nested)
    for mark in marks:
        if mark is not None and type(mark) is not bool:
            raise OutcomeError("invalid_sensitivity", "A sensitivity mark is a boolean.")
    return observed.get("sensitive") is True or nested is True


def upstream_rc_for(stage: str, observed: Mapping):
    """Read the selected provider failure or the pool helper's timeout rc."""
    reported = observed.get("upstream_rc")
    if stage == "provider":
        provider = observed.get("provider")
        if isinstance(provider, Mapping) and provider.get("upstream_rc") is not None:
            return provider["upstream_rc"]
        return reported
    if stage == "lease" and reported == 3:
        return reported
    return None


def _observed_legs(observed: Mapping, stages: Mapping) -> tuple:
    """Collect blocking observations for diagnostics without assigning precedence."""
    legs = []
    if observed.get("lease") in TERMINAL_LEASES:
        legs.append(("lease", stages[LEG_STAGES["lease"]]))
    if observed.get("evidence") in ("expired", "missing", "unknown"):
        legs.append(("evidence", stages[LEG_STAGES["evidence"]]))
    return tuple(legs)


def _blocking_legs(folded: object, stages: Mapping):
    """Return the ordered blocking legs U01F selected, or None when it selected none."""
    if not isinstance(folded, Mapping):
        return None
    blocking = folded.get("blocking")
    if blocking is None:
        return None
    if not isinstance(blocking, (list, tuple)):
        raise OutcomeError("invalid_folded", "Blocking legs are an ordered list.")
    legs = []
    seen = set()
    for name in blocking:
        if name not in LEG_STAGES:
            raise OutcomeError(
                "invalid_folded", f"Blocking legs are drawn from {tuple(LEG_STAGES)}."
            )
        if name in seen:
            raise OutcomeError("invalid_folded", f"Blocking leg {name!r} repeats.")
        seen.add(name)
        legs.append((name, stages[LEG_STAGES[name]]))
    return tuple(legs)


def select(
    envelope,
    *,
    verbs,
    observed=None,
    origin="fixture",
    stages=STAGE_CODES,
    retained=None,
    negotiated=None,
) -> Decision:
    """Select the single primary outcome for one request before transport encoding.

    ``verbs`` maps each recognised operation to a body validator that returns
    exactly ``True`` for a valid body and raises ``ValueError`` to reject one.
    Any other exception is an unhandled execution error and terminates as
    ``INTERNAL_ERROR``.  ``observed`` carries the conditions the caller
    witnessed, each with a value from the closed domain for its key, so an
    unreadable condition is invalid rather than a silent pass.  ``retained`` is
    the receiver's own retained-job lookup and ``negotiated`` the injected
    extension validators for the request direction.  ``origin`` must be an
    admitted fixture origin.

    The ladder follows VISION_SDK_CONTRACT.md:135,139-151 and :153: envelope,
    body, declared digest, capability, policy, freshness, provider error, lost
    delivery acknowledgement, retained job, folded verdict, then the first
    blocking leg.  A provider error precedes a lost acknowledgement because a
    raising provider leaves no delivery evidence to read (:153).
    """
    if origin not in ADMITTED_ORIGINS:
        raise LivePathRefused(
            f"Origin {origin!r} has no admitted gate; live execution is AUSENTE."
        )
    if not isinstance(verbs, Mapping):
        raise OutcomeError("invalid_verbs", "The verb set is a mapping.")
    for name, validator in verbs.items():
        if not _is_text(name) or not callable(validator):
            raise OutcomeError("invalid_verbs", "Each verb maps to a body validator.")
    validators = _negotiated(negotiated)
    if observed is None:
        observed = {}
    if not isinstance(observed, Mapping):
        raise OutcomeError("invalid_observed", "Observed conditions are a mapping.")
    stage_codes = _stages(stages)

    adapter_literal = observed.get("literal")
    target = observed.get("target")
    request_id = envelope.get("request_id") if isinstance(envelope, dict) else None
    if not _is_text(request_id):
        request_id = None
    op = envelope.get("op") if isinstance(envelope, dict) else None
    if not _is_text(op):
        op = None
    sensitive = _sensitivity(observed)

    def platform(code, stage, literal):
        record = build_refusal(
            code,
            literal=literal,
            stage=stage,
            request_id=request_id,
            target=target,
            upstream_rc=upstream_rc_for(stage, observed),
            sensitive=sensitive,
            origin=origin,
        )
        row = outcome_for_code(code)
        return _decision(
            row,
            literal=record["literal"],
            upstream_rc=record["upstream_rc"],
            stage=stage,
            origin=origin,
            refusal=record,
        )

    problem = _envelope_problem(envelope, verbs, validators)
    if problem is not None:
        literal = adapter_literal if _is_text(adapter_literal) else problem
        return platform("REQUEST_INVALID", "envelope", literal)

    unknown = set(observed) - _OBSERVED_KEYS
    if unknown:
        raise OutcomeError("invalid_observed", f"Unknown conditions {sorted(unknown)}.")
    for name, allowed in _CONDITION_VALUES.items():
        value = observed.get(name)
        if value is not None and value not in allowed:
            raise OutcomeError(
                "invalid_observed", f"Condition {name!r} is one of {allowed}, not {value!r}."
            )
    upstream = observed.get("upstream_rc")
    if upstream is not None and not _is_int(upstream):
        raise OutcomeError("invalid_upstream_rc", "upstream_rc is an integer.")

    validator = verbs[envelope["op"]]
    try:
        body_valid = validator(envelope["body"])
    except ValueError:  # The documented way for a validator to reject a body.
        body_valid = False
    except Exception as error:  # An unhandled execution error terminates as error (:153).
        return platform(
            "INTERNAL_ERROR",
            "body",
            f"{type(error).__name__} in the body validator",
        )
    if body_valid is not True:
        return platform("INPUT_INVALID", "body", adapter_literal or "malformed typed input")

    if observed.get("digest") == "mismatch":
        return platform("PIN_MISMATCH", "digest", adapter_literal or "declared digest mismatch")

    capability = observed.get("capability")
    if capability is not None:
        if not isinstance(capability, Mapping):
            raise OutcomeError("invalid_capability", "Capability facts are a mapping.")
        required = capability.get("required", ())
        if not isinstance(required, (list, tuple)) or any(
            not _is_text(identifier) for identifier in required
        ):
            raise OutcomeError("invalid_capability", "Required identifiers are strings.")
        advertised = capability.get("advertised", {})
        if not isinstance(advertised, Mapping):
            raise OutcomeError("invalid_capability", "Advertised entries are a mapping.")
        for identifier in required:
            entry = advertised.get(identifier)
            if entry is None:
                return platform(
                    "UNSUPPORTED_CAPABILITY",
                    "capability",
                    adapter_literal or "required operation absent",
                )
            if not isinstance(entry, Mapping):
                raise OutcomeError("invalid_capability", "A capability entry is a mapping.")
            availability = entry.get("availability")
            if availability == "policy_denied":
                return platform(
                    "POLICY_DENIED",
                    "policy",
                    entry.get("reason") or adapter_literal or "policy denied",
                )
            if availability not in REQUIRED_CAPABILITY:
                return platform(
                    "UNSUPPORTED_CAPABILITY",
                    "capability",
                    entry.get("reason") or adapter_literal or "required operation absent",
                )

    if observed.get("policy") == "deny":
        return platform("POLICY_DENIED", "policy", adapter_literal or "policy denied")

    if observed.get("frame") in ("superseded", "expired", "stale"):
        return platform(
            "STALE_OBSERVATION", "freshness", adapter_literal or "superseded observation frame"
        )

    provider = observed.get("provider")
    if provider is not None:
        if not isinstance(provider, Mapping) or not _is_text(provider.get("literal")):
            raise OutcomeError("invalid_provider", "A provider error carries a literal.")
        nested = provider.get("upstream_rc")
        if nested is not None and not _is_int(nested):
            raise OutcomeError("invalid_provider", "A provider exit code is an integer.")
        return platform("INTERNAL_ERROR", "provider", provider["literal"])

    if observed.get("delivery") == "lost":
        return platform(
            "UNCERTAIN_OUTCOME", "delivery", adapter_literal or "delivery acknowledgement lost"
        )

    job = observed.get("job")
    if job is not None and observed.get("lease") not in TERMINAL_LEASES:
        record = pending_record(
            job,
            retained=retained,
            envelope=envelope,
            out_root_id=observed.get("out_root_id"),
        )
        return _decision(
            outcome_for_status("pending"),
            literal=None,
            upstream_rc=None,
            stage="job",
            origin=origin,
            job=record,
        )

    folded = observed.get("folded")
    observed_legs = _observed_legs(observed, stage_codes)
    if folded is not None:
        if not isinstance(folded, Mapping) or folded.get("verdict") not in (
            "pass",
            "fail",
            "unknown",
        ):
            raise OutcomeError("invalid_folded", "A folded verdict is pass, fail or unknown.")
        ordered = _blocking_legs(folded, stage_codes)
        verdict = folded["verdict"]
        if verdict == "fail":
            if ordered and any(leg not in observed_legs for leg in ordered):
                raise OutcomeError("invalid_folded", "U01F blockers contradict the observations.")
            # A witnessed fail outranks a timed-out leg; the leg diagnostics stay
            # in the result for the consumer (:153).
            legs = ordered or observed_legs
            if ordered:
                legs += tuple(leg for leg in observed_legs if leg not in ordered)
            refusals = tuple(
                build_refusal(
                    code,
                    literal=adapter_literal or f"{stage} leg timed out",
                    stage=stage,
                    request_id=request_id,
                    target=target,
                    upstream_rc=upstream_rc_for(stage, observed),
                    sensitive=sensitive,
                    origin=origin,
                )
                for stage, code in legs
            )
            return _decision(
                outcome_for_status("fail"),
                literal=None,
                upstream_rc=None,
                stage="assessment",
                origin=origin,
                leg_refusals=refusals,
                data=(
                    _verify_result(observed["result"], "fail", refusals)
                    if "result" in observed else None
                ),
            )
        if verdict == "pass":
            if ordered or observed_legs:
                raise OutcomeError(
                    "illegal_pairing", "A pass cannot carry a blocking leg."
                )
            return _decision(
                outcome_for_status("ok"),
                literal=None,
                upstream_rc=None,
                stage="assessment",
                origin=origin,
                data=(
                    _verify_result(observed["result"], "ok") if "result" in observed else None
                ),
            )
        # Only U01F may choose which of several observed blockers comes first.
        if ordered is None and len(observed_legs) > 1:
            raise OutcomeError("invalid_folded", "Competing blockers require U01F order.")
        if ordered is not None and (
            any(leg not in observed_legs for leg in ordered) or (not ordered and observed_legs)
        ):
            raise OutcomeError("invalid_folded", "U01F blockers contradict the observations.")
        legs = observed_legs if ordered is None else ordered
        if not legs:
            legs = (("evidence", stage_codes[LEG_STAGES["evidence"]]),)
        stage, code = legs[0]
        return platform(code, stage, adapter_literal or f"{stage} leg")

    if observed_legs:
        if len(observed_legs) > 1:
            raise OutcomeError("invalid_folded", "Competing blockers require U01F order.")
        stage, code = observed_legs[0]
        return platform(code, stage, adapter_literal or f"{stage} leg")

    raise OutcomeError("no_outcome", "No terminal condition was observed.")
