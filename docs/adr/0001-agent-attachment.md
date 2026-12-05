# No operator keys for ordinary agent attachment

## Who provisions the keys for ordinary agent attachment?

Answers: ordinary agent attachment, user-level installation, local receipt identity, operator keys, credential entry, registry key, sudo, automatic discovery, private G02 signers.

There are no operator keys for ordinary agent attachment. User-level installation owns local receipt identity. The private authority provisions its own signers. Installed automatic attachment is PLANNED (ATA-B) at the candidate pin. [CITED: `docs/AGENT_CONTRACT.md:3`, `docs/b5/g02_private_runtime.py:947`]

### Decision source and rationale

The operator’s agentic-work ruling calls for end-to-end harness operation and removing routine operator handoffs. The later private-profile approval covers the profile. It leaves credential provisioning with the qualification environment. The private Tools authority provisions its own Tools signer and MAIN witness signer. [CITED: `docs/AGENT_CONTRACT.md:3`, `docs/b5/g02_private_runtime.py:947`, `docs/b5/g02_private_runtime.py:950`]

### Effective pin and surface

At candidate `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` [CITED], automatic discovery and the service-independent provider are **PLANNED (ATA-B)**. The existing CLI and MCP paths use a verified attachment. Private G02 qualification still requires qualified credential provenance and provisions signers within its authority. [CITED: `docs/AGENT_CONTRACT.md:3`, `docs/AGENT_CONTRACT.md:40`, `docs/AGENT_ENTRY.md:18`, `docs/b5/G02_LIVE_SCRIPT.md:117`, `docs/b5/g02_private_runtime.py:947`]

### Consequences

Use the current authenticated attachment and its bound desk tools. If the desk tools are missing from MCP discovery, report the attachment as unavailable and route the session to preflight. Keep the attachment procedure in Agent Entry and the private qualification procedure in the G02 live script. [CITED: `docs/AGENT_CONTRACT.md:40`, `docs/AGENT_ENTRY.md:18`, `docs/b5/G02_LIVE_SCRIPT.md:117`]

**Accountable steward** — MAIN, proposed for the shared product contract. [CITED: `OWNERSHIP.json:4`]
