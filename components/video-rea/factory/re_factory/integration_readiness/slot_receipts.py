# SPDX-License-Identifier: AGPL-3.0-only
"""Read synthetic external run envelopes for the two accepted slot contracts.

The reader and its runtime trace dependency use the standard library. The
reader checks recorded evidence for completeness and consistency with the
frozen contracts. Exact binding requires the fixture observer's separately
retained records.

An envelope is one strict JSON object. Duplicate keys and non-finite numbers
refuse::

    {"schema": "re.slot_run_envelope/v1", "scope": "offline_fixture", "tree": "<tree>",
     "live": {"installation_status": "not_installed", "live_status": "LIVE_EXECUTION_PARKED",
              "live_admission_receipt": "AUSENTE", "promotion": false},
     "runs": [{"run_id": "...", "tree": "<tree>", "command": "...", "command_sha256": "<sha256>",
               "rc": 0, "report": "<terminal run.py line>", "report_sha256": "<sha256>",
               "zero_start": {"run_id": "...", "tree": "<tree>", "command_sha256": "<sha256>",
                              "report_sha256": "<sha256>", "process_starts": 0, "events": [],
                              "effect_dispatches": 0, "control": ["os.exec"]},
               "contracts": {"SLOT_EXACT_BINDING_B2": {...}, "SLOT_REFUSAL_READBACK_B2": {...}}}]}

A run binds four records of the same run: its tree equals the envelope tree,
``command_sha256`` is the SHA-256 of the command text, ``report`` is the
terminal line run.py prints with its digest, and ``zero_start`` names the same
run, tree, command digest and report digest. The witness records an integer
``process_starts``, every audit event of its measured windows, the effect
dispatches, and the events its own ``os.exec`` liveness control raised.

For every run the caller supplies an independent ``runner_captures`` record
with ``{tree, run_id, argv, rc, report, assigned_ids}``. The recorder captures
the invoked argv from the repository root, collects the ordered IDs from the
selected suite on that tree before running it, and retains the exit and
terminal line. Verification compares the recorded selection with the report's
modules or discovery root and uses the collected IDs to check completeness.
The envelope's command text is the space-joined admissible argv. The reader
trusts the caller's independent records and never imports or runs the suite.

A ``slot_host/runtime`` discovery run joins module-selected contract evidence
on an explicit ``expected_tree``. It carries no contracts. For this join the
caller supplies ``start_witnesses``, indexed by run ID, with the independent
zero-start record for each run, and ``discovery_witnesses``, indexed by discovery
run ID. Each discovery witness holds ``trace`` (the retained runtime trace
record) and ``dispatches`` (the runner's separately recorded dispatch identities
in order). The first dispatch must carry the captured runner argv. Unverified
discovery yields no joined contract credit.

``report`` is the closed run.py report: ``status, reason, reasons, discover,
modules, assigned, tests_run, passed, skipped, skip_reasons, errors, failures,
expected_failures, unexpected_successes, assigned_ids, started_ids, missing_ids,
unexpected_ids``. Every count is a nonnegative integer. ``discover`` is null
with named modules, or one of the five roots run.py admits with no module.
Each ``skip_reasons`` row is ``{id, reason, required}``. run.py derives
``required`` from the mode, the case and the reason: an owner-pending reason is
required outside discovery, and in discovery unless the case is one of its
allowlisted live stubs under its exact reason. The reader derives it the same
way and refuses a skip run.py marks required or did not mark as the row claims.

``SLOT_EXACT_BINDING_B2`` evidence is ``{"slots": {...}}``. Each slot names its
``transport, framing, adapter_id, status`` and an ``operations`` object. Each
operation carries ``route`` (``ext.<slot>.<operation>``), the manifest
``binding``, the ``parked`` result of the correct binding, the ``window``
measured for it, the ``refusals`` of substituted identities, copies of the
witness's ``observations`` and its ``starts``. ``parked`` is ``{reason,
installation_status, live_status, live_admission_receipt, promotion, stages,
main_enrolment, live_gates}``. ``live_gates`` carries exactly the ten gate names
admission.py emits, each AUSENTE. A binding is compared as JSON: a boolean is
not the manifest integer.

A refusal is one substitution the accepted case makes of that operation, found
by its ``substitution`` name and refusing under that substitution's reason::

    {"substitution": "carrier.tool", "reason": "fixture_carrier_mismatch",
     "wire": "mcp_stdio", "transport_reached": true, "adverse": {...},
     "installation_status": "not_installed", "live_status": "LIVE_EXECUTION_PARKED",
     "live_admission_receipt": "AUSENTE", "promotion": false, "status": null, "rc": null,
     "window": {"route": "ext.rea.record", "adapter_id": "rea.mcp.v1", "substitution": "carrier.tool",
                "wire": "mcp_stdio", "carrier": "<the tools/call line the operation frames>",
                "adverse": {...}, "events": [], "effect_dispatches": 0}}

``ATTEMPTS`` is every substitution of every operation. Two substitutions of an
``mcp_tool`` or ``host_composition`` operation refuse under
``fixture_carrier_mismatch``; the name tells them apart, not the reason.
``adverse`` is the input offered on that round trip.

An attempt is the correct binding, or one substitution. The correct binding's
result is ``parked`` and its window is the operation's ``window``, named
``production_gates_absent``; a substitution's window is its row's ``window``. A
window is bound to what that one attempt offered: its ``route``, the slot's
``adapter_id``, its ``substitution`` name, the ``wire`` it was offered on, the
``carrier`` the operation frames and its ``adverse`` input (none for the correct
binding). It records no start and no effect dispatch. Another attempt's window
does not stand for it, under its own label or under a rewritten one: across
the nine operations no two attempts offer the same adapter, wire, carrier and
adverse input.

The operation's ``observations`` must agree with its claimed windows. The caller
supplies the fixture observer's retained records separately to ``verify``, one
``{tree, run_id, command_sha256, report_sha256, window}`` object per round trip
in a list. Each record must match the exact run and a unique claimed window at
its route and substitution. ``starts`` is ``{windows, events, effect_dispatches}``.
Its window count can verify only when every counted window, nine per operation,
has exactly one retained record with no start or effect dispatch.
For a discovery join, each retained record also carries an observer-generated
``nonce``. The caller supplies ``observation_seals`` from the trusted observer
separately: SHA-256 digests of the complete canonical retained records. Neither
the nonces nor the seals appear in the envelope. In a join every supplied record
is checked, sealed or not. Each must name the carrier run and one of its claimed
windows, and no two records may stand for one window. A record without the
observer's seal satisfies no claim: beside the sealed record of its window, or
beside an earlier copy of it, it is a replay, and alone it leaves that window
unobserved. That holds for a record carrying a nonce no seal answers, which is
refused under ``WINDOW_BINDING`` as well: its seal decides what it satisfies,
not whether it is counted.

``SLOT_REFUSAL_READBACK_B2`` evidence is ``{slot_id, route, request_id,
installations, default_installation, target_installation, reason, origins,
readback, starts}``. The parked request ``12345678-args-test`` names slot ``rea``
and installation ``local-2``; its normalized digest is pinned, so the receipt,
the published readback record and both inspect replies must name that slot and
``local-2``. Each inspect reply carries the pinned digest of the normalized
readback request, not the record request's. ``origins`` holds ``local`` and
``owner``; each holds the ``cli``, ``mcp`` and ``json`` faces. ``readback``
holds the ``cli`` and ``mcp`` faces of ``host.slot.inspect``. A face is
``{"reply": {...}}`` and, on CLI and MCP, a ``delivery``: ``{exit, stdout,
stderr}`` on CLI and ``{is_error, text}`` on MCP. A reply is the closed
``vp.control.reply/v1``.

``verify`` returns ``{"status", "reasons", "findings", "tree", "contracts"}``.
``OK`` means every run binds and both contracts verify. Any refusal is ``HOLD``
with its distinct reason codes and one ``{code, path}`` finding each.
"""

from hashlib import sha256
import json
import re

if __package__:
    from .runtime_trace import verify_trace
else:
    from runtime_trace import verify_trace

__all__ = ["CONTRACTS", "SCHEMA", "terminal_report", "verify"]

SCHEMA = "re.slot_run_envelope/v1"
SCOPE = "offline_fixture"
PARKED = "LIVE_EXECUTION_PARKED"
ABSENT = "AUSENTE"
NOT_INSTALLED = "not_installed"
MAIN_DENY_REASON = "main_not_enrolled: owner-pending: MAIN"
PRODUCTION_GATES_ABSENT = "production_gates_absent"
WITNESS_CONTROL = ["os.exec"]

