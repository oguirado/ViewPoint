# MASTER CONTEXT PACKAGE: OPENSUPERFICIES VIEW-03 (CLAUDE DESIGN)

<!--
  AUTHORITATIVE IMPLEMENTATION SPECIFICATION FOR CLAUDE DESIGN
  Target View: VIEW-03 (Collapsible Terminal Drawer & PTY Agent Console)
  Target Component: /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte
  Supporting Subsystems: /home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/TerminalPanel.svelte, termguard.ts, wsstream.ts
  Architecture: Svelte 5 Runes ($state, $derived, $props, $effect, untrack), Wails v2 / WebKitGTK 4.1, xterm.js 5.5.0 DOM Renderer
  Operating Doctrine: /home/OPERATOR/Vídeos/OpenDesign/AI_AGENT_OPERATING_DOCTRINE_OPENDESIGN.md §13 (INVAR-11)
  Host Substrate: Linux aarch64, NVIDIA GB10 (20 Grace ARM cores, 121 GiB RAM, Kernel 6.17.0-1018-nvidia) [MEASURED]
  Runtime Enclosure: newton-shell K-6 (Perfil: Obrero, Caged: true, Newton Frontera K-6) [MEASURED]
-->

- **Document Identifier**: `PAQUETE-CLAUDE-DESIGN-VIEW-03-FINAL`
- **Target Role**: Claude Design (Claude Sonnet 3.7 / Claude Code)
- **Target Artifact**: `cockpit/frontend/src/lib/terminal/CajonAgentes.svelte`
- **Specification**: `pipeline/VIEW_03_PACKET.md`
- **Audit Reference**: `NN_PAQUETE_CONTEXTO_DESTILADO_STAGE4_VIEW_03.md`
- **Visual Truth Export**: `pipeline/stitch_export_view_03/view_03.html` (`pipeline/viewcode3.md`)
- **CLS Budget**: $\text{CLS} = 0.000$ strictly enforced [TARGET]
- **Latency Budget**: Tactile feedback $\le 100\text{ ms}$ [CITED]; PTY input dispatch $\le 5\text{ ms}$ [TARGET]

---

## 1. Executive Briefing & View Identity

### Operational Objective ($\le 50$ Words)
Provide the supervisory operator with deterministic real-time visual custody, interactive execution, and supervisory control over sandboxed CLI autonomous agents via a collapsible overlay terminal drawer anchored to the canvas bottom, ensuring tactile feedback $\le 100\text{ ms}$ [CITED], PTY dispatch latency $\le 5\text{ ms}$ [TARGET], and zero layout shift ($\text{CLS} = 0.000$ [TARGET]).

### Latency Bounds & Frame Budgets
- **Tactile Control Feedback**: $\le 100\text{ ms}$ [CITED] from pointer interaction or keyboard actuation to DOM reaction.
- **PTY Input Dispatch Latency**: $\le 5\text{ ms}$ [TARGET] for keyboard entry transmission over local binary WebSocket.
- **Pointer Hover Micro-Transitions**: $\le 50\text{ ms}$ [CITED] for tab switching visual feedback.
- **Drawer Height Transition**: Exactly $160\text{ ms}$ with timing function `cubic-bezier(0.4, 0, 0.2, 1)` [MEASURED]; completely disabled under `prefers-reduced-motion: reduce`.
- **Micro-Batched Output Streaming**: Writes throttled to 1 batch per animation frame ($\approx 16.6\text{ ms}$) with backpressure control (`LOTE_MAX_BYTES = 256 KiB` [MEASURED]).
- **Cumulative Layout Shift**: Absolute zero layout shift ($\text{CLS} = 0.000$ [TARGET]) strictly enforced across all open, collapsed, tab-switching, and streaming states.

### Division of Labor (OpenDesign Doctrine §13 / INVAR-11)
Under OpenDesign Operating Doctrine §13, strict separation of concerns is maintained across the pipeline:
1. **Google Stitch**: Synthesized the visual layout, typographic hierarchy, and Bento styling export (`view_03.html` / `viewcode3.md`).
2. **Antigravity 2**: Serves strictly as the Context Courier, Mechanical Auditor, and Verifier ("El Repartidor de Paquetes"). It audits the Stitch prototype against the 100-point rubric, compiles this master implementation package, and constructs the builder prompt. It is strictly forbidden from authoring production Svelte components.
3. **Claude Design (Claude Sonnet 3.7 / Claude Code)**: The sole authorized builder responsible for synthesizing, styling, and verifying the production Svelte 5 component (`CajonAgentes.svelte` and supporting `TerminalPanel.svelte`) with 100% visual fidelity to the Stitch export.

---

## 2. Audit Findings & Visual Correction Delta

The pre-flight audit executed in `NN_PAQUETE_CONTEXTO_DESTILADO_STAGE4_VIEW_03.md` verified that the visual export satisfies all absolute structural boundaries. However, Claude Design must apply four mandatory architectural remediations:

