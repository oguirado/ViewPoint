# Report: vqa-w1-wirespec / a2

**Status immediately before submitting this report:** the operator confirmed actions 1–5 with `Confirm 1–5`. Branch creation and the specification/result writes are confirmed, and both files were read back at explicit ref `bridge/vqa-w1-wirespec/a2` with content matching the submitted payloads. This report's own commit/readback and the draft PR follow this content cutoff; their actual outcomes and every confirmed commit SHA will be recorded in the final reply. No acceptance is certified.

## Source evidence

- Repository: `oguirado/vision-engine`.
- Requested ref: `bridge/integration`.
- Observed source commit: `c7039925c8aa4007605758078105359d71e910fa`.
- Writer branch: `bridge/vqa-w1-wirespec/a2`, created from the exact observed commit; the new branch ref was read back and confirmed at `c7039925c8aa4007605758078105359d71e910fa` before file writes.
- Source-binding mode: `mcp`, using this chat's installed GitHub connector.
- Prompt binding: `PROMPT-ID vqa-w1-wirespec a2 dc94f7b50f8cf6bf`.
- Identifiers: `task_id=vqa-w1-wirespec thread=vqa-web-chatgpt agent=chatgpt worker_id=chatgpt-1 attempt_id=a2 lease_id=lease-d9079e4667110a2a key=vqa-w1-wirespec.a2.chatgpt-1 base_seq=0 surface=chatgpt-mcp role=builder`.

Before any write, tool discovery verified that the connector exposes:

| Required capability | Observed tool and explicit targeting argument |
|---|---|
| Read a file at a specified ref | `mcp__codex_apps__github_fetch_file`; `ref` |
| Create a branch from an existing commit or ref | `mcp__codex_apps__github_create_branch`; `branch_name` and exactly one of `sha` or `base_ref` |
| Create a file on a specified branch | `mcp__codex_apps__github_create_file`; `branch` |
| Update a file on a specified branch | `mcp__codex_apps__github_update_file`; `branch` and current blob `sha` |
| Open a draft pull request | `mcp__codex_apps__github_create_pull_request`; `head`, `base`, and `draft=true` |

Capability exposure was confirmed before writing. The connector has now confirmed branch creation and the two file writes listed below. This establishes those specific operations on the approved branch; the report and PR results follow this report's content cutoff.

The branch search returned the explicit branch name without a commit SHA. A subsequent read-only connector fetch of `https://api.github.com/repos/oguirado/vision-engine/git/ref/heads/bridge/integration` returned the observed commit above. No default-branch read was used.

Both required task files were read first, with `ref="bridge/integration"`:

| Task file | Connector-returned Git blob SHA |
|---|---|
| `.wavemind/bridge/inbox/chatgpt/vqa-w1-wirespec/a2/task.md` | `fe44d1157bb255c42d085f6148205544c5f11ad7` |
| `.wavemind/bridge/inbox/chatgpt/vqa-w1-wirespec/a2/task.json` | `ff195f4627d4fb1f12bfd46dfe0ae24fd4133ccb` |

**Source-reference discrepancy:** the task card and metadata record `7b57beb5c5001888d2f929cbd062f82fcabf5cb7` as the source commit. The user message instead instructs resolving `bridge/integration` first and creating the branch from the commit actually resolved. That higher-priority instruction was followed. The observed commit is `c7039925c8aa4007605758078105359d71e910fa`; the older metadata value was not substituted for it.

Each bound source was read with `ref="bridge/integration"` and `encoding="base64"`. The response was decoded to the original bytes, preserving original line endings and the final newline. Git blob SHA-1 was recomputed over `b"blob " + decimal_byte_length + b"\0" + original_bytes` and matched the returned blob SHA for every file. All four were then re-read with the observed commit supplied explicitly as `ref`; the bytes and blob SHAs matched the branch-ref reads.

| Bound source | Exact byte length | Lines | Connector-returned and verified Git blob SHA |
|---|---:|---:|---|
| `visioncore/frame.py` | 5060 | 113 | `4447aefe4245c03a6c94062395fe346ca96b3d0b` |
| `visioncore/layout.py` | 4714 | 139 | `170fdcd9294f5fb106e64f6c8b09eec3b8aa8eaf` |
| `visioncore/grid.py` | 2202 | 53 | `e754ed3462ec980e41c419db0e8e06f576ba6cdd` |
| `visioncore/schemas/vqa.core-frame.v1.schema.json` | 543 | 1 | `9524d2cc7bb39740363a682389be5318184d3865` |

Read-only preflight also returned no matching ref for `refs/heads/bridge/vqa-w1-wirespec/a2`. The complete, non-truncated source tree at the observed commit contained none of the three permitted output paths. Its four bound blob entries matched the file reads. These historical preflight checks supported branch creation and creation of the three permitted files. The operator subsequently approved actions 1–5; confirmed operation results are recorded below.

