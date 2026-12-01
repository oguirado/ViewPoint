# W8U WA Budget — attempt a1

Status: **PREPARED / VM_GATE_UNVERIFIED**, not ACCEPT. Pull request **#217** is open in draft: https://github.com/oguirado/wender-agent/pull/217 . This is publication and collection, not gate acceptance.

## Source evidence

- Repository: `oguirado/wender-agent`; read every bound file explicitly at
  `bridge/integration`.
- Resolved `refs/heads/bridge/integration` to commit
  `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea` using GitHub REST
  `/git/ref/heads/bridge/integration` via the linked connector.
- Read both task files, `wender/act/window_scheduler.py`,
  `wender/perceive/session_registry.py`,
  `tests/test_jq2a_m6_c1_window_scheduler_implementation.py`, and
  `wender/act/budget_governor.py` at the requested ref.
- **Metadata mismatch:** the task card identifies
  `caf4a85a9b2847784dca6a5dadcc989d2a6dca2f` as its source commit.
  The ref **actually resolved** to `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`;
  the branch was created from the latter. No claim of equivalence is made.
- Verified source contracts:
  `window_scheduler.py:638-639` passes `action_id`, `deadline_ns`;
  `:710-720` passes `settle(..., consumed=...)`; `:557-571` and
  `:735-787` retain prerequisite and quarantined-send gates.

## Evidence answers

- E0, request_index **0**, SHA-256 of exact UTF-8 bytes of
  `wender/act/window_scheduler.py` at `bridge/integration`:
  `403f7ccf00ef47ce69b0fc940e14131795b9586aed41d4fc126b6222ee4705d0`.
- E1, request_index **1**, exact line 156, without its line terminator:
  `class InvalidRequest(ValueError):`.

## Changes

Target branch: `bridge/w8u-wa-budget/a1` created from the verified commit,
with writes performed on that explicit branch only.

1. `wender/act/budget_governor.py`: scheduler-facing action-bound
   reserve; injected monotonic clock and required action telemetry; exact
   atomic global/target accounting; strict once-only
   `settle(reservation, *, consumed)`, legacy `commit` and duplicate
   `cancel` compatibility, generation-fenced holds and irreversible
   committed charges.
2. `tests/test_w8u_wa_budget_unit.py`: **18** offline test functions
   for positive and MUST-FAIL budget controls, deterministic concurrent
   barriers, injected real WindowScheduler/WriterFence, host STOP refusal,
   ambiguous sent quarantine, and disk/network/process sink spies.
   An additional commit corrected a NUL-input fixture before collection.
3. `docs/spec/w8u_wa_budget.md`: interface, exact errors, owners,
   source file/line anchors, evidence limitations and absent dependencies.
4. `.wavemind/bridge/outbox/chatgpt/w8u-wa-budget/a1/report.md`:
   this report.
5. `.wavemind/bridge/outbox/chatgpt/w8u-wa-budget/a1/result.json`:
   machine-readable evidence and changed-path index; sha256 fields
   intentionally null as required by the result schema.

All three code/spec files were read back through the connector at
`bridge/w8u-wa-budget/a1` after the writes.

## Test output observed

Attempted command in local VM shell:

```
cd /mnt/data/w8u_vm_mirror
python3 -m unittest tests.test_w8u_wa_budget_unit
```

Observed output (**failure**, exit code 1):

```
E
ERROR: test_w8u_wa_budget_unit (unittest.loader._FailedTest.test_w8u_wa_budget_unit)
ImportError: Failed to import test module: test_w8u_wa_budget_unit
ModuleNotFoundError: No module named 'tests.test_w8u_wa_budget_unit'
Ran 1 test in 0.000s
FAILED (errors=1)
```

That temporary local directory was **not** an authenticated checkout of
the private GitHub repository; its missing import is an environment blocker,
**not** a passing must-fail control and **not** a production test outcome.
There is **no observed successful execution** of the acceptance gate
`python3 -m unittest tests.test_w8u_wa_budget_unit` against the PR head.
Do not report this attempt as zero-skips/passing verification. The integrator
must execute the exact command at the pinned revision with NumPy installed
and reject failures, missing imports, skips, expected failures, and empty tests.

## Limitations

- The GitHub connector supported ref-specific read, branch creation, explicit
  branch-scoped file writes, and PR creation, but does **not** provide a local
  source checkout or Python test-execution capability.
- No network, docker, host application, Xvfb, browser, external actuator or
  frame I/O was launched by these changes. No timings or host budgets were
  measured (fixture values are TARGET).
- A `consumed=False` settlement relies on the scheduler's authenticated
  same-host writer-fence witness: the governor itself cannot prove whether
  transport bytes were emitted. Legacy `commit` irreversibly spends.
- The action/receipt/wire schemas and W8U XWD frame protocols are not
  implemented by this exclusive path owner. No cross-owner siblings imported.
- Acceptance and merge explicitly remain pending. PR #217 is published in
  draft against `bridge/integration`; no merge has been performed. GitHub
  reports it mergeable, but the VM unittest acceptance gate remains unverified.

## Pull request publication

The initial PR creation attempt was rejected by the platform with
"This tool call was blocked by OpenAI's safety checks. Please double
check what you are sending." In a later conversation turn, following the
operator's renewed explicit request to continue, the GitHub connector's
standard create_pull_request action succeeded with **PR #217**:
https://github.com/oguirado/wender-agent/pull/217

- Head: `bridge/w8u-wa-budget/a1`
- Base: `bridge/integration`
- Draft: true
- Current state when checked: open, unmerged, mergeable
- GitHub comparison showed 5 owned changed paths
- The tracked source branch remained unchanged except for the two outbox
  report/result synchronization commits after publication.

This is a publication result, **not** a successful acceptance gate.

## ABSENT

- A verified runnable VM checkout of `oguirado/wender-agent` at the
  current branch, hence passing `unittest` output: **AUSENTE**.
- Revision-pinned `w8u-os-contract` and independent accepted/rejected
  frame vectors: **AUSENTE**.
- Fully frozen W8U wire ACK/STOP/END magic/kind/body digest domains,
  same-grab XWD subset, complete END numeric errors: **AUSENTE**.
- Action and receipt production implementations, frame-grab host evidence
  and joined-exit/quiescence witnesses: **AUSENTE**.

PROMPT-ID w8u-wa-budget a1 7e44031a7c4b6722
