# Builder Report: w8u-ve-credits / a1

## Source evidence
All bound files and task inbox specifications were read from repository `oguirado/vision-engine` at ref `bridge/integration` via the connected GitHub MCP server (`observed_commit`: `5ac4fa8b9e924c4cfa6f440bf481a667621a0d3b`; task metadata `observed_source_commit`: `9b676689f031b4e3ff2d74fc68717a793cb3c307`):
- `.wavemind/bridge/inbox/gemini-spark/w8u-ve-credits/a1/task.md` (git blob SHA `bca0718d90c67d9a300dc08f6067bd141156c01a`, commit `13766e11b4302d3a5ad60b5eecddbcfbd4220a13`)
- `.wavemind/bridge/inbox/gemini-spark/w8u-ve-credits/a1/task.json` (git blob SHA `5d8c5df3930e6c73b3123fa7c14758e16e9e9150`, commit `13766e11b4302d3a5ad60b5eecddbcfbd4220a13`)
- `vadapt/window_stream_bank.py` (git blob SHA `2e7f7f06264c57480605041c93c9a562fefd2734`, 19,537 bytes, commit `1cdf52391b90b72876ddefd0869b32152a700c99`)
- `vadapt/rtring.py` (git blob SHA `1ab4c6f158bf5a216bfe25705ada75bf2eea1550`, 13,369 bytes, commits `3745f1dc97a5d247f81d1848d258294faf6654c8`, `b55746d813f3a3ef36fd9c9b44f758cfa6736934`, `7167ce0fe1abdea6fd5bd41b8e7b3a1f73d26891`)

## Evidence answers
- **E0 (`request_index: 0`)**: `82a4ecb9ad62affc98d9df49bfbc267d32fe910c8bbd2d9780c9e895486f958f`
- **E1 (`request_index: 1`)**: `class WindowStreamBank:`

## Changes
- `vadapt/w8u_credits.py`: Implemented the production owner `w8u-ve-credits` cumulative credit controller, reverse control codec, and frame state machine as a pure injected-clock Python module with no sibling W8U imports and no sleeps:
  - Enforces accepted revision-bound `ContractEvidence` (`w8u-os-contract`), refusing `AUSENTE` or `PREPARED` contracts (`accepted=False`) without local defaults.
  - Validates canonical compact sorted UTF-8 integer-only binding JSON (rejecting booleans, floats, and linefeeds), `/dev/shm/vqa-ramws` root and confined `/dev/shm/vqa-ramws/opensuperficies/os-cu-0/run/<child>` paths (`E_ROOT`), target/generation/epoch/geometry matching, and independent capability/seat-grant authentication (`E_BINDING`).
  - Tracks confirmed binding, `sent_seq`, `spent_total`, `highest_acked_seq`, `cumulative_credit_total`, and `outstanding_leases` with exact unsigned `u16`/`u32`/`u64` bounds.
  - Ensures `HELLO` grants zero credits and cannot start capture; requires host capacity reservation in `WindowStreamBank` (`reserve_host_capacity`) before initial ACK (`ack_seq=0`, `grant = min(2, max_inflight_frames)`).
  - Enforces idempotent duplicate ACKs, while raising `E_CREDIT` without state mutation on initial overgrant, conflicting duplicate ACK, ACK regression, unsent acknowledgment, unsigned overflow, capacity inflation (`cumulative_credit_total > ack_seq + max_inflight_frames`), duplicate credit spend, or ACK before frame admission and recording-consumer lease completion.
  - Pauses at zero credits before grabbing or allocating another pending pair, never overwrites required unacknowledged/leased evidence, acquires credit before grab, completes checked ungrab before blocking output, and processes `STOP` (kind 3, empty body) independently of full queues.
  - Enforces big-endian `W8UF` 128-byte frame headers, effective record cap (`min(max_record_bytes, 2 * (4 * width * height + 1 MiB) + 16 + 128)`) before body allocation, W8U XWD subset wrapper validation and native-to-W8U error translation before canonical RGB24 conversion, canonical RGB24 pair comparison (`E_TORN`) and advertised digest verification (`E_HASH`), `committed` vs `unavailable` tick modes (`E_TICK`), consumer lease deadline (`E_BACKPRESSURE`), capture/channel timeout (`E_TIMEOUT` with `incomplete` status and retained ambiguous charges), and closed 10-field frame metadata and `w8u.receipt/v1` projection.
- `tests/test_w8u_ve_credits_unit.py`: Implemented the unit and state-machine test suite with `MANDATORY_CASES` covering all positive and negative predicates across gates `U3 Reverse control and backpressure` and `Frame state machine`.
- `.wavemind/bridge/outbox/gemini-spark/w8u-ve-credits/a1/result.json`: Recorded single-line JSON task result and source evidence answers.
- `.wavemind/bridge/outbox/gemini-spark/w8u-ve-credits/a1/report.md`: Recorded builder report with source evidence, observed test output, limitations, and ABSENT declarations.

## Test output observed
Initial VM test run before fixing `XWD_HEADER_STRUCT` format string (`>23IiiI` packed 26 fields instead of 25 fields in standard 100-byte XWD header `>22IiiI`):
```text
Ran 12 tests in 0.070s
FAILED (errors=8)
struct.error: pack expected 26 items for packing (got 25)
```

