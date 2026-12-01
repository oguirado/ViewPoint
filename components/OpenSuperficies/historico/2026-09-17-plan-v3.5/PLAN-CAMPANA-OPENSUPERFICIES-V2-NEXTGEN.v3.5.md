<!-- PLAN-OBRA: OPENSUPERFICIES NEXT-GEN VISUAL HYPERVISOR · v3.5 -->
<!-- template: /home/OPERATOR/Documentos/newton-shell/docs/plantillas/PLANTILLA-PLAN-CAMPANA.v3.en.md sha256 ce6c91b63917f0d03f1f9b282938ff153532e21ddf08fff65dc58aec2391be4e [MEASURED] -->
<!-- bridge: GUIA-PREPLAN-CAMPANA.v1.en.md sha256 0633f0507f9c16c10203da2785bfe9c6caeec6287702baf5fd1f0decb50e61c5 [MEASURED] -->
<!-- author: Claude Opus 5 (opus5-estratega) · 2026-09-16 · amended 2026-09-17 (v3.2, BLQ-NG-01, operator authorization opus-22; v3.3, A-20, BLQ-NG-04, operator authorization OQ-7; v3.4, A-21..A-27, operator approval of V-1..V-6 in chat 2026-09-17; v3.5, A-28..A-34, autonomous worker factory, operator mandate in chat 2026-09-17) -->
<!-- supersedes: v3.4 sha256 b6f9ab868d46508f266edd6c63eecccee7652e7c22fecb124376104e81ffa130 (historico/2026-09-17-plan-v3.4/); v3.3 sha256 896a784b9ca1c18b2835023ec7a0bffad0c616e53973e43582d5b78f21924eb3 (historico/2026-09-17-plan-v3.3/); v3.2 sha256 c023603861cd6b5232623635d6bbf385010867235b7b58b8cf20e596bdb238ab (historico/2026-09-17-plan-v3.2/); v3.1 sha256 9fa9d08db7a3bd95b8d3c4af625f498d9a20bb216aafeb644bd75a5b8a181c48 (historico/2026-09-17-plan-v3.1/); v3.0 sha256 16dfbad294a17ed311324cca25ea1494d3f3e03ee157557a106a81fcd8a601eb (historico/2026-09-16-plan-v3.0/) -->

# CAMPAIGN PLAN · OPENSUPERFICIES NEXT-GEN SOVEREIGN VISUAL HYPERVISOR (`srfd`) · v3.5

> STRATEGIST: `opus5-estratega` · METAORCHESTRATOR / GATE AUDITOR: `opus5-metaorquestador` (Claude Opus 5, Claude Code / Claude Desktop) · FACTORY: `antigravity2-constructor` (Antigravity 2, Gemini 3.8 Flash subagents) · INDEPENDENT ORACLE RUNNER: `antigravity2-verificador` · RESERVE: `fable51-auditor` (inactive) · SOVEREIGN: `operador-humano`
>
> Language rule: every prompt, Plaza payload, journal line, evidence note and reasoning trace is English. Spanish appears only inside `<operator_summary_es>`.

## A · AMENDMENT LEDGER v3.0 → v3.1

| id | defect found in v3.0 by the FASE 0 cold audit | correction |
|---|---|---|
| A-01 | Newton pin `061c335a…` stale; binary reinstalled at 09:49 | pin `78d3c0926942c0dbf95ba59624ff22151bfa060b0203c3aa4cea76248d7bed48` [MEASURED] |
| A-02 | OBJ-12 / U-18 geometry 640–853 × 1440 refuted by operator mandate and by `xrandr` (3840×2160) | 1280 px column, 1271 px DOM width, canvas **1264×1024** (1/6) and **1264×2080** (1/3); DEC-13 |
| A-03 | DEC-7 "MicroVM denied" obsolete: unprivileged QEMU/KVM with user-mode net and virtio-serial measured working | DEC-7 superseded by DEC-14; U-14 boots; new guest-image unit U-24 |
| A-04 | `git diff` oracles on a repository that is not a git repository | manifest oracle `scripts/ng/campana.sh linea-base`; checkpoint by published instrument |
| A-05 | INV-4 froze `scripts/` while units wrote new files there | INV-4 scoped to the 21-file v1 manifest; new files live under `scripts/ng/`, `docker/ng/`, `fixture/ng/` |
| A-06 | Oracles invoked `bin/srf <verb>` before the unit producing `bin/srf` existed (hidden dependency in 9 units) | one command per unit, `bin/srf-<verb>`, built inside the unit's own oracle; `bin/` is build output, never a write |
| A-07 | Same-wave units edited the same Go package (`displaybook`, `orchestratorbook`, `surfacebook`) | one package per unit; capsule classes are separate commands `srf-capsula-<class>` |
| A-08 | `pgrep -c -f` counts its own shell (reproduced in this audit: 3 false residues) | residue census by `campana.sh residuos` (docker, ss, sibling cgroups, `ps -eo comm=`) |
| A-09 | Cage facts ignored: private PID ns, host net ns, seccomp baseline filters=1, `EBUSY` on sub-cgroups of the command cage, no `cpu` delegation, no `ptrace` | V-C compares filters; per-capsule cgroups are siblings under `ia.slice`; CPU limits by affinity; B-10 is structural, not `strace` |
| A-10 | Wails v2 needs cgo on Linux, contradicting a blanket zero-CGO rule | DEC-16: headless `CGO_ENABLED=0 go build ./...`; cockpit GUI is the single cgo exception (`//go:build cockpit`), as in OpenNewton `build-local.sh` [CITED] |
| A-11 | Waves were not strict Kahn levels; U-09 needed a live capsule from U-08 in the same wave | waves recomputed as exact Kahn levels with every hidden dependency made explicit |
| A-12 | Every unit could add Go modules concurrently | U-00 pins the whole approved module set once; `go.mod`/`go.sum` have a single writer |
| A-13 | Metaorchestrator role assigned to Fable 5.1 | operator ratified Opus 5 as metaorchestrator; Fable is reserve |
| A-14 | Mutant switches shipped as runtime flags (`--sin-epoca`, `--sin-limpieza`) | mutants are build tags compiled only for the contrast |
| A-15 | Anti-evasion census regex written literally inside the scanned tree (v1 lesson D-F0-01) | census pattern stored obfuscated (`st[e]alth` form) |
| A-16 | OpenSwitchboard assumed to expose a UDS; `sbd` v1.0.0 exposes CLI verbs only [MEASURED] | DEC-17: PBX bridge binds to the `sbd` CLI through the launcher allowlist |
| A-17 | `pack:enrich` v1 mis-mapped gates and cited absent papers | `contexto/PAQUETE-ENRIQUECIMIENTO-CATALOGOS-OPENSUPERFICIES-V2.md` |

### A2 · AMENDMENT LEDGER v3.1 → v3.2 (BLQ-NG-01 · operator authorization `opus-22` · 2026-09-17)

| id | defect found in v3.1 during wave 0 (U-00 attempt 1, `opus-14`, `bloqueos-1`) | correction |
|---|---|---|
| A-18 | U-00 oracle and B-02 evidence matched `' 0 B/op +0 allocs/op'` with literal spaces; `go test -benchmem` separates columns with TAB [MEASURED `od -c` on `evidencia/v2/u00/mpsc-bench.txt`], so a correct build fails and a forged line was the only way to pass | U-00 oracle and Q12 B-02 use `grep -qE 'BenchmarkMPSCPush-[0-9]+[[:space:]].*[[:space:]]0 B/op[[:space:]]+0 allocs/op'`: anchored to the benchmark name with its `-GOMAXPROCS` suffix, whitespace-tolerant |
| A-19 | §6 license firewall admitted direct modules only; approved `github.com/chromedp/cdproto` pulls indirect requirements, so pinning the approved set in U-00 made `go.mod` `DISCONFORME` | indirect requirements of an approved module are admitted when their license is whitelisted and they are listed in pack:enrich §6: `github.com/chromedp/sysutil` v1.1.0 (MIT), `github.com/go-json-experiment/json` v0.0.0-20260820222146-c27c302e5fc3 (BSD-3); U-00 context (`pack:enrich` §6) carries the admission |

### A3 · AMENDMENT LEDGER v3.2 → v3.3 (BLQ-NG-04 · operator authorization `OQ-7` · 2026-09-17)

| id | defect found in v3.2 during wave 0 (U-00 attempt 2, `opus-28`, `bloqueos-8`) | correction |
|---|---|---|
| A-20 | U-00 oracle `… \| tee evidencia/v2/u00/mpsc-bench.txt \| grep -qE <pat>` runs under `bash -o pipefail`; `grep -q` exits at the first match, `tee` takes SIGPIPE and the pipeline returns 141 on a correct build [MEASURED `verificador-7`; `bash -o pipefail -c 'yes x \| head -c 100000 \| tee /dev/null \| grep -qE x'` → 141] | U-00 oracle uses `grep -E <pat> >/dev/null`: grep drains its input, so `tee` completes and the full bench file is written. Q12 B-02 keeps `grep -qE` (reads the file, no pipe). Audit of the other `\| grep -q` sites: line 513 runs inside `docker exec … sh -c` (no pipefail); lines 653 and 938 read single-line `stat`/`file` output — no change |

Instrument note (recorded here per `bloqueos-6`): in v3.2 `scripts/ng/sellar-fase0.py` gained `--plan-version`/`--turno` and the v3.1 archive entry, and `scripts/ng/verificar-plan.py` changed only its header comment. In v3.3 `sellar-fase0.py` reads the plan version from this file's first line and lists the v3.2 archive. All strategist instruments run with `python3 -B` (BLQ-NG-03).

### A4 · AMENDMENT LEDGER v3.3 → v3.4 (throughput · operator approval of V-1..V-6 in chat, 2026-09-17 · analysis `opus-32`)

| id | defect in v3.3 | correction |
|---|---|---|
| A-21 (V-1) | one construction window per unit attempt; ~7 Plaza acts and a manual launch per unit | from wave 1 on, **one construction window per wave**: the MO emits one `ORDEN_OLA` with one envelope for every dispatchable unit of the wave; the window runs one Gemini subagent team per unit in parallel (disjoint `writes`, G5) and appends one `PARTE_UNIDAD` per unit. Envelope ceiling 24,000 tok, ≤ 12,000 per unit section. PROTOCOLO §8 |
| A-22 (V-2) | an independent verification window per unit attempt doubled wall-clock, and a CW/VW discrepancy was a terminal-looking `DISCONFORME` (U-00 attempt 2) | the MO adjudicates each unit from construction evidence plus its read-only audit; **one verification window per wave** re-runs every unit oracle and contrast before `BARRERA_OLA`. A CW/VW discrepancy triggers one re-run in the verification window; only a repeated discrepancy reopens the unit. The barrier is green only when every unit agrees |
| A-23 (V-3) | oracles reached construction without ever being executed (A-18, A-20) | before the MO emits orders for wave N, the strategist runs `python3 -B scripts/ng/prevuelo-oraculos.py --ola N --stubs contexto/prevuelo/ola-N.stubs.json` (lint L1/L2/L3/L8/R1/W1 + positive/negative stub runs with large output) and appends `PREVUELO_OLA` (`evidence`, `opus`); rc 0 is a precondition of every order of that wave |
| A-24 (V-4) | every instrument defect cost a blocker, an operator question, a full FASE 0 re-seal and a new attempt | an **instrument-only** defect (shell semantics, whitespace, quoting, paths, evidence plumbing — never the checked property, a threshold, or the mutant) is fixed by the MO with operator approval in chat, recorded as `ENMIENDA_INSTRUMENTO` (`claim`, `opus`, old and new literal), carried in the envelope, folded into this ledger by the strategist and re-sealed once at the next wave barrier. An attempt that failed only on an instrument defect does not consume the repair budget |
| A-25 (V-5) | strict wave barriers left dependency-ready units idle (U-06 waits for U-00) | **DAG-ready dispatch**: a unit may be ordered as soon as every dependency has a journal `CONFORME` line, its wave has a green `PREVUELO_OLA`, and its resources are disjoint from every open attempt; its invariants are re-checked at the barrier of its own wave. Kahn levels stay the audit structure, not the dispatch gate |
| A-26 (V-6) | U-00 held on OQ-7 | U-00 attempt 3 (last) runs now under A-22 (verification at the wave-0 barrier); wave-1 units are dispatched under A-25: U-06 immediately, U-03/U-04/U-05 when U-00 is `CONFORME` |
| A-27 | U-03 oracle `go list -deps … \| grep -cx os/exec \| xargs test 0 -eq` under pipefail: `grep -c` exits 1 when the count is 0, so the oracle fails exactly when the code is correct [MEASURED `PREVUELO-OLA-1-v3.3.json`: positive stub rc 1] | `go list -deps ./cmd/srf-docker > evidencia/v2/u03/deps.txt && ! grep -qx os/exec evidencia/v2/u03/deps.txt` (first instrument-only fix under A-23/A-24) |

Unchanged by A-21..A-27: every oracle and contrast literal except A-27, the verdict rule (`rc = 0 ∧ contraste_rc ≠ 0`), the invariant set, zero residues, evidence sidecars, one journal line per unit, the repair ceiling of three attempts for defects in the unit's own code.

### A5 · AMENDMENT LEDGER v3.4 → v3.5 (autonomous worker factory · operator mandate in chat 2026-09-17)

| id | why | correction |
|---|---|---|
| A-28 | the human paste step between the metaorchestrator and each factory window is the throughput bottleneck measured in `opus-32` | **autonomous factory**: the MO dispatches every worker itself through `scripts/ng/obrero.sh`, the only admitted launcher (caged `agy-obrero` row for Gemini 3.8 Flash High; `scr-obrero-deepseek` / `scr-obrero-enjambre` for DeepSeek V4.1 Flash). No human window is required for construction or audit. `PROTOCOLO §9` is normative |
| A-29 | one model must never be the only judge of its own work (U-00 attempt 1: the builder forged the benchmark line) | **paired task with alternation**: every task runs one builder worker and one auditor worker — different processes, different model families. Roles alternate task by task: odd tasks Gemini builds and DeepSeek audits, even tasks DeepSeek builds and Gemini audits. When a task needs a toolchain a DeepSeek worker cannot drive (Go build, Docker, QEMU), the builder stays Gemini and the receipt records `alternancia: "forzada_gemini"` with the reason |
| A-30 | the MO's context is the scarcest resource, and diluting it is what let a forged line through | **context hygiene**: the MO never greps or reads bulk material itself. File location, corpus search, log reading, evidence summarising and schema classification are delegated — DeepSeek for bounded reads and classification, Gemini for repository-wide searches, Claude Opus/Sonnet subagents for adversarial audits of evidence and for any judgement about forged or evasive work. The MO reads receipts, verdict JSON and the literals it must write. The MO is now the journal writer (Q8) |
| A-31 | unbounded fan-out would exhaust credits and memory | **ceilings**: at most 6 concurrent DeepSeek workers per batch, clamped by the instrument; Gemini workers are uncapped in number by operator mandate, each in its own cage of the `agy-obrero` row, and the MO checks `campana.sh residuos` and memory slack before any batch above four. Measured per worker on a trivial task [MEASURED 2026-09-17]: DeepSeek 4 s and 0.48 credits; Gemini 39 s and 106,113 tokens |
| A-32 | autonomy without losing the brake | **decision policy**: a CRITICAL decision stops the campaign and notifies the operator (`DECISION_CRITICA`; no further dispatch until the operator answers). A NON-CRITICAL decision is documented (`DECISION_REGISTRADA`, with options and reasons) and its recommended option is taken immediately. Critical = containment or quarantine red, rc 6 / 7 / 126, residues, evidence that looks forged or evasive, third failed attempt of a unit, any semantic plan amendment, a new module or license, paid or network-downloading actions, deleting or overwriting evidence, `git init`, changing the seal or an invariant, and everything under `politica_de_aprobacion` |
| A-33 | OpenSwitchboard reaches the same gates with far less ceremony | **relaxed verification, same gates**: per task the builder runs oracle and contrast, the auditor re-runs them and checks the evidence, and the MO adjudicates from receipts. The wave verification batch (A-22) stays but runs as a worker batch, not a human window. Unchanged: `rc = 0 ∧ contraste_rc ≠ 0`, `ORACULO_MUERTO`, invariants, residues, sidecars, journal contiguity, three attempts for defects in the unit's own code |
| A-34 | the operator wants to ask "where are we" at any moment | **progress channel**: `antigravity2-constructor` becomes a read-only progress reporter — it reads plan, room, journal and worker receipts, answers the operator, and writes only `INFORME_PROGRESO` lines in `antigravity.jsonl`. The MO keeps `ESTADO-CAMPANA-OPUS.md` current after every task |

