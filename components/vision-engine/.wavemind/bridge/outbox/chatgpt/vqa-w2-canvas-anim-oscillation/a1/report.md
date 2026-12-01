# Builder report: vqa-w2-canvas-anim-oscillation / a1

## Source evidence

- Repository: `oguirado/vision-engine`.
- Requested and explicitly read ref: `bridge/integration`.
- Observed source commit: `05f98d8426c99470ee7af941ae3020c0f0d74d95`, resolved with the GitHub connector before source reads.
- Binding: `PROMPT-ID vqa-w2-canvas-anim-oscillation a1 a4f3ccc591a747fb`.
- All task and bound source files below were read with explicit `ref="bridge/integration"`, then fetched with explicit `ref="05f98d8426c99470ee7af941ae3020c0f0d74d95"`. Their contents and blob SHAs matched in every comparison.
- The task card and metadata were read first. They record the older commit `2a07acb0fbf4940f784037853cb9b696e1b4bdad` (`.wavemind/bridge/inbox/chatgpt/vqa-w2-canvas-anim-oscillation/a1/task.md:10` and `.wavemind/bridge/inbox/chatgpt/vqa-w2-canvas-anim-oscillation/a1/task.json:1`). The current prompt expressly requires resolving the current ref; that instruction governs the branch base and source binding.
- The GitHub connector exposed explicit-ref file reads, branch creation from a commit, explicit-branch per-file create/update operations, and pull-request creation before any repository write.

| File actually read | Git blob SHA-1 returned by the connector |
|---|---|
| `.wavemind/bridge/inbox/chatgpt/vqa-w2-canvas-anim-oscillation/a1/task.md` | `575d017d2f92c1e890c85672eb5c17b5fb0872f9` |
| `.wavemind/bridge/inbox/chatgpt/vqa-w2-canvas-anim-oscillation/a1/task.json` | `15bfe1fd15d7f2c45d3f2d0e762e37bb16d25cf4` |
| `eval/gui_synth/raster.py` | `93f790001579e55c70e1489c78883ef2772383f9` |
| `eval/gui_synth/labels.py` | `468301e77fa5278e56b1d35f432b1d7bba9c7cea` |
| `visioncore/desc.py` | `2287e5da447e227e0a6c298b60ea9008fead5d1e` |
| `visioncore/change.py` | `3f3572d91f06b59ab5744a47c37f3c0acd62c4e0` |
| `docs/spec/S1_DESCRIPTOR_SPEC.md` | `f55c337a6a33aee4bbdc2dd30135aca9c8b2a488` |
| `docs/spec/S2_CLASSIFY_SPEC.md` | `0d9818bd8cd0150314a197e654e28de5af82f495` |

**CITED count and limitation:** the task card's line 4 reports 1855 DEV canvas_anim tile-frames predicted as FLICKER with CHANGED truth and attributes that count to the campaign false FLICKER diagnosis. The original diagnosis was not located in the inspected repository material. The investigation cites the task-card transcription explicitly and marks the missing primary evidence, denominator and campaign configuration AUSENTE. It does not replace this count with unrelated aggregate benchmark statistics.

A supplementary read-only search examined relevant repository/docs/eval/catalogue/S2-hyperbook listings and candidate text files at explicit `bridge/integration`. This was a bounded search, not proof of repository-wide absence. One candidate, `eval/v2eval/results.json`, returned empty content from `fetch_file`; its contents were not inspected or used. All required task and bound-source reads succeeded.

The S2 specification contains old implementation line references (`docs/spec/S2_CLASSIFY_SPEC.md:7-12,385-388`). Implementation claims in the new investigation use the currently read rule at `visioncore/change.py:343-345`, not those inherited line references. Parameter defaults are CITED from `docs/spec/S2_CLASSIFY_SPEC.md:115-118`, not represented as observed campaign parameters.

## Evidence answers

E0 (request_index 0), SHA-256 of the exact bytes of `eval/gui_synth/raster.py` at `bridge/integration`:

```text
ba9c75df8334d50296fb7c8b4d8d3f7ff81117a8330b68d3e3ae1ffadeb90cd9
```

The source was fetched with `encoding="base64"`, decoded without newline normalization, and hashed. Its 4950 bytes reproduce the connector's Git blob SHA-1 `93f790001579e55c70e1489c78883ef2772383f9`; the UTF-8 decoding exactly matches the separately retrieved text.

E1 (request_index 1), verbatim line 131 of `eval/gui_synth/raster.py`, excluding its line terminator. The eight leading spaces are retained:

```python
        a[y:y+bh,x:x+bw]=texture(bw,bh,scene['seed']^(i*7919))
```

E2 (request_index 2), verbatim line 54 of `visioncore/desc.py`, excluding its line terminator:

```python
def xh64_of(block):  # @anchor:vc.s1.xh64_of
```

## Changes

