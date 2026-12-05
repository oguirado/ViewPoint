# Publish versioned contracts and advertise only bound capabilities

## Which backends can the public desk binding open today?

Answers: Firecracker microVM, qemu-desk, public desk binding, CLI/MCP registration, schema compatibility, installed qualification.

The public desk binding can open a QEMU slot through `qemu-desk`. A graphical Firecracker slot requires its own effective binding and installed qualification. At `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` [CITED], public CLI/MCP desk `add` admits only `kind: vm`, `mode: agent`, `profile_id: notepad-vm`. A `microvm` request to that binding receives `policy_denied`. [CITED] `docs/AGENT_CONTRACT.md:63`, `components/vp-direct/control/adapters_core/__init__.py:35`, `components/vp-direct/control/adapters_core/__init__.py:727`.

### Decision and rationale

Publish the versioned JSON schema before adding any producer or consumer. Put breaking changes in a new contract version directory. Retain the old version while a pin uses it, and include valid and invalid examples checked by CI. A schema describes allowed messages. CLI and MCP registration identify exposed operations. Advertise a capability for a named backend and surface only with evidence of a matching runtime binding and qualification on that surface. The `add` schema includes `microvm`, so schema validation alone cannot establish desk admission. [CITED] `LAWS.md:16`, `LAWS.md:17`, `LAWS.md:18`, `docs/AGENT_CONTRACT.md:63`, `components/vp-direct/schemas/vp_capsule_call.args_v1.schema.json:168`.

### Effective surface and consequences

At the pin, `guest status` is `PLANNED (ATA-C)`, web and sandbox are `PLANNED (ATA-D/F4)`, and live resize is `PLANNED`. Keep these capabilities disabled pending effective bindings and qualification. F2-3A received `PASS_WITH_FIXES` [CITED] for a graphical Firecracker guest at `f421e904b74acb5e83771be75598d95696e9c46a`. That acceptance covers the in-guest editor and frame/input bridge. At the documentation pin, the host `qemu-desk` route still refuses `microvm`. Installed graphical Firecracker qualification is **ABSENT — do not invent**. [CITED] `docs/AGENT_CONTRACT.md:71`, `docs/AGENT_CONTRACT.md:72`, `docs/AGENT_CONTRACT.md:80`, `components/vp-direct/control/adapters_core/__init__.py:727`, `docs/b5/G02_LIVE_SCRIPT.md:171`.

### Stewardship and decision source

The accountable steward is `vp-direct` with MAIN for shared product behavior. Repository law L3 governs schema evolution, and the agent contract and adapter dispatch provide the public binding witnesses. Freeze this record upon acceptance. A changed decision gets a successor ADR with a `supersedes` link. Track current applicability in the citation index. [CITED] `OWNERSHIP.json:9`, `LAWS.md:15`, `docs/AGENT_CONTRACT.md:63`, `components/vp-direct/control/adapters_core/__init__.py:727`.
