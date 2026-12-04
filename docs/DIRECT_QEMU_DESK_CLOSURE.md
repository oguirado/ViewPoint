# Direct QEMU desk closure and portability

## Why direct QEMU under the scoped custodian?

Answers: why direct QEMU replaces Docker desk births, how Option A custody works, what stays offline

Graphical B5 desks (`notepad-vm`) launch `qemu-system-*` directly inside the attempt's delegated user cgroup v2 leaf scope instead of delegating container creation or payload ownership to a host Docker daemon [CITED: `daemon-adapter/internal/headless/qemu_desk_launch.py`, `components/OpenSuperficies/src/vmsurface/launch/launch.go`].

- **Single same-user custody chain (Option A).** Before any protected resource open or helper birth, `qemu_desk_launch.py` creates `<cgroup_root>/desk-<attempt_id>/attempt.scope` (`cgroup2fs`, `O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC`), enforces ancestor/leaf `memory.high`, `memory.max`, `memory.swap.max`, `cpu.max`, `pids.max` and `cpuset.cpus`, and spawns a `PR_SET_CHILD_SUBREAPER` custodian inside `attempt.scope` via `clone3(CLONE_INTO_CGROUP | CLONE_PIDFD) + fexecve`.
- **No unaccounted helpers.** Every process in the capsule lifecycle — custodian, `metaviewer-core`, `mv-daemon-adapter`, `srf-identity-admin`, `srf-identity-surface`, `srf-vm-entry`, the dynamic ELF loader + `qemu-system-*`, and the persistent `xpra.sock` relay — is born inside `attempt.scope` and audited against the registered scope allowlist (`DESK_FOREIGN_HELPER_SPAWNED` on any unexpected birth) [CITED: `components/OpenSuperficies/src/programsurface/launch.go`].
- **Bind authority and retained artifact identities to actual VM spawn.** `b5_desk_driver.py` and `qemu_desk_launch.py` unconditionally verify the signed `vp.desk_launch_intent_receipt/v1` via `load_public_signer` (`tools_signer` mandatory) and enforce exact canonical RFC 8785 JCS bytes without whitespace trimming before birth, while `b5_desk_driver.py --stop` fences in-flight births under `spawn-gate.lock` without blocking on `owner.lock` even before `attempt.json` exists. `srf-vm-entry` consumes a single resolved plan (`vp.srf_vm_resolved_plan/v1`), independently joins the plan's `run_id`, `boot_id`, `attempt_id`, `incarnation`, `scope`, and `invocation_id` to the HMAC-authenticated `vp.qemu_desk_custody/v2` authority record, validates both `expected_entry_argv` and `expected_qemu_argv`, retains verified `O_CLOEXEC` file descriptors across preparation and execution (retained child descriptor slots and QEMU `-add-fd` `/dev/fdset/1..2` for `Image`, `root.raw`, and `private.qcow2`), durably persists and fsyncs attempt-bound `spawn_in_progress` records (`spawn-gate-outcome.json` HMAC-sealed + `vm-holders.json` `phase: "spawning"`), unconditionally revalidates durable intent, custody, scope, and retained file pins on the normal path after pre-birth fsync, checks cancellation and stop fences, and samples the final grant and intent monotonic deadlines strictly after all invariant and fence reads complete immediately before `q.Start()` [CITED: `components/OpenSuperficies/src/vmsurface/resolvedplan/plan.go`, `components/OpenSuperficies/cmd/srf-vm-entry/runtime.go`].
- **Verified retirement, descriptor-relative AC-10 pidfd/cgroup signalling, and honest exit accounting.** Neither Go (`srf-vm-entry`, `vm_direct.go`, `killguard.go`) nor Python (`qemu_desk_launch.py`) ever signals a numeric process group or reopens cgroup controls by pathname: all cgroup inspection, freeze/kill signalling, leaf cleanup, and parent-verified `rmdir` operations act relative to the `(st_dev, st_ino)`-verified `scope_fd`, individual process termination uses AC-10 `pidfd` signalling verified against `boot_id`, `start_ticks` and scope membership (never signalling after the waiter reaped QEMU), and both Python recovery/stop and `srf-vm-entry --retire-scope` unconditionally require an HMAC-authenticated `desk-custody.json` joined to exact `attempt_id`, `boot_id`, `incarnation`, `scope`, `invocation_id`, and `run_id` bindings before retiring a scope or accepting `scope-populated-zero.json` (`populated 0`) on `ENOENT`. Inventory-free closures never become `terminal-open.json` (`DESK_NEVER_STARTED` on authenticated no-birth; `DESK_CUSTODY_UNPROVED` or `DESK_EXIT_UNOBSERVED` retaining charge when closure or exit proof is incomplete), and public `add` requires live scoped inventory plus an Ed25519-signed `vp.desk_launch_receipt/v1`.
- **Zero runtime Docker or Go invocations and serialized per-slot guest handoff gating.** Once `setup.json` pins `vm_closure` (`closure-manifest.json`) and `vm_image`, runtime admission, profile measurement, launch, observation and retirement execute zero `docker` or `go` subprocesses; standalone `private.qcow2` creation requires both `mke2fs -L srf-profile` and `qemu-img convert` + `qemu-img check`. Active desk incarnations (`vp.active_desk_incarnation/v1`) are keyed strictly by the authenticated claim's `slot_id` (`slot-<slot_id>`) and updated atomically only after verified live readiness and Tools-signed `vp.desk_launch_receipt/v1` registration; authoritative replacement of an incumbent desk requires the driver's recorded `--replaces-run` target (`vp.desk_replacement_target/v1`, bound to the incumbent's signed grant and HMAC-authenticated custody), and the superseded slot's record is rewritten only after that target validates, so independent slots share neither a record nor a lock under one owner configuration and ledger; `srf-vm-entry` acquires hub `writeMu`, `input-gate.lock`, and `active_incarnation.lock` across O(1) `metaviewer-core` checkpoint/tail lease checks (`<= 100,000` records), binds each handoff to its HMAC-authenticated `proposal_id`, `surface_id`, `slot_id`, and `incarnation`, persists `authorized` before guest frame emission, and records `delivered` only on observed zero guest exit, while `launch_owner`, `NativeCoreTransport`, CLI `mvctl capsule`, and MCP `tool_capsule` validate envelopes and emit redacted `r34` replies with bounded private reads and `run_id`-bound recovery.

## Verified closure layout

Answers: what files make up the extracted VM closure, how image artifacts are verified without starting containers

`extract_vm_closure` exports the enrolled VM image filesystem archive (`docker image inspect` + `docker image save`, zero container births) and compiles deterministic `OpenSuperficies` host binaries (`CGO_ENABLED=0 -trimpath -buildvcs=false -ldflags=-buildid=`), sealing every regular file into `closure-manifest.json` (`vp.qemu_desk_vm_closure/v1`) [CITED: `daemon-adapter/internal/headless/qemu_desk_launch.py`].

```text
<closure_root>/
  closure-manifest.json             # vp.qemu_desk_vm_closure/v1 (SHA-256 of every file)
  bin/
    srf-vm-entry                    # Scoped native VM supervisor + SpawnGate + SRF1 mux
    srf-identity-surface            # Direct-VM capsule controller (AX, frame, input, stop)
    srf-identity-admin              # Private identity store provisioner
  guest/
    MANIFEST.sha256                 # Upstream guest build digest manifest
    Image                           # Guest Linux kernel image (or bzImage on x86_64)
    root.raw                        # Read-only guest rootfs (Xvfb, openbox, xpra, srf-notepad)
  qemu/
    bin/qemu-system-<arch>          # System emulator binary
    lib/ld-linux-<arch>.so.*        # Bundled ELF interpreter (--inhibit-cache --library-path)
    lib/*.so*                       # Bundled shared library closure for qemu-system-<arch>
    share/qemu/*                    # Firmware blobs and keymaps (-L <closure_root>/qemu/share/qemu)
```

## Architecture-specific versus architecture-neutral closure pieces

Answers: which closure pieces change between aarch64 and x86_64, what stays architecture-neutral, how Windows and macOS map onto the same direct path

The direct-QEMU path separates architecture-specific binary and machine artifacts from architecture-neutral custody, storage, transport and policy contracts so the same launcher, resolved plan and wire protocols serve `aarch64` today and `x86_64` next.

### Architecture-specific pieces

| Closure / host piece | `aarch64` today (`arm64`) | `x86_64` target (`amd64`) | Portability rule |
| --- | --- | --- | --- |
| Enrolled source image | `opensuperficies-vm-arm64` (`Architecture: arm64`) | `opensuperficies-vm-amd64` (`Architecture: amd64`) [TARGET] | Inspected dynamically by digest; never hard-coded to a stale image ID. |
| Guest kernel (`guest/`) | `guest/Image` + `console=ttyAMA0` | `guest/bzImage` (or `vmlinuz`) + `console=ttyS0` [TARGET] | Pinned in `guest/MANIFEST.sha256` and `closure-manifest.json`. |
| Guest rootfs (`guest/root.raw`) | Read-only `arm64` ext4/squashfs userspace (`srf-guest-init`, `srf-guest-agent`, `Xvfb`, `xpra`, `srf-notepad`) | Read-only `amd64` userspace built from the same `OpenSuperficies` guest sources (`GOARCH=amd64`) [TARGET] | Identical `/init`, `SRF1` virtio-serial ports and `/run/srfview/xpra.sock` contract inside the guest. |
| QEMU system binary & machine flags | `qemu/bin/qemu-system-aarch64` with `-machine virt-8.2,accel=kvm,gic-version=host -cpu host,pmu=off` and `virtio-blk-device` / `virtio-serial-device` | `qemu/bin/qemu-system-x86_64` with `-machine q35,accel=kvm -cpu host` (or `microvm`) and `virtio-blk-pci` / `virtio-serial-pci` [TARGET] | Encoded in `vp.srf_vm_resolved_plan/v1` `qemu` block; `srf-vm-entry` validates the resolved argv against the plan. |
| Bundled ELF loader & shared libraries | `qemu/lib/ld-linux-aarch64.so.1` + `aarch64-linux-gnu` `.so` closure | `qemu/lib/ld-linux-x86-64.so.2` + `x86_64-linux-gnu` `.so` closure [TARGET] | Invoked via `<loader> --inhibit-cache --library-path <closure>/qemu/lib` so QEMU never depends on host system library drift. |
| Firmware / ROM data (`qemu/share/qemu/`) | `efi-virtio.rom` and ARM64 virt data files | `bios-256k.bin` / `qboot.rom` / `kvmvapic.bin` / `efi-virtio.rom` [TARGET] | Loaded exclusively from `-L <closure>/qemu/share/qemu`. |
| Host compiled binaries | `GOARCH=arm64` (`srf-vm-entry`, `srf-identity-surface`, `srf-identity-admin`, `mv-daemon-adapter`) and `aarch64-unknown-linux-gnu` (`metaviewer-core`) | `GOARCH=amd64` and `x86_64-unknown-linux-gnu` builds from the same source trees [TARGET] | Pure Go (`CGO_ENABLED=0`) and Rust workspace builds with no inline assembly lock-in. |
| Host virtualization & containment substrate | Linux `/dev/kvm` (`aarch64`) + delegated cgroup v2 + `clone3` / `pidfd_open` | Linux `/dev/kvm` (`x86_64` Intel VT-x / AMD-V) + delegated cgroup v2 + `clone3` / `pidfd_open` [TARGET] | Verified before admission (`DESK_KVM_UNAVAILABLE`, `DESK_CGROUP_UNAVAILABLE`). |

### Architecture-neutral pieces (unchanged across `aarch64` and `x86_64`)

- **Schemas and receipts:** `vp.srf_vm_resolved_plan/v1`, `vp.qemu_desk_vm_closure/v1`, `vp.qemu_desk_runtime_closure/v2`, `vp.desk_launch_intent_receipt/v1`, `vp.desk_launch_receipt/v1`, `vp.reap_witness/v1`, `vp.srf_vm_holders/v1`, `vp.srf_vm_exit/v1`, and RFC 8785 JCS guardian policies (`DESK_GUARDIAN_POLICY_MISMATCH` with `r34` recovery fields).
- **Writable disk identity proof:** standalone QCOW2 v3 `private.qcow2` disk formatted from an `mke2fs -L srf-profile` ext4 image (backing chain forbidden), bound by `(st_dev, st_ino)`, virtual `size_bytes`, 65536-byte `header_sha256` and `Nlink == 1`, verified in both `srf-vm-entry` (`fstat`) and `/proc/<qemu_pid>/fd`.
- **Host-to-guest mux and display readiness:** `SRF1` virtio-serial channels (`opensuperficies.control`, `opensuperficies.agent`, `opensuperficies.view`), persistent `/run/srfview/xpra.sock` -> host `xpra.sock` bridge, native `'P'`-framed bencode `xpra` `hello` + `disconnect` readiness probe, and `metaviewer-core` `v0.2` lease/epoch/focus input arbitration.

### Cross-OS hosting through a Linux virtualization layer (Windows and macOS)

The direct-QEMU custody contract relies on Linux kernel primitives (`cgroup2fs` `cgroup.events`, `clone3(CLONE_INTO_CGROUP | CLONE_PIDFD)`, `pidfd_send_signal`, `PR_SET_CHILD_SUBREAPER`, `AF_UNIX` `SO_PEERCRED` and `/dev/kvm`).

| Host OS | Execution layer for the direct-QEMU custodian | Hardware acceleration requirement | Current qualification status |
| --- | --- | --- | --- |
| Linux (`aarch64` today; `x86_64` next) | Native user session under delegated systemd cgroup v2 | `/dev/kvm` read/write access in the user session | `aarch64` offline closure + KVM tests implemented; `x86_64` closure build: `ABSENT — do not invent`. |
| Windows (`x86_64` / `arm64`) | Linux utility VM layer (WSL2 / Hyper-V Linux VM) running the unchanged Linux custodian, cgroup v2 hierarchy, `metaviewer-core` and `srf-vm-entry`, exposing `xpra` / Core sockets to the Windows UI shell [TARGET] | Nested virtualization enabled so `/dev/kvm` is exposed inside the Linux utility VM | Design target only; Windows host qualification: `ABSENT — do not invent`. |
| macOS (`arm64` Apple Silicon / `x86_64`) | Linux utility VM (`Virtualization.framework` / HVF Linux VM) running the unchanged Linux custodian + cgroup v2 closure when nested `/dev/kvm` is available (M3+ Apple Silicon), or substituting `-accel hvf` only under a separate host-custody contract [TARGET] | Nested `/dev/kvm` inside the Linux utility VM for unchanged Option A cgroup v2 custody | Design target only; macOS host qualification: `ABSENT — do not invent`. |
