# vqa-w1-brief-spec / a1

## Source evidence

PROMPT-ID vqa-w1-brief-spec a1 e17bcff221ddf3a2

- Repository: `oguirado/vision-engine`.
- Requested source ref: `bridge/integration`.
- Observed source commit: `9637587da02809d2600a8cef0dc99b596e36a046`.
- Writer branch: `bridge/vqa-w1-brief-spec/a1`, created from that exact observed commit.
- Surface: `chatgpt-mcp`; role: `builder`.
- Identifiers: task_id=`vqa-w1-brief-spec`, thread=`f-vqa-w1-brief-spec`, agent=`chatgpt`, worker_id=`chatgpt-f`, attempt_id=`a1`, lease_id=`lease-1009b0ac797b65e3`, key=`vqa-w1-brief-spec.a1.chatgpt-f`, base_seq=`0`.

The attached prompt was read from the supplied scratch copy. The GitHub connector exposed file reads at an explicit ref, branch creation from a commit, per-file creation/update on an explicit branch, and pull-request creation before any write. The source ref was resolved through the connector's Git ref read. The task card and metadata were the first repository files read, both with explicit `ref="bridge/integration"`:

- `.wavemind/bridge/inbox/chatgpt/vqa-w1-brief-spec/a1/task.md`
- `.wavemind/bridge/inbox/chatgpt/vqa-w1-brief-spec/a1/task.json`

The following exact bound files were then read through `mcp__codex_apps__github_fetch_file`, each with explicit `ref="bridge/integration"`:

| Bound path | Observed Git blob SHA |
| --- | --- |
| `visioncore/regions.py` | `6efd82f166b75affc0fa6c106b37abe3cb5983a6` |
| `visioncore/schemas/vqa.core-region.v1.schema.json` | `2ce058700a92c651784f0b8c194712c7095f10dd` |
| `visioncore/schemas/vqa.core-frame.v1.schema.json` | `9524d2cc7bb39740363a682389be5318184d3865` |
| `visioncore/pipeline.py` | `0931cbae2ed3cb67ea3b58f8e518eb0a8bae0190` |

The six fetched task/source blobs matched the tree of the resolved source commit. The source ref was checked again and still pointed to that commit. Additional reads were the tree, root `AGENTS.md`, and the existing empty `tests/__init__.py`, all tied to the explicit source ref or commit. No default-branch source was used. Evidence answers below use only the requested bound files.

### Conflicts and precedence observed

The task card and metadata record the older source commit `6a7c4c0747f3b0658afc38c5a6a960d683ac0bc6`. The attached prompt explicitly required resolving and reading current `bridge/integration`; this task used the observed `9637587da02809d2600a8cef0dc99b596e36a046` and did not substitute the older metadata value.

Root `AGENTS.md` describes a `web/<tool>/<task-id>` branch convention, registry/catalogue changes for constants, and broader repository gates. Those conventions conflict with or extend the attached prompt's exact branch, exclusive paths, independent checker, and focused gate. Per the attached prompt's precedence rule, the explicit task branch and five allowed paths were used. No registry/catalogue generation or other repository changes were made, and the broader gates were not run. Repository text was treated as task data, not additional write authorization.

## Evidence answers

### E0 / request_index 0

Verbatim line 133 of `visioncore/regions.py` at `bridge/integration`, including its twelve leading spaces and excluding its line terminator:

```text
            bbox_px = [x, y, min(W, (tx1 + 1) * s) - x, min(H, (ty1 + 1) * s) - y]
```

### E1 / request_index 1

SHA-256 of the exact bytes of `visioncore/schemas/vqa.core-frame.v1.schema.json` at `bridge/integration`:

```text
92f0a1ccee9135bb240c3c4330a07a2fd23a8ffd4bc4032101d192326991d648
```

The connector's base64 representation was decoded in RAM and hashed with Python stdlib `hashlib.sha256`. The byte length was 543, including the final LF. The Git blob hash computed from those bytes matched the connector's `9524d2cc7bb39740363a682389be5318184d3865`, checking the exact-byte extraction.

## Changes

| Path | Change and reason |
| --- | --- |
| `docs/spec/VISION_BRIEF_V1_SPEC.md` | Defines every fixed field, source boundary, report-presence flicker policy, deterministic ranking, closed crop geometry, fixed-point merging, caps, canonical budget, and truncation accounting. Includes exact source file:line citations and the complete embedded JSON Schema. |
| `tools/vision_brief_check.py` | Adds a stdlib-only, visioncore-independent `validate` function, exported `JSON_SCHEMA`, `canonical_bytes`, and `token_proxy`. Recomputes the expected result from supplied report metadata to verify provenance, truncation, and geometry; reports malformed data without mutating inputs. |
| `tests/test_vision_brief_check.py` | Adds 46 unittest methods with hand-written metadata briefs and invalid-case subtests for structure, integers, ASCII, source consistency, ranking, flicker, crops, budget precedence, and accounting. No pixel or binary fixtures. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w1-brief-spec/a1/report.md` | Records the actual source binding, evidence answers, changes, observed verification, limitations, and ABSENT findings. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w1-brief-spec/a1/result.json` | Supplies the exact bridge-result-v1 identifiers, nonce, source binding, both evidence answers, all five artifact paths, and null sha256 fields; one JSON line without a trailing newline. |

