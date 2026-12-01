<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Wave P qualification

`qualify.py --mode offline` runs the recorder, physical delay and AT-SPI functional controls.
`--preflight` prints admission evidence without building or acquiring a workload.
`--mode timed` returns rc 3 with `timed_qualification=NOT-DONE` when admission fails.
`--mode auto` still runs the offline controls on a hold. A timed invocation that has started returns rc 3 on invalid data or a budget breach.

Run from the Wave P worktree in an owned scope with `MemoryHigh=6G` and `MemoryMax=8G` or lower limits.
Use an outer deadline and a private network namespace with disposable tmpfs at `/tmp` and `/run/user/<uid>`.
Keep the host PID namespace and a matching procfs for exclusion checks.
An inherited display, Wayland display, session bus, AT-SPI bus or Xauthority is rejected before acquisition.
Timed acquisition needs a scheduler-issued cgroup v2 partition with requested, effective and effective-exclusive CPUs `16-19` and no ancestor CPU quota.
The runner never changes the scheduler, affinity, factory or competitors.

From inside the lease and private mounts, with the registered `TORO_TELEMETRIA_SESSION_ID` exported, invoke:

```sh
python3 -IB components/vp-direct/qa/instrument/qualify.py \
    --mode timed --git-sha "$P_BASE_SHA" --scratch "$P_RECEIPT_DIR" \
    --registration "$P_REGISTRATION" --registration-sha256 "$P_REGISTRATION_SHA256" \
    --timed-receipt "$P_RECEIPT_DIR/qualification.jsonl"
```

Add `--preflight` to inspect the same inputs without acquiring the workloads. The registration SHA-256 is an independent scheduler/operator pin. The output journal must be fresh. Its freeze row precedes timed work and contains the pins, caps, profiles, attempts, deadlines and order. Slot rows retain scheduled attempts and outcomes. A lost lease or invalid slot leaves the group unscored and records the skipped slots.

## Registration fields

| Object | Required data |
|---|---|
| Top level | `schema: "vp.wave-p.registration/v1"`, `base_git_sha`, `session_id`, numeric `toro_session`, `calibration_scopes`, `lease` and `profiles`. |
| Lease | Scheduler-issued `id`, kernel `boot_id`, `owner_uid`, exact cgroup `cgroup` path, `device`, `inode`, `host_pid_namespace`, `initial_threads` mapping TID strings to Linux start ticks, and `start_ns`/`end_ns` in the local `CLOCK_MONOTONIC` domain. |
| Exclusions | `excluded` contains `PR1–PR6`, `ID`, `BULK`, `TRIAL`, `U`, `Q`, `T`, `HOST`, `CI`, `KVM`, `unregistered-build` and `unregistered-cpu-memory-io`. Record the exclusion before acquisition and maintain it through drain. |
| Factory | Nonempty `factory` mapping names to `cgroup`, `device`, `inode`, `owner_uid` and counter specs. `work` names a `path`, `key` (null for a single integer) and `unit`. `throttle` names a `cpu.stat` `key` and `unit`. `lease.useful_work` names a separate counter `path` and `key` for the protocol witness. |
| Thermal and watcher | `thermal_sensors` maps sensor names to sysfs `path`, `celsius_divisor` and `max_celsius`. `private_start_watcher` contains `lease_id` and the protocol's samples with `monotonic_ns`, `cpu_pct`, `load1` and `gpu_pct`. |
| Profiles | Exactly `live` and `event-heavy replay`. Each supplies a pinned normal `backend` executable, named `inputs`, `slot_deadline_ns`, `attempts`, a JSON `success` field/value map and a list of `receipt_fields` covered by the expected receipt digest. Each executable and input pin contains `path` and `sha256`. Input paths are inside the worktree or receipt root. |
| Display | `live.display` is a local display at or above `:90`. `live.x_server` pins the Xvfb executable. Replay uses `display: null`. The runner owns the live X server. Backends that need D-Bus or AT-SPI provision their own private bus in the supplied disposable environment. |
| Attempts | Each item has a unique `id`, exact `argv` list with no shell interpretation, and `receipt_sha256`. Pass named inputs as whole tokens `{input:name}` and the slot directory as `{scratch}`. The backend completes synchronously with exit status zero and one JSON receipt on stdout. The expected digest covers the selected top-level fields serialized as sorted compact JSON with Python's default ASCII escaping. Register the effect-bearing fields and completion status. |

The primary endpoint covers identical work through validated synchronous receipt completion.
Each enabled slot also runs a complete-scope calibration against matched empty Python entry and an attribution companion interval using the same verified workload.
The attribution pass clocks nonoverlapping entry/exit intervals on the producer thread and subtracts matched empty-boundary cost. Its denominator is its own enabled outer interval. Main throughput uses the primary intervals.
The scorer pools counts and duration per resampled matched block, excludes pilots and keeps both profiles and the compiled-out control distinct.

Registered production inputs, the host lease and live startup grant are required evidence for a physical timed receipt.
