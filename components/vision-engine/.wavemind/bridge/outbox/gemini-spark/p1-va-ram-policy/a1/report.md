# Worker Report: p1-va-ram-policy / attempt a1

## Source evidence

All task metadata and bound source files were read from repository `oguirado/vision-engine` at explicit ref `bridge/integration` via the connected custom GitHub MCP server (`get_file_contents`, `list_commits`, and `get_commit`), and byte-verified against the Git blob SHA-1 digests reported by `get_file_contents` (`[MEASURED]`):
- **PROMPT-ID**: `PROMPT-ID p1-va-ram-policy a1 d462815b282ac0f2`
- **Requested ref**: `bridge/integration`
- **Observed commit on `bridge/integration`**: `f998fb90cec9b51b2d83991f1843e7d8773607eb` (dispatch commit `ddf2d31688ad9d4b81b8fd8d23b7594658a8cc76`; `task.json` `observed_source_commit`: `7941c5bb7d770cfad3ba389f8c8a12e160aac268`)
- **Task card & metadata read at `bridge/integration`**:
  - `.wavemind/bridge/inbox/gemini-spark/p1-va-ram-policy/a1/task.md` (blob `0220ded02ddb581b240e8dffa9538c87d5b07262`)
  - `.wavemind/bridge/inbox/gemini-spark/p1-va-ram-policy/a1/task.json` (blob `707914141526d30e663f1dadded41f66af19c326`)
- **Bound source files read and byte-verified at `bridge/integration`**:
  - `vadapt/ramws.py` (blob `fc04e3a94a2e1666766b813db50e0d26304bd48c`, 25244 bytes, SHA-256 `09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559`)
  - `vadapt/window_stream_bank.py` (blob `2e7f7f06264c57480605041c93c9a562fefd2734`, 19537 bytes, SHA-256 `82a4ecb9ad62affc98d9df49bfbc267d32fe910c8bbd2d9780c9e895486f958f`)
  - `vadapt/w8u_memory.py` (blob `8f3eab64d7d6e907be15241e9d542c5d5d639a73`, 87894 bytes, SHA-256 `72a44e2f3193bc594b6e3cab78760227a239843a8a9e8175714b2b06e69c4c00`)
- **Techniques & Lessons (`[CITED]`)**:
  - Affine ownership (track borrows and refuse premature purge): `/home/OPERATOR/Documentos/Papers_Software/Catalogo_Software.md` line 10527 (`[CITED]`).
  - Zero-copy discipline (keep borrowed storage distinct from immutable owned snapshots): `/home/OPERATOR/Documentos/Papers_Software/Catalogo_Software.md` line 12711 (`[CITED]`).
  - Generational lifetime (reject stale or unissued root identities): `/home/OPERATOR/Documentos/PapersVideojuegos/Catalogo_Videojuegos.md` line 131 (`[CITED]`).
  - Independent literal byte/hash oracles, exact refusal assertions, consumer signature binding, and pre-mutant healthy behavior gate: `/home/OPERATOR/Música/TeamWork_Antigravity2/campaigns/visual-qa-0/v12p/mesh_proto1/LESSONS_DIGEST.md` line 24 (`[CITED]`).

## Evidence answers

