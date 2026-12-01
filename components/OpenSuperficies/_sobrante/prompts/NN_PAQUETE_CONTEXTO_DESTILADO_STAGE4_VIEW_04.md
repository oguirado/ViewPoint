```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T14:55:00Z",
    "inputs": [
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md",
        "sha256": "7cd074a541b5f8d37e2c9bbf23330513b2a47a69bba085ddd9a6bfa0c5b561a3",
        "bytes": 25189
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_04_PACKET.md",
        "sha256": "e51b9b5f5a1c24e3406705a8b0bdaf880a0fa553a35f5c51a7a72bbc02e61131",
        "bytes": 27153
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_04/view4.md",
        "sha256": "d96c16103f8b9c683f4939cf6976f00195bcccef045c5c82a1721ef4c6ac4fbc",
        "bytes": 40481
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/evidencia/media_1790080876067_view_04_stitch.png",
        "sha256": "6d616d2c037a860d6fe1f7f84a7f9a61e37b717bafab13c3b77da456ba477fa8",
        "bytes": 131287
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/prompts/PROMPT_METAORQUESTADOR_AVANCE_VIEW_04_ETAPA4.xml",
        "sha256": "8a6243f1e885748130848faa79b20c3fa5876eb6da48879fe390a9506bbb4d3b",
        "bytes": 11611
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
    "tokens_o200k": 4250,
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
      "key": "CANVAS_ACTIVE_GEOMETRY",
      "value": "1264px x 1024px",
      "state": "MEASURED",
      "origin": "VIEW_04_PACKET.md section 6",
      "command": "grep -n '1264px x 1024px' /home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_04_PACKET.md"
    },
    {
      "key": "STITCH_VIEW_04_EXPORT_SIZE",
      "value": "40481 B",
      "state": "MEASURED",
      "origin": "pipeline/stitch_export_view_04/view4.md",
      "command": "wc -c /home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_04/view4.md"
    },
    {
      "key": "STITCH_VIEW_04_EXPORT_LINES",
      "value": "776",
      "state": "MEASURED",
      "origin": "pipeline/stitch_export_view_04/view4.md",
      "command": "wc -l /home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_04/view4.md"
    },
    {
      "key": "HOLD_TO_CONFIRM_DURATION",
      "value": "1500 ms",
      "state": "MEASURED",
      "origin": "VIEW_04_PACKET.md section 8",
      "command": "grep -n '1500ms' /home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_04_PACKET.md"
    }
  ],
  "entities": [
    {
      "module": "pantallas.ts",
      "symbol": "estaOculta",
      "signature": "export function estaOculta(pantallas: readonly Pantalla[], e: ElementoDePila, pantallaActiva: string): boolean",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/pantallas.ts",
      "line": 135
    },
    {
      "module": "pantallas.ts",
      "symbol": "pantallaEfectiva",
      "signature": "export function pantallaEfectiva(pantallas: readonly Pantalla[], id: string | undefined): string",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/pantallas.ts",
      "line": 129
    },
    {
      "module": "pantallas.ts",
      "symbol": "herederaDe",
      "signature": "export function herederaDe(pantallas: readonly Pantalla[], idCerrada: string): string",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/pantallas.ts",
      "line": 140
    },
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
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/PilaMultislot.svelte",
      "line": 51,
      "what": "Permanent DOM mounting with CSS visibility control (estaOculta) and Fenwick tree sync",
      "consumers": [
        "cockpit/frontend/src/App.svelte",
        "cockpit/frontend/src/lib/stack/PilaMultislot.svelte"
      ]
    },
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/pantallas.ts",
      "line": 155,
      "what": "Atomic heir screen migration policy and screen closure commit logic",
      "consumers": [
        "cockpit/frontend/src/lib/stack/PilaMultislot.svelte",
        "cockpit/frontend/src/lib/workspace/WorkspaceMatrix.svelte"
      ]
    }
  ],
  "open_questions": [
    "Optimal visual affordance for capsule slot relocation: drag-and-drop ghost representation versus keyboard-navigable destination picker in X11 remote sessions",
    "Guarded screen closure radial progress indicator behavior under prefers-reduced-motion: instant commit bypass versus non-animated status confirmation"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: STAGE 4 CONTEXT PACKAGING (VIEW-04)
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_STAGE4_VIEW_04.md -->

## 1. Executive Scope & Pipeline Progression
This briefing provides pre-digested, verified technical context for the Worker Window executing **Stage 4: Context Packaging, 100-Point Preflight Audit & Claude Design Builder Prompt Generation for VIEW-04 (Multi-Screen Virtual Workspace Selector & Slot Relocation Matrix)**.
Route: `/workspace-matrix` | Hero Component: `card_grid` | Visual Priority: `zone_2_workspace`.

## 2. Ingested Baseline Assets (VIEW-04)
1. **Design System Tokens:** `/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md` (Obsidian Void `#07090E`, Surface Container `#161D2E`, Action Primary `#00E5FF`, Status Healthy `#00E676`, Status Warning `#FFB000`, Status Critical `#FF3355`, 16px macroblock snapping).
2. **View Task Specification:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_04_PACKET.md` (Conforms to `schema.view_task_packet.json`, 13 normative sections, canonical $1264 \times 1024\text{ px}$ canvas geometry, 4 operational zones, 8 distinct lifecycle data states).
3. **Stitch Visual Prototype Export:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_04/view4.md` (40,481 bytes, 776 lines of HTML/Tailwind markup; visually verified in `media_1790080876067_view_04_stitch.png`):
   - **ZONE-01-HEADER:** Master Workspace Header & Screen Tab Bar: Fixed 40px height, station identifier `OPENSUPERFICIES // VIEW-04`, screen navigation tabs (`p1 DEV` [active], `p2 MONITOR`, `p3 STAGING`, `+ PROVISION CTA`), telemetry chips (`3 CAPS / 3 SCR`, `BIT GEN #14`, `SYNCED O(log N)`), UTC clock.
   - **ZONE-02-GRID:** Virtual Screen Card Grid (`card_grid`): Multi-screen matrix displaying `p1 DEV-CONTAINER` (`srf-ng-0` [L2-ISOLATED], `srf-ng-1` [DEV-REPL]), `p2 MONITOR_TELEMETRY` (`srf-ng-2` [PROMETHEUS], waveform bus), and `p3 STAGING_CAD_VECTOR` (blueprint empty state schematic with inter-screen migration paths).
   - **ZONE-03-INSPECTOR:** Relocation & Topology Inspector: Capsule Reassignment Switchboard (drag/drop affordance, target dropdowns), Fenwick Binary Indexed Tree telemetry inspector (node deltas, prefix sums, generation 14), and Heir Screen Migration Policy card (INV-PANTALLA-04 failsafe rules).
   - **ZONE-04-FOOTER:** Control & Relocation Action Bar: Fixed 48px/64px height, segmented window mode switcher (`tile_1_6`, `column_1_3_dual` [active], `column_1_3_tall`), hardware VRAM utilization meter, `+ PROVISION SCREEN` action button, and guarded `CLOSE ACTIVE SCREEN` (1.5s hold-to-confirm) actuator.

