```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T09:52:30Z",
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
        "sha256": "7a8213ec1c1978e7d7106121503370c65ba08983916949c0c927ec073c58d848",
        "bytes": 36546
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/prompts/PROMPT_METAORQUESTADOR_RELANZAR_VIEW_01_CLAUDE_DESIGN.xml",
        "sha256": "98edd98e0876dcbae5b3d5c8cd14c00502388aa0427d3e7a007e06be06af4647",
        "bytes": 9049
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
    "tokens_o200k": 3600,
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
      "module": "geometria",
      "symbol": "geometriaDeVentana",
      "signature": "export function geometriaDeVentana(w: number, h: number): Geometry",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/geometria.ts",
      "line": 10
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
    }
  ],
  "open_questions": [
    "Whether Claude Design will synthesize CockpitMasterView as a monolithic component or decomposed into child components"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: CLAUDE DESIGN HANDOFF & PACKAGING
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_EMPAQUETADOR_CLAUDE.md -->

## 1. Operating Doctrine: Tri-Partite Division of Labor (INVAR-11)
Under OpenDesign Operating Doctrine §13, engineering responsibilities are strictly separated:
- **Antigravity 2 (The Packager & Auditor):** Prepares dossiers, assembles prompts, runs mechanical gates (`audit_wcag_contrast.py`, `cls_oracle.mjs`, `validar_design_system.py`), and verifies tests. Antigravity 2 DOES NOT generate frontend Svelte/CSS component code.
- **Google Stitch (The Designer):** Produces the visual Bento layout, aesthetics, and export bundle (`pipeline/stitch_export_view_01/view_01.html`).
- **Claude Design (The Production Builder):** Receives the audited Stitch HTML/CSS export, the backend IPC contracts, and synthesizes `CockpitMasterView.svelte` with 100% visual fidelity, Svelte 5 runes, and native Wails v2 Go wiring.

## 2. Ingested Baseline Assets
- **Design System Tokens:** `/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md` (Validated by `validar_design_system.py` rc=0).
- **View Task Specification:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_01_PACKET.md` (13 normative sections, exact $1264 \times 1024\text{ px}$ canvas, 40px top bar, 240px terminal drawer).
- **Stitch Visual Prototype:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_01/view_01.html` (36,546 bytes, pure flat invariant, discrete mark tokens, Cyberpunk Obsidian `#07090E`).
- **Visual Failure Snapshot to Avoid:** Previous direct generation produced an unstyled vertical flex waterfall, collapsed Bento cards, unstyled white text, and a duplicate WebGL canvas. Claude Design must faithfully reproduce the Stitch visual structure.

## 3. Backend Contracts & Technical Invariants for Claude Design
1. **Single WebGL2 Context Rule (DEC-4):** WebKitGTK 4.1 crashes if > 16 contexts exist. The master WebGL2 canvas lives in `App.svelte` / `MasterCanvas.svelte`. `CockpitMasterView.svelte` must accept a `standalone = false` prop so it does not instantiate a redundant context when mounted in the live shell.
2. **Single Source of Truth Geometry (H-6):** Never hardcode dimensions (1264, 1024) in CSS/JS; import `{ LIENZO_W, LIENZO_H }` from `../geometria`.
3. **Svelte 5 Runes Exclusivity:** All reactive state must use `$state`, `$derived`, `$props`, `$effect`. No legacy stores.
4. **Termguard Defense:** The terminal container in the 240px drawer must incorporate `lockTerminalAddons` and mutation observation to prevent WebKitGTK compositor lockups.
5. **Backend IPC Proxy:** Go backend `app.go` (`App.Enviar(comando, clase, slot)`) talking to `/run/srfd/srfd.sock` through `cockpit/frontend/src/lib/srfd.ts`.

## 4. Mandate for Antigravity 2 Packager Window
Antigravity 2 will:
1. Perform 100-point pre-flight audit of `view_01.html` and record findings in `INFORME_AUDITORIA_PREFLIGHT_STITCH_VIEW_01.md`.
2. Compile `PAQUETE_CLAUDE_DESIGN_VIEW_01.md`: The comprehensive implementation dossier for Claude Design.
3. Author `PROMPT_CONSTRUCTOR_CLAUDE_DESIGN_VIEW_01.xml`: The final XML prompt envelope ready for Claude Design / Claude Code.
4. Output the 1-line command to invoke Claude Design.
