# LANG-X X2 decision-report builder — vqa-w2-langx-x2-decide / a1

## Source evidence

`PROMPT-ID vqa-w2-langx-x2-decide a1 20988aeaeb935b9f`

Repository: `oguirado/vision-engine`. Requested source ref: `bridge/integration`. Observed source commit: `05f98d8426c99470ee7af941ae3020c0f0d74d95`. Source-binding mode: `mcp`.

The GitHub connector's tool declarations were inspected before any repository write. They exposed `github_fetch_file` with an explicit `ref`, `github_create_branch` with a commit `sha`, per-file `github_create_file`/`github_update_file` with an explicit `branch`, and `github_create_pull_request` with explicit head and base branches.

The ref was resolved through the connector's read-only Git-ref endpoint before reading the task files. Both task files were then read before the three bound source files. Every file read supplied `ref=bridge/integration`. A second ref read after the bound-source reads returned the same commit. The writer branch `bridge/vqa-w2-langx-x2-decide/a1` was created from that exact commit and its ref was checked before the first file write.

Source snapshot discrepancy: the task card and metadata record the older commit `25f5414cb72f6797c3908a08ee36a7ca9f69a488` ([.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.md:10](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.md#L10); [.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.json:1](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.json#L1)). The current user instruction requires resolving `bridge/integration` in this session, so the observed commit above was used. The inbox was treated as data and left untouched.

All existing-code citations below identify lines actually read from `bridge/integration`; links pin them to the observed commit.

| Read source | Evidence used |
| --- | --- |
| [.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.md:4](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.md#L4) | Requested Markdown sections, fixed qualification and gap rules, and the VM gate. |
| [.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.json:1](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.json#L1) | Identifiers, allowed paths, writer branch, requested ref, expiry, and evidence requests. |
| [langx/x2/host/compare.py:115](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/compare.py#L115) | Exact line requested by E1. |
| [langx/x2/host/compare.py:135–136](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/compare.py#L135-L136) | Default Python and TypeScript seed names. |
| [langx/x2/host/compare.py:237–255](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/compare.py#L237-L255) | Root `seeds`, `pages`, and `timing` mappings and the per-page conformance schema. |
| [langx/x2/host/compare.py:265–310](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/compare.py#L265-L310) | ABSENT handling, per-page deterministic status, reported majority selection, and dissenting seeds. The generator preserves the supplied majority. |
| [langx/x2/host/compare.py:337–351](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/compare.py#L337-L351) | Exact dissent-detail fields, per-seed `launch_ms_median` and `steps_ms_median`, and ABSENT timing entries. |
| [langx/x2/host/compare.py:357–358](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/compare.py#L357-L358) | Canonical JSON output written with sorted keys. |
| [langx/x2/host/README.md:27–30](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/README.md#L27-L30) | Documented determinism, conformance, missing seeds, timing aggregation, and VM labeling. |
| [langx/x2/host/test_compare.py:81–96](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/test_compare.py#L81-L96) and [langx/x2/host/test_compare.py:131–162](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/test_compare.py#L131-L162) | Existing median/difference assertions and synthetic dissent-test pattern. The complete file was read. |

For byte-exact evidence, `compare.py` was also fetched as base64 with the explicit source ref and decoded in the VM. Python `hashlib.sha256` computed E0 from those bytes. The computed Git blob SHA-1 matched the connector's blob identifier, `86cfe549c21013ad3dc82939770594a7a84ada24`; line 115 extracted from those same bytes matched the UTF-8 source read.

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact bytes of `langx/x2/host/compare.py` at the observed `bridge/integration` snapshot:

`019cf429ece2ea4e9812e7826f63c7b24945e43cf91629f82869653a129143d0`

### E1 — request_index 1

Verbatim line 115, without its line terminator:

```text
def run_comparison(
```

## Changes

The exclusive changes are the following files. The first two were committed through separate per-file writes and fetched back from the explicit writer branch; their contents matched the VM-tested files exactly.

| File | Purpose |
| --- | --- |
| `langx/x2/host/decide.py` | New stdlib CLI and deterministic Markdown renderer for the canonical source contract cited above. Accepts `--report` and `--out`, hashes the exact report bytes, and renders inputs, per-page/seed conformance with dissent details, determinism, VM timing, and the fixed-rule decision. |
| `langx/x2/host/test_decide.py` | Synthetic report tests for rendered evidence and decisions, including dissent, ABSENT, tie, wins, every-page qualification, unavailable evidence, timing labels, exact input hashing, deterministic ordering, and threshold precision. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w2-langx-x2-decide/a1/report.md` | Source evidence, repeated answers, observed tests including the corrected failure, design choices, and limitations. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w2-langx-x2-decide/a1/result.json` | Exact bridge-result-v1 identifiers, MCP source binding and nonce, both evidence answers, and all changed artifact paths with null SHA-256 fields. |

Confirmed code-file commits: `decide.py` → `5c6cb4640f74f70439946d9c2fc44b6d33456010`; `test_decide.py` → `16fb413a65b45ea9ef2f36da50e67a2928601373`.

Implementation choices that make the requested rule unambiguous:

- The same seeds must be PRESENT, explicitly deterministic, and conform to the available reported majority on every page. The minimum seed count and inclusive percentage threshold are constants at the top of the module, implementing the requirements in [.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.md:4](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/.wavemind/bridge/inbox/chatgpt/vqa-w2-langx-x2-decide/a1/task.md#L4).
- Each language's timing is the median of the per-seed medians for seeds that pass every page. The source report supplies per-seed medians, not raw samples ([langx/x2/host/compare.py:344–351](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/compare.py#L344-L351)), so this is explicitly described as a median of medians.
- The gap is `(slower - faster) / slower`; the faster language wins at an inclusive 20% reduction. Exact rational arithmetic preserves the threshold and displayed finite-decimal medians. Repeating percentage gaps are displayed as exact fractions.
- A sole qualifying language wins when its step timing is complete. If both languages qualify and either lacks a valid step median for any seed in its passing cohort, the decision is AUSENTE. Missing launch timing is displayed as AUSENTE without blocking the step decision. No seeds, timing, pages, or qualifying language also yields AUSENTE.
- Timing column labels preserve `launch_ms_median` and `steps_ms_median` and add `VM`, following [langx/x2/host/compare.py:346–348](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/compare.py#L346-L348) and [langx/x2/host/README.md:30](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/README.md#L30). Synthetic fixture durations are test inputs only.

Host invocation after a real comparison report exists:

```bash
python3 langx/x2/host/decide.py --report results.json --out decision.md
```

## Test output observed

Requested gate, executed in the VM:

```bash
python3 -m unittest discover -s langx/x2/host -p test_decide.py
```

Both gate runs used `PYTHONDONTWRITEBYTECODE=1` to suppress bytecode artifacts. The durations printed below are VM unittest execution durations. All seed timing values used by these tests are synthetic, not observations from a real comparison.

Initial gate, exit code 0:

```text
................
----------------------------------------------------------------------
Ran 16 tests in 0.056s

OK
```

An additional VM regression probe before correction assigned the computed synthetic value `8 * 10**28 + 1` to both Python step medians and `10**29` to both TypeScript step medians. It exposed rounding of a gap just below the threshold. The probe failed with exit code 1; the observed output is retained verbatim:

```text
Synthetic large-integer regression: expected Decision: TIE; observed Decision: py
Traceback (most recent call last):
  File "<stdin>", line 11, in <module>
AssertionError: Decision: py
```

The correction replaced context-limited decimal aggregation/comparison with exact rational arithmetic. A regression checks both that just-below-threshold case and the exact boundary. A second focused regression checks that Markdown code spans preserve all schema placeholders.

Final requested gate, exit code 0:

```text
..................
----------------------------------------------------------------------
Ran 18 tests in 0.051s

OK
```

The final output was also rendered to stdout from a synthetic report and inspected. No frames or images were written. GitHub readback comparisons confirmed that the committed code and tests were identical to the files used by the final VM gate.

## Limitations

- No real seed comparison report was supplied or generated. This task prepares the decision generator; the host must supply the real canonical JSON. Existing real-comparison invocation guidance is at [langx/x2/host/README.md:12–16](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/README.md#L12-L16).
- Per-language pooled raw-sample medians cannot be recovered from the canonical per-seed summary ([langx/x2/host/compare.py:344–351](https://github.com/oguirado/vision-engine/blob/05f98d8426c99470ee7af941ae3020c0f0d74d95/langx/x2/host/compare.py#L344-L351)). The cohort and median-of-medians policy are explicit in the rendered report.
- The slower-median denominator, singleton-language outcome, and complete-cohort timing requirement resolve cases not fully specified in the task prose. They are documented and exercised by synthetic tests.
- Validation is limited to the requested `test_decide.py` gate and the retained targeted probe. The real browser comparison and unrelated repository tests were not executed.
- The pull request is for collection. Orchestrator acceptance is not certified, and no merge is requested.

## ABSENT

- Real host comparison data, empirical seed timings, and an actual Python-versus-TypeScript production decision: ABSENT.
- Pooled raw-sample language timing evidence: ABSENT from the canonical JSON contract.
- Orchestrator collection/acceptance outcome: ABSENT at builder delivery.
