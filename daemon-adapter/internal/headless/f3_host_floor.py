"""Pure evaluation of the offline F3 desktop host floor candidate.

The verifier receives a MAIN evidence pin through its trusted inputs. The pin
covers one captured meminfo sample, its monotonic times and limit, and every
reservation and floor used in the comparison. Replaying a pin evaluates that
recorded instant. This module has no authority to issue or settle reservations.

Pinned-evidence protocol (versioned record: docs/b5/f3_host_floor.json,
evidence_schema): ProfileProof carries profile_sha256 (64 lowercase hex)
and main_revision (40 lowercase hex); EvidencePin carries snapshot_sha256
(64 lowercase hex). The snapshot preimage is the UTF-8 JSON encoding of
[policy_id, asdict(FloorEvidence)] with sort_keys, separators (",", ":")
and ensure_ascii=False, hashed with SHA-256. Lowercase-only hex is a
documented format rule; uppercase pins are refused. Refusal replies carry
code/reason/retry_after/retry_on/next_command with decision replies adding
free_bytes/needed_bytes; retry_after/next_command stay None (offline pure
evaluator with no CLI/MCP run_id -- retry_on is the recovery hint).
"""

from dataclasses import asdict, dataclass
from hashlib import sha256
from hmac import compare_digest
import json
import re


POLICY_ID = "vp.f3_host_floor/v2"
KIB = 1024
GIB = 1024**3
TOTAL_DIVISOR = 3
ROUND_UP_BYTES = 256 * 1024**2
MIN_FLOOR_BYTES = 2 * GIB
MAX_FLOOR_BYTES = 32 * GIB
MAX_MEMINFO_BYTES = 16 * KIB
MAX_INCUMBENT_CHARGES = 1024

