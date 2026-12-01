<!-- PLAN-OBRA: OPENSUPERFICIES NEXT-GEN VISUAL HYPERVISOR -->
<!-- origen: /home/OPERATOR/Documentos/newton-shell/docs/plantillas/PLANTILLA-PLAN-CAMPANA.v3.en.md -->
<!-- sha256_origen: ce6c91b63917f0d03f1f9b282938ff153532e21ddf08fff65dc58aec2391be4e [MEASURED 2026-09-16] -->
<!-- puente: GUIA-PREPLAN-CAMPANA.v1.en.md sha256 0633f0507f9c16c10203da2785bfe9c6caeec6287702baf5fd1f0decb50e61c5 [MEASURED 2026-09-16] -->
<!-- autor: Claude Opus 5 (Sovereign System Architect) -->
<!-- fecha: 2026-09-16 -->

# CAMPAIGN PLAN · OPENSUPERFICIES NEXT-GEN SOVEREIGN VISUAL HYPERVISOR (`srfd`)

> STRATEGIST: Claude Opus 5 · METAORCHESTRATOR / AUDITOR: Claude Fable 5.1 · CONSTRUCTOR: Antigravity 2 (Gemini 3.8 Flash High) · SOVEREIGN: Human Operator

---

## Q0 · IDENTITY, SCOPE AND WHAT MEASURES SUCCESS <!-- Q:IDENTIDAD -->

| box | value |
|---|---|
| `plan_id` | `opensuperficies-nextgen` |
| `version` | `3` |
| `supersedes` | `opensuperficies-v1` (closed with reservations), `opensuperficies-v2` (scaffold only, 12 units, never instantiated) |
| `unidades_totales` | `24` (U-00 … U-23) |
| `olas_totales` | `9` (wave 0 … wave 8) |
| `k_max_por_ola` | `4` |
| `plantilla_sha256` | `ce6c91b63917f0d03f1f9b282938ff153532e21ddf08fff65dc58aec2391be4e` [MEASURED] |
| `arquitectura_sha256` | `072e0afc76fc464d9cb0c16e5068e27f300a77cd8da63c52dedac0846e6cb47f` [MEASURED] |
| `dossier_v1_sha256` | `1828137a77c9685829e5c76a072608fc38fc9ceb5243c459f8c6557918cd836c` [MEASURED] |
| `inventario_v1_sha256` | `34febb47dda187c752eca4508c81a61eb316e1123f50f3c35c714f491ee0da03` [MEASURED] |
| `briefing_sha256` | `ebe5d56c8ab88c39609b7d6a41f8fcef12c89cb42fdb9417e1c38de854da1f44` [MEASURED] |
| `arranca` | when FASE 0 closes with sealed packages AND `PARADA.txt` reads `LIBRE` |
| `autoridad_de_inicio` | `operador-humano` (Sovereign Director). The Plaza does not approve |
| `fase_inicial` | `bloqueada` — `PARADA.txt` is ABSENT on disk [MEASURED 2026-09-16]; Q10 rule reads absence as `PARADA` |

### Sealed artifact baseline (host-verified 2026-09-16)

| Artifact | SHA-256 | Role |
|---|---|---|
| `motor/cdp_runner.py` | `434e5aa22468a7f404473a63797b9934591ae2c2b62b242d5f37aabb3331acd9` [MEASURED] | v1 engine, 485 lines; frozen reference oracle, NEVER modified (INV-4) |
| `scripts/docker-xpra-surface.sh` | `2ca3a604258f60f8b81bfef88e8876507ae9ce3a93791d2f164228ef413cdf89` [MEASURED] | v1 lifecycle script; frozen reference (INV-4) |
| `docker/Dockerfile.browser-arm64` | `18f5e8b61ae4c3333901e2dcea272e5ce5c050d58e22e4c7aa706134df845b2a` [MEASURED] | v1 OCI recipe, base for v2 image |
| `docker/verify-quarantine.sh` | `11be6bb2640fc745c49470bd611bd9aa15e8b5aed9a369b0fecf79037fe7ad8a` [MEASURED] | 14-door auditor, shell reference to be ported to Go |
| `adaptador/ADAPTADOR-ENTORNO-CAMPANA.json` | `bcc312fb75455a61391d767b4a97acb2f43c19cf82b8179a22cdfc1c5dc9db9f` [MEASURED] | environment adapter (Q11) |

> Every hash in this table was re-derived on the host with `sha256sum` and matches the sealed briefing's provenance block exactly [MEASURED 2026-09-16].

### OUT OF SCOPE, declared before starting

- Rewriting the OpenNewton Svelte 5 / Wails v2 shell. OpenSuperficies Next-Gen ships its own cockpit column and imports OpenNewton patterns as **algorithms**, never as a fork.
- Any form of fingerprint spoofing, stealth tooling, user-agent forgery, or CAPTCHA/Turnstile solving. SEC-01 is absolute: a challenge emits `RC_HUMANO = 7` and halts fail-closed.
- Kernel-tree, udev, or root-level mutations. `modprobe vhost_vsock` and `/dev/vhost-vsock` ACLs are OPERATOR actions, never agent actions (NoNewPrivs blocks `sudo` inside the cage [MEASURED]).
- WebGPU as a production assumption; WebRTC video transport; CGO in any Go target.
- Non-Chromium browsers in OCI capsules.

### WHAT MEASURES SUCCESS, written before starting so it is not negotiated later

1. `CGO_ENABLED=0 go build ./...` produces a single static `srfd` binary on linux/arm64, rc 0.
2. The ten `ABIERTO` blockers and two `PARCIAL` blockers of `bloqueos.jsonl` are each closed by a named unit with a reproducible third-party oracle and a discriminating negative contrast.
3. Four capsule classes reach a measurable state: Browser **CERRADA**, Desktop **CERRADA**, Terminal **CERRADA**, MicroVM **DENY-CLEAN** (Gate M-09 red ⇒ deterministic refusal, never degradation).
4. 32 acceptance gates `B-01 … B-32` in PASS with primary evidence and a distinct mutant per gate.
5. Host residuals at closure: 0 containers, 0 bridge networks, 0 published ports, 0 orphan processes, 0 zombie tasks.
6. The cockpit renders 24 admitted capsules at ≤ 16.6 ms frame budget in a 640–853 px column without a single WebGL context beyond one.

---

## Q1 · CONTEXT PACKAGES <!-- Q:PAQUETES -->

Two physically distinct files per INV-SEP-01. Coordinates used in Q7 must derive from these packages; unsealed coordinates are rejected as hallucinated.

| pack ref | path | tier | ceiling | state |
|---|---|---|---|---|
| `pack:surface` | `PAQUETE_CONTEXTO_DESTILADO_OPENSUPERFICIES_NEXT_GEN.md` | XL | 100,000 tok o200k | sealed, sha256 `ebe5d56c…` [MEASURED], 372,702 B [MEASURED] |
| `pack:enrich` | `contexto/PAQUETE_ENRIQUECIMIENTO_CATALOGOS_OPENSUPERFICIES.md` | M | 12,000 tok o200k | **AUSENTE — no inventar**; FASE 0 must emit it before U-22 |
| `pack:kernel` | `.destilado/SUB_04_*.md` + `SUB_08_*.md` | M | 12,000 tok | on disk [MEASURED] |
| `pack:frontend` | `.destilado/SUB_05_*.md` + `SUB_06_*.md` | M | 12,000 tok | on disk [MEASURED] |
| `pack:a2a` | `.destilado/SUB_09_*.md` + `SUB_10_*.md` | M | 12,000 tok | on disk [MEASURED] |
| `pack:motor` | `motor/cdp_runner.py` + `contrato/contrato-superficie.schema.json` | S | 6,773 tok [MEASURED] | on disk [MEASURED] |

Catalog enrichment pack registration target (`corteza/catalog_domain_registry.json`), state `TARGET`, priority 2:

```json
{"id":"opensuperficies","nombre":"OpenSuperficies","dominio":"agent-desktop-surfaces",
 "raiz":"/home/OPERATOR/Documentos/OpenSuperficies",
 "libros":["guias/GUIA-*.md","guias/RUNBOOK-*.md",".destilado/SUB_*.md","contexto/PAQUETE-*.md"],
 "maestro":["DOSSIER-CIERRE-OPENSUPERFICIES-V1.md","INVENTARIO-ARTEFACTOS.json","README.md"],
 "id_regex":"^(OSPF|SURF|SUB|REP|HAL|U)-[0-9A-Z_]+$",
 "anclas":["meta_node","heading_emdash","heading_libro","fila"],
 "estado":"TARGET","prioridad":2}
```

Verification after registration: `newton scr scr-cat-node-lookup '{"censo":true}'` must list domain `opensuperficies` with `libros >= 20`, `nodos > 0`; baseline census without it is 8 domains, `build_ms` 72 [MEASURED].

---

## Q2 · TRACEABLE OBJECTIVES <!-- Q:OBJETIVOS -->

| id | type | statement | origin evidence | expected result |
|---|---|---|---|---|
| `OBJ-1` | requisito | Replace the 14-subprocess Docker CLI path with one pure-Go Engine API client over `/var/run/docker.sock` | `SUB_02 D-SRF-01` | `srfd` launches, inspects and tears down a capsule with 0 `exec("docker")` calls |
| `OBJ-2` | defecto | Close the 13-vs-14 quarantine variable discrepancy and parameterize gate H by capsule class | `BLQ-U00-02`, `R-13` | Auditor evaluates 14 doors; `NO_AT_BRIDGE=1` browser / `=0` desktop, rc 0 |
| `OBJ-3` | defecto | Eliminate INV-7/B-20 anti-evasion census false positives on guides, schemas and adapters | `BLQ-U00-03`, `BLQ-U00-04`, `BLQ-U05-02` | Census scoped to executable trees yields exactly 0 while documentation retains the prohibition text |
| `OBJ-4` | defecto | Neutralize transient X11 atoms in the Display `:1` window-tree diff | `BLQ-INV-01` | Normalized `xwininfo` diff is exactly 0 lines across a full capsule lifecycle |
| `OBJ-5` | requisito | Bind Chromium strictly to loopback and mediate CDP through an internal Go relay | `BLQ-U04-01`, `BLQ-U04-02`, `R-14` | `--remote-debugging-address` removed; relay is the sole path; lateral bridge probe fails |
| `OBJ-6` | defecto | Resolve attachment chips by `aria-label` and `title` before `innerText` | `HAL-U13-37`, `DEC-2` | `G-ATTACH` settles a cosmetically truncated chip name in ≤ 15.0 s |
| `OBJ-7` | defecto | Purge residual `cite` markup and deduplicate harvest sources | `HAL-U13-38`, `HAL-U13-39` | Harvest emits unique URLs and clean text; ≥ 800 characters |
| `OBJ-8` | requisito | Enforce the 4-variable admission governor so 24 capsules never overflow host memory | `R-04`, `§6.3` | `24 × 2,112 MiB + 24 GiB reserve ≤ M_avail(t)` measured at admission, not assumed |
| `OBJ-9` | requisito | Implement ARIES-adapted WAL with two log classes and the `DesenlaceDeRC` mapping | `§8.2`, `§8.3` | `D(k) ≤ 1 + R(k)`; `EN_DUDA` is never re-dispatched |
| `OBJ-10` | requisito | Hot-switch read-only ⇄ operator by recycling only the Xpra layer via `--use-display` | `R-19` | Chromium, Xvfb, Openbox and the CDP socket survive; switch completes < 800 ms |
| `OBJ-11` | requisito | Deny MicroVM workloads fail-closed when Gate M-09 is red; never degrade to Docker | `SUB_08 §3` | `ErrSrfClaseBloqueada` with a machine-readable red-gate report; 0 Docker fallbacks |
| `OBJ-12` | entregable | Ship the 1/6-column cockpit on a 49" curved 4K display with a virtualized multislot stack | `SUB_05`, `SUB_06` | 640–853 px column, ≥ 24 cards virtualized, exactly 1 WebGL2 context, CLS = 0 |
| `OBJ-13` | requisito | Never unmount a live surface; occlude with `display:none` | `INV-PANTALLA-01` | Fold / screen swap costs 0 ms reconnect against the 16.2 s unmount penalty [MEASURED] |
| `OBJ-14` | entregable | Bind a synchronized OpenFresnel recorder to every capsule class | `SUB_09` | One button starts video + `eventos.jsonl` + `FLUJO.md` + `manifiesto.json` at `t0` |
| `OBJ-15` | entregable | Expose the nine PBX primitives of OpenSwitchboard inside the cockpit | `SUB_10 §3.1` | Phonebook, rooms, snoop, whisper and barge-in operate over `sbd.sock` |
| `OBJ-16` | requisito | Guarantee zero orphans through the 7-rung teardown ladder | `SUB_04 §3.4` | `cgroup.events` reports `populated 0`; `/proc` census reports 0 residuals |
| `OBJ-17` | entregable | Register `opensuperficies` in the dynamic catalog and calibrate a Tier-2 newton wrapper | `SUB_15 §2.3` | `scr-cat-node-lookup --censo` lists the domain; wrapper resolves via `newton resolver` |
| `OBJ-18` | entregable | Certify 32 `B-nn` gates and seal the repository in `_cas` | `PLANTILLA v3 Q12` | 32 PASS in `gates.jsonl`, Merkle root `n1:<hash>` re-verifiable cold |

