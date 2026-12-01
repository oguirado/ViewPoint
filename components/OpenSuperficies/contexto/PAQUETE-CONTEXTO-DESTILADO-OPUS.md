```json
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-10T10:35:00+02:00",
    "inputs": [
      {
        "path": "/home/OPERATOR/Descargas/opennewton_tenant_display_substrate.md",
        "sha256": "2667feb82dba85fb9b6bafe45a244f9522820b2c2dae5b5c0b542750c76f41ce",
        "bytes": 14907
      },
      {
        "path": "/home/OPERATOR/Descargas/profile_entrypoint.sh",
        "sha256": "c383b46380d5a1c345540b503c22c91b1d52960fdbc20a75a4849500ee694389",
        "bytes": 6033
      },
      {
        "path": "/home/OPERATOR/Descargas/cdp_pool.ts",
        "sha256": "d494bc50d626ac68261b40ff99d05bbe37f976e729ac56888b77cdf6d19448a8",
        "bytes": 8077
      },
      {
        "path": "/home/OPERATOR/Descargas/Alcance de esta respuesta.md",
        "sha256": "2ab3187564c7e442a10cedf771f241709f006716709fd5e1652ddff3449589b4",
        "bytes": 10998
      },
      {
        "path": "/home/OPERATOR/Descargas/wf-perplexity-query.json",
        "sha256": "2eee7a03685c730d53dd1b9cf19df1d90ce93c89c1d6ac60f548037d4a4267dd",
        "bytes": 6508
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenFresnel/docs/ESTRATEGIA_OPERACION_DOCKER_XPRA_PERPLEXITY.md",
        "sha256": "f277188229a34a022f486409f1903300faa3a0e7bc4793dc890f722eeba801a6",
        "bytes": 20748
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenFresnel/corteza/guias/nucleo/GUIA-SUPERFICIE-AISLADA.md",
        "sha256": "5f6291a27e7d6cf44fafeaa7c0415a95393ecae7f7d3d1685bcfa8346f0da9ca",
        "bytes": 167052
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenFresnel/corteza/guias/web/GUIA-PERPLEXITY.md",
        "sha256": "8064df19694e9f740751ca857947ea875d9e5f569b91ddbe84318c66a4f9116e",
        "bytes": 46164
      }
    ],
    "tools_used": [
      "bash",
      "grep",
      "read_file"
    ],
    "subagents": []
  },
  "target": "BUILDER_A",
  "class": 1,
  "budget": {
    "tokens_o200k": 4783,
    "ceiling_o200k": 35000,
    "tokenizer_ref": "tiktoken o200k_base (host measurement; Claude tokenizer counts ~1.7x more on XML [MEASURED 2026-09-08])"
  },
  "measured_constants": [
    {
      "key": "HOST_ARCH",
      "value": "aarch64",
      "state": "MEASURED",
      "origin": "uname -m",
      "command": "uname -m"
    },
    {
      "key": "KERNEL_VERSION",
      "value": "6.17.0-1018-nvidia",
      "state": "MEASURED",
      "origin": "uname -r",
      "command": "uname -r"
    },
    {
      "key": "CPU_CORES",
      "value": "20",
      "state": "MEASURED",
      "origin": "nproc",
      "command": "nproc"
    },
    {
      "key": "RAM_TOTAL_GIB",
      "value": "121",
      "state": "MEASURED",
      "origin": "free -h | awk '/^Mem:/{print $2}'",
      "command": "free -h | awk '/^Mem:/{print $2}'"
    },
    {
      "key": "DOCKER_VERSION",
      "value": "29.2.1",
      "state": "MEASURED",
      "origin": "docker --version",
      "command": "docker --version"
    },
    {
      "key": "XVFB_VERSION",
      "value": "2:21.1.12-1ubuntu1.6",
      "state": "MEASURED",
      "origin": "dpkg -l xvfb | grep -E '^ii'",
      "command": "dpkg -l xvfb | grep -E '^ii'"
    },
    {
      "key": "XPRA_VERSION",
      "value": "3.1.5",
      "state": "MEASURED",
      "origin": "xpra --version | head -n 1",
      "command": "xpra --version | head -n 1"
    },
    {
      "key": "TENANT_RAM_BASELINE_MB",
      "value": "60-120",
      "state": "CITED",
      "origin": "opennewton_tenant_display_substrate.md §7",
      "command": ""
    },
    {
      "key": "TENANT_LLVMPIPE_CPU_PCT",
      "value": "513",
      "state": "CITED",
      "origin": "opennewton_tenant_display_substrate.md §4",
      "command": ""
    },
    {
      "key": "TENANT_CPUS_LIMIT",
      "value": "5",
      "state": "CITED",
      "origin": "opennewton_tenant_display_substrate.md §4",
      "command": ""
    },
    {
      "key": "PORT_XPRA_RANGE",
      "value": "10020-10099",
      "state": "CITED",
      "origin": "docker-xpra-surface.sh:147",
      "command": ""
    },
    {
      "key": "PORT_CDP_RANGE",
      "value": "9220-9299",
      "state": "CITED",
      "origin": "docker-xpra-surface.sh:149",
      "command": ""
    }
  ],
  "entities": [
    {
      "module": "entrypoint",
      "symbol": "purge_locks",
      "signature": "purge_locks() -> purges SingletonLock, SingletonSocket, SingletonCookie, *.lock, overrides exit_type to Normal",
      "file_path": "/home/OPERATOR/Descargas/profile_entrypoint.sh",
      "line": 54
    },
    {
      "module": "entrypoint",
      "symbol": "evict_cache",
      "signature": "evict_cache() -> evicts Default/Cache, Code Cache, GPUCache, GrShaderCache, Dawn caches if > CACHE_BUDGET_MB",
      "file_path": "/home/OPERATOR/Descargas/profile_entrypoint.sh",
      "line": 84
    },
    {
      "module": "cdp_pool",
      "symbol": "CdpPool",
      "signature": "export class CdpPool { constructor(private endpoints: Endpoint[]); start(): Promise<void>; run<T>(fn: (page: Page, ctx: BrowserContext) => Promise<T>): Promise<T>; stop(): Promise<void>; }",
      "file_path": "/home/OPERATOR/Descargas/cdp_pool.ts",
      "line": 54
    },
    {
      "module": "cdp_pool",
      "symbol": "assertAttachmentChip",
      "signature": "export async function assertAttachmentChip(page: Page, expectedName: string): Promise<void>",
      "file_path": "/home/OPERATOR/Descargas/cdp_pool.ts",
      "line": 150
    },
    {
      "module": "runbook",
      "symbol": "verify-quarantine.sh",
      "signature": "verify-quarantine.sh <container-name> <slot> -> runs 13-gate audit against Display :1 leaks",
      "file_path": "/home/OPERATOR/Descargas/opennewton_tenant_display_substrate.md",
      "line": 275
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Descargas/profile_entrypoint.sh",
      "line": 45,
      "what": "Advisory flock -n 9 on .orchestrator/profile.flock held by container PID 1",
      "consumers": ["Container PID 1", "Docker Supervisor", "Host CLI runners"]
    },
    {
      "file_path": "/home/OPERATOR/Descargas/opennewton_tenant_display_substrate.md",
      "line": 14,
      "what": "Blackout of D-Bus via DBUS_SESSION_BUS_ADDRESS='disabled:' and GTK_USE_PORTAL=0",
      "consumers": ["GTK3/GTK4 libraries", "Chromium browser engine"]
    },
    {
      "file_path": "/home/OPERATOR/Descargas/opennewton_tenant_display_substrate.md",
      "line": 88,
      "what": "Xpra 3.1.5 HTML5 server command with --encodings=rgb,jpeg,scroll --compress=1",
      "consumers": ["Xpra HTML5 WebSocket client", "Web browsers on localhost:1000N"]
    },
    {
      "file_path": "/home/OPERATOR/Descargas/cdp_pool.ts",
      "line": 133,
      "what": "Deterministic file upload via setInputFiles on hidden input[type=file]",
      "consumers": ["Playwright CLI script", "Automated Perplexity research pipeline"]
    },
    {
      "file_path": "/home/OPERATOR/Descargas/wf-perplexity-query.json",
      "line": 115,
      "what": "Gate G-ATTACH asserting DOM chip count matches attachment count",
      "consumers": ["Perplexity automation scripts", "Terminal CLI harvest tools"]
    }
  ],
  "open_questions": [
    "Should the standalone terminal automation tool be implemented as a unified Bash script (docker-xpra-surface.sh + subcommands) or as a lightweight Python/TypeScript CLI harness?",
    "How should persistent Perplexity Pro login sessions be initialized across multiple terminal operators without risking cookie invalidation?",
    "What is the exact automated recovery routine when Cloudflare Turnstile displays an interactive interstitial requiring human intervention?",
    "Should the harvest extraction output be persisted directly to /home/OPERATOR/Documentos/OpenFresnel/staging/ or to a configurable per-invocation directory?",
    "What admission control policy should be enforced when multiple host terminal sessions launch concurrent Perplexity containers on the 20-core GB10 CPU?"
  ],
  "injection_flags": [],
  "not_verified": [
    "Real-time latency of official Perplexity Pro API vs CDP browser scraping on Linux ARM64",
    "Hardware acceleration support for WebCodecs H.264 decoding inside WebKitGTK 2.42 iframe on ARM64"
  ]
}
```

