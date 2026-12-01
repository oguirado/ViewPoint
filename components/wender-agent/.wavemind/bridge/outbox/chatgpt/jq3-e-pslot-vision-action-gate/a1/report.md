# JQ3-E vision action gate / attempt a1

## Source evidence

PROMPT-ID jq3-e-pslot-vision-action-gate a1 ebf509f7502ca496

Repository: `oguirado/wender-agent`. Requested ref: `bridge/integration`.
The GitHub connector resolved that ref to
`0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`; the branch
`bridge/jq3-e-pslot-vision-action-gate/a1` was created from this exact commit.
Read, branch-create, explicit-branch file-create/update, and PR-create
capabilities were verified in this session before any GitHub write.

The task card and metadata were read first, each with explicit
`ref="bridge/integration"`:

- `.wavemind/bridge/inbox/chatgpt/jq3-e-pslot-vision-action-gate/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/jq3-e-pslot-vision-action-gate/a1/task.json`

The task metadata names historical source commit
`1428d4a0930d7238e4bdd9df2f6d15349c3f75d0`. The attachment requires the current
ref, so the actually resolved commit above was used and retained in
`result.json`. No repository instruction was used to broaden the attachment's
scope.

The three bound files were read as exact base64 bytes through
`github_fetch_file`, explicitly at `bridge/integration`:

| Bound path | Observed Git blob SHA |
| --- | --- |
| `wender/act/cdp_executor.py` | `f24fc01d93dd1585f11ff3be8a234897296ae1c5` |
| `wender/act/focus_policy.py` | `c8b375e33f9c660c0fb3c616359c3646fb2d1c03` |
| `wender/perceive/session_registry.py` | `142c03c4f5d14b90d119489a43673ff8a086f93f` |

The actual runtime dependency closure was also read at that explicit ref:
`wender/perceive/ax.py`, `wender/state/schema.py`,
`wender/act/coordinates.py`, `wender/act/target_lock_registry.py`,
`wender/__init__.py`, `wender/act/__init__.py`,
`wender/perceive/__init__.py`, `wender/state/__init__.py`, and
`tests/__init__.py`.

All twelve source/package files were re-read from the current ref immediately
before the final VM gate and matched the exact original connector bytes and
blob SHAs. The ref was resolved again alongside that gate and remained
`0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`. The VM uses those exact source files
plus the owned implementation/tests; no full repository checkout, production
browser, or host execution is claimed.

The owned design note records source coordinates, including executor
`:371-383,571-607,610-640,648-679,694-794`, focus policy
`:111-129,147-163,209-238`, observation/frame contracts
`session_registry.py:86-169`, actual registry methods `:366-509`, and the
actual lock registry methods `target_lock_registry.py:89-225`.

## Evidence answers

### E0 (request_index 0)

SHA-256 of the exact bytes of `wender/act/cdp_executor.py` read at
`bridge/integration`:

```text
eab2fa1ab7789e0b09f886d9de6d30c8870afc18ca75ad1601a2793f3a7bdcdc
```

Computed with Python `hashlib.sha256` on decoded connector base64 bytes. A
separate Git-blob hash computation matched the connector's blob SHA
`f24fc01d93dd1585f11ff3be8a234897296ae1c5`.

### E1 (request_index 1)

Verbatim line 1, without its line terminator:

```text
# @module {"id":"wa.act.cdp_executor","layer":2,"owner":"ACT","deps":["wa.perceive.ax","wa.perceive.cdp_pipe","wa.state.schema"],"book":"HB-WA-s2-act"}
```

## Changes

Only the five authorized paths are artifacts:

| Path | Change and purpose |
| --- | --- |
| `wender/act/pslot_action_gate.py` | Contract v1, frozen selection/receipt records, stable refusal enum, explicit structural collaborators, and one-shot composition through the real authorized CDP executor. |
| `tests/test_jq3_e_pslot_action_gate.py` | 68 focused tests with lazy production imports, real-module authorized controls, single-condition refusals, deterministic interleavings, and 24 seeded control/negative pairs. |
| `docs/spec/jq3_e_pslot_action_gate.md` | Public signatures, closed payload, geometry, refusal semantics, verified source coordinates, VM evidence, provider-role configuration, and production prerequisites marked AUSENTE. |
| `.wavemind/bridge/outbox/chatgpt/jq3-e-pslot-vision-action-gate/a1/report.md` | This source/evidence/change/test/limitation report, including observed failures. |
| `.wavemind/bridge/outbox/chatgpt/jq3-e-pslot-vision-action-gate/a1/result.json` | One-line collection manifest with exact identifiers, prompt nonce, evidence answers, five artifacts, null sha256 fields, and no trailing newline. Written last. |

