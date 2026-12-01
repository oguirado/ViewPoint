```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T14:15:00Z",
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
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/pantallas.ts",
        "sha256": "480c7bff9ff7f5c4fa41a887de8273f3b460a093c300a696a0e09d4d0b85e825",
        "bytes": 8976
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/PilaMultislot.svelte",
        "sha256": "b75733461ce7151698c699281c35ee367cdb6ed77962c41b60f082fb94ba9df7",
        "bytes": 9529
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
    "tokens_o200k": 3500,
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
      "key": "NEWTON_FRONTERA_SLOT",
      "value": "7ad7742694779a120383be30a8092c41e0f50ab5def02fc1df7d762a2427df5f",
      "state": "MEASURED",
      "origin": "newton-frontera estado",
      "command": "/home/OPERATOR/.local/lib/newton/newton-frontera estado"
    },
    {
      "key": "PANTALLA_PRIMERA",
      "value": "p1",
      "state": "MEASURED",
      "origin": "cockpit/frontend/src/lib/stack/pantallas.ts",
      "command": "grep -n \"export const PANTALLA_PRIMERA = 'p1';\" /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/pantallas.ts"
    },
    {
      "key": "CANVAS_WIDTH",
      "value": "1264",
      "state": "MEASURED",
      "origin": "cockpit/frontend/src/lib/geometria.ts",
      "command": "grep -n \"canvasWidth: LIENZO_W as 1264,\" /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/geometria.ts"
    },
    {
      "key": "GLOBAL_HEADER_HEIGHT",
      "value": "40",
      "state": "MEASURED",
      "origin": "cockpit/frontend/src/lib/geometria.ts",
      "command": "grep -n \"export const BARRA_H = 40;\" /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/geometria.ts"
    }
  ],
  "entities": [
    {
      "module": "pantallas.ts",
      "symbol": "cerrarPantalla",
      "signature": "export function cerrarPantalla<T extends ElementoDePila>(pantallas: readonly Pantalla[], elementos: readonly T[], idCerrada: string): ResultadoCierre<T>",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/pantallas.ts",
      "line": 155
    },
    {
      "module": "pantallas.ts",
      "symbol": "asignarPantalla",
      "signature": "export function asignarPantalla<T extends ElementoDePila>(pantallas: readonly Pantalla[], elementos: readonly T[], id: string, pantalla: string): T[]",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/pantallas.ts",
      "line": 168
    },
    {
      "module": "fenwick.ts",
      "symbol": "FenwickArbol",
      "signature": "export class FenwickArbol",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/fenwick.ts",
      "line": 22
    },
    {
      "module": "PilaMultislot.svelte",
      "symbol": "PilaMultislot",
      "signature": "<script lang=\"ts\" generics=\"T extends ElementoDePila\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/PilaMultislot.svelte",
      "line": 1
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/PilaMultislot.svelte",
      "line": 1,
      "what": "Multi-screen workspace stack management and slot relocation",
      "consumers": [
        "cockpit/frontend/src/App.svelte"
      ]
    }
  ],
  "open_questions": [
    "Whether the multi-screen workspace selector should support direct drag-and-drop between virtual screen thumbnail tiles or rely exclusively on keyboard shortcuts and click-to-assign action pills"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: VIEW-04 (MULTI-SCREEN WORKSPACE SELECTOR & SLOT MATRIX)
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_VIEW_04_STITCH.md -->

## 1. Executive Scope & Pipeline Progression
This briefing provides pre-digested technical context for Worker Window executing **Stage 3 for VIEW-04: Multi-Screen Virtual Workspace Selector & Slot Relocation Matrix** under OpenSuperficies.

## 2. Invariant Ingestion: Locked Design System
`DESIGN.md` remains authoritative and locked:
- System: `UniversalCockpitDesignSystem` (Validated via `validar_design_system.py` rc=0).
- Palette: Option A Cyberpunk Obsidian (`canvas-void: #07090E`, `surface-base: #0E131F`, `surface-raised: #161D2E`, `border-subtle: #222D42`, `action-primary: #00E5FF`).
- Typography: Option A Clean Industrial (Inter for UI labels/tabs, JetBrains Mono with `'tnum' 1, 'zero' 1` for terminal text and telemetry).
- Information Density: Option B Balanced Operational (8px/16px spacing, 32px controls, 16px macroblock alignment).
- Geometry: Option B Chamfered/Subtle Radius (4px cards, 8px panels, 0px/2px inner indicators).

## 3. VIEW-04 Architectural & Domain Identity
From `_estado/questionnaire_answers.json`:
- **Identifier:** `VIEW-04`
- **Name:** `Multi-Screen Virtual Workspace Selector & Slot Relocation Matrix`
- **Route:** `/workspace-matrix`
- **Hero Component:** `card_grid` (Visual grid of virtual screen thumbnails with live capsule relocation)
- **Visual Priority:** `zone_2_workspace`
- **Sensor Style:** `status_leds`
- **Empty State:** `blueprint_wireframe` (Technical schematic showing empty virtual workspace with "PROVISION SCREEN" CTA)

## 4. Substrate & Stack Runtime Rules
- **Fenwick Prefix Tree:** Card heights and offsets are computed in $O(\log N)$ time via `FenwickArbol` (`fenwick.ts`).
- **Permanent DOM Mounting:** Switching virtual screens hides cards with CSS (`display: none`, `content-visibility: hidden`), never unmounting components to preserve active WebSockets and prevent 16.2s reconnection penalties.
- **INV-PANTALLA-01..04 Invariants:**
  1. Switching screens only hides cards; surfaces remain mounted.
  2. A card with an unknown or missing screen belongs to the primary screen `p1` (`PANTALLA_PRIMERA`).
  3. The workspace never drops below one active screen (the last screen cannot be closed).
  4. Closing a screen hands its cards to an heir screen (`herederaDe`).