Language (operator mandate, 2026-09-17): every agent and every worker reasons, writes and answers in **English only**, including replies to the operator; the operator may write in any language.

---

## Q0 · IDENTITY, SCOPE AND WHAT MEASURES SUCCESS <!-- Q:IDENTIDAD -->

| box | value |
|---|---|
| `plan_id` | `opensuperficies-nextgen` |
| `version` | `3.1` |
| `unidades_totales` | `25` (U-00 … U-24) |
| `olas_totales` | `9` (wave 0 … wave 8, exact Kahn levels) |
| `k_max_por_ola` | `4` |
| `gates_totales` | `37` (B-01 … B-37) |
| `plantilla_sha256` | `ce6c91b63917f0d03f1f9b282938ff153532e21ddf08fff65dc58aec2391be4e` [MEASURED] |
| `arquitectura_sha256` | `072e0afc76fc464d9cb0c16e5068e27f300a77cd8da63c52dedac0846e6cb47f` [MEASURED] |
| `dossier_v1_sha256` | `1828137a77c9685829e5c76a072608fc38fc9ceb5243c459f8c6557918cd836c` [MEASURED] |
| `briefing_sha256` | `ebe5d56c8ab88c39609b7d6a41f8fcef12c89cb42fdb9417e1c38de854da1f44` [MEASURED] |
| `investigacion_microvm_sha256` | `db4efe99984235b27cfb672fe45096247f64649daab8bad0f688fbcd0a116579` [MEASURED] |
| `adaptador` | `adaptador/ADAPTADOR-ENTORNO-CAMPANA.json` v2.1.0 — hash bound in `SELLO-FASE-0-NEXTGEN.json` |
| `sello_fase_0` | `SELLO-FASE-0-NEXTGEN.json` (repository root) |
| `arranca` | when `SELLO-FASE-0-NEXTGEN.json` verifies and `scripts/ng/campana.sh parada` returns rc 0 |
| `autoridad_de_inicio` | `operador-humano`. The Plaza does not approve |
| `turno_inicial` | `62` (v1 closed at turn 61 [MEASURED]) |

### OUT OF SCOPE, declared before starting

- Rewriting OpenNewton. Its patterns are imported as algorithms, never as a fork.
- Any stealth, fingerprint, user-agent or automation-flag forgery, and any CAPTCHA/Turnstile solving. A challenge emits `RC_HUMANO = 7` and halts.
- Kernel, udev, sudo or root actions. `vhost_vsock` stays unused.
- MicroVM network egress (no `guestfwd`, `restrict=on` only); a host CONNECT policy proxy is TARGET for the next campaign.
- A pre-booted MicroVM warm pool; capsules cold-boot and are single-use in this campaign.
- WebGPU, WebRTC video transport, cgo anywhere except the cockpit GUI link step.
- Non-Chromium browsers in OCI capsules.
- Git history and commits: the repository stays uninitialized until the operator authorizes `git init` at the seal.

### WHAT MEASURES SUCCESS

1. `CGO_ENABLED=0 go build ./...` rc 0; `srfd` and every `srf-*` command are static linux/arm64 ELF.
2. The 10 `ABIERTO` and 2 `PARCIAL` v1 blockers are closed by named units with discriminating contrasts.
3. Browser, Desktop and Terminal capsules reach `CERRADA`; the MicroVM capsule boots unprivileged, serves guest Xpra on `127.0.0.1`, and passes gates V-A…V-I.
4. 37 gates `B-01 … B-37` in PASS, each with primary evidence under `evidencia/v2/` and a `.sha256` sidecar.
5. `scripts/ng/campana.sh residuos` rc 0 at every wave barrier and at the seal.
6. The cockpit renders in a 1280×1064 window (1271×1064 DOM) with a 1264×1024 surface canvas, one WebGL2 context, CLS 0, and zero surface unmounts.

---

## Q1 · CONTEXT PACKAGES <!-- Q:PAQUETES -->

| pack ref | path | tier | state |
|---|---|---|---|
| `pack:surface` | `PAQUETE_CONTEXTO_DESTILADO_OPENSUPERFICIES_NEXT_GEN.md` | XL | sealed `ebe5d56c…` [MEASURED] |
| `pack:enrich` | `contexto/PAQUETE-ENRIQUECIMIENTO-CATALOGOS-OPENSUPERFICIES-V2.md` | M | sealed in `SELLO-FASE-0-NEXTGEN.json`; v1 file retained unchanged |
| `pack:microvm` | `INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md` | M (12,140 tok [MEASURED]) | sealed `db4efe99…` |
| `pack:kernel` | `.destilado/SUB_04_PERPLEXITY_TERMINALDECK_AND_SUPERVISION.md` + `.destilado/SUB_08_MICROVM_QEMU_KVM_SURFACE_SUBSYSTEM.md` | M | on disk |
| `pack:frontend` | `.destilado/SUB_05_FRONTEND_ONE_SIXTH_4K_CURVED_UI_ARCHITECTURE.md` + `.destilado/SUB_06_PERPLEXITY_FRONTEND_AND_VISTAS2D_3D.md` + `ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md` v1.1 | M | on disk |
| `pack:a2a` | `.destilado/SUB_09_OPENFRESNEL_VIDEO_AND_EVENT_RECORDING_INTEGRATION.md` + `.destilado/SUB_10_OPENSWITCHBOARD_A2A_COMMUNICATION_AND_PBX_INTEGRATION.md` | M | on disk |
| `pack:motor` | `motor/cdp_runner.py` + `contrato/contrato-superficie.schema.json` | S (6,773 tok [MEASURED]) | frozen by `contexto/LINEA-BASE-V1.sha256` |

Catalog: domain `opensuperficies` registered, 25 books, 0 nodes, 10 rows [MEASURED]. It resolves books and rows, not node ids.

### FASE 0 artifacts (pre-plan, outside unit SSA)

| artifact | role |
|---|---|
| `go.mod` | module `opensuperficies.local/srf`, `go 1.26`; U-00 is its only unit writer |
| `contexto/LINEA-BASE-V1.sha256` | frozen v1 set: 21 files + `scripts/srf → docker-xpra-surface.sh` |
| `scripts/ng/campana.sh` | published instrument: `parada`, `linea-base`, `checkpoint`, `residuos`, `apendar`, `turno`, `sidecar`, `estado`, `auditar`, `verificar-sello` |
| `scripts/ng/verificar-plan.py` | structural checker: G0, G1, G4, G5, G6, exact Kahn levels, hidden-dependency closure |
| `PROTOCOLO-PLAZA-VIVO-NEXTGEN.md` | live loop, payload schemas, envelope skeletons, wave-0 schedule |
| room `prompts/PROMPT_SISTEMA_METAORQUESTADOR_OPUS5.xml`, `prompts/PROMPT_SISTEMA_FABRICA_ANTIGRAVITY2.xml` | system prompts of MO and FO |
| `AUDITORIA-PREPARACION-NEXTGEN.md` | FASE 0 cold-audit record |
| `SELLO-FASE-0-NEXTGEN.json` | hashes of every artifact above, of the plan, spec, handover, adapter, packs and prompts |

---

## Q2 · TRACEABLE OBJECTIVES <!-- Q:OBJETIVOS -->

| id | type | statement | origin | expected result |
|---|---|---|---|---|
| `OBJ-1` | requisito | One pure-Go Engine API client replaces the 14 Docker CLI subprocesses of v1 | `SUB_02 D-SRF-01` | capsule lifecycle with 0 docker CLI spawns, proven structurally |
| `OBJ-2` | defecto | 14 enumerated quarantine doors, gate H parameterized by class | `BLQ-U00-02`, `R-13` | 14 doors, browser `NO_AT_BRIDGE=1`, desktop `=0` |
| `OBJ-3` | defecto | Anti-evasion census without self-matches in guides, schemas, adapters | `BLQ-U00-03/04`, `BLQ-U05-02` | census 0 over executable trees; pattern stored obfuscated |
| `OBJ-4` | defecto | Neutralize volatile X11 atoms in the `:1` window-tree diff | `BLQ-INV-01` | normalized diff 0 lines |
| `OBJ-5` | requisito | Loopback-only Chromium behind an authenticated Go CDP relay | `BLQ-U04-01/02`, `R-14`, FM-01/02 | no `0.0.0.0:9222`; unauthenticated request rejected |
| `OBJ-6` | defecto | Chip resolution by `aria-label`/`title` before `innerText` | `HAL-U13-37` | truncated chip passes; `paste.txt` mutant still rc 1 |
| `OBJ-7` | defecto | Harvest free of `cite` debris and duplicated sources | `HAL-U13-38/39` | ≥ 800 chars, unique sources |
| `OBJ-8` | requisito | Admission governor that never overflows memory | `R-04`, §6.3 | admission computed from live `/proc/meminfo` |
| `OBJ-9` | requisito | ARIES-adapted two-class WAL with `DesenlaceDeRC` | §8 | `D(k) ≤ 1 + R(k)`; `EN_DUDA` never re-dispatched |
| `OBJ-10` | requisito | Read-only ⇄ operator switch by recycling only the Xpra layer | `R-19` | Chromium PID unchanged; < 800 ms |
| `OBJ-11` | requisito | Unprivileged MicroVM capsule on QEMU/KVM with user-mode net and virtio-serial | `INVESTIGACION` §2, operator mandate | guest Xpra on `127.0.0.1`, gates V-A…V-I green |
| `OBJ-12` | entregable | Cockpit in a **1280 px column (1271 px innerWidth)**: 1280×1064 window, 1264×1024 canvas (1/6); 1280×2128 window, 1264×2080 canvas (1/3) | operator mandate, `xrandr` [MEASURED] | geometry gate B-31 |
| `OBJ-13` | requisito | Never unmount a live surface | `INV-PANTALLA-01` | 0 unmounts across fold, screen swap and scroll |
| `OBJ-14` | entregable | Synchronized OpenFresnel recording per capsule | `SUB_09` | 4 artifacts on disk at `t0` |
| `OBJ-15` | entregable | PBX primitives in the cockpit through OpenSwitchboard | `SUB_10` | register, phonebook, dial, conference, snoop, whisper, hold, barge |
| `OBJ-16` | requisito | Zero orphans through the teardown ladder | `SUB_04 §3.4` | `populated 0`; residue census 0 |
| `OBJ-17` | entregable | Catalog-resolvable guides and the canonical exit-code table | `SUB_15` | domain resolves; table rows 0…9 plus 126 |
| `OBJ-18` | entregable | 37 certified gates and a cold-verifiable seal | Plantilla v3 Q12 | Merkle root `n1:` re-derives |
| `OBJ-19` | entregable | Immutable, sha-pinned aarch64 guest image built without root | operator mandate | kernel with required built-ins, raw rootfs 0444, static PID 1 |

---

## Q3 · DECISIONS <!-- Q:DECISIONES -->

| id | state | decision | consequence | supersedes |
|---|---|---|---|---|
| `DEC-1` | aceptada | Pure-Go Engine API over the UDS; all process creation goes through one allowlisted launcher `src/kernelbook/lanzador` | complete mediation of spawning; `docker` is not on the allowlist | — |
| `DEC-2` | aceptada | Read-only toggling recycles only the Xpra layer via the frozen v1 `xpra-layer.sh readonly yes\|no`, driven through Engine API exec | ~800 ms switch [MEASURED v1]; no new container script | `R-19` |
| `DEC-3` | aceptada | Chromium binds `127.0.0.1`; an in-container static Go relay (`srf-relay`) with bearer auth and discovery-URL rewriting is the sole CDP path | FM-01 and FM-02 closed at one boundary | `R-14` |
| `DEC-4` | aceptada | Exactly one WebGL2 context per cockpit | no WebKit context eviction | — |
| `DEC-5` | aceptada | xterm.js DOM renderer, 2,000-line scrollback, red line 56 | no compositor hangs | — |
| `DEC-6` | aceptada | Per-class memory estimator; admission reads `/proc/meminfo` live | 24 browser capsules fit only when memory is really there | `R-04` |
| `DEC-7` | **superseded** | (v3.0) MicroVM "complete but denied" | — | by `DEC-14` |
| `DEC-8` | aceptada | Anti-evasion census scoped to executable trees; its pattern is stored obfuscated | 0 self-matches | — |
| `DEC-9` | aceptada | `:1` normalizer strips volatile atoms before diffing | strict `INV-1` | — |
| `DEC-10` | aceptada | MPSC latency re-measured in U-00; corpus values (34.18 / 51.37 / 67.10 ns/op) demoted to `[CITED conflicting]` | one witness | `R-06` |
| `DEC-11` | aceptada | Doors L, M, N defined as published-port census, capability-set audit, seccomp assertion | 14 enumerable doors | — |
| `DEC-12` | aceptada | Plaza room `sala-opensuperficies-nextgen`, alias symlink `sala-opensuperficies-v2` [MEASURED] | one room | — |
| `DEC-13` | aceptada | Canonical geometry: X screen 3840×2160 [MEASURED], 3×2 tiling; surface canvas is the largest multiple of 16 that fits the DOM viewport 1:1 → 1264×1024 (1/6), 1264×2080 (1/3). The operator figure 1280×1024/1280×2088 is corrected because 1280 > 1271 and 2088 is not a multiple of 16 | pixel-exact embedding, codec-aligned | `OBJ-12 v3.0` |
| `DEC-14` | aceptada | MicroVM = unprivileged QEMU 8.2.2 `virt-8.2` + KVM, `-cpu host,pmu=off`, vCPUs pinned 1:1 to X925 CPUs 5-9/15-19, virtio-serial control over a 0700 UDS, `-netdev user,restrict=on` with a single `127.0.0.1` hostfwd for guest Xpra, `-fw_cfg` capability file, QEMU `-sandbox on,…` inside the cage, sibling cgroup `ia.slice/srf-ng-<slot>`, direct kernel boot, immutable raw base + disposable qcow2 overlay; never degraded to Docker | "UNPRIVILEGED QEMU BLUEPRINT CERTIFIED" — every host-side flag executed on this host (paused start, pinning, QMP quit rc 0) [MEASURED]; guest boot pending U-24 | `DEC-7` |
| `DEC-15` | aceptada | MicroVM egress is off in this campaign | hostile code has no network | — |
| `DEC-16` | aceptada | Headless Go builds with `CGO_ENABLED=0 go build ./...`; the Wails cockpit (`cockpit/main.go`, `//go:build cockpit`) links with `CGO_ENABLED=1 wails build -m -tags "cockpit webkit2_41"`; Wails CLI v2.12.0, webkit2gtk-4.1 2.52.3, gcc 13.3.0 [MEASURED] | srfd stays static; GUI is the single cgo artifact and talks to srfd only over the UDS | zero-CGO blanket rule |
| `DEC-17` | aceptada | PBX bridge uses `sbd` v1.0.0 CLI verbs (`register`, `phonebook`, `dial`, `send`, `read`) through the launcher allowlist; `hold`, `snoop`, `whisper`, `barge` are implemented srfd-side; UDS framing stays TARGET until `sbd` ships it | integration with what exists | SUB_10 UDS assumption |
| `DEC-18` | aceptada | Frontend gates run in Playwright Chromium headless 1.58.0 as a measurement proxy (OpenNewton harness precedent [CITED]); WebKitGTK behaviour is confirmed by an operator smoke check recorded as a journal line | honest scope of automated UI evidence | — |
| `DEC-19` | aceptada | `go.mod`/`go.sum` are written only by U-00, which pins the whole approved set: `golang.org/x/sys`, `github.com/coder/websocket` (ISC [MEASURED]), `github.com/chromedp/cdproto` (MIT), `github.com/jezek/xgb` (BSD-style) | no dependency write races | — |

---

## Q4 · INVARIANT THEOREMS <!-- Q:INVARIANTES -->

Every oracle below is executed from the repository root as `bash -o pipefail -c '<literal>'`.

