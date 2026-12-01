# p1-wc-broker-lifecycle a1 — builder report

## Source evidence

- GitHub connector read both task files and both bound Python sources at explicit `ref=bridge/integration`. Live Git ref resolved to `9c418c4ab2cb4cc43af302a4c4d62639e4ce9bf7`. The card's older `c3717ec28e99abd972dd4137bbebd290c7246d08` was not used to fork the branch.
- `wender/perceive/harvest_broker.py`: source blob `3a8e545a07475fe1547e75cf4ee2758123bcbf46`, UTF-8 bytes 27676; registration lines 342–407, epoch 415–430, commands 432–542, STOP 571–599, close 601 onward.
- `wender/perceive/session_registry.py`: source blob `142c03c4f5d14b90d119489a43673ff8a086f93f`, UTF-8 bytes 23858; structural Handle lines 58–73, TargetRecord 101–118, strict register 389–415, resolve 450–453, bind_attachment 455–472, advance_epoch 474–478, stop 579–581, acknowledge_cleanup 583–592.
- Source SHA-256 used exact returned UTF-8 content with independently implemented SHA-256 (known-vector self-test passed).

## Evidence answers

- **E0 / request_index 0:** `5badfab6055cd3075a6a2ad31a1a370acbd5c9b8903821823c9753a84e590818`
- **E1 / request_index 1:** `class BrokerError(Exception):`
- **E2 / request_index 2:** `b3d14c813d5c7d1fc282050be99ab348b9746101ae38e0011949c2793bd6e26d`
- **E3 / request_index 3:** `class RegistryError(ValueError):`

## Changes

1. `wender/perceive/harvest_broker.py`: real registry registration, structural handle and epoch reconciliation; bounded synchronized reservations, STOP fencing, late-reply suppression, deferred cleanup and observed termination before acknowledgement.
2. `tests/test_p1_wc_broker_lifecycle_unit.py`: 14 deterministic offline tests of genuine production registry imports, command sends, exact barriers, ownership, STOP, late replies, capacity, immutable RGB/source hashes and worker joins; no skips, sleeps, network or frame-byte files.
3. `docs/spec/p1_wc_broker_lifecycle.md`: interface and source citations, refusals, VM/host qualification, mutation and unresolved owner evidence.
4. `.wavemind/bridge/outbox/chatgpt/p1-wc-broker-lifecycle/a1/report.md`: this report.
5. `.wavemind/bridge/outbox/chatgpt/p1-wc-broker-lifecycle/a1/result.json`: machine-readable collection payload.

## Test output observed

The *exact requested command* was executed in an **isolated VM reproduction**, using the patched broker implementation and a small strict simulation of the registry API. This isolated run is **not itself** a full repository checkout; the separate GitHub-hosted gate below is.

```text
$ python3 -m unittest tests.test_p1_wc_broker_lifecycle_unit
..............
----------------------------------------------------------------------
Ran 14 tests in 0.012s

OK
```

After the green original control, isolated semantic mutations: **5 kills / 5 valid mutants**, **0 survivors**, **0 invalid focused controls**, **0 equivalences established**, **1 deliberately missing anchor excluded**. Mutants: STOP guard; old-epoch reply; closed reply; double reservation release; attachment observation. Crashes and import failures did not count as kills. This was not a full checkout mutation campaign.

Observed refusals inspected actual send lists, reservation counts, sequence and event histories, registry quarantine and cleanup: overflow had one send at capacity one and discarded its reply; stop after preparation sent nothing; old-epoch and closed replies were discarded; target-specific STOP allowed its sibling; caller attachment cleanup did not close a caller-owned target.

## Limitations

- **Full checkout gate: PASS (GitHub Actions).** The `bridge-gate` workflow checked out the actual PR merge candidate on GitHub's Ubuntu 24.04 / Python 3.12 runner and executed `python3 -m unittest tests.test_p1_wc_broker_lifecycle_unit`: **Ran 14 tests in 0.044s — OK**, conclusion `success`, run [39586222425](https://github.com/oguirado/wender-agent/actions/runs/39586222425), job `119175673656`, check-run head `0268bd8bd888ad6d91dad8504cc3c37433d3e4e0`. The local VM still cannot clone the private repository (DNS), but the GitHub-hosted clean checkout supplies the missing real-repository gate evidence. The conductor's independent host acceptance remains unverified.
- This GitHub per-file connector generated sequential commits on the explicit worker branch. There were no writes to main/integration and no merge.
- Four 640×360 windows, capture-to-description p95 50 ms, CPU mean 8 ms/window, scheduler p95 1 ms/round, offline transport round p95 100 ms are **TARGET**, not measured. Queue wait, CPU service, provider time and app outcome latency must remain distinct; empty populations refuse.
- STOP is fenced at the final metadata reconciliation before I/O; requests already inside external transport remain in-flight and their replies are fenced on return. Live cancellation and remote lifecycle guarantees depend on unverified owner instrumentation.

## ABSENT

Host timing data, real browser/network transports, TabManager ownership and cleanup proof, detector/reducer outcome evidence, live capsule/UI evidence, full-repository mutation denominator, merge and conductor acceptance: **AUSENTE**. The actual GitHub Actions full-checkout code gate is PASS, not AUSENTE. No missing owner evidence is treated as zero or success.
