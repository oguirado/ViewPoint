# ViewPoint C4 containers for action admission and workload execution

## Which ViewPoint process admits an action before the adapter drives the workload?

Answers: Rust `metaviewer-core` admits actions. Go `mv-daemon-adapter` drives native workloads and returns lifecycle and published frame evidence for Core to verify. Electron and Vue display the verified state. The private QEMU desk uses a qualified Tools provider. Process roles include action admission, workload execution and verified evidence.

This view covers product entry points, execution and state, plus private qualification, the proposed REA retention integration and candidate-only offline measurement.
Candidate source revision `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` [CITED].
Public inventory revision `fc1d4842c61fceffed4f44ab8ce735a55887b34b` [CITED].

`core/src/bin/metaviewer-core.rs:19` · `core/src/serve/mod.rs:2347` · `docs/ARCHITECTURE.md:75` · `docs/ARCHITECTURE.md:120` · `docs/ARCHITECTURE.md:135` · `docs/COMPONENTS.md:23` · `docs/b5/G02_LIVE_SCRIPT.md:117`

```mermaid
flowchart LR
    subgraph product["ViewPoint"]
        n_adapter["Go mv-daemon-adapter"]
        n_binding["vp-direct binding"]
        n_cli["Agent CLI and SDK"]
        n_core["Rust metaviewer-core"]
        n_journal["Session journal and witnesses"]
        n_mcp["MCP bridge"]
        n_retention["Retention service"]
        n_retention_store["Retention store"]
        n_wall["Electron main and Vue wall"]
    end
    n_guest["Managed QEMU guest (Private G02)"]
    n_host["Host environment and workloads (External)"]
    n_measurement["Measurement engine and checker (Candidate overlay)"]
    n_measurement_rows["Opt-in run JSONL and seal (Candidate overlay)"]
    n_private_store["Private ledger, claims and receipts (Private G02)"]
    n_rea["REA client integration (Proposed)"]
    n_tools["Qualified Tools provider (Private G02)"]
    n_adapter -->|"Publishes frame evidence for Core verification"| n_core
    n_adapter <-->|"Runs native workload interfaces"| n_host
    n_binding <-->|"Uses the Core transport for bound operations"| n_core
    n_binding <-->|"Qualified owner configuration for the private desk route"| n_tools
    n_cli -->|"Selects registered operation and effective binding"| n_binding
    n_cli <-->|"Core observation, proposal and verification"| n_core
    n_core <-->|"Lifecycle and input requests with adapter events"| n_adapter
    n_core -->|"Writes the session archive and evidence witnesses"| n_journal
    n_core -->|"Opt-in native rows (contract)"| n_measurement_rows
    n_mcp -->|"Invokes mvctl for the advertised desk call"| n_cli
    n_measurement -->|"Reads sealed JSONL and validates streams offline"| n_measurement_rows
    n_tools <-->|"Desk proposals and Core observations"| n_core
    n_rea <-->|"Proposed authenticated readiness and retention calls"| n_retention
    n_retention <-->|"Opens backend and reads or writes retained state"| n_retention_store
    n_tools <-->|"Launches, manages and settles the qualified desk"| n_guest
    n_tools -->|"Records custody, settlement and signed evidence"| n_private_store
    n_wall <-->|"Correlated intents, admitted state and verified frames"| n_core
```

## Elements