EXACT_BINDING = "SLOT_EXACT_BINDING_B2"
REFUSAL_READBACK = "SLOT_REFUSAL_READBACK_B2"
# Accepted commits and the case each contract requires in the bound run.
CONTRACTS = {
    EXACT_BINDING: {
        "commit": "96368d1848a38cdb750440e4e114b63304779f89",
        "test": "slot_host.adapters.rea.tests.test_q2_admission.Q2AdmissionTests"
                ".test_every_manifest_operation_reaches_main_gate_and_refuses_substitutions",
    },
    REFUSAL_READBACK: {
        "commit": "0962741af8f68628f0466c98a08a525d2d8144bb",
        "test": "slot_host.projections.tests.test_projected_refusal_readback"
                ".ProjectedRefusalReadbackTests"
                ".test_cli_and_mcp_reproduce_one_parked_refusal_its_reason_and_zero_starts",
    },
}

# Declared transports of the three not_installed slot manifests.
SLOTS = {
    "rust-anything": {"transport": "cli_argv", "framing": "none", "alternate": "mcp_stdio",
                      "adapter_id": "rust-anything.cli.v1"},
    "craft-anything": {"transport": "cli_argv", "framing": "none", "alternate": "mcp_stdio",
                       "adapter_id": "craft-anything.cli.v1"},
    "rea": {"transport": "mcp_stdio", "framing": "jsonrpc_stdio", "alternate": "cli_argv",
            "adapter_id": "rea.mcp.v1"},
}
OPERATIONS = ("record", "replay", "compare")
BINDINGS = {
    ("rust-anything", "record"): {
        "kind": "cli_subcommand", "argv": ["record"],
        "typed_args": [{"name": "target", "type": "path", "position": 0}],
    },
    ("rust-anything", "replay"): {"kind": "host_composition", "mini_tool": "behaviour.replay",
                                  "native_call": "diff"},
    ("rust-anything", "compare"): {"kind": "host_composition", "mini_tool": "behaviour.compare",
                                   "native_call": None},
    ("craft-anything", "record"): {"kind": "host_composition", "mini_tool": "behaviour.record",
                                   "native_call": None},
    ("craft-anything", "replay"): {"kind": "host_composition", "mini_tool": "behaviour.replay",
                                   "native_call": None},
    ("craft-anything", "compare"): {"kind": "host_composition", "mini_tool": "behaviour.compare",
                                    "native_call": None},
    ("rea", "record"): {"kind": "mcp_tool", "tool": "export_evidence_bundle"},
    ("rea", "replay"): {"kind": "host_composition", "mini_tool": "behaviour.replay", "native_call": None},
    ("rea", "compare"): {"kind": "mcp_tool", "tool": "compare_artifacts"},
}
# Each substituted identity, the wire it was offered and whether the transport was reached.
IDENTITY_REFUSALS = {
    "operation_transport_not_declared": ("alternate", False),
    "owner_binding_mismatch": ("declared", True),
    "receipt_mismatch": ("declared", True),
    "inspector_mismatch": ("declared", True),
    "receipt_stale": ("declared", True),
    "retained_readback_mismatch": ("declared", True),
    "fixture_carrier_mismatch": ("declared", True),
    "fixture_carrier_invalid": ("declared", False),  # cli_subcommand only
}
# Every substitution the accepted case makes of an operation after the transport swap, in its order:
# the name that identifies it within its operation, the reason it refuses under and the adverse
# input offered on its round trip. A reissued inspector is another identity under the owner's
# inspector principal; a stale receipt is read at its expiry [CITED: slot_host/adapters/rea/tests/
# test_q2_admission.py, test_every_manifest_operation_reaches_main_gate_and_refuses_substitutions].
IDENTITY_ATTEMPTS = (
    ("owner_binding", "owner_binding_mismatch", {"binding": {"installation_ref": "fixture:substituted"}}),
    ("receipt", "receipt_mismatch", {"binding": {"installation_ref": "fixture:substituted"},
                                     "owner": {"binding": {"installation_ref": "fixture:substituted"}}}),
    ("inspector", "inspector_mismatch", {"inspector": "reissued"}),
    ("receipt_expiry", "receipt_stale", {"now": "expires_at"}),
    ("retained_readback", "retained_readback_mismatch", {"readback": {"index": {"operation": "other_operation"}}}),
)
# The attempt of the correct binding: its result is parked under this reason and its window carries its name.
CORRECT = PRODUCTION_GATES_ABSENT
# The argv the accepted case frames for the one cli_subcommand operation.
CLI_ARGV = ["fixture-target"]


def _carrier(binding):
    """The carrier an operation frames: what its transport is asked to carry.

    The accepted fixture frames it by binding kind: the subcommand and its typed
    target, the newline-delimited tools/call message, or the mini tool and its
    native call [CITED: slot_host/runtime/binding.py, fixture_operation_carrier].
    """
    kind = binding["kind"]
    if kind == "cli_subcommand":
        return [*binding["argv"], *CLI_ARGV]
    if kind == "mcp_tool":
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": binding["tool"], "arguments": {}}}
        return json.dumps(request, separators=(",", ":")) + "\n"
    return [binding["mini_tool"], binding["native_call"]]


CARRIERS = {(slot, operation): _carrier(binding) for (slot, operation), binding in BINDINGS.items()}


def _carrier_attempts(binding):
    """The two carrier substitutions of one binding kind: the transport's echo is not the framed carrier."""
    kind = binding["kind"]
    if kind == "cli_subcommand":
        return (("carrier.subcommand", "fixture_carrier_mismatch", {"response": ["other-subcommand", *CLI_ARGV]}),
                ("carrier.argv", "fixture_carrier_invalid", {"argv": [""]}))
    if kind == "mcp_tool":
        message = _carrier(binding)
        return (("carrier.tool", "fixture_carrier_mismatch",
                 {"response": message.replace(binding["tool"], "other_tool")}),
                ("carrier.framing", "fixture_carrier_mismatch", {"response": message.rstrip("\n")}))
    return (("carrier.mini_tool", "fixture_carrier_mismatch", {"response": ["other.tool", binding["native_call"]]}),
            ("carrier.native_call", "fixture_carrier_mismatch",
             {"response": [binding["mini_tool"], "other_native_call"]}))


# One row per substitution of each manifest operation: its name, its reason and its adverse input.
ATTEMPTS = {(slot, operation): (
    ("transport", "operation_transport_not_declared", {"wire": SLOTS[slot]["alternate"]}),
    *IDENTITY_ATTEMPTS, *_carrier_attempts(BINDINGS[slot, operation]))
    for slot in SLOTS for operation in OPERATIONS}


def _attempts(slot, operation):
    """Every attempt of one operation by name: the correct binding, then each substitution it refuses.

    Each is ``(name, reason, adverse)``; the correct binding refuses under nothing and offers no adverse input.
    """
    return {attempt[0]: attempt for attempt in ((CORRECT, CORRECT, {}), *ATTEMPTS[slot, operation])}


def _wire(slot, reason):
    """The transport an attempt is offered on: the declared one, or the alternate for the transport swap."""
    return SLOTS[slot]["transport" if IDENTITY_REFUSALS.get(reason, ("declared",))[0] == "declared"
                    else "alternate"]


def _measured(slot, operation, attempt):
    """What the accepted case offers on one attempt. The window measured for it is bound to exactly this.

    The correct binding offers no adverse input. Every substitution is offered on
    the wire its reason names [CITED: slot_host/adapters/rea/tests/test_q2_admission.py,
    test_every_manifest_operation_reaches_main_gate_and_refuses_substitutions].
    """
    name, reason, adverse = attempt
    return {"route": f"ext.{slot}.{operation}", "adapter_id": SLOTS[slot]["adapter_id"], "substitution": name,
            "wire": _wire(slot, reason), "carrier": CARRIERS[slot, operation], "adverse": adverse}

STALE_REASONS = ("exchange_generation_mismatch", "receipt_registry_mismatch", "receipt_stale")
GATE_STAGES = ["readback", "main", "launch"]
# The ten live gates admission.py reports for a parked operation [CITED: slot_host/adapters/rea/admission.py].
LIVE_GATES = (
    "owner-selected installation and pinned capable provider",
    "production v2 exchange generation",
    "ConformanceReceipt",
    "independent retained readback",
    "separate host qualification",
    "MAIN enrolment",
    "Tools T03/T05/T06 exact-operation retention",
    "LocalOpenPolicy / rea.live_activation/v2",
    "re.provenance-decision/v1 and executable custody",
    "Toro U15 exact-operation receipt (joint route)",
)
_LIVE_GATE_NAMES = frozenset(LIVE_GATES)

# run.py admits these discovery roots and these unittest modules, and lets a checked-in live stub skip
# only in discovery and only under its exact reason [CITED: slot_host/retention_fixture/run.py].
DISCOVERY_ROOTS = (".", "slot_host/compare", "slot_host/projections", "slot_host/runtime",
                   "slot_host/adapters/rea/tests")