| Finding ID | Stitch Export Observation (`viewcode3.md`) | Required Remediation in Svelte 5 Component | Target Impact |
| :--- | :--- | :--- | :--- |
| **DEF-01** | Uses Tailwind CDN utility classes (e.g. `w-[1264px]`, `h-8`, `bg-surface-base`, `font-data`) via `cdn.tailwindcss.com`. | **Mandatory Scoped CSS**: The Vite 5 build environment does not bundle an external Tailwind CSS runtime. The component **MUST** declare a complete, self-contained `<style>` block encompassing the drawer container, header bar, agent tabs, telemetry chips, terminal valley container, and prompt footer. Zero reliance on uncompiled Tailwind classes. | Prevents unstyled layout waterfall and missing font definitions. |
| **DEF-02** | Hardcoded pixel coordinates in sample HTML containers (`w-[1264px]`, `h-[240px]`, `h-[32px]`, `h-[176px]`, `h-[12px]`). | **Single Source of Truth Geometry**: Must strictly import `{ LIENZO_W, LIENZO_H, BARRA_H } from '../geometria'` and `{ ALTURA_ASA, ALTURA_CABECERA, ALTURA_CAJON, SCROLLBACK_MAX, PANELES_INTERACTIVOS_MAX } from './termguard'`. Zero magic coordinate numbers in root layout bindings. | Framebuffer macroblock alignment ($W, H \equiv 0 \pmod{16}$) and single-point maintenance. |
| **DEF-03** | Inactive tabs or collapsed state hidden using conditional DOM destruction patterns. | **Permanent DOM Mount Invariant**: Svelte `{#if}` is **STRICTLY PROHIBITED** for active terminal panels. Terminals must remain permanently mounted in the DOM (`visibility: hidden`, never `display: none` or unmounted). Drawer collapse and tab switching must only alter CSS `height`, `visibility`, and `aria-selected`/`data-visible`. | Preserves active WebSocket PTY streams, eliminates reconnection latency, retains the 2,000-line scrollback buffer, and prevents WebKitGTK compositor hangs. |
| **DEF-04** | Telemetry readouts (`1.2 ms`, `420/2000`, `● CONN`) rendered without tabular numeral constraints. | **Tabular Monospace & Container Pre-allocation**: Metrics must enforce `JetBrains Mono` with `"tnum" 1, "zero" 1` and explicit `ch`/`px` min-widths to guarantee $\text{CLS} = 0.000$ during 10Hz/60Hz streaming updates. | Prevents horizontal jitter and layout shifts during high-frequency PTY streaming. |

---

## 3. Normative Design Tokens (UniversalCockpitDesignSystem)

### 3.1 Semantic Color Palette
The component must strictly consume the Cyberpunk Obsidian palette from `DESIGN.md`. Zero arbitrary hex codes.

| Token Identifier | Hex Value | Role & Usage | Contrast vs Background |
| :--- | :--- | :--- | :--- |
| `--canvas-void` | `#07090E` | Root canvas void, central terminal valley background | Deepest host void |
| `--surface-base` | `#0E131F` | Root drawer background, active tab surface, prompt line | $17.16:1$ vs text-primary (AAA) |
| `--surface-raised` | `#161D2E` | Drawer header bar, quick action pills, elevated chrome | $15.56:1$ vs text-primary (AAA) |
| `--surface-overlay` | `#1C263B` | Inactive tab hover state, button hover overlay | Elevated interactive surface |
| `--border-subtle` | `#222D42` | 1px tab dividers, header bottom border, buffer border | $3.2:1$ non-text contrast |
| `--border-strong` | `#334155` | Action pill hover border, ASCII box border in terminal | $4.5:1$ non-text contrast |
| `--border-focus` | `#00E5FF` | Active tab 2px bottom border, focus rings, prompt cursor | $12.95:1$ on dark (AAA) |
| `--action-primary` | `#00E5FF` | Active agent tab indicator dot, PTY active badge text | Electric cyan accent (AAA) |
| `--action-hover` | `#33EBFF` | Hover state on interactive buttons and action chips | Bright cyan highlight |
| `--action-destructive` | `#991B1B` | Termguard rejection border, process kill affordance | $7.69:1$ text contrast (AAA) |
| `--status-healthy` | `#00E676` | Nominal connection state (`● CONN`), prompt user label | $10.07:1$ text contrast (AAA) |
| `--status-warning` | `#FFB000` | Reconnecting state (`▲ RECON`), degraded stream | $9.17:1$ text contrast (AAA) |
| `--status-critical` | `#FF3355` | Disconnected state (`■ DISC`), Termguard fault banner | $4.69:1$ text contrast (AA) |
| `--text-primary` | `#F4F6FC` | High-emphasis terminal text, prompt directive, active tab | Nominal text ($17.16:1$ AAA) |
| `--text-secondary` | `#AAB6C8` | Inactive agent tabs, RTT label, quick action pill labels | $8.19:1$ contrast (AAA) |
| `--text-disabled` | `#7F8DA3` | Watermark counters (`SCROLLBACK`, `TERMGUARD`), grab icon | $4.8:1$ contrast (AA) |

### 3.2 Typographic Hierarchy & Font Specifications
- **Human Labels & Navigation**: `Inter`, sans-serif, regular (400) / medium (500) / semibold (600) / bold (700).
- **Telemetry, Gauges, Terminal Output & Prompt**: `JetBrains Mono`, monospace, regular (400) / medium (500), strictly configured with:
  ```css
  font-family: 'JetBrains Mono', monospace;
  font-feature-settings: 'tnum' 1, 'zero' 1;
  ```
