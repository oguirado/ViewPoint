# vqa-v2-fl-dutycycle / attempt a1

## Source evidence

PROMPT-ID vqa-v2-fl-dutycycle a1 a88b7c5289c289df

Repository: `oguirado/vision-engine`. Requested source ref: `bridge/integration`.
Observed and pinned commit: `f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d`.
Writer branch: `bridge/vqa-v2-fl-dutycycle/a1`; collection target: `bridge/integration`.

Before any repository write, this session verified that the GitHub connector exposed explicit-ref file reads, branch creation from a commit SHA, per-file create/update calls with an explicit branch, and pull-request creation with explicit head and base branches. `github_fetch_commit` resolved `bridge/integration` to the commit above. The task card and metadata were read first, followed by all seven bound sources, using `github_fetch_file` with `ref=bridge/integration` on every read. These same nine files were then fetched at the pinned commit; every Git blob SHA matched the corresponding branch-ref read.

Files actually read, linked to the pinned commit:

- [.wavemind/bridge/inbox/chatgpt/vqa-v2-fl-dutycycle/a1/task.md](https://github.com/oguirado/vision-engine/blob/f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d/.wavemind/bridge/inbox/chatgpt/vqa-v2-fl-dutycycle/a1/task.md)
- [.wavemind/bridge/inbox/chatgpt/vqa-v2-fl-dutycycle/a1/task.json](https://github.com/oguirado/vision-engine/blob/f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d/.wavemind/bridge/inbox/chatgpt/vqa-v2-fl-dutycycle/a1/task.json)
- [eval/v2x/README.md](https://github.com/oguirado/vision-engine/blob/f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d/eval/v2x/README.md)
- [eval/v2x/fl_majority.py](https://github.com/oguirado/vision-engine/blob/f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d/eval/v2x/fl_majority.py)
- [eval/v2x/fl_early3.py](https://github.com/oguirado/vision-engine/blob/f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d/eval/v2x/fl_early3.py)
- [eval/v2x/fl_hyst2.py](https://github.com/oguirado/vision-engine/blob/f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d/eval/v2x/fl_hyst2.py)
- [tests/test_v2x_fl_early3.py](https://github.com/oguirado/vision-engine/blob/f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d/tests/test_v2x_fl_early3.py)
- [tests/test_v2x_fl_majority.py](https://github.com/oguirado/vision-engine/blob/f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d/tests/test_v2x_fl_majority.py)
- [eval/v2proto_flicker.py](https://github.com/oguirado/vision-engine/blob/f77805e4cab14f80a5ef32fbe2fe2ebb1f684d4d/eval/v2proto_flicker.py)

The metadata records the earlier dispatch source commit `d1977e058bc07062883c67630019164fd03a229c`. This is distinct from the commit actually resolved in this session. The user's explicit `bridge/integration` instruction was followed; the result records the observed commit rather than copying the historical metadata value. No objective or exclusive-write-path conflict was found.

For exact-byte evidence, `eval/v2x/fl_early3.py` was also fetched with `encoding=base64` at `bridge/integration`. Its decoded bytes matched the pinned-commit copy. Python recomputed the Git blob SHA-1 of all seven decoded source snapshots before validation. All seven source snapshots remained byte-identical afterward. No default-branch reads or assumptions about a VM clone were used.

The connector confirmed branch creation from the pinned commit. The tracker and regression test files were each committed separately and read back exactly from `bridge/vqa-v2-fl-dutycycle/a1`:

- `eval/v2x/fl_dutycycle.py`: commit `4e1789f90179e360fab63c7fc6602ea977c07bb7`.
- `tests/test_v2x_fl_dutycycle.py`: commit `054a51b42e34e4a09b473c5eb17946d69ba915ce`.

## Evidence answers

### E0 (request_index 0)

SHA-256 of the exact bytes of `eval/v2x/fl_early3.py` at `bridge/integration`, computed with Python `hashlib.sha256` from the decoded connector response:

```text
4ded5dc224659e90b121b4f4fb30e185363e501dc75599c0a543f6dd14b3e296
```

### E1 (request_index 1)

Verbatim line 1 of `eval/v2x/fl_majority.py` at `bridge/integration`, excluding the line terminator:

```text
"""Per-tile FLICKER tracker variant using majority vote over 5-toggle windows.
```

## Changes

| File | Change and reason |
|---|---|
| `eval/v2x/fl_dutycycle.py` | Adds the `FlickerTracker(n_tiles, max_half=64)` variant, independent same-phase run comparisons, early acquisition, sparse frame-indexed toggle history, two-run Schmitt release, hard third-hash/stall resets, and integer `OPS` / `reset_ops`. Inputs retain S2 uint64 values and Morton positions; outputs are fresh integer arrays. |
| `tests/test_v2x_fl_dutycycle.py` | Adds 21 deterministic RAM-only regression tests covering the documented misses, shared-input reference latency comparisons, jitter, nonperiodic and three-hash sequences, isolated changes, hysteresis, resets, rounding/clipping, eight-record eviction, frame-slot and full frame-counter wrap, partial initial runs, tile independence, input preservation, and OPS/API validation. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v2-fl-dutycycle/a1/result.json` | Supplies the exact task identifiers, nonce, observed MCP source binding, both evidence answers, all four artifact paths with null sha256 fields, and the required collection signal. Serialized as one JSON line without a trailing newline. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v2-fl-dutycycle/a1/report.md` | Records the source evidence, implementation decisions, all observed test output, and limits of this collection. |

The ring retains at most eight toggle records per tile. Its logical frame address space is the smallest power of two at least `8 * (2 * max_half)` (1024 slots at the default setting), and the slot is exactly `frame_idx & (capacity - 1)`. Storage is sparse, so only the retained events occupy entries. Residency uses modular frame age; the ninth resident event evicts the oldest. A logical address space of only eight slots would alias valid toggles spaced eight frames apart and lose the requested history.

Each record contains the toggle frame, outgoing and incoming uint64 hash values, and the completed run length. The current run is compared with the run two toggles earlier. Acquisition therefore accepts asymmetric A/B/A lengths on the third toggle. After acquisition, a single mismatched completed run retains the claim, a matching run clears the mismatch streak, and the second consecutive mismatch releases it. Third hashes and runs exceeding `2 * max_half` reset immediately. An invalid held run remains marked until its next toggle so its tail cannot become fresh evidence.

FLICKER is emitted only on toggle frames; held frames always emit UNCHANGED and half period zero. Claimed half periods use the latest two completed phase lengths, rounded with ties up and clipped to `1..max_half`, including the first mismatched run retained by the dead band.

## Test output observed

Validation ran in the VM using the connector-fetched source snapshots, Python 3.12.14, and NumPy 2.3.5. Test inputs are seeded uint64 hash sequences constructed only in RAM. No image, luma, pixel buffer, or binary fixture was written to disk. `PYTHONDONTWRITEBYTECODE=1` disabled bytecode-file creation.

Requested command (the environment variable does not change the unittest selection):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_v2x_fl_dutycycle tests.test_v2x_fl_early3 tests.test_v2x_fl_majority
```

### VM run 1: original 19 new tests

Exit code: 0. Raw output below; the duration is VM timing only.

```text
....................x................x.......
----------------------------------------------------------------------
Ran 45 tests in 0.299s

OK (expected failures=2)
```

Review then added two targeted boundary tests for a partial initial phase and full modular frame-counter wrap, and tightened exact stall-recovery latency.

### VM run 2: final 21 new tests

Exit code: 0. Raw output below; the duration is VM timing only.

```text
......................x................x.......
----------------------------------------------------------------------
Ran 47 tests in 0.295s

OK (expected failures=2)
```

Both runs passed. The two expected failures belong to the unchanged reference suites:

- `TestFlickerTrackerEarly3.test_asymmetric_duty_cycle_large_difference_limitation`.
- `TestFlickerTrackerMajority.test_limitation_60fps_30_frame_blink_in_120_frame_scene`.

No unexpected test failure or test-command error was observed. The expected failures are preserved and are not counted as evidence that those reference limitations were fixed.

Observed first-claim frame indices on identical seeded RAM inputs (zero-based frame numbering; `none` means no claim within that scene):

| Phase lengths | Scene frames | fl_dutycycle | fl_early3 | fl_majority |
|---|---:|---:|---:|---:|
| 30 / 30 | 120 | 90 (toggle 3) | 90 | none |
| 18 / 42 | 120 | 78 (toggle 3) | none | none |
| 42 / 18 | 120 | 102 (toggle 3) | none | none |
| 30 / 30 | 181 | 90 | 90 | 150 |

The asymmetric 360-frame sequences also declare in this variant and remain unclaimed in both references. These are logical frame/toggle latencies, not wall-clock performance estimates. The final gate additionally verifies full frame-counter wrap produces the same outputs as an unshifted tracker.

## Limitations

- This is a Python research variant with stdlib and NumPy only. Host performance, host frame budgets, and acceptance are determined by the orchestrator; no host performance result is claimed.
- Validation used the specified unittest gate in an isolated VM staging directory populated from the connector, not a full repository checkout or a sealed-scene evaluation run.
- Three-toggle acquisition uses the observed initial phase as a candidate: A has repeated in an A/B/A suffix while B has one completed-run reference. A partial initial A can postpone acquisition to the fourth toggle; the final tests pin this behavior.
- The sparse logical ring has a larger frame address capacity than its eight retained events to satisfy absolute-frame indexing without collisions. It does not allocate a dense history proportional to that capacity.
- Same-phase tolerance means the literal difference from the previous same-phase run is at most one frame. Larger differences enter the specified run-based dead band after acquisition.
- A repeated three-hash sequence never declares in the tested fixtures. If a new third hash arrives after an established two-hash cycle, the claim is reset on that arrival; future values are not inferred.
- This pull request is a collection deliverable. It does not certify orchestrator acceptance.

## ABSENT

No requested source file or evidence answer is ABSENT.

Host performance results, sealed-scene results, and the orchestrator's acceptance decision were not available or established in this session.
