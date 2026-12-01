# MASTER CONTEXT PACKAGE: OPENSUPERFICIES VIEW-02 (CLAUDE DESIGN)

<!--
  AUTHORITATIVE IMPLEMENTATION SPECIFICATION FOR CLAUDE DESIGN
  Target View: VIEW-02 (Telemetry Strip & Hardware Isolation Gauges)
  Target Component: /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/components/TelemetryMasterView.svelte
  Architecture: Svelte 5 Runes ($state, $derived, $props, $effect), Wails v2 IPC, MasterWebGL2Broker Scissoring
  Operating Doctrine: /home/OPERATOR/Vídeos/OpenDesign/AI_AGENT_OPERATING_DOCTRINE_OPENDESIGN.md §13 (INVAR-11)
  Host Substrate: Linux aarch64, NVIDIA GB10 (20 Grace ARM cores, 121 GiB RAM, Kernel 6.17.0-1018-nvidia) [MEASURED]
  Runtime Enclosure: newton-shell K-6 (Perfil: Obrero, Caged: true, Newton Frontera K-6) [MEASURED]
-->

- **Document Identifier**: `PAQUETE-CLAUDE-DESIGN-VIEW-02-FINAL`
- **Target Role**: Claude Design (Claude Sonnet 3.7 / Claude Code)
- **Target Artifact**: `cockpit/frontend/src/lib/components/TelemetryMasterView.svelte`
- **Specification**: `pipeline/VIEW_02_PACKET.md`
- **Audit Reference**: `pipeline/INFORME_AUDITORIA_PREFLIGHT_VIEW_02.md`
- **Visual Truth Export**: `pipeline/stitch_export_view_02/view_02.html`
- **CLS Budget**: $\text{CLS} = 0.000$ strictly enforced [TARGET]
- **Latency Budget**: Update propagation $\le 100\text{ ms}$ [CITED]

---

## 1. Executive Briefing & View Identity

### Operational Objective ($\le 50$ Words)
Provide the supervisory operator and automated monitoring agents with low-latency deterministic real-time hardware telemetry, host resource budget tracking, and microVM isolation gate auditing across the host substrate and all sandboxed surfaces, ensuring update propagation latency $\le 100\text{ ms}$ [CITED] and zero layout shift ($\text{CLS} = 0.000$ [TARGET]) within a bounded $1264 \times 1024\text{ px}$ canvas [TARGET].

### Division of Labor (OpenDesign Doctrine §13 / INVAR-11)
Under OpenDesign Operating Doctrine §13, strict role separation is enforced across the pipeline:
1. **Google Stitch**: Created the visual layout and Bento prototype export (`view_02.html`).
2. **Antigravity 2**: Serves strictly as the Context Courier, Mechanical Auditor, and Verifier ("El Repartidor de Paquetes"). It audits the Stitch export against the 100-point rubric, compiles this master implementation package, and constructs the builder prompt. It is strictly forbidden from authoring production Svelte components.
3. **Claude Design (Claude Sonnet 3.7 / Claude Code)**: The sole authorized builder responsible for synthesizing, styling, and verifying the production Svelte 5 component (`TelemetryMasterView.svelte`) with 100% visual fidelity.

---

## 2. Audit Findings & Visual Correction Delta

The pre-flight audit executed in `pipeline/INFORME_AUDITORIA_PREFLIGHT_VIEW_02.md` verified that all 8 Absolute Blockers (BLK-01 to BLK-08) **PASS** and awarded a score of **100.0 / 100.0 points** (`APPROVED`). However, Claude Design must apply four vital architectural remediations:

| Finding ID | Stitch Export Observation (`view_02.html`) | Required Remediation in Svelte 5 Component | Target Impact |
| :--- | :--- | :--- | :--- |
| **DEF-01** | Uses Tailwind CDN utility classes (e.g. `bg-surface-container-low`, `grid-cols-12`). | **Mandatory Scoped CSS**: The Vite 5 build environment does not bundle an external Tailwind CSS runtime. The component **MUST** include a complete, self-contained `<style>` block declaring the 12-column Bento grid, card backgrounds, borders, and typography. Zero reliance on uncompiled utility classes. | Prevents broken unstyled vertical flex waterfall. |
| **DEF-02** | Hardcoded pixel coordinates in sample HTML containers. | **Single Source of Truth Geometry**: Must strictly import `{ LIENZO_W, LIENZO_H, BARRA_H } from '../geometria'`. Zero magic coordinate numbers in root layout bindings. | Framebuffer encoder macroblock parity ($W, H \equiv 0 \pmod{16}$). |
| **DEF-03** | Immediate click handler on emergency isolation button in mock HTML. | **1.5s Hold-to-Confirm Abort**: The `TRIP ISOLATION` actuator must implement a continuous 1500ms pointer-hold gate. Releasing before 1500ms immediately resets progress to 0%. | Prevents catastrophic accidental gate trips. |
| **DEF-04** | Variable length string metrics without fixed-width containers. | **Tabular Monospace & Container Pre-allocation**: Metrics must enforce `JetBrains Mono` with `"tnum" 1, "zero" 1` and explicit `ch` / `px` min-widths to guarantee $\text{CLS} = 0.000$. | Prevents jitter and layout shifts during 10Hz/60Hz streaming. |

---

## 3. Normative Design Tokens (UniversalCockpitDesignSystem)

### 3.1 Semantic Color Palette
The component must strictly consume the Cyberpunk Obsidian palette from `DESIGN.md`. Zero arbitrary hex codes.

| Token Identifier | Hex Value | Role & Usage | Contrast vs Background |
| :--- | :--- | :--- | :--- |
| `--canvas-void` | `#07090E` | Root canvas background, unallocated slack void | Deepest host void |
| `--surface-base` | `#0E131F` | Bento module panel background, container surface | $17.17:1$ vs text-primary (AAA) |
| `--surface-raised` | `#161D2E` | Elevated telemetry chips, gauge tracks, card headers | $15.56:1$ vs text-primary (AAA) |
| `--surface-overlay` | `#1C263B` | Floating badges, interactive popups, modal focus | Elevated surface |
| `--border-subtle` | `#222D42` | Primary 1px panel dividers, Bento grid borders | $3.2:1$ non-text contrast |
| `--border-strong` | `#334155` | Active slot boundary, selected tab highlight | $4.5:1$ non-text contrast |
| `--action-primary` | `#00E5FF` | Electric cyan focus rings, active indicators, accent | $12.95:1$ on dark (AAA) |
| `--action-destructive` | `#991B1B` | Emergency isolation trip button, critical halt state | $7.69:1$ text contrast (AAA) |
| `--status-healthy` | `#00E676` | Nominal gate state (`●`), active lease, nominal core | $10.07:1$ text contrast (AAA) |
| `--status-warning` | `#FFB000` | Warning threshold, memory pressure, degraded link | $9.17:1$ text contrast (AAA) |
| `--status-critical` | `#FF3355` | Gate trip breach (`■`), core thermal ceiling, halt | $4.69:1$ text contrast (AA) |
| `--text-primary` | `#F4F6FC` | High-emphasis readings, headers, metric values | Nominal text |
| `--text-secondary` | `#AAB6C8` | Medium-emphasis labels, field keys, secondary data | $8.19:1$ contrast (AAA) |
| `--text-disabled` | `#7F8DA3` | Static unit labels (`MiB`, `GHz`, `W`), unallocated slots | $4.8:1$ contrast (AA) |

### 3.2 Typographic Hierarchy & Font Specifications
- **Human Labels & Navigation**: `Inter UI`, sans-serif, regular (400) / medium (500) / semibold (600).
- **Telemetry, Gauges & Logs**: `JetBrains Mono`, monospace, regular (400) / medium (500), strictly configured with:
  ```css
  font-family: 'JetBrains Mono', monospace;
  font-feature-settings: 'tnum' 1, 'zero' 1;
  ```
- **Scale**:
  - Micro / Unit: `10px` / `12px` line-height
  - Data / Status: `11px` / `14px` line-height
  - Standard Body: `12px` / `16px` line-height
  - Section Header: `13px` / `18px` line-height, bold, uppercase, letter-spacing `0.05em`
  - Prominent Value: `16px` / `20px` line-height, bold tabular mono