| Allowed path | Purpose |
|---|---|
| `docs/spec/CANVAS_ANIM_FALSE_FLICKER.md` | Investigates chroma cancellation, aggregate quantization, signature confidence and Hamming allowance, the exact rule-3 candidate and motion veto, conditional DERIVED probabilities, falsifiable host checks, and two integer-only proposals with cursor-blink risks. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w2-canvas-anim-oscillation/a1/report.md` | Records the actual source binding, evidence answers, work, observed verification and limits for collection. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w2-canvas-anim-oscillation/a1/result.json` | Supplies the exact bridge-result-v1 schema, unchanged identifiers, nonce, evidence answers, all three artifacts with null sha256 fields, and collection signal. |

These are the complete task write paths. The two classifier changes are proposals within the investigation; no engine implementation change is included.

The new investigation distinguishes exact pixel equality, fresh hash equality, full perceptual-field equality, zero residual and an accepted residual tolerance. It also explains why a naive hash comparison fails on the supported lazy path and why later hash filling cannot repair independently copied S2 history (`visioncore/desc.py:79,99-127`; `visioncore/change.py:106-110,309,316,478-480`).

## Test output observed

No renderer, engine, scene-generation, Monte Carlo, regression suite or benchmark was run. No frames or images were created or written to disk. Mathematical values were evaluated directly from formulas, without importing or executing repository code.

The source-byte verification command completed with exit code 0 and printed:

```json
{"raster_byte_count":4950,"raster_git_blob_sha1":"93f790001579e55c70e1489c78883ef2772383f9","git_blob_matches":true,"utf8_matches_base64":true,"evidence_answers":[{"request_index":0,"answer":"ba9c75df8334d50296fb7c8b4d8d3f7ff81117a8330b68d3e3ae1ffadeb90cd9"},{"request_index":1,"answer":"        a[y:y+bh,x:x+bw]=texture(bw,bh,scene['seed']^(i*7919))"},{"request_index":2,"answer":"def xh64_of(block):  # @anchor:vc.s1.xh64_of"}]}
```

Source consistency checks observed: all eight task/bound source content-and-blob comparisons matched the resolved source commit. The new document's citation-range check found 86 full-path citation occurrences and no missing loaded source or out-of-range line number. This checks references, not the truth of every prose statement; the reasoning was also reviewed against the source and independently checked for the probability model and hash lifecycle.

A formula-only arithmetic command completed with exit code 0. It evaluated the stated uniform-noise moments, normal-CDF signature model and finite binomial sums. Selected actual output:

```text
noise_variance = 85.25
noise_mu4 = 13064.5625
mean_abs_noise_delta = 10.65625
P(H<=5), s=16: 1.399089663608461e-11
P(H<=5), s=32: 3.5624411117148777e-08
P(H<=5), s=64: 0.02599713171204906
P(H<=5), s=128: 0.9999781149930328
```

These are DERIVED values under the document's assumptions, not observed tile frequencies. The normal approximation is coarse for the smallest subblocks, and the independent-bit approximation omits the shared tile mean's correlations.

Prepared-content validation also completed with exit code 0. Its observed assertion results were:

```text
schema_and_identifier_checks: PASS
allowed_artifact_paths: PASS
all_sha256_fields_null: PASS
evidence_answers: PASS
result_one_line_no_trailing_newline: PASS
document_nonempty: PASS
proposal_count: 2
required_report_sections: PASS
```

The orchestrator's `test -s docs/spec/CANVAS_ANIM_FALSE_FLICKER.md` acceptance gate was not executed or certified here. Each committed file is read back on the explicit writer branch after writing; post-write confirmation is reported in the final collection reply. No future test result is represented as an already observed result in this report.

No VM or host timing measurement is reported. Any later virtual-machine timing must be labeled VM rather than MEASURED.

## Limitations

The task-card count is not a reproduced campaign result. The frequency model replaces deterministic, seed-coupled low-bit fields with an explicit iid model conditional on geometry and masks. It preserves exact chroma algebra, differentiates scalar-bin equality from residual tolerance, and separates lag-two return probability from the joint lag-one/lag-two FLICKER candidate.

Neither proposal establishes cursor recall across arbitrary periods or changing backgrounds. The hash proposal requires valid exact hash history; the luma-SAD alternative needs a correctly owned lag-two pixel plane and can miss chroma-only differences. Their efficacy, overhead and integration behavior remain for host falsification. A pull request is collection, not acceptance.

The older source identifier in task metadata and the stale S2 specification citations are retained as discrepancies rather than silently substituted for the source actually read.

## ABSENT

AUSENTE in the inspected evidence:

- The primary campaign false FLICKER diagnosis, matching denominator, baseline revision/profile and complete frame/tile breakdown.
- Calibrated probabilities for the actual deterministic noise, mask mixture, coverage and padding.
- The campaign caller's effective parameters, luma availability, eager/lazy hash ordering and buffer ownership.
- Existing exact-hash validity/history semantics or lag-two luma ownership for the proposed extensions.
- Reproduction of 1855, regression results, actual fix improvement, measured resource costs and orchestrator acceptance.

Evidence requests E0, E1 and E2 are all present; none required an ABSENT answer.
