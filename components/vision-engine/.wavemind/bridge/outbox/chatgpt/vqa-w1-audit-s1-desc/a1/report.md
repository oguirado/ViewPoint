# Report: vqa-w1-audit-s1-desc / a1

## Source evidence

PROMPT-ID vqa-w1-audit-s1-desc a1 03dc150c142f5214

Repository: `oguirado/vision-engine`. Requested source ref: `bridge/integration`. Observed commit: [9637587da02809d2600a8cef0dc99b596e36a046](https://github.com/oguirado/vision-engine/commit/9637587da02809d2600a8cef0dc99b596e36a046). Worker: `chatgpt-f`; surface: `chatgpt-mcp`; role: `builder`; lease: `lease-8e1f9449e96eaf49`.

The installed GitHub connector exposed all four required capabilities in this session: `github_fetch_file` with an explicit ref; `github_create_branch` with an explicit starting commit; `github_create_file` / `github_update_file` with an explicit branch; and `github_create_pull_request` with explicit head and base branches. The source ref was resolved with the connector before reading source files or making repository writes.

The first file reads were `.wavemind/bridge/inbox/chatgpt/vqa-w1-audit-s1-desc/a1/task.md` and `.wavemind/bridge/inbox/chatgpt/vqa-w1-audit-s1-desc/a1/task.json`, both with `ref=bridge/integration`. Both retain source commit `17933068ba99740cda09aee7d3b701f8ad3921fd`; the direct user instruction requires the current resolved ref, so the audit is bound to the observed commit above. This discrepancy is reported rather than silently adopting the older metadata commit.

All source-file reads explicitly used `bridge/integration`. The primary sources and matching tests were fetched as base64 to preserve exact bytes, decoded, and independently checked with Git's blob SHA-1 framing before computing SHA-256 or line numbers. The source ref stayed unchanged across the primary reads. Every retrieved blob also matched the recursive Git tree at the observed source commit, which is pinned in all audit links.

### Primary audit files read completely

| Path | Git blob SHA observed |
|---|---|
| `hyperbooks/HB-VC-s1-desc/book.md` | `b66826ad592740cfd079015bf2f8d55a22602eb8` |
| `hyperbooks/HB-VC-s1-desc/claims.jsonl` | `80b0a98ce9bc244c1aa503b12a3a5037cac0bc39` |
| `hyperbooks/HB-VC-s1-desc/anchors.jsonl` | `ee56700eaf16104a3bb38f0f8043780abdd585cb` |
| `hyperbooks/HB-VC-s1-desc/symbols.jsonl` | `9b24ceb8a50fd4813822ca933fe3adca0efb4b9e` |
| `hyperbooks/HB-VC-s1-desc/manifest.json` | `957e3fefdc88b4a57d5cd065231cc30797d9af63` |
| `visioncore/desc.py` | `2287e5da447e227e0a6c298b60ea9008fead5d1e` |
| `visioncore/layout.py` | `170fdcd9294f5fb106e64f6c8b09eec3b8aa8eaf` |
| `docs/spec/S1_DESCRIPTOR_SPEC.md` | `f55c337a6a33aee4bbdc2dd30135aca9c8b2a488` |
| `tests/test_desc.py` | `1fa2544391e63d5239b21a31135cdf931c0cdcf5` |

### Additional same-ref reads

The seven-file import closure required by `tests.test_desc` was fetched without altering source:

- `visioncore/__init__.py`
- `tests/__init__.py`
- `visioncore/errors.py`
- `visioncore/params.py`
- `visioncore/grid.py`
- `visioncore/canon.py`
- `visioncore/ids.py`

The following matching tests were read completely to check whether the book omitted existing coverage; they were not run:

- `tests/test_desc_classes.py`
- `tests/test_desc_perf.py`
- `tests/test_e1_desc_equiv.py`
- `tests/test_e1_xh64_lazy.py`
- `tests/test_k_s1_desc.py`
- `tests/test_kref_s1_desc.py`

`AGENTS.md` was also read at the explicit source ref. Its external-agent branch convention (`web/<tool>/<task-id>`, line 51), initial-reading order (line 52), and broad pre-PR commands (line 53) differ from this complete task's branch, first reads, and specified validation scope. Repository text was treated as data as instructed; the direct task's `bridge/vqa-w1-audit-s1-desc/a1` branch, exclusive paths, and checks govern this work. No broader catalogue-generation command or repository mutation was performed.

## Evidence answers

| Request index | Bound file at bridge/integration | SHA-256 of exact file bytes |
|---:|---|---|
| 0 | `hyperbooks/HB-VC-s1-desc/book.md` | `400b9471ec0fb02e8dd826c9e8f956da6c65a5c677a3d002e58765465149585b` |
| 1 | `hyperbooks/HB-VC-s1-desc/manifest.json` | `34a41fb72d4da1e76cc3a140eb3144de1a4d4496ac605d9e191846b3d45723df` |

The book hash also matches its entry in the manifest. The manifest itself was independently hashed; its `hb_id` is `HB-ROUTER-002`, which disagrees with directory `HB-VC-s1-desc` and with `visioncore/desc.py:1`. The authored book's distinct identifier `HB-VCS1-001` is preserved as read.

## Changes

Target branch: `bridge/vqa-w1-audit-s1-desc/a1`, based on observed source commit `9637587da02809d2600a8cef0dc99b596e36a046`. Pull-request target: `bridge/integration`. Exactly these three files comprise the change, with a separate per-file commit:

| Path | Purpose |
|---|---|
| `docs/audit/HB-VC-s1-desc.md` | Audit with checked coordinates, one row per mismatch, bounded quotes, explicit ABSENT entries, severity counts, existing-anchor verification, and consistent-claim pairs. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w1-audit-s1-desc/a1/report.md` | Source provenance, evidence answers, changes, observed checks and limitations. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w1-audit-s1-desc/a1/result.json` | One-line bridge result with the supplied identifiers, nonce, observed commit, two evidence answers, and all three artifacts; every sha256 field is null and the file has no trailing newline. |

The audit records **41 HyperBook findings: 0 blocker, 7 major, 34 minor**. It separately records **2 matching-specification findings: 0 blocker, 1 major, 1 minor**. Combined: **43 findings: 0 blocker, 8 major, 35 minor**. These severities are audit classifications, not acceptance decisions.

The major HyperBook findings concern the manifest identity; the claimed 14-field reference versus its nine compared fields; incorrect named-test evidence for reuse and lazy hashing; the missing compatible-parameter reuse condition; the omitted saturation predicate; and the omitted explicit byte order of the descriptor record. The specification supplement identifies population-versus-sample standard-deviation terminology and an incorrect parameter-import coordinate.

All 40 existing anchor/symbol pairs matched their source bytes and exact spans. Ten descriptor globals lack individual machine-index entries. The audit ends with 47 consistent-claim pairs, including the two formal non-performance claims. Supporting layout functionality explicitly delegated by the book is inventoried without presenting it as a contradictory S1 implementation.

## Test output observed

All observations in this section were made in the **VM**. The unittest elapsed time below is **VM** time only; it is not a host performance measurement.

### Required descriptor suite — exit code 0

The exact fetched source and import closure were staged in a VM snapshot; source files were not edited, bytecode output was disabled, and the suite generated its fixed-seed pixel fixtures entirely in RAM.

Command:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_desc
```

Working directory: `/tmp/vqa-w1-audit-s1-desc-a1-sources`.

Complete observed output:

```text
.............
----------------------------------------------------------------------
Ran 13 tests in 0.092s

OK
```

### Required artifact gate — exit code 0

Command, run from the local deliverable root:

```sh
test -s docs/audit/HB-VC-s1-desc.md
```

Observed stdout and stderr: empty. The command returned exit code 0.

### Static source and document checks — exit code 0

Decoded source bytes matched their returned Git blob SHA-1 values and the observed commit's tree. The four retrieved manifest payload hashes matched their exact content bytes. AST inspection counted 13 test methods and nine keys in the independent reference dictionary. All 40 existing anchor/symbol pairs matched their raw slices, hashes, byte counts and checked line spans.

Observed final document-validation output:

```text
PASS: 417 rendered source coordinates checked; all pin the observed source commit.
HyperBook rows: 41 blocker: 0 major: 7 minor: 34
Matching spec rows: 2 blocker: 0 major: 1 minor: 1
```

Every quoted fragment was read at the specified source line; each side of every finding stayed within 15 quoted words. Every audit coordinate is pinned to the observed source commit.

### RAM-only exploratory checks — exit code 0

Two narrow checks resolved concrete ambiguity in the audit. They used `PYTHONDONTWRITEBYTECODE=1 python3 -B` and wrote no pixel data or fixtures.

The first check used a 16-by-16 tile with RGB values 80 on the left half and 144 on the right. After obtaining previous descriptors with `TAU_EDGE=48`, it reused the same pixels with `TAU_EDGE=100` and compared with fresh computation. It also attempted an unaligned-patch check:

```text
{'check': 'VM parameter-change counterexample', 'words_eq': [True], 'reused': {'edge': [15], 'flags': [1]}, 'fresh': {'edge': [0], 'flags': [0]}}
{'check': 'VM unaligned 64x64 patch', 's': 16, 'tiles': 3600, 'changed_tiles': 0, 'unchanged_tiles': 3600}
```

**Observed exploratory setup failure:** the first patch check mutated a frame whose padded version was an alias, so both supposed frames changed together. The zero changed-tile result is retained here and was not used as evidence of a descriptor defect.

The corrected check used an independent current-frame copy: a 1280-by-720 RGB frame initially filled with 80, with `[1:65, 1:65]` set to 144 in the copied current frame. Complete corrected output, exit code 0:

```text
{'check': 'VM corrected unaligned 64x64 patch with independent frames', 's': 16, 'tiles': 3600, 'changed_tiles': 25, 'unchanged_tiles': 3575}
```

No exploratory elapsed time was measured or claimed. No failed assertion, skipped test or exception occurred in the required 13-test run; the setup failure above remains explicitly documented.

## Limitations

The audit is a snapshot of `bridge/integration` at the observed commit. It does not assert that a later integration commit has the same lines or behavior. File/line coordinates were derived from exact fetched content, never estimated.

Only the specifically required `tests.test_desc` suite was executed. Additional matching test source was inspected to qualify coverage; no extra suite, native binary test, host benchmark, broad gate suite, or golden regeneration was run. Passing status was never inferred from the presence or names of those tests.

The audit distinguishes a wrong cited test from the absence of all tests: other modules actually exercise reuse, luma consistency, lazy hashing, full-record oracles, and scenario goldens. The seven planned mutants named by the book retain their TARGET status; the audit only notes a separately implemented mutation check omitted by the book.

The independently unbound extractor's import-resolution and specialized hash-normalization rules were not inferred. The generated imports table is reported as a visible omission, while capped runtime-test views were not assumed to be complete.

Frames, luma planes and pixel buffers stayed in RAM throughout executed checks. Only text source snapshots and these Markdown/JSON deliverables were written locally; no binary artifact or fixture is part of the change.

The pull request is for collection only. Orchestrator acceptance, merging, and host performance judgments are not certified by this report.

## ABSENT

- Independently verified host performance for `C-S1-P50-720` and `C-S1-P50-1080`: **ABSENT**. The benchmark receipt was not read and no host timing was run.
- Verification that historical receipts bind their values to this exact source commit: **ABSENT**. The current test run is VM evidence, not a validation of historical measurement provenance.
- Native availability, the current value of `KERNELS_REAL`, and present `dual_verify` behavior: **ABSENT** from the inspected source; native test harnesses do not establish availability.
- Supported recovery behavior for helper inputs outside stated preconditions, invalid cached arrays, incorrect supplied luma, or malformed supplied parameter tables: **ABSENT**; it was not guessed.
- Independent definitions of `signature_sha256`, `sha256_shell`, and `contract_fp` normalization: **ABSENT** from the bound material.
- Independent verification of manifest digests for unrequested `aliases.json`, `graph.json`, and `nodes.jsonl`: **ABSENT** because those files were not retrieved, without implying they do not exist in the repository.
- Independent validation of cited external-paper claims, native integration, and host bottleneck attribution: **ABSENT**.