After updating `XWD_HEADER_STRUCT` to `>22IiiI`, running the exact orchestrator acceptance gate command in the VM:
```text
$ python3 -m unittest tests.test_w8u_ve_credits_unit && python3 -c 'import importlib,unittest; m=importlib.import_module('"'"'tests.test_w8u_ve_credits_unit'"'"'); s=unittest.defaultTestLoader.loadTestsFromModule(m); flatten=lambda x: [z for y in x for z in flatten(y)] if isinstance(x,unittest.TestSuite) else [x]; ids=[x.id() for x in flatten(s)]; required=getattr(m,'"'"'MANDATORY_CASES'"'"',None); assert isinstance(required,(list,tuple)) and required and all(isinstance(x,str) for x in required) and len(set(required))==len(required) and set(required).issubset(ids), '"'"'missing mandatory behavior manifest or cases'"'"'; r=unittest.TextTestRunner(verbosity=2).run(s); raise SystemExit(0 if r.testsRun and r.wasSuccessful() and not r.skipped and not r.expectedFailures and not r.unexpectedSuccesses else 1)'
............
----------------------------------------------------------------------
Ran 12 tests in 0.118s

OK
test_backpressure_deadline_and_timeout_retained_charges (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_backpressure_deadline_and_timeout_retained_charges)
Consumer deadline expiry raises E_BACKPRESSURE; capture timeout raises E_TIMEOUT with incomplete status and retained charges. ... ok
test_binding_canonical_json_roots_and_independent_grant_auth (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_binding_canonical_json_roots_and_independent_grant_auth)
Canonical JSON rejects bool/float/LF/unsorted keys; roots and grant auth are enforced. ... ok
test_contract_authority_ausente_and_pending_rejected (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_contract_authority_ausente_and_pending_rejected)
Omitted (AUSENTE) or PREPARED-only contracts must be rejected without defaults. ... ok
test_deterministic_schedule_runner_injected_clock (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_deterministic_schedule_runner_injected_clock)
Deterministic schedule of pause, consume, complete, duplicate ACK, cancellation, and release. ... ok
test_grab_ungrab_order_and_stop_bypasses_full_queue (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_grab_ungrab_order_and_stop_bypasses_full_queue)
Acquire credit before grab, complete checked ungrab before blocking output; STOP bypasses full queue. ... ok
test_hello_grants_no_credit_and_requires_capacity_reservation (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_hello_grants_no_credit_and_requires_capacity_reservation)
HELLO grants 0 credit, cannot start capture, and requires host capacity before initial grant. ... ok
test_must_fail_ack_inflation_unsent_ack_regression_and_duplicate_spend (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_must_fail_ack_inflation_unsent_ack_regression_and_duplicate_spend)
Must-FAIL fixture: initial overgrant, capacity inflation, unsent ACK, conflicting duplicate, regression, and duplicate spend raise E_CREDIT without state mutation. ... ok
test_positive_control_cumulative_idempotent_bounded_credits (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_positive_control_cumulative_idempotent_bounded_credits)
Independent positive control: cumulative idempotent bounded credits across multi-frame cycle. ... ok
test_pure_stdlib_no_sleeps_and_no_sibling_w8u_imports (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_pure_stdlib_no_sleeps_and_no_sibling_w8u_imports)
Verify vadapt/w8u_credits.py has no sibling W8U imports, no top-level third-party imports, and no sleeps. ... ok
test_receipt_projection_domains_purge_and_no_input_authority (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_receipt_projection_domains_purge_and_no_input_authority)
Verify w8u.receipt/v1 closed projection, domain separation, metadata_only purge, and input authority refusal. ... ok
test_single_frame_capacity_exhaustion_and_no_evidence_overwrite (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_single_frame_capacity_exhaustion_and_no_evidence_overwrite)
Single-slot capacity (max_inflight_frames=1) grants 1 credit, pauses at 0, and never overwrites evidence. ... ok
test_wire_frame_xwd_subset_caps_hashes_and_tick_modes (tests.test_w8u_ve_credits_unit.TestW8UVeCreditsUnit.test_wire_frame_xwd_subset_caps_hashes_and_tick_modes)
Verify W8UF wire format, caps, XWD subset vectors, canonical RGB24 comparison, and tick modes. ... ok

----------------------------------------------------------------------
Ran 12 tests in 0.148s

OK
```
(All test timings above are **VM** timings; only conductor reruns supply host metrics.)

## Limitations
- Execution wave 1 depends solely on landed prerequisites (`vadapt/window_stream_bank.py` and `vadapt/rtring.py`) on `bridge/integration`. Sibling W8U owners (`w8u-os-contract`, `exact_frame_stream`, and input/action owners) are not imported; their capabilities (`ContractEvidence`, `grant_authenticator`, `grab_fn`, `alloc_pair_fn`, `ungrab_fn`, `output_fn`, and `native_xwd_validator`) are injected for assembly.
- All timings recorded during test execution (`0.118s` / `0.148s`) are VM timings.

## ABSENT
- Merged sibling production owner `w8u-os-contract` is `AUSENTE` on `bridge/integration` during execution wave 1; `vadapt/w8u_credits.py` requires an injected accepted `ContractEvidence` instance and refuses `AUSENTE` or `PREPARED` (`accepted=False`) contracts with `E_BINDING` (no local defaults).
- Host hardware benchmark metrics are `AUSENTE` (VM execution only).
