# Report: vqa-w3-packspec / attempt a2

## Source evidence

Prompt binding: `PROMPT-ID vqa-w3-packspec a2 a3a50cab75f59901`. Repository: `oguirado/vision-engine`. Requested ref: `bridge/integration`. Observed commit: `2e6a2ccaa193bf1f4b1d4a7968c3d08c9e3b10e5`. Surface: `chatgpt-mcp`; role: `builder`; worker: `chatgpt-2`; lease: `lease-d5f86e4e69baf3fd`.

The GitHub connector resolved `refs/heads/bridge/integration` before file reads. The two task files were then read first with `github_fetch_file`, explicitly passing `ref="bridge/integration"`:

- `.wavemind/bridge/inbox/chatgpt/vqa-w3-packspec/a2/task.md`
- `.wavemind/bridge/inbox/chatgpt/vqa-w3-packspec/a2/task.json`

All four bound sources below were subsequently fetched with the same explicit ref and `encoding="base64"`. Their exact decoded bytes were used for source reading, original line numbering, and evidence computation. The decoded bytes reproduced each connector-returned Git blob SHA using SHA-1 of `b"blob " + decimal_byte_length + b"\0" + file_bytes`. A second lookup of the requested ref after the source reads returned the same observed commit. No default-branch source was used.

| Bound file | Exact bytes | Lines | Verified Git blob SHA |
|---|---:|---:|---|
| `visioncore/pack.py` | 33498 | 780 | `95cf6f14117c6ab528495ddbe95c4c775324866a` |
| `visioncore/gop.py` | 22611 | 521 | `0c7f3947cdbbb8bb234e775566df4827483ddf1e` |
| `visioncore/canon.py` | 2242 | 81 | `f1b9785e6f141514284c954e4ee6a02da035601f` |
| `AGENTS.md` | 4121 | 57 | `203953c5cbcbe9c0e7f3da800f4aa0ccd93ac825` |

The task card and metadata contain the earlier commit `9dddbc6213ea9516632c3f874c7fe9453ece5286`. The operator's message required resolving the requested ref in this session, so the actual observed commit `2e6a2ccaa193bf1f4b1d4a7968c3d08c9e3b10e5` was used and recorded. The branch `bridge/vqa-w3-packspec/a2` was created from that exact commit with `github_create_branch`; the connector confirmed creation.

Before any GitHub mutation, this session inspected the exposed signatures of `github_fetch_file`, `github_create_branch`, `github_create_file`, `github_update_file`, and `github_create_pull_request`. These support explicit-ref reads, branch creation from a commit, explicit-branch per-file writes, and explicit PR head/base. Attempt a2 authorizes one commit per file; branchless tree/commit tools are not used. Read-only directory metadata on the new branch established that `docs/spec` and the task's outbox subtree did not yet exist, so the three deliverables use file creation.

Only the four bound files supply implementation claims in the specification. Task files and output-directory listings provide task/publication metadata, not additional implementation evidence. Source links and every file:line reference in the specification identify the observed snapshot.

## Evidence answers

### E0 (request_index 0)

SHA-256 of the exact 33,498 bytes of `visioncore/pack.py` fetched at the requested ref:

```text
8512d337dab2c41725000add5f669c715c2bf23fabcaba7c3c979ffa544ac2c9
```

### E1 (request_index 1)

Verbatim first line of `visioncore/gop.py`, excluding its line terminator:

```text
# @module {"id":"vc.s5","layer":3,"stage":"S5","owner":"TIME","deps":["vc.ids","vc.layout","vc.errors","vc.p","vc.canon"],"inputs":"tile tables per frame (32 B records), regions + core-link per frame, global mv","outputs":"gops.bin blobs, gops.jsonl records","invariants":["integer-only","deterministic","padding-free headers"],"anti_uses":["float thresholds","re-matching regions","per-engine branches"],"oracle":"tests/test_gop.py","book":"HB-VC-s5-gop"}
```

## Changes

| Path | Change and reason |
|---|---|
| `docs/spec/PACK_GOP_SPEC.md` | Adds the implementation-derived specification: GOP construction and binary fields, keyframes/deltas/masks/RLE, complete GOP/track/cycle/global/event records, consumed region/link fields, pack files and nested objects, V3 fitting, token accounting, frame/media selection, PNG/crop arithmetic, request/cache/receipt behavior, canonical serialization, and explicit ABSENT boundaries. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w3-packspec/a2/report.md` | Records source provenance, evidence answers, observed documentation checks, limitations, and repository-text conflicts. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w3-packspec/a2/result.json` | Supplies the exact bridge-result-v1 identifiers and nonce, MCP source binding, both evidence answers, and all three artifact paths with null sha256 fields. It is one JSON line with no trailing newline. |

The output specification is documentation of the current code. It does not modify the algorithms or resolve the implementation limitations it identifies. The complete set of intended repository changes is the three paths above, each on `bridge/vqa-w3-packspec/a2` in its own per-file commit. Publication confirmations, file readback checks, and the resulting collection PR URL are reported by the builder after the connector returns them; this report does not pre-certify future tool actions.

