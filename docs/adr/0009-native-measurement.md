# Emit opt-in native measurement rows and derive results in the engine

## How do I measure a slot action and join its CLI or MCP activity across components?

Answers: native measurement, VP_MEAS_DIR, VP_MEAS_RUN, vp.meas.row.v0, corr, sealed run, coverage gap, CORR_LANE.

Set `VP_MEAS_DIR` to enable emission and supply `VP_MEAS_RUN` from the harness. Product emitters write raw `vp.meas.row.v0` rows. The engine reads the sealed run and uses request correlation to join its hops. [CITED] `components/measurement-engine/SINK_CONTRACT.md:9`, `components/measurement-engine/SINK_CONTRACT.md:14`, `components/measurement-engine/SINK_CONTRACT.md:27`, `components/measurement-engine/SINK_CONTRACT.md:50`, `components/measurement-engine/SINK_CONTRACT.md:86`.

### Decision and rationale

Emit an append-only JSONL stream per component and run. Use the harness-supplied run ID and monotonic time. The harness seals the run for read-only ingestion with a `CLOSED` manifest containing file digests and row counts. Engines derive statistics such as percentiles, means and rates from the same raw streams through their own adapters. This lets another engine analyze a run without changes to its emitters. [CITED] `components/measurement-engine/SINK_CONTRACT.md:13`, `components/measurement-engine/SINK_CONTRACT.md:27`, `components/measurement-engine/SINK_CONTRACT.md:29`, `components/measurement-engine/SINK_CONTRACT.md:73`, `components/measurement-engine/SINK_CONTRACT.md:79`, `components/measurement-engine/SINK_CONTRACT.md:94`.

### Effective surface and consequences

At `5a1e9b271265ff207ee3601c6547a4ec20a6af3e`, the sink contract and offline checker govern enabled emitters. The optional `corr` object is available on `span`, `counter`, `gauge` and `censored` rows. It accepts `capsule_id`, `incarnation`, `proposal_id`, `desk_run_id` and `lane`. Copy only values present in the request, omit unavailable members and omit the object if it would be empty. The engine reports a span without `corr` as an unjoined coverage gap. An otherwise valid lane string other than `cli` or `mcp` produces `CORR_LANE`. Evidence of emitter coverage across every product path is **ABSENT — do not invent** in the cited contract and checker. [CITED] `components/measurement-engine/SINK_CONTRACT.md:48`, `components/measurement-engine/SINK_CONTRACT.md:50`, `components/measurement-engine/SINK_CONTRACT.md:55`, `components/measurement-engine/SINK_CONTRACT.md:60`, `components/measurement-engine/SINK_CONTRACT.md:65`, `components/measurement-engine/SINK_CONTRACT.md:69`, `components/measurement-engine/tools/sink_check.py:234`.

### Stewardship and decision source

The operator’s measurement plumbing ruling is recorded in the sink contract. MAIN owns product emitters and runs the conformance checker. Medicion owns adapters, the checker, cells and judges. The accountable steward is `measurement-engine` with MAIN. Freeze this record upon acceptance. A changed decision gets a successor ADR with a `supersedes` link. Track current applicability in the citation index. [CITED] `OWNERSHIP.json:13`, `components/measurement-engine/SINK_CONTRACT.md:3`, `components/measurement-engine/SINK_CONTRACT.md:5`, `components/measurement-engine/SINK_CONTRACT.md:90`.
