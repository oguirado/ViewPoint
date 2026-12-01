# Section 9, 10, 11, 12
s3 = r"""
## 9. Frontend Shell Architecture, Runes State & Permanent Mounting (`App.svelte`, `shell.ts`, `geometria.ts`)

### 9.1 Master Shell Layout & 40px Navigation Header (`App.svelte`)
`App.svelte` coordinates shell navigation, hardware telemetry, WebGL2 brokerage, and `srfd` lifecycle polling.
- **Header Geometry**: Anchored at `BARRA_H = 40` px (`geometria.ts:L20`).
- **3-Column Grid Topology**:
  - Left group: brand label, mode badge (`TILE 1/6` vs `COLUMN 1/3`), active view title, scaling chip, and capsule slot buttons (`<nav class="ranuras">`).
  - Center group: segmented control for master tabs (`COCKPIT`, `TELEMETRY`, `WORKSPACE MATRIX`).
  - Right group: `srfd` status pill (`pildora`), WebGL2 status chip (`gl2 ok`), PTY drawer toggle (`_ PTY DRAWER`), and UTC clock (`reloj`).
- **Svelte 5 Runes State Architecture**:
  - Reactive state instantiated using runes exclusively (`$state`, `$derived`, `$props`, `$effect`).
  - Raw non-reactive proxies (`$state.raw`) for heavy objects: `lienzoGl`, `gl`, `tabla`.
- **Permanent Mounting Invariant (INV-PANTALLA-01)**:
  - Master views are permanently mounted within static host `<div>` elements.
  - View switching toggles CSS `style:display={vistaActiva === 'view' ? null : 'none'}`.
  - Invariant: Zero components unmounted on tab switch or drawer toggle, preserving WebGL2 textures, Xpra canvases, and PTY socket connections.

### 9.2 Master WebGL2 Broker Singleton (DEC-4)
- Enforces a single WebGL2 rendering context across the entire application shell via `MasterWebGL2Broker.getInstance()`.
- Bound to master canvas: `<canvas class="gl" data-gl bind:this={lienzoGl} width={geo.canvasWidth} height={geo.canvasHeight}>`.
- Scissoring: subordinate views compute viewport offsets and call `broker.setScissor(x, y, w, h)`.
- Context Loss Recovery: attaches listeners for `webglcontextlost` (sets `gpu = 'perdido'`) and `webglcontextrestored` (calls `pintarFondo()` and restores `gpu = 'ok'`).

### 9.3 srfd 5s Polling Heartbeat
- Cadence: `REFRESCO_MS = 5000` ms.
- Polls `Promise.allSettled([cliente.estado(), cliente.listar()])`.
- Diffing: uses `mismaTabla(tabla, rTabla.value)` to suppress unnecessary re-renders.
- Staleness Detection: flags `tablaEnvejecida = true` (dashed border) if `listar` fails while `estado` succeeds.

### 9.4 Global Keyboard Shortcuts & Capture-Phase Trapping
- Capture-phase registration: `window.addEventListener('keydown', alTeclado, { capture: true })`.
- Shortcut Table:
  - `Ctrl+``: toggles PTY drawer open/collapsed (`esAtajoCajon(e)`).
  - `Alt+C`: switches to Cockpit Master View (`vistaDeAtajo(e)`).
  - `Alt+T`: switches to Telemetry Master View (`vistaDeAtajo(e)`).
  - `Alt+M`: switches to Workspace Matrix (`vistaDeAtajo(e)`).

### 9.5 Geometry Calculations & Aspect Scaling (`geometria.ts`)
- Nominal Dimensions:
  - Canvas Width: `LIENZO_W = 1264` px.
  - Canvas Height: `LIENZO_H = 1024` px (tile mode) / `LIENZO_H_ALTO = 2080` px (column mode).
  - DOM Width: `DOM_W = 1271` px.
  - Gutters: `GUTTER_IZQ = 3` px, `GUTTER_DER = 4` px.
- Window Mode Switching: viewport height `>= 2000` px switches from `tile_1_6` to `column_1_3_tall`.
- Scaling Engine: if window width drops below 1264 px, `geometriaDeVentana` sets `scaled = true` and calculates `scale = domWidth / 1264`.

---

## 10. Master Views Deep Contract & Component Wiring

### 10.1 View 01: `CockpitMasterView.svelte`
- Bento Grid Layout (12 cols x 12 rows, 8px gap):
  - Slot 1 (Cols 1-9, Rows 1-12): Master Viewport and coordinate envelope canvas (`1264x1024`). Maps pointer coordinates directly to framebuffer pixels via `alMover()`.
  - Slot 2 (Cols 10-12, Rows 1-3): Capsule Inspector (ID, Name, Slot, Health, XPRA & CDP ports).
  - Slot 3 (Cols 10-12, Rows 4-6): Hypervisor Telemetry (UDS Socket state, DMA pool, FPS, jitter).
  - Slot 4 (Cols 10-12, Rows 7-9): Stream State (scaling status, IPC RTT, memory availability).
- 9 TEA States: `'default'`, `'hover'`, `'active'`, `'focus'`, `'disabled'`, `'loading'`, `'empty'`, `'error'`, `'recovering'`. Bounded recovery capped at `RECOVERY_MAX = 3`.
- WebGL2 Hardware Scissoring: computes bounds relative to canvas coordinates, executing `broker.setScissor(x, y, w, h)` and clearing to `--canvas-void` (`#07090E`).
- Emergency Abort Hold (1.5s): `ABORT_HOLD_MS = 1500` ms continuous hold triggering `cliente.detener(slot)`.

### 10.2 View 02: `TelemetryMasterView.svelte`
- Six Hardware Telemetry Modules:
  - MOD-01 (Host Cores & RAM): 20 ARM Grace cores in a 10x2 grid, 60s load history canvas, sovereign memory bar (32 GiB sovereign, 48 GiB reserved, 41 GiB available).
  - MOD-04 (NVIDIA Blackwell GB10): Core compute %, HBM3e VRAM utilization (24.1 / 96.0 GiB), thermals (44.8°C), power (142W / 700W).
  - MOD-02 (MicroVM 9-Axis Isolation Gates): Gates A through I status.
  - MOD-05 (UDS FIFO Ring Commit Log): live commit ledger.
  - MOD-03 (PBX Switchboard Leases): extensions 300..699 lease table.
  - MOD-06 (Forensic Audit Record): Merkle roots and emergency isolation trip button (1.5s hold).

### 10.3 View 03: `CajonAgentes.svelte`
- Docked terminal drawer overlay (240px open, 12px collapsed handle).
- 3 Bands: Header (28px), Valley (180px), Prompt Line (32px).
- Permanently mounted `TerminalPanel` instances with xterm.js DOM renderer.
- Quick pills: `[srf conectar]`, `[claude]`, `[gemini]`.

### 10.4 View 04: `WorkspaceMatrix.svelte`
- Multi-screen canvas envelope with Fenwick Binary Indexed Tree (`FenwickArbol`) for $O(\log N)$ prefix geometry sum calculations.
- Screen closure requires 1.5s hold with animated SVG radial countdown timer.
- Closing a screen atomically migrates all orphan capsules to designated heir screen (`herederaDe()`).

---

## 11. End-to-End Bidirectional Gap Inventory & Deadlock Elimination Matrix

### 11.1 Complete 38-Control Bidirectional Mapping Matrix

| View / Component | UI Control / Button / Hotkey | Frontend Event Handler | Backend IPC / RPC Method | Host Action / Substrate Call | Telemetry / UI Feedback | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Master Header** (`App.svelte`) | Slot Pill Button (`ranura`) `0..N` | `onclick={() => (activeSlotIndex = i)}` | None (reads cached `tabla`) | None (local index selection) | Switches active slot in `CockpitMasterView` | **WIRED** |
| **Master Header** (`App.svelte`) | View Tab `COCKPIT` (`Alt+C`) | `onclick={() => elegirVista('cockpit')}` | None | None | CSS display toggle (zero reconnect penalty) | **WIRED** |
| **Master Header** (`App.svelte`) | View Tab `TELEMETRY` (`Alt+T`) | `onclick={() => elegirVista('telemetry')}` | None | None | CSS display toggle | **WIRED** |
| **Master Header** (`App.svelte`) | View Tab `MATRIX` (`Alt+M`) | `onclick={() => elegirVista('matrix')}` | None | None | CSS display toggle | **WIRED** |
| **Master Header** (`App.svelte`) | Drawer Toggle `_ PTY DRAWER` (`Ctrl+``) | `onclick={() => (cajonAbierto = !cajonAbierto)}` | None | None | Slides drawer `ALTURA_CAJON` (240px) | **WIRED** |
| **Master Header** (`App.svelte`) | Daemon Heartbeat Chip (`pildora`) | Polling loop `REFRESCO_MS` (5000ms) | `cliente.estado()`, `cliente.listar()` via `App.Enviar` | `srfd` UDS `estado` + `listar` queries | Status badge: `OK`, `WAIT`, `PARADA`, `ERROR` | **WIRED** |
| **Master Header** (`App.svelte`) | GL2 Broker Chip | `abrirContextoGl()` listener | None | WebGL2 canvas context creation | Chip text: `gl2 ok` / `gl2 perdido` | **WIRED** |
| **Master Header** (`App.svelte`) | UTC Clock Display | Timer `setInterval(1000)` | None | Host wall clock (`Date.toISOString`) | Monotonic UTC text update | **WIRED** |
| **CockpitMasterView** | DETACH Button | `onclick={() => transitionState('empty')}` | **None** (uncalled) | **None** (daemon slot left running) | Banner changes to `EMPTY` | **MOCK** |
| **CockpitMasterView** | ATTACH CAPSULE Button | `onclick={() => transitionState('loading')}` | **None** (uncalled) | **None** (no container/microVM spawned) | Spinner state `LOADING` | **MOCK** |
| **CockpitMasterView** | STREAM ATTACHED Button | `onclick={() => transitionState(estadoDeReposo())}` | **None** (uncalled) | **None** (no Xpra/CDP socket attach) | Canvas frame resets to active | **MOCK** |
| **CockpitMasterView** | RELOAD (`k<3`) Button | `onclick={retryRecovery}` | `cliente.estado()` via `App.Enviar` | `srfd` UDS `estado` query | Bounded recovery attempt increment | **WIRED** |
| **CockpitMasterView** | RETRY (`k=attempt/3`) Button | `onclick={retryRecovery}` | `cliente.estado()` via `App.Enviar` | `srfd` UDS `estado` query | Error banner re-polling | **WIRED** |
| **CockpitMasterView** | RESET Button | `onclick={resetState}` | None | Local error state clear | Transitions to resting state | **WIRED** |
| **CockpitMasterView** | Custody Toggle Button | `onclick={toggleCustody}` | **None** (uncalled) | **None** (PBX leases unaffected) | Button styling toggles `operator / agent` | **MOCK** |
| **CockpitMasterView** | Internal PTY Drawer Button | `onclick={toggleDrawer}` | None | None | Toggles redundant internal drawer | **MOCK** |
| **CockpitMasterView** | Inspector Mode Segmented Tabs | **None** (`<span>` without click handlers) | **None** | **None** | Passive CSS styling | **ORPHANED** |
| **CockpitMasterView** | SAFETY ABORT (Hold 1.5s) | `onpointerdown` + `requestAnimationFrame` | `cliente.detener(slot)` via `App.Enviar` | `srfd` executes `bin/srf-capsula detener`, revokes lease, frees memory | Halt state banner + radial progress bar | **WIRED** |
| **TelemetryMasterView** | PAUSE / RESUME 10Hz Stream | `onclick={togglePausa}` | **None** (uncalled) | **None** (host metrics unaffected) | Toggles synthetic ticker boolean | **MOCK** |
| **TelemetryMasterView** | RELEASE / DIAL IN Leases | `onclick={dialLeases/releaseLeases}` | **None** (uncalled) | **None** (OpenSwitchboard daemon uncalled) | Swaps `pbxLeases` between `[]` and fixtures | **MOCK** |
| **TelemetryMasterView** | MicroVM Gate Buttons (`A..I`) | `onclick={() => selectGate(g.key)}` | None | None | Highlights selected gate in DOM | **WIRED** |
| **TelemetryMasterView** | TRIP GATE `{key}` Button | `onclick={() => tripGate(gateSel.key)}` | **None** (uncalled) | **None** (microVM isolation unaffected) | Gate status changes to `tripped`, error banner | **MOCK** |
| **TelemetryMasterView** | PBX Tactile Control: JACK | **None** (no `onclick` attribute) | **None** (uncalled) | **None** (`sbd` uncalled) | None (button does nothing) | **ORPHANED** |
| **TelemetryMasterView** | PBX Tactile Control: TRUNK | **None** (no `onclick` attribute) | **None** (uncalled) | **None** (`sbd` uncalled) | None (button does nothing) | **ORPHANED** |
| **TelemetryMasterView** | PBX Tactile Control: MONITOR | **None** (no `onclick` attribute) | **None** (uncalled) | **None** (`sbd` uncalled) | None (button does nothing) | **ORPHANED** |
| **TelemetryMasterView** | HOLD TO TRIP ISOLATION (1.5s) | `onpointerdown` + `setInterval(TICK_MS)` | `App.TripMicroVmGate` (**AUSENTE**) | **None** (falls back to local notice) | All 9 gates tripped locally, DEGRADED verdict | **DEADLOCK** |
| **TelemetryMasterView** | Error Banner ACKNOWLEDGE | `onclick={acknowledgeError}` | None | None | Verdict becomes `DEGRADED`, banner closes | **WIRED** |
| **TelemetryMasterView** | Error Banner RESET | `onclick={resetState}` | None | None | Restores nominal fixtures | **WIRED** |
| **CajonAgentes** | Asa Bar / Drawer Expand | `onclick={() => (abierto = true)}` | None | None | Drawer height expands to 240px | **WIRED** |
| **CajonAgentes** | Agent Session Tabs | `onclick={() => (activo = a.id)}` | None | None | Hidden because `agentes` is permanently `[]` | **DEADLOCK** |
| **CajonAgentes** | Provision Surface (`+` button) | `onclick={() => accion('provisionar')}` | `cliente.iniciar('browser', slot)` | `srfd` initiates container via `srf-capsula` | Status message `slot N listo`, table refreshed | **WIRED** |
| **CajonAgentes** | Drawer Fold Button `[ _ ]` | `onclick={() => (abierto = false)}` | None | None | Collapses drawer to 16px asa | **WIRED** |
| **CajonAgentes** | Quick Pill: `[srf conectar]` | `onclick={() => accion('srf conectar')}` | **None** (PTY stream AUSENTE) | **None** | Logs error: `no PTY stream endpoint (AUSENTE)` | **DEAD-END** |
| **CajonAgentes** | Quick Pill: `[claude]` | `onclick={() => accion('claude')}` | **None** (PTY stream AUSENTE) | **None** | Logs error: `no PTY stream endpoint (AUSENTE)` | **DEAD-END** |
| **CajonAgentes** | Quick Pill: `[gemini]` | `onclick={() => accion('gemini')}` | **None** (PTY stream AUSENTE) | **None** | Logs error: `no PTY stream endpoint (AUSENTE)` | **DEAD-END** |
| **CajonAgentes** | Agent Prompt Input Line | `onkeydown={alTeclearDirectiva}` | **None** (disabled permanently) | **None** | Permanently `disabled` (empty `agentes`) | **DEADLOCK** |
| **CajonAgentes** | `[RESPAWN k/3]` Button | `onclick={() => accion('reconectar')}` | **None** (uncalled) | **None** | Logs error: `no PTY stream endpoint (AUSENTE)` | **DEAD-END** |
| **WorkspaceMatrix** | Screen Tabs (Alt+1..9) | `onclick={() => cambiarPantalla(p.id)}` | None | None | Switches virtual screen view in memory | **WIRED** |
| **WorkspaceMatrix** | Provision Screen (`+ PROVISION`) | `onclick={provisionarPantalla}` | None | None | Adds new virtual screen `@sN` to DOM | **WIRED** |
| **WorkspaceMatrix** | RELOCATE CAPSULE HERE Button | `onclick={() => reasignarCapsula(...)}` | **None** (uncalled) | **None** (display server uncalled) | Modifies `c.pantalla` in frontend memory | **MOCK** |
| **WorkspaceMatrix** | Relocate Dropdown (`⋮⋮ RELOCATE`) | `onchange={(e) => reasignarCapsula(...)}` | **None** (uncalled) | **None** | Updates target screen tag in DOM | **MOCK** |
| **WorkspaceMatrix** | EXECUTE IMMEDIATE RELOC Button | `onclick={ejecutarReubicaciones}` | **None** (uncalled) | **None** | Clears `destinos` dictionary in memory | **MOCK** |
| **WorkspaceMatrix** | CLOSE ACTIVE SCREEN (Hold 1.5s) | `onpointerdown` + `setInterval(TICK_MS)` | **None** (pure frontend state) | **None** | Reassigns capsules to heir virtual screen | **WIRED** |
| **WorkspaceMatrix** | Layout Decorative Icons | **None** (`<span>` with `aria-hidden`) | None | None | Purely decorative glyphs | **ORPHANED** |

### 11.2 Uncalled Backend Subsystems
1. `mediacion` Census Engine: reconciles declared vs observed Docker containers, QEMU PIDs, and listening sockets. Currently uncalled from frontend.
2. Forensic Recording Engine (`srf-grabar`): generates 4 artifacts at $t_0$, monotonic event logs, and video captures. Lacks frontend controls.
3. OpenSwitchboard PBX Daemon (`sbd`): handles tactile PBX actions (JACK, TRUNK, MONITOR). Currently disconnected.
4. PTY Subprocess Stream Server: handles terminal streaming via SRF2 binary protocol. Currently absent in Go bridge.
5. MicroVM Isolation Gate Control: live gate trip and quarantine reset.
6. Host Substrate Telemetry Provider: live procfs CPU and GPU Blackwell telemetry.

### 11.3 Four-Tier Wiring Repair Plan
- **Tier 1 (Go Bridge Expansion in `cockpit/app.go`)**:
  Expose `Mediacion()`, `TripMicroVmGate()`, `GetHostTelemetry()`, `IniciarGrabacion()`, `DetenerGrabacion()`, `PbxAccion()`, and `ObtenerPtyUrl()`.
- **Tier 2 (PTY WebSocket Bridge)**:
  Implement `cockpit/ptyserver.go` binding `127.0.0.1:0` to stream PTY bytes via `SRF2` binary protocol.
- **Tier 3 (Frontend Client Expansion in `srfd.ts`)**:
  Add `mediacion()`, `iniciarGrabacion()`, `detenerGrabacion()`, `tripGate()`, and `pbxAccion()`.
- **Tier 4 (Component Wiring)**:
  Wire buttons in `CockpitMasterView`, `TelemetryMasterView`, `CajonAgentes`, and `WorkspaceMatrix` to their respective backend RPC calls.

---

## 12. Claude Fable 5.1 Builder Implementation Roadmap & Verification Gates

### 12.1 Phased Implementation Roadmap
- **Phase 1: Go Backend Bridge Expansion (`cockpit/app.go`, `cockpit/ptyserver.go`)**
  Implement the dedicated Go RPC methods and instantiate the local PTY WebSocket server.
- **Phase 2: Frontend Client Extensions (`srfd.ts`, `hypervisor.ts`)**
  Update TypeScript contracts and add typed methods for recording, mediation, and PBX actions.
- **Phase 3: Synchronized Recording Button in Master Header (`App.svelte`)**
  Add the `● REC` button with active red phosphor pulse animation and elapsed monotonic timer.
- **Phase 4: Capsule Card Recording Integration (`CockpitMasterView.svelte`, `CapsuleCard.svelte`)**
  Add per-capsule recording triggers and wire lifecycle buttons (`DETACH`, `ATTACH`).
- **Phase 5: Telemetry Live Feed & PBX Tactile Wiring (`TelemetryMasterView.svelte`)**
  Replace mock fixtures with live polling of `GetHostTelemetry()` and wire JACK/TRUNK/MONITOR buttons.
- **Phase 6: PTY Drawer Live Terminal Connection (`CajonAgentes.svelte`)**
  Populate `agentes` from active capsule table and wire prompt input to active PTY WebSocket stream.
- **Phase 7: Workspace Matrix Screen Relocation (`WorkspaceMatrix.svelte`)**
  Persist virtual screen assignments and connect relocation buttons to display coordinates.

### 12.2 Verification Gate Matrix (T01 through T22)
| Gate | Verification Target | Test Command / Script | Acceptance Criteria |
|---|---|---|---|
| **T01** | Go Bridge Compilation | `cd cockpit && go build -tags cockpit -o build/bin/srf-cockpit .` | Exit code 0, binary compiles cleanly. |
| **T02** | UDS Mediation Wire | `srf-cockpit -test-mediacion` | Returns valid `SrfMediacionReport` with `ajenos == 0`. |
| **T03** | Frontend Vitest Baseline | `cd cockpit/frontend && npm test -- --run` | 322/322 tests passing. |
| **T04** | Master Header REC Button | Playwright: `tests/recording-header.spec.ts` | REC button toggles state, triggers recording IPC. |
| **T05** | Red Phosphor Pulse Animation | Playwright visual comparison | Active pulse matches 800ms cycle; reduced-motion respected. |
| **T06** | Four $t_0$ Disk Artifacts | `ls videos/srf-ng/<session_id>/` | Exactly 4 artifacts present within 1s. |
| **T07** | Monotonic Event Schema | `jq . videos/srf-ng/<session_id>/eventos.jsonl` | Conforms to `eventoLinea` with monotonic timestamps. |
| **T08** | Dual XID Oracle Tie-Break | Unit test in `grabador_test.go` | Area ties fail closed with `ErrObjetivoAmbiguo`. |
| **T09** | PTY WebSocket Bridge Handshake | `wscat -c ws://127.0.0.1:<port>/pty/test` | Upgrades with SRF2 binary protocol. |
| **T10** | Termguard Addon Denial | Vitest `tests/terminal.test.ts` | Non-allowlisted addons rejected by structure. |
| **T11** | Termguard Canvas Surveillance | Vitest `tests/terminal.test.ts` | Canvas appending unmounts terminal instantly. |
| **T12** | CajonAgentes Directive Input | Playwright: `tests/drawer-input.spec.ts` | Typed input dispatches to active PTY stream. |
| **T13** | CDP Port Mapping | `curl -H "Authorization: Bearer <tok>" http://127.0.0.1:9220/json/version` | Port 9220 responds with rewritten discovery JSON. |
| **T14** | Anti-Clipboard Text Fill | Python CDP test runner | `Input.insertText` types prompt without modifying clipboard. |
| **T15** | Profile Lock Collision Exit 69 | Container launch stress test | Second container exits immediately with code 69. |
| **T16** | Permanent Mounting CLS | Headless trace: `medir-cls.mjs` | Cumulative Layout Shift strictly equals 0.000000. |
| **T17** | WebGL2 Scissoring | Playwright canvas pixel readback | Scissor box clears viewport without context thrashing. |
| **T18** | 1.5s Emergency Abort Hold | Playwright mouse hold test | Releasing at 1.4s cancels; holding 1.5s halts slot. |
| **T19** | PBX Tactile Button Wiring | Playwright click test | JACK, TRUNK, MONITOR dispatch `App.PbxAccion`. |
| **T20** | Live Telemetry Ingestion | Vitest `tests/view02.test.ts` | Host CPU/GPU bars update from live backend data. |
| **T21** | Workspace Screen Closure | Vitest `tests/workspace-matrix.test.ts` | Screen closes after 1.5s hold, migrating capsules. |
| **T22** | Zero Orphan Census | `srf-terminal purgar` / procfs scan | Exactly 0 orphan processes and 0 lingering cgroups. |
"""

print("Section part 3 defined.")
