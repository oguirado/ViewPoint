# Section 5, 6, 7, 8
s2 = r"""
## 5. Display Server, Xpra Streaming & Port Allocation Engine (`puertos`, `xpra`)

### 5.1 Port Allocation Mechanics & Invariant Arithmetic (`src/displaybook/puertos/puertos.go`)
OpenSuperficies implements deterministic port allocation mapping directly from capsule slots.
- **Port Offset Constants**:
  - `DefaultXpraBase uint16 = 10020` [CITED]
  - `DefaultCDPBase uint16 = 9220` [CITED]
  - `DefaultN uint16 = 80` [CITED] (slots 0 through 79)
- **Port Calculation Equations**:
  $$\text{PuertoXpra}(s) = 10020 + s \quad (s \in [0, 79] \implies \text{Port} \in [10020, 10099])$$
  $$\text{PuertoCDP}(s) = 9220 + s \quad (s \in [0, 79] \implies \text{Port} \in [9220, 9299])$$
- **Slot Range Validation**:
  Invoking `Par(slot uint16)` validates `slot < p.N`. If `slot >= 80`, returns an error: `fmt.Errorf("slot %d fuera de rango (límite n=%d)", slot, p.N)`.
- **Advisory Slot Lock Files & Collision Code 69**:
  - Lock path: `runtime/slots/slot-<slot>.lock`.
  - Acquisition: opens lock file with `os.O_CREATE | os.O_RDWR` (mode `0644`) and issues non-blocking exclusive flock:
    `syscall.Flock(int(f.Fd()), syscall.LOCK_EX | syscall.LOCK_NB)`.
  - On collision (`EWOULDBLOCK` or `EAGAIN`), returns `LockCollisionError` with `ErrLockCollision`.
  - The CLI tool `cmd/srf-puertos/main.go` terminates with exit code **69** [CITED] (`ExitCodeLockCollision`).

### 5.2 Xpra Server Configuration & Stream Sanitization (`docker/xpra-layer.sh`)
Xpra provides low-bandwidth, low-latency video streaming of the virtual X11 display to web clients.
- **Launch Arguments**:
  ```bash
  xpra start-desktop ":${DISPLAY_NUM}" \
      --use-display \
      --bind-tcp=0.0.0.0:"${XPRA_BIND_PORT}" \
      --html=on \
      --readonly="${XPRA_READONLY}" \
      --bandwidth-limit=10000000 \
      --video-scaling=on \
      --encodings=h264,vp9,webp,png \
      --min-quality=60 \
      --speed=90 \
      --speaker=no \
      --microphone=no \
      --pulseaudio=no \
      --av-sync=no \
      --printing=no \
      --file-transfer=no \
      --open-files=no \
      --open-url=no \
      --webcam=no \
      --notifications=no \
      --clipboard=no \
      --mdns=no \
      --dbus-launch= \
      --dbus-proxy=no \
      --dbus-control=no \
      --start-new-commands=no \
      --systemd-run=no
  ```
- **Stream Sanitization & Attack Surface Minimization**:
  Every desktop peripheral and integration bridge is explicitly stripped:
  - Audio disabled (`--speaker=no`, `--microphone=no`, `--pulseaudio=no`).
  - File transfers and URL handlers disabled (`--file-transfer=no`, `--open-files=no`, `--open-url=no`).
  - D-Bus proxies and remote command injection disabled (`--dbus-proxy=no`, `--start-new-commands=no`, `--systemd-run=no`).
  - Clipboard synchronization disabled (`--clipboard=no`), preventing host clipboard pollution.
- **Client Connection URL Format**:
  `http://<host>:<10020+slot>/?floating_menu=no&keyboard=yes&swap_keys=no&bell=no&sound=no&audio=no&reconnect=yes&clipboard=no`

---

## 6. Forensic Session Recording Subsystem & OpenFresnel/OpenNewton Integration (`srf-grabar`, `grabador`, `objetivo`)

### 6.1 Window Candidate Filtering & Dual XID Oracle (`src/surfacebook/grabador/objetivo.go`)
- **Candidate Data Structure**:
  ```go
  type Candidato struct {
      XID              uint64 `json:"xid"`
      Nombre           string `json:"nombre"`
      Clase            string `json:"clase"`
      WH               []int  `json:"wh"`
      Mapeada          bool   `json:"mapeada"`
      OverrideRedirect bool   `json:"override_redirect"`
  }
  ```
- **Area Computation**: `Area() int` computes `WH[0] * WH[1]`. If dimensions are non-positive, area is 0 px.
- **Candidate Pruning Engine (`ElegirHost`)**:
  1. Rejects null window IDs: `c.XID == 0`.
  2. Rejects unmapped windows: `!c.Mapeada` (eliminates unmapped group leaders and withdrawn frames).
  3. Rejects override-redirect windows: `c.OverrideRedirect == true` (eliminates tooltips, dropdown menus, context menus).
  4. Rejects zero-area windows: `c.Area() == 0`.
  5. If zero candidates survive, returns `ErrSinObjetivo = errors.New("grabador_sin_objetivo")`.
  6. Evaluates maximum area across surviving candidates.
  7. **Fail-Closed on Area Tie (`ErrObjetivoAmbiguo`)**: If multiple candidates tie on the exact maximum area, the function fails closed with `ErrObjetivoAmbiguo = errors.New("grabador_objetivo_ambiguo")`. It never guesses or breaks ties non-deterministically.
- **Out-of-Process Server Oracle (`CandidatosDeDisplay`)**:
  - Connects to X11 display using `xgb.NewConnDisplay`.
  - Interns atom `_NET_WM_PID`.
  - Queries window hierarchy via `xproto.QueryTree`.
  - Resolves attributes, geometry, `_NET_WM_PID`, `WM_NAME`, and `WM_CLASS`.
- **Dual XID Oracle Reconciliation Barrier (`grabador.go:2152-2169`)**:
  - Compares client-allocated window ID (`win.XID`) against server-enumerated window ID (`elegido.XID`).
  - Invariant: If `elegido.XID != win.XID`, the recording session aborts immediately with `res.OK = false` and joins error `xid_no_coincide`.

### 6.2 Video Capture Pipeline & Container Flushing
- **CLI Subcommands (`cmd/srf-grabar/main.go`)**:
  - `prueba-anidada`: flags `--display` (def `:150`), `--segundos` (def `3`), `--raiz` (def `videos/srf-ng`), `--json`.
  - `objetivo`: flags `--candidatos <file.json>`, `--display <:N>`, `--pid <PID>`, `--json`.
- **FFmpeg Execution Constraints**:
  - Subreaper initialized via `unix.Prctl(unix.PR_SET_CHILD_SUBREAPER, 1, ...)`.
  - Executed via kernel security allowlist: `lanzador.CommandContext`.
  - Command:
    `ffmpeg -hide_banner -nostdin -loglevel warning -f x11grab -draw_mouse 0 -framerate 15 -video_size 1024x768 -i :N -c:v libx264 -preset ultrafast -pix_fmt yuv420p -y <session_dir>/video-000.mp4`.
  - `-draw_mouse 0`: suppresses cursor capture.
- **Graceful Termination & Container Finalization**:
  - Stopping transmits `syscall.SIGINT` to ffmpeg with a 3.0 s grace period (`grabador.go:1852`).
  - SIGINT triggers MP4 container closure, writing the video trailer and the `moov` atom containing indexing tables.
  - If ffmpeg fails to exit within 3 s, SIGKILL is sent (`forzado = true`), marking manifest `estado = "incompleta"`.
- **Forensic Video Verification (`verificarVideo`, `grabador.go:1954-1979`)**:
  - Decodes frames without `ffprobe` (which is absent from the launcher allowlist):
    `ffmpeg -hide_banner -nostdin -nostats -loglevel info -progress pipe:1 -i <video> -map 0:v:0 -f null -`.
  - Validates `Fotogramas >= 1` and `DuracionS > 0`. Corrupt or truncated MP4 files without a `moov` atom fail validation.

### 6.3 The Four $t_0$ Disk Artifacts
Within the first second of recording initiation ($t_0$), the recording session generates exactly four persistent artifacts in `<raiz>/<session_id>/`:
1. `video-000.mp4`: H.264 video container written by ffmpeg via x11grab.
2. `eventos.jsonl`: Append-only JSON Lines forensic event ledger.
3. `FLUJO.md`: Human-readable operational markdown log generated from `PlantillaFlujo`.
4. `manifiesto.json`: Machine-readable session state manifest, initially marked `estado = "incompleta"`.
(Plus ephemeral `supervisor.pid`, removed upon clean termination).

#### $t_0$ Verification Barrier:
`ContarArtefactosEnDisco(sessionDir)` executes `os.Stat` on all four files. If `res.ArtefactosEnT0 != 4`, the session aborts.

### 6.4 Forensic Event Line Schema (`eventoLinea`)
In `src/surfacebook/grabador/grabador.go:1484-1494`:
```go
type eventoLinea struct {
    SchemaVersion string         `json:"schema_version"` // "1.0.0"
    SessionID     string         `json:"session_id"`     // Directory slug
    Sequence      int            `json:"sequence"`       // Monotonic sequence (1, 2, 3...)
    EventID       string         `json:"event_id"`       // "ev-%04d" (e.g. "ev-0001")
    EventType     string         `json:"event_type"`     // "session.open", "recording.tick", "session.close"
    Source        string         `json:"source"`         // "grabador"
    MonotonicNS   int64          `json:"monotonic_ns"`   // unix.ClockGettime(unix.CLOCK_MONOTONIC)
    WallTime      string         `json:"wall_time"`      // UTC RFC3339 timestamp
    Payload       map[string]any `json:"payload"`        // Context payload
}
```

### 6.5 Monotonic Clock Synchronization Architecture
Implemented in `grabador.go:1496-1502`:
```go
func monotonicNS() int64 {
    var ts unix.Timespec
    if err := unix.ClockGettime(unix.CLOCK_MONOTONIC, &ts); err != nil {
        return time.Now().UnixNano()
    }
    return ts.Nano()
}
```
- **Dual-Clock Forensics**:
  - `monotonic_ns`: Nanosecond precision from kernel boot, strictly non-decreasing, immune to NTP jumps, leap seconds, or VM clock slewing. Establishes exact intra-session event intervals.
  - `wall_time`: UTC RFC3339 formatted string establishing global external audit provenance.
  - Session duration is measured via monotonic delta: `time.Since(s.tInicio).Milliseconds()`.

### 6.6 OpenFresnel / OpenNewton Recording Paradigm
- **Frontend Recording State Contract (`cockpit/frontend/src/lib/types/hypervisor.ts:34-41`)**:
  ```typescript
  export interface RecordingState {
    recording: boolean;
    sessionId: string;
    targetXid: string;
    sinceMonoMs: number;
    offsetMs: number | null;
    verdict: string;
  }
  ```
- **Six-State Affordance Machine**:
  1. `idle`: Button neutral outline (`--c-border`), awaiting trigger.
  2. `no target`: Disabled button (`opacity: 0.4`), candidate selection unresolvable.
  3. `starting`: Amber pulsing indicator, awaiting $t_0$ disk emergence.
  4. `recording`: Crimson dot with active red phosphor pulse animation + monotonic elapsed timer (`mm:ss`).
  5. `stopping`: Amber pulsing indicator, waiting for SIGINT container finalization.
  6. `sealed`: Emerald checkmark, manifest marked `completa`, clapperboard offset chip displayed.
- **Active Red Phosphor Pulse Animation**:
  ```css
  @keyframes phosphor-pulse {
    0%, 100% {
      box-shadow: 0 0 2px var(--accent-crimson), 0 0 6px color-mix(in srgb, var(--accent-crimson) 40%, transparent);
      opacity: 1;
    }
    50% {
      box-shadow: 0 0 8px var(--accent-crimson), 0 0 16px color-mix(in srgb, var(--accent-crimson) 70%, transparent);
      opacity: 0.65;
    }
  }
  .rec-indicator.active {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background-color: var(--accent-crimson);
    animation: phosphor-pulse 800ms ease-in-out infinite;
  }
  @media (prefers-reduced-motion: reduce) {
    .rec-indicator.active {
      animation: none;
      box-shadow: 0 0 4px var(--accent-crimson);
    }
  }
  ```

---

## 7. PTY Stream WebSocket Fabric & Terminal Broker (`wsstream.ts`, `termguard.ts`, `CajonAgentes.svelte`, `ptyserver.go`)

### 7.1 SRF2 Binary Frame Protocol (`wsstream.ts`)
Operates over RFC 6455 binary WebSocket messages (opcode `0x2`).
- Fixed 32-byte header (`TAM_CABECERA = 32`):
  - Offset `0..3`: Magic bytes ASCII `"SRF2"` (`0x53, 0x52, 0x46, 0x32`).
  - Offset `4..5`: Version (`uint16` LE, fixed to `1`).
  - Offset `6..7`: Stride (`uint16` LE, fixed to `1` for PTY streams).
  - Offset `8..11`: Count (`uint32` LE, records count = `cuerpo.byteLength / stride`).
  - Offset `12..15`: Sequence number (`uint32` LE, monotonic).
  - Offset `16..19`: Milliseconds timestamp (`uint32` LE).
  - Offset `20..31`: 12 reserved bytes, strictly zero (`0x00`).
  - Offset `32..N`: Variable payload byte stream.

### 7.2 JSON Control Frames
Text frames (opcode `0x1`) encode JSON control directives:
- `PAUSE_FLOW` (`Client -> Server`): `{"type":"PAUSE_FLOW"}` dispatched when pending bytes exceed high water mark.
- `RESUME_FLOW` (`Client -> Server`): `{"type":"RESUME_FLOW"}` dispatched when pending bytes fall below low water mark.
- `RESIZE` (`Client -> Server`): `{"type":"RESIZE","cols":u16,"rows":u16}` updates terminal dimensions via `TIOCSWINSZ`.
- `EXIT` (`Server -> Client`): `{"type":"EXIT","code":i32|null}` signals subprocess termination.

### 7.3 Queue Dynamics & Flow Control (`ColaDeEscritura`)
- High Water Mark (`ALTA_MARCA_BYTES`): 2 MiB ($2,097,152\text{ bytes}$). Reaching this limit asserts `pausada = true` and transmits `PAUSE_FLOW`.
- Low Water Mark: 512 KiB ($524,288\text{ bytes}$, $\frac{1}{4}$ of high water mark). Draining below this asserts `pausada = false` and transmits `RESUME_FLOW`.
- Batch Slicing (`LOTE_MAX_BYTES`): 256 KiB ($262,144\text{ bytes}$) maximum delivered to `xterm.write()` per `requestAnimationFrame`.

### 7.4 Termguard Security Policy (`termguard.ts`)
- **Line 1 Defense (Addon Structural Gate)**:
  - `loadAddon` is sealed via `Object.defineProperty` with `writable: false, configurable: false`.
  - Unregistered addons are classified as `'ajeno'` and rejected, logging a warning.
- **Line 2 Defense (Canvas Structural Surveillance)**:
  - `leerRenderer(raiz)` scans for `<canvas>` elements.
  - `MutationObserver` (`vigilarCapas`) monitors `[raiz, .xterm, .xterm-screen]` for child list mutations.
  - Invariant: Appending any `<canvas>` element immediately triggers unmount, enters `'fallido'` state, and terminates the WebSocket stream, eliminating WebKitGTK compositor freeze vulnerabilities.
- **Limits**:
  - `SCROLLBACK_MAX = 2000` lines.
  - `PANELES_INTERACTIVOS_MAX = 56` interactive DOM renderer panels; subsequent panels degrade to plain text.
  - Three-pass focus transfer: `[0, 120, 400]` ms.

### 7.5 Production Go WebSocket Bridge (`cockpit/ptyserver.go`)
Resolves the ZF-09 drawer detachment absence. Binds to `127.0.0.1:0` (ephemeral loopback), upgrading connections on `/pty/{agent_id}`:
- Spawns shells inside cgroup v2 slices via `escalera.LanzarSesion`.
- Translates PTY reads into 32-byte SRF2 binary frames.
- Receives client SRF2 binary frames and writes to PTY master descriptor.
- Dispatches `RESIZE` via `sesion.PTY.Resize(cols, rows)`.
- Reaps processes via the 7-rung zero-orphan teardown ladder (`sesion.Derribar()`).
- Exposes `PtyUrl(agentId)` to frontend via Wails bridge.

---

## 8. AI Agent Autonomous Automation & Chrome DevTools Protocol (CDP) Driver

### 8.1 Port Topology & Discovery Protocol
- CDP Gateway Port: `9220 + slot`.
- Discovery Endpoints (`/json/version`, `/json/list`, `/json/new`):
  - Requires `Authorization: Bearer <SRF_RELAY_TOKEN>`.
  - Requires `Host: localhost` (bypassing Chromium DNS rebinding protection).
- Gateway URL Rewriting: `srf-relay` parses `/json/*` responses, rewriting loopback targets (`127.0.0.1:9222`) to public container ports (`127.0.0.1:9220+slot`).

### 8.2 Authentication Gate (RFC 6750 Bearer Token)
- Token injected strictly via environment variables (`SRF_RELAY_TOKEN`), never CLI arguments.
- Validated via constant-time comparison `crypto/subtle.ConstantTimeCompare`. Query parameters rejected.
- Spliced connection: on WebSocket upgrade, `srf-relay` validates authorization, strips header, and proxies raw TCP streams.

### 8.3 Autonomous Directive Execution
- **Target Attachment**: uses `Target.attachToTarget` with `flatten: true`.
- **Ephemeral NodeId Invariant**: DOM `NodeId` references are volatile. Directives query and execute mutations atomically.
- **File Uploads (`DOM.setFileInputFiles`)**:
  - Targets `<input type="file">` by `NodeId` directly.
  - Bypasses native OS file chooser modals completely, preventing automation deadlocks.
- **Text Entry Anti-Clipboard Invariant**:
  - Direct clipboard modification is forbidden.
  - Text is entered via element focus + `Input.insertText`.
- **Synthetic Hardware Events**:
  - Mouse: `Input.dispatchMouseEvent` (`mouseMoved`, `mousePressed`, `mouseReleased`).
  - Keyboard: `Input.dispatchKeyEvent` (`rawKeyDown`, `keyUp`).
- **Iframes & Shadow DOM**:
  - Iframes tracked via `Runtime.executionContextCreated`, executed via `contextId`.
  - Shadow roots traversed via `DOM.describeNode` with `pierce: true`.

### 8.4 Popups, Dialogs & File Downloads
- **Popup Management**: `Target.setAutoAttach` with `autoAttach: true, flatten: true`.
- **Dialog Dismissal**: `Page.handleJavaScriptDialog` with `accept: true` automatically dismisses alerts and confirms.
- **Download Routing**: `Browser.setDownloadBehavior` with `behavior: "allowAndName"`, writing to `/uploads/downloads`.

### 8.5 Visual Perception & Performance Tracing
- **Screenshots**: `Page.captureScreenshot` (viewport vs full-page via `Page.getLayoutMetrics` and `Emulation.setDeviceMetricsOverride`).
- **Performance Tracing**: `Tracing.start` streaming timeline metrics via `IO.read`.
- **Crash Recovery**: `Inspector.targetCrashed` triggers tab re-creation. Profile lock collisions (exit code 69) trigger ephemeral scratch profiles seeded from persistent storage.
"""

print("Section part 2 defined.")
