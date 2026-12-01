# vqa-v1-rs-ring-fastcopy / a1

PROMPT-ID vqa-v1-rs-ring-fastcopy a1 bdea22fd637960e7

Builder collection report. The requested release test and the offline gate both completed with six passing conformance tests and no failures. VM timings are diagnostic; collection is not acceptance.

## Source evidence

- Repository: `oguirado/vision-engine`.
- Requested ref: `bridge/integration`.
- Observed live commit: `2817d0bf3147a54da94c605b4753b8badb179ed8`.
- Task branch: `bridge/vqa-v1-rs-ring-fastcopy/a1`, created by the GitHub connector from that exact commit.
- Surface and source mode: `chatgpt-mcp` / `mcp`.

The connector was inspected in this session before repository writes and exposed explicit-ref file reads, branch creation from a commit, explicit-branch per-file creates/updates, and pull-request creation. The live ref was resolved through the GitHub MCP GET resource `/repos/oguirado/vision-engine/git/ref/heads/bridge/integration` before source reads; a second read after the bound-source reads returned the same commit.

Read the following task files first, both with explicit `ref=bridge/integration`:

- `.wavemind/bridge/inbox/chatgpt/vqa-v1-rs-ring-fastcopy/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/vqa-v1-rs-ring-fastcopy/a1/task.json`

Then read all four bound sources through `github_fetch_file`, again with explicit `ref=bridge/integration`:

- `rust/vqa_ring/src/map.rs`
- `rust/vqa_ring/src/layout.rs`
- `rust/vqa_ring/Cargo.toml`
- `rust/vqa_ring/README.md`

Additional dependency files read at the same explicit ref to compile the unchanged oracle in the VM were `rust/vqa_ring/src/lib.rs`, `src/error.rs`, `src/handover.rs`, `src/notify.rs`, `src/reader.rs`, `src/writer.rs`, and `rust/vqa_ring/Cargo.lock` (the `src/` entries are under `rust/vqa_ring/`). These were copied unchanged into the isolated local dependency snapshot, with read-only file permissions; no GitHub write targeted `rust/vqa_ring`.

**Metadata discrepancy:** both task files record the older commit `2ce48d1f93bbfcd5f9095e4c913ac43da3809132`. The live requested ref resolved to `2817d0bf3147a54da94c605b4753b8badb179ed8`. The user's instruction to resolve and use the live `bridge/integration` ref controlled the source binding and branch base. No evidence answer was taken from the older commit.

