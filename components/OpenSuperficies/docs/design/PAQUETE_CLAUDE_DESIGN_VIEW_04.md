# MASTER CONTEXT PACKAGE: OPENSUPERFICIES VIEW-04 (CLAUDE DESIGN)

<!--
  AUTHORITATIVE IMPLEMENTATION SPECIFICATION FOR CLAUDE DESIGN
  Target View: VIEW-04 (Multi-Screen Virtual Workspace Selector & Slot Relocation Matrix)
  Target Component: /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/workspace/WorkspaceMatrix.svelte
  Supporting Subsystems: /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/stack/pantallas.ts, fenwick.ts, PilaMultislot.svelte, geometria.ts
  Architecture: Svelte 5 Runes ($state, $derived, $props, $effect, untrack), Wails v2 / WebKitGTK 4.1, Pure Scoped CSS
  Operating Doctrine: /home/OPERATOR/Vídeos/OpenDesign/AI_AGENT_OPERATING_DOCTRINE_OPENDESIGN.md §13 (INVAR-11)
  Host Substrate: Linux aarch64, NVIDIA GB10 (20 Grace ARM cores, 121 GiB RAM, Kernel 6.17.0-1018-nvidia) [MEASURED]
  Runtime Enclosure: newton-shell K-6 (Perfil: Obrero, Caged: true, Newton Frontera K-6) [MEASURED]
-->

- **Document Identifier**: `PAQUETE-CLAUDE-DESIGN-VIEW-04-FINAL`
- **Target Role**: Claude Design (Claude Sonnet 3.7 / Claude Code)
- **Target Artifact**: `cockpit/frontend/src/lib/workspace/WorkspaceMatrix.svelte`
- **Specification**: `pipeline/VIEW_04_PACKET.md`
- **Audit Reference**: `pipeline/INFORME_AUDITORIA_PREFLIGHT_VIEW_04.md`
- **Visual Truth Export**: `pipeline/stitch_export_view_04/view4.md`
- **Visual Screenshot**: `evidencia/media_1790080876067_view_04_stitch.png`
- **CLS Budget**: $\text{CLS} = 0.000$ strictly enforced [TARGET]
- **Latency Budget**: Tactile feedback $\le 100\text{ ms}$ [CITED]; screen switch latency $< 40\text{ ms}$ [CITED]

---

## 1. Executive Briefing & View Identity

### Operational Objective ($\le 50$ Words)
Provide supervisory operators and autonomous agents with low-latency visual custody, workspace provisioning, and dynamic capsule slot relocation across multi-screen environments (`p1`, `p2`, `p3`), enforcing $O(\log N)$ Fenwick offset indexing, permanent DOM mounting to eliminate the 16.2s reconnection penalty [MEASURED], instant screen switching $\le 40\text{ ms}$ [CITED], and zero layout shift ($\text{CLS} = 0.000$ [TARGET]).

### Latency Bounds & Frame Budgets
- **Tactile Control Feedback**: $\le 100\text{ ms}$ [CITED] from pointer interaction or keyboard actuation to DOM reaction.
- **Screen Switching Latency**: $< 40\text{ ms}$ [CITED] measured transition (instant display toggle without animated layout reflow).
- **Hold-to-Confirm Duration**: Exactly $1500\text{ ms}$ continuous actuation with radial progress animation for guarded screen closure (`INV-PANTALLA-03`). Completely bypassed under `prefers-reduced-motion: reduce`.
- **Fenwick Re-Indexing Overhead**: $O(k \log N)$ with $k$ modified heights via `arbol.sincronizar()` ($\le 1\text{ ms}$ execution).
- **Cumulative Layout Shift**: Absolute zero layout shift ($\text{CLS} = 0.000$ [TARGET]) strictly enforced across all 8 data states.

### Division of Labor (OpenDesign Doctrine §13 / INVAR-11)
Under OpenDesign Operating Doctrine §13, strict separation of concerns is maintained across the pipeline:
1. **Google Stitch**: Synthesized the visual layout, typography, and Bento matrix export (`view4.md` / `media_1790080876067_view_04_stitch.png`).
2. **Antigravity 2**: Serves strictly as the Context Courier, Mechanical Auditor, and Verifier ("El Repartidor de Paquetes"). It audits the Stitch prototype against the 100-point rubric, compiles this master implementation package, and constructs the builder prompt. It is strictly forbidden from authoring production Svelte components.
3. **Claude Design (Claude Sonnet 3.7 / Claude Code)**: The sole authorized builder responsible for synthesizing, styling, and verifying the production Svelte 5 component (`WorkspaceMatrix.svelte`) with 100% visual fidelity to the Stitch export.

---

## 2. Audit Findings & Visual Correction Delta

The pre-flight audit in `pipeline/INFORME_AUDITORIA_PREFLIGHT_VIEW_04.md` ratified that `view4.md` satisfies all 8 absolute blockers ($100/100$ score, `APPROVED`). However, Claude Design must apply four mandatory architectural remediations (DEF-01 to DEF-04):

