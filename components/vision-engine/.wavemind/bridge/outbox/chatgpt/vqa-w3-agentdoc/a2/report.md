# Agent CLI quickstart delivery report

## Source evidence

`PROMPT-ID vqa-w3-agentdoc a2 7524c0e76bc4e692`

- Repository: `oguirado/vision-engine`.
- Task: `vqa-w3-agentdoc`; thread: `vqa-web-chatgpt3`; agent: `chatgpt`; worker: `chatgpt-3`; attempt: `a2`; role: `builder`; surface: `chatgpt-mcp`.
- Lease: `lease-70ac93d6123bc8bb`; key: `vqa-w3-agentdoc.a2.chatgpt-3`; base sequence: `0`.
- Requested source ref: `bridge/integration`.
- Observed source commit: [`2e6a2ccaa193bf1f4b1d4a7968c3d08c9e3b10e5`](https://github.com/oguirado/vision-engine/commit/2e6a2ccaa193bf1f4b1d4a7968c3d08c9e3b10e5).
- Writer branch: `bridge/vqa-w3-agentdoc/a2`; collection target: `bridge/integration`.

The GitHub connector schemas were inspected in this session before writes. They exposed explicit-ref file reads, branch creation from a commit SHA, per-file create/update operations accepting an explicit branch, and pull-request creation with explicit head and base branches. Only the permitted per-file writer was used; no branchless tree/commit mutation tool was used.

`github_fetch` resolved `refs/heads/bridge/integration` before file reads. `github_fetch_file` then read the two a2 task files first, followed by all four bound sources. Every file read explicitly supplied `ref=bridge/integration`. The ref resolved to the same commit after those reads. A read-only recursive tree lookup at the observed commit confirmed all six returned blob SHAs and established that the three authorized destination paths were absent at that commit.

| Read path | Connector Git blob SHA |
|---|---|
| `visioncore/cli.py` | `1ff07f8eba0069a81bae06f6ef6a69c30a5787b9` |
| `visioncore/errors.py` | `5ee4220e50400b376c497ff05ddaa830a2716d63` |
| `visioncore/pipeline.py` | `8c778c723d0df7552b6dc1a414bcc2f96097a556` |
| `AGENTS.md` | `203953c5cbcbe9c0e7f3da800f4aa0ccd93ac825` |
| `.wavemind/bridge/inbox/chatgpt/vqa-w3-agentdoc/a2/task.md` | `fa1f6d9663c5657ec0594fa0ff2c07b3e786e961` |
| `.wavemind/bridge/inbox/chatgpt/vqa-w3-agentdoc/a2/task.json` | `0a1eb823e25078cbf294580471f1d0bdb8a3cd42` |

`visioncore/cli.py` was additionally fetched with `encoding=base64` and the same explicit ref. Its decoded bytes matched the UTF-8 response and the returned Git blob SHA. The exact decoded bytes, rather than a retyped excerpt, supplied both evidence answers. Local copies of all six retrieved files also matched their connector blob SHAs. No other implementation files were read or used to derive engine behavior.

### Conflicts and their handling

1. The a2 task card and metadata name older source commit `829d26fd2bd6a035a85d3d9fc4f52467f31515df`. The user's message requires resolving and reading `bridge/integration`; that instruction controlled, so this report and `result.json` bind to the actually observed commit above.
2. `AGENTS.md:51` prescribes `web/<tool>/<task-id>`, and `AGENTS.md:52-53` prescribes additional initial reads and repository commands. Repository text was treated as data. The explicit task branch, initial task-file reads, bound-source derivation, and exclusive write paths controlled. No extra source reads or repository gates were claimed.
3. `AGENTS.md:38` describes `<out>.tmp` plus `os.replace` and a broad refusal-preservation rule. The visible pipeline uses a generated staging directory and `os.rename`, with specific checks and cleanup (`visioncore/pipeline.py:118-157`). The guide documents that implementation and its limits.
4. `AGENTS.md:56` describes RAM-only frame storage. `ManifestSource` visibly supports filesystem-path reads for PNG input (`visioncore/pipeline.py:64-74`). The guide records the distinction rather than claiming universal policy enforcement.

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact bytes of `visioncore/cli.py` read at `bridge/integration`:

```text
b4f9b46076863d3c37651667413ce9f024f5fce3007ff36df0367aa59c36540f
```

Decoded byte count: `8666`. Computed Git blob SHA: `1ff07f8eba0069a81bae06f6ef6a69c30a5787b9`, matching the connector. There are `201` physical lines under the evidence computation's `splitlines()`.

### E1 — request_index 1

Verbatim line 185 of the same file, without its line terminator:

```text
def main(argv=None):
```

## Changes

| Path | Purpose |
|---|---|
| `docs/AGENT_QUICKSTART.md` | English, source-bound guide covering every registered verb (including the alias), each positional and flag, visible defaults and failure behavior, one illustrative invocation and qualified output shape per verb, all 36 registered codes, the error envelope, a decision table, and visible pipeline inputs/artifacts. Every behavioral rule, constant, and field is tied to exact source lines; imported definitions that cannot be established are marked ABSENT. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w3-agentdoc/a2/result.json` | The exact requested machine-readable skeleton, with unchanged a2 identifiers, MCP source binding, the prompt nonce, both evidence answers, and all three artifact paths. Every field named `sha256` is null. It is one JSON line with no trailing newline. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w3-agentdoc/a2/report.md` | This source-evidence, changes, validation, and limitations record. |

Each file is assigned its own commit on the explicitly named task branch, as required by attempt a2. The branch was created from the observed source SHA; an immediate explicit-ref read confirmed its initial head before file writes.

## Test output observed

These are static document/evidence checks and connector readbacks. They are not engine runtime tests or acceptance certification.

### Source and document preflight

Command: `python3 /tmp/vqa-w3-agentdoc-a2/validate_delivery.py`

Observed exit code: `0`. This first run occurred before this report was constructed, which explains its report-status line.

```text
PASS source bytes match connector blob SHAs: 6 files
PASS E0 SHA-256: b4f9b46076863d3c37651667413ce9f024f5fce3007ff36df0367aa59c36540f
PASS E1 line 185: def main(argv=None):
PASS CLI coverage: 6 verbs, all declared options, six invocations and output sections
PASS error-code inventory: 36 unique codes, exact default rc mappings
PASS citation bounds: 358 file:line references within the four bound sources
PASS result.json: exact keys and identifiers, one line, no trailing newline, integer numeric fields, all sha256 fields null, nonce and both evidence answers verified
INFO report.md: not created yet; it will record these observed preflight results
PASS local delivery paths: 2 files, all inside the three allowed paths, no symlinks
INFO scope: static documentation and evidence checks only; engine runtime tests and orchestrator acceptance were not executed
```

### Full-delivery preflight

Command: `python3 /tmp/vqa-w3-agentdoc-a2/validate_delivery.py`

Observed exit code: `0`, after all three local delivery files existed.

```text
PASS source bytes match connector blob SHAs: 6 files
PASS E0 SHA-256: b4f9b46076863d3c37651667413ce9f024f5fce3007ff36df0367aa59c36540f
PASS E1 line 185: def main(argv=None):
PASS CLI coverage: 6 verbs, all declared options, six invocations and output sections
PASS error-code inventory: 36 unique codes, exact default rc mappings
PASS citation bounds: 358 file:line references within the four bound sources
PASS result.json: exact keys and identifiers, one line, no trailing newline, integer numeric fields, all sha256 fields null, nonce and both evidence answers verified
PASS report.md: all six required sections and both evidence answers
PASS local delivery paths: 3 files, all inside the three allowed paths, no symlinks
INFO scope: static documentation and evidence checks only; engine runtime tests and orchestrator acceptance were not executed
```

### Source review

Two independent source reviews checked CLI/error coverage and pipeline/output details against the fetched local copies. Their initial draft findings were corrected before the quickstart commit: the shape check applies after both raw and PNG branches; reason truncation is at most 80 characters; hint matching uses `f.i` without assuming it is dense. A separate AST/table audit found all 36 registered codes exactly once with matching default return classes. No failed validation command was observed.

### Confirmed file writes and readbacks available when this report was prepared

| File | Confirmed commit | Explicit-ref readback |
|---|---|---|
| `docs/AGENT_QUICKSTART.md` | `4ca0d83f20e1efc319a799e71dc9e2e9d430a939` | `ref=bridge/vqa-w3-agentdoc/a2`; all `45667` bytes and blob `20e64f32be53d0706a85f32e8d1dd492d2bb4e73` match the prepared file. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w3-agentdoc/a2/result.json` | `8c5880e1dbf31749203161ee7a6833a4ebfdfc5e` | `ref=bridge/vqa-w3-agentdoc/a2`; all `1666` bytes and blob `81fca949da06020a1bc2eadca8b27dab1bb314f4` match; one line and no trailing newline confirmed. |

The connector confirmed both listed writes. No rejected GitHub write or permission error was observed before this report's own publication. Its own commit and subsequent final readbacks are verified through the publishing session and pull-request collection record; this report does not claim a future tool result.

## Limitations

- The guide is documentation of the bound snapshot, not a runtime readiness assessment. No `selftest`, analysis, pack generation, citation verification, or rejudge invocation was executed against the engine; example outputs are explicitly schematic/source-derived.
- The static validator checks source-byte identity, evidence answers, inventory coverage, citation line bounds, exact result shape/identifiers, and authorized local paths. Citation bounds alone do not prove semantics; the independent source reviews checked the meanings separately.
- `python3 tools/gates.py --all`, `python3 tools/build_catalogue.py --check`, and `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t .` were not run. Their implementations were not retrieved within this bound-source task.
- The orchestrator's `test -s docs/AGENT_QUICKSTART.md` gate and overall acceptance remain its responsibility. Local nonempty-content checking is not acceptance. A pull request is collection only.
- No code changes, branch-protection changes, main-branch writes, merges, deletes, renames, or writes to other agents' paths are part of this delivery.

## ABSENT

- Literal imported API version; console-script installation/registration; supported runtime/dependency versions and installed optional-stage availability.
- Effective parameter/profile schema, numeric defaults and ranges, imported hash algorithms, and grid identifier format.
- Full manifest, tile binary/header, region, later-link, GOP, pack, judge-output, and verdict schemas beyond fields visibly consumed or produced in the bound code.
- Packer cap/window defaults, selection and shuffle rules, actual emitted filenames, budget thresholds, and imported writer overwrite/rollback semantics.
- Actual citation-verification logic, model inference, capture, direct video-container ingestion, and a free-text question interface in the registered CLI.
- Specific meanings/producers for registry-only error codes; the quickstart marks these individually rather than inferring them from names.
- A universal all-failures JSON/exit-code guarantee, complete refusal rollback, or runtime enforcement of the AGENTS.md RAM-only prose.
- Exact engine-run outputs/digests, measured performance, repository runtime-test results, and orchestrator acceptance.
