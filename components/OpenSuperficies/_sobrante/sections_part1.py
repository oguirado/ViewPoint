# Section 1, 2, 3, 4
s1 = """
# DISTILLED CONTEXT BRIEFING: FULL MASTER SHELL, BACKEND IPC WIRING, AI AUTOMATION & FORENSIC SESSION RECORDING INTEGRATION

## 1. Executive Mission & System Operational Architecture

### 1.1 Architectural Purpose and Scope
OpenSuperficies is an ultra-low-latency, multi-tenant display and application hypervisor cockpit engineered for Linux aarch64 architectures, targeting high-throughput autonomous AI agent workflows and concurrent human operator oversight. The system synthesizes five heterogenous engineering disciplines into a cohesive, deterministic operating fabric:
1. **Host-Level Kernel Containment**: Hardware-enforced isolation spanning cgroups v2 hierarchies, namespace virtualization, Linux pseudoterminal allocation, and QEMU/KVM micro-virtualization.
2. **Deterministic Unix Domain Socket IPC**: A fail-closed, single-UID authenticated daemon (`srfd`) governing the lifecycle of isolated execution capsules via atomic state machines and durable write-ahead logging (WAL).
3. **Hardware-Accelerated Display Streaming**: Headless X11 virtual framebuffers (`Xvfb`), zero-copy memory-mapped display relays, Chrome DevTools Protocol (CDP) gateways, and low-latency Xpra multi-client video streaming.
4. **Permanent-Mount Svelte 5 WebGL2 Master Shell**: A high-density, multi-view operator cockpit developed with Svelte 5 runes (`$state`, `$derived`, `$props`, `$effect`), backed by a centralized WebGL2 broker context and achieving Cumulative Layout Shift (CLS) of 0.000000 [MEASURED].
5. **OpenFresnel / OpenNewton Forensic Session Recording**: Continuous, monotonic-clock-synchronized recording engine capturing video frame deltas and tamper-evident, append-only JSONL event streams with atomic four-artifact disk sealing at $t_0$.

### 1.2 OpenDesign Tri-Partite Division of Labor (Doctrine §10 & §13)
The development and operational verification of OpenSuperficies strictly adheres to the OpenDesign Tri-Partite Division of Labor:
- **Courier / Auditor (Antigravity 2 / Gemini 3.8 Flash High)**: Serves strictly as the mechanical gate auditor, environment orchestrator, and technical context courier. Performs deep substrate inspection, extracts factual ground truth from filesystem witnesses, identifies bidirectional gaps, and compiles dense context briefing packages exceeding 80,000 tokens [TARGET]. Antigravity 2 never modifies or improvises frontend component implementation code.
- **Builder (Claude Fable 5.1 / Frontier Engine)**: Acts as the primary implementation authority. Ingests the pre-digested context briefing, parses the synthesized XML builder prompt envelope, and authors production Go backend bridge bindings, Svelte 5 component runes, and reactive UI wiring without hallucinating APIs or deviating from verified substrate invariants.
- **Arbiter / Sovereign Human Operator**: Exercises ultimate command authority, arbitrating design forks, signing off on verification matrices (T01 through T22), and executing emergency physical kill-switches.

### 1.3 Core Operational Invariants & System Axioms
The architecture is bounded by five non-negotiable operational invariants:
- **INV-PANTALLA-01 (Permanent Mounting Guarantee)**: No master view (`CockpitMasterView`, `TelemetryMasterView`, `WorkspaceMatrix`) or utility drawer (`CajonAgentes`) is ever unmounted from the DOM. Master views live in static host `<div>` elements whose visibility is toggled exclusively via CSS `display: none` / `display: block`. This prevents the catastrophic 16.2 s reconnect penalty [MEASURED] associated with tearing down and re-establishing WebGL2 contexts, Xpra WebSockets, and PTY terminal streams.
- **INV-ORPHAN-01 (Zero-Orphan Process Teardown)**: Every spawned process, container, terminal shell, or microVM must be bound to a dedicated cgroup v2 slice and monitored by an active Linux subreaper (`PR_SET_CHILD_SUBREAPER`). Teardown follows a deterministic 7-rung ladder terminating with recursive `cgroup.kill` and non-destructive zombie draining, guaranteeing 0 orphan processes and 0 zombie tasks on the host.
- **DEC-4 (Singleton Master WebGL2 Broker)**: The master shell instantiates exactly one WebGL2 rendering context upon application startup. Subordinate views and viewport cards never call `canvas.getContext('webgl2')` independently. Rendering regions are coordinated via hardware scissoring (`gl.scissor`, `gl.enable(gl.SCISSOR_TEST)`), eliminating WebKitGTK compositor crashes caused by multi-context thrashing.
- **A2-5 (1.5-Second Continuous Emergency Abort Hold)**: Emergency actions that halt execution capsules, trip microVM isolation fences, or terminate sessions cannot be triggered by transient clicks. The operator must depress and hold the trigger affordance for a continuous duration of 1,500 ms [MEASURED], verified via `requestAnimationFrame` accumulators or hardware timers. Releasing the actuator prior to 1,500 ms resets the progress accumulator to zero with zero substrate side-effects.
- **INV-PROFILE-01 (Single-Writer Profile Contention Gate)**: Persistent browser profiles (`/data/profile/persistent`) enforce exclusive single-writer locking via kernel advisory locks (`flock -n 9`). If a second capsule attempts to attach to an active profile, it aborts immediately with deterministic exit code 69 [CITED] without modifying a single byte of profile storage.

```mermaid
graph TD
    subgraph Host Substrate [Linux aarch64 GB10 Host Substrate]
        srfd[srfd Daemon: Unix Domain Socket /run/srfd/srfd.sock]
        wal[Durable WAL: srfd.wal + srfd.wal.flock]
        gov[4-Variable Admission Governor]
        arr[Lease Epoch Arrendador]
        pty_bridge[Go PTY WebSocket Bridge: 127.0.0.1:10015]
    end

    subgraph Wails Cockpit [Wails v2 Desktop Architecture]
        app_go[cockpit/app.go: Wails RPC Bridge]
        app_svelte[App.svelte: Master Shell Layout & 40px Header]
        broker[MasterWebGL2Broker Singleton]
    end

    subgraph Views [Permanently Mounted Views]
        v1[VIEW-01: CockpitMasterView]
        v2[VIEW-02: TelemetryMasterView]
        v3[VIEW-03: CajonAgentes PTY Drawer]
        v4[VIEW-04: WorkspaceMatrix]
    end

    subgraph Isolation Tiers [Execution Isolation Tiers]
        docker_l2[Docker L2: Chromium / Desktop Container :100]
        qemu_kvm[QEMU/KVM MicroVM: virt-8.2 Cortex-X925]
        pty_jaula[PTY Jaula: cgroup v2 ia.slice/srf-term-*]
    end

    app_svelte --> app_go
    app_go <-->|UDS Line JSON| srfd
    app_go <-->|HTTP/WS| pty_bridge
    srfd --> wal
    srfd --> gov
    srfd --> arr
    srfd --> docker_l2
    srfd --> qemu_kvm
    pty_bridge --> pty_jaula

    app_svelte --> v1
    app_svelte --> v2
    app_svelte --> v3
    app_svelte --> v4
    app_svelte --> broker
```

---

## 2. Substrate Host Environment & Newton Isolation Attestation

### 2.1 Hardware Specification and Kernel Topology
The OpenSuperficies hypervisor executes on a dedicated enterprise ARM64 compute node. Ground truth verified via host telemetry and procfs inspection:
- **Processor Architecture**: Linux aarch64, 20 physical cores (NVIDIA Grace / ARM Neoverse-V2 / Cortex-X925 topology) [MEASURED].
- **Operating System Kernel**: Linux version `6.17.0-1018-nvidia` [MEASURED via `uname -srm`].
- **Physical Memory Architecture**:
  - Total Installed Physical RAM (`MemTotal`): 122 GiB ($130,663,006,208\text{ bytes}$) [MEASURED].
  - Available Host RAM (`MemAvailable`): 66 GiB ($70,753,255,424\text{ bytes}$) [MEASURED].
  - Sovereign Reserve Floor ($M_{\text{sob}}$): 24 GiB ($25,769,803,776\text{ bytes}$) [TARGET].
- **GPU Accelerator**: NVIDIA Blackwell GB10, 96 GiB HBM3e unified VRAM [MEASURED].
- **Filesystem & Cgroup Substrate**: Root mount on NVMe storage, unified cgroup v2 mounted at `/sys/fs/cgroup`.

### 2.2 Newton-Shell Substrate & Frontera Única Enclosure
The operational execution environment runs inside the Newton-shell K-6 containment cage. Substrate witnesses verified at runtime:
- **Frontera Status**: Verified via `/home/OPERATOR/.local/lib/newton/newton-frontera estado`:
  - `instalado`: `true` [MEASURED].
  - `dentro`: `true` [MEASURED].
  - `ranura.estable`: `7ad7742694779a120383be30a8092c41e0f50ab5def02fc1df7d762a2427df5f` [MEASURED].
  - `cristal.estado`: `cerrado` [MEASURED].
- **Frontera Health Probe**: Verified via `/home/OPERATOR/.local/lib/newton/newton-frontera sonda`:
  - Probes `P-1`, `P-2`, `P-5`: `ok` [MEASURED].
  - `dopar`: `ok` [MEASURED].
  - `rojo`: `0` (zero containment faults) [MEASURED].
- **Mechanical Cage Boundaries**:
  - Every agent-spawned process executes through `/home/OPERATOR/.local/bin/shims/agy` $\rightarrow$ `bash` shim.
  - Cgroup slice parameters: `profile=obrero`, ceiling 0, memory limit 96 GiB, max PIDs 16,384 [MEASURED].
  - Witness variables inside execution context: `cat /proc/1/comm` evaluates to `newton-shell`, `$NEWTON_JAULA=1`, `$NEWTON_JAULA_PERFIL=obrero`.
  - Invariant: Nested invocations of `newton jaula` are strictly forbidden; commands execute raw within the inherited cage.

### 2.3 Comprehensive Vitest Test Suite Baseline
The frontend testing substrate (`cockpit/frontend`) was executed to establish the verified baseline:
- Total Test Suites: **9 passed across 9 test files** [MEASURED].
- Total Unit / Contract Tests: **322 passed of 322 tests** [MEASURED].
- Execution Duration: 108.27 s [MEASURED].
- Test Suite Breakdown:
  1. `tests/stack.test.ts`: 28 tests passing (Bento stack allocation, slot ordering, health mapping).
  2. `tests/shell.test.ts`: 18 tests passing (hotkeys Alt+C/T/M, Ctrl+`, URL query routing, refreshing).
  3. `tests/workspace-matrix.test.ts`: 10 tests passing (screen allocation, heir migration, radial timer).
  4. `tests/view01.test.ts`: 14 tests passing (Bento grid geometry, 9 TEA states, coordinate envelope).
  5. `tests/view02.test.ts`: 12 tests passing (hardware meters, gate status parsing, audit roots).
  6. `tests/view03.test.ts`: 8 tests passing (3-band geometry, drawer expand/collapse, telemetry beacon).
  7. `tests/cards.test.ts`: 78 tests passing (capsule card rendering, status indicators, badges).
  8. `tests/geometria.test.ts`: 96 tests passing (pixel-exact canvas bounds, aspect ratios, scaling).
  9. `tests/terminal.test.ts`: 58 tests passing (DOM renderer enforcement, canvas layer detection, scrollback clamp).

---

## 3. Backend IPC, Daemon Lifecycle & Wire Protocols (`srfd`, `manager`, `uds`)

### 3.1 Unix Domain Socket Wire Protocol
The primary management daemon `srfd` (`cmd/srfd/main.go`) operates over an atomic Unix Domain Socket. Default location:
`$XDG_RUNTIME_DIR/opensuperficies/srfd.sock` (fallback: `/tmp/opensuperficies/srfd.sock`) [MEASURED `src/surfacebook/manager/uds.go:113-125`].

The wire protocol is strict newline-delimited JSON (`\n`). Every message occupies exactly one line. Messages exceeding `maxPeticion = 4096` bytes are rejected without buffering [MEASURED `uds.go:234-235`].

#### Inbound Request Envelope (`manager.Request`):
```go
type Request struct {
    Comando string `json:"comando"`           // "estado" | "iniciar" | "detener" | "mediacion" | "listar"
    Clase   string `json:"clase,omitempty"`     // "browser" | "desktop" | "microvm"
    Slot    uint16 `json:"slot,omitempty"`      // 0..79
}
```

#### Outbound Response Envelope (`manager.Response`):
```go
type Response struct {
    OK    bool            `json:"ok"`              // true on operational success
    RC    int             `json:"rc"`              // deterministic return code (0 on success)
    Error string          `json:"error,omitempty"` // human-readable diagnostic error
    Datos json.RawMessage `json:"datos,omitempty"` // typed JSON payload
}
```

### 3.2 IPC Verb Specification & Payload Schemas

#### 1. Verb `estado`
- **Request**: `{"comando":"estado"}`. Arguments `clase` and `slot` are ignored.
- **Handler**: `SurfaceManager.Estado()` (`manager.go:405-419`).
- **Response Schema (`manager.SrfEstado`)**:
  ```go
  type SrfEstado struct {
      Estado        string `json:"estado"`         // Always "ok" once governor telemetry is verified
      Parada        string `json:"parada"`         // "LIBRE" or "PARADA" (stop-signal flag)
      Vivas         int    `json:"vivas"`          // Count of active capsules
      ReservadoMiB  uint64 `json:"reservado_mib"`  // Total memory committed to capsules
      DisponibleMiB uint64 `json:"disponible_mib"` // Physical free RAM reported by /proc
      SoberanaMiB   uint64 `json:"soberana_mib"`   // Sovereign unallocatable floor (24 GiB)
  }
  ```
- **Token Ceiling**: Guaranteed compact representation strictly $\le 120$ tokens [TARGET].

#### 2. Verb `listar`
- **Request**: `{"comando":"listar"}`.
- **Handler**: `SurfaceManager.Listar()` (`manager.go:422-433`).
- **Response Schema**: Array of `manager.SurfaceInfo` ordered ascending by `slot`.

#### 3. Verb `iniciar`
- **Request**: `{"comando":"iniciar", "clase":"browser"|"desktop"|"microvm", "slot":N}`.
- **Handler**: `SurfaceManager.IniciarCapsula(ctx, clase, slot)` (`manager.go:182-304`).
- **Response Schema (`manager.SurfaceInfo`)**:
  ```go
  type SurfaceInfo struct {
      Slot       uint16  `json:"slot"`
      Clase      string  `json:"clase"`
      Contenedor string  `json:"contenedor,omitempty"` // "srf-ng-<slot>"
      ID         string  `json:"id,omitempty"`         // OCI or QEMU runtime ID
      PuertoXpra uint16  `json:"puerto_xpra,omitempty"` // 10020 + slot
      PuertoCDP  uint16  `json:"puerto_cdp,omitempty"`  // 9220 + slot (browser only)
      LeaseEpoca uint64  `json:"lease_epoca,omitempty"` // Monotonic lease generation counter
      PID        int     `json:"pid,omitempty"`         // Host process PID
      Reserva    uint64  `json:"reserva,omitempty"`     // Memory reservation in bytes
      CPUs       float64 `json:"cpus,omitempty"`        // CPU core quota (e.g. 1.5)
      Estado     string  `json:"estado"`                // "iniciando" | "listo" | "deteniendo" | "huerfana"
  }
  ```

#### 4. Verb `detener`
- **Request**: `{"comando":"detener", "clase":"browser", "slot":N}`.
- **Handler**: `SurfaceManager.DetenerCapsula(ctx, slot, clase)` (`manager.go:310-367`).
- **Response Payload**: Empty (`Response{OK: true, RC: 0}`).

#### 5. Verb `mediacion`
- **Request**: `{"comando":"mediacion"}`.
- **Handler**: `SurfaceManager.CensoMediacion(ctx)` (`mediacion.go:244-320`).
- **Response Schema (`manager.SrfMediacionReport`)**:
  ```go
  type SrfMediacionReport struct {
      Fuente              string   `json:"fuente"`               // "srfd"
      Ajenos              int      `json:"ajenos"`               // Sum of unmanaged containers, procs, ports
      Mediadas            int      `json:"mediadas"`             // Active capsules in manager table
      Declaradas          int      `json:"declaradas"`           // Whitelisted operator surfaces
      ObservadasTotal     int      `json:"observadas_total"`     // Discovered surfaces across all legs
      ObservadasDocker    int      `json:"observadas_docker"`    // Docker engine query count
      ObservadasQEMU      int      `json:"observadas_qemu"`      // QEMU processes in /proc
      ObservadasPuertos   int      `json:"observadas_puertos"`   // Listening sockets in 10020..10099, 9220..9299
      CensoDockerOK       bool     `json:"censo_docker_ok"`      // True if Docker API succeeded
      CensoProcfsOK       bool     `json:"censo_procfs_ok"`      // True if procfs parsed cleanly
      ContenedoresAjenos  []string `json:"contenedores_ajenos"`  // Unmanaged container IDs
      ProcesosAjenos      []int    `json:"procesos_ajenos"`      // Unmanaged QEMU PIDs
      PuertosAjenos       []int    `json:"puertos_ajenos"`       // Unmanaged listening ports
      Estado              string   `json:"estado"`               // "completa" | "incompleta" | "censo_parcial"
      Errores             []string `json:"errores,omitempty"`     // Errors during probe legs
  }
  ```

### 3.3 Deterministic Exit Codes and Error Mapping

| Symbol | Numerical Code | Origin Location | Trigger Conditions & Operational Meaning |
|---|---|---|---|
| `RCOk` | `0` | POSIX / `uds.go:261` | Command completed successfully; zero errors encountered. |
| `RCFallo` | `1` | `uds.go:30` | Generic execution failure; unexpected exception or container dispatch crash. |
| `RCUso` | `2` | `uds.go:31` | Malformed request line, unknown command verb, unknown class, or invalid slot syntax. |
| `RCParada` | `3` | `parada.go:15` | Operation refused because stop signal (`PARADA.txt`) is active on the repository or plaza. |
| `RCPeerRechazado` | `9` | `uds.go:32` | Kernel identity check failed (`SO_PEERCRED`): caller UID does not match daemon UID. |
| `RCSlotOcupado` | `69` | `uds.go:33` | Slot collision: requested slot is already running, transitioning, or exclusively locked. |
| `ExitCodeLockCollision` | `69` | `flock:14` | Kernel file lock collision: another daemon holds exclusive lock on `srfd.wal.flock`. |

#### Priority Error Resolution Function (`rcDeError`, `uds.go:43-54`):
```go
func rcDeError(err error) int {
    switch {
    case errors.Is(err, ErrParadaActiva):
        return RCParada        // 3
    case errors.Is(err, ErrClaseInvalida), errors.Is(err, ErrClaseDistinta), errors.Is(err, ErrSlotAusente):
        return RCUso           // 2
    case errors.Is(err, ErrSlotOcupado):
        return RCSlotOcupado   // 69
    default:
        return RCFallo         // 1
    }
}
```

### 3.4 Security Boundaries, Kernel Identity & Atomic Socket ACLs
- **SO_PEERCRED Kernel Identity Check (`uds.go:71-94`)**:
  - The daemon extracts caller credentials directly from kernel socket structures via `unix.GetsockoptUcred(int(fd), unix.SOL_SOCKET, unix.SO_PEERCRED)`.
  - Enforces strict mono-UID identity (`PeerAdmitido(cred, d.uid)`): `cred.UID == uidPermitido`.
  - Invariant: No secondary group allowances, no sudo/root exemptions. If an unauthorized UID connects, the daemon logs the peer PID/UID and returns `RCPeerRechazado` (9).
- **Atomic 0600 Socket Creation via Umask Pincer (`uds.go:130-163`)**:
  - Pre-bind cleanup: `retirarSocketObsoleto` dials the existing socket path with a 500 ms timeout. If a live process responds, bind fails immediately (`"served by a live process: refusing to replace it"`). Stale socket files are safely unlinked.
  - Creation atomicity: modifies process umask to `0o177` under a process-wide mutex before invoking `net.Listen("unix", socketPath)`, resetting the umask immediately afterwards.
  - Verification: executes `os.Lstat(socketPath)` verifying `fi.Mode().Perm() == 0o600`. Sockets created with incorrect permissions are closed and destroyed. Never relies on post-hoc `chmod`.
- **Durable WAL Locking & Crash Invariant (`uds.go:366-386`, `wal/wal.go`)**:
  - Daemon single-instance lock is enforced via exclusive `flock` on `srfd.wal.flock`.
  - Invariant: The WAL file `srfd.wal` and lockfile `srfd.wal.flock` are **never unlinked** on shutdown. The lessor reconstructs fencing epochs from the WAL on the subsequent launch.
- **PARADA Priority Invariant (`uds.go:552-564`)**:
  - If a request fails JSON unmarshaling (`json.UnmarshalTypeError`) on mutation verbs (`iniciar`, `detener`), the daemon checks `guardia.ExigirLibre()` *before* evaluating syntax errors. If `PARADA.txt` is present, it returns `RCParada` (3) immediately, preventing argument validation side-channel leaks.

### 3.5 Hierarchical Timeout Boundaries
The hypervisor implements strict, multi-tiered timeout boundaries across all execution phases:

| Phase / Tier | Boundary Parameter | Value | Reference | Operational Purpose |
|---|---|---|---|---|
| **Cockpit Client** | `plazos["estado"]` | 10 s [CITED] | `cockpit/app.go:17` | UDS dial and state query timeout. |
| **Cockpit Client** | `plazos["listar"]` | 10 s [CITED] | `cockpit/app.go:18` | UDS dial and slot table enumeration timeout. |
| **Cockpit Client** | `plazos["iniciar"]` | 60 s [CITED] | `cockpit/app.go:19` | Capsule provisioning and container bootstrap timeout. |
| **Cockpit Client** | `plazos["detener"]` | 30 s [CITED] | `cockpit/app.go:20` | Capsule graceful teardown timeout. |
| **Daemon Inbound** | `PlazoLectura` | 5 s [CITED] | `uds.go:237` | Connected peer deadline to deliver request line. |
| **Daemon Inbound** | Write Deadline | 10 s [CITED] | `uds.go:619` | Daemon deadline to serialize and transmit response. |
| **Dispatcher Exec** | `opts.Timeout` | 120 s [CITED] | `manager.go:121` | Subprocess execution timeout for `bin/srf-capsula`. |
| **Subprocess Delay** | `cmd.WaitDelay` | 3 s [CITED] | `manager.go:156` | Grace period before killing unresponsive subprocesses. |
| **Shutdown Grace** | `cfg.Gracia` | 20 s [CITED] | `uds.go:297` | In-flight request draining allowance upon SIGTERM. |
| **Teardown Bounds**| `cfg.TimeoutCierre` | 90 s [CITED] | `uds.go:300` | Context bound for `DetenerTodas` capsule teardown. |

---

## 4. Capsule Orchestration & Multi-Tier Isolation

### 4.1 Tier L2: Docker Container Runtime (`browser`, `desktop`)
Container capsules provide user-space isolation for browser and interactive desktop workloads.
- **Image Build & Storage**:
  - Handled via `src/displaybook/browser/browser.go:Construir`. Generates an in-memory tar stream and posts to Docker Engine daemon socket `/var/run/docker.sock` creating `opensuperficies-browser-arm64:2.0.0`.
  - Base image: `debian:12-slim` (ARM64), unprivileged user `tenant` (UID 10001, GID 0).
- **Quarantine Environment**:
  - `DBUS_SESSION_BUS_ADDRESS`: set to `"disabled:"` for browser workloads, isolating Chromium from host desktop session buses. Set to `"unix:path=/run/newton-tenant/bus"` for desktop workloads with a private D-Bus daemon.
  - `DBUS_SYSTEM_BUS_ADDRESS="disabled:"`.
  - `GTK_USE_PORTAL=0`, `GDK_BACKEND=x11`, `QT_QPA_PLATFORM=xcb`, `GIO_USE_VFS=local`.
  - `NO_AT_BRIDGE`: set to `1` in browser workloads (disables accessibility bridge); set to `0` in desktop workloads to support the AT-SPI accessibility perception ladder.
  - Software Rendering Pipeline: `LIBGL_ALWAYS_SOFTWARE=1`, `GALLIUM_DRIVER=llvmpipe`, `LP_NUM_THREADS=4` [CITED].
- **Profile Contention & Single-Writer Advisory Locking (`docker/profile_entrypoint.sh`)**:
  - Persistent profile directory: `/data/profile/persistent`.
  - Lock acquisition: `exec 9>"$LOCKDIR/profile.flock"; if ! flock -n 9; then exit 69; fi`.
  - On lock collision, exits immediately with code 69 [CITED] without modifying profile state.
  - Ephemeral profile fallback: creates isolated directory `/data/profile/scratch/<UUID>`, acquires lock on fd 9, and sets exit trap: `trap 'rm -rf --one-file-system "$USER_DATA_DIR"' EXIT`.
  - Profile seeding: allows ephemeral profiles to copy cookies from persistent profiles under a 5-second shared read lock (`flock -s -w 5 8`). If persistent profile is exclusively locked, fails closed with exit code 69 [CITED].
  - Cache budget management: total budget 512 MiB [CITED]. Chromium disk cache clamped to `--disk-cache-size=$(( CACHE_BUDGET_MB * 1024 * 1024 / 4 ))` (128 MiB [CITED]). Non-identity cache eviction purges `Default/Cache`, `Default/Code Cache`, and `ShaderCache` while preserving session cookies and local storage.
- **In-Container Display & Networking**:
  - Xvfb display server: `Xvfb :100 -screen 0 1280x900x24 -nolisten tcp -nolisten unix -dpi 96 -ac +extension GLX +extension RANDR +render -noreset &` [CITED].
  - Window Manager: `openbox &` providing focus and toplevel window management.
  - In-container CDP relay (`srf-relay`): listens on `0.0.0.0:9220`, proxies to Chromium on `127.0.0.1:9222`, and enforces Bearer token authentication via `SRF_RELAY_TOKEN`.

### 4.2 Tier VM: QEMU/KVM Hardware MicroVMs (`microvm`)
Hardware microVMs execute untrusted workloads under hypervisor-level hardware virtualization.
- **Guest Operating System Artifacts (`guest/`)**:
  - Custom hardened Linux kernel: `guest/Image` (version 6.18.52, sha256 `aa0d088fd36b5205d7485b667dbe74c77f0bc8fb74c8647901f3a0efcb208c8f`, 60,626,952 bytes [MEASURED]).
  - Read-only root filesystem: `guest/guest-root.raw` (ext4, sha256 `e3d0d9d21ff918bad3f934639217ab376299bfed8099f1ebaf30c811fbc73ce3`, 3,221,225,472 bytes [MEASURED]).
  - Static init binary: `guest/srf-guest-init.bin` (sha256 `7200c88ce8c0989ad13f4037e995d0a511cb96f0a334902f22fa0fa859610d1b`, 2,517,456 bytes [MEASURED]).
- **MicroVM Orchestration (`src/displaybook/microvm/vm.go`)**:
  - Sibling Cgroup: `/sys/fs/cgroup/ia.slice/srf-ng-<slot>` with limits `memory.max = (4096 + 256) MiB` (4,352 MiB [CITED]), `memory.swap.max = 0`, `pids.max = 512` [CITED].
  - Hardware vCPU Core Pinning: 4 vCPUs allocated. Scans `/proc/<pid>/task/<tid>/comm` matching `CPU <n>/KVM` and binds each thread 1:1 to dedicated physical Cortex-X925 cores `{5-9, 15-19}` via `unix.SchedSetaffinity`.
  - Machine Flags & Device Tree:
    `-machine virt-8.2,accel=kvm,gic-version=host -cpu host,pmu=off -smp cpus=4,maxcpus=4 -nodefaults -no-user-config -no-reboot -display none -monitor none -serial none -S`.
  - Security Sandbox: `-sandbox on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny`.
  - Storage & Network Topology:
    `-drive if=none,id=root,file=guest/guest-root.raw,format=raw,readonly=on -device virtio-blk-device,drive=root`.
    `-netdev user,id=net0,ipv4=on,ipv6=off,restrict=on,hostfwd=tcp:127.0.0.1:<xpraPort>-:14500 -device virtio-net-device,netdev=net0`.
  - Virtio Control Channel:
    `-chardev socket,id=control,path=<rundir>/control.sock,server=on,wait=off -device virtio-serial-device -device virtserialport,chardev=control,name=opensuperficies.control`.
  - QMP Orchestration: starts in paused state (`-S`), connects to virtio-serial socket, and resumes guest execution via QMP command `cont`.
- **The 9-Axis MicroVM Isolation Gates (V-A through V-I)**:
  - **Gate V-A (Network Quarantine)**: Exactly 1 `-netdev user` with `restrict=on`; every `hostfwd` binds `127.0.0.1`; 0 `tap`, `bridge`, `socket`, `vhost`; 0 `guestfwd`.
  - **Gate V-B (Kernel FDs)**: Scans `/proc/<pid>/fd/*`; exactly 0 open descriptors to `/dev/net/tun` or `/dev/vhost-*`.
  - **Gate V-C (Seccomp Strictness)**: `/proc/<pid>/status` verifies `Seccomp == 2` (filter mode); `Seccomp_filters >= 2`.
  - **Gate V-D (Cgroup v2 Isolation)**: Cgroup path in `ia.slice/srf-ng-<slot>`; `memory.max == 4352 MiB`; `memory.swap.max == 0`; `pids.max` bounded.
  - **Gate V-E (Control Boundary)**: Exactly 1 `virtserialport` named `opensuperficies.control`; `control.sock` in mode `0700` rundir; QMP socket outside guest mount.
  - **Gate V-F (Forbidden Devices)**: Exactly 0 `virtfs`, `9p`, `vhost-user-fs`, `-fsdev`, `usb`, `soundhw`, `audiodev`, `vga`, `virtio-gpu`, `virtio-vga`, `qxl`.
  - **Gate V-G (Host Listeners)**: Host listeners limited to `control.sock`, `qmp.sock`, and loopback TCP `127.0.0.1:<10020+slot>`.
  - **Gate V-H (CPU Affinity & Pinning)**: Number of `CPU <n>/KVM` threads equals `vcpus`; `Cpus_allowed_list` per thread is a single CPU in `{5-9, 15-19}`.
  - **Gate V-I (QEMU Hardening Flags)**: Contains `-cpu host,pmu=off`, `-S` (paused bootstrap), and machine `virt-8.2`.

### 4.3 Tier PTY: Pseudoterminal Jaulas (`pty_jaula`)
Provides command-line shell environments isolated via cgroups v2, process subreaping, and resource fences.
- **Pseudoterminal Allocation (`src/kernelbook/pty/pty.go`)**:
  - Master descriptor: opened via `/dev/ptmx` with `O_RDWR | O_CLOEXEC | O_NOCTTY`.
  - TOCTOU Elimination: unlocks slave via `ioctl(master, TIOCSPTLCK)` and acquires slave peer file descriptor directly using Linux ioctl `ioctl(master, TIOCGPTPEER, flags)` (`pty.go:51-60`). Completely eliminates `/dev/pts/N` path lookup races across mount namespaces.
  - Slave attributes: sets `Setsid = true`, `Setctty = true`, `Ctty = 0`. Terminal dimensions adjusted dynamically via `ioctl(master, TIOCSWINSZ, &ws)`.
- **Process Subreaper & Zombie Draining (`src/kernelbook/reaper/reaper.go`)**:
  - Registers subreaper status via `unix.Prctl(unix.PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)`.
  - Non-Destructive Zombie Draining: polls child status using `unix.Syscall6(unix.SYS_WAITID, P_ALL, 0, &info, WEXITED|WNOHANG|WNOWAIT)`.
  - Direct Child Protection: checks `r.IsDirectChild(pid)`. Direct children are skipped during asynchronous reaping so that standard library `exec.Cmd.Wait()` goroutines can collect exit codes without encountering `ECHILD` race conditions.
  - Adopted Grandchildren: reaped definitively using `SYS_WAITID` with `P_PID, pid, &reapInfo, WEXITED`.
- **The 7-Rung Zero-Orphan Teardown Ladder (`src/kernelbook/escalera/escalera.go`)**:
  - **Rung L0 (Containment)**: Processes cloned directly into cgroup v2 slice (`CgroupFD`) or migrated via `cgroup.procs` prior to unblocking PTY reads.
  - **Rung L1 (Protocol Grace)**: Sends cooperative `SIGTERM` to the session process group (`-s.PGID`).
  - **Rung L2 (Sweep Pause)**: Bounded grace period of 20 ms allowing cooperative process exit and state cleanup.
  - **Rung L3 (Hard Kill)**: Writes `"1\n"` to `cgroup.kill`, executing atomic in-kernel termination of all remaining processes in the cgroup slice regardless of `setsid` escapes.
  - **Rung L4 (Quiescence Wait)**: Polls `cgroup.events` until `populated == 0` (timeout 2.0 s).
  - **Rung L5 (Drain Reap)**: Invokes `DrainZombiesSafe` to reap adopted grandchildren, while `cmd.Wait()` reaps the direct session child.
  - **Rung L6 (Resource Removal)**: Closes PTY master and slave file descriptors, deletes the cgroup directory via `rmdir`.
  - Process Census: `CensoEstado` verifies 0 orphan processes, 0 zombie tasks, and 0 populated cgroups.

### 4.4 4-Variable Memory Governor (`src/orchestratorbook/gobernador/gobernador.go`)
Before any capsule is admitted, the governor evaluates the 4-variable admission predicate:

$$\text{Admit}(J) = (\text{Holgura}(t) - B_{\text{req}} \ge M_{\text{sob}}) \land (\text{PSI}_{10} < \theta_{\text{CPU}}) \land (p99_{\text{CDP}} < L_{\text{SLA}} \lor (n_{\text{samples}} < 32 \land |V| < 4)) \land (\text{flock}_{\text{EX|NB}} == \text{OK}) \land (|V| < N_{\text{max}})$$

1. **Identity Candado**: verifies `s.CandadoOK == true`.
2. **Ceiling Bounds**: total capsules $|V| < 24$ [TARGET], active microVMs $< 2$ [TARGET].
3. **Telemetry Liveness**: reads `/proc/meminfo` (`MemAvailable`) and `/proc/pressure/cpu` (`some avg10`). Fails closed if telemetry is unreadable.
4. **Memory Slack Slack Equation**:
   - `crecimiento := max(0, g.reservado - uso)`
   - `holgura := disp - crecimiento - s.Reserva`
   - Rejects if `holgura < ReservaSoberana` ($24\text{ GiB} = 25,769,803,776\text{ bytes}$) [TARGET].
5. **CPU Pressure Ceiling**: rejects if CPU pressure PSI `some avg10 >= 20.0%` [TARGET].
6. **CDP Latency SLA**: rejects if $p99_{\text{CDP}} \ge 250\text{ ms}$ [TARGET] (or if $n < 32$ and $|V| \ge 3$).
- **Memory Reservation Formulas** (`estimador.go`):
  - Browser ($P$ pages): $m_{\text{browser}}(P) = 64 \times \lceil(733 + 183P + 256) / 64\rceil\text{ MiB}$ [CITED]. For $P=6$: 2,112 MiB [CITED].
  - Desktop: 2,048 MiB [CITED].
  - MicroVM: `guestRAMMiB + 256 MiB` (4,352 MiB [CITED] for 4,096 MiB guest).
  - Terminal: 4,096 MiB (`obrero`), 2,048 MiB (`agente`), 512 MiB (default) [CITED].

### 4.5 Arrendador Lease Fencing (`src/orchestratorbook/arrendador/arrendador.go`)
- **Capability Model**:
  - Grants a cryptographically secure 16-byte random token (`[16]byte`), omitted from JSON serialization via `json:"-"` tag.
  - Monotonic Epoch Fencing: on every lease renewal or concession, increments `nuevaEpoca := e.epoca + 1`.
  - Zombie Writer Invalidation: if a request presents an epoch strictly less than the active generation (`epoca < e.epoca`), it is rejected with `SrfErrEpocaVencida`.
  - Durable WAL Record: logs `ClaseLocal`, `TipoReserva`, key `lease:<capsula>:<destino>` with epoch, expiration timestamp, and holder identity. Fails closed if WAL write fails. Raw token bytes are never persisted to disk.
"""

print("Section part 1 defined.")
