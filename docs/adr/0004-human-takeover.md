# Reserve human takeover and release for the authenticated app

## Who may take or release human control of a desk?

Answers: human takeover, release control, authenticated app, role switch, agent CLI, MCP, policy_denied, CONTROL_REVOKED, fresh frame.

Only the authenticated app can take or release human control. It sends `metaviewer.role_switch/v0.3` with role `human` to take control or `agent` to release it. The CLI `mvctl capsule` and MCP `vp_capsule_call` agent routes return `policy_denied` for `role_switch`. [CITED: `docs/AGENT_CONTRACT.md:77`, `docs/AGENT_CONTRACT.md:78`, `ui/electron/hostBindings.js:986`, `agents/metaviewer_agents/mvctl.py:951`, `hackathon/mcp/vp_mcp/vp_mcp.py:1285`]

### Decision source and rationale

The frontend controller model defaults to agent control and reserves human takeover and release for the authenticated app. For an active VM desk, Core requires its delivery fence. It holds that fence until the no-input state is durable, so the switch and guest input commits share the same delivery boundary. [CITED: `docs/ARCHITECTURE.md:123`, `core/src/serve/role_switch.rs:58`, `core/src/serve/role_switch.rs:84`]

### Effective pin and surface

At candidate `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` [CITED], the authenticated UI route is **IMPLEMENTED**. Private G02 exercises it with a sender marked `emulated`. Installed G02/T20 still requires the operator’s ViewPoint gesture. The installed UI receipt and attachment values are **ABSENT — do not invent**. [CITED: `docs/AGENT_CONTRACT.md:77`, `docs/b5/G02_LIVE_SCRIPT.md:117`, `docs/b5/G02_LIVE_SCRIPT.md:171`]

### Consequences

On `CONTROL_REVOKED`, pause agent input and keep readback available while the desk remains active. Resume with a newly authorized action after a matching successful release result, active surface control returned to `agent`, a valid lease and a fresh verified frame. [CITED: `docs/AGENT_CONTRACT.md:78`, `docs/AGENT_CONTRACT.md:117`]

**Accountable steward** — MAIN, proposed with `vp-direct` for component review. [CITED: `OWNERSHIP.json:9`]
