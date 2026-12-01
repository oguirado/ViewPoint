```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T11:00:25Z",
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
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/cards/TelemetryStrip.svelte",
        "sha256": "70493d0210fdc963fac31ca98af4d13c23de6989e0c129ea326c14b6721b68b1",
        "bytes": 2297
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/cards/CapsuleBadge.svelte",
        "sha256": "d91e09460164dfcd2e03e478cc2c240f5f6cc032fce3cbde985ff60c278897d6",
        "bytes": 2307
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
      "key": "VIEW_02_TARGET_DIMENSIONS",
      "value": "1264x1024px",
      "state": "MEASURED",
      "origin": "ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md section 1.2",
      "command": "grep -n '1264 × 1024' /home/OPERATOR/Documentos/OpenSuperficies/ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md"
    },
    {
      "key": "TELEMETRY_STRIP_HEIGHT",
      "value": "28px",
      "state": "MEASURED",
      "origin": "ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md section 1.5",
      "command": "grep -n 'overlay-foot-h' /home/OPERATOR/Documentos/OpenSuperficies/ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md"
    },
    {
      "key": "MICROVM_GATE_COUNT",
      "value": "9",
      "state": "MEASURED",
      "origin": "cockpit/frontend/src/lib/types/hypervisor.ts GateStatus",
      "command": "grep -n \"'A' | 'B'\" /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/types/hypervisor.ts"
    },
    {
      "key": "PBX_EXTENSION_RANGE",
      "value": "300..699",
      "state": "MEASURED",
      "origin": "cockpit/frontend/src/lib/types/hypervisor.ts PbxBinding",
      "command": "grep -n '300..699' /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/types/hypervisor.ts"
    }
  ],
  "entities": [
    {
      "module": "TelemetryStrip.svelte",
      "symbol": "TelemetryStrip",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/cards/TelemetryStrip.svelte",
      "line": 1
    },
    {
      "module": "CapsuleBadge.svelte",
      "symbol": "CapsuleBadge",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/cards/CapsuleBadge.svelte",
      "line": 1
    },
    {
      "module": "hypervisor",
      "symbol": "SurfaceTelemetry",
      "signature": "export interface SurfaceTelemetry { cpuPercent: number; memoryBytes: number; ... }",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/types/hypervisor.ts",
      "line": 21
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/cards/TelemetryStrip.svelte",
      "line": 1,
      "what": "Telemetry readout and color derived calculation",
      "consumers": [
        "cockpit/frontend/src/App.svelte"
      ]
    }
  ],
  "open_questions": [
    "Whether the telemetry gauges view should be displayed as a dedicated standalone view or as an expanded overlay dashboard"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: VIEW-02 (TELEMETRY STRIP & HARDWARE ISOLATION GAUGES)
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_VIEW_02_STITCH.md -->

## 1. Executive Scope & Pipeline Progression
This briefing provides pre-digested technical context for Worker Window D executing **Stage 3 for VIEW-02: Telemetry Strip & Hardware Isolation Gauges** under OpenSuperficies.

## 2. Invariant Ingestion: Locked Design System
`DESIGN.md` is locked and preserved bit-for-bit without token drift:
- System: `UniversalCockpitDesignSystem` (Validated via `validar_design_system.py` rc=0).
- Palette: Option A Cyberpunk Obsidian (`canvas-void: #07090E`, `surface-base: #0E131F`, `surface-raised: #161D2E`, `border-subtle: #222D42`, `action-primary: #00E5FF`).
- Typography: Option A Clean Industrial (Inter for UI, JetBrains Mono with `'tnum' 1, 'zero' 1` for telemetry).
- Density: Option B Balanced Operational (8px/16px steps, 32px controls).
- Radii: Option B Subtly Chamfered (4px controls/panels, 8px overlays, 2px chips).

## 3. VIEW-02 Architectural & Operational Specifications
- **Station Identifier:** `VIEW-02`
- **Station Name:** `Telemetry Strip & Hardware Isolation Gauges`
- **Route / Anchor:** `/telemetry` (Dedicated telemetry station / overlay inspector)
- **Primary Hero Centerpiece:** `data_matrix`
  - High-density matrix of operational hardware meters.
  - CPU utilization gauge with core breakdown (20 cores, NVIDIA GB10).
  - RAM telemetry: Reserved memory vs Sovereign memory vs Available memory ($121\text{ GiB}$ host ceiling).
  - Network I/O throughput rates: Rx Rate Bps, Tx Rate Bps.
  - MicroVM 9-Gate Security Matrix: Gate indicators A through I with boolean pass/fail leds (`●` Green nominal, `■` Red breach).
  - PBX extension leasing status (extensions 300..699) with active role and epoch.
  - Forensic audit recording session indicator: Active session ID, mono-clock elapsed time (`sinceMonoMs`), offset.
- **Visual Priority:** `zone_1_primacy` (L1 Top Bar / Critical Monitoring).
- **Sensor Style:** `numeric_pills` (JetBrains Mono tabular figures with color-coded status badges).
- **Empty State Behavior:** `terminal_diagnostic` (Minimalist terminal diagnostic display with connectivity status).
- **Spatial Geometry:** $1264 \times 1024\text{ px}$ canvas boundary, 40px top bar, 16px macroblock alignment, CLS = 0.000.

## 4. Pipeline Execution Protocol
1. **Antigravity 2 Worker (This Window):**
   - Synthesize `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_02_PACKET.md` conforming to `schema.view_task_packet.json` (13 normative sections).
   - Compile `/home/OPERATOR/Documentos/OpenSuperficies/prompts/PROMPT_GOOGLE_STITCH_VIEW_02.xml` via `compilar_paquete_view.py`.
2. **Google Stitch Canvas:**
   - Operator pastes `PROMPT_GOOGLE_STITCH_VIEW_02.xml` into Google Stitch.
   - Operator exports HTML/CSS to `pipeline/stitch_export_view_02/view_02.html`.
3. **Claude Design Handoff:**
   - Antigravity 2 packages the context and generates the Claude Design builder prompt for VIEW-02.
   - Claude Design synthesizes the reactive Svelte 5 component.
