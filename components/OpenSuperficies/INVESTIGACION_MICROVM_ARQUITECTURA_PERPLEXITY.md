# INVESTIGACIÓN ARQUITECTÓNICA: AISLAMIENTO DE MICROVM Y SANDBOXING EN NVIDIA DGX SPARK FOUNDERS EDITION (ARM64)
<!-- destino: Perplexity Pro / Deep Research / Academic Synthesis -->
<!-- autor: Antigravity 2 (Chief Systems Engineer) -->
<!-- sustrato: Linux aarch64, kernel 6.17.0-1018-nvidia, NVIDIA GB10 (20 Neoverse-V2 cores, 128 GB Unified Memory) -->
<!-- runtime: Newton-Shell v3.9.1 / OpenSuperficies Next-Gen -->

---

## 1. Perfil del Sistema Anfitrión y Restricciones Duras (Host Baseline)

| Parámetro | Medición Host [MEASURED 2026-09-16] | Implicación Arquitectónica |
|---|---|---|
| **Arquitectura de CPU** | ARMv8/ARMv9 (Neoverse-V2, 0xd87 / 0xd85, 20 vCPUs) | Soporte de virtualización por hardware KVM (EL2 Stage-2 MMU). |
| **Memoria Unificada** | 124,609 MiB Total / ~80,000 MiB Disponible | Memoria unificada CPU-GPU de ultra alta velocidad (LPDDR5X/HBM3e). Cero copias deseables. |
| **Kernel del Host** | Linux 6.17.0-1018-nvidia (Ubuntu 24.04 LTS) | Kernel propietario / especializado de NVIDIA. **Prohibido recompilar o aplicar parches invasivos de kernel.** |
| **Acceso a `/dev/kvm`** | `crw-rw----+ 1 nobody nogroup` -> **`O_RDWR` ÉXITO sin root** | Virtualización KVM acelerada por hardware disponible directamente para procesos no privilegiados. |
| **Acceso a `/dev/vhost-vsock`** | `crw-rw----  1 nobody nogroup` -> **`EACCES` (Permiso denegado sin root)** | El transporte vsock a nivel de kernel requiere privilegios de root o alternativas en espacio de usuario. |
| **Entorno de Jaula** | Newton-Shell v3.9.1 (`NoNewPrivs=1`, `Seccomp=2`, `cgroup v2`) | No es posible elevar a `sudo` dentro de la jaula (`NoNewPrivs=1` bloquea suid). |
| **Contenedores Host** | Docker 29.2.1, Cgroup v2, Runtimes: `runc`, `nvidia` | Soporte OCI estándar, pero sin `runsc` (gVisor) instalado por defecto. |

---

## 2. Definición del Problema Operativo en OpenSuperficies

**OpenSuperficies** es un hipervisor visual de escritorio concebido para albergar agentes de IA autónomos interactuando con navegadores web automatizados (Chromium + CDP), aplicaciones de escritorio X11 (Openbox + Xpra), terminales CLI (PTY + xterm.js) y código ejecutable arbitrario no confiable.

### Requisitos Innegociables:
1. **Seguridad Absoluta (Aislamiento de Cargas Hostiles):**
   - Agentes de IA pueden descargar o ejecutar código arbitrario, sufrir ataques de inyección indirecta (prompt injection) o navegar por páginas web maliciosas.
   - El entorno debe impedir cualquier escape hacia el filesystem del host, sockets IPC del sistema (`/run/systemd`, `/var/run/docker.sock`) o dispositivos GPU no autorizados.
2. **Máximo Rendimiento y Latencia Ultrabaja:**
   - La interfaz visual corre en una columna de **1/6 del área de escritorio en una pantalla 4K curva de 49"** (573–860 px de ancho).
   - El renderizado de la ventana / framebuffer debe transmitirse hacia el frontend (Svelte 5 + Wails v2) con una latencia $\le 25	ext{ ms}$ (Browser) y $\le 15	ext{ ms}$ (MicroVM / Terminal).
   - Tiempo de arranque y destrucción de cápsulas $\le 500	ext{ ms}$, con cero residuos huérfanos de procesos o cgroups.
3. **Mantenibilidad sin Tocar el Sistema Operativo:**
   - Evitar módulos DKMS de terceros, alteraciones de udev que requieran root recurrente, o degradación de los drivers NVIDIA DGX.
   - Todo script o ejecutable auxiliar debe residir en el árbol del proyecto (`OpenSuperficies/scripts/` o `src/`), con convenciones de cabecera tipo B-69, validación de ABI JSON y códigos de salida deterministas idénticos a los de Newton-Shell.

---

## 3. Opciones Arquitectónicas a Contrastar para Perplexity

### Opción A: Virtualización Ligera Basada en KVM (MicroVM)
- **Candidato A.1: QEMU MicroVM Minimalista (ARM64 `virt`)**
  - Utiliza `/dev/kvm` (accesible sin root).
  - En lugar de `vhost-vsock` a nivel de kernel, implementar un puente virtio en espacio de usuario: `virtio-serial`, UDS socket forwarding (`-chardev socket`), o emulación de red SLIRP / passtrough de sockets.
  - Framebuffer: Xpra corriendo dentro de la MicroVM sirviendo HTML5 sobre un socket Unix mapeado.
- **Candidato A.2: Cloud-Hypervisor (Rust VMM)**
  - Hipervisor moderno en Rust, optimizado para nubes y microservicios.
  - Soporte nativo para aarch64 KVM, virtio-fs, virtio-vsock y virtio-iommu.
  - Muy bajo footprint de memoria (<30 MB overhead) y arranque en <100 ms.
- **Candidato A.3: Firecracker (AWS)**
  - Diseñado para AWS Lambda / Fargate.
  - Gran velocidad de arranque (~5 ms), pero soporte limitado para GUI / X11 interactivo y restricciones en ARM64 para dispositivos gráficos.

### Opción B: Sandboxing a Nivel de Kernel en Espacio de Usuario (Zero-Root / Zero-KVM Modules)
- **Candidato B.1: gVisor (`runsc`) en Modo Systrap / Ptrace**
  - Implementa un kernel Linux en espacio de usuario (escrito en Go) que intercepta todas las syscalls de la aplicación.
  - No requiere `/dev/kvm` ni módulos de kernel adicionales.
  - Ofrece aislamiento idéntico al de una VM para aplicaciones de usuario, conteniendo 100% de los exploits de kernel Linux.
  - Pregunta: ¿Cuál es el impacto de rendimiento en aplicaciones intensivas en memoria y renderizado Chromium en ARM64 Neoverse-V2?
