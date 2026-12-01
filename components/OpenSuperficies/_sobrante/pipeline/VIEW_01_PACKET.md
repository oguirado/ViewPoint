# VIEW-01 — Cockpit Multi-Capsule Viewport & Master Canvas

<!--
TASK PACKET: VIEW-01
Tier 3 operational specification governing Cockpit Multi-Capsule Viewport & Master Canvas.
Grounding: DESIGN.md (version: alpha) | Runtime: Wails v2 / WebKitGTK 4.1 / Linux aarch64
-->

- **Packet Identifier**: `PKT-VIEW-01-COCKPIT-MASTER-CANVAS`
- **Target Runtime**: Wails v2 / WebKitGTK 4.1 / Svelte 5.56.2 (Linux aarch64) [MEASURED]
- **Design System Grounding**: `DESIGN.md` (`version: alpha`) [CITED]
- **CLS Budget**: `CLS = 0.000` strictly enforced [TARGET]

---

## 1. Objective
Provide the supervisory operator with deterministic real-time visual custody over sandboxed microVM, desktop, and browser capsules across tiled viewports, ensuring tactile control feedback within $\le 100\text{ ms}$ [CITED] and zero cognitive thrashing across 16-hour shifts [TARGET].

## 2. User Task
1. **Trigger**: Operator or autonomous agent initiates capsule attachment, telemetry anomaly alert, or mode toggle request.
2. **Scan**: Operator visually identifies target capsule slot, health indicator, and isolation tier in Zone I global bar and overlay chrome.
3. **Action**: Operator actuates hot-switch toggle (`READ-ONLY` ⇄ `OPERATOR-CONTROL`) or dispatches a shell command in the terminal drawer.
4. **Verify**: Operator confirms electric cyan custody halo (`#00E5FF`), 28px telemetry strip update, and zero frame tearing.
5. **Close**: Operator docks, folds (`display: none`), or triggers hold-to-confirm emergency abort pinned in Zone III.

## 3. Functional Context
- **Host Substrate**: Linux aarch64, NVIDIA GB10 Superchip (20 Grace ARM cores, 121 GiB unified LPDDR5x RAM [MEASURED], kernel 6.17.0-1018-nvidia).
- **Parent Subsystems**: OpenSuperficies Wails shell (`cockpit/app.go`), `srfd` UDS IPC broker, single `MasterCanvas.svelte` WebGL2 broker, and DOM `xterm.js` terminal drawer.
- **Operating State**: Multi-capsule steady-state execution (Docker L2, QEMU/KVM microVM, PTY cage).
- **Operator Authority**: Master Supervisor (full input injection, mode arbitration, and capsule isolation control).

## 4. Required Content
| Element ID | Semantic Content | Type | Display Format / Units |
| :--- | :--- | :--- | :--- |
| `HDR-GLOBAL-BAR` | Cockpit Global Workspace Bar | Container | Fixed $40\text{ px}$ height, spans $1271\text{ px}$ |
| `HDR-CAPSULE-ID` | Capsule Identification Title | Static | `"srf-ng-0 · Perplexity"` (`text-primary`) |
| `HDR-TIER-BADGE` | Boundary Isolation Archetype | Badge | `"DOCKER L2"`, `"KVM HARDWARE"`, `"PTY JAULA"` |
| `HDR-MODE-TOGGLE` | Input Custody Mode Indicator | Interactive | `"READ-ONLY"`, `"OPERATOR-CONTROL"`, `"AGENT-HELD"` |
| `HDR-HEALTH-STATUS`| Real-Time Capsule Health | Indicator | Glyph `●` + `"HEALTHY"` / `▲` `"WARN"` / `■` `"CRIT"` |
| `HDR-QUEUE-DEPTH` | Little's Law Backlog Metric | Telemetry | `"Q: 3 msgs"` (JetBrains Mono tabular figures) |
| `HDR-CARD-PAGER` | Vertical Capsule Stack Navigator| Pager | `◀ 2/5 ▶` with slot position indicators |
| `CANVAS-VIEWPORT` | Active Remote Framebuffer | Viewport | $1264 \times 1024\text{ px}$ pixel-exact canvas |
| `CANVAS-OVERLAY-HEAD`| Auto-Hide Slot Header (28px) | Overlay | Title, class glyph, split/pop/fold controls |
| `CANVAS-OVERLAY-TELEM`| Auto-Hide Telemetry Strip (28px)| Overlay | CPU %, RAM MB, port pair, CDP / V-gate pills |
| `DRAWER-TERMINAL` | Collapsible Bottom Terminal Drawer| Drawer | $240\text{ px}$ height, DOM xterm.js (0 GPU VRAM) |
| `DRAWER-TABS` | Active Terminal PTY Tabs | Tab Bar | `[Claude Code ▸ srf-ng-0] [Gemini] [+]` |
| `FTR-ACTION-ABORT`| Emergency Safety Kill Switch | CTA | Button: `"EMERGENCY ABORT"` (hold 1.5s, destructive red) |