# PRE-DIGESTED BRIEFING: STANDALONE DOCKER + XPRA AUTOMATION SUBSTRATE FOR PERPLEXITY

**Target:** CLAUDE OPUS (Meta-Architect & Synthesis Specialist)  
**Origin:** WORKER (Gemini 3.8 Flash High) / Antigravity 2  
**Date:** 2026-09-10  
**Scope:** Standalone operational Docker + Xpra Substrate (Topology B) for deterministic Perplexity AI automation operable from ANY host terminal without dependencies on OpenNewton GUI or core refactoring.

---

## 1. SUBSTRATE

- **Host Hardware:** Linux aarch64 (ARMv9 Neoverse), kernel 6.17.0-1018-nvidia, NVIDIA GB10 (20 cores, 121 GiB RAM total, 78 GiB available) [MEASURED].
- **Container Runtime:** Docker 29.2.1 daemon (/usr/bin/docker), unified cgroups v2 [MEASURED].
- **Display Tooling:** Xvfb 21.1.12 (`2:21.1.12-1ubuntu1.6`), Xpra 3.1.5, Openbox 3.6.1 [MEASURED].
- **Protected Operator Environment:** Display :1 (Sovereign human desktop, strictly hands-off) [CITED].
- **Decoupling Invariant:** The Docker + Xpra substrate is completely standalone and decoupled from the OpenNewton GUI/Wails chassis. It can be invoked directly from bash, zsh, SSH, or Newton-Shell scripts on any host terminal [CITED].

