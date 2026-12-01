# Report: jq2b-j2-capture-receipt / attempt a1

## Source evidence
- Read repository `oguirado/vision-engine` at ref `bridge/integration` (commit `e3da7e8d2007605e8acc6094ffc1c7502c5d92a0`).
- Read bound source files:
  - `vadapt/xfb.py`
  - `vadapt/x11_ramcap.py`
  - `vadapt/ramws.py`
  - `vadapt/rtring.py`
  - `tests/test_xfb.py`
  - `tests/test_fx2_f7_j3_rtring_seqlock_reorder_and_wrap.py`
- Read task instructions and metadata:
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j2-capture-receipt/a1/task.md`
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j2-capture-receipt/a1/task.json`
  - `.wavemind/bridge/inbox/gemini-spark/jq2b-j2-capture-receipt/a1/PROMPT.md`

## Evidence answers
- E0 (request_index 0): `786d52b1d40a081b784dce81dbcf581b24f9171400b1ddd5cdd6f2104b320a05`
- E1 (request_index 1): `"""vadapt.xfb - exact X-framebuffer frames (D11, operator ruling U-DEC-0043 / os-cu-0 U-RUL-0007).`

## Changes
- `vadapt/capture_receipt.py`:
  - Implemented `validate_receipt` with keyword binding for the closed legacy hook receipt.
  - Implemented `PixelDeclaration` layout contract with validation before hashing (`INV-J2-1`).
  - Distinct implementations for `raw_sha256`, `normalized_sha256`, and `pixel_decl_sha256`.
  - Implemented `PublicationEvidence` validation enforcing handle generation, epoch, geometry, and completed publication identity before comparison (`INV-J2-2`).
  - Implemented owned bytes and sequence plus CRC32 revalidation after copying (`INV-J2-3`).
  - Implemented typed BLOCKED returns for unsupported capture and unobserved residency (`INV-J2-4`).
  - Enforced that a `render_index` is never a simulation tick and same-tick distinct commits require an independent publication binding.
  - Implemented external `VersionedMetadata`, inline Holdings command constructors (`pause`, `new_game`), `AdmissionTracker` (advances bookkeeping without simulation mutation on rejection), and `NoPixelPersistenceSpy`.
- `tests/test_jq2b_j2_capture_receipt_implementation.py`:
  - 28 unit tests exercising healthy independent controls and negative contrasts for Gate G J2 2 and invariants INV-J2-1 through INV-J2-4.
  - Negative contrasts covering bool masquerading as int, extra/missing keys, commit_id presence, dimension sign and geometry mismatch, uppercase/malformed hex digests, absent/unbound telemetry, torn reads / CRC corruption, untrusted Chromium crop associations, capturePage without proof, unobserved residency, and pixel persistence attempts.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j2-capture-receipt/a1/result.json`:
  - Canonical result manifest with evidence answers and artifact listing.
- `.wavemind/bridge/outbox/gemini-spark/jq2b-j2-capture-receipt/a1/report.md`:
  - Builder report detailing source evidence, evidence answers, changes, test outputs, limitations, and absent dependencies.

## Test output observed
- Command: `python3 -m unittest tests.test_jq2b_j2_capture_receipt_implementation`
  Output:
  ```
  Ran 28 tests in 0.052s

  OK
  ```
  Result: 28 passed, 0 failures, 0 errors, 0 skipped, 0 expected failures.
- Offline source tests `tests.test_xfb`: 7 tests OK.

## Limitations
- Timings are VM-only and make no claims regarding host capacity or speed.
- Execution is strictly in-RAM (NumPy buffers); no live X server, Godot binary, network, or persistent files utilized.

## ABSENT
- Real Electron brokered publisher is AUSENTE until H2/H3 (correctly returned as typed BLOCKED evidence with code `E_ELECTRON_AUSENTE`).
- Missing publication evidence and mandatory prerequisites correctly treated as AUSENTE (blocks acceptance, never converted to null/zero).