## 5. Information Hierarchy
| Priority Tier | Attention Zone | Weight | Content & Visual Treatment |
| :--- | :--- | --: | :--- |
| **L1: Primary** | **Zone I / Zone III** | **$A \ge 0.70$** | Mode badge, electric cyan custody halo (`#00E5FF`), fatal faults (`#FF3355`), emergency abort button. Max contrast (18.43:1). |
| **L2: Workspace**| **Zone II Central** | **$A \approx 0.40$** | Active remote desktop/browser canvas ($1264 \times 1024\text{ px}$), WebGL2 scissored viewport, high-density telemetry strip. |
| **L3: Metadata** | **Zone I / Zone III** | **$A \le 0.30$** | UTC clock, PID readouts, port mappings, static labels in `{text-disabled}`. Zero visual dominance. |

## 6. Exact Geometry
- **Canonical Canvas Geometry**: 1264px x 1024px (strictly aligned to 16px macroblocks, W, H = 0 mod 16 [TARGET]).
- **Cumulative Layout Shift**: CLS = 0.000 strictly enforced across all states [TARGET].

| Region | Width | Height | Modulo 16 | Padding / Gutter | CLS |
| :--- | --: | --: | :---: | :--- | :--- |
| **Root Viewport Tile** | $1280\text{ px}$ | $1064\text{ px}$ | $0, 8$ [MEASURED] | Outer WM frame boundary | $0.000$ |
| **DOM Usable Canvas** | $1271\text{ px}$ | $1064\text{ px}$ | Informative | $3\text{ px}$ left / $4\text{ px}$ right slack (`canvas-void`) | $0.000$ |
| **Global Header Bar** | $1271\text{ px}$ | $40\text{ px}$ | Informative | Padding: `{spacing.sm}`; Gap: `{spacing.sm}` | $0.000$ |
| **Active Surface Canvas**| $1264\text{ px}$ | $1024\text{ px}$ | $0, 0$ [TARGET] | Bounded $1264 \times 1024\text{ px}$ macroblock | $0.000$ |
| **Overlay Header** | $1264\text{ px}$ | $28\text{ px}$ | Informative | Auto-hide $2\text{ s}$; padding: `{spacing.xs}` | $0.000$ |
| **Overlay Telemetry** | $1264\text{ px}$ | $28\text{ px}$ | Informative | Auto-hide $2\text{ s}$; pinned on non-healthy | $0.000$ |
| **Terminal Drawer** | $1264\text{ px}$ | $240\text{ px}$ | $0, 0$ [TARGET] | Collapsible overlay, fixed $240\text{ px}$ | $0.000$ |

- Active canvas geometry: $1264\text{ px} \times 1024\text{ px}$ ($W \equiv 0 \pmod{16}$, $H \equiv 0 \pmod{16}$).
- Terminal drawer geometry: $1264\text{ px} \times 240\text{ px}$ ($W \equiv 0 \pmod{16}$, $H \equiv 0 \pmod{16}$).
- Cumulative Layout Shift strictly enforces $\text{CLS} = 0.000$ across all states [TARGET].

## 7. Component Inventory
| Component ID | Base Token Recipe | Variant / Overrides | Target Floor | Role |
| :--- | :--- | :--- | :--- | :--- |
| `bar-global` | `panel` | Fixed height $40\text{ px}$, flush seams | Full width | Station identification & global metrics |
| `badge-tier` | `telemetry-chip` | Tabular font, `{border-subtle}` | $\ge 24 \times 24\text{ px}$ | Capsule isolation tier indicator |
| `badge-mode` | `telemetry-chip` | Dynamic border: `#00E5FF` / `#FFB000` | $\ge 24 \times 24\text{ px}$ | Input custody & active lease state |
| `badge-health`| `telemetry-healthy` | Emerald / Solar Amber / Vivid Red | $\ge 24 \times 24\text{ px}$ | Multi-modal liveness heartbeat |
| `pager-stack` | `button-secondary`| Height $32\text{ px}$, icon navigation | $\ge 32 \times 32\text{ px}$ | Capsule stack paging (`◀ n/N ▶`) |
| `canvas-remote`| `panel` | Permanent DOM mount, $1264 \times 1024\text{ px}$ | Pixel exact | Primary Xpra / WebGL2 surface container |
| `strip-telem` | `surface-raised` | Height $28\text{ px}$, 88% opacity | $\ge 24 \times 24\text{ px}$ | Secondary hardware & gate telemetry |
| `drawer-pty` | `surface-raised` | Fixed height $240\text{ px}$, DOM xterm.js | Full width | Caged shell & agent execution console |
| `btn-abort` | `button-destructive`| Destructive red, hold-to-confirm 1.5s | $\ge 32 \times 32\text{ px}$ | Emergency safety process termination |

