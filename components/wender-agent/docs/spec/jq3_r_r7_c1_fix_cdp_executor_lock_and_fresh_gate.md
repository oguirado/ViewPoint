# CDP executor lock and freshness repair

Task: `jq3-r-r7-c1-fix-cdp-executor-lock-and-fresh-gate`, attempt `a1`.

## Source identity and reproduction

The baseline was read through the GitHub connector at `bridge/integration`,
resolved to commit `0231b1ae001d8ad22bfc2f7e8a35898f58e3e7ea`. The task metadata
also records the earlier commit `8ef849970e13410077b2358a627808d5509c96c2`;
that older value was not substituted for the observed branch head. The exact
baseline bytes of `wender/act/cdp_executor.py` have SHA-256
`eab2fa1ab7789e0b09f886d9de6d30c8870afc18ca75ad1601a2793f3a7bdcdc`.

All coordinates below refer to that baseline, before this repair:

| Source coordinate | Finding |
| --- | --- |
| `wender/act/cdp_executor.py:720–722,730,742–748` | Element focus was checked before the fresh reader, but omitted from the final authorization check. |
| `wender/act/cdp_executor.py:571–607` | Observation admission accepted any nonempty digest string and did not validate RGB content; a record without an acknowledged session could pass. |
| `wender/act/cdp_executor.py:375–383` | Supplied TARGET action aliases selected the authorized route without being checked against its authority. |
| `wender/act/cdp_executor.py:463–501` | Reversible legacy retries could reuse a post-state target without re-resolving its recorded identity. |
| `wender/act/cdp_executor.py:756–764` | Effect verification compared post-state with the caller's old snapshot rather than the fresh pre-dispatch snapshot. |

The pinned regression is
`TestAuthorizedFreshness.test_keyboard_focus_change_during_fresh_read_refuses_before_send`
in the owned gate file. It uses real merged `Handle`, `ActorLease`,
`FrameRef.from_rgb`, `Observation`, and `FocusPolicy`, plus inline structural
registry, lock and fence collaborators. Its fresh AX reader changes
`observation.state["focused_node_id"]` to a sibling element.
Before production changes, `assertEqual(case.cdp.calls, [])` failed: the
per-instance transport recorded `rawKeyDown` and `keyUp` events. The same
assertion passed after repair: one test, `OK`, 0.001 seconds VM. The final full
gate output and mutation dispositions are recorded separately in `report.md`.

## Repair boundaries

Only the owned executor changes production behavior. The authorized route now
copies its request and recorded nodes before invoking collaborators, validates
supplied action aliases, checks registry capabilities and exact session
ownership, and validates frame identity, integer epoch/sequence, dimensions,
RGB content and digest using the merged `FrameRef` constructor. Missing
validation dependencies refuse; no replacement API is fabricated.

After the fresh AX reader returns, it validates the current observation again,
checks unique observed identity, backend, role, stable fingerprint, ordinal and
disabled state, and rechecks element focus. Pointer plans use that current
observation's geometry. The final focus check and nonce consumption precede
the first CDP write, including scrolling. Local copied inputs prevent reader
callbacks from changing the operation or its postcondition after admission.

The authorized route remains one action attempt (`attempts=1`), even when the
legacy `retries` argument exceeds one. An action may contain several protocol
messages; this does not authorize a second action attempt. Transport ambiguity
quarantines the fence. Transport acknowledgment alone does not establish the
effect: verification uses the fresh snapshot captured before dispatch.

Legacy calls retain their separate retry contract. Additional reversible
attempts and coordinate fallback re-resolve the original identity; irreversible
attempts retain their existing L0/L1 gate. Backendless legacy keyboard and
coordinate operations retain their existing route allowances. L-path origin,
elbow and destination checks remain in force, and coordinate fallback checks
the supplied viewport before pointer events. Legacy calls do not acquire
invented TARGET authority.

## Mutation anchors and offline evidence

The owned gate embeds its AST harness; it imports no shared harness. The two
catalogue anchors retain their exact expressions, qualified functions and
selectors despite shifted source line numbers:

- `M-wender-act-cdp-executor-1`: original line 762,
  `_run_authorized_ax_action`, `BoolOp`, selector `op`:

  ```python
  _verify_expect(post, target, expect)
  and (expect is not None or before_sha != after_sha)
  ```

- `M-wender-act-cdp-executor-2`: original line 655,
  `_authorized_input_events`, `Compare`, selector `ops[0]`:

  ```python
  obs_node.get("role") != node.get("role")
  ```

Only a semantic assertion failure from the same assertion after a passing real
control is a kill. Missing or ambiguous anchors, compile/import/runtime errors,
timeouts, failed controls, survivors and proven equivalents remain separate.
Private modules retain their real imports and dataclass registration;
`sys.modules` is restored in `finally`, and mutated code and bytecode are not
persisted. Seeded valid-case loops and bounded thread schedules exercise the
executor with offline collaborators; frames stay in RAM. Their measured
counts, seeds and timings belong to the final gate output, not an acceptance
claim.

## External-owner blockers and limits

| Required boundary | Observed merged API and unresolved ownership |
| --- | --- |
| Registry `get(handle)` and `validate_observation(observation)` | `SessionRegistry` provides `resolve` at `wender/perceive/session_registry.py:450` and admission methods, but neither required method. A compatible authority remains AUSENTE. |
| Lock `owns(lease, *, now_ns)` | Required by `FocusPolicy` at `wender/act/focus_policy.py:114–124`; absent from merged `TargetLockRegistry`. |
| Fence `acquire(lease)`, `release(lease)`, `quarantine(lease)` | `TargetLockRegistry.acquire` at `wender/act/target_lock_registry.py:146` takes handle/owner/expiry; its `mark_inflight` and `reconcile_quarantine` are different contracts. It is not an executor fence adapter. |

The local fakes prove executor behavior at those boundaries. They do not prove
real end-to-end registry/focus/fence integration. These interfaces also expose
no shared transaction spanning authority revocation and the first transport
write. Rechecking immediately before dispatch narrows that interval but does
not establish global atomicity; that requires an external-owner contract.

Existing, separately owned fixtures remain unchanged. The baseline combined
older suites ran 23 tests with four errors: `TargetLockRegistry(None)` at the
bound test's line 251, `FocusPolicy(None, None)` at line 262, missing executor
authorities at line 274, and a rejected generation-zero lease at line 417.
The new owned fixtures use the strict constructors rather than weakening them.
Collection of this work is not acceptance or evidence that those external
contracts and stale fixtures have been repaired.
