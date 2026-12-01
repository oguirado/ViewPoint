# Report for Task vqa-v1-adv-rtring-stale (attempt a1)

## Source evidence
- Requested Ref: `bridge/integration`
- Observed Commit: `e17229746fee536408a92a8d04af1c94dd3fe5a0`
- Bound source files read:
  - `vadapt/rtring.py`
  - `tests/test_rtring_props.py`
  - `tests/test_rt1_ring.py`
  - `docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md`
- Nonce: `8ff15e16c52eb1e6`
- PROMPT-ID: `PROMPT-ID vqa-v1-adv-rtring-stale a1 8ff15e16c52eb1e6`

## Evidence answers
- E0 (request_index 0): `    def _try(self, r, retries):`
- E1 (request_index 1): `a2e148a6ab2e5a17d761eefddf7098410eb3da9a3558fb0ccc461d8ad98f9ebd`

## Changes
- `tests/test_adv_rtring_stale_seq.py`: Implemented deterministic model tests for F-02 defect and system guarantees.
  - `test_f02_stale_second_seq_load_reordering_lapped`: Models the Python reader fence reordering defect F-02 when `render_index > r` by wrapping mapping in `StaleSeqView` and scripting a stale sequence read during write in flight. Marked `@unittest.expectedFailure` with F-02 in docstring.
  - `test_f02_stale_second_seq_load_reordering_absent`: Models F-02 when `render_index < r` with a stale sequence read. Marked `@unittest.expectedFailure` with F-02 in docstring.
  - `test_guarantee_crc_mismatch_never_returned_as_frame`: Verifies that payload CRC mismatch on `ri == r` is never delivered as a valid frame and is flagged as torn (passing test).
  - `test_guarantee_frame_valid_turns_false_after_later_commit`: Verifies that `Frame.valid()` flips to `False` once a producer overwrites the slot with a later commit (passing test).
- `.wavemind/bridge/outbox/jules/vqa-v1-adv-rtring-stale/a1/result.json`: Bridge task result deliverable.
- `.wavemind/bridge/outbox/jules/vqa-v1-adv-rtring-stale/a1/report.md`: Bridge task execution report.

## Test output observed
Command executed:
`python3 -m unittest tests.test_adv_rtring_stale_seq tests.test_rtring_props tests.test_rt1_ring`

Output observed in VM:
```text
 xxdrop render_index 0 (torn)
.ring closed with live numpy views; unmap deferred to GC
.........ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
..ring closed with live numpy views; file and quota kept until they drop
.drop render_index 0 (torn)
.drop render_index 0 (torn)
.......drop render_index 0 (torn)
....4K acquire median ms 9.7566
....drop render_index 3 (torn)
..
----------------------------------------------------------------------
Ran 33 tests in 52.716s

OK (expected failures=2)
```

## Limitations
- Performance and timings are measured inside a virtual machine (VM) sandbox environment.
- Hardware-level ARM64 memory reordering (stlr/ldar) is simulated deterministically via `StaleSeqView` single-threaded memory view proxy rather than multithreaded non-deterministic hardware execution.

## ABSENT
- Hardware atomic memory barrier primitives in Python `vadapt/rtring.py` are `ABSENT`.
- Non-rgb24 frame layout support in `rtring.py` is `ABSENT`.
