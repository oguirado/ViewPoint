# Core admits actions across the presentation and execution boundary

## Where are workload actions admitted and executed?

Answers: Rust Core, Electron and Vue wall, attached harness, Go adapter, action proposal, admission verdict, execution, verified effect, action receipt.

The wall submits intents and the attached harness proposes actions. Rust `metaviewer-core` admits actions. The Go adapter drives the workload through native interfaces and publishes frames back to Core. Verification records the outcome in the session archive. [CITED: `docs/ARCHITECTURE.md:19`, `docs/ARCHITECTURE.md:21`, `docs/ARCHITECTURE.md:24`, `docs/ARCHITECTURE.md:121`]

### Decision source and rationale

The architecture assigns presentation, admission and native execution to separate process roles. Core checks current authority and frame freshness after transport validation. The adapter validates the native execution target and parses executor replies. [CITED: `docs/ARCHITECTURE.md:73`, `docs/ARCHITECTURE.md:74`, `docs/ARCHITECTURE.md:76`, `docs/ARCHITECTURE.md:79`]

### Effective pin and surface

At candidate `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` [CITED], this boundary covers the Core protocol and graphical agent-action loop. The Rust executable binds and serves the Core endpoint. The adapter exchanges lifecycle, input and frame events with Core. Electron-owned host terminals and Xpra role views have their own native I/O paths. [CITED: `docs/ARCHITECTURE.md:27`, `docs/ARCHITECTURE.md:75`, `core/src/bin/metaviewer-core.rs:19`]

### Consequences

Track `action_proposal`, `action_verdict` and `action_receipt` as distinct records. A successful `propose` supplies the admission result. Use `wait_verify` to obtain the separately validated receipt before reporting a verified effect. [CITED: `docs/ARCHITECTURE.md:121`, `route/study/agents.jsonl:1`]

**Accountable steward** — MAIN, proposed with `vp-direct` for component review. [CITED: `OWNERSHIP.json:9`]