| Element | Type and scope | Entry and responsibility | Evidence class and source |
| --- | --- | --- | --- |
| Go mv-daemon-adapter | Process · Product | `mv-daemon-adapter`. Drives native lifecycle, input and capture. Publishes frame references and lifecycle events for Core to verify. | Static wiring · `daemon-adapter/cmd/mv-daemon-adapter/main.go:13` · `docs/COMPONENTS.md:23` · `docs/ARCHITECTURE.md:75` · `docs/ARCHITECTURE.md:76` |
| vp-direct binding | In-process routing · Product | `build_bindings` and `_dispatch`. Parser input, manifest advertisement and effective implementation can expose different capability sets. The `qemu-desk` add binding enforces `vm`, `agent`, `notepad-vm`. | Static wiring · `agents/metaviewer_agents/mvctl.py:764` · `components/vp-direct/control/adapters_core/__init__.py:35` · `components/vp-direct/control/adapters_core/__init__.py:720` · `components/vp-direct/control/adapters_core/__init__.py:727` · `docs/AGENT_CONTRACT.md:63` |
| Agent CLI and SDK | Python client · Product | `metaviewer_agents.mvctl`. The CLI and SDK connect to Core. Desk operations use the registered control dispatcher and its effective binding. | Static wiring · `agents/pyproject.toml:1` · `docs/COMPONENTS.md:31` · `agents/metaviewer_agents/mvctl.py:764` · `agents/metaviewer_agents/mvctl.py:1201` |
| Rust metaviewer-core | Process · Product | `metaviewer-core`. Admits actions and validates the adapter's published frame and effect evidence. Owns the session journal and verification state. | Static wiring · `core/src/bin/metaviewer-core.rs:19` · `core/src/serve/mod.rs:2347` · `docs/COMPONENTS.md:19` · `docs/ARCHITECTURE.md:120` · `docs/ARCHITECTURE.md:135` |
| Managed QEMU guest | Managed workload · Private G02 | `notepad-vm` through the direct QEMU desk provider. This guest is shown on the qualified private desk surface. The launch adapter binds native custody to the enrolled VM. | Private qualification path · `components/vp-direct/control/adapters_core/__init__.py:35` · `daemon-adapter/internal/headless/qemu_desk_launch.py:1` · `docs/b5/G02_LIVE_SCRIPT.md:163` |
| Host environment and workloads | External environment · External | Host and native workload interfaces. Supplies the execution environment, guest display and input. Custody and isolation follow the workload kind. | Static wiring · `docs/ARCHITECTURE.md:22` · `docs/ARCHITECTURE.md:35` · `docs/ARCHITECTURE.md:76` |
| Session journal and witnesses | Evidence store · Product | Core session archive. Preserves proposals, verdicts, receipts and frame witnesses for verification and replay. | Static wiring · `docs/ARCHITECTURE.md:24` · `docs/ARCHITECTURE.md:120` · `docs/ARCHITECTURE.md:121` · `docs/COMPONENTS.md:19` |
| MCP bridge | Stdio server · Product | `viewpoint-agent` MCP stdio bridge. Desk tool advertisement depends on the attachment, owner configuration and matching pins. For an advertised desk call, the bridge invokes `mvctl`. | Static wiring · `docs/AGENT_CONTRACT.md:40` · `hackathon/mcp/vp_mcp/vp_mcp.py:1309` |
| Measurement engine and checker | Offline consumer · Candidate overlay | `components/measurement-engine/tools/sink_check.py`. The checker validates a sealed run directory. The candidate sources also define QEMU desk measurement cells. | Static wiring · `OWNERSHIP.json:13` · `components/measurement-engine/tools/sink_check.py:1` · `components/measurement-engine/tools/sink_check.py:446` · `components/measurement-engine/src/engine/agent/f1_qemu_desk.py:19` |
| Opt-in run JSONL and seal | Offline input · Candidate overlay | `$VP_MEAS_DIR/<component>/<run_id>.jsonl`. The sink contract specifies native product rows and uses VP_MEAS_RUN to bind the run. On run_close the harness writes a CLOSED manifest with stream digests and row counts. | Contract · `components/measurement-engine/SINK_CONTRACT.md:5` · `components/measurement-engine/SINK_CONTRACT.md:13` · `components/measurement-engine/SINK_CONTRACT.md:27` · `components/measurement-engine/tools/sink_check.py:1` · `components/measurement-engine/SINK_CONTRACT.md:79` |
| Private ledger, claims and receipts | Evidence store · Private G02 | Private G02 authority and receipt store. Records original authority and admission claim, runs, reservations and settlement receipts. Recovery checks the claim and preserves the original authority binding. | Private qualification path · `docs/b5/G02_LIVE_SCRIPT.md:119` · `docs/b5/g02_private_runtime.py:2165` · `docs/b5/g02_private_runtime.py:2249` · `docs/b5/g02_private_runtime.py:2261` |
| REA client integration | Proposed integration · Proposed | ABSENT — do not invent. Proposed REA clients perform authenticated readiness checks at the bound authority, runner and inspector seam. | Proposal · `OWNERSHIP.json:8` · `docs/retention_service/REA_INTEGRATION.md:3` · `docs/retention_service/REA_INTEGRATION.md:9` |
| Retention service | Service · Product | `python3 -B -m retention_service.server`. The Python server supports local-open and explicitly approved TLS configuration. | Static wiring · `retention_service/server/__main__.py:17` · `retention_service/server/__main__.py:226` · `docs/retention_service/REA_INTEGRATION.md:35` |
| Retention store | Service data store · Product | `StoreBackend`. The service opens the configured backend in both local-open and TLS modes. | Static wiring · `retention_service/server/__main__.py:182` · `retention_service/server/__main__.py:215` |
| Qualified Tools provider | Private authority and desk provider · Private G02 | Private G02 Tools service and qualified QEMU desk provider. The private G02 bootstrap starts a transient Tools authority and a headless Core session per lane. It requires the qualified profile, pinned Tools archive and custody evidence. | Private qualification path · `docs/b5/G02_LIVE_SCRIPT.md:117` · `docs/b5/G02_LIVE_SCRIPT.md:121` · `docs/b5/g02_private_runtime.py:751` · `docs/b5/g02_private_runtime.py:952` · `docs/b5/g02_private_runtime.py:963` |
| Electron main and Vue wall | Main process and renderer · Product | `ui/electron/main.js`. Sends correlated UI intents and renders admitted state and verified frames. Authenticated takeover and release use `metaviewer.role_switch/v0.3`. | Static wiring · `ui/package.json:7` · `ui/electron/main.js:40` · `docs/COMPONENTS.md:27` · `ui/electron/hostBindings.js:986` · `docs/ARCHITECTURE.md:135` |