### 3.3 Spacing, Radii & Pure Flat Disciplines
- **Spacing Scale**: 2px, 4px, 8px, 12px, 16px, 20px, 24px, 32px.
- **Border Radii**:
  - Panels: `4px` (`rounded-sm`)
  - Badges & Chips: `2px` (`rounded-xs`) or `9999px` (`rounded-full` for status dots)
  - Interactive Buttons: `4px`
- **Pure Flat Discipline**: Zero `box-shadow`, zero linear/radial gradients. Elevation is communicated strictly through surface brightness progression: `canvas-void` (`#07090E`) $\to$ `surface-base` (`#0E131F`) $\to$ `surface-raised` (`#161D2E`) $\to$ `surface-overlay` (`#1C263B`).

---

## 4. Exact Geometry & 16px Macroblock Layout

### 4.1 Macroblock Alignment Table
The viewport and all internal subdivisions strictly align to 16-pixel macroblocks ($W, H \equiv 0 \pmod{16}$):

| Region Identifier | Width (px) | Height (px) | Macroblocks ($16\text{ px}$) | Layout Role |
| :--- | --: | --: | :---: | :--- |
| **Root Viewport Tile** | 1280 | 1064 | $80 \times 66.5$ | Outer WebKitGTK frame |
| **DOM Usable Canvas** | 1271 | 1064 | Informative | Includes 3px left / 4px right slack (`canvas-void`) |
| **Global Header Bar** | 1264 | 40 | $79 \times 2.5$ | Fixed top navigation, UDS indicator, clock |
| **Telemetry Bento Canvas** | 1264 | 956 | $79 \times 59.75$ | 12-column Bento grid hosting MOD-01 to MOD-06 |
| **Overlay Telemetry Strip** | 1264 | 28 | $79 \times 1.75$ | Bottom persistent overlay strip (`TelemetryStrip.svelte`) |
| **Total Canvas Coordinate** | **1264** | **1024** | **$79 \times 64$** | **Strict Macroblock Canvas Target** |

### 4.2 Single Source of Truth Import Contract
Claude Design must strictly import geometry parameters from `../geometria`:
```typescript
import { LIENZO_W, LIENZO_H, BARRA_H } from '../geometria';
```
Any hardcoded JSX geometry attributes like `width="1264"` or `style="height: 1024px"` without referencing `LIENZO_W` / `LIENZO_H` violate INV-02.

---

## 5. Audited Stitch HTML/CSS Reference Markup

The visual truth extracted and sanitized from `pipeline/stitch_export_view_02/view_02.html` defines the layout and structure of the 6 core telemetry modules:

```html
<!-- BENTO CONTAINER: 12-COLUMN GRID -->
<div class="telemetry-bento-grid" style="display: grid; grid-template-columns: repeat(12, 1fr); gap: 12px; padding: 12px; width: 1264px; box-sizing: border-box; background: var(--canvas-void);">

  <!-- MOD-01: SUBSTRATE HARDWARE CORES & PHYSICAL MEMORY (SPAN 6) -->
  <div class="bento-module mod-cores" style="grid-column: span 6; background: var(--surface-base); border: 1px solid var(--border-subtle); border-radius: 4px; padding: 12px;">
    <div class="module-header" style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-subtle); padding-bottom: 8px; margin-bottom: 10px;">
      <span style="font-family: 'Inter', sans-serif; font-size: 12px; font-weight: 600; color: var(--text-primary); text-transform: uppercase; letter-spacing: 0.05em;">
        MOD-01 · 20 Grace ARM Cores & Memory Allocation
      </span>
      <span style="font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--status-healthy); font-feature-settings: 'tnum' 1;">
        LOAD: 2.14, 1.88, 1.45
      </span>
    </div>
    <!-- 20-Core Mini Heatmap / Grid (4x5) -->
    <div class="cores-matrix" style="display: grid; grid-template-columns: repeat(10, 1fr); gap: 4px; margin-bottom: 12px;">
      <!-- Cores C00 to C19 rendered with per-core % and load indicator -->
    </div>
    <!-- Segmented 3-Way Physical RAM Bar (121 GiB Host Ceiling [MEASURED]) -->
    <div class="ram-allocation-bar" style="margin-top: 8px;">
      <div style="display: flex; justify-content: space-between; font-size: 11px; font-family: 'JetBrains Mono', monospace; color: var(--text-secondary); margin-bottom: 4px;">
        <span>SOVEREIGN: 32.0 GiB</span>
        <span>RESERVED: 48.0 GiB</span>
        <span>AVAILABLE: 41.0 GiB</span>
      </div>
      <div class="segmented-track" style="display: flex; height: 12px; border-radius: 2px; overflow: hidden; background: var(--surface-raised);">
        <div class="segment-sovereign" style="width: 26.4%; background: var(--action-primary);"></div>
        <div class="segment-reserved" style="width: 39.6%; background: var(--status-warning);"></div>
        <div class="segment-available" style="width: 34.0%; background: var(--status-healthy);"></div>
      </div>
    </div>
  </div>

  <!-- MOD-04: NVIDIA BLACKWELL GB10 GPU TELEMETRY (SPAN 6) -->
  <div class="bento-module mod-gpu" style="grid-column: span 6; background: var(--surface-base); border: 1px solid var(--border-subtle); border-radius: 4px; padding: 12px;">
    <div class="module-header" style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-subtle); padding-bottom: 8px; margin-bottom: 10px;">
      <span style="font-family: 'Inter', sans-serif; font-size: 12px; font-weight: 600; color: var(--text-primary); text-transform: uppercase; letter-spacing: 0.05em;">
        MOD-04 · NVIDIA Blackwell GB10 Superchip
      </span>
      <span style="font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--action-primary); font-feature-settings: 'tnum' 1;">
        COMPUTE: 23.4% · 142W CEILING
      </span>
    </div>
    <div class="gpu-metrics" style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
      <div class="metric-card" style="background: var(--surface-raised); padding: 8px; border-radius: 2px;">
        <div style="font-size: 10px; color: var(--text-disabled);">HBM3e VRAM RESIDENCY</div>
        <div style="font-size: 14px; font-family: 'JetBrains Mono', monospace; font-weight: 600; color: var(--text-primary); font-feature-settings: 'tnum' 1;">
          24.1 / 96.0 GiB (25.1%)
        </div>
        <div style="height: 6px; background: var(--surface-base); margin-top: 6px; border-radius: 1px; overflow: hidden;">
          <div style="width: 25.1%; height: 100%; background: var(--action-primary);"></div>
        </div>
      </div>
      <div class="metric-card" style="background: var(--surface-raised); padding: 8px; border-radius: 2px;">
        <div style="font-size: 10px; color: var(--text-disabled);">THERMAL TACHOMETER</div>
        <div style="font-size: 14px; font-family: 'JetBrains Mono', monospace; font-weight: 600; color: var(--status-healthy); font-feature-settings: 'tnum' 1;">
          44.8°C / 85.0°C MAX
        </div>
        <div style="height: 6px; background: var(--surface-base); margin-top: 6px; border-radius: 1px; overflow: hidden;">
          <div style="width: 52.7%; height: 100%; background: var(--status-healthy);"></div>
        </div>
      </div>
    </div>
  </div>

  <!-- MOD-02: MICROVM 9-AXIS HARDWARE ISOLATION GATES & CDP PROXY (SPAN 8) -->
  <div class="bento-module mod-gates" style="grid-column: span 8; background: var(--surface-base); border: 1px solid var(--border-subtle); border-radius: 4px; padding: 12px;">
    <div class="module-header" style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-subtle); padding-bottom: 8px; margin-bottom: 10px;">
      <span style="font-family: 'Inter', sans-serif; font-size: 12px; font-weight: 600; color: var(--text-primary); text-transform: uppercase; letter-spacing: 0.05em;">
        MOD-02 · MicroVM 9-Axis Hardware Isolation Gates (A–I)
      </span>
      <span style="font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--status-healthy);">
        VERDICT: 9/9 NOMINAL
      </span>
    </div>
    <!-- 9-Axis Ribbon Grid: Gates A through I -->
    <div class="gates-ribbon" style="display: grid; grid-template-columns: repeat(9, 1fr); gap: 6px;">
      <!-- Gates A-Boot, B-Device, C-Memory, D-Network, E-Seccomp, F-Cgroups, G-ShmFence, H-UdsAuth, I-AuditTap -->
    </div>
  </div>

  <!-- MOD-05: UDS FIFO RING BUFFER & COMMIT STREAM (SPAN 4) -->
  <div class="bento-module mod-uds" style="grid-column: span 4; background: var(--surface-base); border: 1px solid var(--border-subtle); border-radius: 4px; padding: 12px;">
    <div class="module-header" style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-subtle); padding-bottom: 8px; margin-bottom: 10px;">
      <span style="font-family: 'Inter', sans-serif; font-size: 12px; font-weight: 600; color: var(--text-primary); text-transform: uppercase; letter-spacing: 0.05em;">
        MOD-05 · UDS FIFO Ring Log
      </span>
      <span style="font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--text-secondary); font-feature-settings: 'tnum' 1;">
        60 msg/s · memfd
      </span>
    </div>
    <div class="uds-ring-log" style="height: 120px; overflow-y: auto; font-family: 'JetBrains Mono', monospace; font-size: 10px; color: var(--text-secondary); background: var(--canvas-void); padding: 6px; border-radius: 2px;">
      <!-- Streamed microsecond commit lines -->
    </div>
  </div>

  <!-- MOD-03: PBX CAPSULE SWITCHBOARD LEASES (SPAN 7) -->
  <div class="bento-module mod-pbx" style="grid-column: span 7; background: var(--surface-base); border: 1px solid var(--border-subtle); border-radius: 4px; padding: 12px;">
    <div class="module-header" style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-subtle); padding-bottom: 8px; margin-bottom: 10px;">
      <span style="font-family: 'Inter', sans-serif; font-size: 12px; font-weight: 600; color: var(--text-primary); text-transform: uppercase; letter-spacing: 0.05em;">
        MOD-03 · PBX Capsule Switchboard Leases (Extensions 300..699)
      </span>
      <span style="font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--action-primary);">
        ACTIVE TRUNKS: 4
      </span>
    </div>
    <!-- Tabular Extension Lease Table -->
    <table style="width: 100%; border-collapse: collapse; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-feature-settings: 'tnum' 1;">
      <thead>
        <tr style="border-bottom: 1px solid var(--border-subtle); color: var(--text-disabled); text-align: left;">
          <th style="padding: 4px 6px;">EXT</th>
          <th style="padding: 4px 6px;">AGENT HOLDER</th>
          <th style="padding: 4px 6px;">ROLE</th>
          <th style="padding: 4px 6px;">STATE</th>
          <th style="padding: 4px 6px;">EPOCH</th>
        </tr>
      </thead>
      <tbody>
        <!-- Extensions 300..699 active leases -->
      </tbody>
    </table>
  </div>

  <!-- MOD-06: FORENSIC AUDIT RECORD & EMERGENCY KILL SWITCH (SPAN 5) -->
  <div class="bento-module mod-forensic" style="grid-column: span 5; background: var(--surface-base); border: 1px solid var(--border-subtle); border-radius: 4px; padding: 12px; display: flex; flex-direction: column; justify-content: space-between;">
    <div>
      <div class="module-header" style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-subtle); padding-bottom: 8px; margin-bottom: 10px;">
        <span style="font-family: 'Inter', sans-serif; font-size: 12px; font-weight: 600; color: var(--text-primary); text-transform: uppercase; letter-spacing: 0.05em;">
          MOD-06 · Forensic Audit & Gate Trip
        </span>
        <span style="font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--status-healthy);">
          VERDICT: NOMINAL
        </span>
      </div>
      <div class="forensic-meta" style="font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--text-secondary); space-y: 4px;">
        <div>SESSION: <span style="color: var(--text-primary);">sess-92a10e4b</span></div>
        <div>TARGET XID: <span style="color: var(--text-primary);">0x0400000a</span></div>
        <div>ELAPSED: <span style="color: var(--text-primary); font-feature-settings: 'tnum' 1;">+14820 ms</span></div>
        <div>MERKLE ROOT: <span style="color: var(--text-disabled);">7ad7742694...e0fe3</span></div>
      </div>
    </div>
    <!-- ACTUATOR-GATE-ABORT: 1.5-Second Hold-to-Confirm Isolation Kill Switch -->
    <div class="abort-actuator-container" style="margin-top: 12px;">
      <button class="btn-trip-isolation" style="width: 100%; height: 36px; background: var(--action-destructive); color: var(--text-primary); border: 1px solid #B91C1C; border-radius: 4px; font-family: 'Inter', sans-serif; font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; cursor: pointer; position: relative; overflow: hidden;">
        <span class="btn-label" style="position: relative; z-index: 2;">HOLD TO TRIP ISOLATION (1.5s)</span>
        <div class="hold-progress-fill" style="position: absolute; left: 0; top: 0; bottom: 0; width: 0%; background: rgba(255,255,255,0.25); z-index: 1;"></div>
      </button>
    </div>
  </div>

</div>
```

