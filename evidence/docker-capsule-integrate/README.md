# Docker capsule integration

`daemon-adapter/internal/dockermanaged/managed.go` routes v0.4 requests
through `Manager.CreateRunSpec` and binds sessions to an argv-only
`CommandPort`. The manager keeps bounded raw stdout and stderr, verifies
the exchange artifact from the same bytes it hashes, and seals the attempt
through `attempt_evidence.go`.

The v0.4 network default is Docker's built-in `bridge`. Explicit `none`
requires a loopback-only kernel view. The manager verifies the network
attachment and process identity before start and command dispatch. The legacy
v0.3 managed Docker path retains its `none` default.

`daemon-adapter/internal/dockermanaged/custody.go` observes Docker and
kernel state. For bridge capsules, `custody_network.go` binds the full
container, network, endpoint, namespace and veth identities so foreign
network churn cannot stand in for owned cleanup. The independent
`tools/l3/w0-docker-witness/cleanup_witness.py` checks retained intent and the
final evidence. Verified cleanup and the matching fence determine release.

`daemon-adapter/internal/dockermanaged/python_ledger.go` bridges the
manager to `tools/docker_capsule_ledger.py`. The ledger persists
`admission_lease_record/v0.3` with `reserve_pids` for callers that reserve
PIDs. It maintains the v0.2 shape for legacy requests and decision receipts.
The production qualification entry point is
`daemon-adapter/cmd/mv-docker-qualification-driver/main.go`.

| Recovery state | Meaning |
|---|---|
| `released_never_allocated` | Independent observations and the fence prove native allocation never occurred. |
| `allocated` | Native allocation is proven and verified retirement is still owed. |
| `retired` | Native retirement, W0 and release of the matching fenced reservation are verified. |
| `held_unknown` | A proof is missing or inconsistent. The reservation stays held and automated retries stop. |

The offline suite checks the lifecycle, fenced recovery boundaries,
process termination inside a disposable user and PID namespace, and
controlled residuals. The U13 runner checks bridge and `none` with
its own disposable CLI. See the [U13 instructions](../docker-capsule-network-u13/README.md).