_UINT64_MAX = 2**64 - 1
_KB_DIGITS = len(str(_UINT64_MAX // KIB))
_MEMINFO_FIELD = re.compile(r"^[ \t]*(MemTotal|MemAvailable)\b", re.MULTILINE)
_MEMINFO_VALUE = re.compile(r"(?:MemTotal|MemAvailable):[ \t]+([0-9]+) kB$", re.MULTILINE)
_INVALID_TELEMETRY = "TELEMETRY_MISSING_OR_INVALID"
_FRESH_EVIDENCE = "fresh_pinned_evidence"


@dataclass(frozen=True, slots=True)
class ProfileProof:
    profile_sha256: str
    main_revision: str


@dataclass(frozen=True, slots=True)
class EvidencePin:
    """Expected profile and snapshot digest supplied by the offline verifier."""

    profile: ProfileProof
    snapshot_sha256: str


@dataclass(frozen=True, slots=True)
class FloorEvidence:
    """Snapshot covered by the pin, including the recorded evaluation time."""

    profile: ProfileProof
    meminfo: str
    sample_mono_ns: int
    now_mono_ns: int
    max_sample_age_ns: int
    incumbent_reservations_bytes: tuple[int, ...]
    requested_reservation_bytes: int
    configured_floor_bytes: int
    override_floor_bytes: int | None = None


def _refusal_reply(code: str, reason: str, retry_on: str) -> dict:
    # Offline pure evaluator: retry_after/next_command stay None by design
    # (no CLI/MCP run_id); retry_on carries the recovery hint. See record.
    return {
        "code": code,
        "reason": reason,
        "retry_after": None,
        "retry_on": retry_on,
        "next_command": None,
    }


class FloorRefusal(ValueError):
    """Invalid or unverified inputs to the offline evaluator."""

    def __init__(self, code: str, reason: str, *, retry_on: str = "owner_or_tools_evidence_changed"):
        super().__init__(reason)
        self.reply = _refusal_reply(code, reason, retry_on)


def _telemetry_refusal(reason: str) -> FloorRefusal:
    return FloorRefusal(_INVALID_TELEMETRY, f"invalid telemetry: {reason}", retry_on=_FRESH_EVIDENCE)


@dataclass(frozen=True)
class CandidateFloorDecision:
    """Capacity arithmetic for an offline comparison."""

    policy_floor_bytes: int
    floor_bytes: int
    available_bytes: int
    incumbent_charge_bytes: int
    required_bytes: int
    reason: str | None

    @property
    def reply(self) -> dict | None:
        if self.reason is None:
            return None
        reply = _refusal_reply(self.reason, "available memory is below the floor plus reservations", _FRESH_EVIDENCE)
        return {**reply, "free_bytes": self.available_bytes, "needed_bytes": self.required_bytes}


def _is_uint64(value: object, minimum: int = 0) -> bool:
    return type(value) is int and minimum <= value <= _UINT64_MAX


def candidate_floor_bytes(mem_total_bytes: int) -> int:
    """Round the exact third of MemTotal up and clamp it to the policy bounds."""
    if not _is_uint64(mem_total_bytes, 1):
        raise _telemetry_refusal("MemTotal must be a positive byte count")
    total_per_step = TOTAL_DIVISOR * ROUND_UP_BYTES
    steps = (mem_total_bytes + total_per_step - 1) // total_per_step
    return min(MAX_FLOOR_BYTES, max(MIN_FLOOR_BYTES, steps * ROUND_UP_BYTES))


def _memory_counters(meminfo: str) -> tuple[int, int]:
    if "\x00" in meminfo:
        raise _telemetry_refusal("meminfo sample contains a NUL byte")
    counters = {}
    for field in _MEMINFO_FIELD.finditer(meminfo):
        name = field[1]
        row = _MEMINFO_VALUE.match(meminfo, field.start(1))
        if name in counters or row is None:
            raise _telemetry_refusal(f"expected one {name} row in kB")
        digits = row[1].lstrip("0") or "0"
        if len(digits) > _KB_DIGITS:
            raise _telemetry_refusal(f"{name} byte count exceeds uint64")
        count = int(digits) * KIB
        if not _is_uint64(count):
            raise _telemetry_refusal(f"{name} byte count exceeds uint64")
        counters[name] = count

    total = counters.get("MemTotal")
    available = counters.get("MemAvailable")
    if total is None or total == 0 or available is None or available > total:
        raise _telemetry_refusal("missing or inconsistent memory counters")
    return total, available


def _hex_pin(value: object, size: int) -> bool:
    return type(value) is str and len(value) == size and re.fullmatch(r"[0-9a-f]+", value) is not None


def _valid_profile(proof: object) -> bool:
    return (
        type(proof) is ProfileProof
        and _hex_pin(proof.profile_sha256, 64)
        and _hex_pin(proof.main_revision, 40)
    )


def _bound_floor_input(evidence: FloorEvidence, pin: EvidencePin) -> tuple[int, int]:
    if type(pin) is not EvidencePin or not _valid_profile(pin.profile) or not _hex_pin(pin.snapshot_sha256, 64):
        raise FloorRefusal("DESK_ADMISSION_HELD", "a valid MAIN evidence pin is required")
    if type(evidence) is not FloorEvidence or not _valid_profile(evidence.profile):
        raise FloorRefusal("DESK_ADMISSION_HELD", "valid profile authorization evidence is required")
    if evidence.profile.profile_sha256 != pin.profile.profile_sha256:
        raise FloorRefusal("DESK_GUARDIAN_POLICY_MISMATCH", "profile digest differs from its pin")
    if evidence.profile.main_revision != pin.profile.main_revision:
        raise FloorRefusal("DESK_GUARDIAN_POLICY_MISMATCH", "MAIN revision differs from its pin")

    if not all(_is_uint64(value) for value in (
        evidence.sample_mono_ns, evidence.now_mono_ns, evidence.max_sample_age_ns,
    )):
        raise _telemetry_refusal("expected monotonic timestamps and a maximum age")
    if evidence.max_sample_age_ns == _UINT64_MAX:
        raise _telemetry_refusal("maximum age cannot use the saturated uint64 value")
    if type(evidence.meminfo) is not str:
        raise _telemetry_refusal("expected a meminfo sample")
    if len(evidence.meminfo) > MAX_MEMINFO_BYTES:
        raise _telemetry_refusal("meminfo sample exceeds the byte limit")
    try:
        sample_bytes = evidence.meminfo.encode("utf-8")
    except UnicodeEncodeError:
        raise _telemetry_refusal("meminfo sample must be UTF-8") from None
    if len(sample_bytes) > MAX_MEMINFO_BYTES:
        raise _telemetry_refusal("meminfo sample exceeds the byte limit")

    charges = evidence.incumbent_reservations_bytes
    if type(charges) is not tuple:
        raise FloorRefusal("DESK_ADMISSION_HELD", "invalid incumbent reservation charges")
    if len(charges) > MAX_INCUMBENT_CHARGES:
        raise FloorRefusal("DESK_ADMISSION_HELD", "incumbent reservation count exceeds the limit")
    if not all(_is_uint64(charge, 1) for charge in charges):
        raise FloorRefusal("DESK_ADMISSION_HELD", "invalid incumbent reservation charges")
    if not _is_uint64(evidence.requested_reservation_bytes, 1):
        raise FloorRefusal("DESK_ADMISSION_HELD", "invalid requested reservation charge")
    if not _is_uint64(evidence.configured_floor_bytes):
        raise FloorRefusal("DESK_ADMISSION_HELD", "invalid configured floor")
    if evidence.override_floor_bytes is not None and not _is_uint64(evidence.override_floor_bytes):
        raise FloorRefusal("DESK_ADMISSION_HELD", "invalid floor override")

    # Hash the complete, bounded snapshot using canonical field order and UTF-8.
    encoded = json.dumps(
        [POLICY_ID, asdict(evidence)], sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    if not compare_digest(sha256(encoded).hexdigest(), pin.snapshot_sha256):
        raise FloorRefusal("DESK_ADMISSION_HELD", "evidence differs from the MAIN snapshot pin")
    age = evidence.now_mono_ns - evidence.sample_mono_ns
    if age < 0:
        raise FloorRefusal(
            "TELEMETRY_CLOCK_SKEW", "invalid telemetry: sample is in the future", retry_on=_FRESH_EVIDENCE,
        )
    if age > evidence.max_sample_age_ns:
        raise FloorRefusal("TELEMETRY_STALE", "invalid telemetry: sample is stale", retry_on=_FRESH_EVIDENCE)
    return _memory_counters(evidence.meminfo)


def _checked_sum_u64(values: tuple[int, ...]) -> int:
    total = 0
    for value in values:
        total += value
        if total > _UINT64_MAX:
            raise FloorRefusal("DESK_ADMISSION_HELD", "required bytes overflow uint64")
    return total


def evaluate_candidate(*, evidence: FloorEvidence, pin: EvidencePin) -> CandidateFloorDecision:
    """Check a captured snapshot against independently trusted offline pins."""
    total, available = _bound_floor_input(evidence, pin)
    policy_floor = candidate_floor_bytes(total)
    floor = max(policy_floor, evidence.configured_floor_bytes)
    override_floor = evidence.override_floor_bytes
    if override_floor is not None:
        if override_floor < floor:
            raise FloorRefusal("DESK_ADMISSION_HELD", "floor override cannot lower the effective floor")
        floor = override_floor
    floor = (floor + KIB - 1) // KIB * KIB

    incumbent_charge = _checked_sum_u64(evidence.incumbent_reservations_bytes)
    required = _checked_sum_u64((floor, incumbent_charge, evidence.requested_reservation_bytes))
    return CandidateFloorDecision(
        policy_floor_bytes=policy_floor,
        floor_bytes=floor,
        available_bytes=available,
        incumbent_charge_bytes=incumbent_charge,
        required_bytes=required,
        reason="CAPACITY_BELOW_FLOOR" if available < required else None,
    )