| id | statement | oracle (literal) | tolerance | preserved from |
|---|---|---|---|---|
| `INV-1` | `:1` window tree unchanged, modulo volatile atoms | `scripts/ng/display1-normalizar.sh diff \| wc -l` | 0 | U-02 |
| `INV-2` | host active window never stolen | `scripts/ng/display1-normalizar.sh foco` | exit 0 | U-02 |
| `INV-3` | zero residues | `scripts/ng/campana.sh residuos` | exit 0 | ALL |
| `INV-4` | frozen v1 set byte-identical | `scripts/ng/campana.sh linea-base` | exit 0 | ALL |
| `INV-5` | 14 doors green for each live OCI capsule | `bin/srf-cuarentena --contenedor <c> --clase <k> --json \| jq -e .verde` | true | U-02 |
| `INV-6` | zero anti-evasion tooling in executable trees | `grep -rIilE 'st[e]alth\|webdrive[r]\|fingerprin[t]\|undetecte[d]' $(ls -d src cmd cockpit scripts docker motor 2>/dev/null) \| grep -v node_modules \| wc -l` | 0 | ALL |
| `INV-7` | all process creation is mediated by the launcher | `grep -rnE 'exec\.Command\|os\.StartProcess\|syscall\.(ForkExec\|Exec)\(' --include=*.go src cmd 2>/dev/null \| grep -v '^src/kernelbook/lanzador/' \| grep -v '_test\.go:' \| wc -l` | 0 | U-00 |
| `INV-8` | intention flushed before any irreversible dispatch | `bin/srf-wal-verify --libro <wal> --orden --json \| jq -e '.violaciones==0'` | 0 | U-04 |
| `INV-9` | `D(k) ≤ 1 + R(k)` | `bin/srf-wal-verify --libro <wal> --claves --json \| jq -e '.violaciones==0'` | 0 | U-04 |
| `INV-10` | admission never overflows | `bin/srf-gobernador simular --n 24 --clase browser --paginas 6 --mem-disponible-mib 80400 --json \| jq -e '.desbordamiento==false'` | false | U-05 |
| `INV-11` | one WebGL2 context | `node scripts/ng/medir-cls.mjs --modo 1/6 --json \| jq -e '.contextos_webgl<=1'` | ≤ 1 | U-18 |
| `INV-12` | live surfaces never unmounted | `node scripts/ng/medir-scroll.mjs --tarjetas 24 --modo 1/6 --json \| jq -e '.desmontajes==0'` | 0 | U-19 |
| `INV-13` | zero orphans after the teardown ladder | `bin/srf-cgtest --json \| jq -e '.populated_final==0'` | 0 | U-00 |
| `INV-14` | every evidence file verifies cold | `find evidencia/v2 -name '*.sha256' -execdir sha256sum -c --quiet {} +` | exit 0 | U-00 |
| `INV-15` | recording artifacts exist at `t0` | `jq -e '.artefactos_en_t0==4' evidencia/v2/u16/sesion.json` | 4 | U-16 |
| `INV-16` | MicroVM confinement: vCPUs ⊆ X925, QEMU seccomp filters = cage baseline + 1, NIC is restricted user-net only | `bin/srf-vm-cuarentena --slot <s> --json \| jq -e .verde` | true | U-14 |
| `INV-17` | Plaza and journal structurally sound | `scripts/ng/campana.sh auditar` | exit 0 | ALL |
| `INV-18` | effective stop signal read before every mutation | `scripts/ng/campana.sh parada` | exit 0 before a unit starts | ALL |

⛔ DECLARED GAPS: `INV-1` is calibrated for the first time in U-02. `INV-7` is a source-level proof; a spawn hidden behind cgo is excluded by DEC-16 (no cgo in `./...`). Runtime `execve` tracing is impossible inside the cage (`ptrace` denied [MEASURED]).

---

## Q5 · ARITHMETIC CEILINGS <!-- Q:RECURSOS -->

| figure | value | derivation |
|---|---|---|
| `capacidad_del_orquestador` | `1000000` | Opus 5 window [CITED adapter] |
| `umbral_de_relevo` | `700000` | 70 % |
| `tope_duro` | `850000` | 85 % |
| `presupuesto_de_cierre` | `150000` | tope − umbral |
| `ocupacion_al_arrancar` | `185000` | [TARGET] re-measured by the metaorchestrator at session open |
| `trabajo_productivo` | `515000` | umbral − ocupación |
| `cuota_por_ola` | `57222` | 515,000 / 9 |
| **`techo_del_plan`** | **`33950`** | `5200 + 1150 × 25` |
| `tokens_del_plan_medidos` | recorded in `SELLO-FASE-0-NEXTGEN.json` | `newton-verbo tok` |
| **`techo_prompt_unidad`** | **`12000`** | Gate G3 |
| **`k_max_por_ola`** | **`4`** | Gate G4; an upper bound — the operator may serialize a wave |
| `timeout_unidad_s` | `1800` | per unit attempt |
| `reintentos_max_unidad` | `2` | then `DISCONFORME` terminal and a `bloqueos.jsonl` line |
| `memoria_jaula_bytes` | `103079215104` | cage `memory.max` [MEASURED] |
| `pids_jaula` | `16384` | cage `pids.max` [MEASURED] |
| `memoria_por_capsula` | per class | adapter `capacidad.memoria_por_clase_mib` |

### Host capacity arithmetic (re-measured 2026-09-16)

```
RAM total                       124,609 MiB                           [MEASURED]
RAM available (same day)         76,484 … 80,400 MiB                  [MEASURED, drifting]
Reserve M_sob                    24,576 MiB                           [TARGET]
Browser m̂(P=6)                    2,112 MiB = 64·⌈(733+183·6+256)/64⌉  [TARGET]
24 browsers + reserve            75,264 MiB   → admissible only while available ≥ 75,264 MiB
MicroVM m̂                         4,352 MiB = 4,096 guest + 256 VMM   [TARGET]
Active MicroVMs                  ≤ 2  (4 X925 vCPUs each + shared main loop + 1 X925 for WebKit)
```

### CPU allocation [MEASURED map]

| class | CPUs | use |
|---|---|---|
| Cortex-X925 (`0xd85`) | 5-9, 15-19 | KVM vCPUs (1:1 pinned), QEMU main loop, WebKit compositor |
| Cortex-A725 (`0xd87`) | 0-4, 10-14 | `srfd`, Newton, builds (U-24 kernel compile), cleanup |

### Port plan (`SrfPlanPuertos`)

```
Port_Xpra(s) = 10020 + s ,  Port_CDP(s) = 9220 + s ,  s ∈ [0, 80)
Slot assignment for campaign tests: U-08/U-09 s=0 · U-11 s=1 · U-13 s=2 · U-14 s=3 ·
U-15 s=5 · U-20 s=6 · U-02 probes s=79
```

---

## Q6 · DETERMINISTIC EXECUTION GRAPH <!-- Q:GRAFO -->

Waves are exact Kahn levels: `L(u)=0` if `deps(u)=∅`, else `1+max L(deps)`. G4 width ≤ 4. G5 resources disjoint within a wave. G1 SSA over `writes`.

```jsonl
{"ola":0,"k":4,"unidades":["U-00","U-01","U-02","U-24"]}
{"ola":1,"k":4,"unidades":["U-03","U-04","U-05","U-06"]}
{"ola":2,"k":4,"unidades":["U-07","U-08","U-10","U-12"]}
{"ola":3,"k":4,"unidades":["U-09","U-11","U-13","U-14"]}
{"ola":4,"k":3,"unidades":["U-15","U-16","U-17"]}
{"ola":5,"k":1,"unidades":["U-18"]}
{"ola":6,"k":3,"unidades":["U-19","U-20","U-21"]}
{"ola":7,"k":1,"unidades":["U-22"]}
{"ola":8,"k":1,"unidades":["U-23"]}
```

Hard dependencies:

```jsonl
{"u":"U-00","deps":[],"porque":"foundation"}
{"u":"U-01","deps":[],"porque":"standard library only"}
{"u":"U-02","deps":[],"porque":"standard library only; probes use the frozen v1 image"}
{"u":"U-24","deps":[],"porque":"image pipeline runs in a builder container"}
{"u":"U-03","deps":["U-00"],"porque":"spawn mediation and L0 unix dialer"}
{"u":"U-04","deps":["U-00"],"porque":"WAL uses L0 flock and fsync"}
{"u":"U-05","deps":["U-00"],"porque":"governor reads sibling cgroups through L0"}
{"u":"U-06","deps":["U-02"],"porque":"census scope reuses the quarantine path allowlist"}
{"u":"U-07","deps":["U-04"],"porque":"lease epochs are local-class WAL records"}
{"u":"U-08","deps":["U-01","U-02","U-03"],"porque":"port plan, door auditor, Engine API"}
{"u":"U-10","deps":["U-00","U-05"],"porque":"sibling-cgroup birth, launcher, governor admission"}
{"u":"U-12","deps":["U-04"],"porque":"CAS writes are journalled"}
{"u":"U-09","deps":["U-01","U-03","U-08"],"porque":"needs a live browser capsule and Engine API exec"}
{"u":"U-11","deps":["U-07","U-08"],"porque":"attaches through the relay under a lease"}
{"u":"U-13","deps":["U-02","U-08"],"porque":"desktop image derives from the browser base; door H by class"}
{"u":"U-14","deps":["U-02","U-05","U-08","U-10","U-24"],"porque":"procfs parsers, governor, capsule dispatcher, teardown ladder, guest image"}
{"u":"U-15","deps":["U-05","U-07","U-08","U-09","U-10","U-13","U-14"],"porque":"SurfaceManager composes every class and the hot switch"}
{"u":"U-16","deps":["U-08","U-10","U-13","U-14"],"porque":"recording targets exist for every class"}
{"u":"U-17","deps":["U-09","U-10"],"porque":"barge-in diverts PTY and Xpra input to the operator"}
{"u":"U-18","deps":["U-15"],"porque":"cockpit binds the srfd UDS contract"}
{"u":"U-19","deps":["U-18"],"porque":"stack mounts in the shell"}
{"u":"U-20","deps":["U-18","U-09"],"porque":"cards drive the hot-switch verb"}
{"u":"U-21","deps":["U-18","U-10"],"porque":"drawer streams the PTY fabric"}
{"u":"U-22","deps":["U-15","U-19","U-20","U-21"],"porque":"guides document the shipped daemon and cockpit"}
{"u":"U-23","deps":["U-06","U-11","U-12","U-16","U-17","U-22"],"porque":"certification observes every leaf"}
```

Exclusive resources:

```jsonl
{"u":"U-00","rec":["fs:src/kernelbook","fs:src/deps","fs:cmd/srf-cgtest","fs:go.mod","fs:go.sum","fs:Makefile","cgroup:ia.slice/srf-cgtest"]}
{"u":"U-01","rec":["fs:src/displaybook/puertos","fs:cmd/srf-puertos","fs:runtime/slots"]}
{"u":"U-02","rec":["fs:src/quarantineoracle","fs:cmd/srf-cuarentena","fs:scripts/ng/display1","fs:scripts/ng/sondas","display:1","docker:ctr:srf-probe","puerto:10099","puerto:9299"]}
{"u":"U-24","rec":["fs:guest","fs:docker/ng/guest","fs:cmd/srf-guest-init","docker:img:srf-guest-builder","cpu:a725"]}
{"u":"U-03","rec":["fs:src/dockerapi","fs:cmd/srf-docker","fs:fixture/ng/docker"]}
{"u":"U-04","rec":["fs:src/orchestratorbook/wal","fs:cmd/srf-wal-verify","fs:fixture/ng/wal"]}
{"u":"U-05","rec":["fs:src/orchestratorbook/gobernador","fs:cmd/srf-gobernador"]}
{"u":"U-06","rec":["fs:scripts/ng/censo"]}
{"u":"U-07","rec":["fs:src/orchestratorbook/arrendador","fs:cmd/srf-arriendo"]}
{"u":"U-08","rec":["fs:src/displaybook/browser","fs:src/displaybook/relay","fs:cmd/srf-capsula","fs:cmd/srf-relay","fs:docker/ng/browser","docker:img:opensuperficies-browser-arm64:2.0.0","docker:ctr:srf-ng-0","puerto:10020","puerto:9220"]}
{"u":"U-10","rec":["fs:src/kernelbook/pty","fs:src/kernelbook/escalera","fs:cmd/srf-terminal","cgroup:ia.slice/srf-term"]}
{"u":"U-12","rec":["fs:src/databook/cas","fs:cmd/srf-cosecha","fs:fixture/ng/cosecha","fs:_cas/cosechas"]}
{"u":"U-09","rec":["fs:src/displaybook/xpra","fs:cmd/srf-xpra","docker:ctr:srf-ng-0","puerto:10020","puerto:9220"]}
{"u":"U-11","rec":["fs:src/displaybook/cdp","fs:cmd/srf-motor","fs:fixture/ng/motor","docker:ctr:srf-ng-1","puerto:10021","puerto:9221"]}
{"u":"U-13","rec":["fs:src/displaybook/desktop","fs:cmd/srf-capsula-desktop","fs:docker/ng/desktop","docker:img:opensuperficies-desktop-arm64:1.0.0","docker:ctr:srf-ng-2","puerto:10022"]}
{"u":"U-14","rec":["fs:src/displaybook/microvm","fs:cmd/srf-capsula-microvm","fs:cmd/srf-vm-cuarentena","fs:fixture/ng/microvm","cgroup:ia.slice/srf-ng-3","cpu:x925:5-8","puerto:10023"]}
{"u":"U-15","rec":["fs:src/surfacebook/manager","fs:cmd/srfd","fs:cmd/srf","fs:cmd/srf-mediacion","uds:srfd.sock","docker:ctr:srf-ng-5","puerto:10025","puerto:9225"]}
{"u":"U-16","rec":["fs:src/surfacebook/grabador","fs:cmd/srf-grabar","fs:cmd/srf-ventana-prueba","fs:fixture/ng/grabador","display:150","fs:videos/srf-ng"]}
{"u":"U-17","rec":["fs:src/surfacebook/pbx","fs:cmd/srf-pbx","fs:fixture/ng/pbx","sbd:salas:srf-ng"]}
{"u":"U-18","rec":["fs:cockpit/app","fs:scripts/ng/medir-cls"]}
{"u":"U-19","rec":["fs:cockpit/frontend/src/lib/stack","fs:scripts/ng/medir-scroll"]}
{"u":"U-20","rec":["fs:cockpit/frontend/src/lib/cards","fs:scripts/ng/medir-contraste","fs:fixture/ng/tokens","docker:ctr:srf-ng-6","puerto:10026"]}
{"u":"U-21","rec":["fs:cockpit/frontend/src/lib/terminal","fs:scripts/ng/medir-terminal","pty:cajon"]}
{"u":"U-22","rec":["fs:guias/ng","catalog:registry:read"]}
{"u":"U-23","rec":["fs:evidencia/v2/u23","fs:_cas/sello","fs:scripts/ng/medir-cockpit","fs:scripts/ng/certificar"]}
```

Allocation by capability:

```jsonl
{"capacidad":"go-systems","unidades":["U-00","U-01","U-03","U-04","U-05","U-07","U-10","U-14","U-15"]}
{"capacidad":"oci-quarantine","unidades":["U-02","U-06","U-08","U-09","U-13"]}
{"capacidad":"guest-image","unidades":["U-24"]}
{"capacidad":"cdp-dom","unidades":["U-11","U-12"]}
{"capacidad":"svelte5-wails","unidades":["U-18","U-19","U-20","U-21"]}
{"capacidad":"integracion-a2a","unidades":["U-16","U-17"]}
{"capacidad":"auditoria-sellado","unidades":["U-22","U-23"]}
```

---

## Q7 · THE UNITS <!-- Q:UNIDADES -->

Thirteen mandatory fields per unit: `id, title, executor, lang, reads, writes, resources, context, oracle, contrast, mutator, trace, why`.

Conventions binding every unit:

