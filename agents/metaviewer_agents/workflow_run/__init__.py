"""Pure, offline run state for a revision-pinned JSON workflow.

The library owns five things and nothing else: the canonical revision pin of a
graph, an append-only run journal that survives a crash at the write boundary,
reconciliation of an effect key so it is applied at most once across replays,
single-use approval consumption, and the projection of the journal into the
published ``vp.workflow_run/v1`` ``Run`` record. The journal also holds the two
records the contract's delivery discipline needs and a single line cannot state:
one destination acknowledgement per committed destination, and the
determination that a recorded attempt never entered the sender.

It has no scheduler, no executor, no socket, no clock and no CLI: the operations
that would need those (``workflow run``, ``run stop``, ``run decide``) keep their
service obligations, and this package provides the durable state they rest on.
Standard library only, so it can be imported by the agent package without a
dependency and used from a test without a daemon.

The published records are ``vp.workflow/v1`` ``Graph`` and ``Revision``,
``vp.workflow_run/v1`` ``Receipt``, ``Commit``, ``Run``, ``Approval``,
``ApprovalPreimage``, ``ApprovalAuthorization`` and ``Refusal``. The journal's
own line framing, the ``step_key`` preimage and the canonical graph digest are
this library's, documented where they are defined.
"""

from __future__ import annotations

from .canonical import (
    CanonicalError,
    canonical_digest,
    effect_sha256,
    is_digest,
    is_generation,
    is_id,
    jcs_bytes,
    read_bounded_bytes,
    revision_sha256,
    strict_json,
    step_key,
    text_sha256,
)
from .errors import CODES, Refusal
from .journal import (
    BINDING_FIELDS,
    BODY_KINDS,
    MAX_JOURNAL_BYTES,
    MAX_RECORD_BYTES,
    Journal,
    Snapshot,
)
from .projection import project
from .records import (
    APPROVAL_STATES,
    DELIVERY_VALUES,
    Q14_TABLE,
    RECEIPT_FIELDS,
    RECEIPT_STATUSES,
    RUN_STATES,
    check_acknowledgement,
    check_authorization,
    check_commit,
    check_destination,
    check_determination,
    check_preimage,
    check_receipt,
    check_run,
    check_witness,
)
from .reconcile import DELIVER, IDLE, RECONCILE, REDISPATCH, SETTLED, Reconciler
from .revision import (
    check_start_inputs,
    pin_revision,
    validate_graph,
)
from .verifier import EFFECT_WITNESS_FIELDS, Verifier

__all__ = [
    "APPROVAL_STATES",
    "BINDING_FIELDS",
    "BODY_KINDS",
    "CODES",
    "CanonicalError",
    "DELIVER",
    "DELIVERY_VALUES",
    "EFFECT_WITNESS_FIELDS",
    "IDLE",
    "Journal",
    "MAX_JOURNAL_BYTES",
    "MAX_RECORD_BYTES",
    "Q14_TABLE",
    "RECEIPT_FIELDS",
    "RECEIPT_STATUSES",
    "RECONCILE",
    "REDISPATCH",
    "RUN_STATES",
    "SETTLED",
    "Reconciler",
    "Snapshot",
    "Verifier",
    "Refusal",
    "canonical_digest",
    "check_acknowledgement",
    "check_authorization",
    "check_commit",
    "check_destination",
    "check_determination",
    "check_preimage",
    "check_receipt",
    "check_run",
    "check_start_inputs",
    "check_witness",
    "effect_sha256",
    "is_digest",
    "is_generation",
    "is_id",
    "jcs_bytes",
    "pin_revision",
    "project",
    "read_bounded_bytes",
    "revision_sha256",
    "step_key",
    "strict_json",
    "text_sha256",
    "validate_graph",
]