---

## Q3 · DECISIONS <!-- Q:DECISIONES -->

| id | state | context | decision | consequences | supersedes |
|---|---|---|---|---|---|
| `DEC-1` | aceptada | v1 shelled out to Docker 14 times per launch | Pure-Go Engine API client over the UDS; CLI invocation is forbidden in `srfd` | Deterministic errors, no shell quoting, no subprocess reaping | `null` |
| `DEC-2` | aceptada | `xpra control readonly` does not exist in Xpra 3.1.x [CITED] | Read-only toggling is implemented by killing and restarting **only** the Xpra layer with `--use-display` | ~800 ms switch [MEASURED]; the application layer never restarts | `R-19` |
| `DEC-3` | aceptada | `--remote-debugging-address=0.0.0.0` is ignored by Chromium 152 | Chromium binds `127.0.0.1` only; an internal Go relay is the sole ingress | Lateral bridge CDP attack surface removed (FM-01) | `R-14` |
| `DEC-4` | aceptada | WebKitGTK evicts the 17th WebGL context | Exactly ONE WebGL2 context owned by the viewport shell; every card renders into an FBO / scissored viewport | No `webglcontextlost` cascade at 24 cards | `null` |
| `DEC-5` | aceptada | `CanvasAddon` and WebGL freeze the WebKitGTK 4.1 compositor on GB10 | xterm.js runs the **DOM renderer**, scrollback capped at 2,000 lines, red line at 56 canvas units | Compositor hangs eliminated; the backend ring is the true archive | `null` |
| `DEC-6` | aceptada | v1 applied `--memory=4g` blindly; `24 × 4 GiB = 96 GiB > 80.4 GiB avail` [MEASURED] | Per-class memory estimator `m̂_browser(P) = 64 MiB · ⌈(733 + 183P + 256)/64⌉`; governor reads `/proc/meminfo` at every admission | `24 × 2,112 MiB + 24 GiB ≈ 73.5 GiB` fits; no OOM collapse | `R-04` |
| `DEC-7` | aceptada | Gate M-09 is red on this host: `vhost_vsock` unloaded, `/dev/vhost-vsock` unreadable, guest kernel and rootfs absent [MEASURED] | MicroVMCapsule ships **complete but denied**: QMP client, vsock bridge and V-A…V-G gates are implemented and unit-tested against a fake QMP; admission returns `ErrSrfClaseBloqueada` | The class is auditable and ready; no silent degradation to Docker | `null` |
| `DEC-8` | aceptada | B-20 scanned markdown that documents the prohibition | Census scoped to `*.py`, `*.sh`, `*.go`, `*.ts`, `*.svelte` under `src/`, `motor/`, `scripts/`, `docker/`; documentation excluded by path, not by pattern weakening | Zero false alarms with the prohibition intact | `DEC-3 of v2 scaffold` |
| `DEC-9` | aceptada | `INV-1` failed on `_NET_WM_USER_TIME` and transient WM subwindows | Normalizer strips volatile atoms and sorts by stable window class before diff | `INV-1` becomes a mathematically strict oracle | `null` |
| `DEC-10` | aceptada | Three conflicting MPSC latencies are recorded in the corpus (34.18 / 51.37 / 67.10 ns/op) | The SLA is re-measured in U-00 on this silicon and the measured value becomes normative; the corpus values are demoted to `[CITED conflicting]` | One number, one witness, one benchmark file | `R-06` |
| `DEC-11` | aceptada | Doors L, M and N are named in the count but absent from the corpus table | The three missing doors are **declared AUSENTE** and specified in U-02 as: L = published-port census, M = capability-set audit (`CapEff`/`CapBnd`), N = seccomp mode assertion (`Seccomp: 2`) | 14 doors become enumerable and testable | `null` |
| `DEC-12` | aceptada | The mission names Plaza room `sala-opensuperficies-v2`, which does not exist [MEASURED] | The room is created by the Operator in FASE 0 as `sala-opensuperficies-nextgen`; the mission's name is recorded as an alias | No agent writes outside an existing room | `null` |

---

## Q4 · INVARIANT THEOREMS <!-- Q:INVARIANTES -->

| id | statement | oracle (literal) | tolerance | preserved during |
|---|---|---|---|---|
| `INV-1` | Host display `:1` window tree is identical before and after any capsule lifecycle, modulo volatile atoms | `diff -u /tmp/display1-norm-base.txt /tmp/display1-norm-curr.txt` | 0 lines | ALL |
| `INV-2` | The host active window is never stolen | `DISPLAY=:1 xdotool getactivewindow` | exact identity | ALL |
| `INV-3` | Zero residual processes after teardown | `pgrep -c -f 'srfd\|srf-ng\|xpra.*:100'` | 0 | ALL |
| `INV-4` | `motor/` and `scripts/` remain byte-identical; the Go rewrite lives in `src/` | `git diff --stat motor/ scripts/` | 0 files | ALL |
| `INV-5` | 14 quarantine doors green for every live capsule | `bin/srf cuarentena --capsula <id> --json` | 14 doors OK, rc 0 | U-02 U-08 U-13 U-23 |
| `INV-6` | Zero anti-evasion tooling in executable code | `grep -ricE 'stealth\|webdriver\|fingerprint\|undetected' src/ motor/ scripts/ docker/` | 0 occurrences | ALL |
| `INV-7` | Complete mediation: only `srfd` opens CDP, QMP, Xpra-control or Docker sockets | `ss -xp \| grep -cE 'docker.sock\|qmp.sock' \| xargs test 0 -eq` after excluding srfd's own pid | 0 foreign holders | ALL |
| `INV-8` | WAL ordering: the intention record is flushed before the first byte of an irreversible dispatch | `bin/srf-wal-verify --libro consumo.wal` | `LSN(INTENCION(k)) ≤ FlushedLSN(t_first_byte)` for all k | U-04 U-11 U-23 |
| `INV-9` | At most one dispatch per irreversible key: `D(k) ≤ 1 + R(k)` | `bin/srf-wal-verify --claves` | 0 violations | U-04 U-11 U-23 |
| `INV-10` | Admission never overflows: `M_avail(t) − Σ(m̂_c − u_c(t)) ≥ M_sob` | `bin/srf gobernador --simular --n 24 --json` | invariant holds for all 24 | U-05 U-23 |
| `INV-11` | Exactly one WebGL2 context exists in the cockpit | `document.querySelectorAll('canvas').length` vs live GL contexts probe | exactly 1 GL context | U-18 U-19 U-20 U-23 |
| `INV-12` | A mounted surface is never unmounted while its capsule lives | `grep -c '{#if' src/frontend/src/lib/slots/*.svelte` on surface wrappers | 0 conditional surface blocks | U-19 U-23 |
| `INV-13` | Zero orphans after `cgroup.kill` | `cat /sys/fs/cgroup/<slice>/cgroup.events` | `populated 0` | U-00 U-10 U-15 U-23 |
| `INV-14` | Every artifact carries a `.sha256` sidecar that verifies cold | `sha256sum -c --quiet evidencia/v2/*.sha256` | 0 failures | U-23 |
| `INV-15` | Recording artifacts exist at `t0` and are never truncated | `test -s video-000.mp4 -a -s eventos.jsonl -a -s FLUJO.md -a -s manifiesto.json` at `t0 + 1 s` | all four present | U-16 U-23 |

⛔ DECLARED GAPS: `INV-1` normalization is calibrated for the first time in U-02 and has no unfiltered predecessor. `INV-7` cannot be proven for processes outside the Newton cage; it is scoped to the cage's PID namespace.

---

## Q5 · ARITHMETIC CEILINGS <!-- Q:RECURSOS -->

| figure | value | derivation |
|---|---|---|
| `capacidad_del_orquestador` | `1000000` | nominal window of Fable 5.1 [CITED] |
| `umbral_de_relevo` | `700000` | 70 % of nominal |
| `tope_duro` | `850000` | 85 % of nominal |
| `presupuesto_de_cierre` | `150000` | `tope_duro − umbral_de_relevo` |
| `ocupacion_al_arrancar` | `185000` | measured at session open |
| `trabajo_productivo` | `515000` | `umbral_de_relevo − ocupacion_al_arrancar` |
| `reserva_del_orquestador` | `120000` | closing manoeuvre reserve |
| `cuota_por_ola` | `57222` | `trabajo_productivo / 9 olas` |
| **`techo_del_plan`** | **`32800`** | `5200 + 1150 × 24` (canonical Plantilla v3 formula) |
| `tokens_del_plan_medidos` | `23720` | `newton-verbo tok` over this file, o200k_base [MEASURED 2026-09-16] |
| **`techo_prompt_unidad`** | **`12000`** | Gate G3 envelope ceiling, `o200k_base` |
| **`k_max_por_ola`** | **`4`** | Gate G4 width bound |
| `timeout_unidad_s` | `1800` | 30 min hard wall per unit |
| `memoria_max_bytes_unidad` | `4294967296` | 4 GiB cgroup v2, perfil obrero |
| `pids_max_unidad` | `512` | perfil obrero PID ceiling |
| `reintentos_max_unidad` | `2` | before terminal failure |

### Host capacity arithmetic (re-measured 2026-09-16)