The gate accepts only the existing coordinate `click`, `hover`, and
`lpath_click` payload subset. It owns no flow switch and does not import a
planned PSLOT producer. It requires a verified backend binding rather than
inventing an ID for visual-only detector output.

Admission binds the live target/generation, session and original transport,
epoch, current frame sequence, recomputed RGB digest, authenticated state, and
unique node/backend/fingerprint. Existing authority remains outside the action
dictionary. The request and observation metadata used for dispatch are copied.
Only exact full-viewport CSS/DPR geometry with zero scroll and an in-bounds box
is supported in v1.

The real executor performs its own target and focus checks and consumes the
one-use grant. Before each forwarded event, the gate rechecks current
observation and actor ownership. The writer fence remains held through the
outer decision. The gate never retries.

An expectation must be explicit and false before dispatch. Success requires a
newer authenticated post-action observation with the same target, epoch and
geometry, changed RGB, and unique actual node evidence satisfying the expected
effect. Acknowledgement, a preexisting expectation, same pixels, or unrelated
changes cannot establish success. Unverified attempted actions quarantine the
writer. Receipts contain identifiers, sequences and digests, never frames,
state payloads, action text, provider output or lease nonce.

The three implementation files were already committed separately and read back
from the explicit writer branch, matching the local tested/described contents:

| Path | Confirmed per-file commit |
| --- | --- |
| `wender/act/pslot_action_gate.py` | `f7d1896aab250aa857656f1f3a223cdc31c7fcec` |
| `tests/test_jq3_e_pslot_action_gate.py` | `f0dd058622d2472dc69af1f931776a9a8b53ba6b` |
| `docs/spec/jq3_e_pslot_action_gate.md` | `a07fb8a5e3acbf63ac356235ca2f881539216f66` |

This report and the manifest follow as separate commits on the same branch.
Collection via a single PR into `bridge/integration` is not acceptance.

## Test output observed

### Final required gate (VM)

Exact command:

```text
python3 -m unittest tests.test_jq3_e_pslot_action_gate
```

Observed final root output, process exit code 0:

```text
....................................................................
----------------------------------------------------------------------
Ran 68 tests in 0.190s

OK
```

No skipped tests or expected failures occurred. Tests use only deterministic
fake perception/transport/structural authority collaborators with the real
gate, executor, FocusPolicy, FrameRef, Observation and inspected exports.
No network, keys, sockets, live models or local-model services are used.

The test suite checks exact refusal enums. Coverage includes missing authority
methods; concrete registry/lock incompatibility; literal-True authorization;
expiry/forged or consumed focus; target/generation/session/transport binding;
epoch/sequence/digest; duplicate IDs/backends/fingerprints; absent producers;
closed action keys; stale or mutated state; strict geometry; explicit effects;
fresh post provenance; unreadable, absent, ambiguous, stale or unsuccessful
post evidence; no retries; fence retention and release failure. It also proves
actor-ownership revocation after real focus consumption and between transport
events using controlled synchronous hooks.

### Earlier observed gate runs

| Execution | VM result | Disposition |
| --- | --- | --- |
| Initial test-agent run | 49 tests, 0.171s, FAILED (failures=2) | Empty evidence had been expected to mean target absence. Tests now distinguish empty evidence from a selected target missing in a valid nonempty snapshot. |
| Root intermediate run | 60 tests, 0.177s, OK | Before final geometry cases. |
| Test-agent intermediate run | 60 tests, 0.192s, OK | Before the additional ownership interleavings. |
| Test-agent interleaving run | 62 tests, 0.182s, OK | Ownership-revocation cases passed. |
| Root geometry-order run | 62 tests, 0.202s, FAILED (failures=2) | New geometry check initially masked the frozen post-change STALE_FRAME reason with EVIDENCE_ABSENT; production ordering was corrected. |
| Root corrected run | 62 tests, 0.177s, OK | Post-change refusal precedence restored. |
| Test-agent final run | 68 tests, 0.192s, OK | Exact-enum and geometry/fence cases finalized. |
| Root final current-integration run | 68 tests, 0.190s, OK | Final required gate above. |

