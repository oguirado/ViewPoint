<!-- ESPEC-FRONTEND: OPENSUPERFICIES NEXT-GEN COCKPIT · v1.1 -->
<!-- consumer: Claude Design; implementation units U-18..U-21 of PLAN v3.1 -->
<!-- author: Claude Opus 5 · 2026-09-16 -->
<!-- supersedes: v1.0 sha256 3aec0cac9abb2b0c4864f225baa7711550fdf1edf220e51b2c9faf201f7733e8 (historico/2026-09-16-plan-v3.0/) — geometry section refuted by operator mandate and by xrandr -->

# FRONTEND SPECIFICATION · OPENSUPERFICIES NEXT-GEN COCKPIT

Stack: Svelte 5.56.2 runes, Vite 5.4.21, xterm.js 5.5.0, Playwright 1.58.0 for automated measurement (versions installed in the OpenNewton workspace [MEASURED]); Wails CLI v2.12.0 with webkit2gtk-4.1 2.52.3 [MEASURED]. No `svelte/store`. No WebGPU. No `CanvasAddon`. The cockpit is the only cgo artifact of the campaign (`//go:build cockpit`, linked with `wails build -m -tags "cockpit webkit2_41"`); it talks to `srfd` only over the UDS.

---

## 1. Geometry (canonical, DEC-13)

### 1.1 Host display