## Relationships

| From | To | Direction and relationship | Scope, evidence class and source |
| --- | --- | --- | --- |
| Go mv-daemon-adapter | Rust metaviewer-core | → Publishes frame evidence for Core verification | Product · Static wiring · `docs/ARCHITECTURE.md:23` · `docs/ARCHITECTURE.md:120` · `docs/ARCHITECTURE.md:135` |
| Go mv-daemon-adapter | Host environment and workloads | ↔ Runs native workload interfaces | Product · Static wiring · `docs/ARCHITECTURE.md:22` · `docs/ARCHITECTURE.md:76` |
| vp-direct binding | Rust metaviewer-core | ↔ Uses the Core transport for bound operations | Product · Static wiring · `components/vp-direct/control/adapters_core/__init__.py:720` · `agents/metaviewer_agents/mvctl.py:764` · `docs/COMPONENTS.md:31` · `components/vp-direct/control/adapters_core/__init__.py:658` |
| vp-direct binding | Qualified Tools provider | ↔ Qualified owner configuration for the private desk route | Private G02 · Private qualification path · `components/vp-direct/control/adapters_core/__init__.py:146` · `docs/b5/G02_LIVE_SCRIPT.md:117` · `components/vp-direct/control/adapters_core/__init__.py:406` |
| Agent CLI and SDK | vp-direct binding | → Selects registered operation and effective binding | Product · Static wiring · `agents/metaviewer_agents/mvctl.py:764` · `components/vp-direct/control/adapters_core/__init__.py:720` |
| Agent CLI and SDK | Rust metaviewer-core | ↔ Core observation, proposal and verification | Product · Static wiring · `docs/ARCHITECTURE.md:74` · `docs/AGENT_CONTRACT.md:83` |
| Rust metaviewer-core | Go mv-daemon-adapter | ↔ Lifecycle and input requests with adapter events | Product · Static wiring · `docs/ARCHITECTURE.md:21` · `docs/ARCHITECTURE.md:75` |
| Rust metaviewer-core | Session journal and witnesses | → Writes the session archive and evidence witnesses | Product · Static wiring · `docs/ARCHITECTURE.md:24` · `docs/ARCHITECTURE.md:120` · `docs/ARCHITECTURE.md:121` |
| Rust metaviewer-core | Opt-in run JSONL and seal | → Opt-in native rows (contract) | Candidate overlay · Contract · `components/measurement-engine/SINK_CONTRACT.md:5` · `components/measurement-engine/SINK_CONTRACT.md:13` · `components/measurement-engine/SINK_CONTRACT.md:27` |
| MCP bridge | Agent CLI and SDK | → Invokes mvctl for the advertised desk call | Product · Static wiring · `docs/AGENT_CONTRACT.md:40` · `hackathon/mcp/vp_mcp/vp_mcp.py:1309` |
| Measurement engine and checker | Opt-in run JSONL and seal | → Reads sealed JSONL and validates streams offline | Candidate overlay · Static wiring · `components/measurement-engine/tools/sink_check.py:1` · `components/measurement-engine/tools/sink_check.py:446` |
| Qualified Tools provider | Rust metaviewer-core | ↔ Desk proposals and Core observations | Private G02 · Private qualification path · `daemon-adapter/internal/headless/qemu_desk_launch.py:6061` · `daemon-adapter/internal/headless/qemu_desk_launch.py:6966` |
| REA client integration | Retention service | ↔ Proposed authenticated readiness and retention calls | Proposed · Proposal · `docs/retention_service/REA_INTEGRATION.md:9` · `docs/retention_service/REA_INTEGRATION.md:21` |
| Retention service | Retention store | ↔ Opens backend and reads or writes retained state | Product · Static wiring · `retention_service/server/__main__.py:182` · `retention_service/server/__main__.py:215` |
| Qualified Tools provider | Managed QEMU guest | ↔ Launches, manages and settles the qualified desk | Private G02 · Private qualification path · `docs/b5/g02_private_runtime.py:751` · `daemon-adapter/internal/headless/qemu_desk_launch.py:1` · `docs/b5/G02_LIVE_SCRIPT.md:119` |
| Qualified Tools provider | Private ledger, claims and receipts | → Records custody, settlement and signed evidence | Private G02 · Private qualification path · `docs/b5/G02_LIVE_SCRIPT.md:119` · `docs/b5/g02_private_runtime.py:2165` · `docs/b5/g02_private_runtime.py:2249` · `docs/b5/g02_private_runtime.py:2261` |
| Electron main and Vue wall | Rust metaviewer-core | ↔ Correlated intents, admitted state and verified frames | Product · Static wiring · `docs/ARCHITECTURE.md:19` · `docs/ARCHITECTURE.md:73` · `docs/ARCHITECTURE.md:135` · `ui/electron/hostBindings.js:986` |