## 3. Tri-Partite Division of Labor (INVAR-11 / §13)
- **Antigravity 2:** Serves strictly as Context Courier & Gate Auditor ("El Repartidor de Paquetes"). It DOES NOT author or synthesize production Svelte components.
- **Google Stitch:** Successfully created the visual prototype export (`pipeline/stitch_export_view_04/view4.md`).
- **Claude Design (Claude Sonnet 3.7 / Claude Code):** Sole authorized production component builder for `cockpit/frontend/src/lib/workspace/WorkspaceMatrix.svelte`.

## 4. Sub-Agent Swarm Mandate for the Worker Window
The worker window must launch 1 wave of 5 concurrent sub-agents working strictly in English:
1. **Subagent 1 (Audit Lead):** 100-point preflight quality and visual fidelity audit on `pipeline/stitch_export_view_04/view4.md` against `04_STITCH_100P_AUDIT_CHECKLIST.md` -> emit `pipeline/INFORME_AUDITORIA_PREFLIGHT_VIEW_04.md`.
2. **Subagent 2 (WCAG Specialist):** WCAG 2.2 AAA sRGB relative luminance and contrast audit via `audit_wcag_contrast.py` on DESIGN.md tokens and virtual screen relocation matrix pairings.
3. **Subagent 3 (Architecture & Fenwick Engineer):** Component architecture & Fenwick prefix-tree invariant verification (INV-PANTALLA-01..04, $O(\log N)$ offset mapping, permanent DOM mounting).
4. **Subagent 4 (Dossier Compiler):** Technical dossier authoring (`PAQUETE_CLAUDE_DESIGN_VIEW_04.md` across 10 normative sections).
5. **Subagent 5 (Prompt Architect):** Builder prompt synthesis (`prompts/PROMPT_CONSTRUCTOR_CLAUDE_DESIGN_VIEW_04.xml` for Claude Design).