---

## 2. MEASURED STATE

### 2.1. Containerized Display & Streaming (Topology B)
1. **Encapsulation Architecture:**
   - Container runs internal `Xvfb :100` (geometry `1280x900x24`), `openbox` window manager, and `xpra start-desktop :100` [CITED].
   - Network Boundary: Loops back to host:
     * `-p 127.0.0.1:${XPRA_PORT}:10000` (HTML5 WebSocket inspection).
     * `-p 127.0.0.1:${CDP_PORT}:9222` (Headless CDP automation via Playwright/Python).
   - Upstream Xpra Parameters:
     * Encodings: `--encodings=rgb,jpeg,scroll` with `--compress=1` (LZ4 compression). H.264 is disabled upstream in `xpra-html5` [CITED].
     * Subsystem removal: `--speaker=no --microphone=no --pulseaudio=no --printing=no --file-transfer=no --notifications=no --bell=no --mdns=no` [CITED].
   - Hot Intervention Switch: The operator inspects the live session via standard browser at `http://127.0.0.1:${XPRA_PORT}/?floating_menu=yes&clipboard=no`. To manually solve a challenge (e.g. Turnstile), the operator interacts directly in the browser; to prevent accidental clicks during bot typing, input is suppressed [CITED].

2. **Software Rasterization on ARMv9:**
   - Chromium executes with `--use-gl=angle --use-angle=gl` bound to Mesa `llvmpipe`, measuring ~49% lower CPU overhead than SwANGLE [CITED].
   - Flags `--disable-gpu` and `--disable-dev-shm-usage` are omitted: `--disable-gpu` triggers anti-bot fails on `gl.getParameter(gl.RENDERER)`, and `--disable-dev-shm-usage` is avoided by assigning `--shm-size=2gb` [CITED].

3. **Anti-Portal Quarantine Protocol:**
   - Environment blackout inside container:
     ```bash
     export DBUS_SESSION_BUS_ADDRESS="disabled:"
     export DBUS_SYSTEM_BUS_ADDRESS="disabled:"
     export GTK_USE_PORTAL=0
     export GDK_BACKEND=x11
     export QT_QPA_PLATFORM=xcb
     export NO_AT_BRIDGE=1
     ```
   - Setting `"disabled:"` prevents GTK from auto-spawning a replacement session bus that reaches the host [CITED].
   - Forbidden flags: Never pass `-v /run/user/1000:/run/user/1000`, `-v /run/dbus:/run/dbus`, or `-e DISPLAY=:1` [CITED].
   - Audit Gate: Host-side script `verify-quarantine.sh` validates 13 distinct invariants, guaranteeing 0 window, focus, or D-Bus leaks to Display :1 [CITED].

---

### 2.2. Multi-Instance Automation & Storage Hygiene
1. **Single-Writer Profile Guarantee:**
   - Container PID 1 acquires an advisory lock: `exec 9>"$LOCKDIR/profile.flock"; flock -n 9` [CITED].
   - If held by another active container, the startup script aborts immediately with code 69, eliminating Chromium `SingletonLock` races and silent navigation delegation [CITED].
2. **Residual Lock Cleanup (`purge_locks`):**
   - Automatically removes stale `SingletonLock` symlinks, `SingletonSocket`, `SingletonCookie`, and LevelDB `*.lock` files left after SIGKILL or OOM [CITED].
   - Rewrites `Preferences` and `Local State` setting `exit_type: Normal` to suppress "Restore pages?" dialogs [CITED].