_RUNTIME_DISCOVERY = "slot_host/runtime"
_RUNNER = "components/video-rea/slot_host/retention_fixture/run.py"
_WORKSPACE_ARGS = ["--workspace", "/home/OPERATOR/.local/state/rea-retention"]
_ADMITTED_MODULE = re.compile(r"(?:slot_host(?:\.\w+)*|tests\.retention_store)\.test_\w+", re.ASCII)
CODEFACTS = frozenset(f"factory.re_factory.codefacts.{name}" for name in ("test_q1_handoff", "test_lineage"))
LIVE_STUBS = {
    f"slot_host.{module}.{method}": f"owner-pending: {owner}"
    for module, cases in {
        "projections.tests.test_blocking_r4.MatrixR4": (
            ("test_generated_mcp_wiring_preserves_vp_rea_call", "MAIN"),
            ("test_real_control_round_trip_requires_pinned_dependency", "MAIN"),
        ),
        "runtime.tests.test_matrix_rows_a.MatrixRowsA": (
            ("test_external_fixture_observation_depends_on_tape_and_resolves_receipt", "T01"),
        ),
        "runtime.tests.test_matrix_rows_b.MatrixRowsBTest": (
            ("test_authorized_preview_does_not_create_execution_evidence", "MAIN"),
            ("test_concurrent_identical_requests_share_at_most_once_claim", "MAIN"),
            ("test_dry_run_change_conflicts_in_shared_request_store", "MAIN"),
            ("test_runtime_vision_requires_current_grant_and_witnessed_release", "T06"),
        ),
        "runtime.tests.test_owner_authority.OwnerPendingTests": (
            ("test_live_v2_exchange_and_unseeded_replay_mapping", "T06"),
            ("test_main_enrolled_live_call_via_shared_requeststore", "MAIN"),
            ("test_production_signed_policy_authorizes_live", "MAIN"),
            ("test_tools_bulk_retention_and_acl_readback", "T04"),
            ("test_tools_custody_readback_rejects_foreign_producer", "T03"),
            ("test_tools_durable_start_and_terminal_readback_enables_live", "T01"),
            ("test_tools_recovery_of_started_only_attempt", "T05"),
        ),
        "runtime.tests.test_owner_handoff.U12Handoff": (
            ("test_authenticated_producer_witness_owner_pending", "T03"),
            ("test_central_claim_cross_face_owner_pending", "MAIN"),
            ("test_live_attempt_recovery_owner_pending", "T05"),
            ("test_live_comparator_readback_owner_pending", "T04"),
            ("test_live_retention_readback_owner_pending", "T01"),
        ),
        "runtime.tests.test_replay_lineage.ReplayLineageTests": (
            ("test_owner_retained_parent_and_tape_reach_replay_child", "T04"),
            ("test_owner_unseeded_replay_receipt_resolves_with_approved_projection", "T06"),
        ),
        "runtime.tests.test_result_custody.ResultCustodyIntegrationTest": (
            ("test_owner_authenticated_producer_attributes_exact_result_bytes", "T03"),
            ("test_runtime_vision_requires_current_grant_and_witnessed_release", "T06"),
        ),
    }.items()
    for method, owner in cases
}

RECORD = "host.behaviour.record"
INSPECT = "host.slot.inspect"
REPLY_SCHEMA = "vp.control.reply/v1"
REPLY_OP = "rea.slot.project"
# Published identity of the parked fixture request: slot rea, installation local-2, operation record.
REQUEST_ID = "12345678-args-test"
REQUEST_DIGEST = "2a84028b24930a76052814791c2402d354c355621b4b6d21720006fb8288857f"
READBACK_SLOT = "rea"
# Digest of the normalized readback request the published record names: host.slot.inspect
# of slot rea at local-2 under request readback:<REQUEST_DIGEST>. The accepted readback
# case computes it from its fixture [CITED: slot_host/projections/tests/test_projected_refusal_readback.py].
INSPECT_DIGEST = "8a7d167bdc9df11c63ea18d31cbf6cbbe234cbeb2a52763251ceaa238ab5a3dd"
RETENTION_UNAVAILABLE = ("Local-open retention is unavailable. "
                         "Check the Tools Unix service and REA_RETENTION_SRC.")
DIAGNOSTIC_PREFIX = "rea.slot.project refusal: "
PREDICATE = "local_open_retention_ready"
RETRY = {"predicate": PREDICATE, "automatic_retry": False, "max_readbacks": 1, "readback_timeout_ms": 5000}
DEFAULT_INSTALLATION = "local-1"
TARGET_INSTALLATION = "local-2"
ORIGINS = ("local", "owner")
FACES = ("cli", "mcp", "json")
READBACK_FACES = ("cli", "mcp")
READBACK_ID = "readback:" + REQUEST_DIGEST
# CLI exits of the control codes met here [CITED: contracts/manifest/PROJECTIONS.md].
CLI_EXIT = {PARKED: 16, "OK": 0}
WINDOWS = len(ORIGINS) * len(FACES) + len(READBACK_FACES)

_TREE = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
# JSON comparison stops here: it keeps two deeply nested records of one envelope apart.
_MAX_DEPTH = 16
_ENVELOPE_KEYS = frozenset({"schema", "scope", "tree", "live", "runs"})
_LIVE_KEYS = frozenset({"installation_status", "live_status", "live_admission_receipt", "promotion"})
_RUN_KEYS = frozenset({"run_id", "tree", "command", "command_sha256", "rc", "report", "report_sha256",
                       "zero_start", "contracts"})
_WITNESS_KEYS = frozenset({"run_id", "tree", "command_sha256", "report_sha256", "process_starts", "events",
                           "effect_dispatches", "control"})
_BOUND = ("run_id", "tree", "command_sha256", "report_sha256")
_OBSERVATION_KEYS = frozenset((*_BOUND, "window"))
_SEALED_OBSERVATION_KEYS = _OBSERVATION_KEYS | {"nonce"}
_CAPTURE_KEYS = frozenset({"tree", "run_id", "argv", "rc", "report", "assigned_ids"})
_DISCOVERY_WITNESS_KEYS = frozenset({"trace", "dispatches"})
_REPORT_KEYS = frozenset({
    "status", "reason", "reasons", "discover", "modules", "assigned", "tests_run", "passed", "skipped",
    "skip_reasons", "errors", "failures", "expected_failures", "unexpected_successes", "assigned_ids",
    "started_ids", "missing_ids", "unexpected_ids",
})
_REPORT_COUNTS = ("assigned", "tests_run", "passed", "skipped", "errors", "failures", "expected_failures",
                  "unexpected_successes")
_OUTCOMES = ("passed", "skipped", "failures", "errors", "expected_failures", "unexpected_successes")
_REPORT_LISTS = ("modules", "reasons", "assigned_ids", "started_ids", "missing_ids", "unexpected_ids")
_SKIP_KEYS = frozenset({"id", "reason", "required"})
_SLOT_KEYS = frozenset({"transport", "framing", "adapter_id", "status", "operations"})
_OPERATION_KEYS = frozenset({"route", "binding", "parked", "window", "refusals", "observations", "starts"})
_PARKED_KEYS = frozenset({"reason", "installation_status", "live_status", "live_admission_receipt", "promotion",
                          "stages", "main_enrolment", "live_gates"})
_REFUSAL_KEYS = frozenset({"substitution", "reason", "wire", "transport_reached", "adverse",
                           "installation_status", "live_status", "live_admission_receipt", "promotion",
                           "status", "rc", "window"})
_WINDOW_KEYS = frozenset({"route", "adapter_id", "substitution", "wire", "carrier", "adverse", "events",
                          "effect_dispatches"})
# A window names its attempt by these, and is bound to what the attempt offered by these.
_WINDOW_IDENTITY = ("route", "substitution")
_WINDOW_BOUND = ("adapter_id", "wire", "carrier", "adverse")
_STARTS_KEYS = frozenset({"windows", "events", "effect_dispatches"})
_RECORD_KEYS = frozenset({"slot_id", "route", "request_id", "installations", "default_installation",
                          "target_installation", "reason", "origins", "readback", "starts"})
_REPLY_KEYS = frozenset({"schema", "request_id", "op", "ok", "code", "result", "effective_request_sha256",
                         "evidence", "not_verified"})
_DIAGNOSTIC_KEYS = frozenset({"code", "request_id", "route_id", "request_sha256", "reply_schema_sha256",
                              "exchange_generation", "failed_predicate", "next_action", "retry_condition"})
_ACTION_KEYS = frozenset({"route_id", "arguments"})
_READBACK_KEYS = frozenset({"route", "faces"})
_RESULT_KEYS = frozenset({"kind", "payload", "outside_capsule"})
_PAYLOAD_KEYS = frozenset({"slot", "installation_refs", "selected_installation_ref", "conformance_receipt_ref",
                           "unresolved_conformance_refs"})


class _Findings:
    def __init__(self):
        self.items = []

    def refuse(self, code, path):
        self.items.append({"code": code, "path": path})


def _object(pairs):
    """Build one object; a repeated key is ambiguous and refuses."""
    member = {}
    for key, value in pairs:
        if key in member:
            raise ValueError(f"duplicate key {key!r}")
        member[key] = value
    return member


def _number(name):
    raise ValueError(f"non-finite number {name}")