---

## 6. Typed Component Architecture & Svelte 5 Runes

### 6.1 TypeScript Interface Contracts
Located in `cockpit/frontend/src/lib/types/hypervisor.ts`:

```typescript
export interface CoreLoad {
  coreId: number;       // 0..19
  cluster: number;      // 0..3
  percent: number;      // 0.0 .. 100.0
  freqGhz: number;      // 2.4 .. 3.2
  tempC: number;        // 35.0 .. 85.0
}

export interface PhysicalMemoryAllocation {
  soberanaMib: number;   // 32768
  reservadoMib: number;  // 49152
  disponibleMib: number; // 42024
  techoTotalMib: number; // 123944 (~121 GiB [MEASURED])
}

export interface GpuBlackwellTelemetry {
  computePercent: number;  // 23.4
  vramUsedBytes: number;   // 25878249472 (~24.1 GiB)
  vramTotalBytes: number;  // 103079215104 (96.0 GiB)
  powerWatts: number;      // 68.5
  powerCeilingWatts: number; // 142.0
  tempC: number;           // 44.8
}

export type GateKey = 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G' | 'H' | 'I';

export interface MicroVmGate {
  key: GateKey;
  name: string;           // 'Boot Integrity', 'Memory Fence', etc.
  status: 'nominal' | 'warning' | 'tripped';
  tripReason?: string;
  trippedAtMonoMs?: number;
}

export interface PbxLease {
  ext: number;            // 300..699
  agentSlug: string;      // 'agent-code-01', 'sub-audit-02'
  role: 'operator' | 'auditor' | 'worker' | 'monitor';
  state: 'on_hook' | 'ringing' | 'connected' | 'on_hold' | 'barged';
  epoch: number;
}

export interface ForensicRecordState {
  sessionId: string;
  targetXid: string;
  sinceMonoMs: number;
  merkleRoot: string;
  verdict: 'NOMINAL' | 'DEGRADED' | 'HALTED';
}
```

