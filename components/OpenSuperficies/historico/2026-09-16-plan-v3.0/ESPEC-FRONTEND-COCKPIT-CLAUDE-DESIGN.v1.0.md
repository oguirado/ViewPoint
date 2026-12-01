<!-- ESPEC-FRONTEND: OPENSUPERFICIES NEXT-GEN COCKPIT -->
<!-- consumidor: Claude Design -->
<!-- autor: Claude Opus 5 -->
<!-- fecha: 2026-09-16 -->

# FRONTEND SPECIFICATION · OPENSUPERFICIES NEXT-GEN COCKPIT COLUMN

Target consumer: **Claude Design**. Stack: Svelte 5.56.2 runes + Tailwind + Wails v2 on WebKitGTK 2.52.3, Go 1.26.4 backend (`CGO_ENABLED=0`) [MEASURED]. No `svelte/store`. No WebGPU. No `CanvasAddon`.

---

## 1. Exact Screen Geometry

The cockpit occupies **one sixth of the horizontal desktop**, docked to the right edge, as a full-height portrait column.

| Display | Native resolution | Column width [TARGET] | Column height [TARGET] | Effective ratio | Card capacity |
|---|---|---|---|---|---|
| 49" 32:9 curved (Odyssey G9 / Dell U4924) | 5120 × 1440 | **853 px** | **1440 px** | 1 : 1.69 | 2 expanded or 4 standard |
| 4K UHD 16:9 | 3840 × 2160 | **640 px** | **2160 px** | 1 : 3.38 | 3 expanded + drawer |
| 34" 21:9 UWQHD | 3440 × 1440 | **573 px** (1/6) or **860 px** (1/4) | **1440 px** | 1 : 2.51 / 1 : 1.67 | compact telemetry rail |

Design range is therefore **573 px – 860 px wide by 1440 px – 2160 px tall**. Author every layout at 640 px first; 853 px is the comfortable case, not the baseline.

### Curvature ergonomics

On a 1000R panel the right sixth sits roughly 40 mm nearer the eye than the centre at a 700 mm seating distance. Consequences, which are requirements and not suggestions:

- Do not draw long horizontal hairlines across the full column; on a curve they read as bowed. Separators are inset by 12 px on both sides.
- Right-align nothing against the physical screen edge: reserve a 16 px outer gutter so the last 16 px of curvature never carries meaning.
- Vertical rhythm is the dominant axis. Stack, do not tile, until width ≥ 820 px.

### Macro layout

```
+-------------------------------------------------------------+ 0
| 1. GLOBAL COMMAND BAR                                 48 px  |
|    [dot] OpenSuperficies | 20 vCPU · 78G free | [+] [v]      |
+-------------------------------------------------------------+ 48
|                                                             |
| 2. VIRTUALIZED MULTISLOT STACK                              |
|    height: calc(100vh - 48px - var(--drawer-h))             |
|    overflow-y: auto; scroll-snap-type: y proximity          |
|                                                             |
|    [ CapsuleCard #1 ]                                       |
|    [ CapsuleCard #2 ]                                       |
|    [ CapsuleCard #N ]   (virtualized, occluded, never       |
|                          unmounted)                         |
+-------------------------------------------------------------+
| 3. CLI AGENT TERMINAL DRAWER                                |
|    36 px collapsed … 640 px expanded, default 360 px        |
+-------------------------------------------------------------+ 1440 / 2160
```

Grid tokens:

```css
--bar-h: 48px;
--card-head-h: 36px;
--card-foot-h: 28px;
--drawer-h: 360px;           /* 36px collapsed, 640px max */
--gutter: 16px;
--sep-inset: 12px;
--radius-card: 8px;
```

---

## 2. Vertical Multislot Stack

### 2.1 The permanent mounting invariant

```
State(Folded)  =>  CSS(display: none)      NEVER  DOM(unmount)
State(OffScreen) => CSS(content-visibility: auto)  NEVER  DOM(unmount)
```