## 5. Fenwick Prefix-Tree & Screen Invariant Specifications
The underlying multi-screen substrate is governed by four strict mechanical invariants:
- **INV-PANTALLA-01 (Permanent DOM Mount):** When switching virtual screens (`p1`, `p2`, `p3`), inactive screen cards are set to `display: none` (`estaOculta()`). The live surface (e.g. Xpra/PTY iframe) is never unmounted, eliminating the 16.2s reconnection penalty [MEASURED].
- **INV-PANTALLA-02 (Fallback to First Screen):** Any capsule slot whose `pantalla` property is undefined, empty, or unknown is deterministically bound to `p1` (`PANTALLA_PRIMERA`, `pantallaEfectiva()`).
- **INV-PANTALLA-03 (Minimum One Screen Floor):** The workspace cannot drop below 1 registered screen (`pantallas.length >= 1`). The close actuator is disabled when `pantallas.length === 1`.
- **INV-PANTALLA-04 (Deterministic Heir Transfer):** Closing a virtual screen atomically migrates all member capsules to its designated heir (`herederaDe()`), calculated as previous index $i-1$, or next index $i+1$ if $i=0$.
- **Fenwick Binary Indexed Tree (`FenwickArbol`):** Manages card height offsets in $O(\log N)$ time, enabling instant scroll snapping and layout mode recalculation without DOM measurements.

## 6. Exact Geometry & 16-Pixel Macroblock Layout
- **Canonical Canvas Geometry:** $1264 \times 1024\text{ px}$ ($W \equiv 0 \pmod{16}$, $H \equiv 0 \pmod{16}$).
- **Vertical Breakdown:**
  - Header / Tab Bar: $48\text{ px}$ ($3\text{ mb}$)
  - Virtual Screen Card Grid: $720\text{ px}$ ($45\text{ mb}$)
  - Capsule Reallocation Matrix: $192\text{ px}$ ($12\text{ mb}$)
  - Action & Telemetry Bar: $64\text{ px}$ ($4\text{ mb}$)
  - Total: $48 + 720 + 192 + 64 = 1024\text{ px}$ ($64\text{ macroblocks}$).
- **Cumulative Layout Shift:** Strictly $\text{CLS} = 0.000$ [TARGET] across all state transitions.

## 7. 100-Point Audit Matrix Baseline & WCAG Verification Plan
- **Preflight Target:** Score $\ge 85/100$ [TARGET] with 0 blocker triggers (BLK-01..BLK-08).
- **Contrast Check:** WCAG 2.2 AAA text contrast ($\ge 7.0:1$) on all telemetry labels and matrix elements. Verified with `audit_wcag_contrast.py`.
- **Hit Target Floor:** All interactive controls (tabs, dropdowns, buttons) satisfy $\ge 32 \times 32\text{ px}$ [TARGET].
- **Hold-to-Confirm Actuator:** Guarded screen closure requires continuous $1500\text{ ms}$ activation with radial progress animation, bypassable under `prefers-reduced-motion`.
