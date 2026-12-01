# PROTO1 Area A — sealed shard summary and completion contract

Source: `oguirado/wender-agent`, `bridge/integration`, read at observed commit
`9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`. This note describes the new
owner module `wender/learn/proto1_shard_summary.py` only. There is no dependency
on an unmerged sibling PROTO1 manifest or runner module.

## Public entry points and gate responsibilities

- **A-manifest** — `freeze_manifest(draft)`, `validate_manifest(frozen)`. The
  strict `proto1.shard-manifest/v1` requires `schema`, `repo`, `source_commit`,
  nonempty `shards` (`shard_id`, zero-based contiguous `sequence`, ordered
  nonempty `selected_case_ids`), `obligations` (`obligation_id`, `case_ids`), and
  `allowed_skip_case_ids`. The union of obligation cases must equal the planned
  case set, and every planned case is owned by exactly one shard. Freezing
  canonicalizes shard sequence and obligation IDs, then computes `manifest_sha256`
  over the manifest body **without** the digest field. A mutation in substantive
  fields refuses with exit 5; missing or malformed structural fields refuse 2;
  incapable/empty plans refuse 3. Canonical bytes use sorted-key compact UTF-8
  JSON with no floats or arbitrary class/string coercion.
- **A-runner** — `run_shard(manifest, shard_id, attempt_id, *, capability,
  executor, host_probe=None, monotonic_ns, cpu_clock_ns)` preflights an independent
  `CapabilityEvidence`, invokes an injected external execution channel once, and
  checks ordered execution identity and nonempty exact test counts. A driver exit
  of zero is *never* enough to prove tests ran or passed. The output is
  `RunResult(exit_code, receipt, host_cleanup, reason)`. An explicit
  `CapabilityEvidence.operator_hold=True` refuses before execution with 7.
  Only that external
  executor and the host cleanup observer are injection boundaries; this module
  has no network, disk, subprocess, X server, Docker, or frame fixtures. The
  host observer is entrusted by the caller, not by guest data. A failed or
  unknown external execution is never converted into a successful receipt.
- **A-completion** — `validate_receipt(manifest, receipt)`,
  `reduce_receipts(manifest, receipts, *, host_cleanups=...)`, and
  `completion_certificate(manifest, receipts, *, host_cleanups=...)` validate
  all known provenance before counting. The reducer rejects duplicate claims,
  attempts, foreign repo/commit/digest, unplanned or omitted cases, missing
  shards/sequences and contradictions. `ReceiptLedger.claim` serializes the
  first claim with a lock: a byte-identical replay is observable but **not**
  counted again; an altered replay of the same attempt and a different attempt
  for a claimed shard are refusals. A certificate is computed by **re-running**
  validation and reduction, not by trusting a caller-provided summary.

## Receipt and host evidence

`proto1.shard-receipt/v1` has precisely these ordered public fields:

`schema`, `repo`, `source_commit`, `manifest_sha256`, `shard_id`,
`attempt_id`, `selected_case_ids`, `executed_case_ids`, `tests_run`, `failures`,
`errors`, `skips`, `unexpected_successes`, `gate_exit_code`, `stdout_sha256`,
`started_mono_ns`, `finished_mono_ns`, `cpu_ns`, `cleanup`, `host_metric`, `reason`.

`cleanup` is `known`, `verified`, `remaining_bytes`, `remaining_children`.
`host_metric`, when present, is exactly `name`, `value`, `unit`, `evidence`,
`status`. Missing measurement is `null`, with a nonempty AUSENTE reason; it is
not numeric zero. Runner provenance retains raw non-success codes and integer
failure/error/skip/unexpected-success counters. Test status and accounting
closure are **different**: a known failed shard may account for all its tests
while the run cannot pass. Even an explicitly allowlisted skip cannot yield a
completion certificate; with this receipt layout, individual skipped case IDs
are not independently attestable. Mixed allowlisted/nonallowlisted shards with
skips refuse outright.

Guest-provided `cleanup.known/verified` booleans are **observations only**.
For accepted cleanup each receipt must be paired with a separately supplied
`HostCleanup` binding the exact canonical receipt SHA-256, shard ID and attempt
ID, with `known=True`, `verified=True`, and both remaining resource counters
zero. Missing/unknown/unverified host cleanup refuses completion with status 6
and retains the shard's resources. Known nonzero resources refuse with 5 and
retain the shard. Authentication of *who created* the host observation belongs
at the trusted host boundary; this pure Python reducer checks binding and
consistency, not a host credential or cryptographic signature. Guest metrics
are never promoted to measured host values without separately acquired host
metric evidence. Null status and reasons survive downstream joins.

The sealed receipt set is SHA-256 of compact UTF-8 JSON containing the frozen
`manifest_sha256` and receipts sorted by `(shard_id, attempt_id)`; this seal is
order-independent at ingestion. Completion adds its own canonical SHA-256,
covering repo, source pin, manifest digest, receipt digest, covered obligation
IDs, and exact `tests_run`. The payload is returned only after all shards,
planned cases, and obligations close without any uncertainty or failed status.

## Exit and refusal status matrix