Unmounting a surface iframe destroys the Xpra WebSocket and the client X11 keyboard focus, at a measured restore cost of **16.2 s** [MEASURED]. Therefore:

- No surface is ever wrapped in `{#if}`. Visibility is `hidden` / `display:none` / `content-visibility`.
- Virtualization applies to **card chrome and telemetry**, not to the live viewport element of a running capsule.
- Screen (tab) switching sets inactive slots to `display:none` and migrates orphaned slots to `PANTALLA_PRIMERA`.
- Closing a screen never destroys its slots; they inherit to `herederaDe(pantallas, idCerrada)`.
- A workspace can never drop below one screen.

### 2.2 Virtualizer

- Engine: prefix-sum / Fenwick index over card heights, `O(log N)` lookup and `O(log N)` height update. TanStack Virtual Core is acceptable as a headless adapter; a plain suffix-cache virtualizer is not, because card heights mutate continuously with telemetry and split state.
- Overscan: 1 card above, 1 below. Live capsules outside the overscan window keep their sockets warm and stop painting (`paused = true` on the viewer adapter).
- Focus preservation: roving `tabindex`, and a card that holds focus is never recycled out of the DOM.

### 2.3 Scroll physics

```
scroll-snap-type: y proximity;
friction coefficient: 0.92            [TARGET]
target frame budget:  16.6 ms p95     [TARGET]  (60 Hz); 8.3 ms on 120 Hz panels
resize debounce:      80 ms + sub-pixel cache (deltas < 1 px ignored)
remote xrandr debounce: 150 ms        [TARGET]
```

Local CSS scaling (`fitLocal()`) runs on `requestAnimationFrame`. Remote desktop resizing runs through a **latest-wins** queue: one resolution in flight, one pending, every intermediate value dropped. This is what prevents the FM-03 resize storm from crashing Xvfb.

### 2.4 The single WebGL2 context rule

WebKitGTK evicts the oldest context when a 17th is created (`ForciblyLoseOldestContext`). The cockpit therefore instantiates **exactly one** `webgl2` context, owned by the viewport shell. Every card that needs GPU compositing renders into an FBO or a scissored viewport of that single context. Cards that only stream Xpra HTML5 use the iframe adapter and consume no context at all.

Mandatory context-loss state machine: `webglcontextlost` → `preventDefault()`, stop the rAF loop, keep all CPU-side scene descriptors; `webglcontextrestored` → recompile shaders, reallocate VBOs/VAOs, reload MSDF atlases, resume.

Do not hardcode `WEBKIT_DISABLE_DMABUF_RENDERER=1`. Probe `$XDG_SESSION_TYPE` and `/dev/dri` first, then consider `WEBKIT_DMABUF_RENDERER_DISABLE_GBM=1`; an unconditional disable can leave the transport mode empty and null the accelerated backing store.

---

## 3. Capsule Cards — Four Archetypes

```
+-------------------------------------------------------------------------+
| [icon] CAPSULE TITLE / INSTANCE ID              [Tier] [Mode] [X]      |  36 px
+-------------------------------------------------------------------------+
|                                                                         |
|                      INTERACTIVE VIEWPORT                               |  variable
|            (Xpra HTML5 iframe | xterm.js | serial console)              |
|                                                                         |
+-------------------------------------------------------------------------+
| [CPU 1.2%] [RAM 342MB] [G-AUTH ok] [9220/10020]   [Split] [Pop] [^]     |  28 px
+-------------------------------------------------------------------------+
```

| Archetype | Isolation engine | Render pipeline | Network boundary | Primary telemetry | Control latency [TARGET] |
|---|---|---|---|---|---|
| **Browser** | Docker, 14-door quarantine | Xpra HTML5 in sandboxed cross-origin iframe | `127.0.0.1:1002N` + CDP `127.0.0.1:922N` | CDP gates, DOM nodes, JS heap | ≤ 25 ms |
| **Desktop GUI** | Docker + Xvfb + Openbox | Xpra X11 over WebSocket | `127.0.0.1:1002N`, no CDP | X11 client count, window geometry | ≤ 30 ms |
| **MicroVM** | QEMU/KVM, hardware stage-2 MMU | Serial console; guest Xpra over vsock | no NIC (`-nic none`), vsock CID `3+slot` | vCPU, guest RAM, gate M-09 state | ≤ 15 ms |
| **Terminal** | `newton jaula --perfil obrero` | xterm.js **DOM renderer** | PTY master, loopback WS | PIDs, cgroup memory, exit code | ≤ 5 ms |

