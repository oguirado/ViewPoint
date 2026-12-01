# J8 Holdings abstention — builder report (a1)

## Source evidence

Repository: oguirado/wender-agent. GitHub connector reads explicitly passed ref=bridge/integration. GitHub's branch endpoint resolved the head as 8a96b1c1e6f65915c2a4b3f1e2c5d75051f1c944 before creation of the worker branch. The task card and task.json were read first, followed by every bound source: wender/perceive/parallel_perceive.py, wender/perceive/vision_bridge.py, wender/perceive/vision_adapter.py, tests/test_jq1_a5_vision_bridge_ram_contract.py and tests/test_jq2a_m3_c2_parallel_perceive_implementation.py.

The task card/metadata name ce756868ff7267a4bdc9aac102b50b665fade86a, different from the observed head. Do not infer revision-bound earlier-wave host admission from that earlier citation. Source anchors and their limits are in docs/spec/jq2b_j8_holdings_abstention.md.

The exact parallel_perceive.py source was obtained via GitHub fetch_file with encoding=base64. Its 11,255 decoded raw bytes were hashed using a SHA-256 implementation self-tested on the standard abc vector. E1 was extracted from the same bytes as 1-based line 63.

## Evidence answers

E0, request_index 0, SHA-256: 181702a905799c1b467a80ce3f87ca4c14724b21f8e1b1583b39266a704e74f6

E1, request_index 1, verbatim line 63: class ObservationError(ValueError):

## Changes

- wender/perceive/holdings_abstention.py: source-agnostic fail-closed CORROBORATED/ABSTAIN/MISMATCH evaluation; committed identity/epoch/sequence/DPR/screen/query binding; CDP-vs-IPC capture attestation; independent UI structure, calibrated raw-unit telemetry and full residency coverage; bounded scalar provenance; volatile frame handling; explicit disabled public artifact options; exception-scoped temporal-lane reset. No live CDP, Godot, or sibling JQ2-B imports.
- tests/test_jq2b_j8_holdings_abstention_implementation.py: exercises the real production API with inline authored Holdings pause commands/outcomes, RAM numpy frames, fake CDP harvest, separately verified IPC stream/ticket/session, fake clocks, procfs/cgroup strings, and a write spy. Healthy CDP and IPC fixtures, missing-telemetry positive control, mutation contrasts, artifact and hidden-information fencing, source-policy enforcement and temporal-lane isolation. No skips or expectedFailure decorators.
- docs/spec/jq2b_j8_holdings_abstention.md: chosen APIs, INV J8 1–4, bound path:line citations, declared tolerances and limits, dependency/trust boundaries and unverified live claims.
- .wavemind/bridge/outbox/chatgpt/jq2b-j8-holdings-abstention/a1/report.md: this observed-evidence report.
- .wavemind/bridge/outbox/chatgpt/jq2b-j8-holdings-abstention/a1/result.json: mandated IDs, nonce, exact E0/E1 answers, artifact inventory and null SHA-256 placeholders.

Publication uses explicit branch bridge/jq2b-j8-holdings-abstention/a1 on each per-file GitHub contents write. Production, test and final documentation blobs were read back against locally tested files: 9773c024de8a0a1e82f40a7373bea6a33386ff5e, aa42babf1dbe2113c31572c10adb2833515672df and ae51a99aa4dcbc0f3dbc6e05c0c2705d637ad476, respectively (these are Git blob SHA-1, not the requested null artifact SHA-256 values). The first documentation write contained a transfer transcription error, detected and corrected by a second file-specific commit. This deviates from the preferred one-commit-per-file rule; the final documentation blob was verified.

## Test output observed

VM only; python3 -m unittest tests.test_jq2b_j8_holdings_abstention_implementation:

    ..........
    ----------------------------------------------------------------------
    Ran 10 tests in 0.005s

    OK

Also succeeded in VM: python3 -m py_compile wender/perceive/holdings_abstention.py tests/test_jq2b_j8_holdings_abstention_implementation.py.

Final offline gate: 10 tests, 0 failures, 0 errors, 0 skips, 0 expected failures, 0 unexpected successes. Healthy cdp and ipc fixtures CORROBORATED only with all three checks; removal of telemetry returns ABSTAIN / TELEMETRY_AUSENTE despite equal superficial hashes. Named negative mutations disagreed with the healthy control. An earlier VM iteration observed one failing wrong_generation contrast because the test fixture aliased a nested mapping; the test fixture was corrected and the final gate passed.

Relevant pre-existing vision/parallel regression modules were read at the bound ref but NOT EXECUTED locally because the complete repository checkout/import dependency graph was absent in this VM. Do not treat their availability as a pass. There were no live fixtures, X server, Godot binary, network/model calls or live processes. All timings are VM, never host.

## Limitations

This is an offline structural/semantic implementation, not a live CDP harvest, brokered IPC session, UI-tree capture, Holdings game episode or host residency attestation. Adapter-injected capture verifiers and independent observation records require upstream trust. The core cannot authenticate an arbitrary caller-provided verifier. The task-supplied host specification anchors (/home/OPERATOR/Música/HYPERBOOKS_WEB_MGMT_v1.md:447, :501, :509, :517, :525, :760, :764, :780) are contractual references only; that file was not opened. Numeric thresholds and memory budgets are authored fixture targets, not host measurements. A PR is collection, not orchestrator acceptance or authorization for live retail migration. Optional disabled training remains non-blocking.

## ABSENT

- AUSENTE: conductor admission binding and revision-bound earlier-wave owner gate receipts; hold dispatch until externally proven.
- AUSENTE: verified live capture/session/host residency, real T2 scenario and active backend adapters.
- AUSENTE: execution results for pre-existing offline source regression modules (source read, full test checkout missing).

Collection only. The conductor decides acceptance.