def _load(text):
    """Parse one strict JSON document, or return None for anything else."""
    if text is None:
        return None
    try:
        return json.loads(text, object_pairs_hook=_object, parse_constant=_number)
    except (ValueError, RecursionError):
        return None


def _decode(raw):
    if type(raw) is str:
        return raw
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _utf8(text):
    """UTF-8 bytes of a JSON string, or None when it holds a lone surrogate."""
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        return None


def _canonical(value):
    """Comparison form of parsed JSON: sorted keys, no whitespace, no ASCII escaping."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _hex(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def _text(value):
    return type(value) is str and value != ""


def _same(left, right, depth=0):
    """JSON equality: the types match at every level, so a bool is not the integer it equals.

    No value a contract carries nests deeper than three containers. Past
    ``_MAX_DEPTH`` two containers are not the same, so two records of one
    envelope cannot drive this comparison into recursion.
    """
    if type(left) is not type(right):
        return False
    if type(left) not in (dict, list):
        return left == right
    if depth >= _MAX_DEPTH:
        return False
    if type(left) is dict:
        return left.keys() == right.keys() and all(_same(left[key], right[key], depth + 1) for key in left)
    return len(left) == len(right) and all(_same(one, other, depth + 1) for one, other in zip(left, right))


def _shape(record, path, keys, findings, code):
    """Refuse unless record is an object with exactly these keys."""
    if type(record) is not dict or record.keys() != keys:
        findings.refuse(code, path)
        return False
    return True


def terminal_report(text):
    """Return the last terminal run.py line of a captured output, as captured.

    A terminal line is a JSON object with a string ``status``. run.py ends by
    printing its report or its refusal, so the last such line is the terminal
    record. Without one the output is not a run and the result is None.
    """
    if type(text) is not str:
        raise TypeError("captured output must be text")
    pieces = text.split("\n")
    for index in range(len(pieces) - 1, -1, -1):
        body = pieces[index]
        if not body.startswith("{"):
            continue
        record = _load(body)
        if type(record) is dict and type(record.get("status")) is str:
            return body if index == len(pieces) - 1 else body + "\n"
    return None


def verify(raw, *, runner_captures=None, observations=None, expected_tree=None,
           start_witnesses=None, discovery_witnesses=None, observation_seals=None):
    """Return the verdict of one envelope document given as bytes or text.

    ``runner_captures`` and ``observations`` are separate lists independently
    retained by the runner recorder and fixture observer, respectively.
    ``expected_tree`` optionally pins the tested tree from outside the envelope.
    When supplied, the pin must match before any contract can verify. A runtime
    discovery join requires the pin and the two independent witness maps.
    Joined exact-binding credit also requires the observer's separately retained
    seals for the matching observations. An unsealed record satisfies no joined
    claim; it is still checked for the run, its window and its uniqueness.
    """
    if type(raw) not in (bytes, str):
        raise TypeError("envelope must be bytes or text")
    if expected_tree is not None and not _hex(expected_tree, _TREE):
        raise ValueError("expected_tree must be a lowercase 40-hex tree")
    findings = _Findings()
    document = _load(_decode(raw))
    tree, verified = None, []
    if type(document) is not dict:
        findings.refuse("ENVELOPE_INVALID", "")
    elif {"unit", "oracles"} <= document.keys() or {"unit", "negatives"} <= document.keys():
        # UNIT_RESULT prose claims outcomes; it is not a run.
        findings.refuse("PROSE_ONLY", "")
    elif _shape(document, "", _ENVELOPE_KEYS, findings, "ENVELOPE_SHAPE"):
        tree, verified = _envelope(document, runner_captures, observations, expected_tree,
                                   start_witnesses, discovery_witnesses, observation_seals, findings)
    return {"status": "HOLD" if findings.items else "OK",
            "reasons": list(dict.fromkeys(item["code"] for item in findings.items)),
            "findings": findings.items, "tree": tree, "contracts": verified}


def _envelope(document, runner_captures, observations, expected_tree, start_witnesses,
              discovery_witnesses, observation_seals, findings):
    """Check the envelope head and every run; return its tree and verified contracts."""
    if document["schema"] != SCHEMA:
        findings.refuse("ENVELOPE_SCHEMA", "schema")
    if document["scope"] != SCOPE:
        findings.refuse("SCOPE", "scope")
    tree = document["tree"]
    tree_matches_pin = expected_tree is None or tree == expected_tree
    if not _hex(tree, _TREE):
        findings.refuse("TREE_INVALID", "tree")
        tree = None
    elif not tree_matches_pin:
        findings.refuse("TREE_MISMATCH", "tree")
    _live(document["live"], findings)
    header_sound = not findings.items
    listed = document["runs"]
    if type(listed) is not list or not listed:
        findings.refuse("RUN_ABSENT", "runs")
        listed = []
    runs, sound = [], []
    for index, run in enumerate(listed):
        own = _Findings()
        report, contracts = _run(run, index, tree, own)
        findings.items.extend(own.items)
        runs.append((contracts, report))
        sound.append(not own.items)
    runtime = [index for index, (_, report) in enumerate(runs)
               if report is not None and report["discover"] == _RUNTIME_DISCOVERY]
    joined = bool(runtime) or discovery_witnesses is not None or start_witnesses is not None
    carriers = {}
    for index, (contracts, report) in enumerate(runs):
        if joined and contracts and report is not None and report["discover"] is not None:
            findings.refuse("DISCOVERY_CONTRACT_CARRIER", f"runs[{index}].contracts")
            sound[index] = False
            continue
        for contract in contracts:
            at = f"runs[{index}].contracts.{contract}"
            if contract not in CONTRACTS:
                findings.refuse("CONTRACT_UNKNOWN", at)
            elif contract in carriers:
                findings.refuse("CONTRACT_AMBIGUOUS", at)
            else:
                carriers[contract] = index
    checked = {}
    for contract, pinned in CONTRACTS.items():
        if contract not in carriers:
            findings.refuse("CONTRACT_ABSENT", f"contracts.{contract}")
            continue
        index = carriers[contract]
        at = f"runs[{index}].contracts.{contract}"
        own = _Findings()
        _required(pinned["test"], runs[index][1], at, own)
        run = listed[index]
        windows = _CHECKS[contract](run["contracts"][contract], at, own)
        findings.items.extend(own.items)
        if own.items:
            sound[index] = False
        checked[contract] = (index, windows)
    captured = {}
    if tree is not None and tree_matches_pin and any(sound):
        captures = _index_captures(runner_captures, findings)
        seen = set()
        for index, run in enumerate(listed):
            if not sound[index]:
                continue
            own = _Findings()
            name = run["run_id"]
            if name in seen:
                own.refuse("RUN_ID_REPEATED", f"runs[{index}].run_id")
            seen.add(name)
            _runner_capture(captures.get(name), run, runs[index][1], index, own)
            findings.items.extend(own.items)
            if not own.items:
                captured[index] = captures[name]
    if joined and tree is not None and tree_matches_pin:
        if expected_tree is None:
            findings.refuse("DISCOVERY_TREE_PIN_ABSENT", "tree")
        witnessed = _discovery_join(listed, runtime, captured, start_witnesses, discovery_witnesses, findings)
        if not witnessed or expected_tree is None or not header_sound:
            return tree, []
    verified = []
    retained = _Findings()
    for contract, (index, windows) in checked.items():
        if index not in captured:
            continue
        if contract == EXACT_BINDING:
            seals = _observation_seals(observation_seals, retained) if joined else None
            _retained_windows(observations, listed[index], windows, retained, seals=seals)
            if retained.items:
                continue
        verified.append(contract)
    findings.items.extend(retained.items)
    return tree, verified


def _discovery_join(runs, runtime, captured, start_witnesses, discovery_witnesses, findings):
    """Bind discovery to its external trace and retain credit only for independently witnessed runs."""
    own = _Findings()
    if not runtime:
        own.refuse("RUNTIME_DISCOVERY_ABSENT", "runs")
    if discovery_witnesses is None:
        discovery_witnesses = {}
    elif type(discovery_witnesses) is not dict:
        own.refuse("DISCOVERY_WITNESS_SHAPE", "discovery_witnesses")
        discovery_witnesses = {}
    if discovery_witnesses.keys() - {runs[index]["run_id"] for index in runtime
                                     if type(runs[index]["run_id"]) is str}:
        own.refuse("DISCOVERY_WITNESS_FOREIGN", "discovery_witnesses")
    for index in runtime:
        capture = captured.get(index)
        if capture is None:
            own.refuse("DISCOVERY_RUN_UNBOUND", f"runs[{index}]")
        else:
            run = runs[index]
            _discovery_trace(discovery_witnesses.get(run["run_id"]), run, capture["argv"], index, own)

    if start_witnesses is None:
        start_witnesses = {}
    elif type(start_witnesses) is not dict:
        own.refuse("START_WITNESS_SHAPE", "start_witnesses")
        start_witnesses = {}
    for index in captured:
        run = runs[index]
        name = run["run_id"]
        _zero_start(start_witnesses.get(name), run, f"start_witnesses[{name!r}]", own)
    findings.items.extend(own.items)
    return not own.items


def _discovery_trace(witness, run, argv, index, findings):
    at = f"runs[{index}].runtime_trace"
    if witness is None:
        findings.refuse("DISCOVERY_WITNESS_ABSENT", at)
        return
    if not _shape(witness, at, _DISCOVERY_WITNESS_KEYS, findings, "DISCOVERY_WITNESS_SHAPE"):
        return
    try:
        verdict = verify_trace(witness["trace"], binding=run, expected=witness["dispatches"])
    except ValueError:
        findings.refuse("DISCOVERY_WITNESS_SHAPE", at)
        return
    for finding in verdict["findings"]:
        path = finding["path"]
        findings.refuse(finding["code"], f"{at}.{path}" if path else at)
    if verdict["status"] == "OK":
        dispatches = verdict["dispatches"]
        if not dispatches or dispatches[0][1] != tuple(_utf8(arg) for arg in argv):
            findings.refuse("RUNTIME_TRACE_DISPATCHES", f"{at}.dispatches")


def _index_captures(records, findings):
    captures = {}
    if records is None:
        return captures
    if type(records) is not list:
        findings.refuse("RUNNER_CAPTURE_SHAPE", "runner_captures")
        return captures
    for index, record in enumerate(records):
        at = f"runner_captures[{index}]"
        if not _shape(record, at, _CAPTURE_KEYS, findings, "RUNNER_CAPTURE_SHAPE"):
            continue
        if (not _text(record["run_id"]) or not _hex(record["tree"], _TREE)
                or type(record["rc"]) is not int or not _text(record["report"])
                or type(record["assigned_ids"]) is not list or not record["assigned_ids"]
                or not all(_text(case) for case in record["assigned_ids"])):
            findings.refuse("RUNNER_CAPTURE_SHAPE", at)
            continue
        name = record["run_id"]
        if name in captures:
            findings.refuse("RUNNER_CAPTURE_REPEATED", at)
            captures[name] = None
        else:
            captures[name] = record
    return captures


def _runner_selection(argv):
    """Decode the accepted offline runner command recorded from the repository root."""
    if (type(argv) is not list or not all(_text(arg) for arg in argv)
            or argv[:1] != ["python3"] or argv[1:2] not in (["-B"], ["-IB"])
            or argv[2:5] != [_RUNNER, *_WORKSPACE_ARGS]):
        return None
    selection = argv[5:]
    if selection[:1] == ["--discover"]:
        if len(selection) == 2 and selection[1] in DISCOVERY_ROOTS:
            return selection[1], []
    elif selection and all(name in CODEFACTS or _ADMITTED_MODULE.fullmatch(name) for name in selection):
        return None, selection
    return None


def _runner_capture(capture, run, report, index, findings):
    at = f"runs[{index}]"
    if capture is None:
        findings.refuse("RUNNER_CAPTURE_ABSENT", at)
        return
    if capture["tree"] != run["tree"] or capture["rc"] != run["rc"]:
        findings.refuse("RUNNER_CAPTURE_BINDING", at)
    selection = _runner_selection(capture["argv"])
    if selection is None or run["command"] != " ".join(capture["argv"]):
        findings.refuse("RUNNER_ARGV", f"{at}.command")
    elif selection != (report["discover"], report["modules"]):
        findings.refuse("COMMAND_REPORT_SELECTION", f"{at}.report")
    if capture["assigned_ids"] != report["assigned_ids"]:
        findings.refuse("RUNNER_ASSIGNMENTS", f"{at}.report.assigned_ids")
    if capture["report"] != run["report"]:
        findings.refuse("RUNNER_TERMINAL", f"{at}.report")


def _live(live, findings):
    """The live route stays parked: a declared live pass refuses and is never read as one."""
    if not _shape(live, "live", _LIVE_KEYS, findings, "LIVE_PATH_REFUSED"):
        return
    if (live["installation_status"] != NOT_INSTALLED or live["live_status"] != PARKED
            or live["live_admission_receipt"] != ABSENT or live["promotion"] is not False):
        findings.refuse("LIVE_PATH_REFUSED", "live")


def _run(run, index, tree, findings):
    """Check one external run; return its report and the contracts it carries."""
    at = f"runs[{index}]"
    if not _shape(run, at, _RUN_KEYS, findings, "RUN_SHAPE"):
        return None, {}
    if not _text(run["run_id"]) or not _text(run["command"]):
        findings.refuse("RUN_SHAPE", at)
    if type(run["rc"]) is not int:
        findings.refuse("RUN_SHAPE", f"{at}.rc")
    elif run["rc"]:
        findings.refuse("RUN_RC", f"{at}.rc")
    if type(run["tree"]) is not str:
        findings.refuse("RUN_SHAPE", f"{at}.tree")
    elif tree is not None and run["tree"] != tree:
        findings.refuse("TREE_MISMATCH", f"{at}.tree")
    command = _utf8(run["command"]) if type(run["command"]) is str else None
    if command is None or type(run["command_sha256"]) is not str:
        findings.refuse("RUN_SHAPE", at)
    elif sha256(command).hexdigest() != run["command_sha256"]:
        findings.refuse("COMMAND_DIGEST_MISMATCH", f"{at}.command_sha256")
    report = _report(run["report"], run["report_sha256"], at, findings)
    _zero_start(run["zero_start"], run, f"{at}.zero_start", findings)
    contracts = run["contracts"]
    if type(contracts) is not dict:
        findings.refuse("RUN_SHAPE", f"{at}.contracts")
        contracts = {}
    return report, contracts


def _report(line, digest, path, findings):
    """Check the terminal run.py line of one run; return its report when well formed."""
    at = f"{path}.report"
    data = _utf8(line) if type(line) is str else None
    report = _load(line) if data is not None else None
    if report is None:
        findings.refuse("REPORT_INVALID", at)
        return None
    if type(report) is not dict or report.keys() != _REPORT_KEYS:
        if type(report) is dict and report.get("status") == "HOLD":
            findings.refuse("REPORT_HOLD", at)
        else:
            findings.refuse("REPORT_SHAPE", at)
        return None
    if not _report_types(report):
        findings.refuse("REPORT_SHAPE", at)
        return None
    if line != json.dumps(report) + "\n":
        findings.refuse("REPORT_BYTES", at)
    if type(digest) is not str or sha256(data).hexdigest() != digest:
        findings.refuse("REPORT_DIGEST_MISMATCH", f"{path}.report_sha256")
    # run.py reports PASS only when at least one case passed; fewer is NO_TESTS_EXECUTED.
    if (report["status"] != "PASS" or report["unexpected_successes"]
            or not (report["passed"] or report["expected_failures"])):
        findings.refuse("RUN_STATUS", at)
    if report["reason"] != "OK" or report["reasons"]:
        findings.refuse("RUN_REASON", at)
    if report["assigned_ids"] != report["started_ids"]:
        findings.refuse("TEST_ID_MISMATCH", at)
    for name, code in (("missing_ids", "MISSING_IDS"), ("unexpected_ids", "UNEXPECTED_IDS")):
        if report[name]:
            findings.refuse(code, f"{at}.{name}")
    if (report["assigned"] != len(report["assigned_ids"]) or report["tests_run"] != len(report["started_ids"])
            or report["skipped"] != len(report["skip_reasons"])
            or sum(report[name] for name in _OUTCOMES) != report["tests_run"]):
        findings.refuse("RUN_COUNTS", at)
    for name, code in (("failures", "FAILURES"), ("errors", "ERRORS")):
        if report[name]:
            findings.refuse(code, f"{at}.{name}")
    skips = {}
    for index, skip in enumerate(report["skip_reasons"]):
        where = f"{at}.skip_reasons[{index}]"
        # Each row accounts for one started occurrence of its case.
        skips[skip["id"]] = skips.get(skip["id"], 0) + 1
        if skips[skip["id"]] > report["started_ids"].count(skip["id"]):
            findings.refuse("SKIP_ACCOUNT", where)
        required = _required_skip(skip["id"], skip["reason"], report["discover"])
        if required:
            # The accepted runner reports FAIL / REQUIRED_OWNER_PENDING for this run.
            findings.refuse("SKIPPED_REQUIRED_CASE", where)
        elif skip["required"]:
            # run.py prints required false for this skip; the row claims otherwise.
            findings.refuse("SKIP_REQUIRED_MISMATCH", where)
    return report


def _report_types(report):
    """run.py prints closed types under one selection: a bool, float or negative is not a count."""
    if not all(type(report[name]) is str for name in ("status", "reason")):
        return False
    if not all(type(report[name]) is list for name in (*_REPORT_LISTS, "skip_reasons")):
        return False
    if not all(type(item) is str for name in _REPORT_LISTS for item in report[name]):
        return False
    discover, modules = report["discover"], report["modules"]
    # run.py discovers from an admitted root or names admitted modules, never both.
    if not (discover is None or discover in DISCOVERY_ROOTS):
        return False
    if bool(modules) is (discover is not None):
        return False
    if not all(name in CODEFACTS or _ADMITTED_MODULE.fullmatch(name) for name in modules):
        return False
    # Every started case was selected: by a named module, or under the discovery root.
    scope = tuple(name + "." for name in modules) if discover is None else (
        None if discover == "." else (discover.replace("/", ".") + ".",))
    if scope and not all(case.startswith(scope) for case in report["started_ids"]):
        return False
    # Discovery starts cases of test_*.py modules: a test_ component precedes each case's class and method.
    if discover is not None and not all(any(part.startswith("test_") for part in case.split(".")[:-2])
                                         for case in report["started_ids"]):
        return False
    if not all(type(report[name]) is int and report[name] >= 0 for name in _REPORT_COUNTS):
        return False
    return all(type(skip) is dict and skip.keys() == _SKIP_KEYS and _text(skip["id"])
               and _text(skip["reason"]) and type(skip["required"]) is bool
               for skip in report["skip_reasons"])


def _required_skip(case, reason, discover):
    """run.py marks a skip required unless discovery finds the exact allowlisted case and reason."""
    return "owner-pending" in reason.lower() and (discover is None or LIVE_STUBS.get(case) != reason)


def _zero_start(witness, run, at, findings):
    """The start witness is bound to this run and records no start."""
    if witness is None:
        findings.refuse("START_WITNESS_ABSENT", at)
        return
    if not _shape(witness, at, _WITNESS_KEYS, findings, "START_WITNESS_SHAPE"):
        return
    if [witness[name] for name in _BOUND] != [run[name] for name in _BOUND]:
        findings.refuse("START_WITNESS_FOREIGN", at)
    if type(witness["process_starts"]) is not int or witness["process_starts"]:
        findings.refuse("PROCESS_STARTS", at)
    if type(witness["events"]) is not list or witness["events"]:
        findings.refuse("LAUNCH_EVENTS", at)
    if type(witness["effect_dispatches"]) is not int or witness["effect_dispatches"]:
        findings.refuse("EFFECT_DISPATCHES", at)
    if witness["control"] != WITNESS_CONTROL:
        findings.refuse("WITNESS_UNPROVEN", at)


def _required(test, report, at, findings):
    """The pinned case started and passed in the bound run; a skip never stands for it."""
    if report is None:
        return
    if test not in report["started_ids"]:
        findings.refuse("REQUIRED_CASE_MISSING", at)
        return
    if any(skip["id"] == test for skip in report["skip_reasons"]):
        findings.refuse("REQUIRED_CASE_SKIPPED", at)
    if report["expected_failures"] or report["unexpected_successes"]:
        findings.refuse("REQUIRED_CASE_NOT_PASSED", at)


def _parked(record, reason, at, findings):
    """The four parked fields under one reason."""
    if (record["reason"] != reason or record["installation_status"] != NOT_INSTALLED
            or record["live_status"] != PARKED or record["live_admission_receipt"] != ABSENT
            or record["promotion"] is not False):
        findings.refuse("PARKED_GATE", at)


def _starts(record, windows, at, findings):
    """The aggregate claims exactly the ``windows`` the reader derived.

    Each stands for a window with no start and no effect dispatch.
    """
    if not _shape(record, at, _STARTS_KEYS, findings, "CONTRACT_SHAPE"):
        return
    if (type(record["windows"]) is not int or record["windows"] != windows
            or type(record["events"]) is not list or record["events"]
            or type(record["effect_dispatches"]) is not int or record["effect_dispatches"]):
        findings.refuse("STARTS_NOT_ZERO", at)


def _exact_binding(evidence, at, findings):
    """Check the parked operations and return their claimed attempt windows."""
    if not _shape(evidence, at, frozenset({"slots"}), findings, "CONTRACT_SHAPE"):
        return
    slots = evidence["slots"]
    if type(slots) is not dict:
        findings.refuse("CONTRACT_SHAPE", f"{at}.slots")
        return
    windows = []
    for slot in SLOTS.keys() - slots.keys():
        findings.refuse("SLOT_MISSING", f"{at}.slots.{slot}")
    for slot, record in slots.items():
        here = f"{at}.slots.{slot}"
        if slot not in SLOTS:
            findings.refuse("SLOT_UNEXPECTED", here)
            continue
        if not _shape(record, here, _SLOT_KEYS, findings, "CONTRACT_SHAPE"):
            continue
        declared = SLOTS[slot]
        if record["transport"] != declared["transport"] or record["framing"] != declared["framing"]:
            findings.refuse("TRANSPORT_SWAP", here)
        if record["adapter_id"] != declared["adapter_id"]:
            findings.refuse("BINDING_MISMATCH", f"{here}.adapter_id")
        if record["status"] != NOT_INSTALLED:
            findings.refuse("SLOT_STATUS", f"{here}.status")
        operations = record["operations"]
        if type(operations) is not dict:
            findings.refuse("CONTRACT_SHAPE", f"{here}.operations")
            continue
        for operation in OPERATIONS:
            if operation not in operations:
                findings.refuse("OPERATION_MISSING", f"{here}.operations.{operation}")
        for operation, carried in operations.items():
            there = f"{here}.operations.{operation}"
            if operation not in OPERATIONS:
                findings.refuse("OPERATION_UNEXPECTED", there)
            else:
                windows.extend(_operation(carried, slot, operation, there, findings))
    return windows


def _operation(carried, slot, operation, at, findings):
    if not _shape(carried, at, _OPERATION_KEYS, findings, "CONTRACT_SHAPE"):
        return []
    route = f"ext.{slot}.{operation}"
    if carried["route"] != route or not _same(carried["binding"], BINDINGS[slot, operation]):
        findings.refuse("BINDING_MISMATCH", at)
    _gate(carried["parked"], slot, operation, f"{at}.parked", findings)
    # A window stands on what it is bound to, whatever its record says: it then seeks an observation.
    own = _Findings()
    _window(carried["window"], _measured(slot, operation, _attempts(slot, operation)[CORRECT]),
            f"{at}.window", own)
    findings.items.extend(own.items)
    windows = [] if own.items else [(f"{at}.window", carried["window"])]
    refusals = carried["refusals"]
    if type(refusals) is not list:
        findings.refuse("CONTRACT_SHAPE", f"{at}.refusals")
        refusals = []
    # A row is found by its substitution, not its reason: two substitutions refuse under one reason.
    expected = {attempt[0]: attempt for attempt in ATTEMPTS[slot, operation]}
    seen, standing = [], {}
    for index, refusal in enumerate(refusals):
        here = f"{at}.refusals[{index}]"
        name = refusal.get("substitution") if type(refusal) is dict else None
        # It is that substitution only under the reason the accepted case refuses it.
        if type(name) is not str or name not in expected or refusal.get("reason") != expected[name][1]:
            findings.refuse("REFUSAL_UNEXPECTED", here)
            continue
        seen.append(name)
        measured = _measured(slot, operation, expected[name])
        own, witnessed = _Findings(), _Findings()
        # A row of another shape is already refused; its window is not read.
        shaped = _refusal(refusal, expected[name], measured, here, own)
        if shaped:
            _window(refusal["window"], measured, f"{here}.window", witnessed)
        findings.items.extend(own.items + witnessed.items)
        if shaped and not witnessed.items:
            standing.setdefault(name, []).append((f"{here}.window", refusal["window"]))
    for name in expected:
        if name not in seen:
            findings.refuse("REFUSAL_MISSING", f"{at}.refusals")
        elif seen.count(name) != 1:
            findings.refuse("REFUSAL_UNEXPECTED", f"{at}.refusals")
    # A row that stands twice is no attempt's evidence.
    windows += [standing[name][0] for name in expected
                if seen.count(name) == 1 and len(standing.get(name, [])) == 1]
    # Check the aggregate against the consistent claims before binding them to retained records.
    stood = _copied_observations(carried["observations"], windows, slot, operation, at, findings)
    _starts(carried["starts"], stood, f"{at}.starts", findings)
    return windows


def _gate(parked, slot, operation, at, findings):
    """The correct binding reaches readback, MAIN and launch in order, and MAIN stays AUSENTE."""
    if not _shape(parked, at, _PARKED_KEYS, findings, "CONTRACT_SHAPE"):
        return
    _parked(parked, PRODUCTION_GATES_ABSENT, at, findings)
    if parked["stages"] != GATE_STAGES:
        findings.refuse("MAIN_GATE", f"{at}.stages")
    declared = SLOTS[slot]
    scope = {"slot_id": slot, "adapter_id": declared["adapter_id"], "operation_id": operation,
             "transport": declared["transport"]}
    enrolment = parked["main_enrolment"]
    if (type(enrolment) is not dict or enrolment.keys() != scope.keys() | {"status", "reason"}
            or not _same({name: enrolment[name] for name in scope}, scope)
            or enrolment["status"] != ABSENT or enrolment["reason"] != MAIN_DENY_REASON):
        findings.refuse("MAIN_EVIDENCE", f"{at}.main_enrolment")
    gates = parked["live_gates"]
    if type(gates) is not dict or gates.keys() != _LIVE_GATE_NAMES:
        # Omitting or renaming one gate, MAIN enrolment included, drops a live gate the receipt must carry.
        findings.refuse("LIVE_GATE_COVERAGE", f"{at}.live_gates")
    elif any(gate != ABSENT for gate in gates.values()):
        findings.refuse("LIVE_GATE", f"{at}.live_gates")


def _refusal(refusal, attempt, measured, at, findings):
    """One substitution refuses under its own reason and adverse input, and never reaches MAIN.

    Return whether the row has the shape of a refusal.
    """
    if not _shape(refusal, at, _REFUSAL_KEYS, findings, "CONTRACT_SHAPE"):
        return False
    name, reason, adverse = attempt
    # The row offers the input the accepted case offers for that substitution.
    if not _same(refusal["adverse"], adverse):
        findings.refuse("ADVERSE_MISMATCH", f"{at}.adverse")
    _parked(refusal, reason, at, findings)
    stale = ("STALE", 4) if reason in STALE_REASONS else (None, None)
    if refusal["status"] != stale[0] or refusal["rc"] != stale[1] or (
            refusal["rc"] is not None and type(refusal["rc"]) is not int):
        findings.refuse("PARKED_GATE", at)
    if refusal["wire"] != measured["wire"]:
        findings.refuse("TRANSPORT_SWAP", f"{at}.wire")
    if refusal["transport_reached"] is not IDENTITY_REFUSALS[reason][1]:
        findings.refuse("CARRIER_MISMATCH", f"{at}.transport_reached")
    return True


def _window(window, measured, at, findings):
    """A window is the one measured for the attempt ``measured`` describes, and it records no start.

    Return whether the window is well formed. It stands only when ``findings``
    stayed empty: what it is bound to is checked whatever else its record says.
    """
    if not _shape(window, at, _WINDOW_KEYS, findings, "WINDOW_SHAPE"):
        return False
    # It names that one attempt of that one operation; another's does not stand for it.
    if any(window[name] != measured[name] for name in _WINDOW_IDENTITY):
        findings.refuse("WINDOW_FOREIGN", at)
    # It is bound to what that attempt offered: the adapter, the wire, the carrier and the adverse input.
    if any(not _same(window[name], measured[name]) for name in _WINDOW_BOUND):
        findings.refuse("WINDOW_BINDING", at)
    _zero(window, at, findings)
    return True


def _zero(window, at, findings):
    """The window recorded no start and no effect dispatch."""
    if (type(window["events"]) is not list or window["events"]
            or type(window["effect_dispatches"]) is not int or window["effect_dispatches"]):
        findings.refuse("STARTS_NOT_ZERO", at)


def _copied_observations(observations, windows, slot, operation, at, findings):
    """Check the consistency of the envelope's claims and return their matching window count.

    ``windows`` holds the ``(path, window)`` of each attempt whose window is bound
    to it and recorded no start. A window is observed only when an observation is
    it. An observation that is no such attempt's window, or that stands twice, refuses.
    """
    if type(observations) is not list:
        findings.refuse("CONTRACT_SHAPE", f"{at}.observations")
        return 0
    attempts = _attempts(slot, operation)
    for index, observation in enumerate(observations):
        here = f"{at}.observations[{index}]"
        if not _shape(observation, here, _WINDOW_KEYS, findings, "WINDOW_SHAPE"):
            continue
        # An observation is bound as a window is: to the one attempt of this operation it names.
        name = observation["substitution"]
        if type(name) is not str or name not in attempts:
            findings.refuse("WINDOW_FOREIGN", here)
        else:
            _window(observation, _measured(slot, operation, attempts[name]), here, findings)
        if any(_same(observation, earlier) for earlier in observations[:index]):
            # One witness record stands twice.
            findings.refuse("WINDOW_REPLAYED", here)
    stood = 0
    for path, window in windows:
        if any(_same(observation, window) for observation in observations):
            stood += 1
        else:
            findings.refuse("WINDOW_UNOBSERVED", path)
    for index, observation in enumerate(observations):
        if not any(_same(observation, window) for _, window in windows):
            findings.refuse("WINDOW_UNUSED", f"{at}.observations[{index}]")
    return stood


def _observation_seals(seals, findings):
    if seals is None:
        return set()
    if type(seals) is not list or not all(_hex(seal, _SHA256) for seal in seals):
        findings.refuse("WINDOW_SHAPE", "observation_seals")
        return set()
    return set(seals)


def _matches_observation_seal(record, seals):
    if not _hex(record["nonce"], _SHA256):
        return False
    canonical = _utf8(_canonical(record))
    return canonical is not None and sha256(canonical).hexdigest() in seals


def _retained_windows(observations, run, windows, findings, *, seals=None):
    """Match each claim against one record from the independent fixture observer.

    Every supplied record is checked, sealed or not: it names this run and one
    of its claimed windows, and no window stands twice. Only a sealed record
    satisfies a claim. The seal decides what a bound record satisfies, not
    whether it is counted: one no seal answers repeats a window like a copy.
    """
    if observations is None:
        observations = []
    elif type(observations) is not list:
        findings.refuse("WINDOW_SHAPE", "observations")
        observations = []
    claims = {(window["route"], window["substitution"]): (path, window) for path, window in windows}
    keys = _OBSERVATION_KEYS if seals is None else _SEALED_OBSERVATION_KEYS
    consumed, copies = set(), []
    for index, record in enumerate(observations):
        here = f"observations[{index}]"
        # A record is sealed, or has the shape a receipt copy is assembled into from the envelope.
        if type(record) is not dict or record.keys() not in (_OBSERVATION_KEYS, keys):
            findings.refuse("WINDOW_SHAPE", here)
            continue
        if any(not _same(record[name], run[name]) for name in _BOUND):
            findings.refuse("WINDOW_FOREIGN", here)
            continue
        window = record["window"]
        if not _shape(window, f"{here}.window", _WINDOW_KEYS, findings, "WINDOW_SHAPE"):
            continue
        key = (window["route"], window["substitution"])
        if any(type(name) is not str for name in key) or key not in claims:
            findings.refuse("WINDOW_FOREIGN", f"{here}.window")
        elif not _same(window, claims[key][1]):
            findings.refuse("WINDOW_BINDING", f"{here}.window")
        elif seals is not None and (record.keys() == _OBSERVATION_KEYS
                                    or not _matches_observation_seal(record, seals)):
            # This shape can be assembled entirely from the envelope, or no seal answers its nonce:
            # it satisfies no claim. A record of either kind is still one record of its window, and
            # whether it repeats a record is settled once every sealed record has been read.
            if record.keys() != _OBSERVATION_KEYS:
                findings.refuse("WINDOW_BINDING", here)
            copies.append((here, key))
        elif key in consumed:
            findings.refuse("WINDOW_REPLAYED", here)
        else:
            consumed.add(key)
    named = set()
    for here, key in copies:
        # One window stands twice: a sealed record, or an earlier record that satisfies no claim, named it.
        if key in consumed or key in named:
            findings.refuse("WINDOW_REPLAYED", here)
        named.add(key)
    for key, (path, _) in claims.items():
        if key not in consumed:
            findings.refuse("WINDOW_UNOBSERVED", path)


def _refusal_readback(evidence, at, findings):
    """CLI, MCP and JSON preserve one parked record refusal, its cause and its inspect target."""
    if not _shape(evidence, at, _RECORD_KEYS, findings, "CONTRACT_SHAPE"):
        return
    # The parked request's normalized digest binds slot rea at local-2: no other slot's refusal is this case.
    if evidence["slot_id"] != READBACK_SLOT:
        findings.refuse("SLOT_MISMATCH", f"{at}.slot_id")
    if evidence["route"] != RECORD:
        findings.refuse("ROUTE_MISMATCH", f"{at}.route")
    if evidence["request_id"] != REQUEST_ID or evidence["reason"] != RETENTION_UNAVAILABLE:
        findings.refuse("REFUSAL_NOT_PARKED", at)
    installations = evidence["installations"]
    if (type(installations) is not list or not all(_text(item) for item in installations)
            or len(set(installations)) != len(installations)):
        findings.refuse("TARGET_MISMATCH", f"{at}.installations")
        installations = []
    if (evidence["default_installation"] != DEFAULT_INSTALLATION
            or evidence["target_installation"] != TARGET_INSTALLATION
            or DEFAULT_INSTALLATION not in installations or TARGET_INSTALLATION not in installations):
        findings.refuse("TARGET_MISMATCH", at)
    origins = evidence["origins"]
    if type(origins) is not dict:
        findings.refuse("CONTRACT_SHAPE", f"{at}.origins")
        origins = {}
    for origin in ORIGINS:
        if origin not in origins:
            findings.refuse("FACE_MISSING", f"{at}.origins.{origin}")
    for origin, carried in origins.items():
        here = f"{at}.origins.{origin}"
        if origin not in ORIGINS:
            findings.refuse("TRANSPORT_SWAP", here)
            continue
        if not _shape(carried, here, frozenset({"faces"}), findings, "CONTRACT_SHAPE"):
            continue
        _faces(carried["faces"], here, findings, FACES, _refusal_reply, origin)
    _readback(evidence, f"{at}.readback", findings)
    _starts(evidence["starts"], WINDOWS, f"{at}.starts", findings)


def _faces(faces, at, findings, declared, check, *arguments):
    """Check every declared face of one request; all their replies are one reply."""
    if type(faces) is not dict:
        findings.refuse("CONTRACT_SHAPE", f"{at}.faces")
        return
    for face in declared:
        if face not in faces:
            findings.refuse("FACE_MISSING", f"{at}.faces.{face}")
    answers = []
    for face, answer in faces.items():
        here = f"{at}.faces.{face}"
        if face not in declared:
            findings.refuse("TRANSPORT_SWAP", here)
            continue
        answer = _carried(answer, face, here, findings, check, *arguments)
        if answer is not None:
            answers.append((here, answer))
    for here, answer in answers[1:]:
        if answer != answers[0][1]:
            findings.refuse("REPLY_DIVERGES", here)


def _carried(answer, face, here, findings, check, *arguments):
    """Check one face's reply and its delivery; return the reply's comparison form."""
    if type(answer) is not dict or "reply" not in answer or not answer.keys() <= {"reply", "delivery"}:
        findings.refuse("CONTRACT_SHAPE", here)
        return None
    # Only CLI and MCP deliver; a delivery on JSON, or a CLI or MCP reply without one, is not its carrier.
    if ("delivery" in answer) is not (face != "json"):
        findings.refuse("TRANSPORT_SWAP" if face == "json" else "CONTRACT_SHAPE", here)
    reply = answer["reply"]
    if not _shape(reply, f"{here}.reply", _REPLY_KEYS, findings, "CONTRACT_SHAPE"):
        return None
    check(reply, *arguments, here, findings)
    if face != "json" and "delivery" in answer:
        _delivery(face, answer["delivery"], reply, here, findings)
    return _canonical(reply)


def _delivery(face, delivery, reply, here, findings):
    """A carrier delivers the reply its own way [CITED: contracts/manifest/PROJECTIONS.md]."""
    text = _canonical(reply)
    notes = reply["not_verified"]
    notes = notes if type(notes) is list and all(type(note) is str for note in notes) else None
    code = CLI_EXIT.get(reply["code"]) if type(reply["code"]) is str else None
    if face == "cli":
        # One JSON reply on stdout, each not_verified line on stderr, the code's exit.
        if type(delivery) is not dict or delivery.keys() != {"exit", "stdout", "stderr"}:
            findings.refuse("TRANSPORT_SWAP", f"{here}.delivery")
            return
        stderr = None if notes is None else "".join(f"{note}\n" for note in notes)
        if (type(delivery["exit"]) is not int or delivery["exit"] != code
                or delivery["stdout"] != text + "\n" or delivery["stderr"] != stderr):
            findings.refuse("DELIVERY_MISMATCH", f"{here}.delivery")
    else:
        # structuredContent and its text are the same reply; isError for a refusal.
        if type(delivery) is not dict or delivery.keys() != {"is_error", "text"}:
            findings.refuse("TRANSPORT_SWAP", f"{here}.delivery")
            return
        if delivery["is_error"] is not (reply["ok"] is not True) or delivery["text"] != text:
            findings.refuse("DELIVERY_MISMATCH", f"{here}.delivery")


def _refusal_reply(reply, origin, here, findings):
    """One face's parked host.behaviour.record refusal, its reason and its cause."""
    at = f"{here}.reply"
    if (reply["schema"] != REPLY_SCHEMA or reply["op"] != REPLY_OP or reply["request_id"] != REQUEST_ID
            or reply["ok"] is not False or reply["code"] != PARKED or reply["result"] != {}
            or reply["evidence"] != []):
        findings.refuse("REFUSAL_NOT_PARKED", at)
    # A refusal raised after normalization names the normalized request.
    if reply["effective_request_sha256"] != REQUEST_DIGEST:
        findings.refuse("EFFECTIVE_DIGEST", at)
    notes = reply["not_verified"]
    if type(notes) is not list or not notes or not all(type(note) is str for note in notes):
        findings.refuse("REASON_MISMATCH", f"{at}.not_verified")
        return
    if notes[0] != RETENTION_UNAVAILABLE:
        findings.refuse("REASON_MISMATCH", f"{at}.not_verified")
    if origin == "local":
        # The local probe publishes one readback record; the owner origin publishes none.
        if len(notes) != 2:
            findings.refuse("CAUSE_MISMATCH", f"{at}.not_verified")
        else:
            _diagnostic(notes[1], at, findings)
    elif len(notes) != 1:
        findings.refuse("REASON_MISMATCH", f"{at}.not_verified")