### 6.2 Reactive State Model (Svelte 5 Runes)
The component strictly uses runes. Zero legacy stores:

```typescript
<script lang="ts">
  import { untrack } from 'svelte';
  import { LIENZO_W, LIENZO_H, BARRA_H } from '../geometria';
  import type { CoreLoad, PhysicalMemoryAllocation, GpuBlackwellTelemetry, MicroVmGate, PbxLease, ForensicRecordState } from '../types/hypervisor';

  // Props
  let {
    standalone = false,
    onGateTrip = (gate: string) => {},
    onEmergencyHalt = () => {}
  } = $props<{
    standalone?: boolean;
    onGateTrip?: (gate: string) => void;
    onEmergencyHalt?: () => void;
  }>();

  // Reactive State Runes
  let cores = $state<CoreLoad[]>([]);
  let ram = $state<PhysicalMemoryAllocation>({ soberanaMib: 32768, reservadoMib: 49152, disponibleMib: 42024, techoTotalMib: 123944 });
  let gpu = $state<GpuBlackwellTelemetry>({ computePercent: 23.4, vramUsedBytes: 25878249472, vramTotalBytes: 103079215104, powerWatts: 68.5, powerCeilingWatts: 142.0, tempC: 44.8 });
  let gates = $state<MicroVmGate[]>([]);
  let pbxLeases = $state<PbxLease[]>([]);
  let forensic = $state<ForensicRecordState>({ sessionId: 'sess-92a10e4b', targetXid: '0x0400000a', sinceMonoMs: 14820, merkleRoot: '7ad7742694779a120383be30a8092c41e0f50ab5def02fc1df7d762a2427df5f', verdict: 'NOMINAL' });

  // 1.5s Hold-to-Confirm Abort State
  let abortHolding = $state(false);
  let abortHoldProgress = $state(0);
  let abortTimer = $state<number | null>(null);

  // Derived Values
  let aggregateCpuPercent = $derived(
    cores.length > 0 ? (cores.reduce((sum, c) => sum + c.percent, 0) / cores.length).toFixed(1) : '0.0'
  );

  let trippedGatesCount = $derived(
    gates.filter(g => g.status === 'tripped').length
  );
</script>
```

