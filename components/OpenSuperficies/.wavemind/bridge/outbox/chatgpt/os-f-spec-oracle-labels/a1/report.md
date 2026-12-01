# Report — os-f-spec-oracle-labels / a1

## Source evidence

Prompt binding: `PROMPT-ID os-f-spec-oracle-labels a1 8ec1bbf34364df63`.

- Repository: `oguirado/OpenSuperficies`.
- Requested read ref: `bridge/integration`.
- Observed and rechecked source commit: `cdc8fd910cc2ca766779b629afb99cd85f8946d0`.
- Write branch: `bridge/os-f-spec-oracle-labels/a1`, created with that explicit commit SHA and subsequently resolved to the same commit before file commits.
- Read mechanism: the installed GitHub connector in this chat, with the ref supplied explicitly on every file read; source binding mode is `mcp`.

Before any repository write, the session verified exposure of `mcp__codex_apps__github_fetch_file` with an explicit ref, `mcp__codex_apps__github_create_branch` from an explicit SHA/ref, `mcp__codex_apps__github_create_file` and `mcp__codex_apps__github_update_file` with an explicit branch, and `mcp__codex_apps__github_create_pull_request` with explicit head/base branches.

The first requested file reads were `.wavemind/bridge/inbox/chatgpt/os-f-spec-oracle-labels/a1/task.md` and `.wavemind/bridge/inbox/chatgpt/os-f-spec-oracle-labels/a1/task.json` at `bridge/integration`; their returned blob SHAs were `d70e53044b090de561472d0f45b201de641fc0f1` and `a120f5eafefe185ad4ebcf77ee84f2c66b169e3a` respectively.

Source-binding discrepancy: the task card and metadata record source commit `12fc2baa6830793786be66b487670bd629803bb6`, while this session resolved the requested live ref to `cdc8fd910cc2ca766779b629afb99cd85f8946d0`; the direct user message's explicit-ref resolution rule was followed, and the observed commit is the value in result.json. (`.wavemind/bridge/inbox/chatgpt/os-f-spec-oracle-labels/a1/task.md:9-10`, `.wavemind/bridge/inbox/chatgpt/os-f-spec-oracle-labels/a1/task.json:1`)

All eight bound sources below were then read in full at the explicit requested ref; re-encoding the returned UTF-8 contents and computing the Git blob SHA matched each connector-returned SHA.

| Bound source | Git blob SHA read and verified |
|---|---|
| `bench/oracle/sampler.py` | `0051b63b71f0698daad5e8397d92a27fa4c957dd` |
| `bench/oracle/labels_oracle.py` | `8e4e5830d982a52bc18dce9318af91c3fa2516ab` |
| `bench/oracle/crosscheck.py` | `b1d73b0cef1750aaaba8230a808f2a6cb5b71091` |
| `bench/oracle/label_schema.json` | `202f07926cc5c411c697a30a20372d215737e9b9` |
| `bench/oracle/tests/test_labels_oracle.py` | `de155fa26f6f0b7236682e7ebdcf4edc4f98d51a` |
| `bench/oracle/tests/test_crosscheck.py` | `cd95b6c4a79a2d046d4f1d070ac3e928d4511192` |
| `bench/oracle/tests/test_sampler.py` | `9c0875008cc50a8e383dc7814072ebe1b1844d90` |
| `docs/CU_W6A.md` | `146191af1f607e14141238da3de4366c19ec8dae` |

`bench/oracle/label_schema.json` was additionally fetched with `encoding=base64` at `bridge/integration`; decoding the exact payload reproduced Git blob `202f07926cc5c411c697a30a20372d215737e9b9`, and Python standard-library hashing and line extraction produced E0 and E1.

Independent read-only audits examined sampler, producer/schema, and cross-check rules plus their bound test assertions; the integrated draft was reviewed again, and the identified timing-order, boolean-focus, scroll-axis, and uncovered-strip wording corrections were applied before the specification commit.

## Evidence answers

### E0 — request_index 0

SHA-256 of the exact bytes of `bench/oracle/label_schema.json` at `bridge/integration`:

`fad2c2fbdb63229649f102a08aece162cd2a77f4987dd1fff5f1c4c2c8b7407f`

### E1 — request_index 1

