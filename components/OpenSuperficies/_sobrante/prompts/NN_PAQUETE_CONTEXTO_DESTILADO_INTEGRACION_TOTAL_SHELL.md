```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T16:05:00Z",
    "inputs": [
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte",
        "sha256": "e7638ae45661307b9f794ea4d9b49b4125e9c2ee471a3c6387ce9cdcc0343a72",
        "bytes": 5463
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/components/CockpitMasterView.svelte",
        "sha256": "0a6d7cdaf1b1a8f284efcd192c61782810e4a044ea4d79d85eaedb6b9456e150",
        "bytes": 60731
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/components/TelemetryMasterView.svelte",
        "sha256": "603f7b09c8c2e65c6ef12b3698c30b8a2a11243066c8b1cb60921c50989b83a5",
        "bytes": 60943
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte",
        "sha256": "11c993ee1547bf6986427c3fb6a0cb61ece2ddaa560766c25112313851f44a1f",
        "bytes": 23330
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/workspace/WorkspaceMatrix.svelte",
        "sha256": "ace01708d89bab9d91f3f43d9790a22558dcc0f01a3a766175953dd0ff312caa",
        "bytes": 55917
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go",
        "sha256": "abbd7cf23db0f7d76ce811f4c2dfce60d359c3616449ccfb07e88fcc30f60c53",
        "bytes": 2198
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/srfd.ts",
        "sha256": "4e6dd36a4436c9d8d65040443c5a2ab1e538ca8928a1874c1a793dc93252c241",
        "bytes": 5442
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/types/hypervisor.ts",
        "sha256": "acf9dd67603fb9b69f7df328f14d3963743033c5715609030c7e8490e4bf8f8f",
        "bytes": 5378
      }
    ],
    "tools_used": [
      "read_file",
      "bash",
      "newton_resolver",
      "newton_ejecutar",
      "grep"
    ],
    "subagents": []
  },
  "target": "BUILDER_A",
  "class": 1,
  "budget": {
    "tokens_o200k": 5200,
    "ceiling_o200k": 12000,
    "tokenizer_ref": "tiktoken o200k_base (host measurement; Claude tokenizer counts ~1.7x more on XML [MEASURED 2026-09-08])"
  },
  "measured_constants": [
    {
      "key": "HOST_KERNEL",
      "value": "Linux aarch64 6.17.0-1018-nvidia",
      "state": "MEASURED",
      "origin": "Host kernel probe",
      "command": "uname -srm"
    },
    {
      "key": "HOST_MEM_TOTAL",
      "value": "122 GiB",
      "state": "MEASURED",
      "origin": "/proc/meminfo MemTotal",
      "command": "awk '/MemTotal/ {printf \"%.0f GiB\", $2/1024/1024}' /proc/meminfo"
    },
    {
      "key": "HOST_MEM_AVAIL",
      "value": "69 GiB",
      "state": "MEASURED",
      "origin": "/proc/meminfo MemAvailable",
      "command": "awk '/MemAvailable/ {printf \"%.0f GiB\", $2/1024/1024}' /proc/meminfo"
    },
    {
      "key": "NEWTON_FRONTERA_SLOT",
      "value": "7ad7742694779a120383be30a8092c41e0f50ab5def02fc1df7d762a2427df5f",
      "state": "MEASURED",
      "origin": "newton-frontera estado",
      "command": "/home/OPERATOR/.local/lib/newton/newton-frontera estado"
    },
    {
      "key": "CANVAS_GEOMETRY_NOMINAL",
      "value": "1264px x 1024px",
      "state": "MEASURED",
      "origin": "VIEW_04_PACKET.md section 6",
      "command": "grep -n '1264px x 1024px' /home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_04_PACKET.md"
    },
    {
      "key": "TOTAL_VITEST_SUITE_COUNT",
      "value": "304",
      "state": "MEASURED",
      "origin": "vitest run output",
      "command": "npm test -- --run"
    },
    {
      "key": "STAGE6_CLS_VIEW_01",
      "value": "0.000018",
      "state": "MEASURED",
      "origin": "Playwright PerformanceObserver live headless trace",
      "command": "grep -n 'media_stage6_view_01_cockpit.png' /home/OPERATOR/Documentos/OpenSuperficies/evidencia/INFORME_VERIFICACION_ETAPA6_VISUAL_CLS.md"
    },
    {
      "key": "STAGE6_CLS_VIEW_04",
      "value": "0.000000",
      "state": "MEASURED",
      "origin": "Playwright PerformanceObserver live headless trace",
      "command": "grep -n 'media_stage6_view_04_matrix.png' /home/OPERATOR/Documentos/OpenSuperficies/evidencia/INFORME_VERIFICACION_ETAPA6_VISUAL_CLS.md"
    }
  ],
  "entities": [
    {
      "module": "App.svelte",
      "symbol": "App",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte",
      "line": 1
    },
    {
      "module": "app.go",
      "symbol": "Enviar",
      "signature": "func (a *App) Enviar(comando, clase string, slot uint16) (*RespuestaSrfd, error)",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go",
      "line": 48
    },
    {
      "module": "srfd.ts",
      "symbol": "crearClienteSrfd",
      "signature": "export function crearClienteSrfd(transporte: TransporteSrfd | null): ClienteSrfd",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/srfd.ts",
      "line": 76
    },
    {
      "module": "CockpitMasterView.svelte",
      "symbol": "CockpitMasterView",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/components/CockpitMasterView.svelte",
      "line": 1
    },
    {
      "module": "TelemetryMasterView.svelte",
      "symbol": "TelemetryMasterView",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/components/TelemetryMasterView.svelte",
      "line": 1
    },
    {
      "module": "CajonAgentes.svelte",
      "symbol": "CajonAgentes",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte",
      "line": 1
    },
    {
      "module": "WorkspaceMatrix.svelte",
      "symbol": "WorkspaceMatrix",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/workspace/WorkspaceMatrix.svelte",
      "line": 1
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte",
      "line": 26,
      "what": "Unified Navigation Header with active view switching between Cockpit, Telemetry, and WorkspaceMatrix, preserving live WebGL2 context and permanent DOM mount",
      "consumers": [
        "cockpit/frontend/src/App.svelte"
      ]
    },
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/srfd.ts",
      "line": 71,
      "what": "cliente.listar() surface inventory pipeline wiring live capsules and microVMs to WorkspaceMatrix and CockpitMasterView",
      "consumers": [
        "cockpit/frontend/src/App.svelte",
        "cockpit/frontend/src/lib/workspace/WorkspaceMatrix.svelte",
        "cockpit/frontend/src/lib/components/CockpitMasterView.svelte"
      ]
    },
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte",
      "line": 23,
      "what": "Docking CajonAgentes terminal drawer as persistent bottom overlay with keyboard and button toggle",
      "consumers": [
        "cockpit/frontend/src/App.svelte"
      ]
    }
  ],
  "open_questions": [
    "Whether Claude Design should generate the combined master shell artifact directly via Claude Web or through terminal /design command",
    "Optimal keyboard shortcuts for instantaneous view switching without browser key collision (Alt+C Cockpit, Alt+T Telemetry, Alt+M Matrix, Ctrl+Tilde Terminal Drawer)"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: FULL MASTER SHELL & BACKEND INTEGRATION
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_INTEGRACION_TOTAL_SHELL.md -->

## 1. Architectural Mission & Integration Scope
All 4 individual views of OpenSuperficies have been synthesized, unit-tested (304/304 passing [MEASURED]), and visually certified.
The purpose of this integration phase is to transition from isolated query-string view selection (`?view=01`, `?view=02`, `?view=04`) to a **Unified Master Cockpit Shell** that is:
1. **Fully Navigable in Runtime:** Contains a master 40px navigation header bar with direct buttons/tabs to switch between **VIEW-01 [Cockpit Master]**, **VIEW-02 [Telemetry]**, and **VIEW-04 [Workspace Matrix]**, plus a status trigger for **VIEW-03 [Terminal Drawer]**.
2. **Permanent DOM-Mounted:** Inactive views are hidden with CSS `display: none` so that live WebGL2 brokers, running Xpra canvases, and PTY WebSocket streams NEVER unmount (preventing the 16.2s reconnect penalty [MEASURED]).
3. **100% Backend-Cabled:** Live telemetry from `ClienteSrfd` (`cliente.estado()`, `cliente.listar()`) feeds live capsule state into `WorkspaceMatrix` and `CockpitMasterView`, eliminating static mock fixtures during Wails production runtime.

## 2. Component Inventory & Roles in the Master Shell
1. **Master Shell Frame (`src/App.svelte`):** Root coordinator. Holds global telemetry, single WebGL2 broker canvas (`1264x1024`), and mounts the active views.
2. **Navigation Header (`GlobalCockpitBar`):** Fixed 40px height (`BARRA_H = 40`). Station tag, view switcher segmented control (`[COCKPIT] [TELEMETRY] [MATRIX]`), terminal drawer toggle (`[_] PTY DRAWER`), srfd status pill, and live UTC clock.
3. **VIEW-01 (`CockpitMasterView.svelte`):** Live multi-capsule viewport and master canvas.
4. **VIEW-02 (`TelemetryMasterView.svelte`):** Hardware isolation gauges and microVM security gating matrix.
5. **VIEW-03 (`CajonAgentes.svelte`):** Bottom-docked 240px terminal drawer overlay with 12px grab handle (`ALTURA_ASA = 12`).
6. **VIEW-04 (`WorkspaceMatrix.svelte`):** Multi-screen virtual workspace selector and slot relocation matrix.

## 3. Go Backend & Wails v2 IPC Contracts
- **Bridge File:** `cockpit/app.go`
- **Bridge Methods:**
  - `Socket() string`: Returns active UDS socket path.
  - `Enviar(comando, clase string, slot uint16) (*RespuestaSrfd, error)`: Sends command to `srfd` daemon with bounded timeout (10s for `estado` and `listar`, 60s for `iniciar`, 30s for `detener`).
- **Frontend Client:** `cockpit/frontend/src/lib/srfd.ts` (`ClienteSrfd` interface):
  - `estado(): Promise<EstadoSrfd>`: Polled every 5000ms.
  - `listar(): Promise<InfoSuperficieSrfd[]>`: Populates mounted capsule slots.
  - `iniciar(clase, slot)`: Provisions new capsule slot.
  - `detener(slot, clase)`: Terminates capsule slot.

## 4. Invariant Boundaries & Acceptance Criteria
- **CLS Invariant:** Cumulative layout shift must remain strictly $\text{CLS} = 0.000$ [TARGET] across all view switching transitions.
- **Permanent Mount Invariant (INV-PANTALLA-01):** Switching between Cockpit, Telemetry, and Workspace Matrix must NOT unmount views or surfaces. All 3 views remain in DOM with `display: none` when inactive.
- **Single WebGL2 Broker Invariant (DEC-4):** Exactly 1 shared WebGL2 context attached to master canvas.
- **Termguard Invariant (ET4-05):** Terminal drawer uses DOM renderer exclusively (0 canvas layers).
