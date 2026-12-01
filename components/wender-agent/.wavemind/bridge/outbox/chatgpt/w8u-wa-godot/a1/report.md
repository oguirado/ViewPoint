# w8u-wa-godot / a1 — PREPARED

## Source evidence

Repository: `oguirado/wender-agent`. Requested ref: `bridge/integration`.
Observed commit: `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`.
The GitHub connector exposed explicit-ref file reads, branch creation from a
commit, explicit-branch per-file create/update, and pull-request creation before
any repository mutation. The task card and metadata were read first, followed
by all five bound files, each with `ref=bridge/integration`.
The branch ref was resolved before reading sources and rechecked before the
final gate; it remained at the same commit.

Task metadata records `ccd0204954ff3b2d5b83a3f40389a687bec22bad`, which differs
from the live ref. The attachment requires the current ref; that instruction
takes precedence. No source was read from the default branch.

PROMPT-ID w8u-wa-godot a1 6cb6ba0458ec9b01

| Bound file at observed commit | Connector blob SHA |
| --- | --- |
| [wender/perceive/godot.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/godot.py) | `d1ccbf9633728b5769e2d19877298865cb83f017` |
| [wender/perceive/godot_window_target.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/godot_window_target.py) | `042fa9276988d775816253e4962c4374b6643efa` |
| [wender/perceive/godot_adapter.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/godot_adapter.py) | `fbbd88a1a2f38fd093597067e54202945f3bbd33` |
| [wender/state/schema.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/state/schema.py) | `a947da50c9f83a72b6a3b669ff0dae79e7ba4de6` |
| [tests/test_jq2a_m8_c1_godot_target_implementation.py](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/tests/test_jq2a_m8_c1_godot_target_implementation.py) | `099227f709685bd939c48ef5ee01a4db19fd8725` |

Additional explicit-ref reads supplied the real merged
`wender/perceive/session_registry.py`, `wender/act/godot_executor.py`,
`tests/test_godot_t2_adapter.py`, package initializers, and
`wender/state/wender.state.v1.schema.json`. These were read-only.
The VM tests used the connector-retrieved source snapshot at the observed commit
with only the owned implementation/test overlay. The real registry and NumPy
frame APIs were present; no missing-import substitute counted as a rejection.