- **Typographic Scale**:
  - Micro-Data / Watermark: `10px` / `14px` line-height, letter-spacing `0.03em`
  - Data / Status Badge: `11px` / `14px` line-height, letter-spacing `0.01em`
  - Terminal Monospace Grid: `12px` / `15.6px` (or `1.3` line-height), letter-spacing `0em`
  - Control Label / Tab: `12px` / `15.6px` line-height, letter-spacing `0.02em`, font-weight `500`
  - System Tag / Header: `11px` / `14px` line-height, bold, tracking `-0.01em`

### 3.3 Spacing, Radii & Pure Flat Disciplines
- **Spacing Scale**: 2px, 4px, 6px, 8px, 10px, 12px, 16px.
- **Border Radii**:
  - Root Containers & Header: `0px` (sharp macroblock grid)
  - Tabs & Action Buttons: `0px` / `2px` (`rounded-[2px]`)
  - Status Indicators & Grab Grip: `0px` (pure flat discipline)
- **Pure Flat Discipline**: Zero `box-shadow` (except hairline `inset 0 1px 0 var(--border-subtle)`), zero linear/radial gradients. Elevation is communicated strictly through surface brightness progression: `canvas-void` (`#07090E`) $\to$ `surface-base` (`#0E131F`) $\to$ `surface-raised` (`#161D2E`) $\to$ `surface-overlay` (`#1C263B`).

---

## 4. Exact Geometry & 16px Macroblock Layout

### 4.1 Macroblock Alignment Table
The drawer and all internal vertical subdivisions strictly align to 16-pixel macroblocks ($W, H \equiv 0 \pmod{16}$):

| Region Identifier | Width (px) | Height (px) | Macroblocks ($16\text{ px}$) | Layout Role |
| :--- | --: | --: | :---: | :--- |
| **Parent Surface Canvas** | 1264 | 1024 | $79 \times 64$ | Underlying surface canvas (`LIENZO_W`, `LIENZO_H`) |
| **Terminal Drawer (Open)** | 1264 | 240 | $79 \times 15$ | Bounded overlay drawer (`ALTURA_CAJON`) |
| **Drawer Grab Handle (Collapsed)** | 1264 | 12 | $79 \times 0.75$ | Collapsed grip hit target (`ALTURA_ASA = 12`) |
| **Band 1: Header / Tab Bar** | 1264 | 32 | $79 \times 2$ | Fixed top navigation, agent tabs, telemetry cluster |
| **Band 2: Central Terminal Valley** | 1264 | 176 | $79 \times 11$ | Live xterm.js DOM terminal buffer (11 text lines) |
| **Band 3: Bottom Command Line** | 1264 | 32 | $79 \times 2$ | Interactive CLI input affordance & quick action pills |
| **Total Tri-Band Stack (Open)** | **1264** | **240** | **$79 \times 15$** | **$32\text{ px} + 176\text{ px} + 32\text{ px} = 240\text{ px}$** |

### 4.2 Single Source of Truth Import Contract
Claude Design must strictly import geometry and boundary constants from the authoritative core:
```typescript
import { LIENZO_W, LIENZO_H, BARRA_H } from '../geometria';
import {
  ALTURA_ASA,
  ALTURA_CABECERA,
  ALTURA_CAJON,
  SCROLLBACK_MAX,
  PANELES_INTERACTIVOS_MAX
} from './termguard';
```
Any hardcoded coordinate literals (e.g. `width="1264"` or `style="height: 240px"`) without referencing these constants violate DEF-02.

---

## 5. Audited Stitch HTML/CSS Reference Markup

The visual truth extracted and sanitized from `pipeline/viewcode3.md` defines the 3 vertical bands and the collapsed grab handle:

```html
<!-- VIEW-03 TERMINAL DRAWER ROOT: FIXED GEOMETRY 1264px x 240px (79x15 MACROBLOCKS) -->
<div class="cajon-drawer-root" style="position: absolute; right: 0; bottom: 0; left: 0; width: 1264px; height: 240px; background: var(--surface-base); border: 1px solid var(--border-subtle); display: flex; flex-direction: column; box-sizing: border-box; overflow: hidden; z-index: 30;">

  <!-- 1. TOP CONTROL / TAB HEADER BAR (Band 1: exactly 32px) -->
  <header class="drawer-header" style="height: 32px; min-height: 32px; max-height: 32px; width: 100%; padding: 0 10px; background: var(--surface-raised); border-bottom: 1px solid var(--border-subtle); display: flex; align-items: center; justify-content: space-between; box-sizing: border-box;">
    <!-- Left: Drag Indicator, System Tag, Agent Tab Navigation -->
    <div class="header-left" style="display: flex; align-items: center; height: 100%; gap: 4px;">
      <div class="drag-indicator" style="display: flex; align-items: center; justify-content: center; width: 16px; height: 100%; color: var(--text-disabled); cursor: grab; margin-right: 4px;">
        <span class="material-symbols-outlined" style="font-size: 14px; line-height: 1; user-select: none;">drag_indicator</span>
      </div>
      <span class="system-tag" style="font-family: 'Inter', sans-serif; font-size: 11px; font-weight: 700; color: var(--text-primary); letter-spacing: -0.01em; margin-right: 8px;">
        OPENSUPERFICIES // VIEW-03
      </span>
      <nav class="agent-tabs-nav" role="tablist" aria-label="Agents" style="display: flex; align-items: center; height: 100%; gap: 2px;">
        <!-- Active Tab: Claude Code ▸ srf-ng-0 -->
        <button role="tab" aria-selected="true" class="tab-item active" style="background: var(--surface-base); color: var(--text-primary); border: 0; border-bottom: 2px solid var(--border-focus); font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 500; padding: 0 12px; height: 32px; display: flex; align-items: center; gap: 6px; cursor: pointer;">
          <span class="tab-dot" style="width: 6px; height: 6px; background: var(--action-primary); display: inline-block;"></span>
          <span>Claude Code ▸ srf-ng-0</span>
        </button>
        <!-- Inactive Tab: Gemini CLI ▸ srf-ng-1 -->
        <button role="tab" aria-selected="false" class="tab-item" style="background: transparent; color: var(--text-secondary); border: 0; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 500; padding: 0 12px; height: 32px; display: flex; align-items: center; gap: 6px; cursor: pointer;">
          <span>Gemini CLI ▸ srf-ng-1</span>
        </button>
        <!-- Inactive Tab: bash ▸ host -->
        <button role="tab" aria-selected="false" class="tab-item" style="background: transparent; color: var(--text-secondary); border: 0; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 500; padding: 0 12px; height: 32px; display: flex; align-items: center; gap: 6px; cursor: pointer;">
          <span>bash ▸ host</span>
        </button>
        <!-- Provision Trigger Button [+] -->
        <button type="button" class="btn-provision" aria-label="Provision Agent Surface" style="width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; color: var(--text-secondary); background: transparent; border: 0; cursor: pointer;">
          <span class="material-symbols-outlined" style="font-size: 16px; line-height: 1;">add</span>
        </button>
      </nav>
    </div>

    <!-- Right: Telemetry Cluster & Collapse Actuator -->
    <div class="header-right" style="display: flex; align-items: center; height: 100%; gap: 8px;">
      <!-- Multi-Modal Connection Beacon -->
      <div class="telemetry-beacon" style="display: flex; align-items: center; gap: 4px; padding: 0 6px; height: 24px; background: var(--surface-base); border: 1px solid var(--border-subtle); font-family: 'JetBrains Mono', monospace; font-size: 10px;">
        <span style="color: var(--status-healthy); font-size: 12px; line-height: 1;">●</span>
        <span style="color: var(--status-healthy); font-weight: 600; letter-spacing: 0.05em;">CONN</span>
      </div>
      <!-- Prompt Dispatch Latency Chip -->
      <div class="telemetry-latency" style="display: flex; align-items: center; padding: 0 6px; height: 24px; background: var(--surface-base); border: 1px solid var(--border-subtle); font-family: 'JetBrains Mono', monospace; font-size: 10px; font-feature-settings: 'tnum' 1;">
        <span style="color: var(--text-disabled); font-family: 'Inter', sans-serif; font-size: 9px; text-transform: uppercase; margin-right: 4px;">RTT</span>
        <span style="color: var(--text-primary); font-weight: 600;">1.2 ms</span>
      </div>
      <!-- Terminal Rendering Mode Badge -->
      <div class="telemetry-mode" style="display: flex; align-items: center; padding: 0 8px; height: 24px; background: var(--surface-base); border: 1px solid var(--border-subtle); font-family: 'JetBrains Mono', monospace; font-size: 10px; color: var(--action-primary); font-weight: 700; letter-spacing: 0.03em;">
        PTY: ACTIVE
      </div>
      <div class="divider" style="height: 16px; width: 1px; background: var(--border-subtle); margin: 0 2px;"></div>
      <!-- Drawer Collapse Button -->
      <button type="button" class="btn-collapse" data-plegar="" aria-label="Collapse Terminal Drawer" style="width: 28px; height: 28px; display: flex; align-items: center; justify-content: center; color: var(--text-secondary); background: transparent; border: 0; font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 700; cursor: pointer;">
        [ _ ]
      </button>
    </div>
  </header>

  <!-- 2. CENTRAL TERMINAL VALLEY BUFFER (Band 2: exactly 176px) -->
  <main class="drawer-valley-buffer" style="height: 176px; min-height: 176px; max-height: 176px; width: 100%; background: var(--canvas-void); padding: 8px; font-family: 'JetBrains Mono', monospace; font-size: 12px; line-height: 1.3; color: var(--text-primary); overflow: hidden; user-select: text; border-bottom: 1px solid var(--border-subtle); box-sizing: border-box; position: relative; display: flex; flex-direction: column; justify-content: space-between;">
    <!-- Monospace Terminal Stream Lines -->
    <div class="terminal-stream-viewport" style="display: flex; flex-direction: column; gap: 2px; white-space: pre; overflow: hidden;">
      <div style="color: var(--text-disabled);">[2026-09-22T13:07:46Z] Connected to PTY cage srf-ng-0 (Claude Code v0.24.0)</div>
      <div><span style="color: var(--status-healthy); font-weight: 600;">admin@open-superficies</span><span style="color: var(--text-secondary);">:</span><span style="color: var(--action-primary);">~</span><span style="color: var(--text-secondary);">$</span> claude --dangerously-skip-permissions</div>
      <div style="color: var(--border-strong); user-select: none;">╭─── Claude Code ─────────────────────────────────────────────────────────────╮</div>
      <div style="color: var(--border-strong); user-select: none;">│ <span style="color: var(--text-secondary);">Agent initialized: Subagent 4 active</span>                                        │</div>
      <div style="color: var(--border-strong); user-select: none;">│ <span style="color: var(--text-secondary);">Worktree: /home/OPERATOR/Documentos/OpenSuperficies</span>                            │</div>
      <div style="color: var(--border-strong); user-select: none;">│ <span style="color: var(--text-secondary);">Telemetry: UDS stream nominal (/run/srfd/srfd.sock)</span>                         │</div>
      <div style="color: var(--border-strong); user-select: none;">╰─────────────────────────────────────────────────────────────────────────────╯</div>
      <div><span style="color: var(--action-primary); font-weight: 600;">claude></span> Ingesting DESIGN.md tokens: Cyberpunk Obsidian palette loaded.</div>
      <div><span style="color: var(--action-primary); font-weight: 600;">claude></span> Termguard verification passed: DOM renderer active, 0 canvas layers.</div>
      <div><span style="color: var(--action-primary); font-weight: 600;">claude></span> Current viewport geometry: 1264x240px (snapped to 16px macroblocks).</div>
      <div><span style="color: var(--action-primary); font-weight: 600;">claude></span> Ready for supervisory directives.</div>
    </div>
    <!-- Watermark Telemetry & Guard Status Bar -->
    <div class="terminal-watermark-bar" style="width: 100%; display: flex; align-items: center; justify-content: space-between; color: var(--text-disabled); font-family: 'JetBrains Mono', monospace; font-size: 10px; letter-spacing: 0.03em; padding-top: 4px; user-select: none; pointer-events: none;">
      <span style="font-feature-settings: 'tnum' 1;">SCROLLBACK: 420/2000</span>
      <span style="letter-spacing: 0.08em;">TERMGUARD: DOM-RENDERER [0 CANVAS]</span>
    </div>
  </main>

  <!-- 3. BOTTOM COMMAND / PROMPT LINE (Band 3: exactly 32px) -->
  <footer class="drawer-prompt-bar" style="height: 32px; min-height: 32px; max-height: 32px; width: 100%; padding: 0 12px; background: var(--surface-base); display: flex; align-items: center; justify-content: space-between; box-sizing: border-box;">
    <!-- Interactive Prompt Affordance -->
    <div class="prompt-input-wrapper" style="display: flex; align-items: center; flex: 1; height: 100%; gap: 4px; overflow: hidden;">
      <span style="color: var(--action-primary); font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 700; user-select: none;">claude></span>
      <span style="color: var(--action-primary); font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 700; user-select: none; margin-left: -2px;">|</span>
      <input type="text" spellcheck="false" autocomplete="off" placeholder="input agent directive (Ctrl+` to stash)..." style="flex: 1; background: transparent; border: 0; padding: 0; margin: 0; color: var(--text-primary); font-family: 'JetBrains Mono', monospace; font-size: 12px; outline: none;" />
    </div>
    <!-- Subagent Quick Action Pills -->
    <div class="prompt-quick-actions" style="display: flex; align-items: center; gap: 6px; margin-left: 16px; user-select: none; flex-shrink: 0;">
      <button type="button" style="background: var(--surface-raised); color: var(--text-secondary); font-size: 10px; font-family: 'JetBrains Mono', monospace; padding: 2px 8px; border-radius: 2px; border: 1px solid var(--border-subtle); cursor: pointer;">
        [srf conectar]
      </button>
      <button type="button" style="background: var(--surface-raised); color: var(--text-secondary); font-size: 10px; font-family: 'JetBrains Mono', monospace; padding: 2px 8px; border-radius: 2px; border: 1px solid var(--border-subtle); cursor: pointer;">
        [claude]
      </button>
      <button type="button" style="background: var(--surface-raised); color: var(--text-secondary); font-size: 10px; font-family: 'JetBrains Mono', monospace; padding: 2px 8px; border-radius: 2px; border: 1px solid var(--border-subtle); cursor: pointer;">
        [gemini]
      </button>
    </div>
  </footer>