```
Total RAM                     124,609 MiB  = 121.7 GiB   [MEASURED free -m]
Available RAM                  80,400 MiB  =  78.5 GiB   [MEASURED free -m]
Reserve M_sob                  24,576 MiB  =  24.0 GiB   [TARGET]
Browser estimate m̂(P=6)         2,112 MiB               [TARGET, R-03 corrected]
24 × 2,112 MiB                 50,688 MiB  =  49.5 GiB
50,688 + 24,576 = 75,264 MiB  =  73.5 GiB  <=  80,400 MiB available  -> ADMISSIBLE
```

> The corpus records three different "available RAM" figures (78 GiB, 81.76 GiB, 82.4 GiB). The governor must therefore **never** use a constant: `M_avail(t)` is read from `/proc/meminfo` at every admission decision. Observed drift across the corpus and the host is 4.4 GiB [MEASURED].

Port plan, fixed by `SrfPlanPuertos` (supersedes the v1 drift formula, R-15):

```
Port_Xpra(s) = 10020 + s ,  Port_CDP(s) = 9220 + s ,  s in [0, 80)
```

---

## Q6 · DETERMINISTIC EXECUTION GRAPH <!-- Q:GRAFO -->

Kahn levels, `L(u) = 0` if `indegree(u) = 0`, else `L(u) = 1 + max L(deps)`. Width per wave ≤ 4 (G4). Resources disjoint within a wave (G5). Artifacts obey SSA: every write has exactly one producer (G1).

```jsonl
{"ola":0,"k":3,"unidades":["U-00","U-01","U-02"]}
{"ola":1,"k":4,"unidades":["U-03","U-04","U-05","U-06"]}
{"ola":2,"k":4,"unidades":["U-07","U-08","U-09","U-10"]}
{"ola":3,"k":4,"unidades":["U-11","U-12","U-13","U-14"]}
{"ola":4,"k":3,"unidades":["U-15","U-16","U-17"]}
{"ola":5,"k":1,"unidades":["U-18"]}
{"ola":6,"k":3,"unidades":["U-19","U-20","U-21"]}
{"ola":7,"k":1,"unidades":["U-22"]}
{"ola":8,"k":1,"unidades":["U-23"]}
```

Dependency edges (HARD, derived from `reads ∩ writes` plus declared `deps`):

```jsonl
{"u":"U-03","deps":["U-00"],"porque":"Engine API client consumes the L0 UDS dialer and cgroup handle"}
{"u":"U-04","deps":["U-00"],"porque":"WAL uses L0 flock and fsync primitives"}
{"u":"U-05","deps":["U-00"],"porque":"governor reads cgroup v2 tree via L0 controller"}
{"u":"U-06","deps":["U-02"],"porque":"census scoping reuses the quarantine path allowlist"}
{"u":"U-07","deps":["U-04"],"porque":"lease epochs are journalled as local-class WAL records"}
{"u":"U-08","deps":["U-01","U-03","U-02"],"porque":"capsule needs the port plan, the Docker client and the door auditor"}
{"u":"U-09","deps":["U-01","U-03"],"porque":"Xpra layer binds an allocated slot port through the Engine API exec channel"}
{"u":"U-10","deps":["U-00","U-05"],"porque":"PTY deck uses subreaper, cgroup birth and governor admission"}
{"u":"U-11","deps":["U-08","U-07"],"porque":"CDP engine attaches through the relay of U-08 under a lease from U-07"}
{"u":"U-12","deps":["U-04"],"porque":"harvest CAS writes are journalled and fsynced"}
{"u":"U-13","deps":["U-08","U-02"],"porque":"desktop image reuses the browser base and the class-parameterized door H"}
{"u":"U-14","deps":["U-00","U-05"],"porque":"QMP client and V-gates need L0 procfs parsers and the governor"}
{"u":"U-15","deps":["U-05","U-07","U-08","U-10"],"porque":"SurfaceManager composes governor, leases and the two live capsule classes"}
{"u":"U-16","deps":["U-08","U-10"],"porque":"recorder resolves an X11 XID or a PTY master from a live capsule"}
{"u":"U-17","deps":["U-10"],"porque":"PBX extensions bind to PTY sessions and their starttime tuple"}
{"u":"U-18","deps":["U-15"],"porque":"cockpit shell binds the srfd UDS contract"}
{"u":"U-19","deps":["U-18"],"porque":"stack mounts inside the cockpit shell"}
{"u":"U-20","deps":["U-18","U-09"],"porque":"cards embed the Xpra viewer adapter and the hot-switch verb"}
{"u":"U-21","deps":["U-18","U-10"],"porque":"drawer streams the terminal deck WebSocket fabric"}
{"u":"U-22","deps":["U-15","U-19"],"porque":"catalog and capacity guides document the shipped daemon and cockpit"}
{"u":"U-23","deps":["U-06","U-11","U-12","U-13","U-14","U-16","U-17","U-20","U-21","U-22"],"porque":"final certification observes every produced artifact"}
```

Exclusive resources per unit (G5 disjointness verified within each wave):

```jsonl
{"u":"U-00","rec":["fs:src/kernelbook"]}
{"u":"U-01","rec":["fs:src/displaybook/puertos","puerto:10020-10099","puerto:9220-9299"]}
{"u":"U-02","rec":["fs:src/quarantineoracle","display:1","docker:srf-probe"]}
{"u":"U-03","rec":["fs:src/dockerapi","socket:/var/run/docker.sock"]}
{"u":"U-04","rec":["fs:src/orchestratorbook/wal"]}
{"u":"U-05","rec":["fs:src/orchestratorbook/gobernador","cgroup:ia.slice/srf-gov"]}
{"u":"U-06","rec":["fs:scripts/censo"]}
{"u":"U-07","rec":["fs:src/orchestratorbook/arrendador"]}
{"u":"U-08","rec":["fs:src/displaybook/browser","docker:image:opensuperficies-browser-arm64:2.0.0","puerto:9220"]}
{"u":"U-09","rec":["fs:src/displaybook/xpra","puerto:10020","display:100"]}
{"u":"U-10","rec":["fs:src/kernelbook/pty","pty:deck"]}
{"u":"U-11","rec":["fs:src/displaybook/cdp","puerto:9221","fixture:dom"]}
{"u":"U-12","rec":["fs:src/databook/cas"]}
{"u":"U-13","rec":["fs:src/displaybook/desktop","docker:image:opensuperficies-desktop-arm64:1.0.0","puerto:10021"]}
{"u":"U-14","rec":["fs:src/displaybook/microvm","qmp:sock","vsock:cid3"]}
{"u":"U-15","rec":["fs:src/surfacebook","uds:srfd.sock","fs:bin/srf"]}
{"u":"U-16","rec":["fs:src/surfacebook/grabador","fs:videos"]}
{"u":"U-17","rec":["fs:src/surfacebook/pbx","uds:sbd.sock"]}
{"u":"U-18","rec":["fs:src/frontend/app"]}
{"u":"U-19","rec":["fs:src/frontend/stack"]}
{"u":"U-20","rec":["fs:src/frontend/cards"]}
{"u":"U-21","rec":["fs:src/frontend/terminal"]}
{"u":"U-22","rec":["catalog:registry","fs:guias"]}
{"u":"U-23","rec":["fs:evidencia/v2","fs:_cas"]}
```

Allocation by capability:

```jsonl
{"capacidad":"go-systems","unidades":["U-00","U-01","U-03","U-04","U-05","U-07","U-10","U-14","U-15"]}
{"capacidad":"oci-quarantine","unidades":["U-02","U-06","U-08","U-09","U-13"]}
{"capacidad":"cdp-dom","unidades":["U-11","U-12"]}
{"capacidad":"svelte5-wails","unidades":["U-18","U-19","U-20","U-21"]}
{"capacidad":"integracion-a2a","unidades":["U-16","U-17"]}
{"capacidad":"auditoria-sellado","unidades":["U-22","U-23"]}
```

---

## Q7 · THE UNITS <!-- Q:UNIDADES -->

Thirteen mandatory fields per unit: `id, title, executor, lang, reads, writes, resources, context, oracle, contrast, mutator, trace, why`. `oracle` must exit 0 on a correct build; `contrast` must exit non-zero on the mutant; `norm(oracle) ≠ norm(contrast)` (Gate G6).

### U-00 · KernelBook L0 Primitives

```yaml
id:        U-00
title:     KernelBook L0 - Vyukov MPSC, flock, cgroup v2, pidfd, subreaper
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_04_PERPLEXITY_TERMINALDECK_AND_SUPERVISION.md", ".destilado/SUB_15_DYNAMIC_CATALOGS_SUPER_RAG_AND_SCIENTIFIC_PAPERS.md"]
writes:    ["src/kernelbook/mpsc.go", "src/kernelbook/mpsc_test.go", "src/kernelbook/cgroup.go", "src/kernelbook/reaper.go", "src/kernelbook/flock.go", "evidencia/v2/u00-mpsc-bench.txt"]
resources: ["fs:src/kernelbook"]
context:   ["pack:kernel"]
oracle:    "CGO_ENABLED=0 go test -run TestMPSC -bench BenchmarkMPSCPush -benchmem ./src/kernelbook/... | tee evidencia/v2/u00-mpsc-bench.txt && grep -qE '0 B/op' evidencia/v2/u00-mpsc-bench.txt"
contrast:  "go test -run TestMPSCStubNotReenqueued ./src/kernelbook/... ; test $? -ne 0"
mutator:   "remove the stub re-enqueue in Pop (reproduces R-21) and assert the drain loses the last node"
trace:     [OBJ-16, INV-13]
why:       "Every book above L0 depends on a wait-free bus with 128-byte padding for Neoverse adjacent cache lines and on atomic cgroup birth; measuring the real ns/op here settles the three conflicting corpus latencies (DEC-10)."
```

### U-01 · Deterministic Slot and Port Allocator

```yaml
id:        U-01
title:     SrfPlanPuertos - TOCTOU-free slot reservation
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_01_OPENSUPERFICIES_V1_AUDIT_AND_V2_SEALED.md"]
writes:    ["src/displaybook/puertos.go", "src/displaybook/puertos_test.go", "evidencia/v2/u01-puertos.json"]
resources: ["fs:src/displaybook/puertos", "puerto:10020-10099", "puerto:9220-9299"]
context:   ["pack:surface"]
oracle:    "go test ./src/displaybook/... -run TestPlanPuertos && bin/srf-puertos --slot 0 --json | jq -e '.xpra==10020 and .cdp==9220'"
contrast:  "bin/srf-puertos --slot 80 --json ; test $? -ne 0"
mutator:   "restore the v1 formula cdp = p - 10000 + 9220 and assert slot 0 maps to 9240 instead of 9220"
trace:     [OBJ-5, INV-7]
why:       "v1 raced between `ss` probing and binding; the sealed plan is a pure function of the slot index and the reservation is an exclusive flock on the slot file, so two capsules can never agree on the same pair."
```

### U-02 · Quarantine Oracle, 14 Doors and Display :1 Normalizer