def _diagnostic(text, at, findings):
    """The published readback record: the failed predicate and the inspect target."""
    where = f"{at}.not_verified[1]"
    record = _load(text[len(DIAGNOSTIC_PREFIX):]) if (
        type(text) is str and text.startswith(DIAGNOSTIC_PREFIX)) else None
    if type(record) is not dict or record.keys() != _DIAGNOSTIC_KEYS:
        findings.refuse("CAUSE_MISMATCH", where)
        return
    if text != DIAGNOSTIC_PREFIX + _canonical(record):
        findings.refuse("CAUSE_MISMATCH", where)
    retry = record["retry_condition"]
    if ((record["code"], record["request_id"], record["route_id"], record["request_sha256"],
         record["exchange_generation"], record["failed_predicate"]) != (
            PARKED, REQUEST_ID, RECORD, REQUEST_DIGEST, None, PREDICATE)
            or not _same(retry, RETRY)
            or not _hex(record["reply_schema_sha256"], _SHA256)):
        findings.refuse("CAUSE_MISMATCH", where)
    action = record["next_action"]
    if type(action) is not dict or action.keys() != _ACTION_KEYS or action["route_id"] != INSPECT:
        findings.refuse("ROUTE_MISMATCH", where)
    elif not _same(action["arguments"], {"request_id": READBACK_ID, "slot_id": READBACK_SLOT,
                                         "installation_ref": TARGET_INSTALLATION}):
        findings.refuse("TARGET_MISMATCH", where)