- **E0 (`request_index: 0`)**: `09b857162f058df15664bed102aea7a44e763625939c94508c063f19da508559`
- **E1 (`request_index: 1`)**: `class RamError(Exception):`
- **E2 (`request_index: 2`)**: `82a4ecb9ad62affc98d9df49bfbc267d32fe910c8bbd2d9780c9e895486f958f`
- **E3 (`request_index: 3`)**: `class StreamError(ValueError):`
- **E4 (`request_index: 4`)**: `72a44e2f3193bc594b6e3cab78760227a239843a8a9e8175714b2b06e69c4c00`
- **E5 (`request_index: 5`)**: `class W8UMemoryError(ramws.RamError):`
- **E6 (`request_index: 6`)**: `def open_run(campaign, run_id, quota_bytes=RUN_DEFAULT, *, tool, root=ROOT, statvfs=os.statvfs, share_with_uid=None, share_group=None):`
- **E7 (`request_index: 7`)**: `ROOT = "/dev/shm/vqa-ramws"`
- **E8 (`request_index: 8`)**: `    def __init__(self, code, msg=""):`
- **E9 (`request_index: 9`)**: `    def reserve(self, n):`
- **E10 (`request_index: 10`)**: `    def receipt(self):`
- **E11 (`request_index: 11`)**: `    def close(self):`
- **E12 (`request_index: 12`)**: `    def path(self, rel):`
- **E13 (`request_index: 13`)**: `    def release(self, p):`
- **E14 (`request_index: 14`)**: `def check_disk(dir, allow=("kept_frames", "fail_evidence"), since=None):`
- **E15 (`request_index: 15`)**: `class QuotaError(StreamError):`
- **E16 (`request_index: 16`)**: `class StaleStreamError(StreamError):`
- **E17 (`request_index: 17`)**: `        raise StreamError("stream handles must be unique and in canonical order")`
- **E18 (`request_index: 18`)**: `            raise QuotaError("ring_bytes exceeds StreamSpec.quota_bytes")`
- **E19 (`request_index: 19`)**: `            raise StaleStreamError("closed generation or stale geometry epoch")`
- **E20 (`request_index: 20`)**: `            raise QuotaError("transaction exceeds remaining shared quota")`
- **E21 (`request_index: 21`)**: `                raise StreamError("source must be exact uint8 HxWx3 RGB24")`
- **E22 (`request_index: 22`)**: `                raise StreamError("frame_seq must increase monotonically per stream")`
- **E23 (`request_index: 23`)**: `    def __init__(self, code, msg="", detail=None):`
- **E24 (`request_index: 24`)**: `def project_receipt(`

## Changes

1. **`vadapt/proto1_ram_policy.py`**:
   - Built and documented the production Area B RAM provenance and borrowed-view lifetime policy module (`PUBLIC_SIGNATURES`, `__all__`).
   - Implemented `RamPolicyError` (deriving from `w8u_memory.W8UMemoryError` and `ramws.RamError`) and `translate_storage_error` mapping native `ramws.RamError` (`E_RAM_NOT_TMPFS`, `E_RAM_ESCAPE`, `E_RAM_LOCKED`, `E_RAM_SHARE`) to `E_ROOT`, `window_stream_bank.QuotaError` and `RamError("E_RAM_QUOTA")` to `E_RAM_QUOTA`, `StaleStreamError` to `E_BINDING`, and `StreamError` geometry/sequence/torn errors to `E_GEOMETRY` / `E_SEQ` / `E_TORN` / `E_BINDING`.
   - Implemented `FrameIdentity(frame_seq, width, height, rgb24_sha256, binding_sha256)`, `BoundFrameReference(run_id, target_handle, epoch, identity)`, `join_bound_references` (forbidding nearest-timestamp and positional list zipping), `validate_closed_seat_record`, `validate_metadata_no_pixels`, and `MeasurementRecord` (enforcing `None` + reason for unknown/AUSENTE measurements, never `0`).
   - Implemented `BStorageRamPolicyAdapter`, `_ManagedRingStorage`, and `BorrowedFrameView` backed by real `ramws.RamWorkspace` (`open_run`, `reserve`, `path`, `release`, `receipt`, `close`) and real `window_stream_bank.WindowStreamBank` (`open`, `open_many`, `resize`, `publish`, `read`, `close`, `retry_cleanup`, `reserved_bytes`) without direct counter mutation.
   - Implemented `PersistenceWriteSpy` (intercepting `builtins.open`, `os.open`, `io.open`, `io.FileIO`, `pathlib.Path.open`, `pathlib.Path.write_bytes`, `pathlib.Path.write_text`, `numpy.save`, `numpy.savez`, `numpy.savez_compressed`, `numpy.savetxt`) and `install_irreversible_persistence_audit_hook` + `run_in_isolated_audit_process` (running CPython `sys.addaudithook` in a forked child process so global irreversible hooks remain isolated).