## Component ownership

### Public fronts

| Owner front | Path | Evidenced boundary or role | Source |
| --- | --- | --- | --- |
| `asset-factory` | `components/asset-factory/` | Production tooling for asset contracts, licence policy, scheduling and cache. Provider qualification has its own evidence. | `OWNERSHIP.json:11` · `components/asset-factory/README.md:5` |
| `blender-visual-qa` | `components/blender-visual-qa/` | Production tooling for profile checks, capture and recorded replay, including a pinned Vision Engine wheel. | `OWNERSHIP.json:10` · `docs/COMPONENTS.md:63` · `components/blender-visual-qa/README.md:7` |
| `OpenSuperficies` | `components/OpenSuperficies/` | Optional native surface provider at the adapter's bounded `srf-*` CLI boundary. | `OWNERSHIP.json:7` · `docs/ARCHITECTURE.md:172` |
| `studio` | `components/studio/` | Production tooling at the Studio LOOK command boundary. | `OWNERSHIP.json:12` · `components/studio/look/USAGE.md:6` |
| `video-rea` | `components/video-rea/` | Video and REA contracts and tooling. Retention readiness is a proposed integration. | `OWNERSHIP.json:8` · `docs/COMPONENTS.md:69` · `docs/retention_service/REA_INTEGRATION.md:9` |
| `vision-engine` | `components/vision-engine/` | Imported perception and visual QA at the agent client boundary. | `OWNERSHIP.json:6` · `docs/ARCHITECTURE.md:170` |
| `vp-direct` | `components/vp-direct/` | Versioned CLI and MCP control bindings in the request path. | `OWNERSHIP.json:9` · `components/vp-direct/control/adapters_core/__init__.py:720` · `docs/AGENT_CONTRACT.md:63` |
| `wender-agent` | `components/wender-agent/` | Imported planner at the agent's pipe-only interface. | `OWNERSHIP.json:5` · `docs/ARCHITECTURE.md:171` |

### Candidate overlay