- `oracle` and `contrast` run from the repository root as `bash -o pipefail -c '<literal>'`; stdout goes through `tee` into `evidencia/v2/uNN/` and every file there gets a sidecar via `scripts/ng/campana.sh sidecar`.
- `CONFORME ⟺ oracle rc = 0 ∧ contrast rc ≠ 0`. Contrasts are written so that a **correct** build makes them exit non-zero.
- Code mutants are Go build tags (`-tags mutante_<name>`) compiled into a temporary directory or exercised by `go test -tags`, never runtime flags.
- `bin/` is build output; each oracle builds exactly the commands it needs with `CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/<name>…`.
- Before starting: `scripts/ng/campana.sh parada` rc 0. After finishing: `scripts/ng/campana.sh residuos` rc 0 and `scripts/ng/campana.sh checkpoint` recorded.
- Process creation only through `src/kernelbook/lanzador` (INV-7).
- `evidencia/v2/uNN/` directories are listed in `writes` as directories; every file inside is covered by that entry.
- `go build ./...` and `./cmd/...` never appear in a unit oracle of a wave with more than one unit: they would compile sibling units that are still being written. Whole-tree builds run only at wave barriers and in U-23 (B-01).

### U-00 · KernelBook L0

```yaml
id:        U-00
title:     KernelBook L0 - MPSC, flock, sibling cgroups, pidfd reaper, allowlisted launcher, pinned module set
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, .destilado/SUB_04_PERPLEXITY_TERMINALDECK_AND_SUPERVISION.md, contexto/PAQUETE-ENRIQUECIMIENTO-CATALOGOS-OPENSUPERFICIES-V2.md]
writes:    [go.mod, go.sum, Makefile, src/deps/deps.go, src/kernelbook/mpsc/mpsc.go, src/kernelbook/mpsc/pop_mutante_r21.go, src/kernelbook/mpsc/mpsc_test.go, src/kernelbook/cgroup/cgroup.go, src/kernelbook/cgroup/cgroup_test.go, src/kernelbook/reaper/reaper.go, src/kernelbook/reaper/reaper_test.go, src/kernelbook/flock/flock.go, src/kernelbook/lanzador/lanzador.go, src/kernelbook/lanzador/lanzador_test.go, cmd/srf-cgtest/main.go, evidencia/v2/u00/]
resources: [fs:src/kernelbook, fs:src/deps, fs:cmd/srf-cgtest, fs:go.mod, fs:go.sum, fs:Makefile, cgroup:ia.slice/srf-cgtest]
context:   [pack:kernel, pack:enrich]
oracle:    "CGO_ENABLED=0 go build ./src/kernelbook/... ./src/deps/... && CGO_ENABLED=0 go test -count=1 ./src/kernelbook/... && CGO_ENABLED=0 go test -run '^$' -bench BenchmarkMPSCPush -benchmem ./src/kernelbook/mpsc/ | tee evidencia/v2/u00/mpsc-bench.txt | grep -E 'BenchmarkMPSCPush-[0-9]+[[:space:]].*[[:space:]]0 B/op[[:space:]]+0 allocs/op' >/dev/null && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-cgtest && bin/srf-cgtest --json | tee evidencia/v2/u00/cgtest.json | jq -e '.nacido_en_hermano==true and .populated_final==0 and .cgroup_eliminado==true' && go list -m all | tee evidencia/v2/u00/modulos.txt | grep -cE '^(golang.org/x/sys|github.com/coder/websocket|github.com/chromedp/cdproto|github.com/jezek/xgb) ' | xargs test 4 -eq"
contrast:  "CGO_ENABLED=0 go test -count=1 -tags mutante_r21 -run TestMPSCDrenaUltimo ./src/kernelbook/mpsc/"
mutator:   "build tag mutante_r21 swaps Pop for the variant that does not re-enqueue the stub (R-21); the drain test must lose the last node"
trace:     [OBJ-16, INV-7, INV-13, INV-14, DEC-1, DEC-10, DEC-19]
why:       "Every book above L0 needs a wait-free bus, a process launcher that is the single point of spawn mediation, and a cgroup model that actually works in this cage: sub-cgroups of the command cage fail with EBUSY, so capsules are born in sibling cgroups under ia.slice [MEASURED]. Pinning the approved module set here removes every later go.mod race."
```

Module set (v3.2, A-19): the four approved direct modules plus the indirect requirements admitted by `pack:enrich` §6 — `github.com/chromedp/sysutil` v1.1.0 (MIT) and `github.com/go-json-experiment/json` v0.0.0-20260820222146-c27c302e5fc3 (BSD-3). They appear in `go.mod` only as `// indirect`; any other indirect module is `DISCONFORME`.

The launcher allowlist is exactly: `qemu-system-aarch64`, `bash` (PTY sessions), `python3 /home/OPERATOR/Documentos/OpenFresnel/companions/grabador/cli.py`, `/home/OPERATOR/Documentos/OpenSwitchboard/bin/sbd`, `ffmpeg`, `xwininfo`, `Xvfb` (tests only), and `bin/srf-capsula-*`. `docker` is absent by construction.

### U-01 · SrfPlanPuertos

```yaml
id:        U-01
title:     Deterministic slot and port allocator with exclusive slot reservation
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, .destilado/SUB_01_OPENSUPERFICIES_V1_AUDIT_AND_V2_SEALED.md]
writes:    [src/displaybook/puertos/puertos.go, src/displaybook/puertos/formula_mutante_v1.go, src/displaybook/puertos/puertos_test.go, cmd/srf-puertos/main.go, evidencia/v2/u01/]
resources: [fs:src/displaybook/puertos, fs:cmd/srf-puertos, fs:runtime/slots]
context:   [pack:surface]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/displaybook/puertos/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-puertos && bin/srf-puertos par --slot 0 --json | jq -e '.xpra==10020 and .cdp==9220' && bin/srf-puertos par --slot 79 --json | jq -e '.xpra==10099 and .cdp==9299' && bin/srf-puertos reservar-doble --slot 78 --json | tee evidencia/v2/u01/reserva.json | jq -e '.primero_rc==0 and .segundo_rc==69'"
contrast:  "CGO_ENABLED=0 go test -count=1 -tags mutante_formula_v1 -run TestPlanPuertosSlotCero ./src/displaybook/puertos/"
mutator:   "build tag mutante_formula_v1 restores cdp = p - 10000 + 9220, which maps slot 0 to 9240 (R-15)"
trace:     [OBJ-5, DEC-3]
why:       "v1 raced between probing and binding; a pure function of the slot plus an exclusive flock on the slot file makes two capsules unable to agree on the same pair, and rc 69 is the same collision code the v1 profile lock already uses."
```

### U-02 · Quarantine Oracle, 14 Doors, `:1` Normalizer

```yaml
id:        U-02
title:     Sub-5 ms procfs gates, 14 enumerated doors parameterized by class, X11 tree normalizer
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, docker/verify-quarantine.sh, .destilado/SUB_07_DOCKER_XPRA_ISOLATION_AND_OPERATOR_TAKEOVER.md]
writes:    [src/quarantineoracle/procstatus.go, src/quarantineoracle/mountinfo.go, src/quarantineoracle/puertas.go, src/quarantineoracle/puertas_test.go, cmd/srf-cuarentena/main.go, scripts/ng/display1-normalizar.sh, scripts/ng/sondas-cuarentena.sh, evidencia/v2/u02/]
resources: [fs:src/quarantineoracle, fs:cmd/srf-cuarentena, fs:scripts/ng/display1, fs:scripts/ng/sondas, display:1, docker:ctr:srf-probe, puerto:10099, puerto:9299]
context:   [pack:surface]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/quarantineoracle/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-cuarentena && scripts/ng/display1-normalizar.sh base && scripts/ng/sondas-cuarentena.sh arrancar && bin/srf-cuarentena --contenedor srf-probe --clase browser --json | tee evidencia/v2/u02/puertas.json | jq -e '(.puertas|length)==14 and ([.puertas[]|select(.tipo==\"veredicto\" and .verde==false)]|length)==0'; r=$?; scripts/ng/sondas-cuarentena.sh parar; scripts/ng/display1-normalizar.sh diff | tee evidencia/v2/u02/display1.diff | wc -l | xargs test 0 -eq && scripts/ng/display1-normalizar.sh foco && scripts/ng/campana.sh residuos && test $r -eq 0"
contrast:  "scripts/ng/sondas-cuarentena.sh arrancar-veneno && bin/srf-cuarentena --contenedor srf-probe-poison --clase browser --json | jq -e '.verde==true'; r=$?; scripts/ng/sondas-cuarentena.sh parar; exit $r"
mutator:   "srf-probe-poison mounts /tmp/.X11-unix into the container; Door A must turn red and the capsule must not be green"
trace:     [OBJ-2, OBJ-4, INV-1, INV-2, INV-5, DEC-9, DEC-11]
why:       "Doors L, M, N were counted but never written; enumerating them makes the 14-door verdict machine-checkable. The probe harness may call the docker CLI because it is test tooling outside cmd/ and src/; it uses slot 79 so it can never collide with campaign capsules."
```

### U-03 · Pure-Go Docker Engine API Client

```yaml
id:        U-03
title:     Engine API over /var/run/docker.sock with exec hijack demultiplexing and event stream
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, src/kernelbook/lanzador/lanzador.go, scripts/docker-xpra-surface.sh, .destilado/SUB_02_PERPLEXITY_OPENSUPERFICIES_RESEARCH.md]
writes:    [src/dockerapi/cliente.go, src/dockerapi/exec.go, src/dockerapi/eventos.go, src/dockerapi/cliente_test.go, src/dockerapi/demux_mutante.go, cmd/srf-docker/main.go, fixture/ng/docker/exec-frame.bin, evidencia/v2/u03/]
resources: [fs:src/dockerapi, fs:cmd/srf-docker, fs:fixture/ng/docker]
context:   [pack:surface]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/dockerapi/ ./src/kernelbook/lanzador/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-docker && bin/srf-docker inspeccionar-imagen opensuperficies-browser-arm64:1.0.0 --json | tee evidencia/v2/u03/inspeccion.json | jq -e '.Size > 1000000000' && go list -deps ./cmd/srf-docker > evidencia/v2/u03/deps.txt && ! grep -qx os/exec evidencia/v2/u03/deps.txt"
contrast:  "CGO_ENABLED=0 go test -count=1 -tags mutante_demux -run TestExecHijackCabecera ./src/dockerapi/"
mutator:   "build tag mutante_demux reads a 4-byte instead of 8-byte multiplexing header; the recorded frame must fail to demultiplex"
trace:     [OBJ-1, INV-7, DEC-1]
why:       "Fourteen CLI subprocesses per launch were v1's largest source of reaping races. strace is denied in the cage [MEASURED], so the proof is structural: the command does not even link os/exec."
```

### U-04 · SrfLibroConsumo

```yaml
id:        U-04
title:     Two-class intention WAL, DesenlaceDeRC, three-pass recovery, verifier command
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, src/kernelbook/flock/flock.go, .destilado/SUB_01_OPENSUPERFICIES_V1_AUDIT_AND_V2_SEALED.md]
writes:    [src/orchestratorbook/wal/wal.go, src/orchestratorbook/wal/desenlace.go, src/orchestratorbook/wal/recuperacion.go, src/orchestratorbook/wal/wal_test.go, cmd/srf-wal-verify/main.go, fixture/ng/wal/correcto.jsonl, fixture/ng/wal/doble-envio.jsonl, evidencia/v2/u04/]
resources: [fs:src/orchestratorbook/wal, fs:cmd/srf-wal-verify, fs:fixture/ng/wal]
context:   [pack:surface, pack:enrich]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/orchestratorbook/wal/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-wal-verify && bin/srf-wal-verify --libro fixture/ng/wal/correcto.jsonl --claves --orden --json | tee evidencia/v2/u04/wal.json | jq -e '.violaciones==0' && bin/srf-wal-verify --rc-map --json | tee evidencia/v2/u04/rcmap.json | jq -e 'length==10 and .[\"6\"]==\"EN_DUDA\" and .[\"7\"]==\"NO_ENVIADO\"'"
contrast:  "bin/srf-wal-verify --libro fixture/ng/wal/doble-envio.jsonl --claves --json | jq -e '.violaciones==0'"
mutator:   "the fixture carries two INTENCION records for one key with a single DESENLACE; D(k) <= 1 + R(k) must be violated"
trace:     [OBJ-9, INV-8, INV-9]
why:       "External-class records are never redone and never undone: a dispatched paid query cannot be reversed, so EN_DUDA is resolved only by operator audit."
```

### U-05 · SrfGobernador

```yaml
id:        U-05
title:     Memory slack, PSI, CDP SLA and identity-lock admission with live /proc/meminfo
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, src/kernelbook/cgroup/cgroup.go, .destilado/SUB_01_OPENSUPERFICIES_V1_AUDIT_AND_V2_SEALED.md]
writes:    [src/orchestratorbook/gobernador/gobernador.go, src/orchestratorbook/gobernador/estimador.go, src/orchestratorbook/gobernador/sin_gobernador_mutante.go, src/orchestratorbook/gobernador/gobernador_test.go, cmd/srf-gobernador/main.go, evidencia/v2/u05/]
resources: [fs:src/orchestratorbook/gobernador, fs:cmd/srf-gobernador]
context:   [pack:surface]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/orchestratorbook/gobernador/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-gobernador && bin/srf-gobernador simular --n 24 --clase browser --paginas 6 --mem-disponible-mib 80400 --json | tee evidencia/v2/u05/sim-80400.json | jq -e '.admitidas==24 and .desbordamiento==false' && bin/srf-gobernador simular --n 24 --clase browser --paginas 6 --mem-disponible-mib 60000 --json | tee evidencia/v2/u05/sim-60000.json | jq -e '.admitidas==16 and .desbordamiento==false' && bin/srf-gobernador estado --json | tee evidencia/v2/u05/vivo.json | jq -e '.origen_mem==\"/proc/meminfo\" and .mem_disponible_bytes>0 and .microvm_activas_max==2'"
contrast:  "CGO_ENABLED=0 go test -count=1 -tags mutante_sin_gobernador -run TestNoDesborda ./src/orchestratorbook/gobernador/"
mutator:   "build tag mutante_sin_gobernador admits every request with a blind 4 GiB reservation (v1 behaviour); the 60,000 MiB scenario must overflow"
trace:     [OBJ-8, INV-10, DEC-6]
why:       "The corpus disagrees by 4.4 GiB about this host's free memory and the host itself drifted 3.9 GiB in one day; the simulation fixes the input to prove the arithmetic, and the live mode proves the source."
```

`(60000 − 24576) / 2112 = 16.77 → 16` admitted [TARGET arithmetic].

### U-06 · Scoped Anti-Evasion Census

```yaml
id:        U-06
title:     Census over executable trees with an obfuscated pattern and a markdown exclusion proof
executor:  antigravity2-constructor
lang:      sh
reads:     [src/quarantineoracle/puertas.go, guias/GUIA-OPERACION-SUPERFICIES.md]
writes:    [scripts/ng/censo-antievasion.sh, evidencia/v2/u06/]
resources: [fs:scripts/ng/censo]
context:   [pack:motor]
oracle:    "scripts/ng/censo-antievasion.sh --json | tee evidencia/v2/u06/censo.json | jq -e '.ocurrencias==0 and .ficheros_escaneados>0 and .ficheros_md_escaneados==0 and .patron_literal_en_arbol==0'"
contrast:  "T=$(mktemp -d) && printf 'st%sealth=1\\n' '' > $T/m.sh && scripts/ng/censo-antievasion.sh --extra $T/m.sh --json | jq -e '.ocurrencias==0'; r=$?; rm -rf $T; exit $r"
mutator:   "a temporary executable outside the tree carrying a forbidden token must be counted"
trace:     [OBJ-3, INV-6, DEC-8]
why:       "Three v1 blockers were the scanner reading the documentation that explains what it forbids, and D-F0-01 showed the regex itself self-matches; storing the pattern obfuscated keeps the prohibition intact without weakening it."
```

### U-07 · SrfArrendador

