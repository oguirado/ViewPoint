# Use same-user custody for the trusted agent team

## Which agents share custody of desks under the same host user?

Answers: Option A, same-user custody, same UID, trusted agent team, per-agent identity, Computer, slot owner, custody visibility.

Option A treats agents running under the same host user as a trusted team. Per-agent identity is opt-in. The frontend model groups the slots held by an agent under that agent’s Computer. Slot ownership is enforced by the ViewPoint protocol within the same-UID trust boundary. [CITED: `docs/ARCHITECTURE.md:35`, `docs/AGENT_CONTRACT.md:63`]

### Decision source and rationale

The operator selected same-user custody as Option A. The architecture places the trust boundary at the host user and uses the protocol to coordinate work inside that boundary. A process compromised under the shared UID is inside the trusted boundary. Workload isolation depends on the workload kind. [CITED: `docs/ARCHITECTURE.md:35`, `docs/ARCHITECTURE.md:37`]

### Effective pin and surface

At candidate `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` [CITED], CLI and MCP desk calls carry session and agent context. The private G02 recovery path verifies the active invocation, requires owner-controlled retained directories and checks host custody visibility. [CITED: `docs/AGENT_CONTRACT.md:11`, `docs/b5/g02_private_runtime.py:2112`, `docs/b5/g02_private_runtime.py:2123`, `docs/b5/g02_private_runtime.py:2127`]

### Consequences

Keep one desk call in flight per `capsule_id`. The desk owner lock refuses a concurrent call with `OWNER_BUSY`. Private recovery refuses with `G02_RECOVERY_EVIDENCE_INCONSISTENT` when the retained authority state is outside owner control. [CITED: `docs/AGENT_CONTRACT.md:63`, `docs/b5/g02_private_runtime.py:2124`]

**Accountable steward** — MAIN, proposed for the shared product contract. [CITED: `OWNERSHIP.json:4`]