```yaml
id:        U-02
title:     Sub-5 ms quarantine gates, 14 enumerated doors, X11 tree normalizer
executor:  antigravity2-constructor
lang:      go
reads:     ["docker/verify-quarantine.sh", ".destilado/SUB_07_DOCKER_XPRA_ISOLATION_AND_OPERATOR_TAKEOVER.md"]
writes:    ["src/quarantineoracle/puertas.go", "src/quarantineoracle/procstatus.go", "src/quarantineoracle/mountinfo.go", "scripts/display1-normalizar.sh", "evidencia/v2/u02-puertas.json", "evidencia/v2/u02-display1.diff"]
resources: ["fs:src/quarantineoracle", "display:1", "docker:srf-probe"]
context:   ["pack:surface"]
oracle:    "bin/srf cuarentena --capsula srf-probe --clase browser --json | jq -e '.puertas|length==14 and (map(select(.tipo==\"veredicto\" and .verde==false))|length)==0' && test $(wc -l < evidencia/v2/u02-display1.diff) -eq 0"
contrast:  "bin/srf cuarentena --capsula srf-probe-poison --clase browser --json | jq -e '.verde==false'"
mutator:   "launch srf-probe-poison with -v /tmp/.X11-unix:/tmp/.X11-unix and assert Door A turns red"
trace:     [OBJ-2, OBJ-4, INV-1, INV-5]
why:       "Doors L, M and N were counted but never written down (DEC-11); enumerating them as published-port census, capability-set audit and seccomp assertion turns a folkloric '14 doors' into a machine-checkable verdict, and the same pass calibrates the :1 normalizer that closes BLQ-INV-01."
```

### U-03 · Pure-Go Docker Engine API Client

```yaml
id:        U-03
title:     Engine API over /var/run/docker.sock with exec hijack demultiplexing
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_02_PERPLEXITY_OPENSUPERFICIES_RESEARCH.md", "scripts/docker-xpra-surface.sh"]
writes:    ["src/dockerapi/cliente.go", "src/dockerapi/exec.go", "src/dockerapi/eventos.go", "src/dockerapi/cliente_test.go", "evidencia/v2/u03-engine.log"]
resources: ["fs:src/dockerapi", "socket:/var/run/docker.sock"]
context:   ["pack:surface"]
oracle:    "go test ./src/dockerapi/... && bin/srf-docker inspect opensuperficies-browser-arm64:1.0.0 --json | jq -e '.Size > 1000000000'"
contrast:  "strace -f -e trace=execve bin/srf-docker inspect opensuperficies-browser-arm64:1.0.0 2>&1 | grep -c 'execve.*docker' | xargs test 0 -eq ; test $? -eq 0"
mutator:   "reintroduce an exec.Command(\"docker\",\"inspect\") path and assert the execve census is non-zero"
trace:     [OBJ-1, INV-7]
why:       "Fourteen CLI subprocesses per launch were the single largest source of race conditions and orphan reaping bugs in v1; the 8-byte stream multiplexing header of the exec hijack is the only non-obvious part and is unit-tested against a recorded frame."
```

### U-04 · SrfLibroConsumo: ARIES-Adapted WAL

```yaml
id:        U-04
title:     Two-class intention log, DesenlaceDeRC, three-pass recovery
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_01_OPENSUPERFICIES_V1_AUDIT_AND_V2_SEALED.md", ".destilado/SUB_15_DYNAMIC_CATALOGS_SUPER_RAG_AND_SCIENTIFIC_PAPERS.md"]
writes:    ["src/orchestratorbook/wal.go", "src/orchestratorbook/desenlace.go", "src/orchestratorbook/recuperacion.go", "src/orchestratorbook/wal_test.go", "bin/srf-wal-verify", "evidencia/v2/u04-wal.jsonl"]
resources: ["fs:src/orchestratorbook/wal"]
context:   ["pack:surface"]
oracle:    "go test ./src/orchestratorbook/... -run 'TestWAL|TestRecuperacion' && bin/srf-wal-verify --libro evidencia/v2/u04-wal.jsonl --claves"
contrast:  "bin/srf-wal-verify --libro fixture/wal-doble-envio.jsonl --claves ; test $? -ne 0"
mutator:   "craft a log where key k carries two INTENCION records with one DESENLACE and assert D(k) <= 1 + R(k) is violated"
trace:     [OBJ-9, INV-8, INV-9]
why:       "External-class records must never be redone and never be undone; classical ARIES cannot be applied verbatim because a dispatched paid query is not reversible, so the only safe recovery is to resolve EN_DUDA by operator audit, never by retry."
```

### U-05 · SrfGobernador: Four-Variable Admission Governor

```yaml
id:        U-05
title:     Memory slack, PSI, CDP SLA and identity lock admission control
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_01_OPENSUPERFICIES_V1_AUDIT_AND_V2_SEALED.md"]
writes:    ["src/orchestratorbook/gobernador.go", "src/orchestratorbook/estimador.go", "src/orchestratorbook/gobernador_test.go", "evidencia/v2/u05-admision.json"]
resources: ["fs:src/orchestratorbook/gobernador", "cgroup:ia.slice/srf-gov"]
context:   ["pack:surface"]
oracle:    "bin/srf gobernador --simular --n 24 --json | jq -e '.admitidas==24 and .holgura_final_bytes > 0'"
contrast:  "bin/srf gobernador --simular --n 24 --mem-por-capsula 4294967296 --json | jq -e '.admitidas < 24'"
mutator:   "restore the v1 blind --memory=4g and assert the 24-capsule simulation is refused before overflow"
trace:     [OBJ-8, INV-10]
why:       "The non-overflow theorem only holds if M_avail(t) is read at admission time; the corpus itself disagrees by 4.4 GiB about how much RAM this host has, which is exactly why a constant would be a latent OOM."
```

### U-06 · Scoped Anti-Evasion Census

```yaml
id:        U-06
title:     INV-6 / B-20 census scoped to executable trees
executor:  antigravity2-constructor
lang:      sh
reads:     ["docker/verify-quarantine.sh", "guias/GUIA-OPERACION-SUPERFICIES.md"]
writes:    ["scripts/censo-antievasion.sh", "evidencia/v2/u06-censo.json"]
resources: ["fs:scripts/censo"]
context:   ["pack:motor"]
oracle:    "scripts/censo-antievasion.sh --json | jq -e '.ocurrencias==0 and .ficheros_escaneados > 0'"
contrast:  "printf 'stealth=1\\n' > /tmp/mutante.sh && scripts/censo-antievasion.sh --extra /tmp/mutante.sh --json | jq -e '.ocurrencias > 0'"
mutator:   "inject a forbidden token into a scanned executable and assert the census turns red"
trace:     [OBJ-3, INV-6]
why:       "Three of the ten open blockers were the scanner reading the documentation that explains what it forbids; scoping by path preserves the prohibition without weakening the pattern, which weakening would have done."
```

### U-07 · SrfArrendador: Leases with Fencing Epochs

```yaml
id:        U-07
title:     Per-destination monotonic fencing epochs and constant-time tokens
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_01_OPENSUPERFICIES_V1_AUDIT_AND_V2_SEALED.md", ".destilado/SUB_15_DYNAMIC_CATALOGS_SUPER_RAG_AND_SCIENTIFIC_PAPERS.md"]
writes:    ["src/orchestratorbook/arrendador.go", "src/orchestratorbook/arrendador_test.go", "evidencia/v2/u07-epocas.jsonl"]
resources: ["fs:src/orchestratorbook/arrendador"]
context:   ["pack:surface"]
oracle:    "go test ./src/orchestratorbook/... -run TestArrendadorEpoca && bin/srf arriendo --simular-reanudacion --json | jq -e '.escritura_zombi_rechazada==true'"
contrast:  "bin/srf arriendo --simular-reanudacion --sin-epoca --json | jq -e '.escritura_zombi_rechazada==false'"
mutator:   "disable the epoch comparison and assert a deposed holder's delayed write is accepted"
trace:     [OBJ-9, INV-8]
why:       "A paused agent that wakes after its lease expired is indistinguishable from a live one without a fencing token; comparing epochs at the storage boundary is the only defence that survives a stop-the-world pause."
```

### U-08 · BrowserCapsule v2 and Internal CDP Relay

```yaml
id:        U-08
title:     OCI image 2.0.0, loopback-only Chromium, Go CDP relay
executor:  antigravity2-constructor
lang:      go
reads:     ["docker/Dockerfile.browser-arm64", "docker/entrypoint.sh", "docker/launch-chromium.sh", ".destilado/SUB_07_DOCKER_XPRA_ISOLATION_AND_OPERATOR_TAKEOVER.md"]
writes:    ["docker/Dockerfile.browser-arm64.v2", "src/displaybook/browser.go", "src/displaybook/relay.go", "src/displaybook/browser_test.go", "evidencia/v2/u08-build.log", "evidencia/v2/u08-relay.json"]
resources: ["fs:src/displaybook/browser", "docker:image:opensuperficies-browser-arm64:2.0.0", "puerto:9220"]
context:   ["pack:surface"]
oracle:    "bin/srf capsula iniciar --clase browser --slot 0 && curl -sf http://127.0.0.1:9220/json/version | jq -e '.[\"Protocol-Version\"]==\"1.3\"' && bin/srf cuarentena --capsula srf-ng-0 --json | jq -e '.verde==true'"
contrast:  "docker exec srf-ng-0 sh -c 'curl -sf http://0.0.0.0:9222/json/version' ; test $? -ne 0"
mutator:   "add --remote-debugging-address=0.0.0.0 to launch-chromium.sh and assert the flag is still ignored, proving the relay is the sole path (R-14)"
trace:     [OBJ-1, OBJ-5, INV-5, INV-7]
why:       "FM-01 lateral bridge compromise is the highest-severity failure mode in the corpus; binding to loopback and rewriting webSocketDebuggerUrl inside the relay removes both the attack and the FM-02 discovery leak in one boundary."
```

### U-09 · Xpra Layer Recycler and Proxy Gateway

```yaml
id:        U-09
title:     Hot read-only <-> operator switch via --use-display layer recycling
executor:  antigravity2-constructor
lang:      go
reads:     ["docker/xpra-layer.sh", ".destilado/SUB_07_DOCKER_XPRA_ISOLATION_AND_OPERATOR_TAKEOVER.md"]
writes:    ["src/displaybook/xpra.go", "src/displaybook/xpraproxy.go", "docker/xpra-layer.v2.sh", "src/displaybook/xpra_test.go", "evidencia/v2/u09-reciclado.json"]
resources: ["fs:src/displaybook/xpra", "puerto:10020", "display:100"]
context:   ["pack:surface"]
oracle:    "PID0=$(bin/srf capsula pid --capsula srf-ng-0 --proc chromium) && bin/srf capsula intervenir --capsula srf-ng-0 && PID1=$(bin/srf capsula pid --capsula srf-ng-0 --proc chromium) && test \"$PID0\" = \"$PID1\" && jq -e '.ms < 800' evidencia/v2/u09-reciclado.json"
contrast:  "bin/srf capsula intervenir --capsula srf-ng-0 --metodo xpra-control ; test $? -ne 0"
mutator:   "attempt `xpra control :100 readonly no` and assert the command does not exist in Xpra 3.1.5 (R-19)"
trace:     [OBJ-10, INV-5]
why:       "The whole point of the takeover is that the browser session, its cookies, its DOM and its CDP socket survive the switch; only the streaming layer is disposable, and proving the Chromium PID is unchanged is the proof."
```

### U-10 · TerminalCapsule: PTY Fabric and Teardown Ladder