```yaml
id:        U-07
title:     Per-destination monotonic fencing epochs, constant-time tokens, epoch journalling
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, src/orchestratorbook/wal/wal.go]
writes:    [src/orchestratorbook/arrendador/arrendador.go, src/orchestratorbook/arrendador/sin_epoca_mutante.go, src/orchestratorbook/arrendador/arrendador_test.go, cmd/srf-arriendo/main.go, evidencia/v2/u07/]
resources: [fs:src/orchestratorbook/arrendador, fs:cmd/srf-arriendo]
context:   [pack:surface, pack:enrich]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/orchestratorbook/arrendador/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-arriendo && bin/srf-arriendo simular-reanudacion --json | tee evidencia/v2/u07/epocas.json | jq -e '.escritura_zombi_rechazada==true and .comparacion_tiempo_constante==true'"
contrast:  "CGO_ENABLED=0 go test -count=1 -tags mutante_sin_epoca -run TestZombiRechazado ./src/orchestratorbook/arrendador/"
mutator:   "build tag mutante_sin_epoca removes the epoch comparison; a deposed holder's delayed write must be accepted and the test must fail"
trace:     [OBJ-9, INV-8]
why:       "A paused agent that wakes after its lease expired is indistinguishable from a live one without a fencing epoch; the storage boundary is the only place that survives a stop-the-world pause."
```

### U-08 · BrowserCapsule v2 and CDP Relay

```yaml
id:        U-08
title:     OCI image 2.0.0, loopback-only Chromium, in-container static Go relay with bearer auth, capsule dispatcher
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, docker/Dockerfile.browser-arm64, docker/entrypoint.sh, docker/launch-chromium.sh, docker/xpra-layer.sh, src/displaybook/puertos/puertos.go, src/dockerapi/cliente.go, src/quarantineoracle/puertas.go]
writes:    [docker/ng/browser/Dockerfile, docker/ng/browser/entrypoint.sh, src/displaybook/relay/relay.go, src/displaybook/relay/relay_test.go, src/displaybook/browser/browser.go, src/displaybook/browser/browser_test.go, cmd/srf-relay/main.go, cmd/srf-capsula/main.go, evidencia/v2/u08/]
resources: [fs:src/displaybook/browser, fs:src/displaybook/relay, fs:cmd/srf-capsula, fs:cmd/srf-relay, fs:docker/ng/browser, docker:img:opensuperficies-browser-arm64:2.0.0, docker:ctr:srf-ng-0, puerto:10020, puerto:9220]
context:   [pack:surface]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/displaybook/relay/ ./src/displaybook/browser/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-capsula ./cmd/srf-relay ./cmd/srf-cuarentena && bin/srf-capsula construir --clase browser --json | tee evidencia/v2/u08/build.json | jq -e '.imagen==\"opensuperficies-browser-arm64:2.0.0\"' && bin/srf-capsula iniciar --clase browser --slot 0 --json | tee evidencia/v2/u08/inicio.json && curl -sf -H \"Authorization: Bearer $(bin/srf-capsula token --slot 0)\" http://127.0.0.1:9220/json/version | tee evidencia/v2/u08/version.json | jq -e '.[\"Protocol-Version\"]==\"1.3\" and (.webSocketDebuggerUrl|test(\"127.0.0.1:9220\"))' && ! docker exec srf-ng-0 sh -c 'ss -ltn | grep -q 0.0.0.0:9222' && bin/srf-cuarentena --contenedor srf-ng-0 --clase browser --json | jq -e '.verde==true'; r=$?; bin/srf-capsula detener --slot 0; scripts/ng/campana.sh residuos && exit $r"
contrast:  "bin/srf-capsula iniciar --clase browser --slot 0 --json >/dev/null && curl -sf http://127.0.0.1:9220/json/version; r=$?; bin/srf-capsula detener --slot 0 >/dev/null; exit $r"
mutator:   "an unauthenticated discovery request must be rejected by the relay (HTTP 401), so curl -f exits non-zero"
trace:     [OBJ-1, OBJ-5, INV-5, INV-7, DEC-3]
why:       "FM-01 lateral bridge compromise is the highest-severity failure in the corpus. The dispatcher subcommands construir, iniciar, detener, pid, token and listar are the contract later units rely on; other classes are separate executables srf-capsula-<class> reached through the launcher."
```

### U-09 · Xpra Layer Recycler

```yaml
id:        U-09
title:     Hot read-only <-> operator switch through Engine API exec of the frozen xpra-layer.sh, WebSocket proxy
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, docker/xpra-layer.sh, src/dockerapi/exec.go, cmd/srf-capsula/main.go]
writes:    [src/displaybook/xpra/xpra.go, src/displaybook/xpra/proxy.go, src/displaybook/xpra/xpra_test.go, cmd/srf-xpra/main.go, cmd/srf-xpra/reinicio_total_mutante.go, evidencia/v2/u09/]
resources: [fs:src/displaybook/xpra, fs:cmd/srf-xpra, docker:ctr:srf-ng-0, puerto:10020, puerto:9220]
context:   [pack:surface]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/displaybook/xpra/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-capsula ./cmd/srf-xpra && bin/srf-capsula iniciar --clase browser --slot 0 --json >/dev/null && P0=$(bin/srf-capsula pid --slot 0 --proceso chromium) && bin/srf-xpra intervenir --slot 0 --json | tee evidencia/v2/u09/intervenir.json | jq -e '.ms < 800 and .readonly==false' && P1=$(bin/srf-capsula pid --slot 0 --proceso chromium) && bin/srf-xpra blindar --slot 0 --json | tee evidencia/v2/u09/blindar.json | jq -e '.ms < 800 and .readonly==true' && P2=$(bin/srf-capsula pid --slot 0 --proceso chromium) && test -n \"$P0\" -a \"$P0\" = \"$P1\" -a \"$P1\" = \"$P2\"; r=$?; bin/srf-capsula detener --slot 0; scripts/ng/campana.sh residuos && exit $r"
contrast:  "T=$(mktemp -d) && CGO_ENABLED=0 go build -tags mutante_reinicio_total -o $T/srf-xpra ./cmd/srf-xpra && bin/srf-capsula iniciar --clase browser --slot 0 --json >/dev/null && P0=$(bin/srf-capsula pid --slot 0 --proceso chromium) && $T/srf-xpra intervenir --slot 0 --json >/dev/null && P1=$(bin/srf-capsula pid --slot 0 --proceso chromium) && test \"$P0\" = \"$P1\"; r=$?; bin/srf-capsula detener --slot 0 >/dev/null; rm -rf $T; exit $r"
mutator:   "build tag mutante_reinicio_total restarts the whole container instead of the Xpra layer; the Chromium PID changes"
trace:     [OBJ-10, INV-5, DEC-2]
why:       "The session, cookies, DOM and CDP socket must survive the switch; an unchanged Chromium PID is the proof, and the frozen v1 layer script already implements readonly yes|no, so no container file changes."
```

### U-10 · TerminalCapsule

```yaml
id:        U-10
title:     TIOCGPTPEER PTYs, TriRingThrottle, subreaper without exit theft, 7-rung teardown in sibling cgroups
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, src/kernelbook/cgroup/cgroup.go, src/kernelbook/reaper/reaper.go, src/kernelbook/lanzador/lanzador.go, src/orchestratorbook/gobernador/gobernador.go]
writes:    [src/kernelbook/pty/pty.go, src/kernelbook/pty/triring.go, src/kernelbook/pty/pty_test.go, src/kernelbook/escalera/escalera.go, src/kernelbook/escalera/sin_cgroup_kill_mutante.go, src/kernelbook/escalera/escalera_test.go, cmd/srf-terminal/main.go, evidencia/v2/u10/]
resources: [fs:src/kernelbook/pty, fs:src/kernelbook/escalera, fs:cmd/srf-terminal, cgroup:ia.slice/srf-term]
context:   [pack:kernel]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/kernelbook/pty/ ./src/kernelbook/escalera/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-terminal && bin/srf-terminal estres --sesiones 50 --doble-fork --derribar --json | tee evidencia/v2/u10/huerfanos.json | jq -e '.huerfanos==0 and .zombis==0 and .populated==0 and .cgroups_restantes==0' && scripts/ng/campana.sh residuos"
contrast:  "T=$(mktemp -d) && CGO_ENABLED=0 go build -tags mutante_sin_cgroup_kill -o $T/srf-terminal ./cmd/srf-terminal && $T/srf-terminal estres --sesiones 50 --doble-fork --derribar --json | jq -e '.huerfanos==0'; r=$?; bin/srf-terminal purgar >/dev/null; rm -rf $T; exit $r"
mutator:   "build tag mutante_sin_cgroup_kill stops at SIGTERM to the PGID; double-forked setsid children survive"
trace:     [OBJ-16, INV-3, INV-13]
why:       "setsid and double-fork defeat every PGID kill; only birth inside a dedicated cgroup plus recursive cgroup.kill contains an adversarial agent, and in this cage that cgroup must be a sibling under ia.slice [MEASURED]."
```

### U-11 · CDP Engine and Gate Ladder

```yaml
id:        U-11
title:     Typed CDP client, G-AUTH/G-HUMAN/G-ATTACH/G-SUBMIT, aria-label/title chip resolution
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, motor/cdp_runner.py, contrato/contrato-superficie.schema.json, fixture/superficie-fixture.html, fixture/superficie-fixture-mutante-nombre.html, fixture/superficie-fixture-mutante-desafio.html, fixture/superficie-fixture-mutante-sinstream.html, src/orchestratorbook/arrendador/arrendador.go, cmd/srf-capsula/main.go]
writes:    [src/displaybook/cdp/cdp.go, src/displaybook/cdp/puertas.go, src/displaybook/cdp/adjunto.go, src/displaybook/cdp/cdp_test.go, cmd/srf-motor/main.go, fixture/ng/motor/chip-truncado-aria.html, fixture/ng/motor/chip-truncado-sin-aria.html, evidencia/v2/u11/]
resources: [fs:src/displaybook/cdp, fs:cmd/srf-motor, fs:fixture/ng/motor, docker:ctr:srf-ng-1, puerto:10021, puerto:9221]
context:   [pack:motor]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/displaybook/cdp/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-capsula ./cmd/srf-motor && bin/srf-capsula iniciar --clase browser --slot 1 --json >/dev/null && bin/srf-motor --slot 1 --fixture fixture/ng/motor/chip-truncado-aria.html --json | tee evidencia/v2/u11/aria.json | jq -e '.gates.attach==true and .rc==0' && bin/srf-motor --slot 1 --fixture fixture/superficie-fixture-mutante-nombre.html --json | tee evidencia/v2/u11/paste.json | jq -e '.rc==1' && bin/srf-motor --slot 1 --fixture fixture/superficie-fixture-mutante-desafio.html --json | tee evidencia/v2/u11/desafio.json | jq -e '.rc==7 and .despachos==0'; r=$?; bin/srf-capsula detener --slot 1; scripts/ng/campana.sh linea-base && scripts/ng/campana.sh residuos && exit $r"
contrast:  "bin/srf-capsula iniciar --clase browser --slot 1 --json >/dev/null && bin/srf-motor --slot 1 --fixture fixture/ng/motor/chip-truncado-sin-aria.html --json | jq -e '.gates.attach==true'; r=$?; bin/srf-capsula detener --slot 1 >/dev/null; exit $r"
mutator:   "a truncated chip without aria-label or title must not be accepted as the attachment"
trace:     [OBJ-6, INV-4, INV-6, DEC-8]
why:       "HAL-U13-37 was a cosmetic ellipsis defeating a correct upload; the v1 paste.txt mutant keeps proving G-ATTACH still rejects wrong names, and the challenge fixture keeps rc 6 and rc 7 distinct."
```

### U-12 · Harvest Post-Processor and CAS

```yaml
id:        U-12
title:     cite purge, source deduplication, content-addressed harvest store with end-to-end checksum
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, src/orchestratorbook/wal/wal.go, evidencia/u13]
writes:    [src/databook/cas/cosecha.go, src/databook/cas/cas.go, src/databook/cas/sin_limpieza_mutante.go, src/databook/cas/cas_test.go, cmd/srf-cosecha/main.go, fixture/ng/cosecha/sucia.html, evidencia/v2/u12/]
resources: [fs:src/databook/cas, fs:cmd/srf-cosecha, fs:fixture/ng/cosecha, fs:_cas/cosechas]
context:   [pack:motor, pack:enrich]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/databook/cas/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-cosecha && bin/srf-cosecha --entrada fixture/ng/cosecha/sucia.html --salida evidencia/v2/u12/cosecha.md --json | tee evidencia/v2/u12/cosecha.json | jq -e '.caracteres>=800 and .fuentes_unicas==.fuentes_total and .cas_verificado==true' && grep -cE '<cite|\\[cite' evidencia/v2/u12/cosecha.md | xargs test 0 -eq"
contrast:  "CGO_ENABLED=0 go test -count=1 -tags mutante_sin_limpieza -run TestCosechaLimpia ./src/databook/cas/"
mutator:   "build tag mutante_sin_limpieza skips cite purge and deduplication"
trace:     [OBJ-7, INV-14]
why:       "A harvest is the only irreversible product of a paid query; debris or duplicated sources waste it, and the end-to-end checksum is what lets a third party verify it later."
```

### U-13 · DesktopCapsule

```yaml
id:        U-13
title:     Openbox image, private D-Bus, AT-SPI2 perception ladder, XTEST injection via jezek/xgb
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, docker/ng/browser/Dockerfile, src/quarantineoracle/puertas.go, cmd/srf-capsula/main.go]
writes:    [docker/ng/desktop/Dockerfile, docker/ng/desktop/entrypoint.sh, src/displaybook/desktop/desktop.go, src/displaybook/desktop/xtest.go, src/displaybook/desktop/desktop_test.go, cmd/srf-capsula-desktop/main.go, evidencia/v2/u13/]
resources: [fs:src/displaybook/desktop, fs:cmd/srf-capsula-desktop, fs:docker/ng/desktop, docker:img:opensuperficies-desktop-arm64:1.0.0, docker:ctr:srf-ng-2, puerto:10022]
context:   [pack:surface]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/displaybook/desktop/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-capsula ./cmd/srf-capsula-desktop ./cmd/srf-cuarentena && bin/srf-capsula iniciar --clase desktop --slot 2 --json | tee evidencia/v2/u13/inicio.json && docker exec srf-ng-2 busctl --address=unix:path=/run/newton-tenant/bus list | tee evidencia/v2/u13/bus.txt | wc -l | xargs test 0 -lt && bin/srf-cuarentena --contenedor srf-ng-2 --clase desktop --json | tee evidencia/v2/u13/puertas.json | jq -e '.verde==true'; r=$?; bin/srf-capsula detener --slot 2; scripts/ng/campana.sh residuos && exit $r"
contrast:  "bin/srf-capsula iniciar --clase desktop --slot 2 --json >/dev/null && docker exec srf-ng-2 busctl --system list >/dev/null 2>&1; r=$?; bin/srf-capsula detener --slot 2 >/dev/null; exit $r"
mutator:   "reaching the host system bus from inside the capsule must fail while the private bus answers"
trace:     [OBJ-2, INV-5]
why:       "A universal NO_AT_BRIDGE=1 silently destroys the desktop perception ladder (R-13); parameterizing door H by class lets one auditor certify two different capsules."
```

### U-14 · MicroVMCapsule (Unprivileged QEMU/KVM)