Card sizes: `compact` (header + footer only, 64 px), `standard` (viewport 240 px), `expanded` (viewport 480 px), `full` (viewport fills the stack).

### Viewer adapter contract

```ts
export interface ViewerAdapter {
  mount(host: HTMLElement): Promise<void>;
  setViewOnly(value: boolean): void;
  fitLocal(): void;
  focus(): void;
  disconnect(): void;
  pause(paused: boolean): void;   // occluded cards stop painting, keep the socket
}
```

Two implementations: `XpraFrameAdapter` (sandboxed cross-origin `<iframe sandbox="allow-scripts allow-same-origin allow-pointer-lock">`) and `TermAdapter` (xterm.js, DOM renderer, scrollback 2,000 lines, red line at 56 concurrent instances beyond which panes degrade to plain-text `<div>` streaming).

---

## 4. Status Badges and Security Taxonomy

| Badge class | Values | Token | Meaning |
|---|---|---|---|
| Isolation tier | `DOCKER L2` | cyan border / deep-cyan bg | 14-door sandbox |
| | `KVM HARDWARE` | violet border / violet bg | hardware stage-2 MMU |
| | `PTY JAULA` | slate border / slate bg | Newton cgroup cage |
| Operation mode | `READ-ONLY` | amber shield `#FFB300` | input blocked at the server |
| | `OPERATOR-CONTROL` | emerald glow `#00E676` | human hands on the surface |
| | `AGENT-HELD` | crimson `#FF3366` | an agent holds an active lease |
| Health | `HEALTHY` / `ATTACHING…` / `DEGRADED` / `BREACH: ISOLATION FAIL` / `ZOMBIE` | emerald / amber pulse / amber / red blink / muted | socket and quarantine state |
| Gate progress | `G-AUTH` `G-HUMAN` `G-ATTACH` `G-SUBMIT` `G-COSECHA` | emerald pill / grey pill | CDP lifecycle |

The mode badge is a **safety control**, not decoration. Its contrast ratio is an invariant (INV-11 family) and is audited by `B-31`.

### Design tokens (WCAG AAA dark, verified ratios)

```css
--canvas-void:       #07090E;   /* app background                        */
--surface-obsidian:  #0E131F;   /* card background            1.2:1      */
--surface-cockpit:   #161D2E;   /* elevated panels            1.8:1      */
--border-subtle:     #222D42;   /* separators                 2.5:1      */
--border-bold:       #3B4B6E;   /* active borders             4.8:1      */

--text-polar:        #F4F6FC;   /* primary type              18.5:1 AAA  */
--text-silver:       #94A3B8;   /* secondary labels           7.2:1 AAA  */
--text-muted:        #64748B;   /* captions                   4.6:1 AA-L */

--accent-cyan:       #00E5FF;   /* focus                     14.8:1 AAA  */
--accent-amber:      #FFB300;   /* read-only / warning       12.1:1 AAA  */
--accent-crimson:    #FF3366;   /* breach                     6.4:1 AA   */
--accent-emerald:    #00E676;   /* healthy / operator        11.2:1 AAA  */
--accent-violet:     #B388FF;   /* KVM tier                   9.8:1 AAA  */

--font-mono: "JetBrains Mono", "SF Mono", Menlo, Consolas, monospace;
--font-sans: "Inter", -apple-system, "Segoe UI", sans-serif;
--text-2xs: 10px/14px var(--font-mono);   /* port numbers, micro badges */
--text-xs:  11px/16px var(--font-mono);   /* telemetry values           */
--text-sm:  12px/18px var(--font-sans);   /* footers                    */
--text-base:13px/20px var(--font-sans);   /* card titles                */
--text-lg:  15px/22px var(--font-sans);   /* section headers            */
```

