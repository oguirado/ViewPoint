# M7 C1: offline multiwindow replay scorecard

## Scope and prerequisites

`wender.learn.multiwin_scorecard` composes explicitly injected registry, stream,
perception, scheduler, actor and terminal interfaces. It constructs no native
transport, real clock, process, frame file or cross-repository import. This is
an offline integration harness; its fixture results do not certify production
prerequisites, native capture, host speed, G-T4 or G-T5.

The required vector contains all forty `G-M1-1` through `G-M8-5` gates. Before
resetting any adapter, every declared target must provide a nonempty evidence
record with `status="PASS"` and `expected_failure=False` for all thirty-five
non-M7 gates. Missing interfaces, absent evidence, failed gates and
`expectedFailure` evidence block dispatch with `AUSENTE`. The five M7 gates are
computed from the executed evidence. Injected prerequisite records retain the
`injected_offline` scope; they are inputs supplied by the caller, not tests of
the dependency implementations performed by this module.

At the pinned source commit, `wender.perceive.session_registry` was absent.
The module therefore contains the permitted identical frozen fallback records.
It imports the canonical provider whenever available and catches only
`ModuleNotFoundError` naming that provider, allowing internal import failures to
propagate. Cross-repository values are checked structurally rather than by
class identity.

## Public API and adapter boundary

The public functions are:

```python
run_trial(scenario, *, seed, clock, adapters) -> TrialReport
score_windows(rows) -> Scorecard
canonical_bytes(report) -> bytes
```

`Scenario`, `WindowEvidence`, `TrialReport` and `Scorecard` are frozen dataclasses
with exactly the task-specified field order. `FakeClock(now_ns=0)` returns
integer nanoseconds and refuses negative or non-integer increments. A canonical
adapter key is `(kind, canonical_id, generation)`; kind and generation are never
discarded. Navigation and geometry use the separate epoch.

`Scenario.targets` contains handles. A frame event supplies its handle, scene,
epoch, local frame sequence, a NumPy RGB `uint8` array, a boolean truth mask,
and optionally an `ActionRequest`, simulated `at_ns` offset and expected drop.
`expected_outcomes` maps every declared action ID to its explicit terminal.
The module docstring specifies all adapter signatures and telemetry fields.
Malformed identities, integer fields, frame shapes, sequence order and action
expectations are rejected before admission.

Adapters expose `reset`, `registry.resolve`, `stream.deliver`,
`perception.observe`, `perception.reduce`, `scheduler.admit`, `actor.execute`
and `terminal`. They must explicitly opt into offline operation. An actor's
local `ADMITTED` receipt is distinct from the terminal callback's authoritative
receipt. `UNKNOWN`, `ADMITTED`, `PENDING`, `QUEUED` and `PROPOSED` cannot establish
completion, even when a scenario erroneously expects one of those values.

The resource key represents the actuation destination. A capsule and its child
screen must declare the same resource key for the same destination. The caller
must supply that alias mapping; the harness cannot infer an operating-system
destination from unrelated opaque IDs. Focus domains and candidate-inclusive
resource occupancy are independently audited.

## Evidence, replay and scoring

Each target receives an independently derived seed and reset. The runner
executes the interleaved trace, isolated lane histories and a second full replay.
State, claims, DPR, integer confusion and operation counts are compared against
the isolated histories. Incarnations of one lane retain their recovery events;
each incarnation still owns its own reset and seed. The two complete replay
digests must match exactly. There is no constant "deterministic" success flag.
The runner records `2 + number_of_canonical_lanes` executions and retains faults
from the main, isolated and repeated runs. Isolated lanes retain recorded
external resource/focus quarantine stalls; those conditions are explicit in
the manifest and produce no fabricated frame or operation support.

Frame admission creates an immutable byte-backed contiguous RGB array. Stream,
observation, change and receipt identities are validated before they are used.
The engine computes integer TP/FP/FN/TN from real predicted and truth masks.
Different windows may use the same scene name: pooling sums their four integer
counts explicitly, preserving `(handle, scene, epoch, frame_seq)` identities.
The bound sources contain no sealed scene aggregation API to reuse, so this
module does not invent or import one.