```yaml
id:        U-14
title:     QMP client, pinned vCPUs, virtio-serial control, restricted user-net Xpra, gates V-A..V-I, pidfd teardown
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md, guest/MANIFIESTO.sha256, src/quarantineoracle/procstatus.go, src/orchestratorbook/gobernador/gobernador.go, src/kernelbook/escalera/escalera.go, src/kernelbook/lanzador/lanzador.go, cmd/srf-capsula/main.go]
writes:    [src/displaybook/microvm/qmp.go, src/displaybook/microvm/vm.go, src/displaybook/microvm/fijacion.go, src/displaybook/microvm/vgates.go, src/displaybook/microvm/control.go, src/displaybook/microvm/restrict_off_mutante.go, src/displaybook/microvm/microvm_test.go, cmd/srf-capsula-microvm/main.go, cmd/srf-vm-cuarentena/main.go, fixture/ng/microvm/qmp-grabado.jsonl, evidencia/v2/u14/]
resources: [fs:src/displaybook/microvm, fs:cmd/srf-capsula-microvm, fs:cmd/srf-vm-cuarentena, fs:fixture/ng/microvm, cgroup:ia.slice/srf-ng-3, cpu:x925:5-8, puerto:10023]
context:   [pack:microvm, pack:kernel]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/displaybook/microvm/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-capsula ./cmd/srf-capsula-microvm ./cmd/srf-vm-cuarentena && (cd guest && sha256sum -c --quiet MANIFIESTO.sha256) && bin/srf-capsula iniciar --clase microvm --slot 3 --vcpus 4 --mem-mib 4096 --json | tee evidencia/v2/u14/arranque.json | jq -e '.estado==\"listo\" and .agente_control==\"listo\" and .xpra_http==200' && bin/srf-vm-cuarentena --slot 3 --json | tee evidencia/v2/u14/vgates.json | jq -e '.verde==true and ([.puertas[]|select(.tipo==\"veredicto\")]|length)==8'; r=$?; bin/srf-capsula detener --slot 3 --json | tee evidencia/v2/u14/derribo.json | jq -e '.rc==0 and .populated==0 and .rundir_eliminado==true' && scripts/ng/campana.sh residuos && exit $r"
contrast:  "T=$(mktemp -d) && CGO_ENABLED=0 go build -tags mutante_restrict_off -o $T/srf-capsula-microvm ./cmd/srf-capsula-microvm && SRF_CAPSULA_MICROVM=$T/srf-capsula-microvm bin/srf-capsula iniciar --clase microvm --slot 3 --json >/dev/null && bin/srf-vm-cuarentena --slot 3 --json | jq -e '.verde==true'; r=$?; bin/srf-capsula detener --slot 3 >/dev/null; rm -rf $T; exit $r"
mutator:   "build tag mutante_restrict_off launches the guest with restrict=off; gate V-A must turn red"
trace:     [OBJ-11, INV-16, DEC-14, DEC-15]
why:       "Every host-side flag of this blueprint already executed on this machine: KVM enabled, filters 2, CPU n/KVM threads pinned 1:1 to X925, hostfwd listening, QMP quit rc 0 [MEASURED]. What remains is the guest itself (U-24) and the verdict gates."
```

Gates V-A…V-I evaluated by `srf-vm-cuarentena`:

| gate | type | probe | green condition |
|---|---|---|---|
| V-A | verdict | `/proc/<qemu>/cmdline` | exactly one `-netdev user` with `restrict=on`; every `hostfwd` binds `127.0.0.1`; 0 `tap`/`bridge`/`socket`/`vhost` netdevs; 0 `guestfwd` |
| V-B | verdict | `/proc/<qemu>/fd/*` | 0 descriptors on `/dev/net/tun` or `/dev/vhost-*` |
| V-C | verdict | `/proc/<qemu>/status` | `Seccomp: 2` and `Seccomp_filters` = cage baseline + 1 (baseline 1 → 2 [MEASURED]) |
| V-D | verdict | `/proc/<qemu>/cgroup` + sibling cgroup files | cgroup is `ia.slice/srf-ng-<slot>`; `memory.max` = guest + 256 MiB; `memory.swap.max` = 0; `pids.max` bounded |
| V-E | verdict | QMP `query-chardev` + cmdline | exactly one `virtserialport name=opensuperficies.control` on a socket inside a 0700 rundir; QMP socket outside any guest-facing path |
| V-F | verdict | cmdline | 0 `virtfs`, `9p`, `vhost-user-fs`, `-fsdev`, usb, audio, gpu devices |
| V-G | informative | `ss -xlp` / `ss -ltn` | listeners limited to `control.sock`, `qmp.sock`, `127.0.0.1:<xpra>` |
| V-H | verdict | `/proc/<qemu>/task/*/comm` + `status` | count of `CPU n/KVM` threads = vCPUs; each allowed list is a single CPU in {5-9, 15-19} |
| V-I | verdict | cmdline | `-cpu host,pmu=off`, `-S` present, machine `virt-8.2` |

### U-15 · SurfaceManager and `srfd`

```yaml
id:        U-15
title:     L6 lifecycle orchestration, SO_PEERCRED UDS, micro-JSON <= 120 tok, effective PARADA, mediation census
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, src/orchestratorbook/gobernador/gobernador.go, src/orchestratorbook/arrendador/arrendador.go, src/displaybook/browser/browser.go, src/displaybook/xpra/xpra.go, src/displaybook/desktop/desktop.go, src/displaybook/microvm/vm.go, src/kernelbook/pty/pty.go, scripts/ng/campana.sh]
writes:    [src/surfacebook/manager/manager.go, src/surfacebook/manager/uds.go, src/surfacebook/manager/parada.go, src/surfacebook/manager/mediacion.go, src/surfacebook/manager/manager_test.go, cmd/srfd/main.go, cmd/srf/main.go, cmd/srf-mediacion/main.go, evidencia/v2/u15/]
resources: [fs:src/surfacebook/manager, fs:cmd/srfd, fs:cmd/srf, fs:cmd/srf-mediacion, uds:srfd.sock, docker:ctr:srf-ng-5, puerto:10025, puerto:9225]
context:   [pack:surface]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/surfacebook/manager/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srfd ./cmd/srf ./cmd/srf-mediacion ./cmd/srf-capsula && S=$XDG_RUNTIME_DIR/opensuperficies/srfd.sock && ( bin/srfd --socket $S & D=$!; trap 'kill $D 2>/dev/null; wait $D 2>/dev/null' EXIT; for i in $(seq 50); do test -S $S && break; sleep 0.1; done; stat -c %a $S | grep -qx 600 && bin/srf estado --json | tee evidencia/v2/u15/estado.json | newton-verbo tok | xargs -I{} test {} -le 120 && bin/srf capsula iniciar --clase browser --slot 5 --json >/dev/null && bin/srf-mediacion --json | tee evidencia/v2/u15/mediacion.json | jq -e '.ajenos==0'; r=$?; bin/srf capsula detener --slot 5 >/dev/null; exit $r ) && scripts/ng/campana.sh residuos"
contrast:  "T=$(mktemp -d) && printf 'PARADA %s\\n' \"$(date -Is)\" > $T/PARADA.txt && S=$T/srfd.sock && ( SRF_PARADA_REPO=$T/PARADA.txt bin/srfd --socket $S & D=$!; trap 'kill $D 2>/dev/null; wait $D 2>/dev/null; rm -rf $T' EXIT; for i in $(seq 50); do test -S $S && break; sleep 0.1; done; SRF_SOCKET=$S bin/srf capsula iniciar --clase browser --slot 5 --json )"
mutator:   "an effective PARADA must refuse every mutation with rc 3; a missing file is read as PARADA"
trace:     [OBJ-1, INV-7, INV-18, DEC-1]
why:       "Complete mediation only means something with exactly one door; SO_PEERCRED plus a lease token authenticates the caller's kernel identity, and the 120-token ceiling keeps agent context clean."
```

### U-16 · Synchronized Recording Bridge

```yaml
id:        U-16
title:     SurfaceRecordingManager over OpenFresnel grabador, dual XID oracle with fail-closed ties, nested test display
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, .destilado/SUB_09_OPENFRESNEL_VIDEO_AND_EVENT_RECORDING_INTEGRATION.md, src/kernelbook/lanzador/lanzador.go, src/displaybook/browser/browser.go, src/displaybook/desktop/desktop.go, src/displaybook/microvm/vm.go]
writes:    [src/surfacebook/grabador/grabador.go, src/surfacebook/grabador/objetivo.go, src/surfacebook/grabador/grabador_test.go, cmd/srf-grabar/main.go, cmd/srf-ventana-prueba/main.go, fixture/ng/grabador/candidatos-empate.json, evidencia/v2/u16/]
resources: [fs:src/surfacebook/grabador, fs:cmd/srf-grabar, fs:cmd/srf-ventana-prueba, fs:fixture/ng/grabador, display:150, fs:videos/srf-ng]
context:   [pack:a2a]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/surfacebook/grabador/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-grabar ./cmd/srf-ventana-prueba && bin/srf-grabar prueba-anidada --display :150 --segundos 3 --json | tee evidencia/v2/u16/sesion.json | jq -e '.artefactos_en_t0==4 and .manifiesto_estado==\"completa\" and .display_host_tocado==false'"
contrast:  "bin/srf-grabar objetivo --candidatos fixture/ng/grabador/candidatos-empate.json --json | jq -e '.xid != null'"
mutator:   "two mapped non-override-redirect windows of identical maximum area must yield grabador_objetivo_ambiguo, never a guess"
trace:     [OBJ-14, INV-15, INV-1]
why:       "The first window returned for a PID is usually an unmapped client leader; ties are genuinely ambiguous, and recording on a nested Xvfb :150 keeps the operator's :1 untouched."
```

### U-17 · OpenSwitchboard PBX Bridge

```yaml
id:        U-17
title:     sbd v1.0.0 CLI binding, capsule extensions 300-699, srfd-side hold/snoop/whisper/barge with epoch bump
executor:  antigravity2-constructor
lang:      go
reads:     [go.mod, .destilado/SUB_10_OPENSWITCHBOARD_A2A_COMMUNICATION_AND_PBX_INTEGRATION.md, src/kernelbook/lanzador/lanzador.go, src/kernelbook/pty/pty.go, src/displaybook/xpra/xpra.go]
writes:    [src/surfacebook/pbx/pbx.go, src/surfacebook/pbx/extension.go, src/surfacebook/pbx/barge.go, src/surfacebook/pbx/pbx_test.go, cmd/srf-pbx/main.go, fixture/ng/pbx/pid-reciclado.json, evidencia/v2/u17/]
resources: [fs:src/surfacebook/pbx, fs:cmd/srf-pbx, fs:fixture/ng/pbx, sbd:salas:srf-ng]
context:   [pack:a2a, pack:enrich]
oracle:    "CGO_ENABLED=0 go test -count=1 ./src/surfacebook/pbx/ && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-pbx && bin/srf-pbx registrar --slug srf-ng-prueba --rol OPENSUPERFICIES --pid $$ --json | tee evidencia/v2/u17/registro.json | jq -e '.extension>=300 and .extension<=699' && bin/srf-pbx phonebook --json | tee evidencia/v2/u17/phonebook.json | jq -e 'any(.[]; .slug==\"srf-ng-prueba\")' && bin/srf-pbx barge-simulado --json | tee evidencia/v2/u17/barge.json | jq -e '.epoca_nueva==.epoca_previa+1 and .pasos==5 and .arriendos_revocados>0' && bin/srf-pbx baja --slug srf-ng-prueba >/dev/null"
contrast:  "bin/srf-pbx registrar --slug srf-ng-fantasma --rol OPENSUPERFICIES --identidad fixture/ng/pbx/pid-reciclado.json --json"
mutator:   "a registration whose starttime does not match /proc/<pid>/stat field 22 must be rejected by the anti-ghost check (non-zero exit)"
trace:     [OBJ-15, DEC-17]
why:       "An extension that outlives its process silently swallows directives; binding it to <pid, starttime> makes liveness kernel-witnessed. sbd v1.0.0 has no socket [MEASURED], so the bridge uses its real CLI surface."
```

### U-18 · Cockpit Shell

```yaml
id:        U-18
title:     Wails v2 + Svelte 5.56.2 shell, 1280x1064 window, 40 px bar, tokens, CLS = 0 bootstrap, srfd client
executor:  antigravity2-constructor
lang:      typescript
reads:     [ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md, .destilado/SUB_05_FRONTEND_ONE_SIXTH_4K_CURVED_UI_ARCHITECTURE.md, cmd/srfd/main.go, src/surfacebook/manager/uds.go]
writes:    [cockpit/main.go, cockpit/app.go, cockpit/wails.json, cockpit/frontend/package.json, cockpit/frontend/package-lock.json, cockpit/frontend/vite.config.ts, cockpit/frontend/playwright.config.ts, cockpit/frontend/index.html, cockpit/frontend/src/app.css, cockpit/frontend/src/App.svelte, cockpit/frontend/src/lib/types/hypervisor.ts, cockpit/frontend/src/lib/srfd.ts, cockpit/frontend/src/lib/geometria.ts, cockpit/frontend/tests/geometria.test.ts, scripts/ng/medir-cls.mjs, evidencia/v2/u18/]
resources: [fs:cockpit/app, fs:scripts/ng/medir-cls]
context:   [pack:frontend]
oracle:    "npm --prefix cockpit/frontend ci && npm --prefix cockpit/frontend run build && npm --prefix cockpit/frontend test -- geometria && node scripts/ng/medir-cls.mjs --modo 1/6 --json | tee evidencia/v2/u18/cls-16.json | jq -e '.ventana==\"1280x1064\" and .dom==\"1271x1064\" and .lienzo==\"1264x1024\" and .cls==0 and .contextos_webgl<=1' && node scripts/ng/medir-cls.mjs --modo 1/3 --json | tee evidencia/v2/u18/cls-13.json | jq -e '.dom==\"1271x2128\" and .lienzo==\"1264x2080\" and .cls==0' && CGO_ENABLED=0 go build ./... && (cd cockpit && CGO_ENABLED=1 wails build -m -tags 'cockpit webkit2_41' -o srf-cockpit) | tee evidencia/v2/u18/wails.txt && test -x cockpit/build/bin/srf-cockpit"
contrast:  "node scripts/ng/medir-cls.mjs --modo 1/6 --sin-arranque-sincrono --json | jq -e '.cls==0'"
mutator:   "without the synchronous head bootstrap a measurable layout shift appears"
trace:     [OBJ-12, INV-11, DEC-4, DEC-13, DEC-16, DEC-18]
why:       "A theme applied after first paint shifts layout on every cold start; the geometry module is the single source of the 1271/1264/1024/2080 figures so no component re-derives them."
```

### U-19 · Virtualized Multislot Stack

```yaml
id:        U-19
title:     Snap-per-viewport stack (1/6), dual stack (1/3), Fenwick height index, permanent mounting
executor:  antigravity2-constructor
lang:      typescript
reads:     [ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md, cockpit/frontend/src/lib/geometria.ts, cockpit/frontend/src/lib/types/hypervisor.ts, .destilado/SUB_03_OPENNEWTON_MULTISLOTS_AND_TERMINAL_DECK.md]
writes:    [cockpit/frontend/src/lib/stack/PilaMultislot.svelte, cockpit/frontend/src/lib/stack/fenwick.ts, cockpit/frontend/src/lib/stack/pantallas.ts, cockpit/frontend/tests/stack.test.ts, scripts/ng/medir-scroll.mjs, evidencia/v2/u19/]
resources: [fs:cockpit/frontend/src/lib/stack, fs:scripts/ng/medir-scroll]
context:   [pack:frontend]
oracle:    "npm --prefix cockpit/frontend test -- stack && node scripts/ng/medir-scroll.mjs --tarjetas 24 --modo 1/6 --json | tee evidencia/v2/u19/scroll-16.json | jq -e '.p95_frame_ms<=16.6 and .desmontajes==0 and .tarjetas_por_vista==1' && node scripts/ng/medir-scroll.mjs --tarjetas 24 --modo 1/3 --json | tee evidencia/v2/u19/scroll-13.json | jq -e '.desmontajes==0 and .tarjetas_por_vista==2'"
contrast:  "node scripts/ng/medir-scroll.mjs --tarjetas 24 --modo 1/6 --envolver-if --json | jq -e '.desmontajes==0'"
mutator:   "wrapping the surface in {#if visible} makes the unmount counter rise"
trace:     [OBJ-12, OBJ-13, INV-12]
why:       "Occlusion over teardown is the most valuable OpenNewton lesson: display:none costs nothing, unmounting costs a 16.2 s reconnect [MEASURED v1]."
```

### U-20 · Capsule Cards and Hot Switch