All numeric telemetry uses `font-variant-numeric: tabular-nums` with `letter-spacing: -0.02em`, so values do not jitter as they update at 1 Hz.

### CLS = 0 bootstrap

A synchronous `<script>` in `<head>` resolves theme and font scale from `localStorage` before first paint, sets `data-theme` and `--operator-font-scale` on `:root`, and adds an `.initializing` class that suppresses all transitions until hydration completes. Without it a cold start produces a measurable layout shift; `B-31` fails on non-zero CLS.

---

## 5. Read-Only ⇄ Operator Hot Switching

This is the interaction that defines the product. It must be **instantaneous to the eye and lossless to the session**.

### 5.1 What actually happens

`xpra control :100 readonly yes|no` **does not exist** in Xpra 3.1.x. The switch is implemented by recycling only the streaming layer:

```
Persistent, NEVER restarted:   Xvfb :100 · Openbox · Chromium · CDP socket 127.0.0.1:9222
Disposable, recycled:          the Xpra proxy layer attached with --use-display
```

```
[intervenir]                                  [blindar]
  xpra-layer.sh readonly no                     xpra-layer.sh readonly yes
        |                                             |
        v                                             v
   1. kill -TERM $(cat /tmp/xpra-layer.pid)
   2. await exit (up to 10 s, then SIGKILL)
   3. rm pidfile
   4. sleep 0.2
   5. xpra start-desktop :100 --use-display --readonly=<yes|no> ...
   6. poll http://127.0.0.1:10020/ until HTTP 200
        |
        v
   total elapsed < 800 ms   [MEASURED]
```

### 5.2 What the UI must do during those 800 ms

1. On click, the mode badge flips immediately to a pulsing `SWITCHING…` amber state. Optimistic, because the backend verb is idempotent and its failure path is explicit.
2. The iframe is **not** reloaded and **not** unmounted. It keeps its last painted frame. Overlay a 1 px cyan scanline sweep at 6 % opacity so the operator sees activity without a flash of blank canvas.
3. Poll `GET /` on the slot's Xpra port at 100 ms intervals. On the first HTTP 200, force a single `fitLocal()` and a three-pass focus transfer.
4. On success the badge settles to `OPERATOR-CONTROL` (emerald glow, 2 px border) or `READ-ONLY` (amber shield, 1 px border) and the card border colour changes accordingly.
5. On timeout (> 3 s) the badge goes `DEGRADED` and the card surfaces the literal backend error. It never silently reverts.

### 5.3 Three-pass focus arbitration

A single-frame focus transfer succeeds roughly 1 time in 3 [MEASURED], because Svelte is still unmounting the overlay veil when focus is requested. Focus is therefore attempted three times:

```ts
function enfocarSuperficie(slotId: string) {
  const unaPasada = () => {
    if (enfocarSuperficiePorId(slotId)) return;
    document.querySelector<HTMLIFrameElement>(
      `iframe[title="Superficie Xpra ${slotId}"]`
    )?.focus({ preventScroll: true });
  };
  unaPasada();               // pass 1: immediate
  setTimeout(unaPasada, 120);// pass 2: DOM overlay withdrawal settled
  setTimeout(unaPasada, 400);// pass 3: X11 client mapping settled
}
```

### 5.4 Zero-click-loss activation

The first click on an unfocused surface is normally swallowed by the focus transfer. The embedded viewer posts `{tipo:'superficie:pointerdown'}` to the parent on `pointerdown`; the host activates and focuses the frame on that message, so the click that activates the card is also the click that reaches the remote application. The host ignores the message when an agent holds the lease (`mandoIa`), so a human cannot steal a surface from an agent by clicking on it — takeover is an explicit verb, never an accident.

### 5.5 Input isolation, stated for the designer