3. **Selective Cache Eviction (`evict_cache`):**
   - Evicts `Default/Cache`, `Default/Code Cache`, `GPUCache`, `GrShaderCache`, Dawn caches when exceeding quota (`CACHE_BUDGET_MB=512`), while preserving `Cookies`, `Local Storage`, `IndexedDB`, and `Login Data` [CITED].
4. **Deterministic Attachments & Gate G-ATTACH:**
   - Large context documents are NEVER pasted into text areas (which degrades to `paste.txt` or crashes input fields); they MUST be attached as physical files [CITED].
   - File attachment uses `setInputFiles` directly on `<input type="file">` (even if hidden or styled with `display: none`) [CITED].
   - Gate G-ATTACH verifies: attachment chip appears with exact filename, no error badges, name does not contain `paste.txt`, and text editor has not absorbed payload [CITED].

---

### 2.3. Resource Density & Terminal Invocation
1. **Density on GB10 (20 ARM Cores / 121 GiB RAM):**
   - Memory per idle container: 60–120 MB RAM [CITED].
   - CPU per actively rendering tenant: ~5.1 cores (513% CPU) [CITED].
   - Operating recommendation: 12–16 resident slots, admission-controlled to at most 4 actively rendering slots with `--cpus=5` [CITED].
2. **Universal Terminal CLI:**
   - Operable from any bash prompt:
     `docker-xpra-surface.sh iniciar perplexity_pro https://www.perplexity.ai 1280 900`
     `docker-xpra-surface.sh adjuntar perplexity_pro /path/to/context.md`
     `docker-xpra-surface.sh consultar perplexity_pro "Prompt prompt" /path/to/output.md`
     `docker-xpra-surface.sh detener perplexity_pro`

---

## 3. WIRING POINTS

1. `profile_entrypoint.sh:45` -> Container PID 1 advisory flock gate on `.orchestrator/profile.flock`.
2. `opennewton_tenant_display_substrate.md:14` -> D-Bus environment quarantine (`DBUS_SESSION_BUS_ADDRESS="disabled:"`).
3. `opennewton_tenant_display_substrate.md:88` -> Xpra 3.1.5 start-desktop invocation with LZ4 compression.
4. `cdp_pool.ts:133` -> Deterministic file upload via `setInputFiles` on hidden input.
5. `wf-perplexity-query.json:115` -> Gate G-ATTACH asserting DOM chip count matches attachment count.

---

## 4. ENTITIES

- `purge_locks` (`profile_entrypoint.sh:54`): Eradicates stale Singleton locks and crash recovery flags.
- `evict_cache` (`profile_entrypoint.sh:84`): Enforces selective disk cache eviction under quota.
- `CdpPool` (`cdp_pool.ts:54`): Manages multi-instance browser leases and auto-reconnection.
- `assertAttachmentChip` (`cdp_pool.ts:150`): Validates file attachment chips in Perplexity/Gemini.
- `verify-quarantine.sh` (`opennewton_tenant_display_substrate.md:275`): 13-gate audit against Display :1 leaks.

---

## 5. DISCREPANCIES VS PREVIOUS BRIEFING

1. **Scope Realignment:** All OpenNewton core re-architecture (PTY kernel, Go AST parser, SPSC memfd rings, Wails hypervisor binding) is completely removed from the current build mandate. Scope is strictly restricted to the standalone Docker + Xpra + Perplexity automation substrate.
2. **Execution Surface:** The substrate must function as a self-contained, standalone suite runnable from any bash/zsh terminal on the host, with no dependency on OpenNewton GUI running.
3. **Future Extensibility:** The deliverables produced by Fable 5.1 will be packaged such that OpenNewton can cleanly absorb them later via `BackendDockerStandalone` without refactoring.

---

## 6. OPEN QUESTIONS (FOR CLAUDE OPUS RESOLUTION)

1. Should the standalone terminal automation tool be implemented as a unified Bash script (`docker-xpra-surface.sh`) with modular subcommands or accompanied by a lightweight Node/TypeScript or Python CLI?
2. How should persistent Perplexity Pro login sessions be initialized across multiple terminal operators without risking cookie invalidation?
3. What is the exact automated recovery routine when Cloudflare Turnstile displays an interactive interstitial requiring human intervention?
4. Should the harvest extraction output be persisted directly to `/home/OPERATOR/Documentos/OpenFresnel/staging/` or to a configurable per-invocation directory?
5. What admission control policy should be enforced when multiple host terminal sessions launch concurrent Perplexity containers on the 20-core GB10 CPU?

---

## 7. NOT VERIFIED

- "Real-time latency of official Perplexity Pro API vs CDP browser scraping on Linux ARM64"
- "Hardware acceleration support for WebCodecs H.264 decoding inside WebKitGTK 2.42 iframe on ARM64"