| Finding ID | Stitch Export Observation (`view4.md`) | Required Remediation in Svelte 5 Component | Target Impact |
| :--- | :--- | :--- | :--- |
| **DEF-01** | Uses Tailwind CDN classes (e.g. `bg-surface-base`, `font-data`, `text-micro-data`, `text-action-primary`) and injected M3 residuals (`surface-tint`, `inverse-surface`). | **Mandatory Scoped CSS**: The Vite 5 build environment does not bundle an external Tailwind CSS runtime. The component **MUST** declare a complete, self-contained `<style>` block encompassing the root frame, screen tab bar, card grid, inspector tables, and action footer. Zero reliance on uncompiled Tailwind classes. Purgar any residual M3 tokens. | Prevents unstyled layout waterfall and missing font definitions. |
| **DEF-02** | Hardcoded pixel coordinates in sample HTML containers (`w-[800px]`, `w-[464px]`, `h-[920px]`, `h-[426px]`, `h-[410px]`). | **Single Source of Truth Geometry**: Must strictly import `{ LIENZO_W, LIENZO_H, BARRA_H } from '../geometria'` and `{ PANTALLA_PRIMERA, disposicion, estaOculta, herederaDe, cerrarPantalla, asignarPantalla } from '../stack/pantallas'`. Macroblock partitioning of $1024\text{ px}$: $48\text{ px}$ (Tabs) + $720\text{ px}$ (Grid) + $192\text{ px}$ (Matrix) + $64\text{ px}$ (Footer) $= 1024\text{ px}$ ($64\text{ mb}$). Zero magic numbers. | Framebuffer macroblock alignment ($W, H \equiv 0 \pmod{16}$) and single-point maintenance. |
| **DEF-03** | Inactive tabs, selects, and buttons apply `focus:outline-none` without alternative visible focus styling. | **Accessible Focus & Keyboard Navigation**: Must declare `:focus-visible { outline: 2px solid #00E5FF; outline-offset: 2px; }`. Implement roving `tabindex` across screen tabs (`role="tablist"` / `role="tab"`), `Alt+1`..`Alt+9` for direct screen jumping, `ArrowLeft`/`ArrowRight` for cycling, and `Ctrl+N` for screen provisioning. | Full WCAG 2.2 AA/AAA compliance and keyboard operation in remote X11/WebKitGTK sessions. |
| **DEF-04** | Live surface unmounting hazard on screen switch and JS alert simulation for screen closure. | **Permanent DOM Mounting & Invariant Enforcement**: Svelte `{#if}` is **STRICTLY PROHIBITED** for live capsule surface viewports. Offscreen capsules must use `display: none` (`estaOculta()`), preserving live WebSocket sessions and eliminating the 16.2s reconnect penalty [MEASURED]. Enforce `INV-PANTALLA-01..04`, Fenwick tree synchronization via `arbol.sincronizar()`, and 1.5s hold-to-confirm radial timer actuator with heir migration `herederaDe()`. | Zero connection drops, $O(\log N)$ telemetry accuracy, and safe destructive action arbitration. |

---

## 3. Normative Design Tokens (UniversalCockpitDesignSystem)

### 3.1 Semantic Color Palette
The component must strictly consume the Cyberpunk Obsidian palette from `DESIGN.md`. Zero arbitrary hex codes.

| Token Identifier | Hex Value | Role & Usage | Contrast vs Background |
| :--- | :--- | :--- | :--- |
| `--canvas-void` | `#07090E` | Deepest background void, thumbnail backdrop | Deepest host void |
| `--surface-base` | `#0E131F` | Root workspace frame, card body, inspector tables | $17.17:1$ vs text-primary (AAA) |
| `--surface-raised` | `#161D2E` | Screen tab bar, tile headers, sub-footer chrome | $15.56:1$ vs text-primary (AAA) |
| `--surface-overlay` | `#1C263B` | Interactive hover overlay, selected row background | Elevated interactive surface |
| `--border-subtle` | `#222D42` | Hairline dividers, panel boundaries, table borders | $3.2:1$ non-text contrast |
| `--border-strong` | `#334155` | Focused slot container, blueprint wireframe lines | $4.5:1$ non-text contrast |
| `--border-focus` | `#00E5FF` | Active screen tab underline, focus rings, BIT highlight | $12.95:1$ on dark (AAA) |
| `--action-primary` | `#00E5FF` | Active screen indicator, provision CTA, primary accents | Electric cyan accent (AAA) |
| `--action-hover` | `#33EBFF` | Hover state on provision CTA and interactive chips | Bright cyan highlight |
| `--action-destructive` | `#991B1B` | Close active screen actuator background | $7.69:1$ text contrast (AAA) |
| `--action-destructive-hover` | `#7F1D1D` | Close button hover and active state | Deep crimson highlight |
| `--status-healthy` | `#00E676` | Nominal state dot (`●`), SYNCED O(log N) badge | $10.07:1$ text contrast (AAA) |
| `--status-warning` | `#FFB000` | High VRAM warning (`▲ WARN`), Heir inheritance label | $9.17:1$ text contrast (AAA) |
| `--status-critical` | `#FF3355` | Destructive termination rule, error state code | $4.69:1$ text contrast (AA) |
| `--text-primary` | `#F4F6FC` | Screen names, capsule titles, high-emphasis text | Nominal text ($17.17:1$ AAA) |
| `--text-secondary` | `#AAB6C8` | Inactive screen tabs, offsets, table column headers | $8.19:1$ contrast (AAA) |
| `--text-disabled` | `#7F8DA3` | Inactive close button, spare slot text, watermarks | $4.8:1$ contrast (AA) |