| Target status | Meaning | May complete? |
|---|---|---|
| 0 | exact, nonempty successful test execution with independent clean host evidence | Yes, if **all** receipts meet the manifest |
| 2 | invalid input/schema/capability record | No |
| 3 | empty or incapable execution, including asserted success with zero tests | No |
| 4 | unavailable producer or capability | No |
| 5 | verification failure, foreign pin, omitted/duplicate case, failure, error, unexpected success, disallowed skip, or remaining host resources | No; a *known failed run* may still close test accounting |
| 6 | execution/child/cleanup indeterminate | No; keep resources and uncertainty |
| 7 | operator-only hold | No |

These are target runner codes, not host process/stream error numbers. Host
resource and measurement status cannot be inferred from driver exit, elapsed
fake clocks, or guest observations.

## Bound API evidence and scope

- `wender/learn/multiwin_scorecard.py:144-148` defines `Scenario(name, targets,
  events, expected_outcomes)`; `:152-169` defines ordered `WindowEvidence`.
  `:172-176` defines `TrialReport(rows, outcomes, faults)`; `:179-185` defines
  `Scorecard(windows, pooled, metrics, violations, passed)` — **no**
  `total_windows` argument.
- `wender/learn/multiwin_scorecard.py:294-309` limits `canonical_bytes` to
  `TrialReport` and `Scorecard`, refusing arbitrary dictionaries with
  `EvidenceError("canonical_bytes requires TrialReport or Scorecard")`.
  This new module therefore uses its **own** manifest/receipt serializer;
  no forbidden adaptation of that public serializer was made.
- `wender/learn/multiwin_scorecard.py:871-896` shows `run_trial(scenario, *,
  seed, clock, adapters)`; `:974-1003` shows `score_windows(rows)`.
  Success terminals in `:213-216` include SUCCESS, COMPLETED, ACCEPTED,
  EXECUTED, whereas UNKNOWN/ADMITTED/PENDING/QUEUED/PROPOSED/AUSENTE/
  ABSENT/empty are incomplete.
- `wender/perceive/session_registry.py:21` defines kinds `cdp_tab`,
  `x11_window`, `xvfb_screen`, `capsule`, `godot_window`;
  `:45-48` requires a positive exact integer generation;
  `:58-65` defines `Handle(kind, canonical_id, generation)`. No handle
  construction is needed by this receipt reducer.
- First line of bound `wender/learn/multiwin_scorecard.py`: the LEARN layer 2
  metadata header. Independently computed raw file SHA-256:
  `23f5013c5fdbbbd2b0b2e3b52eff999ea60fa7467f575b04ffe071d8c1f089ef`.

## Gate evidence and limitations

**Local draft scaffold** (CPython 3.13.5, no checkout of repository):

```text
python3 -m unittest tests.test_p1_wa_shard_summary_unit
....................................................
----------------------------------------------------------------------
Ran 52 tests in 0.040s

OK
```

Focused positive and must-FAIL controls ran together. Named refusals tested:
`duplicate_attempt_replay`, `duplicate_shard_receipt`, `altered_attempt_replay`,
`foreign_repo`, `foreign_source_pin`, `foreign_manifest_digest`,
`selected_case_sequence_mismatch`, `missing_or_unplanned_executed_case`,
`missing_shard_sequence`, `missing_sequence`, `claimed_execution_zero_tests`,
`false_success_status`, `disallowed_skip`, `host_cleanup_absent`,
`unbound_host_cleanup`, `host_cleanup_unverified` and
`host_resources_remaining`. Cases asserting known failures/unknown host state
also assert nonpassing reductions, retained resources where appropriate, and
certificate refusal. Independent test-side `json.dumps`/SHA-256 computes all
expected bytes, digests and binding values rather than reusing production
serializers. A `threading.Barrier(8)` plus fixed seed forces first-claim races
without sleeps. Local-only semantic mutation control: **13 eligible,
13 attempted, 13 killed**, original restored, same 52 tests green again.
The 0.040s figure is **VM/local-scaffold timing**, not measured host execution
or PROTO1 host performance.

**AUSENTE / unresolved:**

1. The exact named gate has **not** run in a full checkout at the latest
   `bridge/integration` revision. This environment has connector-backed file
   reads but no synchronized complete checkout; local scaffold green is not
   revision-bound project-wide validation or acceptance. The external
   orchestrator must run the exact command in a full checkout before merge.
2. Real host process observations, cleanup attestation provenance, real
   monotonic performance and host metrics are **AUSENTE** until host execution.
   A test-declared `HostCleanup` proves reducer behavior, **not** real host
   cleanup. The reducer cannot authenticate the host caller itself.
3. No named `PROTO1_DESIGN` file was present in the inspected repository tree;
   Area A is based on the bound task card and explicit newly defined API.
4. Producer siblings are not imported; integration consumers must wait for all
   named producers to merge with revision-bound green gates.
5. At preparation time the active connector was ChatGPT GitHub, **not** the
   requested Gemini Spark custom MCP implementation; identifier labels remain
   passthrough values and do not attest model/surface identity.
6. The operator authorized creation of `bridge/p1-wa-shard-summary/a1`, the five
   granted files, and one pull request into `bridge/integration`. PR publication
   is collection, not an external revision-bound gate or merge acceptance.