The memory-model design was also checked against the [official Rust atomic documentation](https://doc.rust-lang.org/std/sync/atomic/index.html#memory-model-for-atomic-accesses), including its [read-only-memory guarantees](https://doc.rust-lang.org/std/sync/atomic/index.html#atomic-accesses-to-read-only-memory). This external technical reference does not replace the bound-file evidence answers.

## Evidence answers

E0 (`request_index=0`), verbatim line 133 of `rust/vqa_ring/src/map.rs` at `bridge/integration`, without its line terminator. The four leading spaces are preserved:

```text
    pub fn load_into(&self, o: usize, bytes: &mut [u8]) {
```

E1 (`request_index=1`), verbatim line 116 of `rust/vqa_ring/src/layout.rs` at `bridge/integration`, without its line terminator:

```text
pub fn crc32(bytes: &[u8]) -> u32 {
```

These values were extracted from the complete returned UTF-8 strings by splitting on newline and selecting 1-based lines 133 and 116. Neither requested answer is ABSENT.

## Changes

| File | Change and reason |
| --- | --- |
| `rust/vqa_ring_fast/Cargo.toml` | Standalone Rust crate with only the path-based `vqa_ring` dev dependency, plus the bench binary. No production dependencies. |
| `rust/vqa_ring_fast/Cargo.lock` | Cargo-generated lockfile for the crate, its oracle, and the oracle's already-pinned transitive `libc 0.2.189`. |
| `rust/vqa_ring_fast/.gitignore` | Excludes local `target/` build products. |
| `rust/vqa_ring_fast/src/lib.rs` | Adds unsafe `copy_atomic_bytes` with aligned AtomicU64 Relaxed body loads, AtomicU8 Relaxed head/tail loads, bounded accesses, and native-endian byte preservation. Adds compile-time-generated slicing-by-8 `crc32` with the existing reflected polynomial and initial/final xor. |
| `rust/vqa_ring_fast/src/bin/bench.rs` | Fixed-seed RAM-only 1080p and UHD 4K RGB24 microbenchmark. Three warm-ups and 31 samples per operation, black-boxed input/output, integer median nanoseconds, and VM labels. |
| `rust/vqa_ring_fast/tests/conformance.rs` | Six conformance tests: empty/standard CRC vector; 284 short CRC cases; three seeds across 19 larger lengths through 6,220,800 bytes; 4,544 guarded short copy combinations; null-source empty copy; guarded unaligned full-frame copy. Source immutability is checked. |
| `rust/vqa_ring_fast/README.md` | API, unsafe access contract, reproducible commands, RAM-only storage law, target caveats, benchmark methodology, and a concrete SR2 adoption path. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v1-rs-ring-fastcopy/a1/result.json` | One-line bridge result with unchanged identifiers, nonce, observed source commit, exact evidence answers, all nine artifact paths, and null sha256 fields. |
| `.wavemind/bridge/outbox/chatgpt/vqa-v1-rs-ring-fastcopy/a1/report.md` | This evidence, change, validation, and limitation report. |

The atomic-copy API explicitly forbids overlapping unsynchronized byte stores and word loads. Matching-width atomic writes can be legal under its documented contract, or the caller can synchronize all source writes before and after the copy. A seqlock retry or CRC check cannot repair an invalid mixed-width access. SR2 must establish that contract before replacing the existing byte reader. The CRC can be adopted separately while preserving wire values.

Seven crate files were committed individually through `github_create_file`, always passing the task branch explicitly, and then read back from that explicit branch before preparing this report:

| File | Confirmed commit | Verification |
| --- | --- | --- |
| `rust/vqa_ring_fast/Cargo.toml` | `0d542181c706c0f2113874b35e5f8dfbd9cefdb2` | Exact read-back match |
| `rust/vqa_ring_fast/Cargo.lock` | `1fbf45b38cadc348e4337b65525159585c1ec81b` | Exact read-back match |
| `rust/vqa_ring_fast/.gitignore` | `8e5db966d2fecfd586983ba093676c5b1c405043` | Exact read-back match |
| `rust/vqa_ring_fast/README.md` | `8ff9ce3cc3f265410a15766885fb15053403aceb` | Exact read-back match |
| `rust/vqa_ring_fast/src/lib.rs` | `ad7b60737a47b0c9a762976866dc3b582ba7ba4c` | Exact read-back match |
| `rust/vqa_ring_fast/src/bin/bench.rs` | `c168e36a52867bba56660a9b1df2286032e3c3b7` | Exact read-back match |
| `rust/vqa_ring_fast/tests/conformance.rs` | `a62bd33e68ef41d1433c704d04a26be6f7286df7` | Exact read-back match |

The two outbox deliverables are prepared to accompany those seven files in the same collection, using one per-file commit for each. Final deliverable publication, read-back, and pull-request creation occur after this report is prepared, so this report does not assert a future pull-request URL or its own commit hash.

## Test output observed

### VM environment and setup

VM platform: Linux x86_64. Toolchain version output:

```text
rustc 1.99.1 (58cf8f9c3 2026-10-13)
cargo 1.99.1 (5f94df478 2026-08-27)
```

Rust was initially missing from PATH. The following observed setup errors were retained rather than suppressed:

```text
/bin/bash: line 1: rustc: command not found
curl: (7) Failed to connect to browser-proxy port 8889 after 0 ms: Couldn't connect to server
error: unknown proxy name: 'vqa-ring-fast-rustup-init'; valid proxy names are 'rustc', 'rustdoc', 'cargo', 'rust-lldb', 'rust-gdb', 'rust-gdbgui', 'rls', 'cargo-clippy', 'clippy-driver', 'cargo-miri', 'rust-analyzer', 'rustfmt', 'cargo-fmt'
```

The official Rust distribution was subsequently reachable through an approved network escalation. The downloaded installer required the basename `rustup-init`; invoking it under that name succeeded. The minimal toolchain and Cargo cache were isolated under `/tmp/vqa-ring-fast-toolchain`, without shell-profile changes. `cargo fetch` then cached the oracle's exact dependency:

```text
    Updating crates.io index
     Locking 2 packages to highest compatible versions
      Adding libc v0.2.189 (available: v0.2.191)
 Downloading crates ...
  Downloaded libc v0.2.189
```

All commands below ran from the isolated source snapshot's repository root with PATH selecting that toolchain, `RUSTUP_HOME=/tmp/vqa-ring-fast-toolchain/rustup`, `CARGO_HOME=/tmp/vqa-ring-fast-toolchain/cargo`, and `CARGO_TARGET_DIR=/tmp/vqa-ring-fast-toolchain/target`. Only source code, Cargo artifacts, and text were stored on disk; generated frame buffers remained in RAM.

### Required release command — VM, exit 0

```sh
cargo test --release --manifest-path rust/vqa_ring_fast/Cargo.toml
```

Observed output, including the VM test-harness durations:

```text
   Compiling libc v0.2.189
   Compiling vqa_ring_fast v0.1.0 (/workspace/scratch/534a02ad0341/vision-engine/rust/vqa_ring_fast)
   Compiling vqa_ring v0.1.0 (/workspace/scratch/534a02ad0341/vision-engine/rust/vqa_ring)
    Finished `release` profile [optimized] target(s) in 1.17s
     Running unittests src/lib.rs (/tmp/vqa-ring-fast-toolchain/target/release/deps/vqa_ring_fast-86248e1e87f59d26)

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

     Running tests/conformance.rs (/tmp/vqa-ring-fast-toolchain/target/release/deps/conformance-566c88c7ee65eb75)

running 6 tests
test copy_empty_destination_accepts_a_null_source ... ok
test crc_empty_and_standard_check_vector ... ok
test crc_every_length_through_70_at_four_start_alignments ... ok
test copy_every_length_through_70_at_all_source_and_destination_alignments ... ok
test copy_one_1080p_rgb24_frame_with_unaligned_source_and_guards ... ok
test crc_seeded_random_buffers_through_one_1080p_rgb24_frame ... ok

test result: ok. 6 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.23s

   Doc-tests vqa_ring_fast

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s
```

### Offline gate command — VM, exit 0

```sh
cargo test --release --offline --manifest-path rust/vqa_ring_fast/Cargo.toml
```

```text
    Finished `release` profile [optimized] target(s) in 0.00s
     Running unittests src/lib.rs (/tmp/vqa-ring-fast-toolchain/target/release/deps/vqa_ring_fast-86248e1e87f59d26)

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

     Running tests/conformance.rs (/tmp/vqa-ring-fast-toolchain/target/release/deps/conformance-566c88c7ee65eb75)

running 6 tests
test copy_empty_destination_accepts_a_null_source ... ok
test crc_empty_and_standard_check_vector ... ok
test crc_every_length_through_70_at_four_start_alignments ... ok
test copy_every_length_through_70_at_all_source_and_destination_alignments ... ok
test copy_one_1080p_rgb24_frame_with_unaligned_source_and_guards ... ok
test crc_seeded_random_buffers_through_one_1080p_rgb24_frame ... ok

test result: ok. 6 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.28s

   Doc-tests vqa_ring_fast

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s
```

### Benchmark — VM, exit 0

```sh
cargo run --release --offline --manifest-path rust/vqa_ring_fast/Cargo.toml --bin bench
```

```text
    Finished `release` profile [optimized] target(s) in 0.00s
     Running `/tmp/vqa-ring-fast-toolchain/target/release/bench`
VM benchmark: warmed timings with fixed-seed RAM-only frames; the host decides performance.
VM frame=1080p resolution=1920x1080 format=RGB24 bytes=6220800 operation=atomic_copy samples=31 warmup=3 median_ns=480949
VM frame=1080p resolution=1920x1080 format=RGB24 bytes=6220800 operation=crc32 samples=31 warmup=3 median_ns=3494325 crc32=0x35fbfa73
VM frame=4K-UHD resolution=3840x2160 format=RGB24 bytes=24883200 operation=atomic_copy samples=31 warmup=3 median_ns=2022165
VM frame=4K-UHD resolution=3840x2160 format=RGB24 bytes=24883200 operation=crc32 samples=31 warmup=3 median_ns=13624705 crc32=0xd8e902ca
```

An independent static review of the library, fixtures, and benchmark found no concrete correctness defect or required coverage gap. The review checked CRC indexing, byte order, head/body/tail bounds, atomic access contracts, actual tested alignments, guard coverage, and benchmark optimization barriers. The runtime evidence is the observed output above.

## Limitations

- This change is a standalone candidate. No `vqa_ring` file was changed and no full-ring integration was exercised.
- VM timing is not host performance evidence or acceptance. The benchmark is warmed, includes no existing-path baseline, and does not establish a speedup ratio or satisfaction of design budgets.
- Current racing AtomicU8 payload stores are incompatible with the wide copy. SR2 needs a writer/reader access-width or synchronized ownership change before adoption; this is explicit in the README and API safety contract.
- Tests exercise quiescent atomic-capable RAM. They do not prove cross-process publication, a concurrent seqlock integration, slot-overwrite behavior, or correctness of read-only mapped access on every architecture.
- The new crate requires eight-bit and 64-bit atomics; conformance compilation additionally inherits `vqa_ring`'s little-endian Linux restriction. VM execution was Linux x86_64 only.
- The only direct dependency is the requested path-based test oracle. Offline compilation still requires its existing pinned libc package to be cached.
- The source metadata's older commit is a recorded discrepancy; evidence binds the live commit actually observed.
- The orchestrator decides acceptance. This report records successful local commands and collection material only.

## ABSENT

- Host timing and confirmation of the SR1-05 design budgets.
- An old-versus-new benchmark speedup comparison.
- SR2 integration, production rollout, or a full-ring concurrency proof.
- Execution evidence for aarch64 or other targets, including target-specific read-only mapping validation.
- An orchestrator acceptance decision.

No requested source line, identifier, nonce, conformance result, or required VM benchmark output is absent.
