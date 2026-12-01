```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T13:40:00Z",
    "inputs": [
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md",
        "sha256": "7cd074a541b5f8d37e2c9bbf23330513b2a47a69bba085ddd9a6bfa0c5b561a3",
        "bytes": 25189
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_03_PACKET.md",
        "sha256": "beb65ca0a282605c85e0003ae9b078f8f93e45bb35ee23e6d73c01ece1607141",
        "bytes": 26001
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_03/view_03.html",
        "sha256": "5babf82f7bfa46868a5cfe7dd742971851e660662fbb46d37b7efe8bef0b837d",
        "bytes": 14180
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/viewcode3.md",
        "sha256": "5babf82f7bfa46868a5cfe7dd742971851e660662fbb46d37b7efe8bef0b837d",
        "bytes": 14180
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/prompts/PROMPT_METAORQUESTADOR_AVANCE_VIEW_03_ETAPA4.xml",
        "sha256": "2a7838a4cf94c78a8aaf49675290254bfb10702cef92c23279bb5286cd86b4d0",
        "bytes": 11496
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
    "tokens_o200k": 3950,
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
      "key": "DRAWER_ACTIVE_GEOMETRY",
      "value": "1264px x 240px",
      "state": "MEASURED",
      "origin": "VIEW_03_PACKET.md section 6",
      "command": "grep -n '1264px x 240px' /home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_03_PACKET.md"
    },
    {
      "key": "STITCH_VIEW_03_EXPORT_SIZE",
      "value": "14180 B",
      "state": "MEASURED",
      "origin": "pipeline/viewcode3.md",
      "command": "wc -c /home/OPERATOR/Documentos/OpenSuperficies/pipeline/viewcode3.md"
    },
    {
      "key": "TERMGUARD_SCROLLBACK_MAX",
      "value": "2000",
      "state": "MEASURED",
      "origin": "cockpit/frontend/src/lib/terminal/termguard.ts",
      "command": "grep -n 'SCROLLBACK_MAX = 2_000' /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/termguard.ts"
    },
    {
      "key": "TERMGUARD_INTERACTIVE_PANE_LIMIT",
      "value": "56",
      "state": "MEASURED",
      "origin": "cockpit/frontend/src/lib/terminal/termguard.ts",
      "command": "grep -n 'PANELES_INTERACTIVOS_MAX = 56' /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/termguard.ts"
    },
    {
      "key": "DRAWER_ASA_COLLAPSED_HEIGHT",
      "value": "12px",
      "state": "MEASURED",
      "origin": "cockpit/frontend/src/lib/terminal/termguard.ts",
      "command": "grep -n 'ALTURA_ASA = 12' /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/termguard.ts"
    }
  ],
  "entities": [
    {
      "module": "CajonAgentes.svelte",
      "symbol": "AgenteCajon",
      "signature": "export interface AgenteCajon { id: string; titulo: string; superficie: string; url: string; }",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte",
      "line": 2
    },
    {
      "module": "termguard.ts",
      "symbol": "decidirRenderer",
      "signature": "export function decidirRenderer(pedido: string): DecisionDeRenderer",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/termguard.ts",
      "line": 53
    },
    {
      "module": "TerminalPanel.svelte",
      "symbol": "TerminalPanel",
      "signature": "<script lang=\"ts\">",
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/TerminalPanel.svelte",
      "line": 1
    }
  ],
  "wiring_points": [
    {
      "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte",
      "line": 65,
      "what": "Collapsible terminal drawer overlay docked at canvas bottom",
      "consumers": [
        "cockpit/frontend/src/App.svelte"
      ]
    }
  ],
  "open_questions": [
    "How to handle active PTY cursor focus transitions during continuous drawer collapse and re-expansion cycles without losing keystrokes"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: STAGE 4 CONTEXT PACKAGING (VIEW-03)
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_STAGE4_VIEW_03.md -->

## 1. Executive Scope & Pipeline Progression
This briefing provides pre-digested technical context for Worker Window executing **Stage 4: Context Packaging, 100-Point Preflight Audit & Claude Design Builder Prompt Generation for VIEW-03 (Collapsible Terminal Drawer & PTY Agent Console)**.

## 2. Ingested Baseline Assets (VIEW-03)
1. **Design System Tokens:** `/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md` (Validated Cyberpunk Obsidian theme, 16px macroblock alignment).
2. **View Task Specification:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_03_PACKET.md` (Conforms to `schema.view_task_packet.json`, 13 normative sections, exact $1264 \times 240\text{ px}$ drawer overlay, 32px header bar, 176px valley buffer, 32px prompt line, 12px collapsed grab handle).
3. **Stitch Visual Prototype Export:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/viewcode3.md` (14,180 B, verified in `media_1790075965431_view_03_stitch.png`):
   - **BAND-01-HEADER:** Control / Tab Header Bar: Fixed 32px height (2 mb), grab indicator (`drag_indicator`), system tag `OPENSUPERFICIES // VIEW-03`, multi-agent tabs (`Claude Code ▸ srf-ng-0` [active], `Gemini CLI ▸ srf-ng-1`, `bash ▸ host`, `[+]` add tab), telemetry cluster (`● CONN`, `RTT 1.2 ms`, `PTY: ACTIVE`, `[ _ ]` collapse).
   - **BAND-02-VALLEY:** Central Terminal Valley Buffer: Fixed 176px height (11 mb = 11 text lines in JetBrains Mono 12px), canvas-void backdrop (`#07090E`), live PTY output stream, scrollback watermark (`SCROLLBACK: 420/2000`), Termguard watermark (`TERMGUARD: DOM-RENDERER [0 CANVAS]`).
   - **BAND-03-PROMPT:** Bottom Command / Prompt Line: Fixed 32px height (2 mb), interactive CLI input affordance (`claude> | input agent directive...`), subagent quick action pills (`[srf conectar]`, `[claude]`, `[gemini]`).
   - **HANDLE-COLLAPSED:** Collapsed Grab Handle: Fixed 12px height (`ALTURA_ASA = 12px`), absolute bottom overlay (`.asa`).

