# Area C trusted Xvfb capture — p1-vc-capture-contract / a1

## Source evidence

- Repository: `oguirado/vision-engine`.
- Requested source ref: `bridge/integration` (explicitly passed to the GitHub connector for file reads).
- Observed live integration commit: `f998fb90cec9b51b2d83991f1843e7d8773607eb`, resolved from `refs/heads/bridge/integration`.
- The inbox task metadata recorded the older producer pin `f8d1d682719e32911f0b47c089a4838877624846`; it was not treated as the live head.
- Source files read through the GitHub connector at `bridge/integration`: `vadapt/multi_x11_ramcap.py` (Git blob `ab59f0a455a939328df5c771f5a398939d089e5c`), `vadapt/window_stream_bank.py` (Git blob `2e7f7f06264c57480605041c93c9a562fefd2734`), and `vadapt/rtring.py` (Git blob `1ab4c6f158bf5a216bfe25705ada75bf2eea1550`). The `vadapt/xfb.py` constant `MAX_SIDE` was also read (blob `b8a92fc11ab27489bcd51447dc96a33c791613c6`).
- GitHub contents reads and all writes specified an explicit branch/ref. The branch `bridge/p1-vc-capture-contract/a1` was created from the live integration commit. No writes to `main` or `bridge/integration`.
- Source-binding nonce copied from the supplied prompt: `PROMPT-ID p1-vc-capture-contract a1 8ec5fc227e8b2bd0`.

## Evidence answers

- **E0 / request_index 0:** SHA-256 of the original exact `vadapt/multi_x11_ramcap.py` content at `bridge/integration`: `bc21e93cd7164ee4db89fb832efb12dbbe6291a76fb8a5181266451f5f16aef5`. Computed from the complete source bytes, not the modified branch or its Git blob SHA.
- **E1 / request_index 1:** original line 63, without newline: `class CropSpec:`.

## Changes

| Granted path | Reason |
| --- | --- |
| `vadapt/multi_x11_ramcap.py` | Remove the unused lazy-import fallback; require registered positive handle generations; validate exact integer request fields before resolution; enforce trusted screen provenance and source geometry; read stable ring evidence into genuinely immutable bytes-backed RGB24; deliver independently sliced, bytes-backed crops to bank callbacks; validate returned FrameRef identity, shape, content, immutability and independent SHA-256. Keep `source.resolve(handle)`, `bank.admit(requests)`, `bank.publish(spec, image)` and stable reasons. |
| `tests/test_p1_vc_capture_contract_unit.py` | 17 focused offline unittest methods with independent struct/zlib RGB24 ring fixtures and literal row-slice/hashlib oracles; check positive controls, preserved sibling outputs, source/publication counts, exact integer refusals, identity, geometry/epoch, absent/lapped/torn/CRC, invalid receipt, transactional quota, and release of real owned buffers. |
| `docs/spec/p1_vc_capture_contract.md` | Define ordered public fields, source and bank entry points, wire layout, proof obligations, refusal semantics, producer pins, TARGET and AUSENTE evidence. |
| `.wavemind/bridge/outbox/chatgpt/p1-vc-capture-contract/a1/report.md` | This source/evidence/change/test/limitation record. |
| `.wavemind/bridge/outbox/chatgpt/p1-vc-capture-contract/a1/result.json` | Machine-readable bridge result, identifiers, source-binding nonce and evidence requests. |

No other repository paths were intentionally written; in particular no `visioncore`, inbox, ledger, other outbox or held producer file was changed.

## Test output observed

The exact gate command was run after a green baseline and after restoring the production source from the mutation campaign:

```text
$ python3 -m unittest tests.test_p1_vc_capture_contract_unit
.................
----------------------------------------------------------------------
Ran 17 tests in 0.047s

OK
```

Environment: local Python 3.13.5 / NumPy 2.3.5 VM. The capture production file and focused unit-test file were transferred from the branch and each verified against the corresponding exact Git blob, respectively `605fd489514f0b983dd5ec55dc54a844cb54c1d4` and `9cea4068fe7e8991f93ed4df170a4e8eb792183b`. The VM mirrors only the *read-only producer boundaries* required to import this exact capture module: the published Handle/StreamToken/FrameRef/Drop records, the exact rtring v2 constants and offset formulas, and the published `xfb.MAX_SIDE`. Those local boundary mirrors must not be confused with running all full producer modules or proving host integration. Tests execute actual `capture_many`, `MemoryStreamBank` and `_read_owned` production logic from the committed file.