</div>

<!-- COLLAPSED GRAB HANDLE BAR (Rendered when abierto === false, Height: exactly 12px) -->
<button type="button" class="drawer-grab-handle" data-asa="" aria-label="Open the agents drawer" style="position: absolute; right: 0; bottom: 0; left: 0; width: 1264px; height: 12px; background: var(--surface-raised); border-top: 1px solid var(--border-subtle); cursor: pointer; padding: 0; margin: 0; z-index: 30; display: flex; align-items: center; justify-content: center;">
  <span style="width: 32px; height: 2px; background: var(--border-strong); border-radius: 1px;"></span>
</button>
```

---

## 6. Typed Component Architecture & Svelte 5 Runes

### 6.1 TypeScript Interface Contracts
Located in `cockpit/frontend/src/lib/terminal/CajonAgentes.svelte` and `termguard.ts`:

```typescript
export interface AgenteCajon {
  id: string;
  /** The tab's title (`Claude Code`, `Gemini CLI`, `bash`). */
  titulo: string;
  /** The surface the agent is bound to (`srf-ng-N`). */
  superficie: string;
  /** The PTY stream of the agent (ws://127.0.0.1:<port>/pty/<id>). */
  url: string;
}

export type ModoDePanel = 'interactivo' | 'texto';
export type FaseDeFlujo = 'conectando' | 'abierto' | 'cerrado' | 'fallido';