### 6.3 Untracked Mount Integration
Lifecycle initialization must wrap mutations in `untrack()` to prevent cyclical reactive loops in WebKitGTK:
```typescript
$effect(() => {
  untrack(() => {
    inicializarTelemetryFixtures();
  });
});
```

---

## 7. Backend Contract & IPC Wiring

### 7.1 Wails v2 Go Bridge (`cockpit/app.go`)
The Wails application exposes Go runtime bindings for hardware telemetry streaming and isolation trips:
- `app.GetHostTelemetry()`: Returns the aggregate 20-core ARM status, RAM segment split, and GB10 GPU metrics.
- `app.GetMicroVmGates()`: Returns the status array for Gates A–I and CDP security flags.
- `app.TripMicroVmGate(gateKey: string, reason: string)`: Dispatches isolation trip signal (`RC_PARADA = 3`).
- `app.GetPbxLeases()`: Returns extension leases 300..699.

### 7.2 UDS Stream Decoupling
High-frequency telemetry (60 Hz frames, microsecond FIFO commits) connects over `/run/srfd/srfd.sock` using `SO_PEERCRED`. The Svelte component throttles reactive re-renders to $\le 10\text{ Hz}$ to avoid DOM thrashing in WebKitGTK while maintaining update propagation latency $\le 100\text{ ms}$ [CITED].

---

## 8. 9-State Completeness Matrix for Interactive Controls

| State | Visual Manifestation | Trigger / Transition | Recovery Action |
| :--- | :--- | :--- | :--- |
| **1. Default** | Surface `#0E131F`, 1px border `#222D42`, text `#F4F6FC`. | Nominal baseline state. | N/A |
| **2. Hover** | Background shifts to `#161D2E`, border to `#334155` ($t \le 50\text{ ms}$). | `pointerenter` on card or lease row. | Reverts on `pointerleave`. |
| **3. Active** | Inset boundary `#00E5FF`, surface `#1C263B`. | `pointerdown` on selector or gate filter. | Reverts on `pointerup`. |
| **4. Focus** | Solid 2px `#00E5FF` outline with 2px offset. | Keyboard Tab navigation (`:focus-visible`). | Clears on `blur`. |
| **5. Disabled** | `opacity: 0.40`, `pointer-events: none`, `aria-disabled="true"`. | Extension lease locked or telemetry offline. | Automatic on lease release. |
| **6. Loading** | Wireframe skeleton with exact height & width matching resolved card. | Initial UDS handshake / data fetching. | Resolved on first frame ($t \le 100\text{ ms}$). |
| **7. Empty** | Dashed 1px border `#222D42`, technical label `"NO ACTIVE LEASES"`. | Zero capsules active in extensions 300..699. | Populated when capsule dials in. |
| **8. Error** | Border `#FF3355`, background `#2D0A14`, alert icon `▲`, message. | UDS disconnect, socket error, or gate trip. | Shows actionable `[RETRY]` button ($k < 3$). |
| **9. Recovering**| Subtle pulse on border, status label `"RECONNECTING (1/3)"`. | User triggers `[RETRY]` or auto-reconnect kicks in. | Returns to Default on success. |

### Emergency Abort 1.5s Hold-to-Confirm Contract
1. `startAbortHold()`: Triggered on `pointerdown` on `.btn-trip-isolation`. Sets `abortHolding = true`. Starts 100ms interval incrementing `abortHoldProgress` by $6.67\%$ per tick ($1500\text{ ms}$ total).
2. `cancelAbortHold()`: Triggered on `pointerup`, `pointerleave`, or `pointercancel`. If progress $< 100\%$, clears timer and resets `abortHoldProgress = 0`.
3. `triggerEmergencyAbort()`: Called when progress reaches $100\%$. Dispatches `RC_PARADA = 3` to `app.TripMicroVmGate('ALL', 'MANUAL_OPERATOR_ABORT')`.