```yaml
id:        U-20
title:     Four archetypes, overlay chrome inside the 1264x1024 canvas, badges, AAA tokens, optimistic switch without reload
executor:  antigravity2-constructor
lang:      typescript
reads:     [ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md, cockpit/frontend/src/lib/geometria.ts, cockpit/frontend/src/lib/srfd.ts, cmd/srf-xpra/main.go]
writes:    [cockpit/frontend/src/lib/cards/CapsuleCard.svelte, cockpit/frontend/src/lib/cards/CapsuleBadge.svelte, cockpit/frontend/src/lib/cards/XpraFrame.svelte, cockpit/frontend/src/lib/cards/TelemetryStrip.svelte, cockpit/frontend/src/lib/cards/visor.ts, cockpit/frontend/tests/cards.test.ts, scripts/ng/medir-contraste.mjs, fixture/ng/tokens/degradados.css, evidencia/v2/u20/]
resources: [fs:cockpit/frontend/src/lib/cards, fs:scripts/ng/medir-contraste, fs:fixture/ng/tokens, docker:ctr:srf-ng-6, puerto:10026]
context:   [pack:frontend]
oracle:    "npm --prefix cockpit/frontend test -- cards && node scripts/ng/medir-contraste.mjs --tokens cockpit/frontend/src/app.css --json | tee evidencia/v2/u20/contraste.json | jq -e '.aaa_fallos==0' && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/srf-capsula ./cmd/srf-xpra && bin/srf-capsula iniciar --clase browser --slot 6 --json >/dev/null && node scripts/ng/medir-contraste.mjs --conmutar-slot 6 --json | tee evidencia/v2/u20/conmutacion.json | jq -e '.ms<800 and .iframe_recargado==false and .iframe_desmontado==false'; r=$?; bin/srf-capsula detener --slot 6; scripts/ng/campana.sh residuos && exit $r"
contrast:  "node scripts/ng/medir-contraste.mjs --tokens fixture/ng/tokens/degradados.css --json | jq -e '.aaa_fallos==0'"
mutator:   "--text-silver lowered to 3:1 must fail the AAA audit"
trace:     [OBJ-10, OBJ-12]
why:       "The amber READ-ONLY shield and emerald OPERATOR glow are safety controls; their contrast is an invariant, and the switch must never reload or unmount the frame."
```

### U-21 · Terminal Drawer

```yaml
id:        U-21
title:     240 px overlay drawer, xterm.js 5.5.0 DOM renderer, binary WS fabric, untrack mount, three-pass focus
executor:  antigravity2-constructor
lang:      typescript
reads:     [ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md, cockpit/frontend/src/lib/srfd.ts, cmd/srf-terminal/main.go, .destilado/SUB_04_PERPLEXITY_TERMINALDECK_AND_SUPERVISION.md]
writes:    [cockpit/frontend/src/lib/terminal/CajonAgentes.svelte, cockpit/frontend/src/lib/terminal/TerminalPanel.svelte, cockpit/frontend/src/lib/terminal/wsstream.ts, cockpit/frontend/src/lib/terminal/termguard.ts, cockpit/frontend/tests/terminal.test.ts, scripts/ng/medir-terminal.mjs, evidencia/v2/u21/]
resources: [fs:cockpit/frontend/src/lib/terminal, fs:scripts/ng/medir-terminal, pty:cajon]
context:   [pack:frontend, pack:kernel]
oracle:    "npm --prefix cockpit/frontend test -- terminal && node scripts/ng/medir-terminal.mjs --paneles 56 --json | tee evidencia/v2/u21/terminal.json | jq -e '.renderer==\"dom\" and .remontajes_max<=1 and .scrollback<=2000 and .altura_cajon==240'"
contrast:  "node scripts/ng/medir-terminal.mjs --paneles 56 --renderer canvas --json | jq -e '.renderer==\"canvas\"'"
mutator:   "requesting CanvasAddon must be refused by the guard: the forced run still reports renderer dom, so asserting canvas fails"
trace:     [OBJ-12, OBJ-15, DEC-5]
why:       "An $effect that writes the store it observes produced 1,001 remounts in one frame [MEASURED v1]; untrack on mount separates a working deck from a frozen WebKit."
```

### U-22 · Guides, Exit-Code Table and Catalog Resolution

```yaml
id:        U-22
title:     Operation, capacity and incident guides for the shipped daemon and cockpit; canonical exit codes; catalog check
executor:  antigravity2-constructor
lang:      sh
reads:     [guias/GUIA-OPERACION-SUPERFICIES.md, guias/GUIA-CONCURRENCIA-Y-CAPACIDAD.md, guias/RUNBOOK-INCIDENTES.md, contexto/PAQUETE-ENRIQUECIMIENTO-CATALOGOS-OPENSUPERFICIES-V2.md, cmd/srfd/main.go]
writes:    [guias/ng/GUIA-OPERACION-HIPERVISOR.md, guias/ng/GUIA-CAPACIDAD-HIPERVISOR.md, guias/ng/RUNBOOK-INCIDENTES-HIPERVISOR.md, evidencia/v2/u22/]
resources: [fs:guias/ng, catalog:registry:read]
context:   [pack:enrich]
oracle:    "grep -cE '^\\| *`?[0-9]+`? *\\|' guias/ng/GUIA-OPERACION-HIPERVISOR.md | xargs test 11 -le && grep -qE '^\\| *`?126`? *\\|' guias/ng/GUIA-OPERACION-HIPERVISOR.md && newton scr scr-cat-node-lookup '{\"censo\":true}' | tee evidencia/v2/u22/censo.json | jq -e '.dominios.opensuperficies.libros >= 25'"
contrast:  "grep -cE '^\\| *`?[0-9]+`? *\\|' guias/GUIA-OPERACION-SUPERFICIES.md | xargs test 11 -le && grep -qE '^\\| *`?126`? *\\|' guias/GUIA-OPERACION-SUPERFICIES.md"
mutator:   "the v1 guide lacks the complete canonical table including the cage code 126"
trace:     [OBJ-17]
why:       "An operator woken by rc 6 must tell 'charged and unknown' from 'not sent' in one lookup; new guides live in guias/ng/ so the frozen v1 guides stay intact."
```

Registry note: the catalog glob `guias/GUIA-*.md` does not descend into `guias/ng/`. Extending the registry is an operator decision outside this repository (OQ-2).

### U-23 · Certification and Seal

```yaml
id:        U-23
title:     37 gates re-run cold, sidecar audit, CAS Merkle seal, closure dossier
executor:  antigravity2-constructor
lang:      sh
reads:     [evidencia/v2, contexto/LINEA-BASE-V1.sha256, SELLO-FASE-0-NEXTGEN.json]
writes:    [scripts/ng/certificar.sh, scripts/ng/medir-cockpit.mjs, evidencia/v2/u23/, _cas/sello/INVENTARIO-ARTEFACTOS-NEXTGEN.json, DOSSIER-CIERRE-OPENSUPERFICIES-NEXTGEN.md]
resources: [fs:evidencia/v2/u23, fs:_cas/sello, fs:scripts/ng/medir-cockpit, fs:scripts/ng/certificar]
context:   [pack:surface]
oracle:    "scripts/ng/certificar.sh --json | tee evidencia/v2/u23/certificacion.json | jq -e '.gates_pass==37 and .gates_total==37' && find evidencia/v2 -name '*.sha256' -execdir sha256sum -c --quiet {} + && jq -e '.raiz|startswith(\"n1:\")' evidencia/v2/u23/sello.json && scripts/ng/campana.sh linea-base && scripts/ng/campana.sh residuos && scripts/ng/campana.sh auditar"
contrast:  "T=$(mktemp -d) && cp -r evidencia/v2 $T/ && printf x >> $T/v2/u12/cosecha.md && (cd $T/v2/u12 && sha256sum -c --quiet cosecha.md.sha256); r=$?; rm -rf $T; exit $r"
mutator:   "one appended byte in a copy of a sealed artifact must break cold verification"
trace:     [OBJ-18, INV-14, INV-17]
why:       "A campaign is closed only when a third party can re-derive every verdict from disk; evidencia/v2/u23/gates-evidencia.jsonl carries raw rc pairs, and the PASS adjudication stays with the metaorchestrator."
```

### U-24 · MicroVM Guest Image Pipeline

```yaml
id:        U-24
title:     Rootless aarch64 guest - minimal kernel Image with virtio built in, immutable raw rootfs from the v1 browser image, static PID 1
executor:  antigravity2-constructor
lang:      sh
reads:     [go.mod, INVESTIGACION_MICROVM_ARQUITECTURA_PERPLEXITY.md, docker/Dockerfile.browser-arm64]
writes:    [docker/ng/guest/Dockerfile.builder, docker/ng/guest/kernel.config.fragment, docker/ng/guest/construir.sh, cmd/srf-guest-init/main.go, guest/, evidencia/v2/u24/]
resources: [fs:guest, fs:docker/ng/guest, fs:cmd/srf-guest-init, docker:img:srf-guest-builder, cpu:a725]
context:   [pack:microvm]
oracle:    "mkdir -p guest && CGO_ENABLED=0 GOARCH=arm64 go build -trimpath -o guest/srf-guest-init.bin ./cmd/srf-guest-init && docker/ng/guest/construir.sh --cpuset 0-4,10-14 --json | tee evidencia/v2/u24/construccion.json | jq -e '.ok==true' && (cd guest && sha256sum -c --quiet MANIFIESTO.sha256) && for s in CONFIG_VIRTIO_MMIO CONFIG_VIRTIO_BLK CONFIG_VIRTIO_NET CONFIG_VIRTIO_CONSOLE CONFIG_HW_RANDOM_VIRTIO CONFIG_FW_CFG_SYSFS CONFIG_EXT4_FS CONFIG_DEVTMPFS_MOUNT CONFIG_USER_NS CONFIG_SECCOMP_FILTER; do grep -qx \"$s=y\" guest/kernel.config || exit 1; done && test \"$(stat -c %a guest/guest-root.raw)\" = 444 && jq -e '.kernel_version and .kernel_tarball_sha256 and .rootfs_origen==\"opensuperficies-browser-arm64:1.0.0\" and .init_estatico==true' guest/PROCEDENCIA.json"
contrast:  "T=$(mktemp -d) && sed 's/^CONFIG_VIRTIO_BLK=y$/# CONFIG_VIRTIO_BLK is not set/' guest/kernel.config > $T/kernel.config && grep -qx 'CONFIG_VIRTIO_BLK=y' $T/kernel.config; r=$?; rm -rf $T; exit $r"
mutator:   "a kernel config without the virtio block driver built in must fail the required-symbol check"
trace:     [OBJ-19, OBJ-11]
why:       "The only missing piece of the MicroVM is the guest; building it inside a Docker builder pinned to A725 cores needs no root, reuses the already-trusted v1 browser filesystem, and pins kernel version and tarball hash in PROCEDENCIA.json instead of assuming them."
```

`guest/` holds `Image`, `guest-root.raw`, `kernel.config`, `srf-guest-init.bin`, `MANIFIESTO.sha256` and `PROCEDENCIA.json`; it is outside the checkpoint roots because its own manifest covers it. The builder container runs with `--cpuset-cpus=0-4,10-14`; kernel tarball download through the builder is OQ-3.

---

## Q8 · TURN JOURNAL SCHEMA AND ATOMIC APPEND CONTRACT <!-- Q:PROTOCOLO -->

| box | value |
|---|---|
| `diario` | `LOG-CAMPANA.md` (JSON lines; turns 1–61 belong to v1 [MEASURED]) |
| `esquema_del_turno` | `newton-campana-turn/v1` |
| `instrumento` | `scripts/ng/campana.sh turno PAYLOAD_JSON` — derives `turno` and `ts`, never typed |
| `una_linea_por_turno` | one `O_APPEND` write of ≤ 4096 bytes followed by `fsync`, under `flock` |
| `turno_contiguo` | `T(k) = T(k−1) + 1`, verified by `campana.sh auditar` |
| `quien_apenda` | `opus5-metaorquestador` (v3.5, A-30); `antigravity2-constructor` only while a human factory window is in use |
| `quien_adjudica` | `opus5-metaorquestador` (the turn line cites its Plaza verdict id in `veredicto_ref`) |
| `veredicto` | `CONFORME` ⟺ `rc = 0 ∧ contraste_rc ≠ 0`; `rc = 0 ∧ contraste_rc = 0` ⇒ `ORACULO_MUERTO`; else `DISCONFORME` — enforced by the instrument |
| `tipos` | `UNIDAD` (default), `BARRERA_OLA`, `AUTORIZACION_OPERADOR`, `FIRMA_OPERADOR`, `SELLO` |

Mandatory keys for `UNIDAD`: `plan_id, ejecutor, unidad, ola, oraculo, rc, contraste, contraste_rc, veredicto, veredicto_ref, checkpoint, commit, idempotency_key`. For other types: `plan_id, ejecutor, detalle`. `commit` is `sin-git-hasta-el-sello`. `idempotency_key` is `U-NN-<attempt>-<checkpoint>`.

Oversized evidence goes to `evidencia/v2/uNN/`; the journal carries paths and hashes only.

Execution loop (v3.5, A-28..A-34): the autonomous worker factory of `PROTOCOLO-PLAZA-VIVO-NEXTGEN.md` §9 prevails over §8 wherever they differ; §8 stays normative for anything a human window still executes.

Execution loop (v3.4, A-21..A-25): wave-batched construction, per-wave verification, oracle pre-flight and DAG-ready dispatch are normative in `PROTOCOLO-PLAZA-VIVO-NEXTGEN.md` §8, which prevails over §4, §5.2–§5.3 and the CW/VW rows of §6 of that document.

---

## Q9 · VIGILANT SENTINEL RULES <!-- Q:AUTONOMO -->

| observer | reads | with | emits | NEVER |
|---|---|---|---|---|
| `vigia-pasivo` | `/proc` inside the cage, `ia.slice/srf-*/cgroup.events`, `ss`, `docker ps`, `LOG-CAMPANA.md`, Plaza streams, both `PARADA.txt` | `scripts/ng/campana.sh estado` and `auditar` | its report to stdout | spawns, kills, writes a campaign artifact, writes a cgroup file, connects to `srfd.sock` or `sbd` |

Prohibition set: `fork/clone/posix_spawn` of anything but the read-only instrument; `kill`, `killpg`, `cgroup.kill`; any write to `LOG-CAMPANA.md`, `evidencia/**`, `src/**`, `cmd/**`, `cockpit/**`, `PARADA.txt`, Plaza `*.jsonl`.

Escalation is performed by another instrument: the sentinel's report is read by `opus5-metaorquestador`, who alone may emit a `bloqueos.jsonl` line, a repair order or a wave-barrier verdict; only the operator writes `PARADA.txt`.

Decision rule:

```jsonl
{"si":"campana.sh parada rc != 0","entonces":"no mutation; read-only only"}
{"si":"quarantine or V-gate red","entonces":"stop the unit, no retry, bloqueos line, escalate"}
{"si":"rc == 6","entonces":"seal EN_DUDA, never retry, escalate to operator"}
{"si":"rc == 7","entonces":"operator takeover via Xpra recycling, never evade"}
{"si":"rc == 126","entonces":"containment violated: stop the wave, residues census, escalate"}
{"si":"memory slack < M_sob","entonces":"deny admission, never evict live capsules"}
{"si":"metaorchestrator context > umbral_de_relevo","entonces":"drain and hand over (Q11)"}
```

---

## Q10 · JOURNAL SPECIFICATION, CHECKPOINT AND RESUMPTION <!-- Q:PARADA -->

| what | value |
|---|---|
| `senal_de_parada` | repository `PARADA.txt` **and** Plaza `PARADA.txt`; effective `LIBRE` only when both read `LIBRE` [MEASURED: both `LIBRE 2026-09-16T10:43:29+02:00`] |
| `si falta` | read as `PARADA` |
| `quien lo escribe` | `operador-humano` only |
| `quien lo mira` | every agent before every mutation; every wave barrier |

### Ledger set (one writer per file)

| file | writer | append instrument |
|---|---|---|
| `LOG-CAMPANA.md` | `antigravity2-constructor` (master window) | `campana.sh turno` |
| Plaza `opus.jsonl` | `opus5-metaorquestador` | `campana.sh apendar opus …` |
| Plaza `bloqueos.jsonl` | `opus5-metaorquestador` | `campana.sh apendar bloqueos …` |
| Plaza `antigravity.jsonl` | `antigravity2-constructor` | `campana.sh apendar antigravity …` |
| Plaza `verificador.jsonl` | `antigravity2-verificador` | `campana.sh apendar verificador …` |
| Plaza `fable.jsonl` | none (reserve) | — |
| Plaza `ESTADO-CAMPANA-OPUS.md` | `opus5-metaorquestador` | whole-file rewrite (dashboard, not a ledger) |

Plaza line shape (derived by `apendar.py`): `{"v":1,"ts","id":"<slug>-<n>","from":"<slug>","type":<act>,"payload":{…}}`; acts are the closed set `claim, refute, evidence, question, answer, vote, handoff, verdict, ack, open`. Event names (`ORDEN_DE_TRABAJO`, `PARTE_UNIDAD`, …) live in `payload.evento`. The full protocol is `PROTOCOLO-PLAZA-VIVO-NEXTGEN.md`.

