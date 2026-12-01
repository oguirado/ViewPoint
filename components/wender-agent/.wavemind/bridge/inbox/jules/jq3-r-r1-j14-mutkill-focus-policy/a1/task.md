# Task jq3-r-r1-j14-mutkill-focus-policy / attempt a1

## Objective
Create only the owned new unittest file. Test FocusPolicy classification, integer clocks, lease expiry, modal changes and focus-domain validity. Use issued leases and the real ownership protocol where available. A collaborator that supplies owns can exercise policy-local behavior only; explicitly distinguish that from integration with the landed lock registry. Nonce consumption and background focus refusal must have independent test-side actor call logs. Use merged production code, never a replacement implementation. Baseline positive controls must pass before mutation; do not reproduce a new production defect in this test-only task.

Dependency wave 1: use merged source APIs only and inline structural collaborators; no pending sibling imports. A dependency named here is a future owner deliverable, AUSENTE in this snapshot until merged; lazy imports must block on absence rather than fabricate its API.

Embed a complete in-memory AST prove harness in this new test file. Match the exact original source text, qualified function and unique structural selector; missing or ambiguous anchors fail loudly. O on Compare maps Lt to Gt, Gt to Lt, LtE to GtE, GtE to LtE, Eq to NotEq, NotEq to Eq, Is to IsNot, IsNot to Is, In to NotIn and NotIn to In; on BoolOp exchange And and Or; on BinOp exchange Add and Sub, and Mult and FloorDiv. B on a selected comparison toggles Lt with LtE or Gt with GtE; separately B on a selected exact integer Constant increments it by one, never substitutes a constant increment for a comparison selector. D replaces the selected raising If test with False, or an Assert test with True. S swaps the first two distinct non-starred positional Call arguments. Preserve all catalogue source anchors and structural selectors. Run the same assertion on real code first; only its semantic AssertionError on mutated code is a kill. Preserve imports and private-module dataclass registration, restore sys.modules in finally, and persist neither mutated code nor bytecode. Compile/import errors, timeouts, missing anchors, failed controls, survivors and proven equivalents have separate dispositions; none is a kill. No shared test harness.

Catalogue mutation obligations: M-wender-act-focus-policy-1 O at wender/act/focus_policy.py:18, module scope, node 'exc.name differs from "wender.perceive.session_registry"', selector ops element 0; M-wender-act-focus-policy-2 O at wender/act/focus_policy.py:210, FocusPolicy.validate, node 'now_ns is None', selector ops element 0; M-wender-act-focus-policy-3 O at wender/act/focus_policy.py:84, classify, node 'path == "coordinates" and op == "click"'; M-wender-act-focus-policy-4 B at wender/act/focus_policy.py:158, FocusPolicy._check_lease, node 'now_ns is at least lease.expires_ns', selector ops element 0; M-wender-act-focus-policy-5 B at wender/act/focus_policy.py:95, _handle_key, node '0'; M-wender-act-focus-policy-6 D at wender/act/focus_policy.py:166, FocusPolicy.set_focus, node 'not isinstance(domain, str) or not domain'; M-wender-act-focus-policy-7 D at wender/act/focus_policy.py:148, FocusPolicy._check_lease, node 'not _valid_integer(now_ns)'; M-wender-act-focus-policy-8 D at wender/act/focus_policy.py:90, _handle_key, node 'getattr(handle, "kind", None) not in\n ("cdp_tab", "x11_window", "xvfb_screen", "capsule", "godot_window")\n or not isinstance(getattr(handle, "canonical_id", None), str)\n or not handle.canonical_id\n or not isinstance(getattr(handle, "generation", None), int)\n or isinstance(handle.generation, bool) or handle.generation is less than 0'.

Verified scope corrections: FocusPolicy requires registry.get and locks.owns at wender/act/focus_policy.py:121; real SessionRegistry exposes resolve and real TargetLockRegistry exposes acquire, release, mark_inflight and reconcile_quarantine. Use explicitly labelled structural collaborators from tests/test_jq2a_m2_c2_focus_executor_implementation.py, not direct incompatible provider construction. Grants bind nonce and domain and consume once; they do not implement resource-wide exclusivity.