```yaml
id:        U-10
title:     TIOCGPTPEER allocation, TriRingThrottle, 7-rung zero-orphan teardown
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_04_PERPLEXITY_TERMINALDECK_AND_SUPERVISION.md", ".destilado/SUB_03_OPENNEWTON_MULTISLOTS_AND_TERMINAL_DECK.md"]
writes:    ["src/kernelbook/pty.go", "src/kernelbook/triring.go", "src/kernelbook/escalera.go", "src/kernelbook/pty_test.go", "evidencia/v2/u10-huerfanos.json"]
resources: ["fs:src/kernelbook/pty", "pty:deck"]
context:   ["pack:kernel"]
oracle:    "go test ./src/kernelbook/... -run 'TestPTY|TestTriRing' && bin/srf terminal estres --sesiones 50 --derribo && jq -e '.huerfanos==0 and .zombis==0 and .populated==0' evidencia/v2/u10-huerfanos.json"
contrast:  "bin/srf terminal estres --sesiones 50 --derribo --sin-cgroup-kill && jq -e '.huerfanos > 0' evidencia/v2/u10-huerfanos.json"
mutator:   "double-fork and setsid a child, then tear down without cgroup.kill and assert survivors appear"
trace:     [OBJ-16, INV-3, INV-13]
why:       "setsid and double-fork defeat every PGID-based kill; only atomic birth inside a cgroup plus recursive cgroup.kill contains an adversarial agent, and waitid(WNOWAIT) is what stops the subreaper stealing exit statuses from os/exec."
```

### U-11 · CDP Engine and Gate Ladder

```yaml
id:        U-11
title:     Typed CDP client, G-AUTH/G-HUMAN/G-ATTACH/G-SUBMIT, aria-label chip resolution
executor:  antigravity2-constructor
lang:      go
reads:     ["motor/cdp_runner.py", "contrato/contrato-superficie.schema.json", "fixture/superficie-fixture.html", "fixture/superficie-fixture-mutante-nombre.html"]
writes:    ["src/displaybook/cdp.go", "src/displaybook/puertas.go", "src/displaybook/adjunto.go", "src/displaybook/cdp_test.go", "evidencia/v2/u11-gates.json"]
resources: ["fs:src/displaybook/cdp", "puerto:9221", "fixture:dom"]
context:   ["pack:motor"]
oracle:    "bin/srf motor --fixture fixture/superficie-fixture-mutante-nombre.html --json | jq -e '.gates.attach==true and .rc==0' && git diff --stat motor/ | wc -l | xargs test 0 -eq"
contrast:  "bin/srf motor --fixture fixture/superficie-fixture-mutante-desafio.html --json | jq -e '.rc==7'"
mutator:   "serve a fixture containing a Turnstile challenge and assert RC_HUMANO=7 with zero dispatch"
trace:     [OBJ-6, INV-4, INV-6]
why:       "HAL-U13-37 was a cosmetic ellipsis in innerText defeating a correct upload; reading aria-label and title first makes the chip check independent of CSS truncation, and the gate ladder keeps the strict no-evasion contract that distinguishes rc 6 from rc 7."
```

### U-12 · Harvest Post-Processor and CAS

```yaml
id:        U-12
title:     cite purge, source deduplication, content-addressable harvest store
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_01_OPENSUPERFICIES_V1_AUDIT_AND_V2_SEALED.md", "evidencia/u13"]
writes:    ["src/databook/cosecha.go", "src/databook/cas.go", "src/databook/cosecha_test.go", "evidencia/v2/u12-cosecha.md", "evidencia/v2/u12-cosecha.md.sha256"]
resources: ["fs:src/databook/cas"]
context:   ["pack:motor"]
oracle:    "bin/srf cosecha --entrada fixture/cosecha-sucia.html --salida evidencia/v2/u12-cosecha.md --json | jq -e '.caracteres >= 800 and .fuentes_unicas == .fuentes_total' && grep -cE '<cite|\\[cite\\]' evidencia/v2/u12-cosecha.md | xargs test 0 -eq"
contrast:  "bin/srf cosecha --entrada fixture/cosecha-sucia.html --sin-limpieza --json | jq -e '.fuentes_unicas < .fuentes_total'"
mutator:   "feed a harvest with duplicated citation URLs and residual cite tags and assert the clean path removes both"
trace:     [OBJ-7, INV-14]
why:       "A harvest is the only irreversible product of a paid query; if it carries DOM debris or duplicated sources the query is effectively wasted, and the CAS sidecar is what lets a third party verify the artifact months later."
```

### U-13 · DesktopCapsule

```yaml
id:        U-13
title:     Openbox image, private D-Bus, AT-SPI2 perception ladder, XTEST injection
executor:  antigravity2-constructor
lang:      go
reads:     ["docker/Dockerfile.browser-arm64", ".destilado/SUB_07_DOCKER_XPRA_ISOLATION_AND_OPERATOR_TAKEOVER.md"]
writes:    ["docker/Dockerfile.desktop-arm64", "src/displaybook/desktop.go", "src/displaybook/xtest.go", "src/displaybook/desktop_test.go", "evidencia/v2/u13-atspi.json"]
resources: ["fs:src/displaybook/desktop", "docker:image:opensuperficies-desktop-arm64:1.0.0", "puerto:10021"]
context:   ["pack:surface"]
oracle:    "bin/srf capsula iniciar --clase desktop --slot 1 && docker exec srf-ng-1 busctl --address=unix:path=/run/newton-tenant/bus list | wc -l | xargs test 0 -lt && bin/srf cuarentena --capsula srf-ng-1 --clase desktop --json | jq -e '.verde==true'"
contrast:  "docker exec srf-ng-1 sh -c 'busctl --system list' ; test $? -ne 0"
mutator:   "attempt to reach the host system bus from inside the desktop capsule and assert it is unreachable while the private bus works"
trace:     [OBJ-2, INV-5]
why:       "R-13 showed that a universal NO_AT_BRIDGE=1 silently destroys the desktop perception ladder; parameterizing door H by class is what lets the same 14-door auditor certify two structurally different capsules."
```

### U-14 · MicroVMCapsule (Complete, Denied)

```yaml
id:        U-14
title:     QMP client, vsock Xpra bridge, gates V-A..V-G, M-09 fail-closed denial
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_08_MICROVM_QEMU_KVM_SURFACE_SUBSYSTEM.md"]
writes:    ["src/displaybook/microvm.go", "src/displaybook/qmp.go", "src/displaybook/vsockbridge.go", "scripts/microvm-quarantine.sh", "src/displaybook/microvm_test.go", "evidencia/v2/u14-m09.json"]
resources: ["fs:src/displaybook/microvm", "qmp:sock", "vsock:cid3"]
context:   ["pack:kernel"]
oracle:    "go test ./src/displaybook/... -run 'TestQMP|TestGatesV' && bin/srf capsula iniciar --clase microvm --slot 2 --json | jq -e '.error==\"ErrSrfClaseBloqueada\" and .gate==\"M-09\" and (.causas|length)==3'"
contrast:  "bin/srf capsula iniciar --clase microvm --slot 2 --degradar-a-docker ; test $? -ne 0"
mutator:   "request an explicit Docker degradation for a MicroVM workload and assert the flag is rejected, not honoured"
trace:     [OBJ-11]
why:       "Silent degradation is worse than refusal: it runs untrusted guest code against a shared 6.17 kernel while the operator believes a hardware MMU boundary exists. The three red causes (module unloaded, device unreadable, guest image AUSENTE) are reported as data so the operator can clear them with one root action."
```

### U-15 · SurfaceManager, srfd UDS and the `srf` CLI

```yaml
id:        U-15
title:     L6 lifecycle orchestration, SO_PEERCRED UDS, micro-JSON, PARADA.txt fail-closed
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_01_OPENSUPERFICIES_V1_AUDIT_AND_V2_SEALED.md", "scripts/srf"]
writes:    ["src/surfacebook/manager.go", "src/surfacebook/uds.go", "src/surfacebook/parada.go", "bin/srf", "bin/srfd", "src/surfacebook/manager_test.go", "evidencia/v2/u15-uds.json"]
resources: ["fs:src/surfacebook", "uds:srfd.sock", "fs:bin/srf"]
context:   ["pack:surface"]
oracle:    "bin/srfd --socket $XDG_RUNTIME_DIR/opensuperficies/srfd.sock & sleep 1 && stat -c '%a' $XDG_RUNTIME_DIR/opensuperficies/srfd.sock | xargs test 600 = && bin/srf estado --json | newton-verbo tok | jq -e '.tokens <= 120'"
contrast:  "rm -f PARADA.txt && bin/srf capsula iniciar --clase browser --slot 3 ; test $? -ne 0"
mutator:   "delete PARADA.txt and assert absence is read as PARADA, refusing every mutation"
trace:     [OBJ-1, INV-7, INV-3]
why:       "Complete mediation (INV-OS2-01) only means something if there is exactly one door; SO_PEERCRED plus a lease token makes the door authenticate the caller's kernel identity rather than a bearer string it could have copied."
```

### U-16 · Synchronized Recording Bridge

```yaml
id:        U-16
title:     SurfaceRecordingManager over OpenFresnel, dual XID oracle, clapperboard
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_09_OPENFRESNEL_VIDEO_AND_EVENT_RECORDING_INTEGRATION.md"]
writes:    ["src/surfacebook/grabador.go", "src/surfacebook/objetivo.go", "src/surfacebook/grabador_test.go", "evidencia/v2/u16-sesion.json"]
resources: ["fs:src/surfacebook/grabador", "fs:videos"]
context:   ["pack:a2a"]
oracle:    "bin/srf grabar iniciar --capsula srf-ng-0 --json && sleep 2 && D=$(jq -r .dir evidencia/v2/u16-sesion.json) && test -s $D/video-000.mp4 -a -s $D/eventos.jsonl -a -s $D/FLUJO.md -a -s $D/manifiesto.json && bin/srf grabar parar --capsula srf-ng-0 --json | jq -e '.desfase_ms != null'"
contrast:  "bin/srf grabar iniciar --capsula srf-ambiguo --json | jq -e '.error==\"grabador_objetivo_ambiguo\"'"
mutator:   "present two mapped windows of identical area for one PID and assert the selector fails closed rather than guessing"
trace:     [OBJ-14, INV-15]
why:       "INV-REC-05 exists because the first window returned for a PID is usually an unmapped 10x10 client leader; a tie on maximum area is genuinely ambiguous and recording the wrong window silently would poison every downstream dataset."
```

### U-17 · OpenSwitchboard A2A / PBX Bridge

```yaml
id:        U-17
title:     UDS client to sbd, nine PBX primitives, extension plan 300-699, S2 barge-in
executor:  antigravity2-constructor
lang:      go
reads:     [".destilado/SUB_10_OPENSWITCHBOARD_A2A_COMMUNICATION_AND_PBX_INTEGRATION.md"]
writes:    ["src/surfacebook/pbx.go", "src/surfacebook/extension.go", "src/surfacebook/pbx_test.go", "evidencia/v2/u17-phonebook.json"]
resources: ["fs:src/surfacebook/pbx", "uds:sbd.sock"]
context:   ["pack:a2a"]
oracle:    "bin/srf pbx registrar --slug srf-ng-0 --rol OPENSUPERFICIES --json | jq -e '.extension >= 300 and .extension <= 699' && bin/srf pbx phonebook --json | jq -e 'length > 0'"
contrast:  "bin/srf pbx registrar --slug srf-ng-0 --pid-falso 999999 --json ; test $? -ne 0"
mutator:   "register an extension against a recycled PID whose starttime differs and assert the anti-ghost reaper rejects it"
trace:     [OBJ-15]
why:       "A PBX extension that outlives its process is a ghost that silently swallows directives; binding the registration to <pid, starttime> makes liveness kernel-witnessed rather than heartbeat-inferred."
```