Source citations: [literal grammar, godot.py:184](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/godot.py#L184);
[literal hashing, godot.py:209](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/godot.py#L209);
[base/sidecar validator, godot.py:402](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/godot.py#L402);
[outcome contract, godot.py:774](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/godot.py#L774);
[canonical STATE bytes, schema.py:248](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/state/schema.py#L248);
[STATE validator, schema.py:300](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/state/schema.py#L300);
[canonical observation, session_registry.py:152](https://github.com/oguirado/wender-agent/blob/0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea/wender/perceive/session_registry.py#L152).

## Evidence answers

- E0 (request_index 0): `c95d00ba885f61c4d2b2b03b5060a8f69d26b513262bda403a9c1f4b6743e858`.
  This is SHA-256 of the exact UTF-8 bytes returned for
  `wender/perceive/godot.py` at the requested ref. Its Git blob identity also
  matches the observed commit tree.
- E1 (request_index 1), exact line 79 without its terminator:

```text
class GodotError(ValueError):
```

Both values were computed independently during review.

## Changes

Only the seven authorized files are included for branch `bridge/w8u-wa-godot/a1`.

| File | Change and reason |
| --- | --- |
| `wender/perceive/w8u_godot.py` | Adds an injected, revision-pinned Godot consumer. Authenticated pair, outcome and presentation capabilities supply evidence; payload flags confer no authority. Checks exact STATE/frame/outcome schemas, literal path identity, live binding/generation/epoch, common-subset and same-grab byte equality, canonical basis and requested/applied ticks. Unticked frames keep null witnesses; tick-bound frames require a committed presentation and accepted authenticated T2 outcome. Publication is monotonic and serialized, and lost acknowledgement or cancellation quarantines the adapter. |
| `wender/perceive/godot_window_target.py` | Removes the real dotted-only restriction. Validates shared grammar, exact slash screen root, and literal node ID. Adds a metadata-only observation type because the merged registry requires a real frame for its canonical Observation. Requires actual empty validation error lists. Existing dispatch/legacy frame-evidence behavior is retained. |
| `tests/test_w8u_wa_godot_unit.py` | Adds 34 offline tests and grouped refusal vectors. Uses independent canonical JSON/hash oracles, opaque authenticated positive/rejected vectors, runtime RAM pixels, exact code/rc/event assertions, disk/process/network sink spies, and publication lifecycle controls. |
| `tests/test_jq2a_m8_c1_godot_target_implementation.py` | Replaces slash rejection with independent dotted/slash goldens; preserves wrong-root, malformed-segment and identity refusals and adds strict validator result checks. Fixes the wrong-kind fixture generation from 0 to valid 2 so the intended target-kind refusal is exercised. Eleven tests run. |
| `docs/spec/w8u_wa_godot.md` | Freezes the local Python capability interface before delegation; documents errors, digest inputs, joins, source line citations, gate evidence, and unavailable production wire contracts. |
| `.wavemind/bridge/outbox/chatgpt/w8u-wa-godot/a1/report.md` | This evidence, changes, observed test history and limitations. |
| `.wavemind/bridge/outbox/chatgpt/w8u-wa-godot/a1/result.json` | Exact bridge-result-v1 envelope, original identifiers and nonce, evidence answers, all seven artifacts with null SHA fields. Written last, one line, no trailing newline. |

Independent literal goldens:

| Literal path | Node ID |
| --- | --- |
| `portfolio/table_companies` | `a388e17dafda554b` |
| `portfolio.table_companies` | `8b0ac696871ad4b1` |

New logic uses stdlib; NumPy is used only at the existing FrameRef RGB boundary.
No frame source, process, application, network or host browser is launched by
the implementation or its new gate tests. Frame bytes are generated and held
only in RAM. The disk/process/socket spies assert zero calls.

## Test output observed

All durations below are VM observations. Fixture dimensions, revision labels,
ticks, capacities and numeric choices are TARGET; they are not host measurements.

### Baseline failure retained

Before changes, the existing regression command was:

```sh
python3 -m unittest tests.test_jq2a_m8_c1_godot_target_implementation
```

Observed result:

```text
EEEEEE.E
Ran 8 tests in 0.022s
FAILED (errors=7)
AttributeError: 'NoneType' object has no attribute 'handle'
```

The seven errors occurred when the canonical merged registry Observation tried
to dereference a missing frame. The owned metadata-only envelope resolves that
compatibility defect without weakening the real registry FrameRef/Observation.

### Intermediate failures and review findings retained

The first delegated combined run executed 39 tests and had four assertion
failures: the initial test oracle expected E_STALE_FRAME for run, lease, session
and stream mismatches, while the frozen interface specifies E_LOCK.
Only those test expectations were corrected; the production mapping was not
changed. A subsequent root invocation passed 39 tests in 0.123s.

Independent review then reproduced two concrete implementation defects:

```text
STALE_UNTICKED_ACCEPTED 11 published 2
BAD_MEMORYVIEW TypeError None published 0
```

The first allowed an older STATE through an unticked newer frame after a known
committed tick. The second leaked a deepcopy TypeError from malformed typed
verifier output. Both were fixed, with dedicated regressions. Independent
post-fix probes observed:

```text
UNTICKED_ROLLBACK_REFUSAL E_STALE_FRAME 5 published 1
MEMORYVIEW_REFUSAL E_SCHEMA 2 published 0
```

Publication cancellation and reentrant publication were also reviewed and
covered: cancellation quarantines before propagating; reentrant calls refuse
with E_LOCK before a second verifier/publication event.

### Final exact gate

Executed from the VM repository root against the current integration snapshot
and owned changes:

```sh
python3 -m unittest tests.test_w8u_wa_godot_unit tests.test_jq2a_m8_c1_godot_target_implementation
```

```text
.............................................
----------------------------------------------------------------------
Ran 45 tests in 0.132s

OK
```

A checked unittest invocation of the same modules rejects empty execution,
failures, errors, skips, expected failures and unexpected successes:

```text
.............................................
----------------------------------------------------------------------
Ran 45 tests in 0.134s

OK
CHECKED_RESULT {"errors": 0, "expected_failures": 0, "failures": 0, "skipped": 0, "tests": 45, "unexpected_successes": 0}
```

Positive cases and must-FAIL controls run in each of those same combined
invocations. A crash or import failure does not count as a refusal.

## Limitations

Status is **PREPARED**. This PR is collection, not acceptance. The orchestrator
must run every mandatory case against its merged production owner at the
accepted revision before any ACCEPT decision.

The local Python dataclasses and capability method signatures are explicitly
frozen consumer interfaces. They are not invented OpenSuperficies wire schemas.
The production w8u-os-contract revision, binding/result wire schemas, all
control magic/kind/body values, complete END numeric errors and unspecified
digest domains are not present in this snapshot. Tests use an explicitly
TARGET-only revision and opaque test subset. They prove the Godot boundary's
accept/refuse behavior, not a real OS reader, XWD decoder or transport.

The canonical pair verifier must authenticate both readers against the same
session, stream, grab and common XWD subset. Binding digest derivation remains
with that pinned owner. The Godot module cannot manufacture this trust from a
hash or an authenticated-looking payload field.

The existing Godot target's older frame_evidence hook remains compatible. Its
legacy tests are not evidence for the stronger W8U engine-revision claim.
New consumers must use the new authenticated-presentation path. The unowned
`godot_adapter.py:4` docstring still describes the old dotted-only target
restriction and was left read-only.

Only the explicitly owned old test module was edited; other existing tests,
packaging, inboxes, protocol/state files and other workers' outboxes were not
modified. The task branch is intended for exactly one PR into
`bridge/integration`; no merge or protection change is part of this task.

## ABSENT

The following were not established and must not be inferred from the passing
Godot gate:

- Production w8u-os-contract commit/pin and independently accepted/rejected
  production XWD/wire vectors; complete binding/result wire schemas, control
  encodings, END numeric error map and the genesis digest domain.
- The OS reader's capacity-one, exhaustion, duplicate ACK and inflation
  cases; cumulative-credit enforcement and E_CREDIT at that production owner.
- Real STOP, END, EOF, joined reader exit, purge/swap/disk counters and any
  host/X server/application execution.
- The shared w8u.action/v1 input actuator, pointer/key/text/wait schema and
  deadline/focus/budget enforcement, authenticated authority and action replay
  ledger. The injected closed T2 command schema is tested here; it does not
  implement that separate action protocol.
- Production receipt and transition serializers, transition/genesis chain
  verification, and cross-owner acceptance gates.
- End-to-end production Holdings outcome/presentation authentication and
  simulation-state evidence beyond the injected, fully correlated fake vectors.

No missing production witness is filled with a fabricated value, and no
ACCEPT claim is made.

