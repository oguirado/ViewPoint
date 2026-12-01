```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T13:04:00Z",
    "inputs": [
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md",
        "sha256": "7cd074a541b5f8d37e2c9bbf23330513b2a47a69bba085ddd9a6bfa0c5b561a3",
        "bytes": 25189
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/CUESTIONARIO_DECISIONES_VISUALES.md",
        "sha256": "e131a6a1f05c82e383c22ff2837043fd00b493e8006053963d8e8cfa8b1adace",
        "bytes": 17912
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/_estado/questionnaire_answers.json",
        "sha256": "cdffd669dea1cd6a9aeb56bb93f3406554621122fbd89bf96f5d3f9ccceebff1",
        "bytes": 1624
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte",
        "sha256": "3c9e9a77a987aed92d8b6091e70351107afc490224f043cdc6b815e93c1c37ef",
        "bytes": 5763
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/termguard.ts",
        "sha256": "c953b13c4fc64ab409160f42c9e3cca1b677891e64b0877eb180dfde4e9ef8cf",
        "bytes": 12046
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
    "tokens_o200k": 3400,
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
      "key": "TERMINAL_DRAWER_HEIGHT",
      "value": "240px",
      "state": "MEASURED",
      "origin": "ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md section 1.5",
      "command": "grep -n 'drawer-h: 240px' /home/OPERATOR/Documentos/OpenSuperficies/ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md"
    },
    {
      "key": "DRAWER_CANVAS_WIDTH",
      "value": "1264px",
      "state": "MEASURED",
      "origin": "ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md section 1.2",
      "command": "grep -n '1264 × 1024' /home/OPERATOR/Documentos/OpenSuperficies/ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md"
    },
    {
      "key": "XTERM_VERSION",
      "value": "5.5.0",
      "state": "MEASURED",
      "origin": "cockpit/frontend/package.json",
      "command": "jq -r '.devDependencies[\"@xterm/xterm\"]' /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/package.json"
    }
  ],
  "entities": [
    {
      "module": "CajonAgentes.svelte",
      "symbol": "CajonAgentes",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte",
      "line": 1
    },
    {
      "module": "termguard",
      "symbol": "lockTerminalAddons",
      "signature": "export function lockTerminalAddons(term: any): void",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/termguard.ts",
      "line": 5
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte",
      "line": 1,
      "what": "Terminal drawer collapsible toggle and agent tabs switching",
      "consumers": [
        "cockpit/frontend/src/App.svelte"
      ]
    }
  ],
  "open_questions": [
    "Whether the terminal drawer in Google Stitch should display a single expanded agent terminal or a split agent/shell console"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: VIEW-03 (COLLAPSIBLE TERMINAL DRAWER & PTY AGENT CONSOLE)
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_VIEW_03_STITCH.md -->

## 1. Executive Scope & Pipeline Progression
This briefing provides pre-digested technical context for Worker Window F executing **Stage 3 for VIEW-03: Collapsible Terminal Drawer & PTY Agent Console** under OpenSuperficies.

## 2. Invariant Ingestion: Locked Design System
`DESIGN.md` remains authoritative and locked:
- System: `UniversalCockpitDesignSystem` (Validated via `validar_design_system.py` rc=0).
- Palette: Option A Cyberpunk Obsidian (`canvas-void: #07090E`, `surface-base: #0E131F`, `surface-raised: #161D2E`, `border-subtle: #222D42`, `action-primary: #00E5FF`).
- Typography: Option A Clean Industrial (Inter for UI labels/tabs, JetBrains Mono with `'tnum' 1, 'zero' 1` for terminal text and telemetry).
- Spacing & Radii: 4px base step, 4px/8px corners, 2px badges.

## 3. VIEW-03 Architectural & Operational Specifications
- **Station Identifier:** `VIEW-03`
- **Station Name:** `Collapsible Terminal Drawer & PTY Agent Console`
- **Route / Anchor:** `/terminal-drawer` (Collapsible overlay drawer over the active canvas)
- **Primary Hero Centerpiece:** `split_workstation`
  - Multi-tab agent console: `[Claude Code ▸ srf-ng-0] [Gemini CLI] [Host PTY] [+] [_]`
  - Collapsible height: exactly 240px (`--drawer-h: 240px;`) spanning width 1264px.
  - Active PTY terminal buffer with JetBrains Mono monospace rendering.
  - Quick collapse toggle button (`_` / `^`) and keyboard shortcut (`Ctrl+\``).
  - Status indicators: WebSocket connection beacon (Green `●` Connected, Amber `▲` Reconnecting, Red `■` Disconnected).
- **Visual Priority:** `zone_3_recency` (L3 Bottom Drawer / Recency Action Layer).
- **Sensor Style:** `status_leds` with prompt latency badges (`[ 1.2 ms ]`, `[ PTY: ACTIVE ]`).
- **Empty State Behavior:** `terminal_diagnostic` (Minimalist prompt with quick command guide: `srf conectar`, `claude`, `gemini`).
- **Critical Technical Invariant (Termguard):**
  - WebKitGTK 4.1 compositing deadlock protection: `@xterm/addon-webgl` and canvas addons prohibited.
  - Non-configurable throwing `loadAddon` barrier.
  - DOM MutationObserver monitoring terminal host element to dismantle any `<canvas>` injection.

## 4. Pipeline Execution Protocol
1. **Antigravity 2 Worker (This Window):**
   - Synthesize `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_03_PACKET.md` conforming to `schema.view_task_packet.json` (13 normative sections).
   - Compile `/home/OPERATOR/Documentos/OpenSuperficies/prompts/PROMPT_GOOGLE_STITCH_VIEW_03.xml` via `compilar_paquete_view.py`.
2. **Google Stitch Canvas:**
   - Operator pastes `PROMPT_GOOGLE_STITCH_VIEW_03.xml` into Google Stitch.
   - Operator exports HTML/CSS to `pipeline/stitch_export_view_03/view_03.html`.
3. **Claude Design Handoff:**
   - Antigravity 2 packages context and emits Claude Design builder prompt for VIEW-03.
   - Claude Design synthesizes the reactive Svelte 5 component (`CajonAgentes.svelte`).
