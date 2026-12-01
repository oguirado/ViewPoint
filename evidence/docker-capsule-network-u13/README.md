# Docker capsule network and U13

The v0.4 run specification defaults to Docker's built-in bridge. An explicit
`none` requires a loopback-only kernel view. Host and custom networks are
refused. The manager also checks the Docker attachment inventory before
starting and again before command dispatch.

Wire requests through `Manager.CreateRunSpec` must supply a
`resource_caps` object and zero swap. Omitted memory defaults to 2 GiB
[TARGET] and omitted PIDs default to 64 [TARGET]. The manager passes explicit
caps to Docker and reserves the caps through `NewPythonLedger`. Configure
the shared admission ledger root, canonical profile payload root, bounded
total PID budget, and `tools/docker_capsule_ledger.py`. The PID budget counts
leases with explicit PID reservations, including held leases. Legacy leases
retain their existing memory admission policy. W0 must prove cleanup before
the fenced release. A same-name container visible in the W0 baseline is
refused before admission. A collision discovered after dispatch retains
the existing quarantine and recovery behavior.

Command perception returns the existing bounded command receipts and
verified exchange artifacts. The level-zero label travels with the native
binding and sealed evidence. Levels 1 and 2 [CITED: Docker capsule O3
design] are refused as `UNSUPPORTED`.

## Offline verification

From the repository root, run the offline gate in a capped systemd user scope.
The gate builds the driver, verifies the contract and W0 checks, and runs the
serial qualification inside a disposable user and PID namespace.

```sh
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  bash tools/check_docker_capsule.sh
```

The offline harness installs the disposable Docker CLI, supplies synthetic
host telemetry and reads the synthetic kernel inventory. The production
manager, ledger code and W0 witness run against those fixtures. Each
recovery case kills its own child at the requested durable checkpoint.
The harness records requests and receipts in private JSONL and stops on
unproven caps, residuals or custody. A PID-capacity refusal stops the ramp
after verified cleanup.

## Operator qualification

The `--live` mode requires a local Docker CLI, a private shared admission
ledger root, a local digest-pinned workload image, a separate local
digest-pinned VOLUME image for the refusal control, and a credential-free
HTTP(S) endpoint reachable through the default bridge. The workload image
needs a persistent entrypoint and `/bin/true`, `/bin/sleep`, and
`/usr/bin/curl`. Use a numeric endpoint address for the paired egress
controls. Run in the capped systemd user scope specified by the O3 design.

L0 creates and retires a dedicated managed probe with network `none`.
Use `--serial-batch N` for one L1 capsule, paired L2 egress controls,
serial L3 recovery, N timed L4 capsules, and the read-only L5 audit.
The `--concurrency-ceiling N` schedule retains the previous capacity ramp.