### U-18 · Cockpit Shell

```yaml
id:        U-18
title:     Wails v2 + Svelte 5 shell, 1/6 geometry, design tokens, CLS = 0 bootstrap
executor:  antigravity2-constructor
lang:      typescript
reads:     [".destilado/SUB_05_FRONTEND_ONE_SIXTH_4K_CURVED_UI_ARCHITECTURE.md", ".destilado/SUB_06_PERPLEXITY_FRONTEND_AND_VISTAS2D_3D.md"]
writes:    ["src/frontend/index.html", "src/frontend/src/app.css", "src/frontend/src/lib/types/hypervisor.ts", "src/frontend/src/lib/srfd.ts", "src/frontend/src/App.svelte", "evidencia/v2/u18-cls.json"]
resources: ["fs:src/frontend/app"]
context:   ["pack:frontend"]
oracle:    "npm --prefix src/frontend run build && node scripts/medir-cls.mjs --ancho 853 --alto 1440 --json | jq -e '.cls == 0 and .contextos_webgl <= 1'"
contrast:  "node scripts/medir-cls.mjs --ancho 853 --alto 1440 --sin-bootstrap --json | jq -e '.cls > 0'"
mutator:   "remove the synchronous head bootstrap and assert a measurable layout shift appears"
trace:     [OBJ-12, INV-11]
why:       "A theme applied after first paint produces a visible flash and a non-zero CLS on every cold start; the synchronous head script is the only place where the theme can be resolved before the first frame."
```

### U-19 · Virtualized Multislot Stack

```yaml
id:        U-19
title:     Vertical virtualized stack, permanent mounting, inertial smooth scroll
executor:  antigravity2-constructor
lang:      typescript
reads:     [".destilado/SUB_03_OPENNEWTON_MULTISLOTS_AND_TERMINAL_DECK.md", ".destilado/SUB_06_PERPLEXITY_FRONTEND_AND_VISTAS2D_3D.md"]
writes:    ["src/frontend/src/lib/stack/PilaMultislot.svelte", "src/frontend/src/lib/stack/virtualizador.ts", "src/frontend/src/lib/stack/pantallas.ts", "evidencia/v2/u19-scroll.json"]
resources: ["fs:src/frontend/stack"]
context:   ["pack:frontend"]
oracle:    "npm --prefix src/frontend run test -- stack && node scripts/medir-scroll.mjs --tarjetas 24 --json | jq -e '.p95_frame_ms <= 16.6 and .desmontajes == 0'"
contrast:  "node scripts/medir-scroll.mjs --tarjetas 24 --modo if-block --json | jq -e '.desmontajes > 0'"
mutator:   "wrap a surface in {#if visible} and assert the unmount counter rises, reproducing the 16.2 s reconnect penalty"
trace:     [OBJ-12, OBJ-13, INV-12]
why:       "Occlusion over teardown is the single most valuable lesson in the OpenNewton corpus: display:none costs nothing, while unmounting an iframe destroys the Xpra WebSocket and the X11 keyboard focus with it."
```

### U-20 · Capsule Cards and Hot Switch

```yaml
id:        U-20
title:     Four card archetypes, badge taxonomy, telemetry, read-only <-> operator switch
executor:  antigravity2-constructor
lang:      typescript
reads:     [".destilado/SUB_05_FRONTEND_ONE_SIXTH_4K_CURVED_UI_ARCHITECTURE.md"]
writes:    ["src/frontend/src/lib/cards/CapsuleCard.svelte", "src/frontend/src/lib/cards/CapsuleBadge.svelte", "src/frontend/src/lib/cards/XpraCanvas.svelte", "src/frontend/src/lib/cards/TelemetryBar.svelte", "src/frontend/src/lib/cards/visor.ts", "evidencia/v2/u20-switch.json"]
resources: ["fs:src/frontend/cards"]
context:   ["pack:frontend"]
oracle:    "npm --prefix src/frontend run test -- cards && node scripts/medir-contraste.mjs --tokens src/frontend/src/app.css --json | jq -e '.aaa_fallos == 0' && jq -e '.ms < 800 and .iframe_recargado == false' evidencia/v2/u20-switch.json"
contrast:  "node scripts/medir-contraste.mjs --tokens fixture/tokens-degradados.css --json | jq -e '.aaa_fallos > 0'"
mutator:   "lower --text-silver to a 3:1 ratio and assert the WCAG AAA audit fails"
trace:     [OBJ-10, OBJ-12]
why:       "The operator must be able to tell at a glance whether a surface can bite back; the amber READ-ONLY shield and the emerald OPERATOR glow are a safety control, not decoration, so their contrast is an invariant and not a preference."
```

### U-21 · Terminal Drawer

```yaml
id:        U-21
title:     CLI agent drawer, xterm.js DOM renderer, binary WS fabric, three-pass focus
executor:  antigravity2-constructor
lang:      typescript
reads:     [".destilado/SUB_03_OPENNEWTON_MULTISLOTS_AND_TERMINAL_DECK.md", ".destilado/SUB_04_PERPLEXITY_TERMINALDECK_AND_SUPERVISION.md"]
writes:    ["src/frontend/src/lib/terminal/CajonAgentes.svelte", "src/frontend/src/lib/terminal/TerminalPanel.svelte", "src/frontend/src/lib/terminal/wsstream.ts", "src/frontend/src/lib/terminal/termguard.ts", "evidencia/v2/u21-terminal.json"]
resources: ["fs:src/frontend/terminal"]
context:   ["pack:frontend"]
oracle:    "npm --prefix src/frontend run test -- terminal && node scripts/medir-terminal.mjs --paneles 56 --json | jq -e '.renderer==\"dom\" and .remontajes <= 1 and .scrollback <= 2000'"
contrast:  "node scripts/medir-terminal.mjs --paneles 56 --renderer canvas --json | jq -e '.renderer != \"dom\"'"
mutator:   "enable CanvasAddon and assert the guard refuses it, since a compositor hang throws no JS error to catch"
trace:     [OBJ-12, OBJ-15]
why:       "BUG-A FIX4C measured 1,001 synchronous remounts in one frame from an $effect observing the store it writes; untrack on the mount effect is the difference between a working deck and a frozen WebKit process at 100% CPU."
```

### U-22 · Catalog Registration, Newton Wrapper and Operational Guides

```yaml
id:        U-22
title:     Domain registration, Tier-2 calibration, capacity guide, canonical exit-code table
executor:  antigravity2-constructor
lang:      sh
reads:     [".destilado/SUB_15_DYNAMIC_CATALOGS_SUPER_RAG_AND_SCIENTIFIC_PAPERS.md", "guias/GUIA-OPERACION-SUPERFICIES.md", "guias/GUIA-CONCURRENCIA-Y-CAPACIDAD.md"]
writes:    ["contexto/PAQUETE_ENRIQUECIMIENTO_CATALOGOS_OPENSUPERFICIES.md", "guias/GUIA-OPERACION-SUPERFICIES.v3.md", "guias/GUIA-CAPACIDAD-HIPERVISOR.md", "guias/RUNBOOK-INCIDENTES.v2.md", "evidencia/v2/u22-censo.json"]
resources: ["catalog:registry", "fs:guias"]
context:   ["pack:enrich"]
oracle:    "newton scr scr-cat-node-lookup '{\"censo\":true}' | jq -e '.dominios.opensuperficies.libros >= 20' && grep -c '^| *[0-9] *|' guias/GUIA-OPERACION-SUPERFICIES.v3.md | xargs test 10 -eq"
contrast:  "grep -c '^| *[0-9] *|' guias/GUIA-OPERACION-SUPERFICIES.md | xargs test 10 -eq ; test $? -ne 0"
mutator:   "check the v1 guide and assert it lacks the complete 0..9 canonical table"
trace:     [OBJ-17]
why:       "An operator woken at 3 a.m. by rc 6 must be able to distinguish 'charged and unknown' from 'not sent' in one table lookup; the catalog registration is what makes that table retrievable in 72 ms without an LLM."
```

### U-23 · Certification, Cryptographic Inventory and Sealing

```yaml
id:        U-23
title:     32 B-nn gates, sidecar audit, CAS Merkle seal, closure dossier
executor:  antigravity2-constructor
lang:      sh
reads:     ["evidencia/v2", "INVENTARIO-ARTEFACTOS.json"]
writes:    ["evidencia/v2/gates.jsonl", "INVENTARIO-ARTEFACTOS-NEXTGEN.json", "INVENTARIO-ARTEFACTOS-NEXTGEN.json.sha256", "DOSSIER-CIERRE-OPENSUPERFICIES-NEXTGEN.md", "evidencia/v2/u23-sello.json"]
resources: ["fs:evidencia/v2", "fs:_cas"]
context:   ["pack:surface"]
oracle:    "jq -s 'map(select(.estado==\"PASS\"))|length' evidencia/v2/gates.jsonl | xargs test 32 -eq && sha256sum -c --quiet evidencia/v2/*.sha256 && jq -e '.raiz | startswith(\"n1:\")' evidencia/v2/u23-sello.json"
contrast:  "printf 'x' >> evidencia/v2/u12-cosecha.md && sha256sum -c --quiet evidencia/v2/u12-cosecha.md.sha256 ; test $? -ne 0"
mutator:   "append one byte to a sealed artifact and assert cold re-verification of the Merkle root diverges"
trace:     [OBJ-18, INV-14]
why:       "A campaign is only closed when a third party who trusts nobody can re-derive every verdict from the artifacts on disk; the seal is what converts 'we ran it' into 'you can check it'."
```

---

## Q8 · TURN JOURNAL SCHEMA AND ATOMIC APPEND CONTRACT <!-- Q:PROTOCOLO -->

| box | value |
|---|---|
| `diario` | `/home/OPERATOR/Documentos/OpenSuperficies/LOG-CAMPANA.md` (61 turns already recorded for v1 [MEASURED]; Next-Gen continues at turn 62) |
| `esquema_del_turno` | `newton-campana-turn/v1` |
| `una_linea_por_turno` | `si` — one JSON object per turn, one `O_APPEND` write, ≤ 4096 bytes |
| `turno_contiguo` | `T(k) = T(k−1) + 1`, no gaps, no duplicates |
| `quien_apenda` | `antigravity2-constructor` — exactly ONE writer per turn |
| `quien_audita` | `fable51-auditor` — an instrument distinct from the one that appends |
| `veredicto` | `CONFORME \| DISCONFORME \| ORACULO_MUERTO` |

### Atomic append contract

```
Invariant A1 (atomicity):   len(JSON_line) <= PIPE_BUF = 4096 bytes
Invariant A2 (mode):        open(path, O_WRONLY|O_APPEND|O_CREAT, 0644); one write(2); fsync(2)
Invariant A3 (single writer): exactly one process holds the append fd per turn
Invariant A4 (contiguity):  turno = 1 + max(turno) observed in the file at open time
Invariant A5 (verdict):     CONFORME requires rc == 0 AND contraste_rc != 0
Invariant A6 (no truncation): the journal is never rewritten, compacted or reordered
```

Mandatory keys:

```json
{"turno":62,"ts":"2026-09-17T09:14:03+02:00","plan_id":"opensuperficies-nextgen",
 "unidad":"U-00","ola":0,"ejecutor":"antigravity2-constructor",
 "oraculo":"CGO_ENABLED=0 go test -bench BenchmarkMPSCPush ./src/kernelbook/...",
 "rc":0,"contraste":"go test -run TestMPSCStubNotReenqueued ./src/kernelbook/...","contraste_rc":1,
 "veredicto":"CONFORME","commit":"<sha1>","checkpoint":"<sha256>",
 "idempotency_key":"U-00-<sha256 of writes set>"}
```

If a line would exceed 4096 bytes, the evidence is written to `evidencia/v2/<unidad>/` and the journal carries only its path plus sha256. Oversized journal lines are a contract violation, not a formatting problem.

---

## Q9 · VIGILANT SENTINEL RULES <!-- Q:AUTONOMO -->

The sentinel is **passive**. It observes and emits a verdict. It never acts.

| observer | reads | with | emits | NEVER |
|---|---|---|---|---|
| `vigia-pasivo` | `/proc` census, `cgroup.events`, socket table, `LOG-CAMPANA.md`, `PARADA.txt` | `scr-proc-sonda-anisotropica` (p50 6,936 µs [MEASURED]) | `reporte_estado.json` | spawns, kills, writes to any campaign artifact, mutates a cgroup, opens a capsule socket |

```
Sentinel prohibition set (hard):
  fork / clone / posix_spawn        -> FORBIDDEN
  kill / killpg / cgroup.kill       -> FORBIDDEN
  open(..., O_WRONLY|O_RDWR) on     -> FORBIDDEN for: LOG-CAMPANA.md, evidencia/**, src/**,
                                       PARADA.txt, plaza/**/*.jsonl
  connect() to srfd.sock/sbd.sock   -> FORBIDDEN
  read-only procfs / sysfs / stat   -> PERMITTED
  write to reporte_estado.json      -> PERMITTED (its single owned artifact)
```

Escalation is performed by a **different** instrument. The sentinel raises a flag; `scr-vigia-colapso` (gate F2, p50 4,834 µs [MEASURED]) halts the wave barrier; only the human operator or `fable51-auditor` may issue a repair order. A sentinel that can kill is a sentinel that can be wrong twice.

Decision rule governing autonomy:

```jsonl
{"si":"PARADA.txt ausente o contiene PARADA","entonces":"ninguna mutacion; solo lectura"}
{"si":"gate de cuarentena rojo","entonces":"detener la unidad, no reintentar, escalar"}
{"si":"rc==6 (RC_AMBIGUO)","entonces":"sellar EN_DUDA, jamas reintentar, escalar al operador"}
{"si":"rc==7 (RC_HUMANO)","entonces":"conmutar a intervencion del operador, jamas evadir"}
{"si":"holgura de memoria < M_sob","entonces":"denegar admision, no desalojar capsulas vivas"}
{"si":"ocupacion > umbral_de_relevo","entonces":"drenar y entregar relevo (Q11)"}
```

---

## Q10 · JOURNAL SPECIFICATION, CHECKPOINT AND RESUMPTION <!-- Q:PARADA -->

| what | value |
|---|---|
| `senal_de_parada` | `/home/OPERATOR/Documentos/OpenSuperficies/PARADA.txt` — **ABSENT on disk** [MEASURED 2026-09-16] |
| `su contenido` | `PARADA` or `LIBRE` plus an ISO-8601 timestamp. Judged by CONTENT, never by existence |
| `si falta` | read as `PARADA`. Fail-closed. This is the current state of the host |
| `quien lo mira` | every Q9 observer and the Q8 wave barrier, before every verdict |
| `canal fiable` | written state on disk; no external service participates |

### Ledger set

| file | schema | writer | append-only |
|---|---|---|---|
| `LOG-CAMPANA.md` | `newton-campana-turn/v1` | `antigravity2-constructor` | yes |
| `evidencia/v2/gates.jsonl` | `newton-campana-gate/v1` | `fable51-auditor` | yes |
| `bloqueos.jsonl` | `newton-campana-bloqueo/v1` | `fable51-auditor` | yes (status transitions are new lines, never edits) |
| `plaza/<sala>/antigravity.jsonl` | Plaza closed catalog | `antigravity2-constructor` | yes |
| `plaza/<sala>/fable.jsonl` | Plaza closed catalog | `fable51-auditor` | yes |
| `plaza/<sala>/opus.jsonl` | Plaza closed catalog | `opus5-estratega` | yes |

One file per writer (OFPW). Lamport ordering across files: `e_a ≺ e_b ⟺ L(e_a) < L(e_b) ∨ (L(e_a) = L(e_b) ∧ slug(e_a) < slug(e_b))`.

### Checkpoint and resumption

- `checkpoint`: a git commit SHA on the working tree taken upon closing each unit.
- `rollback_atomico`: return to `checkpoint_previo` is ALL or NOTHING — `git reset --hard <sha>` followed by `bin/srf purgar --todo` (containers, networks, ports, cgroups).
- `reanudar_desde`: deterministic rule — the first unit in `pendiente` whose dependencies are all `CONFORME` in the journal.
- `deduplicacion`: a unit whose `idempotency_key` already appears with verdict `CONFORME` is NOT relaunched.
- `evidencia`: every oracle execution writes its stdout to `evidencia/v2/<unidad>/` with a `.sha256` sidecar; 356 sidecars verified with 0 failures in v1 [MEASURED] is the standard to match or exceed.

---

## Q11 · ADAPTER CONTRACT REFERENCE AND HANDOVER <!-- Q:ADAPTADOR -->

⛔ The adapter is NOT copied here: it is NAMED and sealed. If the hash does not match, the plan is not instantiated (`C3` red).

| box | value |
|---|---|
| `adaptador` | `/home/OPERATOR/Documentos/OpenSuperficies/adaptador/ADAPTADOR-ENTORNO-CAMPANA.json` |
| `adaptador_sha256` | `bcc312fb75455a61391d767b4a97acb2f43c19cf82b8179a22cdfc1c5dc9db9f` [MEASURED 2026-09-16] |
| `adaptador_estado` | `REQUIERE ENMIENDA` — v1 adapter; Next-Gen adds `perfil=obrero`, Go 1.26.4 toolchain, `srfd` UDS path and the `opus5-estratega` role |
| `perfil` | `obrero` (`NEWTON_JAULA_PERFIL=obrero`, `nivel_jaula=2`, `dentro=true` [MEASURED]) |
| `entorno` | Linux aarch64 6.17.0-1018-nvidia · NVIDIA GB10 · 20 cores · 124,609 MiB RAM total / 80,400 MiB available [MEASURED] · Docker 29.2.1 · Xpra host 3.1.5 [MEASURED] · Go 1.26.4 linux/arm64 [MEASURED] · QEMU 8.2.2 [MEASURED] |
| `capacidades_requeridas` | pure-Go arm64 build (`CGO_ENABLED=0`), OCI arm64 image construction, raw CDP WebSocket, Svelte 5 + Wails v2, X11/D-Bus auditing, o200k tokenometry |
| `politica_de_aprobacion` | real paid queries, git commits, `catalog.tier2.json` mutations and any `modprobe`/udev change require explicit operator approval |
| `politica_de_evidencia` | immutable records under `evidencia/v2/` with a `.sha256` sidecar per oracle execution |
| `aislamiento_de_ejecucion` | `jaula` (Frontera Única Newton, stable slot `7fba44e2394c06520f5325be3de1e48a55cfe87db6f2ffcd74ae757778f005fe`, crystal `cerrado` [MEASURED]) |
| `codigo_preexistente` | `si` |

### Adapter amendment required before U-00

```jsonl
{"ev":"adaptador.amend","clave":"roles","valor":{"opus5-estratega":["plan.emit","gate.define"],"fable51-auditor":["gate.audit","orden.emit"],"antigravity2-constructor":["build","test","evidence.append"],"operador-humano":["commit","modprobe","approve.paid"]}}
{"ev":"adaptador.amend","clave":"toolchain","valor":{"go":"1.26.4","cgo":"0","node":"24.14.0","svelte":"5.56.2","wails":"v2"}}
{"ev":"adaptador.amend","clave":"sockets","valor":{"srfd":"$XDG_RUNTIME_DIR/opensuperficies/srfd.sock","sbd":"$XDG_RUNTIME_DIR/openswitchboard/sbd.sock"}}
```

### Handover contract (crossing `umbral_de_relevo` = 700,000)

Upon crossing the threshold: stop admitting, drain the live wave, confirm a written handover, exit. Upon reaching `tope_duro` = 850,000 without having exited: write an INCOMPLETE handover and exit anyway.

| N | what travels | value |
|---|---|---|
| `N1` | the PLAN and its hash | `PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md` + sha256 |
| `N2` | last checkpoint and last contiguous turn | commit digest + integer turn in `LOG-CAMPANA.md` |
| `N3` | the pending queue, one row per unit | ordered list of units in `pendiente` |
| `N4` | live executors to adopt | PGIDs of live containers, capsules and subagents |
| `N5` | open decisions and who authorizes them | `DEC-x` ids awaiting authorization |
| `N6` | re-measured resources and the next concrete action | measured tokens + the exact next command |

⛔ `aceptacion_del_relevo`: the recipient signs plan identity, checkpoint, last turn and assumed authority before issuing a single order.

---

## Q12 · ACCEPTANCE GATE MATRIX <!-- Q:VERIFICACION -->

`gates_totales = 32`. Every gate carries a literal primary-evidence oracle reproducible by a third party and a mutant contrast that must fail. `norm(contrast) ≠ norm(oracle)` for all 32.

