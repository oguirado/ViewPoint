# Report: os-f-w8-3-12-harvest-identity-tests (a1)

## Source evidence
- Source ref: `bridge/integration`
- Observed commit: `69f02c5b0745eac7d14ddf54f78ee702fe45502d`
- How read: `git clone` / VM environment

## Evidence answers
- E0 (request_index 0): `36c7458c4480725be5b856297b4f84271bc634a12bef6bcb39aea3d98eb9b6eb` (`src/workerbridge/json.go`)
- E1 (request_index 1): `f653f79596b36d1d4594c1ab1d21452298e297d0a5623eab225b6b55356d2b66` (`src/workerbridge/codec.go`)

## Changes
1. `contracts/w8evidence/identitytests/w8_repro_carrier.py`:
   - Created Python consumer contract carrier module for harvest and aggregator identity.
   - Implemented strict canonical integer-JSON encoding (no floats, strict duplicate key rejection, sorted keys, strict control-character escapes).
   - Implemented `w8-repro-v1` hash computation framing: domain literal `"w8-repro-v1"` (11 UTF-8 bytes), 8-byte big-endian unsigned length prefix, and canonical integer-JSON identity bytes.
   - Implemented `ObservationStore` tracking append-only set union, exact byte hit merging, unkeyed pending observations for missing identity, and strict provenance bindings.
2. `contracts/w8evidence/identitytests/vectors.json`:
   - Created portable test vectors for valid canonical identity structures and key reordering invariance.
3. `contracts/w8evidence/identitytests/test_harvest_identity.py`:
   - Created pytest unit test suite covering:
     - Vector verification.
     - Positive controls: permutation and redelivery invariance, volatile provenance retaining repro identity, exact byte hit merging.
     - Must-FAIL controls: floats rejected, duplicate keys rejected, unknown/missing keys rejected, reordered frames producing different hashes, lost failed attempts, early ACK, stale origin, missing cost, changed-body replay.
     - Forced hash collision handling.
     - Temporary directory and socket path constraints (`/tmp/w8*` <= 100 bytes).

## Test output observed
```
env -u OS_CU_TEST env PYTHONPATH=.:/home/jules/.local/share/pipx/venvs/pytest/lib/python3.12/site-packages python3 -m pytest -q contracts/w8evidence/identitytests
...............                                                          [100%]
15 passed in 0.06s
```

## Limitations
None.

## ABSENT
None.