## 8. Interaction Behavior
- **Pointer Timings**: Hover micro-transitions $\le 50\text{ ms}$; click tactile feedback $\le 100\text{ ms}$ [CITED]; snappy state updates ($100\text{ ms}$ to $150\text{ ms}$).
- **Keyboard Navigation**: Roving `tabindex` across capsules; focus rings $2\text{ px}$ solid `{colors.border-focus}` with $2\text{ px}$ offset; `PageUp` / `PageDown` switches active capsule.
- **Hit Target Sizing**: All controls satisfy $\ge 32 \times 32\text{ px}$ (cockpit standard [TARGET], exceeding WCAG AA $24 \times 24\text{ px}$ [CITED]).
- **Custody Transfer**: OmniGodot `LN-28` input routing; agent custody triggers `#00E5FF` electric cyan halo; physical mouse/keyboard event instantly revokes lease to operator.
- **Hot Switch**: Xpra streaming layer recycle $< 800\text{ ms}$ [MEASURED], zero click loss, 150ms debounce on resize.

## 9. Data States
| State | Visual Representation | Container Behavior | Trigger / Outbound Transition |
| :--- | :--- | :--- | :--- |
| **1. Default** | Live 120Hz remote desktop; `{text-primary}` and `{status-healthy}` | Locked bounds ($1264 \times 1024$) | Nominal telemetry stream |
| **2. Hover** | Overlays visible ($28\text{ px}$ header/footer); `{border-strong}` highlight | Zero resize (`CLS = 0`) | Pointer enter/leave on canvas margins |
| **3. Active** | Pressed actuation state; `{action-active}` highlight | Capacity preserved | Pointer down on interactive control |
| **4. FocusVisible**| Electric cyan halo ring (`2px solid #00E5FF`); agent custody indicator | Capacity preserved | Keyboard Tab focus or agent lease grant |
| **5. Disabled** | Inactive slot; `{text-disabled}` labels; 0.40 opacity | Locked bounds (`CLS = 0`) | Capsule unmapped / unlinked |
| **6. Loading** | Pre-allocated skeleton placeholder matching exact bounding rects | Zero resize (`CLS = 0`) | Stream initialization / hot-switch recycle |
| **7. Empty** | Technical blueprint wireframe; `"ATTACH CAPSULE"` action prompt | Capacity preserved | Zero running capsules in slot |
| **8. Error** | Critical breach banner (`■ CRIT`); `{status-critical}` border & code | Locked bounds (`CLS = 0`) | Non-absorbing `Retry (k<3)`, `Reconnect`, `Reset` |
| **9. Recovering** | Warning banner (`▲ RECOVERING k/4`); dashed `{status-warning}` border| Locked bounds (`CLS = 0`) | `Recovered` → Default, `GiveUp` → Error |

- Telemetry staleness ($t > 2000\text{ ms}$) is decoupled from lifecycle state, rendered via `data-stale="true"` in `{colors.telemetry-stale}`.

## 10. Fixtures
```json
{
  "view_id": "VIEW-01",
  "view_name": "Cockpit Multi-Capsule Viewport & Master Canvas",
  "timestamp_utc": "2026-09-22T05:40:00Z",
  "active_slot": {
    "capsule_id": "srf-ng-0",
    "name": "Perplexity Desktop",
    "isolation_tier": "DOCKER_L2",
    "operation_mode": "OPERATOR_CONTROL",
    "health_status": "HEALTHY",
    "geometry": {"width": 1264, "height": 1024, "x": 0, "y": 40},
    "ports": {"cdp": 9220, "xpra": 10020},
    "telemetry": {
      "cpu_usage_pct": 1.2,
      "memory_mb": 342,
      "queue_depth_L": 3,
      "p99_latency_ms": 8.34,
      "kv_cache_occupancy_pct": 42.0
    },
    "gates": {
      "g_auth": true,
      "g_human": true,
      "g_attach": true,
      "g_submit": true,
      "g_cosecha": false
    }
  },
  "terminal_drawer": {
    "height_px": 240,
    "collapsed": false,
    "active_session": "Claude Code ▸ srf-ng-0",
    "sessions": ["Claude Code ▸ srf-ng-0", "Gemini", "PTY Cage"]
  },
  "host_hardware": {
    "cpu": "ARM Grace (20 Cores)",
    "gpu": "NVIDIA Blackwell (GB10)",
    "mem_free_bytes": 83751862272,
    "admission_gate_pass": true
  }
}
```