---

## 9. Deterministic Local Fixtures

Claude Design can utilize these deterministic JSON fixtures for offline component rendering:

```json
{
  "host": {
    "kernel": "Linux aarch64 6.17.0-1018-nvidia",
    "graceCores": [
      { "coreId": 0, "cluster": 0, "percent": 18.2, "freqGhz": 3.1, "tempC": 42.1 },
      { "coreId": 1, "cluster": 0, "percent": 24.5, "freqGhz": 3.1, "tempC": 43.0 },
      { "coreId": 2, "cluster": 0, "percent": 12.0, "freqGhz": 2.8, "tempC": 41.5 },
      { "coreId": 3, "cluster": 0, "percent": 31.4, "freqGhz": 3.2, "tempC": 44.2 }
    ],
    "ram": {
      "soberanaMib": 32768,
      "reservadoMib": 49152,
      "disponibleMib": 42024,
      "techoTotalMib": 123944
    },
    "gpu": {
      "computePercent": 23.4,
      "vramUsedBytes": 25878249472,
      "vramTotalBytes": 103079215104,
      "powerWatts": 68.5,
      "powerCeilingWatts": 142.0,
      "tempC": 44.8
    }
  },
  "microVmGates": [
    { "key": "A", "name": "Boot Integrity", "status": "nominal" },
    { "key": "B", "name": "Device Passthrough", "status": "nominal" },
    { "key": "C", "name": "Memory Isolation", "status": "nominal" },
    { "key": "D", "name": "Network Egress Cage", "status": "nominal" },
    { "key": "E", "name": "Seccomp Filter", "status": "nominal" },
    { "key": "F", "name": "Cgroup Limits", "status": "nominal" },
    { "key": "G", "name": "Shared Memory Fence", "status": "nominal" },
    { "key": "H", "name": "UDS Peercred Auth", "status": "nominal" },
    { "key": "I", "name": "Forensic Audit Tap", "status": "nominal" }
  ],
  "pbxLeases": [
    { "ext": 300, "agentSlug": "agent-orchestrator-main", "role": "operator", "state": "connected", "epoch": 142 },
    { "ext": 301, "agentSlug": "sub-audit-100p", "role": "auditor", "state": "connected", "epoch": 142 },
    { "ext": 302, "agentSlug": "sub-worker-packager", "role": "worker", "state": "ringing", "epoch": 143 },
    { "ext": 303, "agentSlug": "sub-gate-sentry", "role": "monitor", "state": "on_hold", "epoch": 140 }
  ]
}
```

---

## 10. Verification & Acceptance Checklist

To pass the gate, Claude Design's synthesized component must satisfy every acceptance criterion:

- [ ] **CLS Zero Budget**: $\text{CLS} = 0.000$ strictly preserved across all states [TARGET].
- [ ] **Svelte 5 Runes Exclusivity**: Zero imports from `svelte/store`. All state expressed via `$state`, `$derived`, `$props`, `$effect`.
- [ ] **Macroblock Alignment**: $1264 \times 1024\text{ px}$ canvas coordinate boundaries with zero hardcoded literals; imports `LIENZO_W`, `LIENZO_H`, `BARRA_H` from `../geometria`.
- [ ] **Self-Contained Styling**: Dedicated `<style>` block containing complete CSS rules for the 12-column Bento grid, cards, telemetry meters, and buttons.
- [ ] **1.5s Hold Gate**: Emergency isolation trip dispatches signal only after a continuous 1500ms pointer hold.
- [ ] **9-State TEA Matrix**: All 9 states defined with non-absorbing error recovery ($k < 3$).
- [ ] **TypeScript Clean Build**: `cd cockpit/frontend && npm run build` exits with code 0 [TARGET].
- [ ] **Vitest Test Pass**: `cd cockpit/frontend && npm test` passes all tests with 0 failures [TARGET].