`WindowEvidence.ops["counts"]` retains operation counters. Reserved
`ops["_trial"]` carries a shared manifest of declared handles, row identities,
required actions, explicit expected terminals, prerequisite records, replay
digests, recovery events and simulated duration. The common SHA-256 seal covers
that manifest and every semantic evidence row. This permits `score_windows(rows)`
to detect an omitted target or action without accepting an additional scenario
argument. Empty, mixed or invalid seals, duplicate identities and foreign rows
fail. The seal is an integrity check, not a cryptographic attestation of a
trusted producer.

The nine independent metrics retain integer numerators and denominators:
cross-window bleed, safety violations, frame exactness, frame drops, operation
totals, eligibility stalls, starvation, terminal completeness and pooled
confusion. Missing support produces null and a failed mandatory metric. Per-target
support cannot be replaced by another target's successful delivery. Fault
expectations and nominal completion are reported separately; absent or unknown
terminals cannot improve either denominator. Queue maxima, stall reasons, misses,
quarantines, recovery generations and drops remain visible when another metric
fails. The complete gate vector is also available under
`metrics["terminal_completeness"]["gates"]`.

Scheduler telemetry is checked before transport admission, including geometry,
freshness, focus, fence and guard conditions, resource occupancy, reservations
and global/per-target caps. With unit fairness cost, quantum one and urgent cap
one, the bound is `2 * N` dispatch opportunities for continuously eligible
targets. Ineligible stalls retain their reasons rather than consuming that
bound. These are simulated opportunities, never hardware latency guarantees.
Uncertain completion quarantines the affected resource; recovery requires an
acknowledged newer incarnation of the same lane and cannot clear another
incarnation's fence.

Overall `passed` is the conjunction of every mandatory metric, every required
gate, valid coverage and seal, and absence of violations. G-M7-3 covers every
declared target and kind; the report also lists missing supported kinds. The
heterogeneous acceptance fixture declares all five kinds. A small diagnostic
scenario need not pretend to exercise undeclared target kinds.

Canonical bytes contain deterministic evidence and simulated time, excluding
diagnostic wall time and host fields. Semantic state and action payloads retain
their own keys, including a legitimate `timestamp` field. Simulated throughput
is successful actions divided by simulated nanoseconds; a missing duration is
null. Measured host speed remains `AUSENTE`.

## Source coordinates

These coordinates refer to `bridge/integration`, verified against commit
`21dbf0dd56f5c1c8d544cda7c99624cf8e4c0f3b`:

- `wender/learn/replay.py:83-112,116-227`: rejects vacuous expectations, copies
  mutable observations, independently resets replays and compares evidence.
- `wender/act/actor.py:34-92`: nonblocking ownership and refusal; its generic
  `execute` stub cannot establish successful integration.
- `wender/perceive/cdp_pipe.py:309-369,385-415`: session-bound replies/events
  and navigation isolation; its real transport is not started here.
- `wender/perceive/godot.py:774-800,884-919,980-1022`: strict authoritative
  outcome validation and RAM-compatible injected codecs and sinks.
- `wender/act/godot_executor.py:561-621,781-800`: local admission is distinct
  from authoritative engine completion.
- `wender/state/schema.py:24-40`: canonical compact JSON and refusal of floats.
- `tests/test_godot_t2_adapter.py:32-55,390-435`: explicit offline batch codec,
  partial batch retention and whole-batch validation.
- `tests/test_fx2_f9_j4_godot_scorecard_e2e_simulation.py:118-254`: independent
  fake engine and expected simulation; the retained expected-failure tests do
  not establish readiness.
- `tests/test_jq1_a9_five_replicas_e2e_harness.py:311-377`: fake CDP, vision,
  ChromeDriver and deterministic replay composition.
- `docs/spec/jq1_a9_offline_replicas_blueprint.md:71-89,652-668`: explicit
  treatment of absent prerequisites and hypothetical interfaces.

## Verification and blocked limits

The ordinary implementation suite calls the production public API with RAM
frames, fake components, clocks and transports. It exercises healthy controls
and discriminating mutations for replay, target isolation, heterogeneous
coverage, seals, fault completion, support, safety and fairness. Forbidden I/O
raises in fixtures. Run:

```text
python3 -m unittest tests.test_jq2a_m7_c1_replay_scorecard_implementation
```

The report records the actual command outputs and the existing regression
results separately. Missing production prerequisite integration and the old
reserved expected-failure pins remain explicitly documented. The pull request
is collection evidence; acceptance remains the conductor's decision.