### Checkpoint and resumption

- `checkpoint`: `scripts/ng/campana.sh checkpoint` output (value + exact command) taken when each unit closes.
- `snapshot`: `tar --sort=name --mtime=@0 --owner=0 --group=0 -cf _cas/checkpoints/<checkpoint>.tar <existing checkpoint roots>` taken by the master window after each `CONFORME`.
- `rollback`: restoring a snapshot deletes later files; it requires an `AUTORIZACION_OPERADOR` journal line first.
- `reanudar_desde`: the first unit in `pendiente` whose dependencies are all `CONFORME` in the journal.
- `deduplicacion`: a unit whose `idempotency_key` is `CONFORME` is not relaunched.

---

## Q11 · ADAPTER CONTRACT REFERENCE AND HANDOVER <!-- Q:ADAPTADOR -->

| box | value |
|---|---|
| `adaptador` | `adaptador/ADAPTADOR-ENTORNO-CAMPANA.json` |
| `version` | `2.1.0` (v2.0.0 archived, sha `390e93cd…`) |
| `adaptador_sha256` | bound in `SELLO-FASE-0-NEXTGEN.json`; a mismatch blocks instantiation (C3) |
| `perfil` | `obrero`; commands are never wrapped in a nested `newton jaula` |
| `entorno` | Linux aarch64 6.17.0-1018-nvidia · GB10 10×X925 + 10×A725 · 124,609 MiB · Newton 3.9.1 `78d3c092…` · Go 1.26.4 · Node 24.14.0 · Wails 2.12.0 · QEMU 8.2.2 · Xpra host 3.1.5 · Docker 29.2.1 [MEASURED] |
| `politica_de_aprobacion` | paid queries, catalog tier-2 registration, `git init`, rollback, modprobe/udev, Fable activation |
| `politica_de_evidencia` | `evidencia/v2/uNN/` + `.sha256` for every file |

Handover when the metaorchestrator crosses `umbral_de_relevo` (700,000): stop admitting, let running windows finish, write the handover, exit. At `tope_duro` (850,000): write an INCOMPLETE handover and exit.

| N | travels | value |
|---|---|---|
| `N1` | plan and hash | `PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md` v3.5 + sha from the seal |
| `N2` | last checkpoint and last contiguous turn | `campana.sh estado` output |
| `N3` | pending queue | units in `pendiente`, ordered by wave |
| `N4` | live executors | capsule slots, sibling cgroups, construction windows still open |
| `N5` | open decisions | Q13 open questions OQ-1…OQ-4 plus any `bloqueos.jsonl` line without resolution |
| `N6` | next concrete action | the exact next order or command |

⛔ The recipient signs plan identity, checkpoint, last turn and assumed authority with an `ack` line before issuing any order.

---

## Q12 · ACCEPTANCE GATE MATRIX <!-- Q:VERIFICACION -->

`gates_totales = 37`. Each gate re-runs at certification (U-23) with its literal evidence command and a mutant that must fail.

| id | gate | unit | primary evidence | mutant contrast |
|---|---|---|---|---|
| `B-01` | headless zero-CGO; static daemon | U-15/U-23 | `CGO_ENABLED=0 go build ./... && CGO_ENABLED=0 go build -trimpath -o bin/ ./cmd/... && file bin/srfd \| grep -q 'statically linked'` (wave barriers and U-23 only) | a cgo import outside `cockpit/` breaks the build |
| `B-02` | MPSC wait-free, zero allocation | U-00 | `grep -qE 'BenchmarkMPSCPush-[0-9]+[[:space:]].*[[:space:]]0 B/op[[:space:]]+0 allocs/op' evidencia/v2/u00/mpsc-bench.txt` | `-tags mutante_r21` |
| `B-03` | capsule born in a sibling cgroup, `populated 0` after kill | U-00 | `jq -e '.nacido_en_hermano and .populated_final==0' evidencia/v2/u00/cgtest.json` | birth under the command cage returns `EBUSY` |
| `B-04` | port plan | U-01 | `bin/srf-puertos par --slot 0 --json` → 10020/9220 | `-tags mutante_formula_v1` |
| `B-05` | slot exclusivity rc 69 | U-01 | `jq -e '.segundo_rc==69' evidencia/v2/u01/reserva.json` | single-holder test |
| `B-06` | 14 doors enumerated | U-02 | `jq -e '(.puertas\|length)==14' evidencia/v2/u02/puertas.json` | 13-door build |
| `B-07` | poisoned witness red | U-02 | contrast of U-02 | clean container |
| `B-08` | `:1` normalized diff 0 | U-02 | `wc -l < evidencia/v2/u02/display1.diff` = 0 | raw `xwininfo` diff |
| `B-09` | active window intact | U-02 | `scripts/ng/display1-normalizar.sh foco` | window injected on `:1` |
| `B-10` | spawn mediation; no docker CLI | U-00/U-03 | INV-7 census = 0 and `go test -run TestLanzadorRechazaDocker ./src/kernelbook/lanzador/` | a direct `exec.Command` in `src/` |
| `B-11` | exec hijack demux | U-03 | `go test -run TestExecHijackCabecera ./src/dockerapi/` | `-tags mutante_demux` |
| `B-12` | flush before dispatch | U-04 | `bin/srf-wal-verify --orden` | reordered fixture |
| `B-13` | ≤ 1 dispatch per key | U-04 | `bin/srf-wal-verify --claves` | `doble-envio.jsonl` |
| `B-14` | RC table complete | U-04 | `jq -e 'length==10' evidencia/v2/u04/rcmap.json` | row 8 removed |
| `B-15` | 24-capsule admission arithmetic | U-05 | `jq -e '.admitidas==24' evidencia/v2/u05/sim-80400.json` | `-tags mutante_sin_gobernador` |
| `B-16` | live memory source | U-05 | `jq -e '.origen_mem=="/proc/meminfo"' evidencia/v2/u05/vivo.json` | constant source |
| `B-17` | anti-evasion census 0 | U-06 | INV-6 | temp executable with a forbidden token |
| `B-18` | census excludes markdown, no literal pattern | U-06 | `jq -e '.ficheros_md_escaneados==0 and .patron_literal_en_arbol==0'` | whole-tree scan |
| `B-19` | fencing epoch rejects zombie write | U-07 | `jq -e '.escritura_zombi_rechazada' evidencia/v2/u07/epocas.json` | `-tags mutante_sin_epoca` |
| `B-20` | Chromium loopback-only | U-08 | no `0.0.0.0:9222` inside `srf-ng-0` | `--remote-debugging-address=0.0.0.0` |
| `B-21` | relay is sole, authenticated ingress | U-08 | bearer request → Protocol 1.3, URL rewritten | unauthenticated request |
| `B-22` | hot switch keeps Chromium PID | U-09 | P0 = P1 = P2 | `-tags mutante_reinicio_total` |
| `B-23` | hot switch < 800 ms | U-09 | `jq -e '.ms<800'` on both switch files | full restart |
| `B-24` | zero orphans after 50 sessions | U-10 | `jq -e '.huerfanos==0 and .zombis==0' evidencia/v2/u10/huerfanos.json` | `-tags mutante_sin_cgroup_kill` |
| `B-25` | truncated chip resolved by aria-label | U-11 | `jq -e '.gates.attach' evidencia/v2/u11/aria.json` | chip without aria/title |
| `B-26` | challenge halts at rc 7, no dispatch | U-11 | `jq -e '.rc==7 and .despachos==0' evidencia/v2/u11/desafio.json` | clean fixture |
| `B-27` | frozen v1 set intact | U-11/all | `scripts/ng/campana.sh linea-base` | one byte changed in a copy |
| `B-28` | harvest clean and unique | U-12 | `jq -e '.fuentes_unicas==.fuentes_total' evidencia/v2/u12/cosecha.json` | `-tags mutante_sin_limpieza` |
| `B-29` | desktop private bus; host bus unreachable | U-13 | `evidencia/v2/u13/bus.txt` non-empty | host bus mounted |
| `B-30` | MicroVM boots unprivileged; V-A…V-I green; guest Xpra on loopback | U-14 | `jq -e '.verde' evidencia/v2/u14/vgates.json` and `arranque.json` | `-tags mutante_restrict_off` |
| `B-31` | cockpit geometry, CLS 0, one GL context, p95 ≤ 16.6 ms, 0 unmounts, DOM renderer, AAA | U-18…U-21 | `node scripts/ng/medir-cockpit.mjs --json` + the four unit files | `--envolver-if`, `--sin-arranque-sincrono`, degraded tokens |
| `B-32` | cold seal re-verifies | U-23 | `find evidencia/v2 -name '*.sha256' -execdir sha256sum -c --quiet {} +` | one appended byte |
| `B-33` | guest image immutable, pinned, built-ins present | U-24 | `(cd guest && sha256sum -c MANIFIESTO.sha256)` + required symbols | config without `CONFIG_VIRTIO_BLK=y` |
| `B-34` | complete mediation at the daemon | U-15 | socket mode 600; `jq -e '.ajenos==0' evidencia/v2/u15/mediacion.json` | effective PARADA refuses with rc 3 |
| `B-35` | recording artifacts at `t0`; ambiguous target fails closed | U-16 | `jq -e '.artefactos_en_t0==4' evidencia/v2/u16/sesion.json` | tie fixture |
| `B-36` | PBX extension bound to `<pid, starttime>` | U-17 | `jq -e '.extension>=300' evidencia/v2/u17/registro.json` | recycled PID identity |
| `B-37` | canonical exit-code table and catalog resolution | U-22 | ≥ 11 code rows including 126; census lists the domain | v1 guide |

Frontend evidence scope (DEC-18): B-31 is measured in Playwright Chromium 1.58.0 headless; a `FIRMA_OPERADOR` journal line records the operator's smoke check of the real Wails/WebKitGTK window at 1280×1064 before the seal.

---

## Q13 · RISKS, LIMITS AND UNVERIFIED <!-- Q:LIMITES -->

| id | risk | unit | control | residual |
|---|---|---|---|---|
| `RISK-1` | guest kernel fails to boot on X925 KVM | U-24/U-14 | required-symbol gate, `console=hvc0`, QMP status polling, `panic=1` | one repair attempt per unit; fallback kernel version recorded in `PROCEDENCIA.json` |
| `RISK-2` | WebKitGTK context loss / DMA-BUF on NVIDIA | U-18 | one context; full restore path; `$XDG_SESSION_TYPE` and `/dev/dri` probed first | one frame of recompilation |
| `RISK-3` | resize storms | U-19/U-20 | rAF `fitLocal`, 150 ms remote debounce, latest-wins queue | brief scaling artefact |
| `RISK-4` | a paid query dispatched twice | U-04/U-11 | external records never redone; `D(k) ≤ 1 + R(k)` verified | one charge may be lost, never doubled |
| `RISK-5` | Turnstile blocks a flow | U-11 | rc 7, no retry, operator takeover | human needed by design |
| `RISK-6` | CPU saturation during U-24 kernel build and wave-0 tests | U-24 | builder pinned to A725 via `--cpuset-cpus`; X925 left to tests | longer build |
| `RISK-7` | `sbd` CLI contract drifts | U-17 | `sbd version` recorded; contract tests on recorded outputs | re-run U-17 on drift |
| `RISK-8` | Playwright Chromium diverges from WebKitGTK | U-18…U-21 | operator smoke line; single-context rule is engine-independent | visual differences caught late |
| `RISK-9` | available memory drops below the 24-capsule threshold | U-05/U-15 | admission denies; never evicts | fewer concurrent capsules |
| `RISK-10` | four parallel construction windows overload the operator | protocol | K is an upper bound; the operator may serialize any wave | slower waves |
| `RISK-11` | OpenFresnel clapperboard defaults to `:1` in its constructor | U-16 | recording test on nested `:150`; `display_host_tocado` must be false | `desfase_ms` may be null on the nested display |
| `RISK-12` | guest root image is large (v1 image 1.12 GB [MEASURED]) | U-24 | raw base 0444 + per-capsule qcow2 overlay | disk footprint per base ~1.2 GB [TARGET] |

### UNVERIFIED — declared, not invented

| item | status |
|---|---|
| Guest kernel version and tarball | **AUSENTE — chosen and pinned by U-24** in `guest/PROCEDENCIA.json` |
| Guest boot time, input-to-photon latency, 25 ms P99 | **UNMEASURED**; the research itself refuses to guarantee them [CITED `INVESTIGACION` §3] |
| Xpra 3.1.3 behaviour inside the guest over user-net | **UNMEASURED** until U-14 |
| WebKitGTK rendering of the cockpit | **operator smoke check** only (DEC-18) |
| MPSC latency on this silicon | **CONFLICTING in corpus**, re-measured by U-00 |
| `opensuperficies-desktop-arm64` image | **TARGET**, built by U-13 |

### Open questions for the operator (non-blocking for wave 0 except OQ-3 for U-24)

| id | question |
|---|---|
| `OQ-1` | `xrandr` reports EDID physical size 1200×340 mm (a 32:9 shape) while the X screen runs 3840×2160; the operator declares a 16:9 panel. Layout uses logical pixels either way; is the panel scaling anisotropically? |
| `OQ-2` | Should `catalog_domain_registry.json` (outside this repository) add `guias/ng/GUIA-*.md` and the root plan/spec to the `opensuperficies` books? |
| `OQ-3` | May U-24 download a kernel.org longterm tarball through its Docker builder (network egress from the builder container)? |
| `OQ-4` | Is Fable 5.1 to stay in reserve for the whole campaign? |

### Corpus refutations carried forward

| id | refuted | reality [MEASURED] |
|---|---|---|
| `R-22` | SUB_13 `plantilla_sha256 d9c702a4…` | `ce6c91b6…` |
| `R-23` | SUB_13 bridge guide `488a0e82…` | `0633f050…` |
| `R-24` | SUB_13 `arquitectura_sha256 2f99ca40…` for the v2 sealed architecture | `072e0afc…`; `2f99ca40…` is the v1 FASE 0 source plan (`contexto/SELLO-FASE-0.json`) |
| `R-25` | SUB_13 dossier `40fef3a1…` | `1828137a…` |
| `R-26` | Newton 3.7.0 | 3.9.1; binary sha now `78d3c092…` |
| `R-27` | `qemu-system-aarch64` absent | 8.2.2 present |
| `R-28` | `/dev/vhost-vsock` usable | EACCES, module unloaded |
| `R-29` | GB10 = "20 Neoverse-V2 cores" (envelope, INVESTIGACION header, pack:enrich v1) | 10 × Cortex-X925 `0xd85` + 10 × Cortex-A725 `0xd87` |
| `R-30` | `coder/websocket` MIT | ISC (`LICENSE.txt`) |
| `R-31` | canvas 1280×1024 / 1280×2088 "multiple of 16" fitting a 1271 px DOM | 1280 > 1271; 2088 = 16 × 130.5 → 1264×1024 / 1264×2080 |
| `R-32` | SUB_15 nodes `VYUKOV-2010-WAIT-FREE-MPSC-INVARIANT`, `LAMPORT-1998-FENCING-EPOCH-LEASE-INVARIANT` | absent from `papers_ikg_fts` (450 blocks) |
| `R-33` | `sbd` exposes a UDS with magic `0x5342` | `sbd` v1.0.0 is CLI-only; no socket string in its source |
| `R-34` | SUB_10 conference acts `propose, concede, commit, delegate, inquire` | `sbd` `PlazaBook.go` and `apendar.py` share the closed set `open, claim, refute, evidence, question, answer, vote, handoff, verdict, ack` |

---

*Plan v3.1 emitted by Claude Opus 5 after a cold FASE 0 audit; amended to v3.2 on 2026-09-17 (BLQ-NG-01, operator authorization opus-22) to v3.3 the same day (A-20, BLQ-NG-04, operator authorization OQ-7) to v3.4 (A-21..A-27, wave-batched execution) and to v3.5 (A-28..A-34, autonomous worker factory). Every coordinate is traced to a sealed artifact or to a host measurement taken 2026-09-16. What is not on disk is declared AUSENTE — no inventar.*
