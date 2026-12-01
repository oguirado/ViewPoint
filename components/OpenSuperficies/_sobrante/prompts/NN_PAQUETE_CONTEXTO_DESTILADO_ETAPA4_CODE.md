```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T06:14:00Z",
    "inputs": [
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md",
        "sha256": "7cd074a541b5f8d37e2c9bbf23330513b2a47a69bba085ddd9a6bfa0c5b561a3",
        "bytes": 25189
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_01_PACKET.md",
        "sha256": "b2ade9fc34b40be20c27dad160afdfdc83b0adb0600368a5407c38b4c653f42a",
        "bytes": 14522
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_01/view_01.html",
        "sha256": "f405f564bcc0e539c74750a042cdaa75f623ea7e9799a65ddb12368520f36240",
        "bytes": 36463
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go",
        "sha256": "abbd7cf23db0f7d76ce811f4c2dfce60d359c3616449ccfb07e88fcc30f60c53",
        "bytes": 2198
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte",
        "sha256": "82c35993f994a262e7f9d016864dd083fc4f6b5de2aa8568b829859dc8eb83d7",
        "bytes": 4241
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
    "tokens_o200k": 3800,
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
      "value": "121 GiB",
      "state": "MEASURED",
      "origin": "/proc/meminfo MemTotal",
      "command": "awk '/MemTotal/ {printf \"%.0f GiB\", $2/1024/1024}' /proc/meminfo"
    },
    {
      "key": "NEWTON_FRONTERA_SLOT",
      "value": "7ad7742694779a120383be30a8092c41e0f50ab5def02fc1df7d762a2427df5f",
      "state": "MEASURED",
      "origin": "newton-frontera estado",
      "command": "/home/OPERATOR/.local/lib/newton/newton-frontera estado"
    },
    {
      "key": "CANVAS_ACTIVE_DIMENSIONS",
      "value": "1264x1024px",
      "state": "MEASURED",
      "origin": "VIEW_01_PACKET.md section 6",
      "command": "grep -n '1264 px' /home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_01_PACKET.md"
    },
    {
      "key": "GLOBAL_BAR_HEIGHT",
      "value": "40px",
      "state": "MEASURED",
      "origin": "VIEW_01_PACKET.md section 6",
      "command": "grep -n '40 px' /home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_01_PACKET.md"
    },
    {
      "key": "TERMINAL_DRAWER_HEIGHT",
      "value": "240px",
      "state": "MEASURED",
      "origin": "VIEW_01_PACKET.md section 6",
      "command": "grep -n '240 px' /home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_01_PACKET.md"
    },
    {
      "key": "SVELTE_VERSION",
      "value": "5.56.2",
      "state": "MEASURED",
      "origin": "cockpit/frontend/package.json",
      "command": "jq -r '.devDependencies.svelte' /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/package.json"
    }
  ],
  "entities": [
    {
      "module": "main",
      "symbol": "App",
      "signature": "type App struct { ctx context.Context }",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go",
      "line": 25
    },
    {
      "module": "App.svelte",
      "symbol": "App",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte",
      "line": 1
    },
    {
      "module": "MasterCanvas.svelte",
      "symbol": "MasterCanvas",
      "signature": "export class MasterWebGL2Broker",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/components/MasterCanvas.svelte",
      "line": 1
    },
    {
      "module": "Termguard",
      "symbol": "lockTerminalAddons",
      "signature": "export function lockTerminalAddons(term: any): void",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/termguard.ts",
      "line": 5
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte",
      "line": 23,
      "what": "crearClienteSrfd(transporteWails())",
      "consumers": [
        "cockpit/frontend/src/lib/srfd.ts",
        "cockpit/app.go"
      ]
    },
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/cards/TelemetryStrip.svelte",
      "line": 1,
      "what": "Telemetry strip presentation and status color binding",
      "consumers": [
        "cockpit/frontend/src/App.svelte"
      ]
    }
  ],
  "open_questions": [
    "Whether to synthesize the complete Svelte 5 component suite inline or modularize across src/lib/views/CockpitMasterView.svelte"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: ETAPA 4 AUDIT, SVELTE 5 REACTIVE SYNTHESIS & BACKEND WIRING
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_ETAPA4_CODE.md -->

## 1. Executive Summary & Operating Scope
This briefing provides pre-digested technical context for Worker Window C executing **Stage 4 (Stitch Quality Audit, Backend Contract Wiring & Svelte 5 Reactive Code Synthesis)** for OpenSuperficies.

## 2. Ingested & Verified Baseline Artifacts
1. **Authoritative Design System:** `/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md` (Validated via `validar_design_system.py` rc=0, 26 colors, 7 typography roles, 10 spacing scales, 5 rounded scales, 10 component recipes, 8 canonical H2 sections).
2. **View Task Packet:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_01_PACKET.md` (Conforms to `schema.view_task_packet.json`, 13 normative sections, exact $1264 \times 1024\text{ px}$ canvas, 40px top bar, 240px terminal drawer).
3. **Stitch Visual Prototype Export:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_01/view_01.html` (Exported markup, pure flat invariant, tabular numerals, discrete mark tokens).

## 3. 100-Point Audit Checklist & The 8 Absolute Blockers
The Worker must verify all 8 Absolute Blockers (BLK-01 to BLK-08) prior to certifying code:
- **BLK-01 (Geometry Invariant):** Zero macroblock misalignment ($W, H \equiv 0 \pmod{16}$). Active canvas strictly $1264 \times 1024\text{ px}$.
- **BLK-02 (Contrast Invariant):** Zero contrast failures under IEC 61966-2-1 ($\ge 4.5:1$ text, $\ge 7.0:1$ telemetry, $\ge 3.0:1$ UI borders).
- **BLK-03 (Focus Invariant):** Zero focus suppression (`outline: none` without replacement prohibited).
- **BLK-04 (Layout Shift Invariant):** Strict $\text{CLS} = 0.000$ across all dynamic states.
- **BLK-05 (Telemetry Truncation):** Numeric values must never truncate (`text-overflow: ellipsis` prohibited on metrics).
- **BLK-06 (State Deadlock):** Deterministic 9-state machine transitions with recovery paths.
- **BLK-07 (Platform Hazard):** Strictly **one** WebGL2 context instantiated.
- **BLK-08 (Concurrency Inversion):** CONWIP $m \le 5$, asynchronous state barrier enforcement.

## 4. Reactive Code Synthesis Mandate (Svelte 5 & Wails v2)
Worker Window C will synthesize:
1. Production Svelte 5 reactive component implementing VIEW-01 (`cockpit/frontend/src/lib/components/CockpitMasterView.svelte` or updating `App.svelte` and child components).
2. Strict usage of Svelte 5 runes: `$state`, `$derived`, `$props`, `$effect` (prohibit legacy `svelte/store` and `let:` directives).
3. Direct integration with Wails v2 Go backend (`cockpit/app.go`) via `/run/srfd/srfd.sock` client (`srfd.ts`).
4. Single WebGL2 context broker binding for remote capsule scissoring (`MasterCanvas.svelte`).
5. Termguard defense for xterm PTY terminals in the 240px drawer (`CajonAgentes.svelte`).
6. Execution of Playwright and Vitest test suites (`npm run test` in `cockpit/frontend`).