def _readback(record, at, findings):
    """host.slot.inspect names the parked target on both passive faces."""
    readback = record["readback"]
    if not _shape(readback, at, _READBACK_KEYS, findings, "CONTRACT_SHAPE"):
        return
    if readback["route"] != INSPECT:
        findings.refuse("ROUTE_MISMATCH", f"{at}.route")
    _faces(readback["faces"], at, findings, READBACK_FACES, _inspect_reply, record)


def _inspect_reply(reply, record, here, findings):
    """host.slot.inspect names the parked target on both passive faces."""
    at = f"{here}.reply"
    if (reply["schema"] != REPLY_SCHEMA or reply["op"] != REPLY_OP or reply["ok"] is not True
            or reply["code"] != "OK" or reply["request_id"] != READBACK_ID or reply["evidence"] != []
            or reply["not_verified"] != []):
        findings.refuse("READBACK_MISMATCH", at)
    # Both faces answered one request: the published readback of the parked record refusal.
    # Its normalized digest is pinned; a well-formed digest shared by both faces is not enough.
    if reply["effective_request_sha256"] != INSPECT_DIGEST:
        findings.refuse("INSPECT_DIGEST", f"{at}.effective_request_sha256")
    result = reply["result"]
    if (type(result) is not dict or result.keys() != _RESULT_KEYS or result["kind"] != "host_result"
            or result["outside_capsule"] is not True):
        findings.refuse("READBACK_MISMATCH", f"{at}.result")
        return
    payload = result["payload"]
    if type(payload) is not dict or payload.keys() != _PAYLOAD_KEYS:
        findings.refuse("READBACK_MISMATCH", f"{at}.result.payload")
        return
    if payload["selected_installation_ref"] != TARGET_INSTALLATION:
        findings.refuse("TARGET_MISMATCH", f"{at}.result.payload.selected_installation_ref")
    if not _same(payload["installation_refs"], record["installations"]):
        findings.refuse("READBACK_MISMATCH", f"{at}.result.payload.installation_refs")
    inspected = payload["slot"]
    if type(inspected) is not dict:
        findings.refuse("READBACK_MISMATCH", f"{at}.result.payload.slot")
        return
    if not _hex(inspected.get("manifest_digest"), _SHA256):
        findings.refuse("READBACK_MISMATCH", f"{at}.result.payload.slot")
    # The inspected slot is the parked request's own, whatever the receipt or the diagnostic say.
    if inspected.get("slot_id") != READBACK_SLOT:
        findings.refuse("SLOT_MISMATCH", f"{at}.result.payload.slot.slot_id")


_CHECKS = {EXACT_BINDING: _exact_binding, REFUSAL_READBACK: _refusal_readback}
