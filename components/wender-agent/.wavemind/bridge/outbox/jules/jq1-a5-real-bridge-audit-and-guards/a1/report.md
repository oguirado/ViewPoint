# Report: RealVisionEngine RAM-only Audit and Guards Test Suite

## Source evidence
- Requested ref: `bridge/integration`
- Observed commit: `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`
- Evidence binding: `PROMPT-ID jq1-a5-real-bridge-audit-and-guards a1 525bca02a2185fe9`

## Evidence answers
- E0 (request_index 0): `adbb78a6765c8f05067fe0891599895d15fe5336636e6db66c92674e53d54440`
- E1 (request_index 1): `    if event in {"os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.link", "os.symlink"}:`
- E2 (request_index 2): `        if any(buf[:2] != buffers[0][:2] for buf in buffers):`

## Changes
- `tests/test_jq1_a5_real_bridge_audit_and_guards.py`:
  Created unit tests targeting `RealVisionEngine` RAM-only child audit boundaries and guards without importing engine modules or processing real frames.
  - Extracted `ram_only` function and `sys.addaudithook` registration from `_WORKER` using standard library `ast`.
  - Tested child process audit hooks for forbidden filesystem mutation events (`os.mkdir`, `os.remove`, `os.rmdir`, `os.rename`, `os.link`, `os.symlink`) and write open flags (`O_WRONLY`, `O_RDWR`, `O_CREAT`, `O_TRUNC`, `O_APPEND`), verifying `RuntimeError("STORAGE LAW...")`.
  - Tested allowed read-only open audit event (`O_RDONLY`), ensuring the harness succeeds.
  - Tested constructor partial checkouts via `Path.is_file` mocks, asserting `FileNotFoundError` in both missing file permutation orders.
  - Tested process status diagnostic handling by mocking `subprocess.run` to return a nonzero returncode with stderr text and asserting `_run` raises `RuntimeError` carrying the diagnostic message.

## Test output observed
VM timing: VM.
```
.......
----------------------------------------------------------------------
Ran 7 tests in 0.249s

OK
```

## Limitations
None.

## ABSENT
None.