Verbatim line 5 of the same file, with its two leading spaces and without the line terminator in the JSON answer:

```json
  "required": ["schema", "run_id", "event_id", "f0", "f1", "rects", "tiles", "ideal", "mv", "period_ms", "flags", "source", "source_ref", "confidence"],
```

## Changes

| File | Purpose |
|---|---|
| `docs/spec/ORACLE_LABELS_SPEC.md` | Adds the source-SHA-prefixed, cited specification of sampler timing/state, all label fields and validation boundaries, grid/dense Morton ranks, confidence, emissions/flags, motion convention, prereg matching/support, serialization, and bounded absences; ends with coverage or AUSENTE for all 63 rule IDs. |
| `.wavemind/bridge/outbox/chatgpt/os-f-spec-oracle-labels/a1/result.json` | Supplies the exact requested bridge-result-v1 shape and identifiers, observed source binding and nonce, both evidence answers, and all three changed paths with null sha256 descriptors; one JSON line without a trailing newline. |
| `.wavemind/bridge/outbox/chatgpt/os-f-spec-oracle-labels/a1/report.md` | Records actual source reads, evidence, changes, observed checks and failure, limitations, and unestablished facts for collection. |

The specification distinguishes schema declarations from the stronger producer validator, ordinary versus smooth exactness, and support presence from agreement; it also records the class-0 surround exception and the zero-oracle CLI's explicit untested result. (`bench/oracle/label_schema.json:10-17`, `bench/oracle/labels_oracle.py:103-123`, `bench/oracle/labels_oracle.py:173-188`, `bench/oracle/crosscheck.py:76-83`, `bench/oracle/crosscheck.py:151-184`)

Repository confirmations already observed when preparing this report:

| File | Confirmed per-file commit | Read-back result on the explicit task branch |
|---|---|---|
| `docs/spec/ORACLE_LABELS_SPEC.md` | `1a60817d69dc27f61dbae2683dbcfe0e3a5fcabf` | Exact text equality; returned blob `b6d12210850a1913e68b71d769d44017f8da4f2a`. |
| `.wavemind/bridge/outbox/chatgpt/os-f-spec-oracle-labels/a1/result.json` | `b8c1f43d3ae49392eb54b967258ef640d3a380a5` | Exact text equality and no CR/LF; returned blob `3b340b45706f9bad39b6a065598fc4c71b112a69`. |

## Test output observed

The following are command observations; inline Python programs received source content in memory and used the standard library, and they did not execute repository runtime modules or unit tests.

| Command actually invoked | Purpose | Observed rc / outcome |
|---|---|---|
| `python3 -B -c` with inline `base64`, `hashlib`, and `json` program | Decode exact schema bytes, verify Git blob identity, compute E0, and extract E1. | rc `0`; Git blob match and the evidence values printed below. |
| `python3 -B -c` with inline `hashlib`, `ast`, and `json` program | Verify the eight source blobs and both task-file blobs; parse the six Python sources/tests and JSON files without importing them. | rc `0`; `SOURCE_BYTES_AND_SYNTAX_OK`. |
| `python3 -B -c` with the initial full-source/document consistency payload | Attempt citation/rule/test-name/local-byte consistency validation. | rc ABSENT: process did not start because the launcher rejected an oversized argument; exact error below. |
| `test -s docs/spec/ORACLE_LABELS_SPEC.md` | Observe a nonempty staged specification. | rc `0`; stdout empty. |
| `python3 -B -c` with the reduced source-metadata/document consistency payload | Check the corrected final draft's local bytes, source-SHA header, bound/in-range citations, rule-to-coverage equality, test names, and prohibited external URL/code-block patterns. | rc `0`; `DOC_CHECK_OK`, 63 rule IDs and 397 citations. |
| `python3 -B -c` with inline result-format/evidence validation and staging | Check exact top-level/nested descriptor keys, all fixed identifiers, observed commit/ref/mode/nonce, allowed artifact paths, null sha256 descriptors, integer-only numeric values, E0/E1 against decoded schema bytes, and one-line/no-trailing-newline bytes. | rc `0`; `RESULT_FORMAT_AND_EVIDENCE_OK`. |

Observed evidence-command stdout:

```json
{"bytes": 1526, "git_blob_sha": "202f07926cc5c411c697a30a20372d215737e9b9", "line5": "  \"required\": [\"schema\", \"run_id\", \"event_id\", \"f0\", \"f1\", \"rects\", \"tiles\", \"ideal\", \"mv\", \"period_ms\", \"flags\", \"source\", \"source_ref\", \"confidence\"],", "sha256": "fad2c2fbdb63229649f102a08aece162cd2a77f4987dd1fff5f1c4c2c8b7407f"}
```

Observed initial consistency-command launcher error (no process return code was produced):

```text
exec_command failed: CreateProcess { message: "Rejected(\"Failed to create unified exec process: exec-server rejected request (-32603): Argument list too long (os error 7)\")" }
```

Observed successful reduced consistency-command stdout:

```json
{"all_citations_bound_and_in_range": true, "citations": 397, "local_bytes_match": true, "result": "DOC_CHECK_OK", "rules": 63, "test_names_resolve": true}
```

Observed result-format/evidence-command stdout:

```json
{"artifact_paths": [".wavemind/bridge/outbox/chatgpt/os-f-spec-oracle-labels/a1/report.md", ".wavemind/bridge/outbox/chatgpt/os-f-spec-oracle-labels/a1/result.json", "docs/spec/ORACLE_LABELS_SPEC.md"], "exact_keys": true, "identifiers_unchanged": true, "one_line_no_trailing_newline": true, "result": "RESULT_FORMAT_AND_EVIDENCE_OK", "sha256_descriptors_null": true}
```

No unit-test execution output was observed: the three bound test modules were read and audited, and their source assertions supply the coverage table; importing/running the full modules also requires separate fixture/dependency files and several tests create temporary files. (`bench/oracle/tests/test_sampler.py:9-11`, `bench/oracle/tests/test_sampler.py:84-119`, `bench/oracle/tests/test_labels_oracle.py:6-15`, `bench/oracle/tests/test_labels_oracle.py:249-262`, `bench/oracle/tests/test_crosscheck.py:13-25`, `bench/oracle/tests/test_crosscheck.py:99-126`)

The nonempty-file observation and static validations are collection evidence; acceptance remains the orchestrator's decision.

## Limitations

- Scope is a source-derived documentation change and two bridge deliverables; no bound source, inbox, protocol/state file, other agent outbox, or branch-protection setting was modified.
- Repository reads and writes used the requested GitHub connector; no shell network access, browser/CDP session, Docker, X11/Xvfb, Chromium, frame/screenshot artifact, or third-party Python dependency was used.
- No live/VM timing or performance claims are included.
- The full repository unit tests and orchestration gates were not run; the observed shell check was only the stated nonempty-file command, alongside the documented inline standard-library validations.
- Every missing direct test is explicitly marked AUSENTE in the specification's final table; a mapped source assertion is not a claim that the test passed in this session.
- Pull-request collection is not acceptance, and no merge is authorized or performed by this task.

## ABSENT

- E0 and E1: neither is ABSENT; both were computed from the exact connector-provided schema bytes.
- AUSENTE within bound implementation files: the general `L2.frame_of`, `L2.exposed_strip`, and defining `L2.ALIAS_FRAMES` implementation/value, complete imported `L3.ORDER`, literal prereg pins/manifests, and prereg helper implementations. (`bench/oracle/labels_oracle.py:16`, `bench/oracle/labels_oracle.py:172-174`, `bench/oracle/labels_oracle.py:192-193`, `bench/oracle/crosscheck.py:14-24`, `bench/oracle/crosscheck.py:86-106`)
- AUSENTE as implemented guarantees in the inspected paths: injected-clock monotonicity, negative-timestamp clamping, chronological sample validation/interpolation, and positive viewport-dimension validation. (`bench/oracle/sampler.py:53-54`, `bench/oracle/sampler.py:160-165`, `bench/oracle/sampler.py:235-243`, `bench/oracle/labels_oracle.py:31-39`, `bench/oracle/labels_oracle.py:130-179`)
- ABSENT as session observations: repository unit-test outcomes, live visual correctness, live exact-support measurements, and orchestrator acceptance.
- Nonblocking open question for any later scope expansion: whether to bind the imported helper/manifest sources and add the direct tests marked AUSENTE; this task does not infer their missing contents or modify those paths.