### 3.2 Typographic Hierarchy & Font Specifications
- **Control Labels, Navigation, Headers**: `Inter`, sans-serif, 400 (regular) / 500 (medium) / 600 (semibold) / 700 (bold).
- **Telemetry, Metrics, Offsets, Code & Tree Data**: `JetBrains Mono`, monospace, configured strictly with:
  ```css
  font-family: 'JetBrains Mono', monospace;
  font-feature-settings: 'tnum' 1, 'zero' 1;
  ```
- **Typographic Scale**:
  - Micro-Data / Tags: `10px` / `14px` line-height, letter-spacing `0.03em`
  - Small Data / Table Cells: `11px` / `14px` line-height, letter-spacing `0.01em`
  - Data / Monospace Readouts: `12px` / `15.6px` line-height, letter-spacing `0em`
  - Control Label / Tab: `12px` / `15.6px` line-height, letter-spacing `0.02em`, font-weight `500`
  - Section Heading / Card Title: `14px` / `19.6px` line-height, font-weight `600`
  - Master Header / View Title: `16px` / `21.6px` line-height, font-weight `700`, uppercase

### 3.3 Pure Flat Discipline & Elevation Progression
- **Zero Drop-Shadows**: Prohibited (`box-shadow: none` except hairline `inset 0 1px 0 var(--border-subtle)`).
- **Zero Gradients**: No decorative linear/radial gradients (vector grid background uses minimal discrete dots).
- **Monotonic Elevation**: `canvas-void` (`#07090E`) $\to$ `surface-base` (`#0E131F`) $\to$ `surface-raised` (`#161D2E`) $\to$ `surface-overlay` (`#1C263B`).

---

## 4. Exact Geometry & 16px Macroblock Layout

### 4.1 Master Macroblock Partitioning
The canvas and its internal regions strictly snap to 16-pixel macroblocks ($W, H \equiv 0 \pmod{16}$):

| Region Identifier | Width (px) | Height (px) | Macroblocks ($16\text{ px}$) | Layout Role |
| :--- | --: | --: | :---: | :--- |
| **Master Canvas Frame** | 1264 | 1024 | $79 \times 64$ | Bounded active canvas (`LIENZO_W`, `LIENZO_H`) |
| **Zone 1: Screen Tab Bar** | 1264 | 48 | $79 \times 3$ | Top navigation, screen tabs, BIT telemetry chips |
| **Zone 2: Virtual Screen Card Grid** | 1264 | 720 | $79 \times 45$ | Dual/Triple virtual desktop thumbnail cards |
| **Zone 3: Capsule Reallocation Matrix**| 1264 | 192 | $79 \times 12$ | Relocation switchboard table and BIT inspector |
| **Zone 4: Operational Action Footer** | 1264 | 64 | $79 \times 4$ | Window mode toggle, provision CTA, close actuator |
| **Total Vertical Stack** | **1264** | **1024** | **$79 \times 64$** | **$48\text{ px} + 720\text{ px} + 192\text{ px} + 64\text{ px} = 1024\text{ px}$** |

*Note on Stitch layout adaptation*: The visual export in `view4.md` structured the middle area into an 800px left grid + 464px right inspector, totalling $920\text{ px}$ height between a 40px header and 64px footer ($40 + 920 + 64 = 1024\text{ px}$). Claude Design may implement either the canonical 4-band vertical stack ($48 + 720 + 192 + 64 = 1024\text{ px}$) or the split two-column master-inspector layout ($1264\text{ px}$ wide with $800\text{ px}$ grid and $464\text{ px}$ inspector, $40\text{ px}$ header, $64\text{ px}$ footer), provided that $W = 1264\text{ px}$ and $H = 1024\text{ px}$ are strictly preserved with $\text{CLS} = 0.000$.

### 4.2 Single Source of Truth Import Contract
Claude Design must import geometry and stack invariants strictly from the authoritative core:
```typescript
import { LIENZO_W, LIENZO_H, BARRA_H } from '../geometria';
import {
  PANTALLA_PRIMERA,
  disposicion,
  estaOculta,
  herederaDe,
  cerrarPantalla,
  asignarPantalla
} from '../stack/pantallas';
import type { Pantalla, ElementoDePila, ResultadoCierre } from '../stack/pantallas';
import { FenwickArbol } from '../stack/fenwick';
```

