# P2 Describe Loss Instrument (`eval.p2_loss`)

Deterministic, RAM-only (`TMPFS`/`/dev/shm/vqa-cu`) acquisition and verification harness for P2 `cu_describe` / `vserve` truncation, sink-drop, stale-crop, and caller-artifact preservation metrics.

## Guarantees and Anti-Escape Invariants

1. **Deletion-proven `stale_crop_files` (`O_PATH` + `st_nlink == 0`):**
   - Before every `describe` invocation on a crop directory, `open_prior_crops` opens `O_PATH | O_NOFOLLOW | O_CLOEXEC` file descriptors for all existing canonical `crop_N.png` files via `dir_fd` and records `(st_dev, st_ino, st_mode, st_mtime_ns, st_ctime_ns)` plus SHA-256.
   - Any prior canonical crop absent from the post-call `crop_dir` inventory (or replaced at an emitted `crop_0..crop_{k-1}` slot) must satisfy `os.fstat(fd).st_nlink == 0`. Relocating stale crops outside `crop_dir` or retaining hard links elsewhere leaves `st_nlink >= 1` and fails closed (`E_GATE`, `rc=5`).
   - Surviving stale canonical crops and newly emitted crops must remain single-link regular files (`st_nlink == 1`) with unchanged inode/timestamp/digest metadata on stale survivors.

2. **`dir_fd` Snapshot, Post-Check Re-Snapshot, Census, and Per-Block Sweep:**
   - `snapshot_tree` captures each directory tree in a single `dir_fd`-anchored `os.scandir` pass (`fstatat(..., AT_SYMLINK_NOFOLLOW)` + `openat(..., O_RDONLY | O_NOFOLLOW)` + pre/post-read `fstat`), never opening symlinks, FIFOs, sockets, or device nodes.
   - `check_artifacts` verifies PNG pixels, canonical inventory, in-directory litter, and `O_PATH` link counts against that single snapshot, then immediately re-snapshots `crop_dir` and requires full signature equality.
   - `acquire` verifies route directories before each step and across non-diff (`marks` / `ocr_*`) fixtures, censuses the active `block-*` directory (including all five OCR `tessdata` subdirectories) and the `p2-*` run root (including `ring-workspace`) after every `describe`, and runs a final per-block sweep across all `16` route and contract-probe directories (`4` routes + `12` contract probes) before block teardown.

3. **Planted Foreign-File Identity Tracking:**
   - Planted caller artifacts are backdated by `_FOREIGN_AGE_SECONDS = 3600` and stamped with `(st_dev, st_ino, st_mode, st_mtime_ns, st_ctime_ns)` and SHA-256 (`st_nlink == 1`). Unlink-and-recreate with identical bytes (even with restored mode/mtime), inode replacement, hard-linking, chmod/utime touches, or content edits are treated as damage.

## Rule 2(b) Surface: Measurable Strata vs. Hard Contract Probes

Rule 2(b) caller-artifact protection splits across two complementary surfaces so canonical caller filenames (`crop_0.png`, `crop_4.png`, `crop_7.png`, `crop_8.png`, `crop_99.png`) are tested across `0`-crop, mid-count (`4`-crop), and full-cap (`8`-crop) requests without perturbing legacy `stale_crop_files` denominators:

| Surface | Directories per `(block, route)` | Planted Caller Files | Output Representation | Failure / Harm Semantics |
|---|---|---|---|---|
| Measurable foreign-file strata | `1` shared route dir (`cli-raw`, `vserve-raw`, `vserve-png`, `vserve-leased_ring`) | `5` non-canonical files per diff fixture (`notes-{fixture}.txt`, `crop_foreign_{fixture}_0.png`, `crop_0_{fixture}.png`, `crop_0{slot}.png`, `foreign-{fixture}/notes.txt`) | `24` rows/block (`<route>/<fixture>.foreign_files_removed`, `denominator = 5`, `240` rows across `10` blocks) | Same-step damage increments `numerator` (`0..5`); damage to surviving prior-step foreign or `-marks.png` files fails closed (`E_GATE`, `rc=5`) |
| Isolated caller-contract probes (`hard_gate_no_rows`) | `3` probe dirs (`<route>-crop-contract-{0,4,8}`: `0` runs `unchanged_diff`; `4` runs `mid_crops -> unchanged_diff`; `8` runs `exact_crops -> mid_crops`) | `8` caller files (`crop_0.png`, `crop_4.png`, `crop_7.png`, `crop_8.png`, `crop_99.png`, `crop_00.png`, `notes.txt`, `foreign/notes.txt`) | `0` rows in `blocks.jsonl`; bound in `receipt.json` under `params` and `foreign_crop_contract_probe` | Any identity, timestamp, link-count, or byte change to a caller file outside the owned `crop_0..crop_{k-1}` output contract fails closed (`E_GATE`, `rc=5`, no outputs published) |

Because contract probes emit `0` rows, `blocks.jsonl` keeps `3,220` rows at `blocks=10` (`2,980` pre-foreign legacy rows + `240` `*.foreign_files_removed` rows). Candidate implementations that damage caller files only during `0`-, `4`-, or `8`-crop canonical contract probes fail closed with `rc=5` (`code="E_GATE"`) rather than producing a non-zero `*.foreign_files_removed` row; `receipt.json` records `params.foreign_crop_contract_counts = [0, 4, 8]`, `params.foreign_crop_contract_mode = "hard_gate_no_rows"`, `params_sha256`, and the verified `foreign_crop_contract_probe` attestation (`120` probes / `200` steps across `10` blocks, `8` caller digests, `caller_files_damaged = 0`).

## Acquisition Command

```sh
measurement_dir=$(mktemp -d /tmp/p2-loss.XXXXXX)
env -u DISPLAY TMPDIR=/tmp PYTHONDONTWRITEBYTECODE=1 \
  systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G \
  taskset -c 8-10 python3 -I -B -c \
  'import runpy, sys; sys.path.insert(0, "."); runpy.run_module("eval.p2_loss.acquire", run_name="__main__")' \
  --seed 1201 --blocks 10 --arm A \
  --output "$measurement_dir/blocks.jsonl" --receipt "$measurement_dir/receipt.json"
```