| id | gate | unit | primary evidence (literal oracle) | mutant contrast |
|---|---|---|---|---|
| `B-01` | Zero-CGO static build | U-00 | `CGO_ENABLED=0 go build -o bin/srfd ./src/... && file bin/srfd \| grep -q 'statically linked'` | `CGO_ENABLED=1 go build -tags cgo ./src/...` must differ |
| `B-02` | MPSC wait-free, zero-alloc | U-00 | `go test -bench BenchmarkMPSCPush -benchmem ./src/kernelbook/... \| grep -qE '0 B/op.*0 allocs/op'` | remove the stub re-enqueue (R-21) |
| `B-03` | Atomic cgroup birth | U-00 | `bin/srf-cgtest --clone-into-cgroup --json \| jq -e '.nacido_dentro==true'` | post-hoc `cgroup.procs` write races |
| `B-04` | Port plan determinism | U-01 | `bin/srf-puertos --slot 0 --json \| jq -e '.xpra==10020 and .cdp==9220'` | v1 drift formula maps slot 0 to 9240 |
| `B-05` | Slot reservation exclusivity | U-01 | two concurrent `bin/srf-puertos --reservar 0`; second returns rc 69 | single-process reservation |
| `B-06` | 14 quarantine doors enumerated | U-02 | `bin/srf cuarentena --capsula srf-probe --json \| jq -e '.puertas\|length==14'` | 13-door build |
| `B-07` | Poisoned witness detected | U-02 | `bin/srf cuarentena --capsula srf-probe-poison --json \| jq -e '.verde==false'` | run on a clean container |
| `B-08` | Display :1 diff exactly zero | U-02 | `diff -u /tmp/display1-norm-base.txt /tmp/display1-norm-curr.txt \| wc -l` = 0 | unnormalized diff is non-zero |
| `B-09` | Active window intact | U-02 | `DISPLAY=:1 xdotool getactivewindow` identical before/after | inject a window on `:1` |
| `B-10` | Zero docker CLI subprocesses | U-03 | `strace -f -e trace=execve bin/srf capsula iniciar … \| grep -c 'docker'` = 0 | reintroduce `exec.Command("docker")` |
| `B-11` | Exec hijack demux correctness | U-03 | `go test -run TestExecHijackHeader ./src/dockerapi/...` | corrupt the 8-byte stream header |
| `B-12` | WAL flush-before-dispatch | U-04 | `bin/srf-wal-verify --libro consumo.wal` | reorder fsync after dispatch |
| `B-13` | At most one dispatch per key | U-04 | `bin/srf-wal-verify --claves` | double-INTENCION fixture |
| `B-14` | RC → outcome mapping complete | U-04 | `bin/srf-wal-verify --rc-map --json \| jq -e 'length==10'` | drop rc 8 from the table |
| `B-15` | 24-capsule admission fits | U-05 | `bin/srf gobernador --simular --n 24 --json \| jq -e '.holgura_final_bytes > 0'` | blind 4 GiB per capsule |
| `B-16` | Governor reads live memory | U-05 | `bin/srf gobernador --json \| jq -e '.origen_mem=="/proc/meminfo"'` | hardcoded constant |
| `B-17` | Anti-evasion census zero | U-06 | `scripts/censo-antievasion.sh --json \| jq -e '.ocurrencias==0'` | inject a forbidden token |
| `B-18` | Census scope excludes docs | U-06 | `scripts/censo-antievasion.sh --listar \| grep -c '\.md$'` = 0 | scan the whole tree (v1 behaviour) |
| `B-19` | Fencing epoch rejects zombie | U-07 | `bin/srf arriendo --simular-reanudacion --json \| jq -e '.escritura_zombi_rechazada==true'` | disable epoch comparison |
| `B-20` | Chromium loopback-only | U-08 | `docker exec srf-ng-0 ss -ltn \| grep -q '127.0.0.1:9222'` and no `0.0.0.0:9222` | add `--remote-debugging-address=0.0.0.0` |
| `B-21` | CDP relay is sole ingress | U-08 | `curl -sf http://127.0.0.1:9220/json/version \| jq -e '.["Protocol-Version"]=="1.3"'` | stop the relay |
| `B-22` | Xpra hot switch preserves PID | U-09 | Chromium PID identical across `intervenir`/`blindar` | restart the whole container |
| `B-23` | Hot switch under 800 ms | U-09 | `jq -e '.ms < 800' evidencia/v2/u09-reciclado.json` | full capsule restart exceeds it |
| `B-24` | Zero orphans after 50-session teardown | U-10 | `jq -e '.huerfanos==0 and .zombis==0' evidencia/v2/u10-huerfanos.json` | teardown without `cgroup.kill` |
| `B-25` | G-ATTACH resolves truncated chip | U-11 | `bin/srf motor --fixture …-mutante-nombre.html --json \| jq -e '.gates.attach==true'` | innerText-only resolver |
| `B-26` | Challenge halts at rc 7 | U-11 | `bin/srf motor --fixture …-mutante-desafio.html --json \| jq -e '.rc==7'` | clean fixture returns 0 |
| `B-27` | Engine tree untouched | U-11 | `git diff --stat motor/ scripts/ \| wc -l` = 0 | modify one byte in `cdp_runner.py` |
| `B-28` | Harvest clean and deduplicated | U-12 | `jq -e '.caracteres>=800 and .fuentes_unicas==.fuentes_total'` | `--sin-limpieza` path |
| `B-29` | Desktop private bus, host bus unreachable | U-13 | private `busctl` lists; system `busctl` fails | mount the host bus |
| `B-30` | MicroVM denied, never degraded | U-14 | `jq -e '.error=="ErrSrfClaseBloqueada" and .gate=="M-09"'` | `--degradar-a-docker` is refused |
| `B-31` | Cockpit: CLS 0, one GL context, 24 cards at 16.6 ms | U-18/19/20/21 | `jq -e '.cls==0 and .contextos_webgl<=1 and .p95_frame_ms<=16.6'` | `{#if}` unmount mode |
| `B-32` | Cold seal re-verifies | U-23 | `sha256sum -c --quiet evidencia/v2/*.sha256 && jq -e '.raiz\|startswith("n1:")'` | append one byte to a sealed artifact |

---

## Q13 · RISKS, LIMITS AND UNVERIFIED <!-- Q:LIMITES -->

| id | risk (how this fails) | unit | control that closes it | residual |
|---|---|---|---|---|
| `RISK-1` | `vhost_vsock` is never loaded and MicroVM stays denied for the whole campaign | U-14 | The class ships complete and tested against a fake QMP; admission returns a machine-readable three-cause red report so the operator can clear it with one root action | MicroVM remains `DENY-CLEAN`; no capability is silently lost |
| `RISK-2` | WebKitGTK evicts the WebGL context under DMA-BUF/NVIDIA GBM and the cockpit goes black | U-18 | One context only; `webglcontextlost`/`restored` state machine with full CPU-side scene retention; `$XDG_SESSION_TYPE` and `/dev/dri` probed before touching `WEBKIT_DISABLE_DMABUF_RENDERER` | A restore pass costs one frame of shader recompilation |
| `RISK-3` | Resize storms during split-pane dragging crash Xvfb and drop CDP | U-19/U-20 | `fitLocal()` on rAF for local CSS scaling; remote Xrandr debounced 150 ms; latest-wins queue drops intermediate jitter | Brief visual scaling artefact while the remote catches up |
| `RISK-4` | A paid query is dispatched twice after a crash | U-04/U-11 | External-class WAL records are never redone; `EN_DUDA` is resolved by operator audit only; `D(k) ≤ 1 + R(k)` is machine-verified | One query may be charged and its result lost; never charged twice |
| `RISK-5` | Cloudflare Turnstile blocks an automated flow | U-11 | Immediate `RC_HUMANO=7`, zero dispatch, zero retry, operator takeover via Xpra recycling | Requires a human; this is the intended behaviour, not a defect |
| `RISK-6` | 20 cores saturate with 4 llvmpipe-painting capsules | U-05 | PSI `cpu.some` threshold 20 % in the admission governor; 5 CPU cap per container | Xpra frame rate degrades before admission is refused |
| `RISK-7` | The three conflicting MPSC latencies propagate into an SLA nobody can meet | U-00 | Re-measure on this silicon; the corpus values are demoted to `[CITED conflicting]` and the benchmark file becomes the only witness | The published SLA may be slower than the most optimistic corpus claim |
| `RISK-8` | The Plaza room named in the mission does not exist and agents write into the void | FASE 0 | Room created by the operator before the first order; `sala-opensuperficies-v2` recorded as an alias of `sala-opensuperficies-nextgen` | None once created |
| `RISK-9` | `PARADA.txt` is never created and the campaign cannot start | FASE 0 | Documented as the single blocking precondition in the handover; fail-closed is intentional | The campaign stays blocked, which is the safe state |
| `RISK-10` | The v1 adapter hash is enforced while the adapter needs Next-Gen fields | U-00 | Adapter amended and re-sealed in FASE 0; the plan binds the NEW hash, never a stale one | One extra operator approval before wave 0 |

### UNVERIFIED — declared, not invented

| item | status | evidence |
|---|---|---|
| Guest kernel (`vmlinuz`/`Image`) and guest rootfs with Xpra for aarch64 | **AUSENTE — no inventar** | filesystem census across `/home/OPERATOR` returns 0 matches [MEASURED 2026-09-16] |
| `vhost_vsock` kernel module loaded | **NO** | `lsmod \| grep -c vsock` = 0; `CONFIG_VHOST_VSOCK=m` [MEASURED] |
| `/dev/vhost-vsock` readable by the cage | **NO** | node present, owner resolves to `nobody nogroup` inside the cage [MEASURED] |
| `opensuperficies-desktop-arm64` image | **TARGET** | absent from `docker images` [MEASURED] |
| Quarantine doors L, M, N | **AUSENTE in corpus**, specified in U-02 by DEC-11 | corpus table enumerates A..K only |
| `PAQUETE_ENRIQUECIMIENTO_CATALOGOS_OPENSUPERFICIES.md` | **AUSENTE** | not on disk; FASE 0 deliverable |
| `PARADA.txt` | **AUSENTE** | read as `PARADA` per Q10 [MEASURED] |
| Plaza room for this campaign | **AUSENTE** | 53 rooms present; only `sala-docker-xpra` relates to this lineage [MEASURED] |
| MPSC end-to-end latency | **CONFLICTING** | 34.18 / 51.37 / 67.10 ns/op across three corpus shards; re-measured in U-00 |
| Available host RAM | **DRIFTING** | 78 / 81.76 / 82.4 GiB in corpus vs 78.5 GiB measured now; governor reads it live |

### Corpus refutations discovered during this analysis

| id | refuted claim | host reality [MEASURED 2026-09-16] | consequence |
|---|---|---|---|
| `R-22` | `plantilla_sha256 = d9c702a4…` (SUB_13 Q0) | `ce6c91b63917f0d03f1f9b282938ff153532e21ddf08fff65dc58aec2391be4e` | Q0 of the v2 scaffold would fail `C3`; Next-Gen binds the measured hash |
| `R-23` | `GUIA-PREPLAN-CAMPANA.v1.en.md` sha `488a0e82…` (SUB_13) | `0633f0507f9c16c10203da2785bfe9c6caeec6287702baf5fd1f0decb50e61c5` | bridge guide reference corrected |
| `R-24` | `arquitectura_sha256 = 2f99ca40…` (SUB_13 Q0) | `072e0afc76fc464d9cb0c16e5068e27f300a77cd8da63c52dedac0846e6cb47f` | sealed architecture reference corrected |
| `R-25` | `DOSSIER-CIERRE…` sha `40fef3a1…` (SUB_13) | `1828137a77c9685829e5c76a072608fc38fc9ceb5243c459f8c6557918cd836c` | the briefing provenance block was right; SUB_13 was wrong |
| `R-26` | Newton-Shell v3.7.0 (SUB_02, SUB_14) | `3.9.1`, sha256 `061c335a…`, `nivel_jaula 2` | version pin updated; SUB_01 already carried the correct value |
| `R-27` | `qemu-system-aarch64` absent (SUB_02 §1.1) | present, `8.2.2` | already corrected by R-11; restated because SUB_02 still carries the stale claim |
| `R-28` | `/dev/vhost-vsock` present implies usable (SUB_02 §1.1) | node present, module unloaded, unreadable from the cage | M-09 stays RED; presence is not permission |

All five artifact hashes in the briefing's provenance block (`DOSSIER`, `cdp_runner.py`, `docker-xpra-surface.sh`, `Dockerfile.browser-arm64`, `verify-quarantine.sh`) were re-derived on the host and match byte-for-byte [MEASURED]. The four refutations above are confined to the SUB_13 scaffolding header, whose template and architecture references are stale.

---

*Plan emitted by Claude Opus 5, Sovereign System Architect. Every coordinate traced to the sealed briefing or to a host measurement taken 2026-09-16. What is not on disk is declared AUSENTE — no inventar.*
