```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T04:54:10Z",
    "inputs": [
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
        "path": "/home/OPERATOR/Vídeos/OpenDesign/perfiles/E1_opensuperficies.book.md",
        "sha256": "29ecaa1b264548700e3189880e6993ac5c92106d837410d60057610c939ded38",
        "bytes": 10855
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md",
        "sha256": "8f7e6a470567e79d42ef538cdac401f33b0d2d5cdd54771759e618c47db72b23",
        "bytes": 24811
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
    "tokens_o200k": 3200,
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
      "key": "DISPLAY_RESOLUTION",
      "value": "3840x2160@119.88Hz",
      "state": "MEASURED",
      "origin": "xrandr probe",
      "command": "xrandr --query"
    },
    {
      "key": "ACTIVE_CANVAS_GEOMETRY",
      "value": "1264x1024px",
      "state": "MEASURED",
      "origin": "ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md section 1.2",
      "command": "grep -n '1264 × 1024' /home/OPERATOR/Documentos/OpenSuperficies/ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md"
    },
    {
      "key": "CONWIP_CARD_LIMIT",
      "value": "5",
      "state": "CITED",
      "origin": "Spearman et al. (1990)",
      "command": ""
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
      "symbol": "abrirContextoGl",
      "signature": "function abrirContextoGl(): void",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte",
      "line": 33
    },
    {
      "module": "geometria",
      "symbol": "geometriaDeVentana",
      "signature": "export function geometriaDeVentana(w: number, h: number): Geometry",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/geometria.ts",
      "line": 10
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go",
      "line": 48,
      "what": "Enviar(comando, clase, slot) proxying to /run/srfd/srfd.sock",
      "consumers": [
        "cockpit/frontend/src/lib/srfd.ts"
      ]
    },
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/srfd.ts",
      "line": 15,
      "what": "transporteWails() binding to window.go.main.App.Enviar",
      "consumers": [
        "cockpit/frontend/src/App.svelte"
      ]
    }
  ],
  "open_questions": [
    "Whether Google Stitch export HTML/CSS requires direct mock integration for xterm PTY canvas replacement or standard text grid"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: STAGE 3 STITCH PACKAGE SYNTHESIS
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_STAGE3_STITCH.md -->

## 1. Executive Summary & Operating Scope
This distilled briefing provides the authoritative, pre-digested technical context for Worker Window B executing **Stage 3 (Design System, View Task Packet, and Google Stitch Prompt Synthesis)** for OpenSuperficies.

## 2. Ingested Aesthetic & Visual Choices (Verified)
The human operator selections were ingested and verified with rc=0 via `gate_00_questionnaire.py`:
- **Palette Option:** Option A: Cyberpunk Obsidian (Deep Night Telemetry)
  - `canvas-void`: `#07090E`
  - `surface-base`: `#0E131F`
  - `surface-raised`: `#161D2E`
  - `border-subtle`: `#222D42`
  - `border-strong`: `#334155`
  - `border-focus`: `#00E5FF`
  - `text-primary`: `#F4F6FC`
  - `text-secondary`: `#AAB6C8`
  - `text-disabled`: `#7F8DA3`
  - `action-primary`: `#00E5FF`
  - `action-hover`: `#33EBFF`
  - `action-active`: `#00B8CC`
  - `action-destructive`: `#991B1B`
  - `status-healthy`: `#00E676`
  - `status-warning`: `#FFB000`
  - `status-critical`: `#FF3355`
- **Lighting Style:** `pure_flat` (1px hairline borders, zero drop shadows).
- **Typography:** Option A: Clean Industrial (Inter for labels/headers, JetBrains Mono for data/telemetry with `tnum` and `zero`).
- **Density Profile:** Option B: Balanced Operational (8px/16px steps, 32px controls, 13px body).
- **Corner Geometry:** Option B: Subtly Precision-Chamfered (4px controls/panels, 8px overlays, 2px badges).
- **Interaction Dynamics:** `snappy` (100-150ms micro-transitions), `hold_to_confirm` (1.5s long press for destructive stops).

## 3. Target Codebase Architecture (OpenSuperficies)
- **Host Runtime:** Linux aarch64, NVIDIA GB10 (121 GiB RAM), Kernel 6.17.0-1018-nvidia [MEASURED].
- **Native Shell:** Wails v2 with WebKitGTK 4.1 (`wails build -m -tags "cockpit webkit2_41"`).
- **Frontend Stack:** Svelte 5.56.2 runes (`$state`, `$derived`), Vite 5.4.21, @xterm/xterm 5.5.0 [MEASURED].
- **Backend IPC:** Go backend (`cockpit/app.go`) proxying to `/run/srfd/srfd.sock` enforcing `SO_PEERCRED`.

## 4. Hard Substrate Invariants & Mechanical Gates
1. **Single WebGL2 Context Rule (`Max16WebGLContextsGuard`):** WebKitGTK 4.1 crashes if > 16 contexts are instantiated. Exactly one WebGL2 context must exist (`cockpit/frontend/src/lib/components/MasterCanvas.svelte`), multiplexed via hardware scissoring (`MasterWebGL2Broker`).
2. **Permanent Mounting Invariant:** Surface iframes must NEVER be unmounted (`{#if}` prohibited). Unmounting loses Xpra WebSockets costing 16.2s in reconnection [MEASURED]. Use CSS `display: none` or `content-visibility: hidden`.
3. **16px Macroblock Alignment:** Active canvas surfaces strictly satisfy $W, H \equiv 0 \pmod{16}$. Canonical single-tile canvas is $1264 \times 1024\text{ px}$.
4. **Termguard Isolation:** Hard lockdown of xterm.js to prevent WebKitGTK compositor deadlocks (override `loadAddon` to throw; DOM `MutationObserver` to abort on `<canvas>` injection).
5. **Zero Layout Shift:** $\text{CLS} = 0.000$ across 600 frames measured via `cls_oracle.mjs`.

## 5. Mandate for Worker Window B (Stage 3)
Worker Window B must synthesize:
1. `DESIGN.md`: Formal Design System specification with YAML frontmatter (`version: alpha`) and the 8 canonical Markdown H2 sections, strictly passing `python3 /home/OPERATOR/Vídeos/OpenDesign/herramientas/validar_design_system.py`.
2. `VIEW_01_PACKET.md`: Tier 3 View Task Packet for Cockpit Multi-Capsule Viewport & Master Canvas across all 13 normative sections, conforming to `schema.view_task_packet.json`.
3. `PROMPT_GOOGLE_STITCH_VIEW_01.xml`: Pure XML prompt envelope ready to paste or upload into Google Stitch Canvas.
