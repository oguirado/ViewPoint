# PROTO1 Area A — Source-pinned duration samples and ledger

## Contract and public API

`wender/learn/proto1_durations.py` is an independent stdlib-only LEARN layer-2 module. A `proto1.duration-sample/v1` is a JSON object with **exactly these fields in this order**:

1. `schema`: literal `proto1.duration-sample/v1`
2. `repo`: nonempty `owner/name`
3. `source_commit`: exactly 40 lowercase hex characters; expected source pin is supplied by the caller
4. `module`: nonempty dotted Python identifier
5. `case_count`: positive **exact** Python/JSON integer, not bool or float
6. `elapsed_ns`: nonnegative **exact** integer, required; no zero filling
7. `cpu_ns`: nonnegative **exact** integer, required; no zero filling
8. `outcome`: literal `PASS` for usable baseline evidence
9. `capabilities`: nonempty, unique, sorted strings including `cpu_process_time_ns` and `wall_monotonic_ns`
10. `sample_sha256`: 64-character lowercase hex SHA-256 of canonical UTF-8 JSON of fields 1–9 (in that field order, compact separators, no float coercion)

`canonical_duration_sample_bytes(record)` returns the full record, ordered as above, including its digest. `seal_duration_sample(**fields)` is a **contract fixture constructor**, not a measurement/attestation API. `parse_duration_sample_json(raw)` detects duplicate keys at every JSON object depth. `validate_duration_sample(record, *, repo, source_commit, module=None)` rejects stale pins, invalid shape and digest; returns a frozen `DurationSample`. Callers must supply the expected pin, never accept the source pin solely because it appears in a record. JSON keyed by `(repo, source_commit, module)` must be unique.

`collect_unittest_baseline(test_case, *, repo, source_commit, module)` uses `unittest.TestLoader` on a real `unittest.TestCase` subclass, and captures actual `time.monotonic_ns()` and `time.process_time_ns()` before/after runner execution. It rejects a zero-case suite, failing, crashed, skipped, expected-failure or unexpected-success execution; it emits no sample for these outcomes. There is **no injectable clock** in this producer, and a test with injected clocks must not claim real CPU timing. A genuine zero time reading can be recorded without rewriting it as missing or inferring it from a failure.

`build_duration_ledger(records, *, repo, source_commit, required_modules, declared_capabilities)` verifies every sample **before** building or exposing a ledger. Expected modules must match observed modules exactly, and independent declared capability evidence must map every module and every claimed clock capability to a nonempty string; unproven sample claims alone cannot authorize ledger admission. Samples sort lexicographically by module. The ledger carries immutable sample records, frozen capability evidence, exact conserved totals and identity SHA-256 of canonical UTF-8 ledger fields including the **actual sample records**, expected manifest and independent declarations. Synthetic timing fixtures may test validation but do not prove VM/host performance or independent capability truth.

`canonical_duration_ledger_bytes(ledger)` and `balance_duration_plan(ledger, *, workers=2)` recompute ledger/sample integrity before returning anything. A plan is a deterministic, in-memory least-loaded assignment based on full, unequal elapsed samples. It is **not** a production permission to allocate, send, publish or execute actions. This module does not write a ledger, execute a workload scheduler, or publish externally. Calls fail before any such side effect.

## Exact refusal codes

- `DURATION_MISSING`: absent elapsed duration or missing required sample/module; never treat as zero.
- `PROBE_FAILED`: execution failed, errored, skipped, xfailed, xpassed or a sample claims an outcome other than PASS.
- `STALE_SOURCE_PIN`: repo or source commit differs from supplied frozen expectation.
- `NEGATIVE_ELAPSED_NS`, `NEGATIVE_CPU_NS`: negative measured values; `INVALID_ELAPSED_NS`, `INVALID_CPU_NS` for floats/bools/string types.
- `INVALID_CASE_COUNT`, `NEGATIVE_CASE_COUNT`: zero/bool/noninteger or negative counts.
- `DUPLICATE_JSON_KEY`: repeated JSON key at any nesting depth; `DUPLICATE_SAMPLE`: repeated repository/pin/module sample.
- `SAMPLE_DIGEST_MISMATCH`: any changed field with an old digest.
- `CAPABILITY_EVIDENCE_MISSING`, `UNMEASURED_CLOCK`: external declaration absent or claimed clocks incomplete.
- `LEDGER_INTEGRITY`: altered immutable ledger data or conserved sums fail; no plan or serialized publication can follow.

Other malformed schema/pins, caps, module names or JSON are refused with corresponding `INVALID_*` codes. All refusals are `DurationRefusal(ValueError)` and carry `.code` equal to their message.

## Source bindings and boundaries

Bound source is `oguirado/wender-agent` branch `bridge/integration`, with HEAD observed `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7` during preparation. At this ref, `tests/test_layers.py:1` is the unittest precedent, not a duration provider. At `wender/learn/multiwin_scorecard.py:172–175` and `:179–184`, `TrialReport(rows, outcomes, faults)` and `Scorecard(windows, pooled, metrics, violations, passed)` are independent scorecard records. `canonical_bytes(report)` at `:294–309` accepts only those two record classes and otherwise raises `EvidenceError("canonical_bytes requires TrialReport or Scorecard")`. It is not a duration-record serializer; the new module has dedicated canonical encoding and no import dependency on scorecards.

The original task card references source commit `6cf42e8e4d52e820540f2811feead1b849f2a17b`; the branch had advanced when inspected. This design freezes each declared pin explicitly; no mutable branch name substitutes for a sample source identity.

## Local VM gate observations

Command from local worktree root: `python3 -m unittest tests.test_p1_wa_duration_ledger_unit`. The final observed execution was `Ran 19 tests ... OK`, with **zero** skips, expected failures, unexpected successes, reported test errors and failures. The 19 tests include an actual two-case `unittest` baseline with real VM monotonic-wall and process-CPU clock bounds, negative controls, independent expected sample/ledger bytes, unequal elapsed duration accounting, concurrency via a four-party barrier and fixed seeds, and refusal without plan/publication on corrupt input.

Semantic mutation rehearsal against the production file: **8 killed / 8 attempted / 8 eligible**. Mutants: accept bool integer, bypass source pin, tolerate duplicate JSON key, bypass digest comparison, accept zero case count, lose exact missing-duration refusal, invert balancing priority, and accept negative elapsed. The original production file was restored and the exact unittest gate rerun green. Earlier discovery placed intentionally failing helper `TestCase` classes at module scope and produced a non-green 26-test run; the helpers were moved into individual tests so they are executed *only* by the producer under examination. That initial failure is retained here and was not silently erased.

This VM execution used a minimal isolated worktree containing the new module and test plus package initializers, **not a full checkout** of the GitHub repository. A full revision-bound checkout and host validation remain **AUSENTE** because `git clone`/`git ls-remote` cannot resolve `github.com` in this sandbox; the connector did confirm source files. Synthetic 7 ns / 19 ns fixtures test exact conservation only and are **not** MEASURED execution time. Host speed, host CPU, and production external capability attestation are **AUSENTE**. Orchestrator acceptance, merge, downstream consumer readiness and PROTO1 external integration remain **AUSENTE**.