- **Candidato B.2: User-Mode Linux (UML) o Contenedores WebAssembly (Wasm/WASI)**
  - Aislamiento puramente computacional, pero inviable para navegadores completos como Chromium.

### Opción C: Contenedorización Endurecida con Jaula Multinivel (Newton Jaula + Docker Cuarentenado)
- **La solución actual de OpenSuperficies v2:**
  - Red Docker de puente privada por instancia, loopback strictly binding (`127.0.0.1:10020+s`), 14 puertas de cuarentena (`verify-quarantine.sh`).
  - Xpra proxy desacoplado con conmutación en caliente (`--use-display`) sin reiniciar Chromium en <800 ms.
  - Pregunta: ¿Es la cuarentena de 14 puertas + namespaces suficientes frente a una MicroVM real en términos de seguridad frente a exploits de kernel (CVEs de dirty pipe, use-after-free en subsistemas de red)?

---

## 4. Prompt Estructurado para Perplexity Pro / Deep Research

Copie y pegue el siguiente bloque directamente en **Perplexity** para obtener un análisis técnico exhaustivo:

```text
Act as a Principal Systems Architect specializing in Linux Kernel Isolation, Hardware-Assisted Virtualization on ARM64, and Untrusted Multi-Agent AI Sandboxes.

CONTEXT & HARDWARE SPECS:
- Machine: NVIDIA DGX Spark Founders Edition / GB10 platform.
- Architecture: aarch64 (20 ARM Neoverse-V2 cores, 128 GB Unified LPDDR5X/HBM3e Memory).
- Host OS: Ubuntu 24.04 LTS, Linux kernel 6.17.0-1018-nvidia.
- User Constraints:
  1. Strict Zero-Root / No-OS-Modification Rule: We cannot recompile the kernel, install custom out-of-tree DKMS modules, or rely on sudo inside sandboxed unprivileged environments (NoNewPrivs=1 is active).
  2. Device Status: /dev/kvm is accessible with read-write permissions (O_RDWR) by unprivileged users via POSIX ACLs. However, /dev/vhost-vsock is owned by root (0660) and fails with EACCES.
  3. Workload: Untrusted Autonomous AI Agents running automated web browsers (Chromium with CDP), desktop GUI applications (X11/Openbox/Xpra), and arbitrary CLI code.
  4. Display & Latency: The GUI must be streamed into a cockpit window occupying 1/6th of a 4K 49" curved monitor (573-860px width) via Xpra HTML5/WebSocket with <25ms latency.
  5. Script & Control Plane: Built with pure-Go daemons (CGO_ENABLED=0) communicating over Unix Domain Sockets (SO_PEERCRED auth).

TECHNICAL INQUIRY:
1. Architectural Evaluation:
   Compare the following 4 approaches for this specific hardware and privilege model:
   a) Minimalist QEMU aarch64 virt MicroVM using /dev/kvm, bypassing /dev/vhost-vsock by using user-space Unix domain socket forwarding (chardev socket / virtio-serial) for Xpra streaming.
   b) Cloud-Hypervisor (Rust) on ARM64 Neoverse-V2 using /dev/kvm and virtio-fs / user-mode networking.
   c) gVisor (runsc) with systrap engine running containerized Chromium + Xpra without KVM modules.
   d) Hardened OCI Container (Docker/containerd) with user namespaces, strict Seccomp-BPF whitelist, private network namespace, and cgroup v2 limits (Newton jaula style).

2. Security vs. Performance Trade-off on Neoverse-V2:
   - What is the exact virtualization overhead (IPC latency, memory access latency on unified memory, context switches) of MicroVMs (QEMU / Cloud-Hypervisor) vs. gVisor vs. Cgroup/Seccomp namespaces?
   - Given that /dev/kvm is available without root, what is the cleanest, most secure MicroVM implementation that does NOT require /dev/vhost-vsock or root access?

3. GUI Streaming Architecture without Root:
   - How can an untrusted guest MicroVM stream an Xpra or Wayland/X11 display buffer to the host with sub-25ms latency without root-only vhost-vsock? Can shared memory (ivshmem / virtio-pmem) or virtio-serial over Unix sockets achieve 60fps at 853x1440 resolution?

4. Recommendations & Blueprint:
   - Provide the exact recommended architecture, minimal CLI flags/configurations, guest kernel configuration requirements, and expected boot/teardown latencies for this NVIDIA GB10 setup.
```

---

## 5. Integración con la Doctrina de Scripts de Newton-Shell

Para que los scripts de soporte de MicroVM y sandboxing en **OpenSuperficies** emulen fielmente la arquitectura de **Newton-Shell**:
1. **Convención de Cabecera B-69 en Scripts:**
   Todo script en `OpenSuperficies/scripts/` debe comenzar con metadatos JSON tipados:
   ```bash
   #!/usr/bin/env bash
   # SCRIPT_HEADER:BEGIN
   # {"id":"srf-vm-launch","version":"1.0.0","tipo":"obrero","plazo_ms":3000,"cgroup":{"mem_mb":2048,"pids":128}}
   # SCRIPT_HEADER:END
   ```
2. **Entrada/Salida Estricta en Micro-JSON:**
   - La entrada se recibe vía argumentos validados o stdin JSON.
   - La salida estándar hacia el orquestador emite un único objeto JSON estructurado:
     `{"ok": true, "cid": 3, "socket": "/tmp/srf-vm-3.sock", "latencia_ms": 14.2}`
3. **Códigos de Salida Deterministas:**
   - `rc = 0`: Éxito conforme.
   - `rc = 1`: Fallo general de ejecución.
   - `rc = 2`: Argumento inválido / ABI no conforme (`fail-closed` inmediato).
   - `rc = 6`: `RC_AMBIGUO` (transacción indeterminada, jamás reintentar, sellar `needs_human`).
   - `rc = 7`: `RC_HUMANO` (desafío o intervención requerida, jamás evadir).
   - `rc = 126`: Error de jaula / contención violada.


____________________________________________________________________________________________

Answer 1: 

The investigation supports a **QEMU/KVM AArch64 `virt` microVM** as the primary hostile-code boundary, with Xpra transported through a loopback-only user-mode network and a separate virtio-serial control channel. Cloud Hypervisor is less suitable under strict zero-root networking, gVisor is a useful secondary tier rather than VM-equivalent isolation, and hardened OCI alone is insufficient for fully untrusted agents.

## Critical corrections

Several assumptions in the supplied brief need qualification:

- QEMU’s named `microvm` machine type is x86-specific. On AArch64, the appropriate minimal platform is QEMU `virt`, stripped down with `-nodefaults`, direct kernel boot, and only the required virtio-mmio devices. The Arm `virt` board supports PCI, virtio, modern CPUs, and large memory configurations. [qemu](https://www.qemu.org/docs/master/system/arm/virt.html)
- gVisor does not provide isolation “identical to a VM,” nor can it guarantee containment of 100% of Linux kernel exploits. It implements a userspace application kernel and substantially reduces direct host-kernel exposure, but its security boundary remains different from hardware-assisted virtualization. [gvisor](https://gvisor.dev/docs/architecture_guide/intro/)
- Firecracker’s “5 ms boot” should not be used as an end-to-end expectation. Its published specification reports typical VMM startup around 12 ms, a 6–60 ms wall-clock spread, and up to 125 ms from `InstanceStart` to guest `/sbin/init` under a specially tuned minimal configuration. [github](https://github.com/firecracker-microvm/firecracker/blob/main/SPECIFICATION.md)
- “Exact virtualization overhead” cannot be derived from architecture documentation. It depends on the guest kernel, page size, image format, Xpra codec, Chromium workload, networking backend, host governor, memory pressure, and GB10’s KVM implementation. Exact figures require on-device benchmarking.
- Unified CPU/GPU memory does not automatically become zero-copy memory inside a VM. Ordinary guest RAM remains isolated KVM memory; secure GPU access would require a supported mediation or assignment path. gVisor’s documented NVIDIA GPU list does not currently identify GB10, so `nvproxy` should not be assumed compatible. [gvisor](https://gvisor.dev/docs/user_guide/gpu/)
- Absolute security is not achievable. The realistic objective is defense in depth: hardware isolation, a minimal device model, confinement of the VMM itself, restricted communications, immutable images, and deterministic cleanup.

## Architecture decision

| Candidate | Host isolation | Zero-root fit | GUI path | Performance outlook | Decision |
|---|---|---:|---|---|---|
| QEMU/KVM AArch64 `virt` | Strong VM boundary; larger VMM than Firecracker | Good with accessible `/dev/kvm` and user-mode networking | Mature virtio-net, serial, block, QMP | Near-native CPU and memory for ordinary workloads; display cost dominated by encoding | **Recommended** |
| Cloud Hypervisor | Strong VM boundary; smaller device model | Poorer fit because normal networking expects TAP and `CAP_NET_ADMIN` | Possible but requires more integration | Potentially excellent | Revisit if a privileged broker or pre-opened network FD becomes acceptable |
| gVisor systrap | Stronger than OCI, weaker/different boundary than a VM | Rootless mode exists, but networking and cgroup limitations matter | Chromium/Xpra likely workable after compatibility testing | CPU-bound work can be close to native; syscall, filesystem and networking paths cost more | Secondary tier |
| Hardened OCI | Shares the NVIDIA host kernel | Operationally easiest | Existing Xpra design remains valid | Lowest overhead | Trusted or semi-trusted workloads only |

The current 14-gate container quarantine is valuable defense in depth, but it is not equivalent to a microVM. Containers continue to share the host kernel; NIST explicitly notes that this creates a larger inter-object attack surface than a hypervisor provides. A host-kernel vulnerability reachable through permitted syscalls or virtual networking can therefore bypass namespaces, seccomp and cgroups together. [nvlpubs.nist](https://nvlpubs.nist.gov/nistpubs/specialpublications/nist.sp.800-190.pdf)

gVisor materially improves that position because application syscalls terminate in the Sentry instead of directly in the host kernel. However:

- Systrap is the current default and is normally preferable to ptrace; ptrace has substantially higher context-switch overhead and is no longer the recommended platform. [gvisor](https://gvisor.dev/docs/architecture_guide/performance/)
- On bare metal, gVisor itself recommends its KVM platform for maximum performance, although this consumes the same virtualization facility that makes a conventional microVM possible. [gvisor](https://gvisor.dev/docs/architecture_guide/platforms/)
- Filesystem operations can cross the Sentry/Gofer boundary, adding RPC, scheduling and syscall costs. Networking is also one of the more affected subsystems. [gvisor](https://gvisor.dev/docs/user_guide/production/)
- Rootless gVisor cannot use its normal Netstack for external connectivity and ignores some cgroup configuration failures. That conflicts with strict egress isolation and reliable resource accounting. [gvisor](https://gvisor.dev/docs/user_guide/rootless/)
- Installing `runsc` as a Docker runtime normally modifies Docker’s system configuration and restarts the daemon, violating the no-OS-modification requirement unless the project uses standalone rootless OCI execution. [gvisor](https://gvisor.dev/docs/user_guide/install/)

Cloud Hypervisor is technically viable on AArch64, but its standard network setup creates a TAP device and normally requires `CAP_NET_ADMIN` or an already-opened network FD. Its own quick-start documentation grants that capability to the executable, and libvirt describes the same requirement.  This makes it less clean than QEMU’s built-in user-mode networking for the stated privilege model. [cloudhypervisor](https://www.cloudhypervisor.org/docs/prologue/quick-start/)

## Recommended blueprint

Use two independently constrained channels:

1. A virtio-serial port over a Unix socket for control-plane JSON, lifecycle events and health checks.
2. A virtio-net interface backed by QEMU user networking for Xpra/WebSocket and tightly controlled web egress.

Virtio-serial exposes a simple guest character device connected to a host chardev and requires the guest `virtio_console` driver. It is appropriate for low-volume authenticated control traffic, not raw video frames. [fedoraproject](https://fedoraproject.org/wiki/Features/VirtioSerial)

For display traffic, run Xpra and Xvfb inside the guest and forward only its listening port to a loopback address on the host. QEMU user networking supports `restrict=on`, while explicit `hostfwd` and `guestfwd` rules can selectively open required paths.  Xpra can serve its HTML5 client over WebSocket and supports speed-oriented encoding controls. [wiki.qemu](https://wiki.qemu.org/Documentation/Networking)

A representative launch shape is:

```bash
exec qemu-system-aarch64 \
  -name "srf-${CID}" \
  -machine virt,accel=kvm,gic-version=host \
  -cpu host \
  -smp 4 \
  -m 4096 \
  -nodefaults \
  -no-user-config \
  -display none \
  -serial none \
  -monitor none \
  -kernel "$KERNEL_IMAGE" \
  -initrd "$INITRAMFS_IMAGE" \
  -append "console=hvc0 root=/dev/vda ro quiet panic=1 oops=panic" \
  -drive if=none,id=root,file="$ROOT_IMAGE",format=raw,readonly=on,cache=none \
  -device virtio-blk-device,drive=root \
  -device virtio-rng-device \
  -device virtio-serial-device \
  -chardev socket,id=control,path="$CONTROL_SOCKET",server=on,wait=off \
  -device virtserialport,chardev=control,name=opensuperficies.control \
  -netdev "user,id=net0,restrict=on,hostfwd=tcp:127.0.0.1:${XPRA_PORT}-:14500" \
  -device virtio-net-device,netdev=net0 \
  -qmp "unix:${QMP_SOCKET},server=on,wait=off" \
  -sandbox on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny
```

QEMU documents its seccomp-based `--sandbox` facility as a way to disable unneeded host syscalls and reduce the host-kernel attack surface.  Validate the exact options against the installed QEMU version before production because command-line properties and available Arm machine versions can differ. [qemu-project.gitlab](https://qemu-project.gitlab.io/qemu/system/security.html)

Additional rules:

- Use a version-pinned `virt-X.Y` machine type after validation rather than an indefinitely moving alias.
- Keep the root image immutable. Put writable state in guest tmpfs or an ephemeral overlay created per capsule and deleted after confirmed VMM exit.
- Do not expose host directories through virtio-fs, 9p, block-device passthrough, shared clipboard, host D-Bus, X11 sockets or Docker sockets.
- Do not expose `/dev/nvidia*`, DRM render nodes or other host devices.
- Run QEMU as a dedicated unprivileged identity where possible, with `NoNewPrivs`, a project-specific filesystem allowlist, cgroup v2 limits and the built-in QEMU seccomp sandbox.
- Create all sockets in a mode-0700 per-capsule runtime directory. A predictable `/tmp/*.sock` path invites socket substitution and cross-instance confusion.
- Use QMP on a separate private socket. Never make QMP available to guest-controlled software.
- Authenticate the control protocol at the application layer with a per-launch random capability. `SO_PEERCRED` authenticates the local process connected to a host Unix socket, but it does not prove which guest process wrote data through an emulated virtio channel.
- Treat all Xpra protocol data as hostile at the host receiver. Keep the host-side proxy and HTML5 bridge outside the main Wails process or behind a narrowly defined parser boundary.

For browser egress, `restrict=on` means unrestricted Internet access is intentionally unavailable. Prefer an explicit host-side HTTP CONNECT policy proxy reachable through one `guestfwd` rule. The proxy should enforce DNS resolution, destination filtering, private-address rejection, request logging, byte limits and connection quotas. If completely unrestricted browsing is mandatory, use an independently sandboxed `passt` or slirp process and explicitly block host, LAN, metadata-service and management ranges; `passt` is designed as an unprivileged replacement for slirp using a Unix socket to the VMM. [deepwiki](https://deepwiki.com/qemus/passt)

## Display and performance

An uncompressed 853 × 1440 BGRA surface at 60 fps represents approximately:

\[
853 \times 1440 \times 4 \times 60 \approx 295\ \text{MB/s}
\]

Do not send that framebuffer through virtio-serial. It would generate unnecessary copies, backpressure and framing complexity. Xpra normally sends damaged regions and compressed image/video updates, so actual throughput can be much lower, but scrolling, video and WebGL can approach sustained high-change workloads.

The recommended path is:

```text
Chromium
  → X11/Xvfb inside guest
  → Xpra server inside guest
  → guest TCP
  → virtio-net
  → QEMU user-network hostfwd
  → 127.0.0.1 ephemeral port
  → host proxy / Wails WebView
```

For latency tuning:

- Start with Xpra `auto` encoding, then compare RGB, JPEG/WebP and H.264 if the guest has a usable software encoder.
- Prefer high encoder speed over maximum compression on the loopback path. Xpra documents that faster encoding generally lowers latency when bandwidth is sufficient. [xpra](https://xpra.org/manual)
- Disable audio, printing, file transfer, clipboard, webcam, notifications and unused protocol features.
- Size Xvfb to the actual cockpit viewport rather than a complete 4K desktop.
- Measure input-to-photon latency, not only network round-trip time.
- Do not assume 60 fps implies less than 15 ms end-to-end latency; one 60 Hz display interval is already 16.67 ms.
- Software-rendered Chromium should be tested with both SwiftShader and GPU-disabled modes. The better option will depend on page composition and GB10 CPU load.

A sub-25 ms interactive target is plausible for local, mostly static browser content, but it is not guaranteed. Encoding plus browser scheduling plus the HTML5 client can exceed that target during video, animation or large scrolling updates. Native terminal traffic should remain comfortably below the threshold because it carries character and control data rather than framebuffers.

KVM CPU execution and ordinary guest-memory access should be close to native, but there is no defensible universal percentage for GB10. Stage-2 translation, virtio exits, page faults and user-mode networking add workload-dependent cost. Likewise, gVisor overhead cannot be represented by one percentage: CPU-bound work is its strongest case, while syscall-heavy, filesystem-heavy and network-heavy paths experience larger penalties. [gvisor](https://gvisor.dev/docs/architecture_guide/performance/)

## Boot, teardown and validation

Use a custom guest kernel with at least:

```text
CONFIG_VIRTIO=y
CONFIG_VIRTIO_MMIO=y
CONFIG_VIRTIO_BLK=y
CONFIG_VIRTIO_NET=y
CONFIG_VIRTIO_CONSOLE=y
CONFIG_HW_RANDOM_VIRTIO=y
CONFIG_DEVTMPFS=y
CONFIG_DEVTMPFS_MOUNT=y
CONFIG_TMPFS=y
CONFIG_OVERLAY_FS=y
CONFIG_EXT4_FS=y
CONFIG_UNIX=y
CONFIG_INET=y
CONFIG_SECCOMP=y
CONFIG_SECCOMP_FILTER=y
CONFIG_CGROUPS=y
CONFIG_NAMESPACES=y
```

A DRM or virtio-gpu driver is unnecessary when Chromium renders into Xvfb and Xpra performs capture. Omitting virtual graphics, USB, audio and firmware reduces startup time and device-model attack surface.

The 500 ms objective should be split into separate service-level measurements:

| Measurement | Practical assessment |
|---|---|
| VMM process to guest PID 1 | Potentially below 500 ms with direct kernel boot and a minimal initramfs |
| Guest PID 1 to control-agent ready | Potentially below 500 ms after aggressive service removal |
| Cold Chromium plus Xpra readiness | Unlikely to be reliably below 500 ms |
| Warm capsule acquisition | Can meet the target using a prebooted pool |
| Forced teardown | Can normally meet the target using pidfds and `cgroup.kill` |
| Full secure cleanup verification | May exceed 500 ms if storage synchronization or stuck host I/O occurs |

Firecracker’s published measurements demonstrate that sub-125 ms guest-init boot is possible for highly tuned microVMs, but those results should not be transferred directly to QEMU, Chromium or GB10.  For this workload, maintain two to four prebooted microVMs containing initialized Xpra/Openbox and launch Chromium only after assigning a capsule. Never reuse a capsule after it has processed hostile content; destroy it and replenish the pool. [github](https://github.com/firecracker-microvm/firecracker/blob/main/SPECIFICATION.md)

The supervisor teardown sequence should be deterministic:

1. Mark the capsule unavailable and close all externally reachable listeners.
2. Request guest shutdown over the authenticated control channel.
3. Wait for a short bounded grace interval.
4. Issue QMP `quit`.
5. Kill the VMM through its pidfd if it remains alive.
6. Invoke `cgroup.kill` on the delegated capsule cgroup.
7. Verify the cgroup is unpopulated.
8. Close inherited file descriptors and remove sockets and writable overlays.
9. Emit exactly one terminal JSON result.

Suggested interpretation of the Newton return codes:

```json
{"ok":true,"capsule_id":"c-003","state":"destroyed","latency_ms":184.7}
```

- `0`: All processes exited, the cgroup is empty, listeners are gone, and ephemeral storage was removed.
- `1`: Definite operational failure with known final state.
- `2`: Invalid request or ABI mismatch before mutation.
- `6`: Final state cannot be proven; quarantine the capsule identifier and require reconciliation.
- `7`: Policy or human authorization is required.
- `126`: Confinement setup or post-run containment verification failed.

The immediate recommendation is therefore **QEMU/KVM first, hardened by the existing Newton jail around the VMM process itself**. Retain OCI for trusted tools and optionally evaluate gVisor as an intermediate security/performance tier, but do not replace the VM boundary for arbitrary hostile browser and code execution. The host facts and operational constraints used for this decision are those measured in the supplied investigation document. [ppl-ai-file-upload.s3.amazonaws]

______________________________________________________________________________________________

Answer 2: 

The production design should pin every KVM vCPU to verified Cortex-X925 logical CPUs before guest execution, disable the virtual PMU, and reserve at least one additional X925 for QEMU’s main-loop networking plus one for the host UI. Linux/KVM normally exposes a migration-safe feature baseline, but heterogeneous PMUs, cache topology, implementation registers, and firmware quirks make unrestricted X925↔A725 migration inappropriate for a latency-critical `-cpu host` VM.

## 1. CPU and KVM audit

### What KVM exposes

Arm64 Linux constructs system-wide sanitized feature-register values so userspace does not advertise instructions unavailable on some online CPU. KVM then initializes guest ID registers from its VM-wide feature model; userspace can opt out of selected features through KVM’s register API. This normally prevents a guest from seeing an instruction merely because its vCPU happened to start on the stronger core. [docs.kernel](https://docs.kernel.org/virt/kvm/arm/vcpu-features.html)

`MIDR_EL1` is different: it identifies an implementation rather than a portable feature baseline. Linux explicitly warns that MIDR reads on heterogeneous systems are racy unless CPU affinity is fixed.  Consequently: [kernel](https://www.kernel.org/doc/html/v6.4/arm64/cpu-feature-registers.html)

- Ordinary architected instructions advertised through sanitized ID registers should not start trapping simply because a vCPU migrates from X925 to A725.
- The guest should not use MIDR as a reliable indication of its current physical core.
- Cache topology, PMU implementation, errata handling and implementation-defined behavior can still differ.
- Older QEMU/KVM combinations have failed vCPU initialization on big.LITTLE hosts when vCPU threads were not confined to one core class. [lists.nongnu](https://lists.nongnu.org/archive/html/qemu-devel/2020-10/msg08494.html)
- Heterogeneous PMUs remain a specific concern: a virtual PMU configured against one physical PMU can stop counting or become incompatible after migration to another core class. Recent kernel work explicitly addresses this limitation. [lwn](https://lwn.net/Articles/1067446/)

For this workload, use:

```text
-cpu host,pmu=off
```

Disabling the guest PMU removes the most obvious heterogeneous migration hazard and also removes an unnecessary attack surface. If the installed QEMU build rejects `pmu=off`, verify it with:

```bash
qemu-system-aarch64 -machine virt,accel=kvm -cpu host,help
```

Do not enable nested virtualization, SVE, MTE or PMU features unless the guest workload demonstrably needs them. If further validation exposes asymmetry, try:

```text
-cpu host,pmu=off,sve=off
```

This should be benchmarked because property availability depends on the installed QEMU/KVM combination.

### Discover the real CPU map

Do not assume CPUs 0–9 are X925. GB10 contains ten of each core type, but reports indicate that its physical clusters can contain both X925 and A725 cores.  Generate the sets from MIDR: [docs.nvidia](https://docs.nvidia.com/dgx/dgx-spark/hardware.html)

```bash
#!/usr/bin/env bash
set -euo pipefail

for cpu_dir in /sys/devices/system/cpu/cpu[0-9]*; do
    cpu=${cpu_dir##*cpu}
    [[ -r "$cpu_dir/online" ]] && [[ $(<"$cpu_dir/online") == 0 ]] && continue

    reg="$cpu_dir/regs/identification/midr_el1"
    [[ -r "$reg" ]] || reg="$cpu_dir/regs/identification/midr"
    [[ -r "$reg" ]] || {
        printf 'cpu=%s class=unknown reason=no_midr\n' "$cpu"
        continue
    }

    midr=$(<"$reg")
    part=$(( (midr >> 4) & 0xfff ))

    case "$part" in
        $((0xd85))) class="X925" ;;
        $((0xd87))) class="A725" ;;
        *)          class="unknown" ;;
    esac

    printf 'cpu=%s midr=%#x part=%#x class=%s\n' \
        "$cpu" "$midr" "$part" "$class"
done
```

Cross-check with:

```bash
lscpu -e=CPU,CORE,SOCKET,CLUSTER,ONLINE,MAXMHZ,MINMHZ
grep -H . /sys/devices/system/cpu/cpu*/cpu_capacity 2>/dev/null
```

Reject VM startup if:

- Fewer X925 CPUs are found than the requested vCPU count.
- Any selected CPU is offline.
- An unknown part ID appears inside the selected set.
- The selected set is outside the cage’s effective cpuset.
- `/dev/kvm` cannot be opened after setting affinity.

### Pinning model

The safest zero-root sequence is:

1. Launch QEMU paused with `-S`.
2. Apply an initial affinity containing only X925 CPUs to the whole QEMU process.
3. Wait until QEMU creates all KVM vCPU threads.
4. Pin each `CPU n/KVM` thread one-to-one to an X925.
5. Pin the QEMU main loop to a reserved X925.
6. Pin block I/O and low-priority helper threads to A725 cores if desired.
7. Send QMP `cont`.

Starting QEMU under `taskset` ensures all subsequently created threads inherit an X925-only mask:

```bash
taskset --cpu-list "$QEMU_INITIAL_X925_SET" \
    qemu-system-aarch64 ... -S &
qemu_pid=$!
```

Discover and pin vCPU threads without relying on truncated `ps` output:

```bash
mapfile -t vcpu_tids < <(
    for t in "/proc/$qemu_pid/task/"*; do
        tid=${t##*/}
        name=$(<"$t/comm")
        [[ "$name" =~ ^CPU\ [0-9]+/KVM$ ]] && printf '%s\n' "$tid"
    done | sort -n
)

IFS=, read -r -a vcpu_cpus <<<"$VM_X925_LIST"

if ((${#vcpu_tids[@]} != ${#vcpu_cpus[@]})); then
    echo "vCPU thread count mismatch" >&2
    kill "$qemu_pid"
    exit 126
fi

for i in "${!vcpu_tids[@]}"; do
    taskset -pc "${vcpu_cpus[$i]}" "${vcpu_tids[$i]}"
done

taskset -pc "$VMM_X925_CPU" "$qemu_pid"
```

Then confirm every affinity:

```bash
for tid in "${vcpu_tids[@]}"; do
    grep Cpus_allowed_list "/proc/$qemu_pid/task/$tid/status"
done
```

A cgroup v2 cpuset is preferable because it provides a durable outer boundary. Use it only if Newton’s parent cgroup delegates `cpuset`, `cpu`, `memory`, `pids` and `cgroup.kill`. A typical capsule needs:

```text
cpuset.cpus = selected X925 plus explicitly selected VMM CPUs
cpuset.mems = inherited effective memory nodes
cpu.max     = admission-control budget
memory.max  = guest RAM plus bounded VMM overhead
memory.swap.max = 0
pids.max    = bounded process count
```

An unprivileged process can constrain its own affinity, but it cannot ensure that host tasks and hardware IRQs do not run on those CPUs. Therefore `taskset` provides migration safety, not exclusive CPU isolation. Genuine housekeeping/IRQ isolation requires host-level configuration such as an isolated cpuset partition, IRQ affinity management or kernel boot parameters, which conflicts with the strict no-host-modification rule.

### Recommended allocation

For one latency-critical active capsule:

| Role | Suggested allocation |
|---|---:|
| Guest KVM vCPUs | 4–6 dedicated X925 cores |
| QEMU main loop and slirp | 1 dedicated X925 |
| Wails/WebKit HTML5 decode and compositor | 1 dedicated X925 |
| Newton-Shell and Go control plane | 2–4 A725 cores |
| Image preparation, cleanup, logging | Remaining A725 cores |
| Spare thermal/scheduler capacity | 2 X925 cores where possible |

For two active capsules, allocate four X925 vCPUs to each, share one X925 between the two lightly loaded QEMU main loops only after measuring, and reserve one X925 for Wails/WebKit. Warm but paused capsules consume memory without requiring dedicated physical cores; assign exclusive X925 cores only when activating them.

Because Xpra encoding executes inside the guest, its encoder threads are part of the guest vCPU budget. A two-vCPU guest is likely too narrow for Chromium, Xpra and an autonomous agent simultaneously.

## 2. QEMU execution spec

### Capsule preparation

Use a host-immutable base image and a disposable qcow2 overlay:

```bash
umask 077

RUNTIME_DIR="${XDG_RUNTIME_DIR}/opensuperficies/${CAPSULE_ID}"
BASE_ROOT="/opt/opensuperficies/images/guest-root.raw"
ROOT_OVERLAY="${RUNTIME_DIR}/root.qcow2"
CONTROL_SOCKET="${RUNTIME_DIR}/control.sock"
QMP_SOCKET="${RUNTIME_DIR}/qmp.sock"

install -d -m 0700 "$RUNTIME_DIR"

test -r "$BASE_ROOT"
test ! -w "$BASE_ROOT"

qemu-img create \
    -q \
    -f qcow2 \
    -F raw \
    -b "$BASE_ROOT" \
    "$ROOT_OVERLAY"
```

The base is read-only from the host’s perspective; the guest sees a writable root whose changes land only in the disposable overlay. For a strictly read-only guest root, expose the raw base as `readonly=on` and provide a second disposable disk for `/var`, `/home` and `/tmp`.

Before launch, verify that the requested TCP port and socket paths are unused. Never silently delete an existing socket unless its ownership, parent directory and associated PID have been verified.

### Production command

```bash
exec taskset --cpu-list "$QEMU_INITIAL_X925_SET" \
qemu-system-aarch64 \
    -name "opensuperficies-${CAPSULE_ID},debug-threads=on" \
    -machine virt,accel=kvm,gic-version=host,highmem=on \
    -cpu host,pmu=off \
    -smp "cpus=${VCPU_COUNT},maxcpus=${VCPU_COUNT}" \
    -m "${MEMORY_MIB}" \
    -nodefaults \
    -no-user-config \
    -no-reboot \
    -display none \
    -monitor none \
    -serial none \
    -S \
    -kernel "$KERNEL_IMAGE" \
    -initrd "$INITRAMFS_IMAGE" \
    -append "console=hvc0 rdinit=/init root=/dev/vda rw quiet loglevel=3 panic=1 oops=panic mitigations=auto" \
    -drive "if=none,id=root,file=${ROOT_OVERLAY},format=qcow2,cache=none,aio=threads,discard=unmap" \
    -device virtio-blk-device,drive=root \
    -object rng-random,id=rng0,filename=/dev/urandom \
    -device virtio-rng-device,rng=rng0 \
    -device virtio-serial-device \
    -chardev null,id=boot_console \
    -device virtconsole,chardev=boot_console \
    -chardev "socket,id=control,path=${CONTROL_SOCKET},server=on,wait=off" \
    -device virtserialport,chardev=control,name=opensuperficies.control \
    -netdev "user,id=net0,ipv4=on,ipv6=off,restrict=on,hostfwd=tcp:127.0.0.1:${XPRA_HOST_PORT}-:14500" \
    -device virtio-net-device,netdev=net0,mac="$GUEST_MAC" \
    -qmp "unix:${QMP_SOCKET},server=on,wait=off" \
    -sandbox on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny \
    -msg timestamp=on
```

QEMU’s user network backend requires no administrator privileges. With `restrict=on`, the guest cannot contact the host or external network except through explicitly configured forwarding rules.  The seccomp sandbox syntax shown blocks obsolete syscalls, privilege changes, new processes and QEMU-originated resource-control changes. [android.googlesource](https://android.googlesource.com/platform/external/qemu/+/aca144a9e9264b11c2d729096af90d695d01455d/qemu-options.hx)

Important implementation details:

- Check that the packaged QEMU was compiled with seccomp support. Fail closed if `-sandbox` is unavailable.
- Apply all thread affinity externally before issuing QMP `cont`; `resourcecontrol=deny` intentionally prevents QEMU from changing affinity itself.
- `spawn=deny` is compatible with the integrated slirp backend, but not with configurations that expect QEMU to launch external helpers.
- Use the lowest versioned `virt-X.Y` machine type that provides all required devices, then pin that version for image reproducibility.
- `gic-version=host` is suitable for the local non-migratable host-passthrough VM. If validation reveals a host-specific issue, test `gic-version=3`.
- Do not attach virtio-fs, 9p, USB, audio, clipboard, DRM, GPU, host entropy files other than `/dev/urandom`, or arbitrary host directories.
- Give the QEMU process read access only to its kernel, initramfs and base image, and write access only to its capsule directory.
- Keep QMP completely outside the guest-facing directory.
- Enforce a randomly generated per-capsule capability in the micro-JSON protocol. `SO_PEERCRED` authenticates the local QEMU-side peer, not the individual process inside the guest.

The host-forwarded Xpra connection works despite `restrict=on`, because explicit forwarding rules are exempt from the general isolation policy.  The guest does not receive Internet access from this configuration. Add controlled egress through a dedicated HTTP CONNECT proxy using an explicit `guestfwd`, or run a separately confined unprivileged network backend. Do not change to `restrict=off` for hostile agents. [man.archlinux](https://man.archlinux.org/man/qemu.1.en)

## 3. Display and thermals

At 853 × 1440, 32-bit color and 60 fps, a complete-frame stream is:

\[
853 \times 1440 \times 4 \times 60
= 294{,}796{,}800\ \text{bytes/s}
\approx 295\ \text{MB/s}
\]

That is feasible as local memory bandwidth—the GB10 specification lists 273 GB/s—but bandwidth is not the limiting factor. Copies, damage detection, compression, browser scheduling, WebSocket framing, JavaScript/WebCodecs decoding and the host compositor determine end-to-end latency. [docs.nvidia](https://docs.nvidia.com/dgx/dgx-spark/hardware.html)

### Codec strategy

| Content | Preferred encoding | Reason |
|---|---|---|
| Terminal and mostly static desktop | RGB with LZ4 | Lowest encode cost and very fast decoding |
| Normal browser pages and scrolling | WebP at high speed | Better bandwidth reduction without persistent video-state latency |
| Full-motion video or animation | H.264 with ultrafast/low-latency settings | Best sustained compression, but consumes guest CPU |
| Text-heavy lossless content | RGB/LZ4 or lossless WebP | Avoids H.264 text artifacts |
| Mixed unknown workload | Xpra auto with restricted allowed codecs | Lets damage/content heuristics switch paths |

Xpra documents RGB as its fastest encoding, generally compressed with LZ4, while WebP provides useful lossy or lossless compression and H.264 is tunable through quality and speed. Higher encoder speed is explicitly intended to reduce latency.  The HTML5 client can decode H.264 through WebCodecs when supported, but availability must be negotiated rather than assumed. [manpages.ubuntu](https://manpages.ubuntu.com/manpages/xenial/man1/xpra.1.html)

A suitable initial Xpra server profile is:

```bash
xpra start :100 \
    --bind-tcp=0.0.0.0:14500 \
    --html=on \
    --daemon=no \
    --exit-with-children=yes \
    --mdns=no \
    --pulseaudio=no \
    --audio=no \
    --printing=no \
    --file-transfer=no \
    --open-files=no \
    --open-url=no \
    --clipboard=no \
    --webcam=no \
    --notifications=no \
    --bell=no \
    --encodings=rgb,webp,h264 \
    --min-speed=90 \
    --min-quality=65 \
    --bandwidth-limit=0
```

Validate option names against the installed Xpra release. During initial benchmarking, test three fixed profiles instead of relying only on `auto`:

```text
Profile A: encoding=rgb, compressor=lz4
Profile B: encoding=webp, min-speed=95, min-quality=70
Profile C: encoding=h264, speed=100, quality=65
```

Expected behavior:

- RGB/LZ4 should win for terminal updates, cursor movement and small damaged rectangles.
- WebP should usually be the best general browser compromise.
- Software H.264 may win for large continuous changes but can consume one or more X925 cores and increase thermal pressure.
- Raw full-frame RGB should not be the normal operating mode, despite the available memory bandwidth.

A hard 25 ms guarantee cannot be made from codec selection alone. A 60 Hz panel introduces a 0–16.67 ms scanout wait before considering input capture, guest scheduling, encoding, WebSocket delivery, decode and composition. To make 25 ms an enforceable service-level objective, admission control must reject or degrade workloads when P99 latency exceeds the threshold.

Measure these timestamps separately:

```text
T0 host input event captured
T1 event written to Xpra connection
T2 guest X server receives event
T3 application commits updated pixels
T4 Xpra finishes encode
T5 host receives frame
T6 HTML5 decoder finishes
T7 browser compositor presents
```

Report median, P95, P99 and maximum. Do not use ICMP or TCP round-trip time as a substitute for input-to-photon latency.

### Thermal policy

NVIDIA specifies a 140 W GB10 SoC TDP and recommends an ambient operating range of 5–30°C. The system has 128 GB LPDDR5X with 273 GB/s specified bandwidth.  CPU encoding, Chromium and concurrent GPU inference therefore compete inside the same SoC thermal and memory envelope. [docs.nvidia](https://docs.nvidia.com/dgx/dgx-spark/hardware.html)

Implement admission control using:

- Per-core `scaling_cur_freq`.
- Available thermal-zone readings under `/sys/class/thermal`.
- CPU pressure stall information from `cpu.pressure`.
- Cgroup throttling counters in `cpu.stat`.
- Guest frame queue depth and encode time.
- Host WebView decode and presentation time.
- GPU workload level when inference runs concurrently.

Recommended degradation sequence:

1. Reduce inactive warm-pool vCPU activity.
2. Move background Go workers entirely to A725.
3. Increase Xpra encoder speed.
4. Reduce quality moderately.
5. Cap the viewport to 45 or 30 fps.
6. Reduce active guest vCPU count only as a last resort.

Pinning every workload to X925 does not prevent thermal throttling; it can make it more likely. Reserve capacity rather than maintaining sustained 100% occupancy across all ten performance cores.

## 4. Guest and warm pool

### Required kernel features

Build required boot-path drivers into the kernel rather than modules:

```text
CONFIG_ARM64=y
CONFIG_64BIT=y
CONFIG_SMP=y
CONFIG_MMU=y
CONFIG_VIRTUALIZATION=y

CONFIG_VIRTIO=y
CONFIG_VIRTIO_MMIO=y
CONFIG_VIRTIO_BLK=y
CONFIG_VIRTIO_NET=y
CONFIG_VIRTIO_CONSOLE=y
CONFIG_HW_RANDOM=y
CONFIG_HW_RANDOM_VIRTIO=y

CONFIG_BLK_DEV=y
CONFIG_BLK_DEV_INITRD=y
CONFIG_EXT4_FS=y
CONFIG_OVERLAY_FS=y
CONFIG_TMPFS=y
CONFIG_TMPFS_XATTR=y
CONFIG_DEVTMPFS=y
CONFIG_DEVTMPFS_MOUNT=y

CONFIG_NET=y
CONFIG_INET=y
CONFIG_UNIX=y
CONFIG_PACKET=y

CONFIG_BINFMT_ELF=y
CONFIG_EPOLL=y
CONFIG_INOTIFY_USER=y
CONFIG_FANOTIFY=y
CONFIG_EVENTFD=y
CONFIG_SIGNALFD=y
CONFIG_TIMERFD=y

CONFIG_CGROUPS=y
CONFIG_CGROUP_CPUACCT=y
CONFIG_CGROUP_SCHED=y
CONFIG_MEMCG=y
CONFIG_CGROUP_PIDS=y
CONFIG_NAMESPACES=y
CONFIG_USER_NS=y
CONFIG_PID_NS=y
CONFIG_NET_NS=y
CONFIG_IPC_NS=y
CONFIG_UTS_NS=y
CONFIG_SECCOMP=y
CONFIG_SECCOMP_FILTER=y
```

Chromium’s own sandbox depends on namespaces and seccomp, so retain those even though the outer boundary is a VM.

Consider disabling:

```text
CONFIG_MODULES
CONFIG_KEXEC
CONFIG_HIBERNATION
CONFIG_SUSPEND
CONFIG_KVM
CONFIG_USB_SUPPORT
CONFIG_SOUND
CONFIG_DRM
CONFIG_BT
CONFIG_WLAN
CONFIG_NFS_FS
CONFIG_9P_FS
CONFIG_DEBUG_KERNEL
CONFIG_DEBUG_INFO
```

Only disable options after confirming no guest component depends on them. In particular, Xvfb does not require a DRM device, but a future Wayland compositor might.

For boot optimization:

- Use an uncompressed `Image` and a very small initramfs.
- Build virtio drivers into the kernel.
- Use a single static PID 1 rather than systemd for capsule bootstrap.
- Avoid udev cold-plug scanning when device names are fixed.
- Do not run DHCP if the guest can use the known slirp address configuration.
- Omit firmware and initramfs modules unrelated to the virtual device model.
- Use `quiet loglevel=3`; enable `initcall_debug printk.time=1` only in profiling builds.
- Do not start Chromium during cold boot if the SLA measures capsule acquisition separately.

Kernel boot-time methodology recommends using `initcall_debug` and boot graphs to locate slow initialization, then removing unused drivers and avoiding unnecessary initramfs compression. [askubuntu](https://askubuntu.com/questions/878041/16-04-is-it-possible-to-speed-up-kernel-boot-time)

A sub-500 ms allocation target is best met by a single-use warm pool:

```text
image boot → guest agent ready → QMP stop → pool ready
pool acquire → assign CPU set → install capability → QMP cont → Xpra ready
use once → destroy permanently
```

Never return a used hostile capsule to the pool. A paused clean capsule can be assigned; a consumed capsule must be destroyed and asynchronously replaced.

## 5. Teardown contract

Zero orphaning is only provable when every host-side capsule process is born inside a dedicated cgroup and cannot move itself elsewhere. Do not delegate the host cgroup filesystem to the guest or to untrusted helpers.

Use this state machine:

```text
RUNNING
  → QUIESCING
  → GRACEFUL_STOP
  → FORCED_STOP
  → CGROUP_EMPTY
  → ARTIFACTS_REMOVED
  → DESTROYED
```

The supervisor should:

1. Atomically remove the capsule from routing and close the Xpra listener.
2. Freeze new control requests.
3. Send an authenticated shutdown request over virtio-serial.
4. Wait a short bounded period, such as 100–200 ms.
5. Send QMP `system_powerdown`, then QMP `quit` if needed.
6. Signal QEMU through its pidfd rather than a reused numeric PID.
7. Write `1` to the capsule’s `cgroup.kill` if any process survives.
8. Poll `cgroup.events` until `populated 0`.
9. Reap QEMU with `waitid(P_PIDFD, ...)`.
10. Close inherited descriptors.
11. Remove sockets, overlays and the empty cgroup.
12. Emit one final JSON record.

Linux documents that writing `1` to `cgroup.kill` sends SIGKILL to every process in that cgroup subtree, while `cgroup.events` reports `populated 0` only when the cgroup and all descendants contain no live processes.  `pidfd_send_signal` and `waitid(P_PIDFD)` avoid PID-reuse races during termination and reaping. [docs.kernel](https://docs.kernel.org/admin-guide/cgroup-v2.html)

Use the Newton return codes as follows:

| Code | Meaning |
|---:|---|
| `0` | Requested outcome succeeded; pidfd reaped, `populated 0`, listeners absent, artifacts removed |
| `1` | Operation failed, but a known clean final state was established |
| `2` | Invalid input or ABI mismatch; no external mutation occurred |
| `6` | Final state is indeterminate; do not retry automatically and mark `needs_human` |
| `7` | Policy decision or explicit human intervention is required |
| `126` | Confinement could not be installed, or a containment invariant was violated |

Examples of `126` include an unexpected writable host mount, a missing QEMU seccomp backend, a vCPU outside the approved X925 set, failure to join the required cgroup before execution, or a control socket outside the private runtime directory.

Examples of `6` include losing access to `cgroup.events`, inability to establish whether storage deletion completed, or supervisor failure after mutation but before recording the final state.

The architecture is implementable under the stated zero-root constraints. What cannot be guaranteed without a benchmark run on the actual GB10 is the 25 ms P99 display target, the exact logical CPU mapping, and the packaged QEMU/Xpra option compatibility; those three checks should be mandatory deployment gates rather than assumptions.