---

## 5. Audited Stitch HTML/CSS Reference Markup

The visual truth extracted and sanitized from `pipeline/stitch_export_view_04/view4.md` defines the operational modules:

### 5.1 Zone 1: Master Header & Screen Tab Bar
```html
<header class="header-bar">
  <div class="header-brand">
    <span class="view-tag">
      <span class="icon">grid_view</span> OPENSUPERFICIES // VIEW-04
    </span>
    <span class="divider"></span>
    <span class="chip-telemetry">
      <span class="dot-healthy">●</span> DENS: <strong class="val">3 CAPS / 3 SCR</strong>
    </span>
    <span class="chip-telemetry">
      <span class="dot-cyan">▲</span> TREE_H: <strong class="val-cyan">O(log 3) [4096px]</strong>
    </span>
  </div>
  <nav class="screen-tabs" role="tablist" aria-label="Virtual Screens">
    <button class="tab-item active" role="tab" aria-selected="true" tabindex="0">p1 DEV</button>
    <button class="tab-item" role="tab" aria-selected="false" tabindex="-1">p2 MONITOR</button>
    <button class="tab-item" role="tab" aria-selected="false" tabindex="-1">p3 STAGING</button>
    <button class="btn-provision-small">+ PROVISION</button>
  </nav>
  <div class="header-clock">
    <span class="dot-healthy">●</span> 14:38:09.112 UTC
  </div>
</header>
```

### 5.2 Zone 2: Virtual Screen Card Grid (`card_grid`)
```html
<div class="card-grid-container">
  <!-- Tile 1: p1 DEV [Active Focus] -->
  <div class="screen-card active-card">
    <div class="card-header">
      <div class="title"><span class="cyan-id">p1</span> / DEV-CONTAINER</div>
      <span class="badge-focus">ACTIVE FOCUS</span>
    </div>
    <div class="card-sub-metrics">
      <span>FENWICK: 0px..1024px</span>
      <span>LAYOUT: COL_DUAL</span>
      <span>RAM: 1482 MB</span>
    </div>
    <div class="slot-list">
      <!-- srf-ng-0 Capsule Slot -->
      <div class="slot-item">
        <div class="slot-header">
          <span><strong class="dot-healthy">●</strong> srf-ng-0 [L3-ISOLATED]</span>
          <span class="heir-badge">HEIR: p2</span>
        </div>
        <div class="slot-preview terminal-preview">
          <div>&gt; kernel::spawn_capsule(srf-ng-0, slot=0)</div>
          <div class="dim">&gt; [OK] fenwick_prefix_sum(0) == 0px</div>
        </div>
        <div class="slot-footer">
          <span>OFFSET: 0px (H: 1024)</span>
          <span class="reloc-pill">⋮⋮ RELOCATE</span>
        </div>
      </div>
      <!-- srf-ng-1 Capsule Slot -->
      <div class="slot-item">
        <div class="slot-header">
          <span><strong class="dot-healthy">●</strong> srf-ng-1 [DEV-REPL]</span>
          <span class="heir-badge">HEIR: p2</span>
        </div>
        <div class="slot-preview terminal-preview">
          <div class="amber">&gt; cargo watch --telemetry --port=9092</div>
          <div class="cyan">&gt; binary trees: prefix_eval(1) == 1024px</div>
        </div>
        <div class="slot-footer">
          <span>OFFSET: 1024px (H: 1024)</span>
          <span class="reloc-pill">⋮⋮ RELOCATE</span>
        </div>
      </div>
    </div>
  </div>

  <!-- Tile 2: p2 MONITOR [Background] -->
  <div class="screen-card background-card">
    <div class="card-header">
      <div class="title"><span>p2</span> / MONITOR_TELEMETRY</div>
      <span class="badge-slot-count">#1 CAP</span>
    </div>
    <div class="card-sub-metrics">
      <span>FENWICK: 1024px..2048px</span>
      <span>LAYOUT: TALL_1</span>
      <span>RAM: 512 MB</span>
    </div>
    <div class="slot-list">
      <div class="slot-item">
        <div class="slot-header">
          <span><strong class="dot-healthy">●</strong> srf-ng-2 [PROMETHEUS]</span>
          <span class="heir-badge">HEIR: p1</span>
        </div>
        <div class="slot-preview sparkline-preview">
          <div class="sparkline-bars">...</div>
        </div>
        <div class="slot-footer">
          <span>OFFSET: 2048px (H: 0px)</span>
          <span class="reloc-pill">⋮⋮ RELOCATE</span>
        </div>
      </div>
      <div class="slot-dropzone">
        <span>DRAG CAPSULE HERE TO RETARGET</span>
      </div>
    </div>
  </div>

  <!-- Tile 3: p3 STAGING [Blueprint Empty/CAD Vector State] -->
  <div class="screen-card blueprint-card">
    <div class="card-header">
      <div class="title"><span>p3</span> / STAGING_CAD_VECTOR</div>
      <span class="heir-badge">HEIR: p2</span>
    </div>
    <div class="blueprint-canvas-wrapper">
      <svg class="blueprint-schematic-svg" viewbox="0 0 760 300">
        <!-- Technical Vector Wiring Lines & Screen Nodes -->
      </svg>
    </div>
  </div>
</div>
```

