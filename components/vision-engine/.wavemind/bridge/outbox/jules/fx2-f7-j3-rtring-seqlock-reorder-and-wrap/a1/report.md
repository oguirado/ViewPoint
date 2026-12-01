# Report for task fx2-f7-j3-rtring-seqlock-reorder-and-wrap (attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f4cf3965493a052afbb7b704f94e531c98b84d30`
- PROMPT-ID nonce: `PROMPT-ID fx2-f7-j3-rtring-seqlock-reorder-and-wrap a1 0022b20608bbcacd`
- Read source files at commit `f4cf3965493a052afbb7b704f94e531c98b84d30`:
  - `vadapt/rtring.py`
  - `tests/test_adv_rtring_stale_seq.py`
  - `tests/test_rt1_ring.py`
  - `tests/test_rtring_props.py`
  - `docs/spec/RAM_RING_AND_WORKSPACE_SPEC.md`

## Evidence answers
- E0 (request_index 0): `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`
- E1 (request_index 1): `"""RT1-L1 RAM frame ring: SPSC ring of rgb24 frames in ONE file inside a RamWorkspace (STORAGE LAW).`

## Changes
- Created `tests/test_fx2_f7_j3_rtring_seqlock_reorder_and_wrap.py`:
  - Implemented unit tests for `RingReader` seqlock reordering, finite stale-observation prefix recovery, stable different-render-index controls, slot reuse across ring laps with exact delivery/overrun/torn/gap accounting, and combined callback-time overwrite with CRC corruption and recovery.
  - Decorated demonstrated missing behavior (F-02 stale sequence load reordering) with `@unittest.expectedFailure` and owner `fx2-f7-rtring-ramws-retry-and-release`.
  - Used `StructWrapper` and buffer-protocol enabled view helpers (`__buffer__`) to intercept sequence loads without memory protocol errors.
  - Guaranteed explicit release of all NumPy array views before mapping and workspace teardown.

## Test output observed
- Ran acceptance gate in VM:
  `python3 -m unittest tests.test_fx2_f7_j3_rtring_seqlock_reorder_and_wrap`
- VM Timing: 0.006s - 0.010s
- Outcome: 6 tests total (4 passed, 2 expected failures).
```text
.xx...
----------------------------------------------------------------------
Ran 6 tests in 0.006s

OK (expected failures=2)
```

## Limitations
- F-02 stale sequence load reordering tests fail on the current production Python RingReader as expected due to missing memory fence primitives on ARM architectures, marked as expected failure for owner `fx2-f7-rtring-ramws-retry-and-release`.

## ABSENT
- None.
