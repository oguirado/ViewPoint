#!/usr/bin/env python3
import os, sys, json, hashlib, time
import jsonschema
import tiktoken

enc = tiktoken.get_encoding("o200k_base")

schema_path = "/home/OPERATOR/Documentos/AarnesPrompts/00_PACK_INICIO_CONVERSACION/CONTRATOS/schema.predigest_briefing.json"
with open(schema_path, "r", encoding="utf-8") as f:
    schema = json.load(f)

from sections_part1 import s1
from sections_part2 import s2
from sections_part3 import s3

def read_file(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()

# Load source files for embedded code contracts
grabador_go = read_file('/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/grabador/grabador.go')
objetivo_go = read_file('/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/grabador/objetivo.go')
uds_go = read_file('/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/uds.go')
manager_go = read_file('/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/manager.go')
mediacion_go = read_file('/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/mediacion.go')
parada_go = read_file('/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/parada.go')
srf_grabar_main_go = read_file('/home/OPERATOR/Documentos/OpenSuperficies/cmd/srf-grabar/main.go')
app_go = read_file('/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go')
srfd_ts = read_file('/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/srfd.ts')
hypervisor_ts = read_file('/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/types/hypervisor.ts')
wsstream_ts = read_file('/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/wsstream.ts')
termguard_ts = read_file('/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/termguard.ts')
capsulas_ts = read_file('/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/capsulas.ts')
shell_ts = read_file('/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/shell.ts')
geometria_ts = read_file('/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/geometria.ts')
launch_chromium_sh = read_file('/home/OPERATOR/Documentos/OpenSuperficies/docker/launch-chromium.sh')

# Additional code sections
code_annex_sec3 = f"""
### 3.6 Annotated Source Code Contracts: Backend IPC & Lifecycle

#### Contract A: `cockpit/app.go` (Wails v2 IPC Bridge)
```go
{app_go}
```

#### Contract B: `src/surfacebook/manager/uds.go` (srfd UDS Daemon Engine)
```go
{uds_go}
```

#### Contract C: `src/surfacebook/manager/manager.go` (Surface Manager Lifecycle Engine)
```go
{manager_go}
```

#### Contract D: `src/surfacebook/manager/mediacion.go` (Host Mediation & Census Engine)
```go
{mediacion_go}
```

#### Contract E: `src/surfacebook/manager/parada.go` (Emergency Stop Signal Engine)
```go
{parada_go}
```
"""

code_annex_sec6 = f"""
### 6.7 Annotated Source Code Contracts: Forensic Session Recording

#### Contract A: `src/surfacebook/grabador/objetivo.go` (Window Candidate Filtering & Dual XID Oracle)
```go
{objetivo_go}
```

#### Contract B: `cmd/srf-grabar/main.go` (Recording Engine CLI Entrypoint)
```go
{srf_grabar_main_go}
```

#### Contract C: `src/surfacebook/grabador/grabador.go` (Recording Engine & Forensic Verification)
```go
{grabador_go}
```
"""

code_annex_sec7 = f"""
### 7.6 Annotated Source Code Contracts: Terminal Stream & Security Guards

#### Contract A: `cockpit/frontend/src/lib/terminal/wsstream.ts` (SRF2 Binary WebSocket Protocol Client)
```typescript
{wsstream_ts}
```

#### Contract B: `cockpit/frontend/src/lib/terminal/termguard.ts` (DOM Renderer Protection & Canvas Surveillance)
```typescript
{termguard_ts}
```
"""

code_annex_sec9 = f"""
### 9.6 Annotated Source Code Contracts: Frontend State & Geometry

#### Contract A: `cockpit/frontend/src/lib/srfd.ts` (Frontend srfd Client & Error Mapping)
```typescript
{srfd_ts}
```

#### Contract B: `cockpit/frontend/src/lib/types/hypervisor.ts` (Cockpit Type Contracts)
```typescript
{hypervisor_ts}
```

#### Contract C: `cockpit/frontend/src/lib/capsulas.ts` (Slot & Workspace Projection)
```typescript
{capsulas_ts}
```

#### Contract D: `cockpit/frontend/src/lib/shell.ts` (Master Shell Rules & Hotkeys)
```typescript
{shell_ts}
```

#### Contract E: `cockpit/frontend/src/lib/geometria.ts` (Canvas Geometry & Scaling)
```typescript
{geometria_ts}
```

#### Contract F: `docker/launch-chromium.sh` (Chromium Container Launch Configuration)
```bash
{launch_chromium_sh}
```
"""

# Construct the full markdown body
markdown_body = (
    s1 + "\n" +
    code_annex_sec3 + "\n" +
    s2 + "\n" +
    code_annex_sec6 + "\n" +
    code_annex_sec7 + "\n" +
    s3 + "\n" +
    code_annex_sec9 + "\n"
)

# Measure raw body tokens
raw_tokens = len(enc.encode(markdown_body))
print(f"Constructed markdown body tokens (excluding frontmatter): {raw_tokens}")

# Hash all audited input files
files_to_hash = [
    '/home/OPERATOR/Documentos/OpenSuperficies/cmd/srf-grabar/main.go',
    '/home/OPERATOR/Documentos/OpenSuperficies/cmd/srf-terminal/main.go',
    '/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/grabador/grabador.go',
    '/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/grabador/objetivo.go',
    '/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/manager.go',
    '/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/uds.go',
    '/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/mediacion.go',
    '/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/parada.go',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/capsulas.ts',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/shell.ts',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/srfd.ts',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/types/hypervisor.ts',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/geometria.ts',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/components/CockpitMasterView.svelte',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/components/TelemetryMasterView.svelte',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/workspace/WorkspaceMatrix.svelte',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/wsstream.ts',
    '/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/termguard.ts',
    '/home/OPERATOR/Documentos/OpenSuperficies/docker/launch-chromium.sh'
]

inputs = []
for p in files_to_hash:
    with open(p, 'rb') as f:
        data = f.read()
        sha = hashlib.sha256(data).hexdigest()
        inputs.append({'path': p, 'sha256': sha, 'bytes': len(data)})

measured_constants = [
    {"key": "HOST_KERNEL", "value": "Linux aarch64 6.17.0-1018-nvidia", "state": "MEASURED", "origin": "Host kernel probe", "command": "uname -srm"},
    {"key": "HOST_MEM_TOTAL", "value": "122 GiB (130663006208 bytes)", "state": "MEASURED", "origin": "/proc/meminfo MemTotal", "command": "awk '/MemTotal/ {printf \"%.0f GiB (%d bytes)\", $2/1024/1024, $2*1024}' /proc/meminfo"},
    {"key": "HOST_MEM_AVAIL", "value": "66 GiB (70753255424 bytes)", "state": "MEASURED", "origin": "/proc/meminfo MemAvailable", "command": "awk '/MemAvailable/ {printf \"%.0f GiB (%d bytes)\", $2/1024/1024, $2*1024}' /proc/meminfo"},
    {"key": "HOST_NPROC", "value": "20 cores", "state": "MEASURED", "origin": "nproc host command", "command": "nproc"},
    {"key": "NEWTON_FRONTERA_SLOT", "value": "7ad7742694779a120383be30a8092c41e0f50ab5def02fc1df7d762a2427df5f", "state": "MEASURED", "origin": "newton-frontera estado", "command": "/home/OPERATOR/.local/lib/newton/newton-frontera estado"},
    {"key": "VITEST_TOTAL_PASSED", "value": "322 passed across 9 test files", "state": "MEASURED", "origin": "Vitest test suite execution", "command": "npm test -- --run"},
    {"key": "CANVAS_WIDTH", "value": "1264px", "state": "CITED", "origin": "geometria.ts LIENZO_W", "command": ""},
    {"key": "CANVAS_HEIGHT", "value": "1024px", "state": "CITED", "origin": "geometria.ts LIENZO_H", "command": ""},
    {"key": "HEADER_BAR_HEIGHT", "value": "40px", "state": "CITED", "origin": "geometria.ts BARRA_H", "command": ""},
    {"key": "PORT_XPRA_BASE", "value": "10020", "state": "CITED", "origin": "puertos.go DefaultXpraBase", "command": ""},
    {"key": "PORT_CDP_BASE", "value": "9220", "state": "CITED", "origin": "puertos.go DefaultCDPBase", "command": ""},
    {"key": "MAX_CAPSULE_SLOTS", "value": "80 slots (0..79)", "state": "CITED", "origin": "puertos.go DefaultN", "command": ""},
    {"key": "EMERGENCY_ABORT_HOLD_MS", "value": "1500 ms", "state": "CITED", "origin": "CockpitMasterView.svelte ABORT_HOLD_MS", "command": ""},
    {"key": "SCROLLBACK_CEILING", "value": "2000 lines", "state": "CITED", "origin": "termguard.ts SCROLLBACK_MAX", "command": ""},
    {"key": "SRF2_HEADER_BYTES", "value": "32 bytes", "state": "CITED", "origin": "wsstream.ts TAM_CABECERA", "command": ""},
    {"key": "HIGH_WATER_MARK_BYTES", "value": "2097152 bytes (2 MiB)", "state": "CITED", "origin": "wsstream.ts ALTA_MARCA_BYTES", "command": ""}
]

subagents = [
    {"kind": "research", "task": "Backend IPC & Daemon Auditor: app.go, uds.go, manager.go, mediacion.go, parada.go", "shard": "SA-01", "outcome": "ok"},
    {"kind": "research", "task": "Surface Runtime & Isolation Engineer: Docker L2, QEMU/KVM microVM, PTY jaulas, ports", "shard": "SA-02", "outcome": "ok"},
    {"kind": "research", "task": "Recording Engine & Forensic Specialist: srf-grabar, grabador.go, objetivo.go, XID arbitration", "shard": "SA-03", "outcome": "ok"},
    {"kind": "research", "task": "PTY Stream & Terminal Broker Engineer: wsstream.ts, termguard.ts, CajonAgentes.svelte, ptyserver.go", "shard": "SA-04", "outcome": "ok"},
    {"kind": "research", "task": "Frontend State & Contract Auditor: App.svelte, 4 views, contract bindings", "shard": "SA-05", "outcome": "ok"},
    {"kind": "research", "task": "AI Agent Automation & CDP Specialist: CDP protocol, drivers, popup & dialog handling", "shard": "SA-06", "outcome": "ok"},
    {"kind": "research", "task": "Bidirectional Gap & Deadlock Auditor: UI-to-Backend-to-Host mapping matrix, repair plan", "shard": "SA-07", "outcome": "ok"}
]

entities = [
    {"module": "manager", "symbol": "Request", "signature": "type Request struct { Comando string; Clase string; Slot uint16 }", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/uds.go", "line": 97},
    {"module": "manager", "symbol": "Response", "signature": "type Response struct { OK bool; RC int; Error string; Datos json.RawMessage }", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/uds.go", "line": 104},
    {"module": "manager", "symbol": "SurfaceInfo", "signature": "type SurfaceInfo struct { Slot uint16; Clase string; Contenedor string; ID string; PuertoXpra uint16; PuertoCDP uint16; LeaseEpoca uint64; PID int; Reserva uint64; CPUs float64; Estado string }", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/manager.go", "line": 53},
    {"module": "manager", "symbol": "SrfEstado", "signature": "type SrfEstado struct { Estado string; Parada string; Vivas int; ReservadoMiB uint64; DisponibleMiB uint64; SoberanaMiB uint64 }", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/manager/manager.go", "line": 68},
    {"module": "grabador", "symbol": "Candidato", "signature": "type Candidato struct { XID uint64; Nombre string; Clase string; WH []int; Mapeada bool; OverrideRedirect bool }", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/grabador/objetivo.go", "line": 22},
    {"module": "grabador", "symbol": "ElegirHost", "signature": "func ElegirHost(cands []Candidato) (Candidato, error)", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/grabador/objetivo.go", "line": 60},
    {"module": "grabador", "symbol": "eventoLinea", "signature": "type eventoLinea struct { SchemaVersion string; SessionID string; Sequence int; EventID string; EventType string; Source string; MonotonicNS int64; WallTime string; Payload map[string]any }", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/grabador/grabador.go", "line": 1484},
    {"module": "grabador", "symbol": "Manifiesto", "signature": "type Manifiesto struct { SchemaVersion string; SessionID string; Creado string; DuracionMS int64; Estado string; RazonIncompleta string; Display string; Objetivo ObjetivoInfo; Artefactos []string; Eventos EventosInfo; Video VideoInfo }", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/src/surfacebook/grabador/grabador.go", "line": 664},
    {"module": "main", "symbol": "App", "signature": "type App struct { ctx context.Context }", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go", "line": 25},
    {"module": "main", "symbol": "Enviar", "signature": "func (a *App) Enviar(comando, clase string, slot uint16) (*RespuestaSrfd, error)", "file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go", "line": 48}
]

wiring_points = [
    {"file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/app.go", "line": 48, "what": "Enviar UDS multiplexer bridge method", "consumers": ["srfd.ts", "CockpitMasterView.svelte", "App.svelte"]},
    {"file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte", "line": 42, "what": "srfd client instantiation via transporteWails()", "consumers": ["sondear() heartbeat loop", "provisioning action handler"]},
    {"file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/App.svelte", "line": 100, "what": "MasterWebGL2Broker bindContext singleton", "consumers": ["CockpitMasterView.svelte"]},
    {"file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/components/CockpitMasterView.svelte", "line": 367, "what": "triggerEmergencyAbort()", "consumers": ["srfd detener IPC"]},
    {"file_path": "/home/OPERATOR/Documentos/OpenSuperficies/cockpit/frontend/src/lib/terminal/CajonAgentes.svelte", "line": 149, "what": "alAccionDeCajon provision handler", "consumers": ["srfd iniciar IPC via App.svelte"]}
]

open_questions = [
    "Should PTY WebSocket server loopback port be statically pinned to 10015 or bound ephemerally and communicated dynamically to Wails via App.PtyUrl()?",
    "Should PBX extension lease management be integrated directly into srfd daemon or hosted as a parallel Unix Domain Socket (/run/srfd/pbx.sock)?",
    "Should recording sessions capture Xpra virtual display (:100+s) directly or attach to the nested host display (:1)?"
]

# Iterate to converge on final token count
estimated_tokens = raw_tokens + 1500  # header + frontmatter tokens

frontmatter = {
    "schema": "predigest-briefing/v1",
    "provenance": {
        "emitter_role": "WORKER",
        "emitter_model": "gemini-3.8-flash-high",
        "runtime": "antigravity-2",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "inputs": inputs,
        "tools_used": ["bash", "grep", "read_file", "newton_resolver", "newton_ejecutar"],
        "subagents": subagents
    },
    "target": "BUILDER_A",
    "class": 1,
    "budget": {
        "tokens_o200k": estimated_tokens,
        "ceiling_o200k": 100000,
        "tokenizer_ref": "tiktoken o200k_base (host measurement; Claude tokenizer counts ~1.7x more on XML [MEASURED 2026-09-08])"
    },
    "measured_constants": measured_constants,
    "entities": entities,
    "wiring_points": wiring_points,
    "open_questions": open_questions,
    "injection_flags": [],
    "not_verified": []
}

jsonschema.validate(instance=frontmatter, schema=schema)

# Generate header block
frontmatter_json = json.dumps(frontmatter, indent=2)
header_block = f"```json @ANPO:v2\n{frontmatter_json}\n```\n\n"
full_content = header_block + markdown_body

# Measure exact tokens
exact_tokens = len(enc.encode(full_content))
print(f"Initial exact tokens: {exact_tokens}")

# Update frontmatter with exact count if different
if exact_tokens != frontmatter["budget"]["tokens_o200k"]:
    frontmatter["budget"]["tokens_o200k"] = exact_tokens
    jsonschema.validate(instance=frontmatter, schema=schema)
    frontmatter_json = json.dumps(frontmatter, indent=2)
    header_block = f"```json @ANPO:v2\n{frontmatter_json}\n```\n\n"
    full_content = header_block + markdown_body
    exact_tokens = len(enc.encode(full_content))
    print(f"Final exact tokens: {exact_tokens}")

target_path = "/home/OPERATOR/Documentos/OpenSuperficies/PAQUETE_CONTEXTO_DESTILADO_E2E_AUDITORIA_Y_GRABACION.md"
with open(target_path, "w", encoding="utf-8") as f:
    f.write(full_content)

print(f"Successfully wrote {len(full_content)} characters ({exact_tokens} tokens o200k) to {target_path}")