2. **`tests/test_p1_va_ram_policy_unit.py`**:
   - Implemented 9 behavioral unit tests (`TestP1VaRamPolicyBehavior`) and 1 semantic mutation suite driver test (`TestP1VaRamPolicySemanticMutants`) covering positive controls, must-FAIL controls, independent handwritten RGB24 and `rtring` byte/hash oracles, write-spy entry points, isolated audit process execution, and 16 semantic mutants.

3. **`.wavemind/bridge/outbox/gemini-spark/p1-va-ram-policy/a1/result.json`** and **`.wavemind/bridge/outbox/gemini-spark/p1-va-ram-policy/a1/report.md`**:
   - Recorded task result JSON and engineering report.

## Test output observed

Exact gate command executed in the VM (`[MEASURED]` in VM; VM timing is not host timing):
```
$ python3 -m unittest tests.test_p1_va_ram_policy_unit
..........
----------------------------------------------------------------------
Ran 10 tests in 8.124s

OK
```

Verbose gate output (`[MEASURED]` in VM):
```
$ python3 -m unittest -v tests.test_p1_va_ram_policy_unit
test_close_with_retained_view_holds_obligation_until_actual_release (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicyBehavior.test_close_with_retained_view_holds_obligation_until_actual_release) ... ok
test_code_hygiene_offline_imports_and_no_disk_frames (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicyBehavior.test_code_hygiene_offline_imports_and_no_disk_frames) ... ok
test_frame_identity_seq_binding_join_seat_schema_no_pixels_and_unknown_measurements (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicyBehavior.test_frame_identity_seq_binding_join_seat_schema_no_pixels_and_unknown_measurements) ... ok
test_must_fail_file_backed_or_unproven_root_and_generational_lifetime_e_root (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicyBehavior.test_must_fail_file_backed_or_unproven_root_and_generational_lifetime_e_root) ... ok
test_must_fail_purge_with_borrowed_view_and_fabricated_cleanup (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicyBehavior.test_must_fail_purge_with_borrowed_view_and_fabricated_cleanup) ... ok
test_must_fail_reservation_shortage_and_over_reservation_e_ram_quota (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicyBehavior.test_must_fail_reservation_shortage_and_over_reservation_e_ram_quota) ... ok
test_must_fail_write_attempts_spy_and_isolated_process_audit_hook (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicyBehavior.test_must_fail_write_attempts_spy_and_isolated_process_audit_hook) ... ok
test_positive_control_real_bank_workspace_and_borrow_release_close_witnesses (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicyBehavior.test_positive_control_real_bank_workspace_and_borrow_release_close_witnesses) ... ok
test_window_stream_bank_native_messages_lock_order_and_epoch_resize (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicyBehavior.test_window_stream_bank_native_messages_lock_order_and_epoch_resize) ... ok
test_semantic_mutation_kills_and_reproof (tests.test_p1_va_ram_policy_unit.TestP1VaRamPolicySemanticMutants.test_semantic_mutation_kills_and_reproof) ... ok

----------------------------------------------------------------------
Ran 10 tests in 8.564s

OK
```