| Owner front | Path | Evidenced boundary or role | Source |
| --- | --- | --- | --- |
| `measurement-engine` | `components/measurement-engine/` | Candidate-only offline adapters, cells and checker. MAIN owns product emitters. | `OWNERSHIP.json:13` · `components/measurement-engine/SINK_CONTRACT.md:5` · `components/measurement-engine/src/engine/agent/f1_qemu_desk.py:19` · `components/measurement-engine/tools/sink_check.py:446` |

Ownership follows the component path map. Root containers and stores whose paths
lack a mapped component front carry `owner_front: ABSENT` in the projection.

`OWNERSHIP.json:5` · `OWNERSHIP.json:13`

## Evidence and scope notes

- **Declared and effective capabilities** (Contract). CLI parsing, MCP advertisement, selector registration and effective binding are separate checks. Public desk status is `PLANNED (ATA-C)`. Private desk qualification applies only to its named surface. `docs/AGENT_CONTRACT.md:40` · `docs/AGENT_CONTRACT.md:63` · `docs/AGENT_CONTRACT.md:80` · `components/vp-direct/control/adapters_core/__init__.py:146` · `components/vp-direct/control/adapters_core/__init__.py:727` · `docs/b5/G02_LIVE_SCRIPT.md:117`
- **`catalogue/`** (Inventory). Legacy machine-readable catalogue. `catalogue/nodes.jsonl` is a generated index. `docs/COMPONENTS.md:43`
- **`contracts/`** (Inventory). Versioned wire schemas and examples shared by the process boundaries. `docs/ARCHITECTURE.md:53` · `contracts/v0.3/demo_control.schema.json:3`
- **Measurement coverage** (Contract). The sink contract keeps emission opt-in via `VP_MEAS_DIR`. Optional `corr` supports joins. Missing `corr` leaves a coverage gap. Candidate cell definitions and the offline checker establish the consumer boundary. Measured production emitter coverage is ABSENT — do not invent. `components/measurement-engine/SINK_CONTRACT.md:13` · `components/measurement-engine/SINK_CONTRACT.md:48` · `components/measurement-engine/SINK_CONTRACT.md:69` · `components/measurement-engine/src/engine/agent/f1_qemu_desk.py:19` · `components/measurement-engine/tools/sink_check.py:446`
- **`memoryweb-builtin/`** (Inventory). MemoryWeb site and workflow schema inputs and fixtures, including the sample chat site. `docs/COMPONENTS.md:75` · `memoryweb-builtin/sites/sample-chat/site.json:1`
- **REA pin manifests** (Inventory). The published `components/video-rea/contracts/ext/PINS.json` and the selected generation's `PINS.json` intentionally share a blob. The verifier checks byte identity. `components/video-rea/contracts/ext/verify.py:196` · `components/video-rea/contracts/ext/verify.py:197`
- **`route/`** (Inventory). Local document and symbol retrieval. `route/route_query.py` is maintained CLI tooling with `owner_front: ABSENT`. `route/docs.jsonl` is a generated index. `docs/COMPONENTS.md:43` · `route/route_query.py:723`
- **`router/`** (Inventory). Pinned router kit and gate. `router/index/SHA256SUMS` belongs to generated index data. `docs/COMPONENTS.md:43`
- **Takeover and qualification** (Contract). `metaviewer.role_switch/v0.3` uses the authenticated app. CLI and MCP attempts at `role_switch` receive `policy_denied`. Private G02 uses an emulated UI sender. Installed G02/T20 remains unverified, and installed attachment and UI receipt evidence is ABSENT — do not invent. `docs/AGENT_CONTRACT.md:77` · `docs/AGENT_CONTRACT.md:78` · `hackathon/mcp/vp_mcp/vp_mcp.py:1256` · `docs/b5/G02_LIVE_SCRIPT.md:117` · `docs/b5/G02_LIVE_SCRIPT.md:171`

## Generator and maintenance

The reviewed input is [inventory.json](inventory.json). It records both pins, tracked
paths and blob IDs, projected public shard rows, ownership, entry points, evidence spans
and relationships. Run `python3 -B tools/generate_c4_docs.py` at the repository root
to regenerate both Markdown views offline. Add `--check` to verify their bytes.

MAIN maintains the generator and root projection. Each component front reviews its
nodes and relationships. Update the reviewed input and regenerate when an entry point,
process boundary, relationship, ownership map or inventory delta changes.

`OWNERSHIP.json:5` · `OWNERSHIP.json:13`