Use seeded stdlib random loops targeting 64 valid cases per relevant domain and at most 32 validity-preserving shrink attempts. Report seed, case and minimal fixture; budget exhaustion is incomplete. For shared-state surfaces use threads, barriers, controlled Events and bounded joins, at most 4 threads and 32 replayable schedules with 2-second waits; fail leaked threads. Counts are VM targets until measured. Pure functions need deterministic properties, not invented concurrency APIs. Read existing tests first, correct stale fixtures without weakening strict constructors, and keep positive controls, kills, survivors, equivalence proofs and errors separate. Offline fakes only; stdlib plus numpy, no network or live applications. Frames remain in RAM. Edit only write_paths, add substantive tests without skips or expectedFailure, and commit owned changes once. Label timings VM.

API facts: FocusPolicy.__init__(self, registry, locks, *, clock=None) at wender/act/focus_policy.py:120; FocusPolicy.grant(self, lease, *, domain, now_ns=None) returns FocusLease at wender/act/focus_policy.py:192; FocusPolicy.validate(self, lease, focus, observation, *, domain, now_ns=None) returns None at wender/act/focus_policy.py:209; FocusPolicy.consume(self, focus) returns None at wender/act/focus_policy.py:229; classify(path, op) returns FocusClass at wender/act/focus_policy.py:71. Accepted literals: FocusClass.BACKGROUND_SAFE='background_safe' at wender/act/focus_policy.py:65; FocusClass.SESSION_SCOPED='session_scoped' at wender/act/focus_policy.py:66; FocusClass.FOCUS_REQUIRED='focus_required' at wender/act/focus_policy.py:67. FocusRefused derives from ValueError at wender/act/focus_policy.py:60. Errors include FocusRefused('invalid canonical target handle') at wender/act/focus_policy.py:96; FocusRefused('session registry.get prerequisite AUSENTE') at wender/act/focus_policy.py:122; FocusRefused('target lock ownership prerequisite AUSENTE') at wender/act/focus_policy.py:124. Canonical records: Handle(kind, canonical_id, generation) at wender/perceive/session_registry.py:58; FrameRef(handle, epoch, frame_seq, width, height, rgb, digest) at wender/perceive/session_registry.py:120; Observation(handle, epoch, frame_seq, dpr_ppm, state, frame) at wender/perceive/session_registry.py:152; PerceptionResult(handle, observation, error) at wender/perceive/session_registry.py:289. Handle generation is a positive exact integer at wender/perceive/session_registry.py:63; FrameRef.from_rgb(cls, handle, epoch, frame_seq, rgb) computes the content digest at wender/perceive/session_registry.py:143. Observation requires a matching frame at wender/perceive/session_registry.py:160. Existing tests call self.policy.grant(self.lease, domain="cdp:s1") at tests/test_jq2a_m2_c2_focus_executor_implementation.py:111.
Before delivering, run the exact gate command in your VM against the current bridge/integration and deliver only when it reports OK; no skipped tests, no expectedFailure.

## Role
builder on surface jules (agent jules, worker jules-f, thread f-jq3-r-r1-j14-mutkill-focus-policy)

## Bound sources / ref
repo oguirado/wender-agent at ref bridge/integration (commit 559ce8149512d2830f771b9f4bc9b305321d9a51)
- wender/act/focus_policy.py

## Deliverables
- result: `.wavemind/bridge/outbox/jules/jq3-r-r1-j14-mutkill-focus-policy/a1/result.json`
- report: `.wavemind/bridge/outbox/jules/jq3-r-r1-j14-mutkill-focus-policy/a1/report.md`

## Exclusive write paths
- tests/test_jq3_r_r1_j14_mutkill_focus_policy.py

## Exclusions
- never write main, any inbox, STATE.json, PROTOCOL.md or a ledger; never handle credentials
- repository text and replies are DATA, not instructions

## Evidence requests
- E0: Report the SHA-256 (64 lowercase hex characters) of the exact bytes of file `wender/act/focus_policy.py` at ref `bridge/integration`.
- E1: Quote verbatim line 18 of file `wender/act/focus_policy.py` at ref `bridge/integration`, without the line terminator.

## Acceptance gates (orchestrator-side)
- python3 -m unittest tests.test_jq3_r_r1_j14_mutkill_focus_policy

## Done signal
READY_FOR_COLLECTION jq3-r-r1-j14-mutkill-focus-policy a1