### 5.3 Zone 3: Relocation & Topology Inspector
```html
<div class="inspector-panel">
  <!-- Sub-Module 1: Capsule Reassignment Switchboard -->
  <div class="switchboard-box">
    <div class="box-title">CAPSULE REASSIGNMENT SWITCHBOARD</div>
    <table class="switchboard-table">
      <thead>
        <tr><th>CAPSULE</th><th>SRC</th><th>DEST SEL</th><th>CPU%</th><th>RAM</th><th>HEIR</th></tr>
      </thead>
      <tbody>
        <tr>
          <td class="cyan font-bold">● srf-ng-0</td>
          <td>p1</td>
          <td>
            <select class="dest-select">
              <option selected>p1 (CUR)</option>
              <option>p2 [MON]</option>
              <option>p3 [STG]</option>
            </select>
          </td>
          <td>14.2%</td><td>920 MB</td><td class="amber font-bold">p2</td>
        </tr>
      </tbody>
    </table>
    <div class="switchboard-actions">
      <span>ISOLATION: L3 HARD-RING</span>
      <button class="btn-execute-reloc">EXECUTE IMMEDIATE RELOC</button>
    </div>
  </div>

  <!-- Sub-Module 2: Fenwick Binary Indexed Tree Inspector -->
  <div class="bit-inspector-box">
    <div class="box-title">FENWICK BINARY INDEXED TREE (BIT) // GEN 14</div>
    <div class="bit-nodes-list">
      <div class="bit-node">
        <span class="cyan font-bold">0x01</span> <span>srf-ng-0</span>
        <span>1024px</span> <span class="green font-bold">@ 0px</span> <span>[0..1024]</span>
      </div>
      <div class="bit-node">
        <span class="cyan font-bold">0x02</span> <span>srf-ng-1</span>
        <span>1024px</span> <span class="green font-bold">@ 1024px</span> <span>[1024..2048]</span>
      </div>
      <div class="bit-node">
        <span class="cyan font-bold">0x03</span> <span>srf-ng-2</span>
        <span>0px</span> <span class="green font-bold">@ 2048px</span> <span>[2048..2048]</span>
      </div>
    </div>
  </div>

  <!-- Sub-Module 3: Heir Migration Policy (INV-PANTALLA-04) -->
  <div class="heir-policy-box">
    <div class="box-title">HEIR SCREEN MIGRATION POLICY (INV-PANTALLA-04)</div>
    <div class="policy-rule"><span>IF [p1] TERMINATES</span> → <span class="heir-target">p2 [MONITOR]</span></div>
    <div class="policy-rule"><span>IF [p2] TERMINATES</span> → <span class="heir-target">p1 [DEV]</span></div>
    <div class="policy-rule"><span>IF [p3] TERMINATES</span> → <span class="heir-target">p2 [MONITOR]</span></div>
  </div>
</div>
```

### 5.4 Zone 4: Operational Action Footer
```html
<footer class="footer-action-bar">
  <div class="window-mode-group">
    <span class="mode-label">WINDOW MODE:</span>
    <div class="mode-segmented-control">
      <button class="mode-btn">tile_1_6</button>
      <button class="mode-btn active">column_1_3_dual</button>
      <button class="mode-btn">column_1_3_tall</button>
    </div>
    <span class="badge-locked">● TOPOLOGY LOCKED</span>
  </div>
  <div class="telemetry-group">
    <span>ORCHESTRATOR: SYS-NODE-04</span>
    <span>VRAM UTIL: 4.10 / 16.0 GB</span>
    <span>JITTER: ±0.002ms</span>
  </div>
  <div class="action-buttons-group">
    <button class="btn-provision-primary">+ PROVISION SCREEN</button>
    <button class="btn-close-hold" id="close-screen-btn">
      <span class="icon">cancel</span>
      <span>CLOSE ACTIVE SCREEN</span>
      <div class="radial-timer">
        <svg class="radial-svg" viewbox="0 0 32 32">
          <circle cx="16" cy="16" r="13" fill="none" stroke="#7F1D1D" stroke-width="4"></circle>
          <circle cx="16" cy="16" r="13" fill="none" stroke="#F4F6FC" stroke-width="4"
                  stroke-dasharray="81.68" stroke-dashoffset="81.68" class="radial-hold-circle"></circle>
        </svg>
      </div>
      <span class="hold-label">(1.5s)</span>
    </button>
  </div>
</footer>
```

