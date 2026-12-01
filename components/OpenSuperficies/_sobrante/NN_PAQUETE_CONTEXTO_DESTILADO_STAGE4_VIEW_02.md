```json @ANPO:v2
{
  "schema": "predigest-briefing/v1",
  "provenance": {
    "emitter_role": "WORKER",
    "emitter_model": "gemini-3.8-flash-high",
    "runtime": "antigravity-2",
    "generated_at": "2026-09-22T11:29:20Z",
    "inputs": [
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md",
        "sha256": "7cd074a541b5f8d37e2c9bbf23330513b2a47a69bba085ddd9a6bfa0c5b561a3",
        "bytes": 25189
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_02_PACKET.md",
        "sha256": "2ddc94ad9790f60ac584c16f4360985ee21364911efe25c1f19b40957042a85d",
        "bytes": 21834
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_02/view_02.html",
        "sha256": "6d0ef6308d4f2e630f55eaf92c3bea25c8a00e74541e4d364ca6240ac75de4c9",
        "bytes": 52126
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_02/viewcode2.md",
        "sha256": "6d0ef6308d4f2e630f55eaf92c3bea25c8a00e74541e4d364ca6240ac75de4c9",
        "bytes": 52126
      },
      {
        "path": "/home/OPERATOR/Documentos/OpenSuperficies/prompts/PROMPT_METAORQUESTADOR_AVANCE_VIEW_02_ETAPA4.xml",
        "sha256": "0b2852bd5dc331d1fa1572bbeea56d03cb576297ff1e2c7e4528776927445464",
        "bytes": 9652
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
      "origin": "VIEW_02_PACKET.md section 6",
      "command": "grep -n '1264 px' /home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_02_PACKET.md"
    },
    {
      "key": "STITCH_VIEW_02_EXPORT_SIZE",
      "value": "52126 B",
      "state": "MEASURED",
      "origin": "pipeline/stitch_export_view_02/view_02.html",
      "command": "wc -c /home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_02/view_02.html"
    },
    {
      "key": "MICROVM_GATE_COUNT",
      "value": "9",
      "state": "MEASURED",
      "origin": "cockpit/frontend/src/lib/types/hypervisor.ts GateStatus",
      "command": "grep -n \"'A' | 'B'\" /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/types/hypervisor.ts"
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
    "Whether the 6 telemetry modules are rendered as an expanded full-page inspector view or as an active overlay matrix"
  ],
  "injection_flags": [],
  "not_verified": []
}
```

# DISTILLED CONTEXT BRIEFING: STAGE 4 CONTEXT PACKAGING (VIEW-02)
<!-- NN_PAQUETE_CONTEXTO_DESTILADO_STAGE4_VIEW_02.md -->

## 1. Executive Scope & Pipeline Progression
This briefing provides pre-digested technical context for Worker Window E executing **Stage 4: Context Packaging, 100-Point Audit & Claude Design Builder Prompt Generation for VIEW-02 (Telemetry Strip & Hardware Isolation Gauges)**.

## 2. Ingested Baseline Assets (VIEW-02)
1. **Design System Tokens:** `/home/OPERATOR/Documentos/OpenSuperficies/DESIGN.md` (Validated by `validar_design_system.py` rc=0).
2. **View Task Specification:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/VIEW_02_PACKET.md` (Conforms to `schema.view_task_packet.json`, 13 normative sections, exact $1264 \times 1024\text{ px}$ canvas, 40px top bar, 28px bottom strip).
3. **Stitch Visual Prototype Export:** `/home/OPERATOR/Documentos/OpenSuperficies/pipeline/stitch_export_view_02/view_02.html` (52,126 B, verified in `media_1790069037500.png`):
   - **MOD-01:** Substrate Hardware Cores (20 Grace cores C00-C19, 121 GiB LPDDR5X, Sovereign/Reserved/Avail RAM bar).
   - **MOD-04:** NVIDIA Blackwell GB10 (23.4% compute, 24.1/96.0 GiB HBM3e VRAM, thermal tach, 142W ceiling).
   - **MOD-02:** MicroVM Hardware Isolation Gates (9-Axis Ribbon Gates A-I, CDP Proxy leds).
   - **MOD-05:** UDS FIFO Ring Commit Log (60 msg/s, 0-copy memfd, microsecond monotonic timestamps).
   - **MOD-03:** PBX Switchboard Operator Leases (Extensions 300..699 active trunks, JACK/TRUNK/MONITOR).
   - **MOD-06:** Forensic Audit Record (Verdict NOMINAL, session ID, target XID, since mono ms, Merkle root hash).
   - **FOOTER-STRIP:** Bottom 28px Telemetry Strip.

## 3. Tri-Partite Division of Labor (INVAR-11 / §13)
- **Antigravity 2:** Serves strictly as Context Courier & Gate Auditor ("El Repartidor de Paquetes"). It DOES NOT author or synthesize production Svelte components.
- **Google Stitch:** Successfully created the visual Bento prototype export.
- **Claude Design:** The sole authorized builder to synthesize the production Svelte 5 component (`TelemetryMasterView.svelte` or updated `TelemetryStrip.svelte`).

## 4. Mandate for Worker Window E
The worker will:
1. Execute the 100-point audit on `view_02.html` and verify WCAG contrast via `audit_wcag_contrast.py` -> emit `pipeline/INFORME_AUDITORIA_PREFLIGHT_VIEW_02.md`.
2. Compile `PAQUETE_CLAUDE_DESIGN_VIEW_02.md`: Authoritative 10-section implementation dossier for Claude Design.
3. Synthesize `prompts/PROMPT_CONSTRUCTOR_CLAUDE_DESIGN_VIEW_02.xml`: Ready-to-run builder prompt for Claude Design (Claude Sonnet 3.7 / Claude Code).
4. Deliver clickable links and the 1-line command to invoke Claude Design.
