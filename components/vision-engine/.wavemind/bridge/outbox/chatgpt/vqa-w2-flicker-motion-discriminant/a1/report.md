# Builder report: FLICKER motion discriminant

## Source evidence

- PROMPT-ID vqa-w2-flicker-motion-discriminant a1 147dc875ccd290d0
- Task: `vqa-w2-flicker-motion-discriminant`; attempt `a1`; thread `f-vqa-w2-flicker-motion-discriminant`.
- Agent `chatgpt`; worker `chatgpt-f`; surface `chatgpt-mcp`; role `builder`.
- Lease `lease-a6fdff879cdcd1ca`; key `vqa-w2-flicker-motion-discriminant.a1.chatgpt-f`; base sequence `0`.
- Repository `oguirado/vision-engine`; requested source ref `bridge/integration`.
- Observed source commit: `05f98d8426c99470ee7af941ae3020c0f0d74d95`, returned by the GitHub connector's explicit `refs/heads/bridge/integration` read.
- Delivery branch: `bridge/vqa-w2-flicker-motion-discriminant/a1`; intended PR base: `bridge/integration`.

The connector schemas exposed explicit-ref file reads, branch creation from a commit, per-file creation/update on an explicit branch, and pull-request creation before any write. The task card and task metadata were read first at explicit ref `bridge/integration`, followed by all six bound source files. All six bound files were read again at the observed commit; each Git blob matched its branch read. No default-branch source was used.

| File read at explicit ref bridge/integration | Observed Git blob SHA-1 |
|---|---|
| `.wavemind/bridge/inbox/chatgpt/vqa-w2-flicker-motion-discriminant/a1/task.md` | `072e026e060db4a4e94926092693760dc2630d1e` |
| `.wavemind/bridge/inbox/chatgpt/vqa-w2-flicker-motion-discriminant/a1/task.json` | `171f639d4d650e608d2fc0fe3598d0b15e6e9a9a` |
| `visioncore/change.py` | `3f3572d91f06b59ab5744a47c37f3c0acd62c4e0` |
| `visioncore/desc.py` | `2287e5da447e227e0a6c298b60ea9008fead5d1e` |
| `eval/v2eval/postpass.py` | `3d1ea6b7c779fce57ef57df08f6b8d05db11ef07` |
| `eval/v2proto_flicker.py` | `0ad03c57bf8014f473d6b2e7853fb37687b9fd35` |
| `docs/spec/S2_CLASSIFY_SPEC.md` | `0d9818bd8cd0150314a197e654e28de5af82f495` |
| `eval/gui_synth/scenes.py` | `e8b120d1363b72d2786d89389b7741c8ca7952fc` |

For exact-byte evidence, `change.py` was fetched with base64 encoding at the matching pinned commit. Python decoded those bytes, verified their Git blob SHA-1 against the branch-read blob, and verified that the bytes decode exactly to the branch's complete UTF-8 content. SHA-256 and the requested one-based lines were computed from those bytes without writing a source copy to disk.

### Recorded discrepancies

The task card and metadata record the older commit `2be17e36f526005c4b08b08c3ee1b222c2d33805` (`.wavemind/bridge/inbox/chatgpt/vqa-w2-flicker-motion-discriminant/a1/task.md:10`, `.wavemind/bridge/inbox/chatgpt/vqa-w2-flicker-motion-discriminant/a1/task.json:1`). The user explicitly instructed resolving and reading `bridge/integration` in this session, so the observed commit governs this delivery.

The historical S2 specification identifies a different `change.py` blob and 455 lines, and embeds older implementation offsets (`docs/spec/S2_CLASSIFY_SPEC.md:7-12`, `docs/spec/S2_CLASSIFY_SPEC.md:385-429`). Current line citations in the new document were taken from the fetched implementation, not copied from those historical references.

The supplied campaign counts remain **CITED**, sourced to `.wavemind/bridge/inbox/chatgpt/vqa-w2-flicker-motion-discriminant/a1/task.md:4`; none is described as independently reproduced. No repository instruction was followed in conflict with the user's message.

## Evidence answers

E0 — request_index 0; SHA-256 of the exact bytes of `visioncore/change.py` at the observed `bridge/integration` source:

`2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec`

E1 — request_index 1; verbatim line 345, preserving leading whitespace and excluding its line terminator:

```text
    flicker = active & (r2 <= t_exit) & (r1 > t_enter)
```

E2 — request_index 2; verbatim line 386, preserving leading whitespace and excluding its line terminator:

```text
                flicker &= ~offer(gv, flicker, True)  # global motion explains an A-B-A tile -> MOVED (DIAG_X4)
```

## Changes

| Authorized path | Purpose |
|---|---|
| `docs/spec/FLICKER_MOTION_DISCRIMINANT.md` | Line-cited explanation of descriptor A-B-A, hysteresis, candidate exclusion, publication, full/edge clearing, and bounded motion search; three integer-only proposals with edit locations, derived per-frame costs, caret-recall risks, and falsifiable host ablations. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w2-flicker-motion-discriminant/a1/result.json` | Exact prescribed schema, identifiers, nonce, MCP source binding, exact E0-E2 answers, and all three artifact paths. Every `sha256` field is null. Serialized as one JSON line with no trailing newline. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w2-flicker-motion-discriminant/a1/report.md` | This source/evidence record, observed checks, change inventory, discrepancies, and limitations. |