### Mutation evidence

The green control preceded each bounded mutant process; after each one the production file was restored byte-for-byte. **Denominator: 11 targeted mutants; killed: 10; survived: 0; equivalent: 1; invalid: 0.** The equivalent is the isolated weakening of only the first lapped-window guard; the unchanged post-copy guard still rejects the requested index. Weakening *both* guards fails with an unexpected publication and incorrect drop.

| Mutant | Result | Distinguishing assertion/test |
| --- | --- | --- |
| M01 allow generation 0 | KILLED | `test_wrong_target_and_unregistered_zero_generation` |
| M02 allow wrong target kind | KILLED | `test_wrong_target_and_unregistered_zero_generation` |
| M03 bypass trusted source identity | KILLED | `test_wrong_target_and_unregistered_zero_generation` (also covered by explicit identity test) |
| M04 skip CRC protection | KILLED | `test_odd_seqlock_and_bad_crc_are_torn` |
| M05 skip transactional quota | KILLED | `test_quota_is_transactional_before_any_publication` and `test_failed_new_quota_does_not_touch_existing_reservation` |
| M06 return mutable pixel evidence | KILLED | `test_close_releases_actual_owned_ring_and_keeps_frame` |
| M07 ignore receipt digest | KILLED | `test_invalid_bank_receipts_mint_no_frames` |
| M08 accept bool as integer | KILLED | `test_crop_coordinates_are_integer_positive_and_in_bounds` |
| M09 weaken early lapped guard only | EQUIVALENT | The unchanged second `>= slots` guard rejects at the same exact retention limit |
| M10 weaken both lapped guards | KILLED | `test_absent_lapped_and_invalid_slot_indices` with head=8, requested=5, slots=2; wrongly publishes a lapped frame |
| M11 make bank input reversibly read-only | KILLED | `test_positive_independent_immutable_crops_and_hashes` rejects `image.setflags(write=True)` capability |

The production file was restored to Git blob `605fd489514f0b983dd5ec55dc54a844cb54c1d4`; the post-mutant exact gate again reported 17 tests / OK.

## Limitations

- **VM:** Direct production capture logic was exercised against precise local mirrors of producer record constructors/constants. This is not a claim that the full `bridge/integration` checkout was executed in the VM, nor an assertion that a PR CI job has already passed.
- **TARGET:** four 640×360 windows, at most four perception groups, one or two negotiated retained frames. No host timing is inferred from VM operation counts, buffer sizes or runtimes.
- The source is operator-injected trusted ring bytes; these tests neither open an X server nor make real native, network or disk-frame captures. Python's bounded seqlock/CRC reader does not establish hardware acquire/release fencing.
- Any PR is a collection vehicle, not conductor-host acceptance; the conductor's own acceptance gate remains authoritative.
- An arbitrary injected bank has no generic rollback interface if *its own* `publish` implementation returns a false receipt. The capture caller refuses the resulting `FrameRef` as `bank_invalid_receipt`; no guarantee is claimed about side effects inside a malicious injected bank.

## ABSENT

- Real-host Xvfb and multi-process acquisition timing, latency, throughput, memory residency, and native fencing: **AUSENTE**.
- Full-repository acceptance on the conductor host: **AUSENTE**; local VM result is not host proof.
- External `PRODUCTION_DEFECT` in held files: none independently established, so no speculative defect or fallback is reported.

## CI evidence

- Pull request: https://github.com/oguirado/vision-engine/pull/296 (head `63c62dba437a2faee1190e0103f00a1bde0e5c36` at the observed initial run; base `91d3e9f24a88e65e6fd52ac065359436725639b7`).
- Workflow: `bridge-gate`, run number `25`, run URL https://github.com/oguirado/vision-engine/actions/runs/39589003396, API ID `39589003396`.
- GitHub Actions connector observation: `status=completed`, `conclusion=success`.
- Job `gate` ID `119184954800`: `status=completed`, `conclusion=success`; the step named `Run the task acceptance gate` concluded `success`. This is GitHub Actions evidence on the PR checkout, not an invented local test result.
- The GitHub connector returned workflow/job metadata but not the textual last lines of the job log: the job-log endpoint is not exposed as a permitted fetch, and the run-log download yielded no readable content. **Log tail: AUSENTE** (not fabricated).
- A subsequent edit to this report can trigger a *new* workflow run. The successful run above is a precisely pinned observation, not an assertion about later head commits. The conductor host gate remains authoritative.
