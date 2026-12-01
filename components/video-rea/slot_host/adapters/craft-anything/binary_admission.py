# SPDX-License-Identifier: AGPL-3.0-only
"""Readiness checks for the parked RF-B routes."""

import re

from slot_host.runtime.live_park import LIVE_EXECUTION_PARKED

from .fixture_format import OPERATIONS


# RE_JOINT_INTERFACE.md, AGREED r2 §2. These are readiness checks only.
JOINT_ROUTES = {
    'load': ('binary_ingest', ('U6',)),
    'decode': ('binary_lift', ('U6', 'U7')),
    'lift': ('binary_lift', ('U6', 'U7', 'U8')),
    'opt': ('binary_lift', ('U6', 'U7', 'U8')),
    'eval': ('binary_lift', ('U6', 'U7', 'U8')),
    'model': ('binary_model', ('U6', 'U7', 'U8', 'U10')),
    'emit': ('binary_model', ('U6', 'U7', 'U8', 'U10')),
}
HOST_GATES = (
    'RF-Q', 'MAIN', 'T03', 'T05', 'T06', 'LocalOpenPolicy', 'rea.live_activation/v2',
    'ConformanceReceipt', 'independent exact-operation retained readback',
    'named install and transport', 'provider digest', 'implementation digest', 'adapter digest',
    'owner-selected exchange generation', 'authorised effect mapping',
)
FROZEN_TORO = (
    'U0 offline closure', 'U0 image', 'U1a manifest', 'U1a vectors', 'U15',
    'sealed re.lift.job/v1 and verified origin',
)
HOLDS = ('H-SEED', 'H-15', 'H-BB', 'H-EXT', 'D-TORO-STANDBY-NO-CONNECTION')
SHA256 = re.compile(r'[0-9a-f]{64}')


def check_live_admission(role, operation, *, profile, origin, refs=None, holds=(), trace=False):
    """Report missing or unverified prerequisites for an exact live operation."""
    joint = JOINT_ROUTES.get(operation)
    expected_role = joint[0] if joint else OPERATIONS.get(operation)
    report = {'passed': False, 'status': LIVE_EXECUTION_PARKED, 'installation': 'not_installed',
              'role': role, 'operation_id': operation, 'execution_profile': profile, 'origin': origin}
    if expected_role is None or (role, profile, origin) != (expected_role, 'external_process', 'private'):
        return {**report, 'reason': 'LIVE_ROUTE_MISMATCH', 'gates': {}}
    if not all(hold in HOLDS for hold in holds):
        raise ValueError('unknown RF-B hold')

    required = HOST_GATES + tuple(hold for hold in HOLDS if hold in holds)
    if joint:
        required += FROZEN_TORO + joint[1]
        if operation in ('model', 'emit'):
            required += ('production re.codefacts/v1 pins',)
        if trace:
            required += ('C4/C5', 'C6', 'C7 owner-approved physical path', 'independent trace witness')

    refs = {} if refs is None else refs
    if type(refs) is not dict or refs.keys() - set(required):
        raise ValueError('unexpected admission references')
    gates = {}
    for gate in required:
        value = refs.get(gate)
        if value is None:
            gates[gate] = 'AUSENTE'
        elif type(value) is not str or SHA256.fullmatch(value) is None:
            gates[gate] = 'INVALID_SHA256'
        else:
            # Owner-issued validators and frozen production pins are absent in this package.
            gates[gate] = 'UNVERIFIED'
    return {**report, 'reason': 'LIVE_EVIDENCE_REQUIRED', 'gates': gates}