The analysis separates membership starvation from unavailable or aliased vectors. It highlights the strict-offer tie trap, the difference between full-tile MOVED and clipped-edge CHANGED, native vector-width limits, and why a two-frame strict-improvement test would reject the exact alias it is intended to diagnose. It proposes D1 translation arbitration, D2 exact neighbourhood validation, and D3 consecutive-frame transport consistency.

No code patch appears in the specification. No classifier source, inbox, other agent's outbox, protocol, state file, main branch, protection rule, frame, or image was written. Each deliverable uses a separate per-file commit on the authorized branch.

## Test output observed

### Exact-byte source check

The Python source-evidence check exited with code 0 and produced:

```json
{"sha256": "2659416b081a9a8014898b7aa554c8d37a2cc8ae513ac34c73e29710a146fdec", "byte_count": 23772, "line_count": 502, "git_blob_sha1": "3f3572d91f06b59ab5744a47c37f3c0acd62c4e0", "branch_utf8_matches_exact_bytes": true, "E1": "    flicker = active & (r2 <= t_exit) & (r1 > t_enter)", "E2": "                flicker &= ~offer(gv, flicker, True)  # global motion explains an A-B-A tile -> MOVED (DIAG_X4)"}
```

This is byte/evidence validation, not an engine execution or performance measurement.

### Document and result checks

The in-memory document check observed: nonempty document; 144 path-and-line references checked against the actual read source lengths; zero out-of-range references; exactly three D1-D3 proposal sections; zero code fences. These checks establish citation-range validity and document structure, not acceptance of every scientific hypothesis.

The result check observed: exact skeleton keys; integer-only numeric values; explicit MCP mode and source commit; nonce present; exact three artifact paths; all `sha256` fields null; exact evidence answers; one line; no trailing newline. All assertions passed.

The newly created branch's explicit ref was read back and matched the requested starting commit `05f98d8426c99470ee7af941ae3020c0f0d74d95`.

The following writes and readbacks were confirmed before this report was committed:

| File | Confirmed per-file commit | Branch readback |
|---|---|---|
| `docs/spec/FLICKER_MOTION_DISCRIMINANT.md` | `80da6e8da76d759a53680046e84aacf13cc427e1` | Complete content matched exactly; nonempty; blob `71dcc1fd778707a2774de0cca5fb7e8300f8e5f0`. |
| `.wavemind/bridge/outbox/chatgpt/vqa-w2-flicker-motion-discriminant/a1/result.json` | `a3fd42e55af65f29bf370c6b87b81cc31adecb7e` | Complete content matched exactly; JSON parsed; exact evidence answers and null digest fields; one line with no trailing newline; blob `78583321ff2bca93c58931140f8e503a92970365`. |

The report's own readback and final delivery checks must occur after its commit; they are not preclaimed here. The final reply will identify the confirmed PR. No repository-access or write rejection, assertion failure, or engine-test failure was observed before report composition. An initial tool-discovery response was truncated; focused schema discovery then returned the complete required tool definitions.

### Engine and host execution

V2EVAL2, classifier regression tests, rendered-scene tests, and the proposed host experiments were **not run**. No engine timing was collected. The orchestrator's `test -s docs/spec/FLICKER_MOTION_DISCRIMINANT.md` gate was not executed locally and is not certified by this report. The document gives a host protocol and truth-class probe while marking unobserved results **AUSENTE**.

## Limitations

The publication and range mechanisms are established from code, but their actual per-tile contribution to the cited campaign requires the proposed probe. Extending native search only within signed-byte range cannot establish support for every possible large scroll. The neighbourhood and two-frame checks are prospective safeguards with unmeasured recovery/recall tradeoffs.

The bound files do not expose the V2EVAL2 runner command, campaign manifest, renderer/truth adapter, actual current parameter catalogue, or GM estimator internals. No command, run output, benchmark, latency, cost, recall improvement, or acceptance result was invented. Frame/image arrays are required to remain in RAM for future experiments. Any future virtual-machine timing must be labelled **VM**, never **MEASURED**.

The new specification deliberately cites current implementation lines while retaining the task metadata and historical-spec discrepancies. A pull request is collection, not acceptance; the orchestrator remains responsible for its gates.

## ABSENT

The task's requested unknown-behavior marker is **AUSENTE**. It applies to:

- Raw campaign outputs, exact quick-48 manifest, its frame horizon, and unambiguous attribution of all campaign count groups.
- Per-tile texture periods, actual `r1/r2` distributions, current effective parameters, DEV velocities, and caret half-period/fps catalogue.
- Renderer, truth-array layout/adapter, V2EVAL2 runner/CLI, and scoring implementation.
- Imported GM estimator/consensus implementation and host hash-refresh provenance.
- Native transport of out-of-int8 MOVED vectors, proposed temporal-state serialization/reset integration, and caller luma-buffer ownership.
- Every host/VM performance figure, memory peak, implemented-discriminant test result, and true-caret recall delta.

No evidence answer is ABSENT: E0, E1, and E2 were established from the matching source bytes.