export interface DecisionDeRenderer {
  pedido: string;
  concedido: 'dom';
  rechazado: boolean;
  motivo: string;
}

export interface RechazoDeAddon {
  addon: string;
  motivo: string;
}

export interface Props {
  agentes: readonly AgenteCajon[];
  abierto?: boolean;
  /** The id of the active tab; defaults to first agent if empty or unknown. */
  activo?: string;
  scrollback?: number;
  crearAddons?: () => ITerminalAddon[];
  crearSocket?: (url: string) => WebSocket;
  alMontar?: (id: string, term: Terminal) => void;
  alDesmontar?: (id: string) => void;
  alFase?: (id: string, fase: FaseDeFlujo, detalle: string) => void;
}
```

### 6.2 Reactive State Model (Svelte 5 Runes)
The component strictly consumes Svelte 5 runes. Zero legacy stores (`writable`, `derived`) are permitted:

```typescript
<script lang="ts">
  import { untrack } from 'svelte';
  import type { ITerminalAddon, Terminal } from '@xterm/xterm';
  import TerminalPanel from './TerminalPanel.svelte';
  import {
    ALTURA_ASA,
    ALTURA_CABECERA,
    ALTURA_CAJON,
    SCROLLBACK_MAX,
    modoDeInstancia
  } from './termguard';
  import type { FaseDeFlujo } from './wsstream';

  let {
    agentes,
    abierto = $bindable(true),
    activo = $bindable(''),
    scrollback = SCROLLBACK_MAX,
    crearAddons,
    crearSocket,
    alMontar,
    alDesmontar,
    alFase,
  }: Props = $props();

  // Derived active tab with safe fallback
  const activoEfectivo = $derived(
    agentes.some((a) => a.id === activo) ? activo : (agentes[0]?.id ?? '')
  );

  // Keyboard navigation across tabs with modulo wrap-around
  function alTeclearPestana(ev: KeyboardEvent): void {
    const paso = ev.key === 'ArrowRight' ? 1 : ev.key === 'ArrowLeft' ? -1 : 0;
    if (paso === 0 || agentes.length === 0) return;
    ev.preventDefault();
    const actual = agentes.findIndex((a) => a.id === activoEfectivo);
    const siguiente = agentes[(actual + paso + agentes.length) % agentes.length];
    activo = siguiente.id;
    (ev.currentTarget as HTMLElement)
      .querySelector<HTMLElement>(`[data-pestana="${CSS.escape(siguiente.id)}"]`)
      ?.focus();
  }
</script>
```

### 6.3 Untracked Mount Integration
In `TerminalPanel.svelte`, lifecycle initialization reads and writes reactive state (`montajes`, `fase`). To prevent cyclical reactive cascades in WebKitGTK 4.1 (which was measured causing 1,001 remounts in one frame), `$effect` MUST wrap `montar()` inside `untrack()`:

```typescript
// The host element is the ONLY reactive read; everything montar() touches is untracked
$effect(() => {
  const el = anfitrion;
  if (el === null) return;
  return untrack(() => montar(el));
});

$effect(() => {
  const el = texto;
  if (el === null) return;
  return untrack(() => montarTexto(el));
});