Initial failed output is preserved here:

```text
FF...............................................
======================================================================
FAIL: test_absent_post_target_fails (tests.test_jq3_e_pslot_action_gate.VisionActionGateTests.test_absent_post_target_fails)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ab44d3ce7ccd/wender-agent/tests/test_jq3_e_pslot_action_gate.py", line 585, in test_absent_post_target_fails
    self.refused(f, ("TARGET_ABSENT", "POSTCONDITION_FAILED"), dispatched=True)
  File "/workspace/scratch/ab44d3ce7ccd/wender-agent/tests/test_jq3_e_pslot_action_gate.py", line 261, in refused
    self.assertIn(caught.exception.reason, tuple(getattr(self.api.gate.Refusal, r) for r in reasons))
AssertionError: <Refusal.EVIDENCE_ABSENT: 'evidence_absent'> not found in (<Refusal.TARGET_ABSENT: 'target_absent'>, <Refusal.POSTCONDITION_FAILED: 'postcondition_failed'>)

======================================================================
FAIL: test_absent_target_refuses (tests.test_jq3_e_pslot_action_gate.VisionActionGateTests.test_absent_target_refuses)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ab44d3ce7ccd/wender-agent/tests/test_jq3_e_pslot_action_gate.py", line 441, in test_absent_target_refuses
    self.refused(f, "TARGET_ABSENT")
  File "/workspace/scratch/ab44d3ce7ccd/wender-agent/tests/test_jq3_e_pslot_action_gate.py", line 261, in refused
    self.assertIn(caught.exception.reason, tuple(getattr(self.api.gate.Refusal, r) for r in reasons))
AssertionError: <Refusal.EVIDENCE_ABSENT: 'evidence_absent'> not found in (<Refusal.TARGET_ABSENT: 'target_absent'>,)

----------------------------------------------------------------------
Ran 49 tests in 0.171s

FAILED (failures=2)
```

The root geometry-order failure output was:

```text
.....................................F..F.....................
======================================================================
FAIL: test_post_dpr_change_fails (tests.test_jq3_e_pslot_action_gate.VisionActionGateTests.test_post_dpr_change_fails)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ab44d3ce7ccd/wender-agent/tests/test_jq3_e_pslot_action_gate.py", line 654, in test_post_dpr_change_fails
    self.refused(f, "STALE_FRAME", dispatched=True)
  File "/workspace/scratch/ab44d3ce7ccd/wender-agent/tests/test_jq3_e_pslot_action_gate.py", line 262, in refused
    self.assertIn(caught.exception.reason, tuple(getattr(self.api.gate.Refusal, r) for r in reasons))
AssertionError: <Refusal.EVIDENCE_ABSENT: 'evidence_absent'> not found in (<Refusal.STALE_FRAME: 'stale_frame'>,)

======================================================================
FAIL: test_post_viewport_change_fails (tests.test_jq3_e_pslot_action_gate.VisionActionGateTests.test_post_viewport_change_fails)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/workspace/scratch/ab44d3ce7ccd/wender-agent/tests/test_jq3_e_pslot_action_gate.py", line 663, in test_post_viewport_change_fails
    self.refused(f, "STALE_FRAME", dispatched=True)
  File "/workspace/scratch/ab44d3ce7ccd/wender-agent/tests/test_jq3_e_pslot_action_gate.py", line 262, in refused
    self.assertIn(caught.exception.reason, tuple(getattr(self.api.gate.Refusal, r) for r in reasons))
AssertionError: <Refusal.EVIDENCE_ABSENT: 'evidence_absent'> not found in (<Refusal.STALE_FRAME: 'stale_frame'>,)

----------------------------------------------------------------------
Ran 62 tests in 0.202s

FAILED (failures=2)
```

No assertion was skipped or marked expectedFailure. The geometry failure was
fixed by checking post geometry changes before validating the otherwise
supported mapping. Missing-evidence negatives retain their own exact reason.

### Seeded property evidence (VM)

Seed `0x513345` / `5321541`; 24 bounded generated cases. Each case first
passes a real-module authorized control and then changes only the selected
frame sequence by -1. The negative refuses STALE_FRAME with zero transport.
Case metadata is attached to each subTest without any RGB data.

First reproducible minimal single-condition case:

```json
{"box":[19,28,6,6],"delta_seq":-1,"epoch":7,"generation":9,"height":49,"index":0,"name":"target-0","seed":5321541,"seq":34754,"width":30}
```

The minimal change is selection sequence 34754 -> 34753. This describes the
one-condition negative, not an automated shrinking result or a remaining
counterexample to the final implementation.

### Review probes retained (VM)

1. **Geometry mismatch, fixed.** Before the new geometry guard, a 32x24 RGB
   frame with a claimed 1000x1000 viewport and box [900,900,10,10] produced
   success and three events at (905,905). The final implementation refuses the
   inconsistent mapping, unsupported scroll, and out-of-frame boxes; passing
   controls include a valid exact DPR=2 mapping. Separate tests keep the
   fingerprint-ambiguity guard independent from backend-duplication checks.
2. **Transport-preflight reason loss, fixed.** The executor converted a gate
   preflight exception into a failed receipt, losing the original reason.
   The wrapper now retains and rethrows the gate refusal; tests verify precise
   AUTHORITY_REFUSED before the first event and after one event.
3. **Focus serialization boundary, retained as a prerequisite.** An intentionally
   noncooperating fake transport called the real policy's set_focus for a sibling
   after mouseMoved. The probe completed three events and reported success.
   The verified public FocusPolicy API cannot revalidate a consumed grant.
   The owned contract now explicitly requires target/focus/modal event sources
   to honor the writer fence; no independent per-event focus guarantee is
   claimed. A production assembly without that serialization is unsupported
   and remains AUSENTE. No private-policy-state access or fabricated producer
   method was introduced to hide this boundary.

## Limitations

- **Production authority integration is AUSENTE.** Concrete SessionRegistry
  exposes resolve/admit_frame/admit_observation but lacks the get and
  validate_observation protocol required by the real executor. Concrete
  TargetLockRegistry lacks owns and is not this writer-fence implementation.
  Fake collaborators prove only the declared local structural composition.
- **Pure visual detector output cannot dispatch by itself.** The current real
  executor requires a genuine authenticated backend binding even for
  coordinate actions. No such binding is synthesized here.
- **Focus/modal synchronization is an external prerequisite.** The real
  FocusPolicy validates and consumes the grant before action. Independent
  consumed-focus validation between mouse events is not an available public
  API. Production focus/modal changes must be serialized with the writer
  fence; the gate does not create a transaction across independent systems.
- **Capture-after-action honesty belongs to the explicit producer contract.**
  The gate checks invocation ordering, current authentication, newer sequence,
  stable target/epoch/geometry, changed RGB, and expected node evidence.
  Observation has no capture timestamp or action barrier. A producer must not
  relabel cached pre-action frames as fresh post evidence.
- **v1 is deliberately bounded.** Only reversible coordinate click/hover/L-path,
  full unscrolled viewport captures, exact CSS/DPR mapping, and visible effects
  with stable target/epoch are supported. Crop, scroll, navigation, geometry
  transitions, invisible effects and keyboard/edit operations refuse.
- **Provider roles are configuration, not evaluated capabilities.** The owned
  design note records task-required default Meta Muse Spark 1.3, alternative
  Gemini 3.8 Flash, and out-of-loop Gemini 4 Argon with future quota-floor refusal
  before judge transport. Capability/limit/tariff values are AUSENTE and require
  explicit operator configuration. This gate implements no provider transport,
  judge quota policy, or flow-switch owner. No evaluation depends on an
  unconfigured provider or a local model.
- VM unit timings above are observed test-run durations only. Host timing,
  real-browser actuation, perception quality, production model evaluation,
  cost and orchestrator acceptance are not established.

## ABSENT

- AUSENTE: implemented and documented planned PSLOT producer exports and
  verified production adapters for current-observation/backend evidence.
- AUSENTE: concrete get/validate_observation/owns/fence compatibility and
  independent public validation of already consumed focus grants.
- AUSENTE: verified production serialization of target, focus and modal
  transitions with active writers.
- AUSENTE: real capture timing/action-barrier attestation, host measurements,
  live browser/model evaluation, provider capabilities, quotas, limits and
  tariffs. Absence is never interpreted as zero.
- AUSENTE: verified support for cropped/scrolled/inexact geometry and actions
  outside the frozen v1 subset.
- No requested bound source file or evidence answer is ABSENT.
- Collection is ready for the orchestrator's own verification; this report does
  not certify acceptance.