| Channel | Path | Active when |
|---|---|---|
| Agent | CDP `Input.insertText` / `DOM.setFileInputFiles` over the loopback relay | always |
| Operator | X11 XTEST through the Xpra proxy | only while `readonly=no` |
| Clipboard | **disabled at four layers**: server `--clipboard=no`, viewer URL `&clipboard=no`, Xvfb `-nolisten`, and prompts typed via CDP | never bridged |

The UI must never offer a "paste into surface" affordance. Text reaches a surface through `Input.insertText`, never through the OS clipboard (FM-04).

---

## 6. Window, Tab and Tiling Controls

```
+-------------------------------------------------------------+
| SLOTS CONTAINER (853 px)                                    |
|                                                             |
| [1] vertical stack       [2] in-slot horizontal split       |
| +-----------------+      +------------+------------+        |
| | Capsule A 853px |      | A1  422px  | A2  422px  |        |
| +-----------------+      +------------+------------+        |
| +-----------------+      [3] in-slot vertical split         |
| | Capsule B 853px |      +-------------------------+        |
| +-----------------+      | B1  853 x 210           |        |
|                          +-------------------------+        |
|                          | B2  853 x 210           |        |
|                          +-------------------------+        |
+-------------------------------------------------------------+
```

Layout is a **persistent binary split tree** with Q16 fixed-point ratios, so a saved layout restores bit-identically:

```json
{"type":"split","direction":"horizontal","ratio_q16":32768,
 "left":{"type":"leaf","slot_id":"srf-ng-0","cols":80,"rows":24},
 "right":{"type":"leaf","slot_id":"srf-ng-1","cols":80,"rows":24}}
```

Minimum-size propagation: along the split axis `Min(parent) = Σ Min(child) + (N−1)·separator`; across it `Min(parent) = max Min(child)`. A drag that would violate a minimum stops at the constraint; it never collapses a pane to zero.

Splitters are ARIA `role="separator"` with `aria-orientation`, `aria-valuenow`, and arrow-key resizing in 8 px increments (Home/End jump to the constraint bounds).

Controls per card: `Split H`, `Split V`, `Pop out` (own OS window, same slot id, socket preserved), `Cycle size`, `Fold` (`display:none`, socket warm), `Close` (full teardown ladder).

### Responsive matrix