| fact | value | state |
|---|---|---|
| X screen `:1` | 3840 × 2160 | MEASURED (`xrandr`, `xdpyinfo`) |
| refresh | 119.88 Hz on HDMI-0 → 8.34 ms frame interval | MEASURED |
| EDID physical size | 1200 × 340 mm; dpi 81 × 161 | MEASURED — open question OQ-1 (panel declared 49" curved 16:9 by the operator) |
| desktop tiling | 3 columns × 2 rows | operator mandate |
| GNOME top bar | 32 px | operator mandate |
| window-manager lateral border loss | 9 px (`innerWidth` 1271 in a 1280 window) | MEASURED v1, `HAL-U13-33` |

### 1.2 The two window modes

```
tile width  = 3840 / 3            = 1280 px
tile height = (2160 − 32) / 2     = 1064 px
```

| mode | outer window | DOM inner | global bar | usable viewport | surface canvas (Xvfb / Xpra) |
|---|---|---|---|---|---|
| **1/6** — one tile | 1280 × 1064 | 1271 × 1064 | 40 px | 1271 × 1024 | **1264 × 1024** |
| **1/3 tall** — two stacked tiles, one surface | 1280 × 2128 | 1271 × 2128 | 40 px | 1271 × 2088 | **1264 × 2080** |
| **1/3 dual** — two stacked tiles, two surfaces | 1280 × 2128 | 1271 × 2128 | 40 px + 40 px card bar | 2 × (1271 × 1024) | **2 × 1264 × 1024** |

Why 1264 and not 1280: a remote surface is only pixel-exact when its framebuffer fits the DOM viewport 1:1. 1280 > 1271, so a 1280-wide framebuffer is either clipped or scaled by 0.993. 1264 is the largest multiple of 16 not above 1271 (H.264 macroblocks and Xpra encoders are 16-aligned). Likewise 2088 = 16 × 130.5 is not codec-aligned; 2080 is. The operator's figures 1280 × 1024 and 1280 × 2088 are corrected for this reason (R-31).

Horizontal slack in every mode: 1271 − 1264 = 7 px, split 3 px left / 4 px right, painted `--canvas-void`. Vertical slack in 1/3 tall: 2088 − 2080 = 8 px at the bottom.

The 1/3 dual arithmetic closes exactly: `40 + 1024 + 40 + 1024 = 2128`.

### 1.3 Macro layout, 1/6 mode

```
x=0                                                              x=1271
+-----------------------------------------------------------------+ y=0
| GLOBAL BAR 40 px                                                 |
| [health] srf-ng-0 · Perplexity · [DOCKER L2] [READ-ONLY] [●REC]  |
| ext 300 · 9220/10020 · CPU 1.2% · RAM 342M      [◀ 2/5 ▶] [≡]   |
+--+------------------------------------------------------------+-+ y=40
|3 |                                                            |4|
|px|              SURFACE CANVAS 1264 × 1024                    |p|
|  |              (one capsule per viewport, scroll-snap)       |x|
|  |                                                            | |
|  |   ┌ overlay header 28 px (auto-hide) ────────────────────┐ | |
|  |   └──────────────────────────────────────────────────────┘ | |
|  |                                                            | |
|  |   ┌ overlay telemetry strip 28 px (auto-hide) ───────────┐ | |
|  |   └──────────────────────────────────────────────────────┘ | |
|  |   ┌ TERMINAL DRAWER 240 px overlay (collapsible) ────────┐ | |
|  |   │ [Claude Code ▸ srf-ng-0] [Gemini] [+]           [_]  │ | |
|  |   └──────────────────────────────────────────────────────┘ | |
+--+------------------------------------------------------------+-+ y=1064
```

In 1/6 mode the stack shows **exactly one card per viewport**. The 40 px global bar doubles as the focused card's header: identity, isolation tier, operation mode, record button, PBX extension, port pair, compact telemetry, and a card pager (`◀ n/N ▶`). Everything else is overlay chrome inside the canvas and never shrinks the remote framebuffer.

### 1.4 Macro layout, 1/3 dual mode

```
+-----------------------------------------------------------------+ y=0
| GLOBAL BAR 40 px   (workspace, host telemetry, card A identity)  |
+--+------------------------------------------------------------+-+ y=40
|  |                 CARD A · 1264 × 1024                        | |
+--+------------------------------------------------------------+-+ y=1064
| CARD BAR 40 px     (card B identity, tier, mode, REC, ext)      |
+--+------------------------------------------------------------+-+ y=1104
|  |                 CARD B · 1264 × 1024                        | |
+--+------------------------------------------------------------+-+ y=2128
```

The seam between the two physical tiles falls at y = 1064, exactly on the card-B bar's top edge, so no remote pixel is ever split across the GNOME tile boundary.

### 1.5 Geometry tokens

```css
:root {
  --win-w: 1280px;            /* outer window, informative */
  --dom-w: 1271px;            /* measured innerWidth */
  --bar-h: 40px;
  --canvas-w: 1264px;
  --canvas-h: 1024px;         /* 1/6 and 1/3 dual */
  --canvas-h-tall: 2080px;    /* 1/3 tall */
  --gutter-left: 3px;
  --gutter-right: 4px;
  --overlay-head-h: 28px;
  --overlay-foot-h: 28px;
  --drawer-h: 240px;
  --radius-chrome: 6px;
}
```

A single module `cockpit/frontend/src/lib/geometria.ts` exports these numbers; no component recomputes them. It reads `window.innerWidth/innerHeight` once at startup and on resize, and selects the mode by DOM height (`≥ 2000 → 1/3`, otherwise `1/6`).

### 1.6 Off-nominal widths

| DOM width | behaviour |
|---|---|
| ≥ 1264 px | pixel-exact canvas, full chrome |
| 960–1263 px (window resized by the WM, popped-out card) | aspect-fit scaling of the canvas with a visible `SCALED ×0.nn` badge; remote framebuffer is **not** resized automatically |
| 640–959 px | same as above plus compact bar (icons only) |
| < 640 px | viewports withheld; telemetry-only rail with the message "widen to operate" |

Remote resize happens only on an explicit mode change (1/6 ⇄ 1/3), through a latest-wins queue with 150 ms debounce, never on incidental window-manager jitter.

---

## 2. Vertical Multislot Stack

### 2.1 Permanent mounting invariant

```
State(Folded)      ⇒ CSS(display: none)               NEVER DOM(unmount)
State(OffViewport) ⇒ CSS(content-visibility: hidden)   NEVER DOM(unmount)
```

Unmounting a surface iframe destroys the Xpra WebSocket and the client keyboard focus, and restoring an active desktop surface cost **16.2 s** in v1 [MEASURED]. Therefore:

- No surface is wrapped in `{#if}`.
- Virtualization applies to card metadata and telemetry, never to the live viewport element of a running capsule.
- Screen switching hides slots; orphaned slots migrate to `PANTALLA_PRIMERA`; closing a screen migrates its slots to `herederaDe(pantallas, idCerrada)`; the workspace never drops below one screen.
- Off-viewport cards call `adapter.pause(true)`: the socket stays warm, painting stops.

### 2.2 Scroll model

| mode | model |
|---|---|
| 1/6 | `scroll-snap-type: y mandatory`; each card is exactly 1024 px tall; the pager in the global bar and `PageUp/PageDown` move one card |
| 1/3 dual | `scroll-snap-type: y mandatory` with snap points every 1064 px (card + card bar); two cards visible |
| 1/3 tall | one card per viewport, 2080 px tall |

Height index: Fenwick (prefix-sum) tree, `O(log N)` lookup and update, because overlay state and fold state change card heights continuously. Focus is preserved with a roving `tabindex`; a card holding focus is never recycled.

Frame budget: the panel runs at 119.88 Hz (8.34 ms) [MEASURED]. The acceptance threshold is p95 ≤ 16.6 ms (a 60 Hz floor); 8.34 ms is the stretch target and is reported, not gated.

### 2.3 One WebGL2 context

WebKitGTK evicts the oldest context when a 17th is created. The cockpit owns **exactly one** `webgl2` context in the shell; cards that need GPU compositing render into FBOs or scissored viewports of it. Xpra HTML5 cards use the iframe adapter and consume no context.

Context-loss state machine: `webglcontextlost` → `preventDefault()`, stop rAF, keep CPU-side descriptors; `webglcontextrestored` → recompile, reallocate, reload atlases, resume. Do not hardcode `WEBKIT_DISABLE_DMABUF_RENDERER=1`; probe `$XDG_SESSION_TYPE` and `/dev/dri` first, then consider `WEBKIT_DMABUF_RENDERER_DISABLE_GBM=1`.

---

## 3. Capsule Cards

| archetype | isolation | render path | network boundary | primary telemetry | control latency [TARGET] |
|---|---|---|---|---|---|
| Browser | Docker, 14 doors | Xpra HTML5 in a sandboxed cross-origin iframe | `127.0.0.1:1002s` + authenticated CDP `127.0.0.1:922s` | CDP gates, DOM nodes, JS heap | ≤ 25 ms |
| Desktop | Docker + Xvfb + Openbox | Xpra X11 over WebSocket | `127.0.0.1:1002s`, no CDP | X11 clients, window geometry | ≤ 30 ms |
| MicroVM | QEMU/KVM, vCPUs pinned to X925 | guest Xpra through restricted user-net `hostfwd` | `127.0.0.1:1002s` only; guest has no egress | vCPU, guest RAM, V-gates | ≤ 25 ms [TARGET, UNMEASURED] |
| Terminal | Newton cage, sibling cgroup | xterm.js DOM renderer | PTY over loopback WebSocket | PIDs, cgroup memory, exit code | ≤ 5 ms |

### 3.1 Chrome inside the canvas

- **Overlay header, 28 px**, top of the canvas: card title, class glyph, split/pop/fold/close. Visible on pointer hover over the top 64 px, on keyboard focus, or when pinned; auto-hides after 2 s otherwise.
- **Overlay telemetry strip, 28 px**, bottom of the canvas: CPU, RAM, port pair, gate pills. Pinned automatically whenever health ≠ `healthy`.
- Both overlays use `--surface-cockpit` at 88 % opacity with a 1 px `--border-subtle` rule and never capture pointer events outside their own bounds, so clicks on the remote surface are never swallowed.

### 3.2 Viewer adapter contract

```ts
export interface ViewerAdapter {
  mount(host: HTMLElement): Promise<void>;
  setViewOnly(value: boolean): void;
  fitLocal(): void;          // CSS aspect-fit only when DOM width < 1264
  focus(): void;
  pause(paused: boolean): void;
  disconnect(): void;
}
```

Implementations: `XpraFrameAdapter` (`<iframe sandbox="allow-scripts allow-same-origin allow-pointer-lock">`, fixed CSS size 1264 × 1024 or 1264 × 2080) and `TermAdapter` (xterm.js DOM renderer, 2,000-line scrollback, degrade to plain-text streaming beyond 56 instances).

### 3.3 Badges

| class | values | token | meaning |
|---|---|---|---|
| isolation tier | `DOCKER L2` · `KVM HARDWARE` · `PTY JAULA` | cyan · violet · slate | boundary type |
| operation mode | `READ-ONLY` · `OPERATOR-CONTROL` · `AGENT-HELD` · `SWITCHING…` | amber `#FFB300` · emerald `#00E676` · crimson `#FF3366` · amber pulse | who can act |
| health | `HEALTHY` · `ATTACHING…` · `DEGRADED` · `BREACH` · `ZOMBIE` | emerald · amber pulse · amber · red blink ×3 · muted | liveness and quarantine |
| gates | `G-AUTH` `G-HUMAN` `G-ATTACH` `G-SUBMIT` `G-COSECHA` · `V-A…V-I` | emerald / grey pills | CDP ladder · MicroVM gates |
| scale | `SCALED ×0.nn` | amber outline | canvas not pixel-exact |

### 3.4 Tokens (WCAG AAA dark)

```css
--canvas-void:#07090E; --surface-obsidian:#0E131F; --surface-cockpit:#161D2E;
--border-subtle:#222D42; --border-bold:#3B4B6E;
--text-polar:#F4F6FC;   /* 18.5:1 */
--text-silver:#94A3B8;  /*  7.2:1 */
--text-muted:#64748B;   /*  4.6:1 large text only */
--accent-cyan:#00E5FF; --accent-amber:#FFB300; --accent-crimson:#FF3366;
--accent-emerald:#00E676; --accent-violet:#B388FF;
--font-mono:"JetBrains Mono","SF Mono",Menlo,Consolas,monospace;
--font-sans:"Inter",-apple-system,"Segoe UI",sans-serif;
--text-2xs:10px/14px var(--font-mono); --text-xs:11px/16px var(--font-mono);
--text-sm:12px/18px var(--font-sans);  --text-base:13px/20px var(--font-sans);
--text-lg:15px/22px var(--font-sans);
```

Contrast ratios above are cited from the SUB_05 shard and re-measured by U-20 (`medir-contraste.mjs`); the mode badge contrast is a safety invariant. Numeric telemetry uses `font-variant-numeric: tabular-nums`.

### 3.5 CLS = 0 bootstrap

A synchronous `<script>` in `<head>` resolves theme and font scale before first paint and adds `.initializing`, which suppresses transitions until hydration. U-18's contrast proves the shift appears without it.

---

## 4. Read-Only ⇄ Operator Hot Switch

`xpra control :100 readonly` does not exist in Xpra 3.1.x. The switch recycles only the streaming layer through the frozen v1 script:

```
persistent, never restarted : Xvfb :100 · Openbox · Chromium · CDP 127.0.0.1:9222
recycled                    : Xpra layer, `xpra-layer.sh readonly yes|no` via Engine API exec
    TERM → wait → rm pidfile → 0.2 s → start --use-display --readonly=<v> → poll HTTP 200
    total < 800 ms [MEASURED v1]
```

UI during the switch:

1. The mode badge flips immediately to `SWITCHING…` (amber pulse).
2. The iframe is neither reloaded nor unmounted; it keeps its last frame under a 6 % cyan scanline sweep.
3. The cockpit polls the slot's Xpra port every 100 ms; on the first HTTP 200 it performs one `fitLocal()` and the three-pass focus transfer (0 / 120 / 400 ms).
4. Success settles to `OPERATOR-CONTROL` (2 px emerald border) or `READ-ONLY` (1 px amber border).
5. After 3 s without success the badge becomes `DEGRADED` and the literal backend error is shown; it never silently reverts.

Zero-click-loss: the embedded viewer posts `{tipo:'superficie:pointerdown'}` to the host; the host activates and focuses the frame, except while an agent holds the lease (`AGENT-HELD`), so takeover is always an explicit verb.

Input isolation: agent input is CDP `Input.insertText` / `DOM.setFileInputFiles`; operator input is XTEST through Xpra only while `readonly=no`; the clipboard is disabled at server, client URL, display and prompt layers. **No paste affordance exists anywhere in the surface UI.**

MicroVM cards use the same verbs; the guest Xpra is restarted inside the guest through the authenticated virtio-serial control channel instead of Engine API exec.

---

## 5. Tiling and Controls

Split grammar: persistent binary split tree with Q16 fixed-point ratios.

```json
{"type":"split","direction":"vertical","ratio_q16":32768,
 "left":{"type":"leaf","slot_id":"srf-ng-0"},
 "right":{"type":"leaf","slot_id":"srf-ng-1"}}
```

| mode | splits allowed | reason |
|---|---|---|
| 1/6 | none inside a card; use the pager | a 1264 px canvas split in two is below useful width for a browser |
| 1/3 dual | vertical split is the layout itself | two 1264 × 1024 cards |
| popped-out window | horizontal and vertical | window size chosen by the operator |

Per-card verbs: `Pop out` (own OS window, same slot, socket preserved), `Fold`, `Pin overlays`, `Switch mode`, `Record`, `PBX`, `Close` (full teardown ladder with a confirmation showing what will be destroyed).

Splitters are ARIA `role="separator"` with arrow-key resizing in 8 px steps.

---

## 6. CLI Agent Terminal Drawer

- **240 px** overlay anchored to the bottom of the active canvas; collapsible to a 12 px grab handle; never resizes the remote framebuffer.
- Header: tabs (`Claude Code`, `Gemini CLI`, `bash`) each bound to one surface, shown as `▸ srf-ng-N`.
- DOM renderer only; `CanvasAddon` is refused by `termguard.ts` because a WebKitGTK compositor hang throws no catchable error.
- Scrollback 2,000 lines; beyond 56 interactive instances panes degrade to plain-text streaming.
- Writes micro-batched per `requestAnimationFrame`; a hidden drawer queues bytes and schedules no frames.
- Mount effect wrapped in `untrack(...)` (v1 measured 1,001 remounts in one frame without it).
- Right button swallowed at capture phase; IME composition clears the hidden textarea to avoid doubled characters.

---

## 7. Synchronized OpenFresnel Recording

One `● REC` control in the global bar (1/6) or in the card bar (1/3 dual). Pressing it must create four artifacts within the first second:

```
<raiz>/<YYYYMMDD-HHMMSS>-<capsule>/
├── video-000.mp4      H.264 15 fps yuv420p (h264_nvenc → libx264 ultrafast fallback)
├── eventos.jsonl      privacy-sanitized events, single writer
├── FLUJO.md           operator intent, append-only below an immutable marker
└── manifiesto.json    starts as estado:"incompleta"
```

The recorder is the existing OpenFresnel `grabador` CLI (`iniciar|parar|estado --raiz --xid --titulo --session-id`, reads `DISPLAY` from the environment [MEASURED]), reached through the `srfd` launcher allowlist.

| capsule | recorded window | id shown in the tooltip |
|---|---|---|
| any card in 1/6 mode | the cockpit window on `:1` | hex XID of the Wails window |
| a popped-out card | that card's own window on `:1` | its hex XID |

XID selection keeps only mapped, non-override-redirect windows with area > 0 and takes the maximum area; **an exact tie is an error** (`grabador_objetivo_ambiguo`) and the UI asks the operator to choose.

Button states: `idle` (outline), `no target` (disabled, never hidden), `starting` (amber pulse), `recording` (crimson dot + monotonic `mm:ss`), `stopping` (amber pulse), `sealed` (emerald check, then a `desfase_ms` chip — or `desfase n/a` when the clapperboard could not run).

Privacy is structural: only control literals of standard interactive roles are recorded; free text is reduced to role and length. The tooltip states this.

---

## 8. OpenSwitchboard PBX Controls

`sbd` v1.0.0 provides `register`, `phonebook`, `dial`, `send`, `read` [MEASURED]; `srfd` adds `hold`, `snoop`, `whisper` and `barge` on its side (DEC-17).

Jack strip: a 44 px row that slides over the top of the drawer when opened from the `ext` field of the bar.

| range | role | rendering |
|---|---|---|
| 100 | `OPERATOR` | crown glyph, pinned first |
| 101–104 | `BUILDER_A` · `WORKER` · `BUILDER_B` · `ARBITER` | model chip + role chip |
| 201–299 | one-shot workers | dimmed, auto-removed on exit |
| 300–699 | OpenSuperficies capsules | the card's `ext` field |
| 900–999 | conference rooms | room rows |

| control | cost | semantics | confirmation |
|---|---|---|---|
| Snoop | 0 tok | read-only mirror opens a `MIRROR` drawer tab; the agent is not told | none |
| Whisper | ≤ 45 tok | private injection, absent from conference logs | none |
| Hold | 0 tok | extension turns amber `ON_HOLD`; dispatch suspended | none |
| Barge-in | 0 tok | S2 emergency band | type the extension number |

Barge-in renders its five steps as a visible ladder: control-class dispatch → `SIGSTOP` to the PGID → epoch + 1 → line diverted to the operator → WAL checkpoint fsynced. After step 3 every lease of that agent is dead; every affected card repaints from `AGENT-HELD` to `OPERATOR-CONTROL` in the same frame.

Conference composer: exactly the closed act set that `sbd` v1.0.0 accepts (`PlazaBook.go`) and that the OpenFresnel Plaza uses (`apendar.py`): `open, claim, refute, evidence, question, answer, vote, handoff, verdict, ack` [MEASURED]. The SUB_10 list (`propose, concede, commit, delegate, inquire`) is refuted (R-34). `refute` requires evidence; `claim` requires `[MEASURED]`, `[CITED]` or `[TARGET]`. Messages render in Lamport order with slug tie-break, in a dynamic-height virtualized timeline with a manual scroll anchor.

---

## 9. Motion

| interaction | duration | easing |
|---|---|---|
| focus ring | 150 ms | `cubic-bezier(.2,0,0,1)` |
| mode switch badge | 800 ms pulse loop until confirmed | `ease-in-out` |
| overlay show / hide | 120 ms | `ease-out` |
| fold / unfold | 180 ms, height only | `cubic-bezier(.4,0,.2,1)` |
| drawer | 160 ms slide | `cubic-bezier(.4,0,.2,1)` |
| breach alert | 600 ms × 3, then steady | `steps(2)` |

`prefers-reduced-motion: reduce` replaces every pulse, sweep and blink with a static state.

---

## 10. TypeScript Contracts

```ts
export type IsolationTier = 'docker_l2' | 'kvm_hardware' | 'pty_jaula';
export type OperationMode = 'read_only' | 'operator_controlled' | 'agent_locked' | 'switching';
export type HealthStatus  = 'healthy' | 'attaching' | 'degraded' | 'breach' | 'zombie';
export type Archetype     = 'browser' | 'desktop' | 'microvm' | 'terminal';
export type WindowMode    = 'tile_1_6' | 'column_1_3_tall' | 'column_1_3_dual';

export interface Geometry {
  mode: WindowMode;
  domWidth: number;          // 1271 nominal
  domHeight: number;         // 1064 or 2128 nominal
  canvasWidth: 1264;
  canvasHeight: 1024 | 2080;
  scaled: boolean;           // true when domWidth < 1264
  scale: number;             // 1 when pixel-exact
}

export interface SurfaceTelemetry {
  cpuPercent: number; memoryBytes: number; memoryLimitBytes: number;
  networkRxRateBps: number; networkTxRateBps: number;
}

export interface GateStatus {
  cdp?: { auth: boolean; human: boolean; attach: boolean; submit: boolean; harvest: boolean };
  microvm?: Record<'A'|'B'|'C'|'D'|'E'|'F'|'G'|'H'|'I', boolean>;
}

export interface RecordingState {
  recording: boolean; sessionId: string; targetXid: string;
  sinceMonoMs: number; offsetMs: number | null; verdict: string;
}

export interface PbxBinding {
  extension: number;                       // 300..699 for capsules
  role: string;
  holder: string | null;                   // agent slug holding the lease
  state: 'on_hook' | 'ringing' | 'connected' | 'on_hold' | 'barged';
  epoch: number;
}

export interface SurfaceCapsule {
  id: string;                              // "srf-ng-<slot>"
  name: string;
  archetype: Archetype;
  tier: IsolationTier;
  mode: OperationMode;
  health: HealthStatus;
  slot: number;                            // 0..79
  xpraPort: number;                        // 10020 + slot
  cdpPort: number | null;                  // 9220 + slot, browser only
  telemetry: SurfaceTelemetry;
  gates: GateStatus;
  recording: RecordingState;
  pbx: PbxBinding | null;
  poppedOut: boolean;
  occluded: boolean;                       // hidden, socket warm, NEVER unmounted
  createdAt: string;
}
```

High-frequency frames bypass reactivity through a non-reactive mailbox (`latestBuffer`, `publishedSeq`, `consumedSeq`); `$state` is for low-frequency metadata only. Internal binary frames use a fixed little-endian header (`"SRF2"` magic, version, stride, count, seq, ms, 12 reserved bytes) followed by fixed-size records.

---

## 11. Acceptance Criteria (B-31 decomposition)

| # | criterion | instrument |
|---|---|---|
| F-01 | 1/6: window 1280×1064, DOM 1271×1064, canvas 1264×1024, gutters 3/4 px | `scripts/ng/medir-cls.mjs --modo 1/6` |
| F-02 | 1/3: DOM 1271×2128; tall canvas 1264×2080; dual = two 1264×1024 with a 40 px card bar at y = 1064 | `scripts/ng/medir-cls.mjs --modo 1/3` |
| F-03 | CLS = 0 on cold start | `medir-cls.mjs` |
| F-04 | exactly one live WebGL2 context with 24 cards | `medir-cls.mjs` |
| F-05 | p95 frame ≤ 16.6 ms while paging 24 cards (8.34 ms reported) | `scripts/ng/medir-scroll.mjs` |
| F-06 | zero surface unmounts across fold, screen switch, paging | `medir-scroll.mjs` |
| F-07 | switch < 800 ms, iframe neither reloaded nor unmounted | `scripts/ng/medir-contraste.mjs --conmutar-slot` |
| F-08 | all text tokens AAA except `--text-muted` (large text only) | `medir-contraste.mjs --tokens` |
| F-09 | 56 panes on the DOM renderer, ≤ 1 remount each, drawer 240 px | `scripts/ng/medir-terminal.mjs` |
| F-10 | four recording artifacts within 1 s of `t0` | U-16 evidence |
| F-11 | barge-in repaints every affected card in one frame | U-17 + U-20 tests |
| F-12 | reduced motion removes every loop | U-20 tests |
| F-13 | no paste handler on any surface host | static scan in `cards.test.ts` |
| F-14 | operator smoke check in the real Wails/WebKitGTK window | `FIRMA_OPERADOR` journal line |

Automated measurements run in Playwright Chromium 1.58.0 headless (DEC-18); F-14 is the WebKitGTK confirmation.