## 3. Tri-Partite Division of Labor (INVAR-11 / §13)
- **Antigravity 2:** Serves strictly as Context Courier & Gate Auditor ("El Repartidor de Paquetes"). It DOES NOT author or synthesize production Svelte components.
- **Google Stitch:** Successfully created the visual prototype export (`pipeline/viewcode3.md`).
- **Claude Design (Claude Sonnet 3.7 / Claude Code):** Sole authorized production component builder for `cockpit/frontend/src/lib/terminal/CajonAgentes.svelte`.

## 4. Sub-Agent Swarm Mandate for the Worker Window
The worker window must launch 1 wave of 5 concurrent sub-agents working strictly in English:
1. **Subagent 1 (Audit Lead):** 100-point preflight quality and visual fidelity audit on `pipeline/viewcode3.md` against `04_STITCH_100P_AUDIT_CHECKLIST.md` -> emit `pipeline/INFORME_AUDITORIA_PREFLIGHT_VIEW_03.md`.
2. **Subagent 2 (WCAG Specialist):** WCAG 2.2 AAA sRGB relative luminance and contrast audit via `audit_wcag_contrast.py` on DESIGN.md tokens and terminal drawer pairings.
3. **Subagent 3 (Architecture & Termguard Engineer):** Component architecture & Termguard anti-deadlock invariant verification (`xterm.js 5.5.0` DOM renderer only, Line 1 & 2 barriers, 2000 scrollback ceiling, 56 interactive pane limit, three-pass focus order `[0, 120, 400] ms`).
4. **Subagent 4 (Dossier Compiler):** Technical dossier authoring (`PAQUETE_CLAUDE_DESIGN_VIEW_03.md` across 10 normative sections).
5. **Subagent 5 (Prompt Architect):** Builder prompt synthesis (`prompts/PROMPT_CONSTRUCTOR_CLAUDE_DESIGN_VIEW_03.xml` for Claude Design).