---

## 6. Typed Component Architecture & Svelte 5 Runes

### 6.1 Reactive State Definition (`WorkspaceMatrix.svelte`)
```typescript
<script lang="ts">
  import { untrack } from 'svelte';
  import { LIENZO_W, LIENZO_H, BARRA_H } from '../geometria';
  import {
    PANTALLA_PRIMERA,
    disposicion,
    estaOculta,
    herederaDe,
    cerrarPantalla,
    asignarPantalla,
    alturasDeItems
  } from '../stack/pantallas';
  import type { Pantalla, ElementoDePila, ResultadoCierre } from '../stack/pantallas';
  import { FenwickArbol } from '../stack/fenwick';
  import type { WindowMode } from '../types/hypervisor';

  export interface CapsulaWorkspace extends ElementoDePila {
    id: string;
    title: string;
    pantalla: string;
    isolation_tier: 'DOCKER_L2' | 'PTY_JAULA' | 'KVM_HARDWARE';
    plegada?: boolean;
    health_status: 'HEALTHY' | 'WARNING' | 'CRITICAL';
    telemetry: {
      cpu_pct: number;
      memory_mb: number;
    };
  }

  interface Props {
    pantallasIniciales?: Pantalla[];
    capsulasIniciales?: CapsulaWorkspace[];
    modoInicial?: WindowMode;
  }

  let {
    pantallasIniciales = [
      { id: 'p1', nombre: 'DEV' },
      { id: 'p2', nombre: 'MONITOR' },
      { id: 'p3', nombre: 'STAGING' }
    ],
    capsulasIniciales = [
      { id: 'srf-ng-0', title: 'Perplexity Desktop', pantalla: 'p1', isolation_tier: 'DOCKER_L2', health_status: 'HEALTHY', telemetry: { cpu_pct: 14.2, memory_mb: 920 } },
      { id: 'srf-ng-1', title: 'Claude Code CLI', pantalla: 'p1', isolation_tier: 'PTY_JAULA', health_status: 'HEALTHY', telemetry: { cpu_pct: 8.9, memory_mb: 562 } },
      { id: 'srf-ng-2', title: 'Hardware Isolation Gauges', pantalla: 'p2', isolation_tier: 'KVM_HARDWARE', health_status: 'HEALTHY', telemetry: { cpu_pct: 2.1, memory_mb: 512 } }
    ],
    modoInicial = 'column_1_3_dual'
  }: Props = $props();

  // Reactive State via Svelte 5 Runes
  let pantallas = $state<Pantalla[]>(pantallasIniciales);
  let capsulas = $state<CapsulaWorkspace[]>(capsulasIniciales);
  let pantallaActiva = $state<string>('p1');
  let modoVentana = $state<WindowMode>(modoInicial);
  let holdProgreso = $state<number>(0);
  let holdTimer: ReturnType<typeof setTimeout> | null = null;
  let holdInterval: ReturnType<typeof setInterval> | null = null;

  // Fenwick Binary Indexed Tree Instance
  const arbol = FenwickArbol.desdeAlturas([]);
  let generacion = $state(0);

  // Derived Values
  const disp = $derived(disposicion(modoVentana));
  const puedeCerrar = $derived(pantallas.length > 1);
  const herederaActiva = $derived.by(() => {
    try {
      return herederaDe(pantallas, pantallaActiva);
    } catch {
      return PANTALLA_PRIMERA;
    }
  });

  // Re-synchronize Fenwick Tree upon screen or capsule mutations
  $effect.pre(() => {
    const ocultas = capsulas.map((c) => estaOculta(pantallas, c, pantallaActiva));
    arbol.sincronizar(alturasDeItems(modoVentana, ocultas));
    generacion = arbol.generacion;
  });

  // Actions
  function cambiarPantalla(id: string) {
    if (pantallas.some((p) => p.id === id)) {
      pantallaActiva = id;
    }
  }

  function reasignarCapsula(capsulaId: string, destinoPantalla: string) {
    capsulas = asignarPantalla(pantallas, capsulas, capsulaId, destinoPantalla);
  }

  function provisionarPantalla() {
    const siguienteNum = pantallas.length + 1;
    const nuevoId = `p${siguienteNum}`;
    pantallas = [...pantallas, { id: nuevoId, nombre: `PROVISION_${siguienteNum}` }];
    pantallaActiva = nuevoId;
  }

  function ejecutarCierrePantalla() {
    if (!puedeCerrar) return;
    const res = cerrarPantalla(pantallas, capsulas, pantallaActiva);
    if (res.ok) {
      pantallas = res.pantallas;
      capsulas = res.elementos;
      pantallaActiva = res.heredera;
    }
  }

  function iniciarHoldCierre() {
    if (!puedeCerrar) return;
    holdProgreso = 0;
    const intervaloMs = 30;
    const paso = intervaloMs / 1500;
    holdInterval = setInterval(() => {
      holdProgreso = Math.min(1, holdProgreso + paso);
    }, intervaloMs);
    holdTimer = setTimeout(() => {
      cancelarHoldCierre();
      ejecutarCierrePantalla();
    }, 1500);
  }

  function cancelarHoldCierre() {
    if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; }
    if (holdInterval) { clearInterval(holdInterval); holdInterval = null; }
    holdProgreso = 0;
  }
</script>
```

