# fx2-f5-rust-vqa-k-gm-v2-conformance / a2

## Source evidence

- Repository: oguirado/vision-engine.
- Requested and read ref (explicit for all GitHub file reads): bridge/integration.
- Observed ref head from GitHub git/ref/heads/bridge/integration:
  32993e59e3a0ac21afe3319715bd26ecf4669ab3.
- Verified PROMPT-ID line:
  PROMPT-ID fx2-f5-rust-vqa-k-gm-v2-conformance a2 65b64e21d713d180.
- At that ref, read PROMPT.md, task.md, task.json, and all 14 bound source
  and test paths: eval/v2x/gm_bands_hv.py; eval/v2x/gm_v2_oracle.py;
  docs/spec/jq1_a1_gm_v2_dynamic_band_and_constellation_spec.md;
  rust/vqa_k_gm_proto/Cargo.toml; rust/vqa_k_gm_proto/src/lib.rs;
  rust/vqa_k_gm_proto/src/main.rs; rust/vqa_k_gm_proto/README.md;
  tests/test_jq1_a4_rust_gm_v2_conformance_gate.py;
  tests/test_jq1_a4_oracle_check_binary_mismatch_arms.py;
  tests/test_jq1_a4_oracle_digest_and_card_vectors.py;
  tests/test_jq1_a4_oracle_op2_and_error_arms.py;
  tests/test_native_parity_v2k.py; tests/test_v2x_gm_bands_hv.py;
  tests/test_v2x_gm_bands_hv_adversarial.py.
- Also read eval/v2x/gm_constellation.py at the same explicit ref to
  inspect the merged companion feature proposal code.
- task.md and task.json still mention an earlier observed source commit,
  58fe97536e7957a7487d202d690accfbbc824e15. The *current* resolved
  bridge/integration head above, and the PROMPT.md conductor note about the
  merged GM fix (PR 228), were used as the source of this branch.
- Changes were written only to
  bridge/fx2-f5-rust-vqa-k-gm-v2-conformance/a2, created from that head.

## Evidence answers

All source digests below are SHA-256 of the complete UTF-8 file content
returned by the GitHub connector at bridge/integration, including the
original final line terminator. The implementation of SHA-256 was checked
against the standard abc test vector before digesting.

- E0, oracle file SHA-256:
  417c858c8ea5af0668cf0433c90b33c3b0297013f728fc8d95c5e8cfbd0a0b22
- E1, oracle line 232 (without its terminator):
  def encode_request(case: dict, op: int = 1) -> bytes:
- E2, Rust prototype README SHA-256:
  ab3760f10e0e1a34a4b767f4f3ab739983295aa9006954b5f43ba80f5ac89538
- E3, Rust prototype README line 13:
  ### Op 1: Compute Global Motion and Consensus Tiles
- E4, GM v2 dynamic-band specification SHA-256:
  99717b023ae9ac178a3d98c148cca9e636219367576d9939575462ad8bcdf0d5

## Changes

- rust/vqa_k_gm_v2/Cargo.toml: standalone edition-2021 crate, no dependencies.
- rust/vqa_k_gm_v2/src/lib.rs: integer v2.1 motion estimator, dynamic
  candidate retention, compact chrome mask, informative verifier, exact
  rational ordering, alias refusal, distributed/capped support, runner veto,
  sparse boundary and exact viewport handling, and real-tile changed-only
  consensus; NOT the prototype motion algorithm.
- rust/vqa_k_gm_v2/src/main.rs: explicit LE op 0/1/2 streaming IPC, checked
  dimensions and allocations, short-read rejection, flushed responses and
  interleaved requests without request-local state leaking.
- tests/test_jq1_a4_rust_gm_v2_conformance_gate.py: removed only the two
  D1 expectedFailure decorations; full native assertions, helper tests,
  fake binary fixture, and explicit-consensus checks remain.
- docs/spec/fx2_f5_rust_gm_v2_note.md: protocol and design record, with
  prerequisite merge, error/overflow policy and observed validation outcome.
- .wavemind/bridge/outbox/chatgpt/fx2-f5-rust-vqa-k-gm-v2-conformance/a2/report.md:
  this evidence and limitations report.
- .wavemind/bridge/outbox/chatgpt/fx2-f5-rust-vqa-k-gm-v2-conformance/a2/result.json:
  collection metadata and requested E0-E4 evidence, committed last.
- Unchanged: eval/v2x/gm_v2_oracle.py, all other tests, GM estimator,
  constellation plugin, fixtures and cards.

## Test output observed

Commands were attempted in the ChatGPT VM, not on the GitHub Actions host.

1. **VM**: cargo build --release --offline --manifest-path rust/vqa_k_gm_v2/Cargo.toml
   - stderr: bash: line 1: cargo: command not found
   - exit 127. No native binary was built.

2. **VM**: python3 -m unittest tests.test_jq1_a4_rust_gm_v2_conformance_gate
   tests.test_jq1_a4_oracle_check_binary_mismatch_arms
   tests.test_jq1_a4_oracle_digest_and_card_vectors
   tests.test_jq1_a4_oracle_op2_and_error_arms
   tests.test_native_parity_v2k
   tests.test_v2x_gm_bands_hv
   tests.test_v2x_gm_bands_hv_adversarial
   - import error for all seven named test modules:
     ModuleNotFoundError: No module named 'tests'
   - output: Ran 7 tests in 0.000s (VM); FAILED (errors=7)
   - exit 1. The source checkout is not mounted in this VM.
   - These are environmental import failures, not seven passing or failing
     test assertions against the port.

3. GitHub read-back at the task branch confirmed the five changed implementation,
   documentation and test files exist, and both D1 decorators are absent.
   This is NOT compilation or native correctness evidence.

**There is no verified 71/71 native parity result or pipe conformance result in
this attempt.** No elapsed host timings, native masks, or success claims are
invented.

## Limitations

- **BLOCKED: VM_TOOLCHAIN_UNAVAILABLE**: the local VM has no Cargo or rustc
  and no checkout of the private repository, so the required offline native
  build and runtime regressions cannot be established here. The host must build
  this source and run the full gate before accepting it.
- The library was source-reviewed but could not be statically compiled here.
  A real compilation or parity mismatch should be reported and fixed rather
  than concealed by expectedFailure, skip, altered oracle fixtures or any
  reference-module substitution.
- The GitHub connector permitted explicitly scoped reads, per-file writes,
  and task-branch creation. Only the whitelisted paths were changed.
- An immediate corrective lib.rs commit fixed two Rust condition expressions
  after its initial per-file commit. This produces two sequential commits for
  that one file; no other path was touched by that correction.
- No stdout status/mask response was emitted for malformed input in an
  executable run, because no executable run was possible; this behavior is
  encoded in source but not experimentally validated.
- A pull request is a collection vehicle, not host acceptance.

## ABSENT

- Compiled Rust release executable in the ChatGPT VM.
- Measured VM native/Rust performance, offline build success and 71-vector
  bit-exact output.
- Runtime short-read/partial-word/error-arm observations against this binary.
- Host CI evidence and host acceptance decision at the time of this report.
- Frame files on disk: none were created.
