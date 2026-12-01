# J10 Holdings Manifest — builder report (a1)

## Source evidence

- Prompt identity: `PROMPT-ID jq2b-j10-holdings-manifest a1 d772689d3f5a2eea`; nonce `d772689d3f5a2eea`.
- Repository: `oguirado/vision-engine`. GitHub connector `fetch` resolved `refs/heads/bridge/integration` to commit `143a14de13ed523121c74553beb4fbd94fa79e4e` in this session. Every bound file was fetched explicitly with `fetch_file(ref="bridge/integration")`.
- Read first: `.wavemind/bridge/inbox/chatgpt/jq2b-j10-holdings-manifest/a1/task.md` and `task.json`; task card lists `c649495dc481a8f1a8c779986f711fe7e7f04383` as an earlier source commit, which differs from the live ref actually resolved for this build. No assumption of identical revisions is made.
- Bound sources read: `eval/v2x/per_window_detector.py`, `eval/v2x/fl_v3.py`, `eval/v2x/gm_bands_hv.py`, `eval/v2eval/postpass.py`, `eval/gui_synth/rng.py`, `tests/test_jq2a_m5_j1_per_window_gm_fl_state_isolation.py`, `tests/test_jq2a_m5_j2_fl_v3_contextvar_op_accounting.py`.
- Observed per-window-detector source Git blob SHA: `4872165afdb5c3aeeb6dd4112c97eaf45071caf5`. The SHA-256 below is over the exact UTF-8 file bytes returned from the explicit-ref read, not that Git blob SHA.
- Branch `bridge/jq2b-j10-holdings-manifest/a1` created from actual resolved commit `143a14de13ed523121c74553beb4fbd94fa79e4e`.

## Evidence answers

- **E0 / request_index 0 / SHA-256**: `34a526659b19e10d1ad2ccbbd6cc60d6d45261484aa2656f04ff8b8f9127d87e`
- **E1 / request_index 1 / exact line 1**: `"""Per-handle/epoch deterministic detector for already-classified S2 frames.`

## Changes

1. `eval/v2eval/holdings_manifest.py`: new source-neutral `build_manifest(cases, *, environment, lanes, generator_source, generator_sha256, algorithm_id, master_seed)`, stable canonical metadata/seal; per-handle deterministic SplitMix64 case-seed helper; closed identity/layout/fault/intent/sequence records, digest checks, independent labels, duplicate JSON key rejection, optional normalized frame SHA, caller-memory snapshot, detached readback. No frame serialization or file I/O.
2. `tests/test_jq2b_j10_holdings_manifest_implementation.py`: eight tests using the real production module, independently authored fixture labels and raw digest checks, plus healthy/negative contrasts for source, dependency, ordering, completeness, layout, identity, integer typing, closed records, mutation and a write-blocking spy. No skips or expectedFailure in this new module.
3. `docs/spec/jq2b_j10_holdings_manifest.md`: documented public API, source coordinates and manifest invariants, provenance boundaries, and blocked owner-level obligations.
4. `.wavemind/bridge/outbox/chatgpt/jq2b-j10-holdings-manifest/a1/report.md`: this observed-evidence report.
5. `.wavemind/bridge/outbox/chatgpt/jq2b-j10-holdings-manifest/a1/result.json`: collection metadata and unchanged task identifiers; all requested artifact/content SHA fields intentionally null per provided result schema.

Each source/test/spec file was published by its own GitHub `create_file` commit on the exclusive branch, then read back with the explicit branch ref and verified against local byte counts and Adler-32 checks. The outbox files use the same exclusive branch. No other repository path was modified.

## Test output observed

Command in local offline Python VM (source-neutral temporary worktree with *exact read-only source contents* of `eval/gui_synth/rng.py` from the observed ref, plus the three J10 files):

```text
$ python3 -m unittest tests.test_jq2b_j10_holdings_manifest_implementation
........
----------------------------------------------------------------------
Ran 8 tests in 0.017s

OK
```

Time above is only the local **VM** unittest runtime; it says nothing about host throughput or capacity. No skipped tests, expectedFailure, or unexpected successes were observed in this named new gate. No screenshot/save API, physical process launch, network access, or real system adapter was invoked by these tests.

## Limitations

- The local VM did not contain a full checked-out `visioncore` / S2 engine dependency tree. The existing M5 owner test modules were *read* at the required GitHub ref but not executed in this limited VM. This is not evidence that those prior owner gates pass on the target revision.
- This change implements the requested *manifest and corpus-provenance* layer. It does not itself implement runtime Godot or CDP driver observation, T2 broker authorization, budget outcomes or actual GM/FL prediction. Test labels are generator intent; not claims of prediction or runtime acceptance. Its derived seeds guarantee lane/case-independent seed identity but cannot prove an untrusted external generator executed the claimed pinned bytes.
- The fake-CDP-derived DOM/AX and real Godot evidence paths, injected T2 publisher/broker integration, plugin exception replay, eviction/reset replay, and revision-bound earlier-wave owner receipts still require independent owner verification. A handle of kind `cdp_tab` in a neutral manifest is not by itself CDP evidence.
- The module does not change the existing GM/FL per-call contexts or exceptions, which remain owned by their bound S2 modules.
- The operator-only `/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md` sections 10 and 14 could not be read from this VM; external section conformance remains unverified.

## ABSENT

- Host/conductor admission binding: **AUSENTE**. Do not dispatch or infer prior-wave acceptance.
- Revision-bound owner gate receipts, actual fake CDP DOM/AX evidence, external Holdings authority/broker and Electron H2/H3 publisher: **AUSENTE**.
- Host-capacity/speed measurements, fully mounted prior offline M5 owner tests and referenced operator-only section 10/14 evidence: **AUSENTE**.
- These prerequisites block asserting complete host admission; a collection PR is not acceptance.