---

## 7. Fenwick Prefix-Tree & Screen Lifecycle Invariants

The underlying multi-screen substrate is governed by four strict mechanical invariants:

### INV-PANTALLA-01: Permanent DOM Mounting
When the operator or orchestrator switches the active screen (`p1` $\to$ `p2`), inactive screen cards and capsules are set to `display: none` (`estaOculta()`). The live surface (e.g. Xpra iframe or PTY session) is **NEVER** unmounted from the DOM. This preserves WebSocket streaming connections and eliminates the 16.2s reconnection penalty [MEASURED].

### INV-PANTALLA-02: Fallback to First Screen
Any capsule slot whose `pantalla` attribute is missing, undefined, or points to an unregistered screen identifier is deterministically bound to `p1` (`PANTALLA_PRIMERA`, `pantallaEfectiva()`).

### INV-PANTALLA-03: Minimum One Screen Floor
The workspace cannot drop below 1 registered screen (`pantallas.length >= 1`). The close actuator button is strictly disabled (`aria-disabled="true"`, opacity 0.40, pointer events suppressed) whenever `pantallas.length === 1`. Attempting to invoke `cerrarPantalla()` returns `{ ok: false, motivo: 'ultima_pantalla' }`.

### INV-PANTALLA-04: Deterministic Heir Transfer
Closing a virtual screen atomically reassigns all hosted capsules to its designated heir (`herederaDe()`), determined as the previous screen index $i-1$, or next index $i+1$ if $i=0$. Zero capsules are destroyed or orphaned during screen termination.

### Fenwick Binary Indexed Tree Complexity ($O(\log N)$)
The `FenwickArbol` indexes card heights and prefix sums in $O(\log N)$ operations:
- `offsetDe(i)`: Computes vertical scroll offset in $O(\log N)$.
- `indicePorOffset(y)`: Locates target capsule at offset $y$ in $O(\log N)$.
- `fijar(i, h)` / `sincronizar(alturas)`: Updates delta heights in $O(k \log N)$ operations without rebuilding the tree.

---

## 8. 8-State Completeness Matrix

| State Index | State Designation | Visual Treatment & CSS Tokens | Interactive Behavior & Recovery |
| :---: | :--- | :--- | :--- |
| **1** | **Default (Nominal Active)** | Active card highlighted with 2px cyan border (`#00E5FF`); live capsule slots displayed; status healthy indicators (`●` `#00E676`). | Full interactive pointer and keyboard custody; instant screen switching $\le 40\text{ ms}$. |
| **2** | **Background (Inactive Screen)** | Inactive screen card desaturated (`opacity: 0.75`); member capsules hidden via `display: none` (INV-PANTALLA-01); telemetry chips static. | Clicking tab or card switches active focus; DOM instances remain permanently mounted. |
| **3** | **Orphaned-Migrating** | Dashed warning border (`#FFB000`); banner chip `▲ MIGRATING -> pX`; relocation vectors active. | Automatic atomic resolution via `pantallaEfectiva()` or `herederaDe()`; non-blocking. |
| **4** | **Empty-Blueprint** | Technical CAD blueprint wireframe with 45° crosshatch grid; prompt `"EMPTY VIRTUAL SCREEN — NO CAPSULES BOUND"`. | Actionable CTA button: `"ATTACH CAPSULE"` or `"RELOCATE CAPSULE HERE"` to assign slot. |
| **5** | **Heir-Reassigned** | Transient success border (`#00E5FF`); badge `✓ HEIR COMMITTED`; animated migration arrow settles. | Smoothly recalculates Fenwick tree in $O(k \log N)$ time with $\text{CLS} = 0.000$. |
| **6** | **Loading** | Pre-allocated skeleton placeholders matching exact bounding geometries ($384 \times 224\text{ px}$). | Suppresses interaction until tree re-index resolves; zero layout shift. |
| **7** | **Error** | Critical fault banner (`■ CRIT: INVALID_SCREEN_TARGET`); crimson border (`#FF3355`). | Non-absorbing recovery trigger (`Reset to p1`, `Rebuild Tree Index`); keeps workspace operable. |
| **8** | **Disabled (Closure Inhibited)**| Close button with `{text-disabled}` (`#7F8DA3`), 0.40 opacity, `aria-disabled="true"`, radial timer disabled. | Tooltip explains `"INV-PANTALLA-03: Minimum 1 screen required"`; provisioning re-enables actuator. |

---

## 9. Deterministic Local Fixtures