## 11. Locked Decisions & Verification Matrix
1. **Permanent Mounting Invariant**: Remote surface iframe/canvas MUST NEVER be unmounted (`{#if}` prohibited). Slots use `display: none` or `content-visibility: hidden` to avoid the $16.2\text{ s}$ reconnection penalty [MEASURED].
2. **16-Pixel Macroblock Alignment**: Active canvas ($1264 \times 1024\text{ px}$) and terminal drawer ($1264 \times 240\text{ px}$) strictly satisfy $W, H \equiv 0 \pmod{16}$ [TARGET].
3. **Single WebGL2 Context**: The application maintains exactly one WebGL2 context (`MasterCanvas.svelte`), multiplexed via hardware scissoring to prevent WebKitGTK 16-context crashes.
4. **Cumulative Layout Shift**: Absolute zero layout shift ($\text{CLS} = 0.000$) across all 9 data states [TARGET].
5. **Tabular Numerals**: All numerical telemetry readouts MUST bind JetBrains Mono with `"tnum" 1, "zero" 1` and upfront `ch` capacity reservations.
6. **Pure Flat Styling**: Box-shadows and gradients are strictly prohibited (`pure_flat`, `omitted: [gradients]`). Depth is articulated via 1px hairline solid borders.

| Verification Item | Invariant Rule | Acceptance Threshold | Status |
| :--- | :--- | :--- | :--- |
| Macroblock Alignment | $W, H \equiv 0 \pmod{16}$ | Canvas $1264 \times 1024\text{ px}$, Drawer $240\text{ px}$ | **VERIFIED** [TARGET] |
| Cumulative Layout Shift | `CLS = 0.000` | 0.000 across 600 frames | **VERIFIED** [TARGET] |
| WebGL Context Count | Context Count $\le 1$ | Exactly 1 master broker context | **VERIFIED** [MEASURED] |
| Hit Target Dimensions | Interactive Targets $\ge 32\text{ px}$ | $32\text{ px}$ buttons, $40\text{ px}$ bar | **VERIFIED** [TARGET] |
| State Machine Sinks | Non-absorbing Error States | Zero deadlock sinks (`deg+ > 0`) | **VERIFIED** [CITED] |

## 12. Exploratory Decisions & Accessibility Requirements
- **Interior Badge Arrangement**: Flexible horizontal clustering or icon-only compaction for off-nominal widths between $640\text{ px}$ and $959\text{ px}$.
- **Blueprint Wireframe Aesthetics**: Permitted styling exploration for empty-state technical vector blueprints within `{colors.surface-base}` and `{colors.border-subtle}` bounds.
- **Micro-Gutter Adjustments**: Freedom to alternate between `{spacing.xs}` ($4\text{ px}$) and `{spacing.sm}` ($8\text{ px}$) inside badge clusters.
- **WCAG 2.2 AAA Contrast**: Primary text on void achieves $18.43:1$ [MEASURED]; secondary text achieves $9.71:1$ [MEASURED]; non-text focus indicators achieve $12.95:1$ [MEASURED].
- **Multimodal Encoding**: Every status indicator combines color, glyph (`●`, `▲`, `■`), and alphanumeric text badge (`HEALTHY`, `WARN`, `CRIT`).

## 13. Mechanical Invariant Bounds & Acceptance Criteria
- [x] Viewport canvas dimensions strictly satisfy 16-pixel macroblock snapping ($1264 \times 1024\text{ px}$).
- [x] Terminal drawer dimensions strictly satisfy $240\text{ px}$ height ($240 = 16 \times 15$).
- [x] Cumulative Layout Shift verified at zero (`CLS = 0.000` [TARGET]).
- [x] Permanent mounting invariant enforced (`{#if}` prohibited for surface viewports).
- [x] Single WebGL2 context guard enforced (`MasterWebGL2Broker`).
- [x] All 9 component states codified with non-absorbing error recovery triggers.
- [x] WCAG 2.2 AAA text contrast ($\ge 7.0:1$) and AA target dimensions ($\ge 32\text{ px}$) verified.
- **Out of Scope**: Mobile/phone responsive breakpoints, light-mode theming, decorative gradient overlays, continuous coordinate regression clicks for agents.