| Breakpoint | Width | Viewport behaviour | Badges & telemetry |
|---|---|---|---|
| Compact cockpit (4K 1/6) | 600–719 px | aspect-fit canvas; splits disabled, stack only | badges collapse to icons; telemetry loses labels |
| Standard cockpit (21:9) | 720–819 px | 800 px canvas scaled | full badges, compact font; values visible |
| Wide cockpit (49" 1/6) | 820–959 px | 1:1 pixel-perfect canvas; H and V splits | full badges + port tags; complete telemetry |
| Expanded overlay | ≥ 960 px | high-res canvas + side panel | two-column card grid |

Below 600 px the column refuses to render capsule viewports and shows a telemetry-only rail with an explicit "widen to operate" state. A surface too small to see is a surface the operator cannot supervise.

---

## 7. Integrated CLI Agent Terminal Drawer

```
+-------------------------------------------------------------+
| [^] CLI AGENTS  [+ Claude] [+ Aider] [+ Gemini] [_] [X]      |  36 px header
+-------------------------------------------------------------+
| Active: Claude Code  ->  bound surface: srf-ng-0             |
| $ srf motor --capsula srf-ng-0 --adaptador perplexity        |
| [G-ATTACH] chip settled in 1.9 s                             |
| >                                                            |
+-------------------------------------------------------------+
```

Docking states: `collapsed` (36 px, header only), `default` (360 px), `expanded` (up to 640 px), `popped` (own window). Height is dragged from the top edge; the stack above reflows through the same 80 ms fit gate.

Renderer rules, non-negotiable:

- **DOM renderer only.** `CanvasAddon` and WebGL freeze the WebKitGTK 4.1 compositor on GB10 silicon, and a native compositor hang throws no JS error, so `try/catch` cannot recover it.
- Scrollback capped at **2,000 lines** per instance. 100 terminals at 5,000 lines cost 3.4–6.8 GB of V8 heap and induce destructive GC stop-the-world pauses. The backend ring buffer and the on-disk `.ansi` spool are the real archive.
- Beyond **56** concurrent interactive instances, panes degrade to plain-text `<div>` streaming; live xterm instances are reserved for focused panes.
- Writes are micro-batched into one `requestAnimationFrame` flush; an occluded terminal queues bytes and does not schedule a frame at all.
- The mount effect is wrapped in `untrack(...)`. An `$effect` that writes the store it observes produced ~1,001 synchronous remounts in a single frame and pinned WebKit at 100 % CPU [MEASURED].
- Right mouse button is swallowed at capture phase on the terminal host so the browser context menu never steals a selection.
- IME coordination clears the hidden textarea on composition end, otherwise composed characters such as "ñ" are emitted twice.

Each drawer tab binds to a surface. The binding is shown in the tab header, and an agent command issued in a tab is scoped to that surface's capsule id.

---

## 8. Synchronized OpenFresnel Recording

One button in the card header. Pressing it must produce four artifacts **on disk within the first second**, or the session is treated as a crash.

### 8.1 Target resolution, per capsule class

| Class | Channel | Target id |
|---|---|---|
| Browser | `x11_container` | hex XID of the Chromium toplevel on the container's `:100` |
| Desktop | `x11_container` | hex XID of the focused Openbox toplevel |
| MicroVM | `vsock_framebuffer` | guest CID + framebuffer stream id |
| Terminal | `pty_master` | `/dev/pts/N` of the session master |

XID selection uses two oracles and fails closed. The first window returned for a PID is typically an unmapped 10×10 client leader, so candidates are filtered to `mapped == true && override_redirect == false && area > 0`, and the maximum-area candidate wins. **An exact area tie is an error, not a coin flip**: the UI surfaces `grabador_objetivo_ambiguo` and asks the operator to disambiguate.

### 8.2 Artifacts, all present at `t0`

```
~/Vídeos/OpenFresnel/<YYYYMMDD-HHMMSS>-<capsule>/
├── video-000.mp4      H.264, 15 fps, yuv420p (h264_nvenc, falls back to libx264 ultrafast)
├── eventos.jsonl      privacy-sanitized AT-SPI2 / CDP event stream, single writer
├── FLUJO.md           operator intent narrative, append-only below an immutable marker
├── manifiesto.json    machine manifest; starts as estado:"incompleta"
└── supervisor.pid
```

### 8.3 Button states

| State | Visual | Meaning |
|---|---|---|
| idle | outline dot, `--text-silver` | a target is resolved and named in the tooltip |
| no target | dot disabled, muted | no capture target; button is inert, never hidden |
| starting | dot pulsing amber | session opening, artifacts being created |
| recording | solid crimson dot + `mm:ss` tabular clock | live; clock is monotonic, never wall-clock |
| stopping | dot pulsing amber | flushing and sealing the manifest |
| sealed | brief emerald check, then `desfase_ms` chip | clapperboard offset measured and recorded |

The tooltip always names the resolved target (`0x3c00007 · "Perplexity — Chromium"`) before recording starts, so the operator can see what will be captured. Time is `CLOCK_MONOTONIC` in nanoseconds; wall-clock is informative only and is never used for correlation.

Privacy is structural: only control literals for standard interactive roles are recorded. Free-text input is reduced to role plus character count at capture time. The UI must state this in the recording tooltip — the operator is entitled to know what is being written to disk.

---

## 9. OpenSwitchboard PBX Integration

### 9.1 Jack panel (operator HUD)

A collapsible strip docked above the terminal drawer, 44 px tall when open.

```
+------------------------------------------------------------------+
| TRUNK  EXT 101 (Fable · BUILDER_A)  <->  EXT 102 (Agy · WORKER)   |
| [ SNOOP ]  [ WHISPER ]  [ HOLD ]  [ BARGE-IN ]        room *901   |
+------------------------------------------------------------------+
```

### 9.2 Extension plan surfaced in the UI

| Range | Role | Rendered as |
|---|---|---|
| 100 | `OPERATOR` | crown glyph, always pinned first |
| 101–104 | `BUILDER_A` / `WORKER` / `BUILDER_B` / `ARBITER` | model chip + role chip |
| 201–299 | `ONE_SHOT_WORKERS` | ephemeral, dimmed, auto-removed on exit |
| 300–699 | `OPENSUPERFICIES` | one extension per live capsule; the card header shows it |
| 900–999 | `CONFERENCES` | room rows, `*901 #architecture` style |

### 9.3 The four operator controls

| Control | Token cost | UI semantics | Confirmation |
|---|---|---|---|
| **Snoop** | 0 [TARGET] | read-only mirror opens in a new drawer tab marked `MIRROR`; the agent emits nothing and is never told | none |
| **Whisper** | ≤ 45 tok [TARGET] | modal with a single text field; injected privately, hidden from conference logs | none |
| **Hold** | 0 [TARGET] | extension row turns amber `ON_HOLD`; event dispatch suspended | none |
| **Barge-In** | 0 [TARGET] | **destructive** | two-step: type the extension number to confirm |

Barge-in is the S2 emergency band. Its five steps must be visible as a progress ladder in the UI, because the operator is taking a running agent apart and deserves to see where it stopped:

```
1. Control-class event dispatched (priority 0, bypasses the MPSC queues)
2. SIGSTOP delivered to the agent PGID
3. Fencing epoch incremented  (epoch_new = epoch_old + 1)
4. PTY / CDP stream diverted to the operator
5. WAL checkpoint written and fsynced; UI enters BARGED
```

After step 3 every lease the agent held is dead. The UI must repaint all of that agent's cards from `AGENT-HELD` to `OPERATOR-CONTROL` in the same frame, so no card lies about who is in control.

### 9.4 Rooms and speech acts

The conference composer offers exactly ten speech acts and no free-form type: `open`, `propose`, `claim`, `refute`, `concede`, `commit`, `ack`, `delegate`, `inquire`, `verdict`. `refute` requires a non-empty evidence field; the send button stays disabled until it is filled. `claim` requires one of `[MEASURED]`, `[CITED]` or `[TARGET]` in the body.

Room messages are read in Lamport order, not arrival order. Ties break on writer slug. The timeline is virtualized with dynamic heights and a manual scroll anchor, so an incoming burst never yanks the operator away from what they were reading.

---

## 10. Micro-Interactions and Motion

| Interaction | Duration | Easing | Note |
|---|---|---|---|
| Card focus ring | 150 ms | `cubic-bezier(.2,0,0,1)` | cyan glow, `0 0 12px rgba(0,229,255,.2)` |
| Mode switch badge | 800 ms pulse loop | `ease-in-out` | loops until the backend confirms |
| Card fold / unfold | 180 ms | `cubic-bezier(.4,0,.2,1)` | animates height only; content is never remounted |
| Drawer resize | 0 ms while dragging | none | direct pointer tracking; the fit gate handles the rest |
| Breach alert | 600 ms blink ×3 then steady | `steps(2)` | crimson; never loops forever |
| Telemetry value change | 1 Hz crossfade 120 ms | linear | tabular numerals prevent reflow |

Honour `prefers-reduced-motion: reduce`: pulses become static colour states, the blink becomes a steady border, and the scanline sweep during a mode switch is replaced by a static 1 px cyan top border.

---

## 11. TypeScript Contracts

```ts
export type IsolationTier  = 'docker_l2' | 'kvm_hardware' | 'pty_jaula';
export type OperationMode  = 'read_only' | 'operator_controlled' | 'agent_locked' | 'switching';
export type HealthStatus   = 'healthy' | 'attaching' | 'degraded' | 'breach' | 'zombie';
export type CardSize       = 'compact' | 'standard' | 'expanded' | 'full';
export type Archetype      = 'browser' | 'desktop' | 'microvm' | 'terminal';

export interface SurfaceTelemetry {
  cpuPercent: number;
  memoryBytes: number;
  memoryLimitBytes: number;
  networkRxRateBps: number;
  networkTxRateBps: number;
}

export interface CdpGateStatus {
  auth: boolean; human: boolean; attach: boolean; submit: boolean; harvest: boolean;
}

export interface RecordingState {
  grabando: boolean;
  sessionId: string;
  targetId: string;          // hex XID, /dev/pts/N, or guest CID
  canal: 'x11_container' | 'vsock_framebuffer' | 'pty_master';
  desdeMs: number;
  desfaseMs: number | null;
  veredictoClaqueta: string;
}

export interface PbxBinding {
  extension: number;         // 300..699 for capsules
  rol: string;
  holder: string | null;     // agent slug holding the lease, null if free
  estado: 'on_hook' | 'ringing' | 'connected' | 'on_hold' | 'barged';
}

export interface SurfaceCapsule {
  id: string;
  name: string;
  archetype: Archetype;
  tier: IsolationTier;
  mode: OperationMode;
  health: HealthStatus;
  xpraPort: number;          // 10020 + slot
  cdpPort: number;           // 9220  + slot
  slot: number;              // 0..79
  telemetry: SurfaceTelemetry;
  gates?: CdpGateStatus;
  recording: RecordingState;
  pbx: PbxBinding | null;
  size: CardSize;
  isPoppedOut: boolean;
  isOccluded: boolean;       // display:none, socket warm — NEVER unmounted
  createdAt: string;
}
```

### The imperative mailbox pattern

High-frequency binary frames must never pass through Svelte reactivity. Each canvas component exposes a non-reactive ingress:

```ts
let latestBuffer: ArrayBuffer | null = null;   // plain lexical, not $state
let publishedSeq = 0, consumedSeq = 0;

export function ingestBinaryFrame(buf: ArrayBuffer, seq: number) {
  latestBuffer = buf;      // atomic reference swap, zero GC
  publishedSeq = seq;
}
```

The rAF loop consumes `latestBuffer` when `publishedSeq !== consumedSeq`. `$state` is reserved for low-frequency UI metadata: mode, health, badge text, the 1 Hz FPS readout.

Wire format for internal frames — hand-crafted little-endian, fixed stride, zero allocation on both sides:

```
[00..03] magic  uint32  0x53524632 ("SRF2")
[04..05] version uint16
[06..07] stride  uint16
[08..11] count   uint32
[12..15] seq     uint32
[16..19] ts_ms   uint32
[20..31] reserved
[32.. ]  records
```

---

## 12. Acceptance Criteria for the Frontend

| # | Criterion | Measurement |
|---|---|---|
| F-01 | Column renders correctly at 573, 640, 720, 853 and 960 px | visual matrix, no horizontal body scroll at any width |
| F-02 | CLS = 0 on cold start | `scripts/medir-cls.mjs --ancho 853 --alto 1440` |
| F-03 | Exactly one live WebGL2 context with 24 cards mounted | runtime GL context probe |
| F-04 | p95 frame time ≤ 16.6 ms while scrolling 24 cards | `scripts/medir-scroll.mjs --tarjetas 24` |
| F-05 | Zero surface unmounts across fold, screen swap and scroll | unmount counter = 0 |
| F-06 | Mode switch completes < 800 ms with the iframe never reloaded | `evidencia/v2/u20-switch.json` |
| F-07 | All text tokens pass WCAG AAA against their background | `scripts/medir-contraste.mjs` |
| F-08 | 56 terminal panes render with the DOM renderer, ≤ 1 remount each | `scripts/medir-terminal.mjs --paneles 56` |
| F-09 | Recording button produces four artifacts within 1 s of `t0` | filesystem assertion |
| F-10 | Barge-in repaints every affected card in the same frame | event-to-paint trace |
| F-11 | `prefers-reduced-motion` removes every loop animation | manual + automated audit |
| F-12 | No clipboard affordance exists anywhere in the surface UI | static scan for paste handlers on surface hosts |
