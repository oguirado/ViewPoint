# p1-os-harvestflow / a1 — builder handoff

Status: **BLOCKED — VM_GATE_UNAVAILABLE / HOST_RERUN_AUSENTE**. Work is pushed to the exclusive branch for review and collection; no green gate or production acceptance is claimed. The task done signal denotes handoff readiness only.

## Source evidence

Repo: oguirado/OpenSuperficies. Explicit read ref: bridge/integration. Verified ref HEAD at branch creation: 8784670c024e9869242ceb7503a02ecf221adb9e. The bound source files were read at that ref using GitHub MCP fetch_file; the old snapshot recorded in the task metadata (2894af72f6277941f2defd140698b92e0467e1ed) is not the observed current head. The producer blob IDs reverified at the same ref are:

- src/w8wave/harvest/types.go: 999323e00f713497c1fd1792304484ce5cd49c66 (11631 UTF-8 bytes; 338 source lines).
- src/w8wave/harvest/pipeline.go: 0d4a4e23ffc5f9f48e5646b2e477c04c69ed4d43.
- src/w8wave/harvest/receipt.go: 3e6c3fe7fab75be5cfc0392d5733a914fbd1dff2.
- src/w8wave/harvest/sink.go: a3c52db176b6c8e520a366fe2159c56b537cefa5.
- src/w8wave/harvest/pipeline_test.go: 53fd8d610f26d614f361aaef35539f7fb83f3f2f.
- src/w8wave/aggregator/aggregator.go: 26f5fe18ba7d1c08bad2f0bedafbb8e2bde46d70.
- go.mod: 32540dc88f2a5fabeebca6c9e6c9e6088fa21955.

The branch was created through the GitHub connector from the verified commit. Compare against that commit confirms only the three exclusive source/doc paths before adding these two authorized outbox deliverables. No producer, manifest, sealed, default-branch or other agent path was edited.

## Evidence answers

- request_index=0, SHA-256 of exact src/w8wave/harvest/types.go UTF-8 bytes at bridge/integration: 05b32a9a369ad34111aa5cd847f9dfcbcc048eb71744ee6776cc10fdb33cc93d.
- request_index=1, literal line 155 of the same file: // CleanupProof is returned by trusted host code, never decoded from guest JSON.

## Changes

- src/w8wave/proto1harvest/flow.go: new composition of frozen-wave harvest.NewPipeline and real aggregator C3 identity, Ingest and Summary; delegates host sink and irreversible submission to producer ports; bounded A-result/A-completion projection, separate gate raw exit, nullable cost, individual receipt streams and exact-byte manifestation dedup.
- src/w8wave/proto1harvest/proto1_unit_test.go: anchored TestProto1Harvestflow, independent standard-library hashes and in-memory task/seat/receipt/tar fixtures; shared real WAL, real producer validators/sink/aggregator; green controls and nine must-FAIL fixtures; fixed-barrier concurrent send-count test.
- docs/spec/p1_os_harvestflow.md: required ordered interface/cleanup contract, source coordinates, refusal taxonomy, bounded resources, positive/must-FAIL evidence design and transparent host/VM limitations.
- .wavemind/bridge/outbox/chatgpt/p1-os-harvestflow/a1/report.md: this handoff.
- .wavemind/bridge/outbox/chatgpt/p1-os-harvestflow/a1/result.json: fixed schema, evidence answers and null artifact hash placeholders.

Changes were made using explicit-branch per-file create/update GitHub actions. The source stage has several per-file commits, not one aggregate commit; GitHub's per-file connector does not make a single atomic commit for all five paths under the permitted write workflow. This is a known task-contract deviation, not concealed.

## Test output observed

Attempted the exact configured bash/taskset gate, from the accessible local scratch workspace. Observed:

    taskset: failed to set pid ... affinity: Invalid argument
    GATE_EXIT_CODE:1
    go version go1.23.2 linux/amd64
    current CPU affinity: 0-4

The requested CPUs 10-14 and Go 1.26.0 were not present, and the complete checked-out repository was unavailable in the VM. The named test listing and verbose run **did not execute**. Test pass: AUSENTE. Host proof: AUSENTE. Measured VM duration/cost: AUSENTE. Mutants tested/valid green controls: 0/0; nine negative fixtures TARGET, no measured kills, survivors, equivalents or invalid-control classifications. No failure was counted as a mutant kill.

## Limitations

Do not mark DONE_SUCCESS or production acceptance before the repository-root gate, revision-bound producer greens and independent host re-run. The ingest/harvest composition has source inspection and GitHub readback evidence only; no Go compile or runtime result is asserted. Aggregator consumer pool integration still awaits its held producer repair for full joined acceptance. The GitHub pull request is review/collection only, not a merged or accepted result. The branch must remain exclusive; never force-write main.

## ABSENT

- Host reruns, cleanup proof from a real host, valid host cost, live frames, platform/VM time and independently observed post-publication ACK: AUSENTE.
- Exact root gate execution under requested Go toolchain and affinity: AUSENTE.
- Producer green receipts and joined pool-driver gate: AUSENTE.
- Confirmed unrelated PRODUCTION_DEFECT with verified source coordinates: AUSENTE; no outside files were repaired.
