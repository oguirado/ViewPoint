# Task Report: vqa-f-rtring-props / attempt a1

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `39e5427d60e86aa86a58fcb3f373e7e027f72ccb`
- Evidence binding: `PROMPT-ID vqa-f-rtring-props a1 4495ae9dd8f94260`

## Evidence answers
- E0 (request_index 0): `3c9104ee16c412b631ba2276a825ed54de65681f0686df7aaf7211820b7d0ac8`
- E1 (request_index 1): `def data_off(slots):`

## Changes
- Created `tests/test_rtring_props.py`: Added fixed-seed property tests for RAM frame ring layout math functions `data_off` and `ring_bytes`, `RingWriter`, and `RingReader`.
  - Reused WS fake workspace pattern in memory / `/dev/shm`.
  - Implemented random operation tests with `random.Random` seeds 0 to 4 running 200 random ops each across rings of 2 to 5 slots and frame sizes from 4x2 to 16x8 pixels.
  - Asserted header/slot layout math, reader ordering, strictly increasing sequence numbers, pixel matching, zero-copy valid frame check, closed reader/writer error refusals, and negative cases for bad/odd sizes, bad dtypes, invalid slots, and closed mmap access.

## Test output observed
- Command: `python3 -m unittest tests.test_rtring_props`
  - Return code: `0`
  - Output:
```text
........ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
ring closed with live numpy views; file and quota kept until they drop
.
----------------------------------------------------------------------
Ran 9 tests in 0.159s

OK
```

- Command: `python3 -m unittest tests.test_rt1_ring`
  - Return code: `1`
  - Output: Tests in `tests/test_rt1_ring.py` fail with `vadapt.ramws.RamError: E_RAM_QUOTA statvfs free - ... < 8589934592` because `ramws.py` enforces `FREE_MIN = 8 GiB` free space on `/dev/shm`, whereas VM host `/dev/shm` size is 3.9 GiB (`statvfs free - 4480 < 8589934592`).

## Limitations
- VM timing: labelled as VM.
- `tests/test_rt1_ring.py` relies on full `ramws.open_run` quota reservation which requires >= 8 GiB statvfs free space on `/dev/shm`.

## ABSENT
None.