$effect(() => {
  const v = visible;
  untrack(() => cambiarVisibilidad(v));
});
```

---

## 7. Termguard & PTY Streaming Invariants

### 7.1 DOM Renderer Exclusivity & Anti-Compositor Hang Rationale
A WebKitGTK compositor freeze caused by a canvas or WebGL layer throws no catchable JavaScript error: the only defence is structural prevention. The Termguard layer (`termguard.ts`) enforces two structural barriers:

1. **Line 1 Structural Barrier (Deny-by-Default Addon Factory Filter)**:
   - No addon reaches the terminal unless created by `crearAddonsPropios()`, which wraps an empty frozen factory list (`FABRICAS_PROPIAS = []`).
   - `term.loadAddon` is monkey-patched via `protegerTerminal()` with a non-configurable, non-writable descriptor.
   - Any unlisted addon is immediately rejected, logged to `registroDeRechazos`, and never passed to the real terminal.
2. **Line 2 DOM Structural Barrier (`leerRenderer` & MutationObserver `vigilarCapas`)**:
   - Evaluates the rendered DOM tree: any `<canvas>` element under `.xterm-screen` or the root fails the panel immediately.
   - A persistent `MutationObserver` watches direct children of the host, `.xterm`, and `.xterm-screen`. If a `<canvas>` element is appended at any time, the panel is instantly aborted (`fase = 'fallido'`) and the terminal is safely disposed.

### 7.2 Scrollback Ceiling & Instance Capacity Budget
- **Scrollback Ceiling**: Clamped to exactly 2,000 lines (`SCROLLBACK_MAX = 2000` [MEASURED]). Any request is clamped via `limitarScrollback(n)`; non-integer or negative requests throw a `RangeError`.
- **Instance Capacity Budget**: Capped at 56 interactive xterm instances (`PANELES_INTERACTIVOS_MAX = 56` [MEASURED]). Instances $i < 56$ instantiate interactive xterm.js DOM terminals; instance 57+ automatically degrades to `<pre class="texto">` plain-text streaming with ANSI escapes stripped via `quitarAnsi()`.

### 7.3 Three-Pass Focus Transfer
When an agent terminal panel becomes visible, focus is asserted over three distinct passes:
$$\text{PASOS\_DE\_FOCO\_MS} = [0, 120, 400]\text{ ms}$$
At each pass, `sigueActivo()` is validated to verify that the panel has not been switched away during the interval, completely preventing focus theft.

### 7.4 Micro-Batched rAF Backpressure & Input Guarding
- **Micro-Batched Writes**: Socket bytes accumulate in a non-reactive queue (`ColaDeEscritura`) and drain to `term.write()` in batches of $\le 256\text{ KiB}$ (`LOTE_MAX_BYTES = 256 KiB` [MEASURED]) scheduled via `requestAnimationFrame()`. Hidden panels queue bytes without scheduling rAF frames. High watermark is capped at $2\text{ MiB}$ (`ALTA_MARCA_BYTES = 2097152`), pausing socket flow if saturated.
- **Right-Click Capture Suppression**: Pointer events with `button === 2` (`mousedown`, `mouseup`, `contextmenu`, `auxclick`) are swallowed at the capture phase to eliminate WebKit context-menu lockups.
- **IME Composition Guard**: `compositionstart` and `compositionend` event handlers flush xterm's hidden textarea on a zero-delay timer, preventing duplicated characters during IME composition.

---

## 8. 9-State Completeness Matrix for Interactive Controls

| State | Visual Manifestation | Trigger / Transition | Recovery Action |
| :--- | :--- | :--- | :--- |
| **1. Default** | Surface `#0E131F`, 1px border `#222D42`, text `#F4F6FC`, green beacon `● CONN`. | Nominal open drawer with active WebSocket PTY stream. | N/A (Baseline). |
| **2. Hover** | Background shifts to `#1C263B` on inactive tabs; border `#334155` on pills ($t \le 50\text{ ms}$). | `pointerenter` on inactive agent tab, action pill, or collapse button. | Reverts on `pointerleave`. |
| **3. Active** | Inset cyan border `#00E5FF`, active dot `#00E5FF`, background `#0E131F`. | `pointerdown` on agent tab or provision trigger `[+]`. | Reverts on `pointerup`. |
| **4. Focus** | Solid 2px `#00E5FF` outline with 2px offset (`:focus-visible`). | Keyboard `Tab` navigation or `ArrowLeft`/`ArrowRight` tab cycle. | Clears on `blur`. |
| **5. Disabled** | `opacity: 0.40`, `pointer-events: none`, `aria-disabled="true"`. | Unbound agent session, closed PTY slot, or deactivated tab. | Re-enabled on session provision. |
| **6. Loading** | Amber beacon `▲`, text `[connecting to pty stream...]`, fixed layout. | Initial WebSocket connection handshake (`fase === 'conectando'`). | Resolves to Default on `open` ($t \le 100\text{ ms}$). |
| **7. Empty** | Minimalist diagnostic prompts (`srf conectar`, `claude`, `gemini`). | Zero agent processes active or clean session startup. | Populated upon launching an agent directive. |
| **8. Error** | Banner `.fallo` with 1px border `#FF3355`, text `[process exited: code 1]`. | Socket termination, non-zero process exit, or Termguard rejection. | Clickable `[RECONNECT]` / `[RESPAWN]` action ($k < 4$). |
| **9. Recovering**| Blinking amber beacon `▲ RECON (k/4)`, buffered byte retention. | Transient network drop or microVM sandbox restart. | Restores to Default on socket re-opening. |

---

## 9. Deterministic Local Fixtures

Claude Design can utilize these deterministic JSON fixtures for offline verification and local rendering:

```json
{
  "view_id": "VIEW-03",
  "view_name": "Collapsible Terminal Drawer & PTY Agent Console",
  "timestamp_utc": "2026-09-22T13:45:00Z",
  "drawer_geometry": {
    "open_width_px": 1264,
    "open_height_px": 240,
    "collapsed_height_px": 12,
    "header_height_px": 32,
    "valley_buffer_height_px": 176,
    "prompt_line_height_px": 32,
    "macroblock_alignment": "16px (W=79mb, H=15mb)"
  },
  "drawer_state": {
    "abierto": true,
    "activo": "tab-claude-0",
    "total_agentes": 3,
    "scrollback_max": 2000,
    "paneles_interactivos_max": 56
  },
  "agentes": [
    {
      "id": "tab-claude-0",
      "titulo": "Claude Code",
      "superficie": "srf-ng-0",
      "url": "ws://127.0.0.1:10020/pty/claude-0",
      "activo": true,
      "modo": "interactivo",
      "fase": "abierto",
      "latencia_ms": 1.2,
      "bytes_recibidos": 142850,
      "scrollback_lineas": 420
    },
    {
      "id": "tab-gemini-1",
      "titulo": "Gemini CLI",
      "superficie": "srf-ng-1",
      "url": "ws://127.0.0.1:10021/pty/gemini-1",
      "activo": false,
      "modo": "interactivo",
      "fase": "abierto",
      "latencia_ms": 1.8,
      "bytes_recibidos": 98400,
      "scrollback_lineas": 310
    },
    {
      "id": "tab-bash-host",
      "titulo": "bash",
      "superficie": "host",
      "url": "ws://127.0.0.1:10022/pty/bash",
      "activo": false,
      "modo": "interactivo",
      "fase": "abierto",
      "latencia_ms": 0.4,
      "bytes_recibidos": 45120,
      "scrollback_lineas": 115
    }
  ],
  "mock_terminal_lines": [
    "[2026-09-22T13:07:46Z] Connected to PTY cage srf-ng-0 (Claude Code v0.24.0)",
    "admin@open-superficies:~$ claude --dangerously-skip-permissions",
    "╭─── Claude Code ─────────────────────────────────────────────────────────────╮",
    "│ Agent initialized: Subagent 4 active                                        │",
    "│ Worktree: /home/OPERATOR/Documentos/OpenSuperficies                            │",
    "│ Telemetry: UDS stream nominal (/run/srfd/srfd.sock)                         │",
    "╰─────────────────────────────────────────────────────────────────────────────╯",
    "claude> Ingesting DESIGN.md tokens: Cyberpunk Obsidian palette loaded.",
    "claude> Termguard verification passed: DOM renderer active, 0 canvas layers.",
    "claude> Current viewport geometry: 1264x240px (snapped to 16px macroblocks).",
    "claude> Ready for supervisory directives."
  ],
  "termguard_status": {
    "renderer_concedido": "dom",
    "canvas_detectados": 0,
    "rechazos_de_addon": 0,
    "observador_mutaciones_activo": true
  }
}
```

---

## 10. Verification & Acceptance Checklist

To pass the gate, Claude Design's synthesized component must satisfy every normative acceptance criterion:

- [ ] **CLS Zero Budget**: $\text{CLS} = 0.000$ strictly preserved across drawer collapse, drawer expansion, and agent tab switching [TARGET].
- [ ] **Svelte 5 Runes Exclusivity**: Zero imports from `svelte/store`. All state expressed via `$state`, `$derived`, `$props`, and `$effect`.
- [ ] **16-Pixel Macroblock Alignment**: Drawer open ($1264 \times 240\text{ px}$) and collapsed grab handle ($1264 \times 12\text{ px}$) strictly satisfy $W, H \equiv 0 \pmod{16}$ (with $12\text{ px}$ being the authoritative collapsed height token).
- [ ] **Single Source of Truth Geometry**: Imports `LIENZO_W`, `LIENZO_H`, `BARRA_H` from `../geometria` and `ALTURA_ASA`, `ALTURA_CABECERA`, `ALTURA_CAJON` from `./termguard`. Zero hardcoded magic coordinate numbers.
- [ ] **Self-Contained Scoped CSS**: Dedicated `<style>` block containing complete CSS rules for drawer container, 3-band vertical layout, tabs, telemetry badges, and buttons. Zero dependence on uncompiled Tailwind CDN runtime.
- [ ] **Permanent DOM Mounting Invariant**: Active terminal panels are NEVER unmounted with `{#if}`. Drawer collapse and tab switching operate strictly via CSS `visibility: hidden` and absolute positioning.
- [ ] **Termguard DOM Renderer Exclusivity**: All xterm instances strictly enforce the DOM renderer. Canvas and WebGL addons are rejected by Line 1 deny-by-default filter; DOM MutationObserver dismantles any injected `<canvas>`.
- [ ] **Scrollback & Instance Ceiling**: Scrollback capped at 2,000 lines (`SCROLLBACK_MAX = 2000`). Interactive instances capped at 56 (`PANELES_INTERACTIVOS_MAX = 56`), with instance 57+ degrading to plain text.
- [ ] **Three-Pass Focus Transfer**: Focus is scheduled at 0, 120, and 400 ms on show, guarded by active panel confirmation (`sigueActivo()`).
- [ ] **WebKitGTK 4.1 Immunity**: Right-click context menus suppressed at capture phase; IME composition listeners prevent duplicate keystrokes; `$effect` wraps terminal mounting in `untrack()`.
- [ ] **TypeScript Clean Build**: `cd cockpit/frontend && npm run build` exits with code 0 [TARGET].
- [ ] **Vitest Test Pass**: `cd cockpit/frontend && npm test` passes all tests with 0 failures [TARGET].
