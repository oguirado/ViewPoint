# ViewPoint C4 system context

## Who uses ViewPoint and which external systems does it depend on?

Answers: The human operator uses the authenticated ViewPoint app. Attached agents and harnesses use CLI or MCP to observe, propose and verify. ViewPoint invokes native workloads through the host and uses a qualified Tools authority on the private G02 surface.

This view covers the product system boundary and labels the private qualification dependency.
Candidate source revision `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` [CITED].
Public inventory revision `fc1d4842c61fceffed4f44ab8ce735a55887b34b` [CITED].

`docs/ARCHITECTURE.md:19` · `docs/ARCHITECTURE.md:20` · `docs/ARCHITECTURE.md:22` · `docs/AGENT_CONTRACT.md:40` · `docs/AGENT_CONTRACT.md:77` · `docs/b5/G02_LIVE_SCRIPT.md:117`

```mermaid
flowchart LR
    n_harness["Attached agent or harness (External)"]
    n_host["Host environment and workloads (External)"]
    n_human["Human operator (External)"]
    n_tools["Qualified Tools provider (Private G02)"]
    n_viewpoint["ViewPoint"]
    n_harness -->|"Observes, proposes and verifies via CLI or MCP"| n_viewpoint
    n_human -->|"Uses authenticated wall and takes or releases desk"| n_viewpoint
    n_viewpoint <-->|"Native execution, display and input"| n_host
    n_viewpoint -->|"Qualified desk authority for private G02"| n_tools
```

## Elements

| Element | Type and scope | Entry and responsibility | Evidence class and source |
| --- | --- | --- | --- |
| Attached agent or harness | External caller · External | `mvctl` or advertised MCP tools. Observes, proposes an action and waits for verification through its attachment. | Contract · `docs/ARCHITECTURE.md:20` · `docs/AGENT_CONTRACT.md:40` · `docs/AGENT_CONTRACT.md:83` |
| Host environment and workloads | External environment · External | Host and native workload interfaces. Supplies the execution environment, guest display and input. Custody and isolation follow the workload kind. | Static wiring · `docs/ARCHITECTURE.md:22` · `docs/ARCHITECTURE.md:35` · `docs/ARCHITECTURE.md:76` |
| Human operator | Person · External | Authenticated ViewPoint app. Uses the wall and can take or release a desk through the authenticated app. | Contract · `docs/AGENT_CONTRACT.md:77` · `docs/AGENT_CONTRACT.md:78` · `ui/electron/hostBindings.js:986` |
| Qualified Tools provider | Private authority and desk provider · Private G02 | Private G02 Tools service and qualified QEMU desk provider. The private G02 bootstrap starts a transient Tools authority and a headless Core session per lane. It requires the qualified profile, pinned Tools archive and custody evidence. | Private qualification path · `docs/b5/G02_LIVE_SCRIPT.md:117` · `docs/b5/G02_LIVE_SCRIPT.md:121` · `docs/b5/g02_private_runtime.py:751` · `docs/b5/g02_private_runtime.py:952` · `docs/b5/g02_private_runtime.py:963` |
| ViewPoint | Software system · Product | Authenticated app, agent CLI or MCP. Coordinates presentation, admission, native execution and verified evidence. | Static wiring · `docs/ARCHITECTURE.md:19` · `docs/ARCHITECTURE.md:21` · `docs/ARCHITECTURE.md:24` · `OWNERSHIP.json:3` |

## Relationships

| From | To | Direction and relationship | Scope, evidence class and source |
| --- | --- | --- | --- |
| Attached agent or harness | ViewPoint | → Observes, proposes and verifies via CLI or MCP | Product · Contract · `docs/ARCHITECTURE.md:20` · `docs/AGENT_CONTRACT.md:40` · `docs/AGENT_CONTRACT.md:83` |
| Human operator | ViewPoint | → Uses authenticated wall and takes or releases desk | Product · Contract · `docs/AGENT_CONTRACT.md:77` · `docs/AGENT_CONTRACT.md:78` |
| ViewPoint | Host environment and workloads | ↔ Native execution, display and input | Product · Static wiring · `docs/ARCHITECTURE.md:22` · `docs/ARCHITECTURE.md:76` |
| ViewPoint | Qualified Tools provider | → Qualified desk authority for private G02 | Private G02 · Private qualification path · `docs/b5/G02_LIVE_SCRIPT.md:117` |

## Evidence and scope notes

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