```json
{
  "view_id": "VIEW-04",
  "view_name": "Multi-Screen Virtual Workspace Selector & Slot Relocation Matrix",
  "timestamp_utc": "2026-09-22T14:20:00Z",
  "active_screen_id": "p1",
  "window_mode": "column_1_3_dual",
  "screens": [
    { "id": "p1", "nombre": "DEV", "capsules": ["srf-ng-0", "srf-ng-1"], "is_active": true, "can_close": true, "heir_id": "p2" },
    { "id": "p2", "nombre": "MONITOR", "capsules": ["srf-ng-2"], "is_active": false, "can_close": true, "heir_id": "p1" },
    { "id": "p3", "nombre": "STAGING", "capsules": [], "is_active": false, "can_close": true, "heir_id": "p2" }
  ],
  "capsules": [
    {
      "id": "srf-ng-0",
      "title": "Perplexity Desktop",
      "pantalla": "p1",
      "isolation_tier": "DOCKER_L2",
      "plegada": false,
      "health_status": "HEALTHY",
      "ports": { "cdp": 9220, "xpra": 10020 },
      "telemetry": { "cpu_pct": 14.2, "memory_mb": 920 }
    },
    {
      "id": "srf-ng-1",
      "title": "Claude Code CLI",
      "pantalla": "p1",
      "isolation_tier": "PTY_JAULA",
      "plegada": false,
      "health_status": "HEALTHY",
      "ports": { "cdp": null, "xpra": 10021 },
      "telemetry": { "cpu_pct": 8.9, "memory_mb": 562 }
    },
    {
      "id": "srf-ng-2",
      "title": "Hardware Isolation Gauges",
      "pantalla": "p2",
      "isolation_tier": "KVM_HARDWARE",
      "plegada": false,
      "health_status": "HEALTHY",
      "ports": { "cdp": 9222, "xpra": 10022 },
      "telemetry": { "cpu_pct": 2.1, "memory_mb": 512 }
    }
  ],
  "fenwick_index": {
    "longitud": 3,
    "generacion": 14,
    "total_height_px": 2048,
    "ultimo_coste": 2,
    "cards": [
      { "id": "srf-ng-0", "altura": 1024, "offset": 0, "visible": true },
      { "id": "srf-ng-1", "altura": 1024, "offset": 1024, "visible": true },
      { "id": "srf-ng-2", "altura": 0, "offset": 2048, "visible": false }
    ]
  },
  "window_modes_supported": [
    { "mode": "tile_1_6", "label": "1/6 Tile (1 Card)", "canvas_h": 1024 },
    { "mode": "column_1_3_dual", "label": "1/3 Dual (2 Cards)", "canvas_h": 1024, "bar_h": 40 },
    { "mode": "column_1_3_tall", "label": "1/3 Tall (1 Tall Card)", "canvas_h": 2080 }
  ]
}
```

---

## 10. Verification & Acceptance Checklist

To achieve full verification and handover clearance, Claude Design must satisfy the following criteria:

- [ ] **Macroblock Geometry Compliance**: Root canvas width is exactly $1264\text{ px}$ and height is exactly $1024\text{ px}$ ($W, H \equiv 0 \pmod{16}$).
- [ ] **Zero Cumulative Layout Shift**: Screen tab switching, capsule reassignments, and window mode toggles yield $\text{CLS} = 0.000$ [TARGET].
- [ ] **Permanent DOM Mount Invariant (INV-PANTALLA-01)**: Live surface containers are hidden via `display: none` (`estaOculta()`), zero unmounting occurs on screen switch.
- [ ] **Screen Invariants (INV-PANTALLA-02..04)**: Unknown screens fallback to `p1`; last screen cannot be closed; screen closure atomically migrates capsules to `herederaDe()`.
- [ ] **Fenwick Tree Synchronization**: Card offsets and prefix heights synchronize via `arbol.sincronizar()` in $O(\log N)$ time.
- [ ] **Hold-to-Confirm Actuator**: Guarded screen closure button enforces $1500\text{ ms}$ continuous actuation with radial progress animation, bypassable under `prefers-reduced-motion`.
- [ ] **Self-Contained Scoped CSS**: Zero runtime dependencies on `cdn.tailwindcss.com`; styles declared in `<style>` block consuming Cyberpunk Obsidian tokens.
- [ ] **Svelte 5 Runes Exclusivity**: Reactive state declared exclusively with `$state`, `$derived`, `$props`, `$effect`, and `untrack`. Zero Svelte 4 stores.
- [ ] **WebKitGTK 4.1 Deadlock Immunity**: No duplicate WebGL contexts instantiated; CAD wireframe rendered in pure SVG; terminal previews avoid `<canvas>`.
- [ ] **Keyboard & Focus Accessibility**: Focus visible ring $\ge 2\text{ px}$ cyan (`#00E5FF`); roving `tabindex` on screen tabs; shortcuts `Alt+1`..`Alt+9` and `Ctrl+N` functional.