The technical draft uses only the four bound source files. Task files supplied task metadata, not additional wire definitions. Repository text was treated as data; no other repository instructions were followed.

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact 4714 bytes of `visioncore/layout.py` retrieved at `bridge/integration` and confirmed at the observed commit:

```text
dcd341cc32ef984a0b009c20e5e8dc9ad08cf886d109549efbb3d06ba16327fe
```

This is the evidence answer string. It is not an artifact's `sha256` field; all skeleton `sha256` fields remain null.

### E1 — request_index 1

Verbatim first line of `visioncore/grid.py`, excluding its line terminator:

```text
# @module {"id":"vc.s0","layer":1,"stage":"S0","owner":"CORE","deps":["vc.ids","vc.layout"],"book":"HB-VC-s0-grid"}
```

## Changes

The delivery is limited to the following three permitted files. Confirmed writes and remaining actions at this report's content cutoff are recorded below.

| Path | Purpose |
|---|---|
| `docs/spec/VQA_FRAME_V1_DRAFT.md` | Standalone descriptive draft of the manifest and all 14 tile descriptor fields, with types, byte layout where defined, units or ABSENT, ranges, and exact source lines. Includes the symbolic grid rule, Morton order, edge padding, and separately bounded header, GlobalMotion, and core-frame definitions. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w1-wirespec/a2/result.json` | Required result skeleton and unchanged identifiers; observed source commit, nonce, both evidence answers, all three artifact paths, all `sha256` values null, one JSON line, no trailing newline. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w1-wirespec/a2/report.md` | Source provenance, evidence answers, changes and delivery status at the report cutoff, actual verification output, limitations, and unresolved definitions. |

The draft makes several distinctions needed for faithful source interpretation:

- Effective grid constants are imported from an unbound file. It records the docstring's `16/4096/255` values as documented intent and describes the executable loop with parameter symbols.
- The tile format supplies exact 32-byte layout, but not measurement scales, hash algorithms, or flag-bit assignments.
- The bound JSON Schema describes `vqa.core-frame/v1`, a separate record from `vqa.frame/v1`.
- The draft preserves validator details: equality-only checks for `channels` and `i`, null/missing equivalence for `render_index`, and acceptance of one terminal LF by the two regexes.

Operator-approved GitHub actions and status at this report's content cutoff:

1. `mcp__codex_apps__github_create_branch`: confirmed creation of `bridge/vqa-w1-wirespec/a2` from commit `c7039925c8aa4007605758078105359d71e910fa`; explicit branch-ref readback confirmed that starting commit.
2. `mcp__codex_apps__github_create_file` with `branch="bridge/vqa-w1-wirespec/a2"`: `docs/spec/VQA_FRAME_V1_DRAFT.md` confirmed at commit `e0487669a3bfbbd196de8cda93ca5431a576eb9b`; explicit-ref readback matched the submitted text.
3. `mcp__codex_apps__github_create_file` with the same explicit branch: `.wavemind/bridge/outbox/chatgpt/vqa-w1-wirespec/a2/result.json` confirmed at commit `414854b8d0ef37d5e8b94e24db7d789834016c64`; explicit-ref readback matched the submitted text and confirmed one line with no trailing newline.
4. `mcp__codex_apps__github_create_file` with `branch="bridge/vqa-w1-wirespec/a2"`: this report is prepared for its approved submission. Its own commit SHA and readback cannot be recorded before the response; the final reply records their actual outcome.
5. `mcp__codex_apps__github_create_pull_request`: approved for one draft PR with explicit head `bridge/vqa-w1-wirespec/a2` and base `bridge/integration`, after all three file readbacks. Its actual URL and outcome follow in the final reply.

Prepared PR title: `docs: draft VQA frame v1 wire specification (vqa-w1-wirespec a2)`.

Prepared PR description:

```text
The implementation distributes the frame manifest contract, grid selection, Morton ordering, and tile descriptor layout across four source files. This draft documents the contract visible in those files and explicitly marks missing definitions ABSENT.

Changes:
- Add docs/spec/VQA_FRAME_V1_DRAFT.md with every manifest and tile descriptor field, exact source lines, binary offsets and sizes where defined, units, ranges, the executable grid rule, and Morton ordering.
- Add the required a2 result.json with unchanged identifiers, nonce dc94f7b50f8cf6bf, exact source evidence, both requested evidence answers, and null artifact sha256 fields.
- Add report.md with provenance, observed verification output, preparation failures, delivery evidence, and limitations.

Source:
- Repository: oguirado/vision-engine.
- Requested ref: bridge/integration.
- Observed commit: c7039925c8aa4007605758078105359d71e910fa.
- Bound sources: visioncore/frame.py, visioncore/layout.py, visioncore/grid.py, visioncore/schemas/vqa.core-frame.v1.schema.json.
- Exact source bytes read at the requested ref matched reads at the observed commit and their Git blob SHAs.
- The task metadata records older commit 7b57beb5c5001888d2f929cbd062f82fcabf5cb7; the user message's resolved-ref instruction determined the actual base.

Local validation:
- All 14 documented tile fields, offsets, and sizes match the source literals; packed sizes are 32 bytes for descriptors, 64 for the header, and 8 for GlobalMotion.
- All 208 source citations reference valid line ranges within the four bound files; the draft also received source review.
- Extracted pure Morton helpers and regex behavior passed focused checks.
- The local candidate command test -s docs/spec/VQA_FRAME_V1_DRAFT.md exited 0.
- Result JSON and report structure were checked, including exact identifiers, evidence answers, allowed artifact paths, null sha256 values, and absence of a trailing newline in result.json.

Effective imported grid parameters, measurement scales, flag bit assignments, and complete stream-layout relationships remain ABSENT. The bound core-frame schema is documented separately from the frame manifest. No repository test suite or real PARAMS configuration was executed.

This is a draft PR for collection of vqa-w1-wirespec attempt a2. It does not certify acceptance; the orchestrator performs its own gates.
```

No merge or acceptance claim is part of this task.

**Confirmed new commit SHAs at the report cutoff:**

| File | Confirmed commit SHA | Readback blob SHA |
|---|---|---|
| `docs/spec/VQA_FRAME_V1_DRAFT.md` | `e0487669a3bfbbd196de8cda93ca5431a576eb9b` | `6e90b179c89b95827108cb14e01800ff7cccfcc6` |
| `.wavemind/bridge/outbox/chatgpt/vqa-w1-wirespec/a2/result.json` | `414854b8d0ef37d5e8b94e24db7d789834016c64` | `b394f0b330cb92d5211d07c4aa2aed93317337ab` |

Branch creation reused the existing source commit and did not create a new commit. This report's own commit SHA is unavailable before its submission and will be included in the final reply.

**Pull request URL at the report cutoff:** ABSENT — creation follows this report's submission and readback; the final reply records the actual outcome.

## Test output observed

The verification process decoded and hashed source bytes, read literal layout definitions with Python's AST, calculated packed sizes and offsets with the standard library, compared the 14 draft tile rows against the bound literals, checked source citation line ranges, exercised only the extracted pure `_spread`/`_compact` functions, checked the extracted regex behavior, and ran the nonempty-file gate against the local candidate.

Observed command:

```text
python3 /workspace/scratch/60b419d5ac83/vqa-w1-wirespec-a2/verify_sources_and_prepare_result.py
```

Observed exit status: **0**. Observed output:

```text
PASS: 4 base64-decoded source files match their Git blob SHAs and explicit-commit reads.
E0: dcd341cc32ef984a0b009c20e5e8dc9ad08cf886d109549efbb3d06ba16327fe (SHA-256 of 4714 exact source bytes)
E1: # @module {"id":"vc.s0","layer":1,"stage":"S0","owner":"CORE","deps":["vc.ids","vc.layout"],"book":"HB-VC-s0-grid"}
PASS: tile descriptor has 14 fields, size 32, offsets (0, 2, 3, 4, 6, 7, 8, 10, 12, 13, 14, 15, 16, 24).
PASS: header size 64, derived offsets (0, 8, 10, 12, 14, 16, 18, 20, 22, 24, 28, 32, 48, 56).
PASS: GlobalMotion size 8, unnamed component offsets (0, 2, 4).
PASS: all 14 documented tile fields, offsets, and sizes match bound literals.
PASS: 208 source citations have valid line ranges within the four bound files.
PASS: bound spread/compact functions round-trip all 256 axis values; 3x2 example codes [0, 1, 2, 3, 4, 6].
PASS: extracted regexes accept one terminal LF; documented Python numeric-equality cases hold.
NOTE: no repository module, real PARAMS configuration, or full manifest validator was executed.
PASS: local candidate test -s docs/spec/VQA_FRAME_V1_DRAFT.md exited 0 (not orchestrator acceptance).
PASS: result.json prepared as one JSON line, 1742 bytes, no trailing newline.
```

The citation check establishes line-range validity, not semantic correctness on its own. A separate source review checked the draft's facts and found no material discrepancy. One wording correction replaced an unconditional inverse-rank description with the exact signed-16-bit assignment used by `grid.py`.

Before GitHub writes, a subsequent local bundle check verified the exact three-path set, JSON keys and identifiers, source binding, evidence values, one-line/no-newline encoding, and all six report sections. The output below is retained as historical preparation evidence. Observed exit status: **0**. Observed output:

```text
PASS: proposal contains exactly the three permitted file paths.
PASS: result JSON has exactly the required keys and unchanged identifiers; all sha256 fields are null.
PASS: source binding contains the observed commit, mode mcp, and nonce dc94f7b50f8cf6bf.
PASS: evidence answers match independently computed source bytes; request_index values are integers 0 and 1.
PASS: result.json is 1742 bytes on one line with no trailing newline.
PASS: report has all six required sections, repeats both evidence answers, and retains the observed preparation error.
PASS: all three proposed files are nonempty; no GitHub write or PR is claimed.
```

Observed preparation failures and tool limitations are retained:

- The first broad tool-discovery response was truncated. Narrowed discovery then returned the required tool signatures in full.
- The first submission of the local verification-script preparation failed in the orchestration JavaScript parser with the exact error `SyntaxError: Unexpected string`. The failure occurred before the Python script or a GitHub write ran. The string quoting was corrected; the subsequent command produced the exit status and output above.
- No repository read failure, permission rejection, declined write, or repository test failure has been observed at this report's content cutoff.

The local nonempty-file check is not the orchestrator's acceptance decision. No repository test suite, CI run, real imported `PARAMS` configuration, or complete manifest validator invocation was performed. The specification and result readbacks are confirmed below. The complete end-to-end write probe remains unfinished at this cutoff until the report readback and draft PR creation succeed.

### Connector verification observed before report submission

- Branch creation returned `branch="bridge/vqa-w1-wirespec/a2"` with `isError=false`. A subsequent explicit ref read returned `refs/heads/bridge/vqa-w1-wirespec/a2` at commit `c7039925c8aa4007605758078105359d71e910fa`.
- Specification creation returned commit SHA `e0487669a3bfbbd196de8cda93ca5431a576eb9b` with `isError=false`. A read with explicit `ref="bridge/vqa-w1-wirespec/a2"` returned blob SHA `6e90b179c89b95827108cb14e01800ff7cccfcc6`; its UTF-8 text exactly matched the submitted payload.
- Result creation returned commit SHA `414854b8d0ef37d5e8b94e24db7d789834016c64` with `isError=false`. A read with the same explicit ref returned blob SHA `b394f0b330cb92d5211d07c4aa2aed93317337ab`; its UTF-8 text exactly matched the submitted payload, contained no LF or CR, retained `mode="mcp"`, and contained nonce `dc94f7b50f8cf6bf`.
- This report's creation/readback and the draft PR response have not occurred at this content cutoff. They will be reported from their actual tool responses in the final reply.

## Limitations

- The operator's confirmation for actions 1–5 has been received. This report records the preceding confirmed operations at its content cutoff; its own delivery outcome and the PR outcome follow in the final reply.
- Source consistency is established for the observed commit and matched ref reads. Future movement of `bridge/integration` does not alter the chosen branch base.
- Branch creation and the specification/result writes are confirmed. Remaining operation results are recorded only after their tools respond; no future commit SHA is predicted.
- Specification and result readbacks with `ref="bridge/vqa-w1-wirespec/a2"` already match their submitted content, including the JSON's missing terminal newline. The report readback and final three-file comparison follow its approved creation.
- The report cannot contain its own future commit SHA before that commit exists. The final response can report every confirmed commit, the report readback, and the PR URL without inventing self-referential evidence.
- The source scope intentionally excludes `params`, `canon`, storage implementations, measurement implementations, referenced specifications, and other repository files.
- The result's `READY_FOR_COLLECTION` signal means collection readiness as specified by the protocol; it does not certify acceptance. This report's content cutoff identifies which later delivery receipts are not yet available.
- The task expiry supplied by the user is `2026-10-21T16:12:04Z`. Work resumed after that point must be reported BLOCKED.

## ABSENT

Within the bound technical sources:

- Manifest fixed byte offsets and field widths; complete serialization and canonicalization rules.
- Effective imported grid parameter values.
- Explicit timestamp units and epoch; render-index correspondence and ordering rules.
- Storage file names and framing; bytes covered by `file_sha256`; exact aggregate-hash canonical bytes.
- Tile measurement semantics, units, scales, rounding, saturation, and tighter semantic ranges.
- Tile flag bit assignments and the mapping from the padding Boolean mask.
- `sig64` and `xh64` algorithms and input domains.
- Complete tile-file stream layout, frame grouping, descriptor-count requirements, and manifest/header consistency checks.
- GlobalMotion field names, units, and correspondence to the core-frame array.
- Core-frame value bounds, array item/length constraints, digest-string constraints, and cross-object relationships beyond those expressly present in its schema.

At this report's content cutoff:

- This report's own commit SHA and readback, which can only be observed after its submission.
- The draft pull request URL and completed final three-file verification, which follow report submission.
- Orchestrator acceptance.