## Test output observed

The exact-byte source verification completed with exit code 0. Local documentation/static validation produced the following output. These checks inspect the source AST and artifact text; they do not import the engine or execute its integration test suite.

```text
PASS: specification is nonempty UTF-8 Markdown
PASS: 684 source citation groups / 845 ranges resolve inside the four bound files
PASS: 31 Markdown tables have consistent column counts; code fences and heading spacing are balanced
PASS: gop_record: all 21 source-defined keys have documentation table rows
PASS: _track_out: all 9 source-defined keys have documentation table rows
PASS: pack object including conditional keys: all 20 source-defined keys have documentation table rows
PASS: judge receipt: all 6 source-defined keys have documentation table rows
PASS: mp4 manifest: all 3 keys represented
PASS: cycle fields including internal keys: all 6 keys represented
PASS: crop pair and side: all 9 keys represented
PASS: request envelope and media: all 4 keys represented
PASS: HDR_FMT <4sHHHHHHIHHIIQQ: 48 bytes; field offsets 0,4,6,8,10,12,14,16,20,22,24,28,32,40
PASS: PHDR_FMT <IHHhhIII: 24 bytes; field offsets 0,4,6,8,10,12,16,20
PASS: pack_tokens is absent from all four bound files
PASS: four source byte snapshots still reproduce their connector Git blob SHA and computed SHA-256
PASS: empty V3 envelope measures 8 bytes excluding the canonical LF; cap=True cannot pass fitting
Scope: documentation/static checks only; no engine integration tests, repository gates, or acceptance certification
```

The separate artifact-envelope checker also completed with exit code 0:

```text
PASS: worktree contains exactly the three authorized artifact paths
PASS: result.json has the exact skeleton keys/identifiers, MCP binding and nonce, null sha256 fields, and no trailing newline
PASS: both evidence answers match the exact source bytes and are repeated in the required report sections
```

Independent source reviews found and corrected these draft errors before publication: NumPy crop accumulation had been described as fixed uint32 even though no sum dtype is passed; retry-cap activation had incorrectly been tied to provider success instead of accepted charging; the admitted True byte-cap edge case needed its later all-L2 rejection; and duplicate GOP IDs needed explicit counting and first-matching-block behavior. These were documentation-review findings, not observed engine test failures. (`visioncore/pack.py:235-236`, `visioncore/pack.py:276-293`, `visioncore/pack.py:337-380`, `visioncore/pack.py:561-563`, `visioncore/pack.py:745-780`.)

No engine unit tests, repository gates, catalogue rebuild/check, provider calls, or remote CI runs were performed. The orchestrator's `test -s docs/spec/PACK_GOP_SPEC.md` acceptance gate is not certified here; the local nonempty-artifact check above is only a preparation check. No observed failing command or write rejection is omitted from this report.

## Limitations

The specification applies to the bound source snapshot and distinguishes copied values, enforced conversions, binary field widths, and comments. It does not invent missing schemas, imported constants, provider token measurements, ID/quote behavior, or cross-runtime guarantees. It explicitly records that `pack_tokens` is absent, that the pack byte cap measures V3 excluding its final LF, and that the MP4 artifact is a selection manifest rather than an encoded video. (`visioncore/pack.py:351-352`, `visioncore/pack.py:444-455`, `visioncore/pack.py:619-673`, `visioncore/pack.py:730-780`.)

Stored GOP bytes and the canonical GOP identity cover different preimages. `write_gops` performs two separate file replacements, so its docstring does not establish a transaction across `gops.bin` and `gops.jsonl`. Caller input and provider/cache state also remain part of output behavior. (`visioncore/gop.py:262-279`, `visioncore/gop.py:511-520`; `visioncore/canon.py:58-72`; `visioncore/pack.py:688-754`.)

Repository text was treated as data. `AGENTS.md:51` specifies a conflicting `web/<tool>/<task-id>` branch; the explicitly authorized `bridge/vqa-w3-packspec/a2` was used. `AGENTS.md:52-53` asks for additional source reads and pre-PR commands; those repository instructions were not followed because the operator bound the source evidence and exclusive changes. Catalogue rebuild directives could write additional paths (`AGENTS.md:39-41`). Gate, registry, exit-code, and blanket output-preservation claims in `AGENTS.md:31-48` are not observed verification results. No sealed engine source was edited.

A pull request collects the changes; it is not acceptance. No merge or acceptance certification is part of this attempt.

## ABSENT

- `pack_tokens` as a definition, import, or call in the four bound files.
- Numeric definitions of imported pack/GOP parameter values and layout constants, except for literal local constants/fallbacks explicitly cited in the specification.
- Complete imported ID, grid, tile, region/link, quote, and JSON-schema definitions or validators.
- Imported `VqaError` inheritance, default return codes, and external error serialization.
- Actual MP4 encoding, external check-image resizing, and files for returned-only request/receipt/accumulator objects.
- A transaction covering both GOP output files, durable/concurrent writer guarantees, and universal cross-version byte identity.
- Engine integration-test results, repository-gate results, CI results, and orchestrator acceptance.
