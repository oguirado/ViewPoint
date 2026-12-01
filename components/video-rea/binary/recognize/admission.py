# SPDX-License-Identifier: AGPL-3.0-only
"""Fail-closed preflight for the RF-B live route described by AGREED r2."""

from hashlib import sha256
from types import MappingProxyType

_ROLES = {
    "load": "binary_ingest",
    "decode": "binary_lift",
    "lift": "binary_lift",
    "opt": "binary_lift",
    "eval": "binary_lift",
    "model": "binary_model",
    "emit": "binary_model",
}
_BASE_GATES = (
    "U0 offline closure", "U0 image digest", "U1a manifest digest", "U1a vector digest",
    "U6", "U15", "sealed re.lift.job/v1 and authority-bound origin",
    "RF-Q live host admission", "MAIN enrolment", "Tools T03", "Tools T05", "Tools T06",
    "LocalOpenPolicy", "rea.live_activation/v2", "owner-selected exchange generation",
    "operation effect ruling and grants", "pinned capable provider", "fresh ConformanceReceipt",
    "independent exact-operation retained readback", "private namespace and role grants",
)
_SCOPED_GATES = {
    "llvm_seed": ("H-SEED",),
    "sleigh_icicle": ("H-15",),
    "busybox": ("H-BB",),
    "optional_capability": ("H-EXT",),
    "physical": ("D-TORO-STANDBY-NO-CONNECTION",),
    "capture": ("admitted C4/C5", "MAIN C6 authority", "owner-approved C7 path binding"),
}
# Owner-issued pins for each exact operation and gate are AUSENTE in B1U.
# A caller's evidence cannot define the authority pins.
_FROZEN_PINS = MappingProxyType({})


def assess_live_admission(role, operation, profile, job_origin, *, evidence=None, dependencies=()):
    """Report live preconditions on a claimed tuple without dispatching."""
    result = {"status": "LIVE_EXECUTION_PARKED", "promotion": False}
    route = (role, operation, profile, job_origin)
    if (
        any(type(value) is not str for value in route)
        or operation not in _ROLES
        or role != _ROLES[operation]
        or profile != "external_process"
        or job_origin not in ("fixture", "private")
    ):
        return {**result, "reason": "unrecognized_exact_route", "gates": {}}
    if type(dependencies) not in (list, tuple) or any(
        type(dependency) is not str or dependency not in _SCOPED_GATES
        for dependency in dependencies
    ):
        return {**result, "reason": "unrecognized_dependency", "gates": {}}
    if evidence is not None and type(evidence) is not dict:
        return {**result, "reason": "malformed_evidence", "gates": {}}

    required = list(_BASE_GATES)
    if operation != "load":
        required.append("U7")
    if operation not in ("load", "decode"):
        required.append("U8")
    if operation in ("model", "emit"):
        required.extend(("U10", "production re.codefacts/v1 schema and pins"))
    for dependency in dependencies:
        required.extend(_SCOPED_GATES[dependency])

    gates = {}
    for gate in required:
        pin = _FROZEN_PINS.get((route, gate))
        material = evidence.get(gate) if evidence is not None else None
        if pin is None or material is None:
            gates[gate] = "AUSENTE"
        elif type(material) is not bytes or sha256(material).hexdigest() != pin:
            gates[gate] = "PIN_MISMATCH"
        else:
            gates[gate] = "PIN_MATCH"
    return {**result, "reason": "offline_fixture_only", "gates": gates}