- **Actual counts (`[MEASURED]`)**:
  - Total `unittest` methods executed: `10` (`9` behavioral tests in `TestP1VaRamPolicyBehavior` + `1` mutation driver in `TestP1VaRamPolicySemanticMutants`; `0` skipped, `0` expected failures, `0` unexpected successes).
  - Positive controls:
    1. Real `RamWorkspace` on `/dev/shm/vqa-ramws/opensuperficies/os-cu-0/<run_id>` (`tmpfs`) + real `WindowStreamBank` admitting immutable `uint8` `4x2x3` arrays and verifying exact `reserved_bytes == 4144` (`[MEASURED]`) at stream open, frame admission (`seq=1, 2`), borrow (`active_borrows=1, 2`), borrow release (`active_borrows=1, 0`), stream close (`reserved_bytes == 0`), run purge (`CleanupAuthorityWitness`), and metadata-only receipt projection under `PersistenceWriteSpy(allow_ramws_control_files=False)`.
    2. Retained-view stream close (`close_stream` while view borrowed retains `reserved_bytes == 4144`; subsequent `release_borrowed_view` settles `reserved_bytes == 0`) and multi-epoch `resize_stream` holding old + new charges (`8288` bytes) until the old epoch view is released (`4144` bytes).
  - Must-FAIL controls:
    1. File-backed (`ext4` mountinfo despite `/dev/shm/vqa-ramws` prefix), unconfined path, traversal, native `E_RAM_NOT_TMPFS` / `E_RAM_ESCAPE`, unissued root capability, and retired/stale `root_generation` -> refused with `E_ROOT` (`reserved_bytes == 0`, caller input unchanged).
    2. Reservation shortage (`StreamSpec.quota_bytes < ring_bytes`, `configured_reservation_bytes < ring_bytes`, shared bank quota shortage) -> refused with `E_RAM_QUOTA` (`reserved_bytes` unchanged).
    3. Over-reservation (`bank_quota_bytes > workspace_quota_bytes`, `StreamSpec.quota_bytes > configured_reservation_bytes`, `StreamSpec.quota_bytes > remaining quota`) -> refused with `E_RAM_QUOTA`.
    4. Write attempts (writable array admission, borrowed-view re-admission, borrowed-view mutation, 11 `PersistenceWriteSpy` entry points, and 5 write opens including `ndarray.tofile` in an isolated child process with irreversible `sys.addaudithook`) -> refused with `E_WIRE` / `E_ROOT`.
    5. Purge with a borrowed view (`purge_stream` and `purge_run` while `active_borrows == 1`) -> refused with `E_RAM_QUOTA`, obligations retained (`reserved_bytes == 4144`).
    6. Fabricated cleanup (`fabricated_cleanup_evidence={"purged": True}`, unpurged streams, or forged `CleanupAuthorityWitness` after refusal) -> refused with `E_RAM_QUOTA` / `E_BINDING`; no receipt success or cleanup authority minted.
  - **Semantic mutant numerator/denominator (`[MEASURED]`)**:
    - Pre-mutant behavior suite: `9/9` green (`0` skips, `0` errors).
    - Semantic assertion kills: `16 / 16` (`killed = 16`, `applicable = 16`, `survivors = 0`, `equivalent_exclusions = 0`).
    - Post-mutant restoration reproof: `9/9` green.

## Limitations

- All tests and mutation runs were executed offline in RAM inside the VM sandbox (`[MEASURED]` in VM); VM timing is not host timing (`host_timing_ns` is recorded with `value=None` and `claim_label="AUSENTE"`).
- Default quota parameters (`16 MiB` workspace quota, `8 MiB` bank quota) in `BStorageRamPolicyAdapter` are `[TARGET]` configurations for unit verification.

## ABSENT

- Pre-existing `vadapt/proto1_ram_policy.py` and public signatures on `bridge/integration`: `AUSENTE` (created and documented in this task).
- Pending authoritative receipt-extension validator: `AUSENTE` (`AUTHORITATIVE_RECEIPT_EXTENSION_VALIDATOR = "AUSENTE"`; `w8u_memory.project_receipt` does not replace it).
- Live image/profile, host timing, and conductor/`os-cu-0` lane gate qualifications: `AUSENTE` (`CONDUCTOR_LANE_GATES` values remain `AUSENTE` until live conductor lane execution).