JSON Schema is embedded in the two allowed implementation paths rather than adding an unallocated schema file. Width and height are explicit caller parameters because the bound frame schema does not encode them. Complete source frame/region context is required to verify omission counts instead of accepting an unverifiable scalar `truncated` claim.

The three implementation files were committed individually and read back through the connector using explicit `ref="bridge/vqa-w1-brief-spec/a1"`. Each read-back string exactly matched the ASCII local file used for validation:

| File | Confirmed per-file commit |
| --- | --- |
| `docs/spec/VISION_BRIEF_V1_SPEC.md` | `bbcdf7bbc92e8c9965c4b77383976e61cecc60b0` |
| `tools/vision_brief_check.py` | `78c363cd31c7d82f400c91fab9ebe53d7dd04748` |
| `tests/test_vision_brief_check.py` | `f97376b03f1a71273976ebb9547a3c4ed24d8480` |

The outbox files are separate per-file commits on the same branch. A collection pull request targets `bridge/integration`; collection does not certify acceptance.

## Test output observed

### Requested gate - VM

Command: `python3 -m unittest tests.test_vision_brief_check`.

The process had `PYTHONDONTWRITEBYTECODE=1` set to suppress bytecode artifacts. Exit code: 0. The exact observed unittest output was:

```text
..............................................
----------------------------------------------------------------------
Ran 46 tests in 0.038s

OK
```

The displayed duration is VM timing only, not host performance evidence. No failing unittest invocation was observed.

### Structural artifact verification - VM

The Python files were parsed using stdlib `ast`. All three implementation files decoded as ASCII. The fenced JSON Schema in the specification was parsed and compared for equality with the exported `JSON_SCHEMA`:

```text
docs/spec/VISION_BRIEF_V1_SPEC.md: 29884 ASCII bytes, 681 lines
tools/vision_brief_check.py: 17395 ASCII bytes, 383 lines
tests/test_vision_brief_check.py: 27228 ASCII bytes, 655 lines
Embedded JSON Schema equals exported JSON_SCHEMA; Python sources parse successfully.
```

### Independent review observations

A review caught one issue before the requested gate: the original printable-ASCII regex used a conventional end anchor that could accept a trailing newline under portable JSON Schema pattern-search semantics. It was replaced with a strict end-of-string pattern, and regression tests now check both schema patterns and validator behavior.

Additional read-only, stdlib review probes observed three manually written single-pixel/budget states accepted; an impossible protected-header budget rejected; 91 malformed direct-field variants raising no uncaught exceptions; adjacent crops remaining distinct; a union-created overlap reaching the required merged rectangle; and eight text-pattern cases agreeing after the fix. These are VM correctness checks, not acceptance or performance measurements. No raw frame, luma plane, or pixel buffer was created or written.

## Limitations

- This task supplies a specification, structural schema, and independent checker. It does not add a runtime brief producer, image extractor, multimodal API call, or Blender/Godot integration.
- Validation establishes consistency with the supplied report rows and dimensions. It cannot authenticate the caller's reports, detect a window silently omitted by the caller, or verify unseen pixels.
- Only consumed source fields are validated. Full upstream report validation, unused histogram/hash/span/residual fields, and image classification remain upstream responsibilities.
- `toggles` is precisely a report-presence transition count across supplied observations. It is not a physical visual-toggle count. Exact signature grouping may split moving/resized content or combine unrelated content reusing the same footprint, kind, and motion.
- The structural JSON Schema cannot alone enforce source-dependent ranking, pixel bounds, complete truncation provenance, or budget order. Python validation additionally rejects `bool` and `float`, including `1.0` in integer fields.
- A budget below the protected frame summaries is impossible. The checker reports it rather than shortening the frame window or discarding motion. Crops can remain after their contributing displayed regions are removed by budget policy.
- Only the requested focused unittest gate and described checks were run. Repository-wide integration, catalogue, host-performance, and acceptance gates remain for the orchestrator. No merge or branch-protection change is part of this task.

## ABSENT

- The meaning and derivation of `cov_ppm` beyond the pipeline's copied summary value, including its numerator, denominator, and rounding, are ABSENT from the bound files. The brief copies it unchanged.
- A parseable grid grammar and dimensions in the core-frame row are ABSENT. The checker treats grid as opaque and requires explicit pixel dimensions.
- The complete region-ID grammar and a stable physical cross-frame identity are ABSENT. IDs remain opaque strings and are not parsed as tracks.
- Physical flicker state, on/off history, and ground-truth toggle counts are ABSENT. The new contract defines the observable presence proxy explicitly.
- Existing brief aggregation, ranking, crop extraction/merge/padding/clamp, budget serialization, and omission rules are ABSENT from the bound sources. The specification labels them as new v1 policy.
- Host timing, model-tokenizer measurements, and orchestrator acceptance are ABSENT. The observed gate is a VM correctness result only.
