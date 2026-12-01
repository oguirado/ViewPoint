<!-- PROTOCOLO: OpenFresnel Plaza live loop for OpenSuperficies Next-Gen · v1.2 -->
<!-- author: Claude Opus 5 · 2026-09-16 · amended 2026-09-17 (§8, PLAN v3.4 A-21..A-26; §9, PLAN v3.5 A-28..A-34) · bound to PLAN v3.5 and ADAPTADOR v2.1.0 -->

# PLAZA LIVE PROTOCOL · OPENSUPERFICIES NEXT-GEN

Single source for: actors and channels, Plaza payload schemas, envelope skeletons, the turn loop, the wave schedule, the wave barrier, and failure paths. Both system prompts point here.

**§9 (plan v3.5, autonomous worker factory) is normative for every task opened after SELLO_FASE_0 rev 7 and prevails over §4 and §8.** §8 stays normative for anything a human Antigravity window executes.

**§8 (plan v3.4) is normative from wave 1 on and for every attempt opened after SELLO_FASE_0 rev 6.** It replaces §4, §5.2–§5.3 and the CW/VW rows of §6. Sections 1–7 are kept verbatim for audit of what was executed up to U-00 attempt 2.

## 1. Actors, channels, pulses

| code | actor | where it runs | reads | writes |
|---|---|---|---|---|
| **MO** | `opus5-metaorquestador` | Claude Desktop → Code tab, working directory `/home/OPERATOR/Documentos/OpenSuperficies` | whole repository, whole room | `opus.jsonl`, `bloqueos.jsonl`, `ESTADO-CAMPANA-OPUS.md`, `prompts/PROMPT_CONSTRUCCION_U<NN>[_R<k>].xml`, `prompts/PROMPT_REPARACION_U<NN>_R<k>.xml` |
| **FO** | `antigravity2-constructor`, master window | Antigravity 2 | room, plan, journal | `antigravity.jsonl`, `prompts/PROMPT_ARRANQUE_VENTANA_CONSTRUCTOR_U<NN>[_R<k>].xml`, `prompts/PROMPT_VERIFICACION_U<NN>[_R<k>].xml`, `LOG-CAMPANA.md` (only via `campana.sh turno`), `_cas/checkpoints/` |
| **CW** | `antigravity2-constructor`, construction window, one per unit attempt | Antigravity 2 + Gemini 3.8 Flash subagents | its launch envelope and the files it names | the unit's `writes`, `evidencia/v2/u<nn>/`, one `PARTE_UNIDAD` line in `antigravity.jsonl` |
| **VW** | `antigravity2-verificador`, verification window | Antigravity 2, a window distinct from CW | its verification envelope | `evidencia/v2/u<nn>/verificacion/`, one line in `verificador.jsonl` |
| **OP** | `operador-humano` | physical terminal, clipboard | everything | both `PARADA.txt`; literal authorizations typed into FO |

Room: `/home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/` (alias `sala-opensuperficies-v2`).
Instruments: `/home/OPERATOR/Documentos/OpenSuperficies/scripts/ng/campana.sh` (subcommands `parada`, `linea-base`, `checkpoint`, `residuos`, `apendar`, `turno`, `sidecar`, `estado`, `auditar`, `verificar-sello`) and `scripts/ng/verificar-plan.py`.

**Pulses.** Agents do not poll. The operator relays with one word:

| operator types | to | effect |
|---|---|---|
| `PULSE` | MO or FO | read the room from the last id you acted on, act on everything new, report in ≤ 10 lines |
| `PULSE U-NN` | MO or FO | same, restricted to one unit |
| `STATUS` | MO or FO | run `campana.sh estado` and summarize, no writes |
| `HALT` | anyone | stop after the current atomic write; the operator then writes `PARADA` |

## 2. Plaza line contract

Every line is produced by `scripts/ng/campana.sh apendar <slug> <act> <payload.json>`, which enforces the closed act set, ≤ 4096 bytes per line, id derivation and a room-wide lock. Hand-written lines are forbidden. Keep payloads ≤ 3,600 bytes; put anything larger in a file and cite `path` + `sha256`.

Common payload keys (all events): `evento`, `plan_id` (`opensuperficies-nextgen`), `emisor` (executor id), `unidad` (when applicable), `intento` (1, 2 or 3), `refs` (list of prior line ids this line answers).

| evento | act | slug | writer | extra required keys |
|---|---|---|---|---|
| `CAMPANA_DECLARADA` | `open` | `opus` | MO | `plan_sha256`, `sello_sha256`, `adaptador_sha256`, `turno_siguiente`, `ola_actual` |
| `ACEPTACION_RELEVO` | `ack` | `opus` | MO | `plan_sha256`, `checkpoint`, `ultimo_turno`, `autoridad` |
| `ORDEN_DE_TRABAJO` | `handoff` | `opus` | MO | `ola`, `sobre`, `sobre_sha256`, `sobre_tok_o200k`, `techo_prompt_unidad` (12000), `autor`, `verificador`, `aprobador`, `precondiciones` (list), `slot` (if any) |
| `ORDEN_RECIBIDA` | `ack` | `antigravity` | FO | `ventana`, `ventana_sha256`, `ventana_tok_o200k` |
| `ORDEN_RECHAZADA` | `refute` | `antigravity` | FO | `causa`, `evidencia` |
| `PARTE_UNIDAD` | `evidence` | `antigravity` | CW | `oraculo_rc`, `contraste_rc`, `evidencia_dir`, `sidecars_ok`, `residuos_rc`, `linea_base_rc`, `checkpoint`, `ficheros_escritos` (count), `fuera_de_writes` (must be 0), `subagentes` (list) |
| `VERIFICACION_SOLICITADA` | `handoff` | `antigravity` | FO | `sobre_verificacion`, `sobre_verificacion_sha256`, `parte_ref` |
| `VERIFICACION_INDEPENDIENTE` | `evidence` | `verificador` | VW | `oraculo_rc`, `contraste_rc`, `evidencia_dir`, `sidecars_ok`, `stdout_sha256` (oracle, contrast) |
| `VEREDICTO_UNIDAD` | `verdict` | `opus` | MO | `veredicto` (`CONFORME`/`DISCONFORME`/`ORACULO_MUERTO`), `rc`, `contraste_rc`, `hallazgos` (list), `gates` (list of `B-nn` satisfied) |
| `TURNO_REGISTRADO` | `ack` | `antigravity` | FO | `turno`, `veredicto_ref`, `snapshot` |
| `BARRERA_OLA` | `verdict` | `opus` | MO | `ola`, `verde` (bool), `invariantes` (map id→rc), `checkpoint` |
| `ORDEN_REPARACION` | `handoff` | `opus` | MO | same as `ORDEN_DE_TRABAJO` plus `hallazgos_ref` |
| `BLOQUEO` | `claim` | `bloqueos` | MO | `id` (`BLQ-NG-<nn>`), `estado` (`ABIERTO`/`PARCIAL`/`RESUELTO`), `causa`, `evidencia` |
| `PREGUNTA_OPERADOR` | `question` | `opus` or `antigravity` | MO or FO | `pregunta`, `opciones`, `bloquea` (list of units) |
| `RESPUESTA_OPERADOR` | `answer` | `opus` | MO | `pregunta_ref`, `literal` (operator words, verbatim), `glosa_en` |
| `SELLO_FASE_0` | `verdict` | `opus` | strategist | `sello_sha256`, `plan_sha256`, `checkpoint`; the highest id supersedes earlier ones |
| `HANDOVER_METAORQUESTADOR` | `handoff` | `opus` | MO | `N1`…`N6` per PLAN Q11 |

Language: the operator writes Spanish; every agent reasons and writes English; only `<operator_summary_es>` is Spanish; operator literals are quoted verbatim with an English `glosa_en`.

Operator answers and authorizations are **journal lines**. If the operator answers inside MO, MO records `RESPUESTA_OPERADOR` and FO transcribes it on its next pulse; if the operator answers inside FO, FO transcribes directly. FO appends `{"tipo":"AUTORIZACION_OPERADOR","plan_id":…,"ejecutor":"antigravity2-constructor","detalle":"<operator literal, verbatim>","pregunta_ref":"opus-<n>"}` with `campana.sh turno` only after the operator types the literal into FO.

## 3. Envelope skeletons

All envelopes are pure `.xml`, English, immutable once written, sealed with `campana.sh sidecar`, and referenced by sha256. A corrected envelope is a new file with suffix `_R<k>`. Each must measure ≤ 12,000 tokens with `newton-verbo tok`.

### 3.1 `PROMPT_CONSTRUCCION_U<NN>.xml` (MO)

```xml
<?xml version="1.0" encoding="UTF-8"?>
<construction_envelope unit="U-NN" attempt="1" plan_id="opensuperficies-nextgen" plan_version="3.1">
  <provenance plan_sha256="…" seal_sha256="…" adapter_sha256="…" emitted_by="opus5-metaorquestador" turn_next="…"/>
  <unit_contract><![CDATA[ …the 13-field YAML block of U-NN copied verbatim from PLAN Q7… ]]></unit_contract>
  <dependencies_conforme>…U-ids with their VEREDICTO_UNIDAD line ids…</dependencies_conforme>
  <context_packs>…pack refs with paths and sha256…</context_packs>
  <invariants_to_preserve>…INV ids with literal oracles from PLAN Q4…</invariants_to_preserve>
  <gates>…B-nn ids from PLAN Q12 with their evidence command…</gates>
  <host_facts>…only the rows of pack:enrich §5 this unit needs…</host_facts>
  <preconditions>campana.sh parada rc 0; campana.sh residuos rc 0; …unit-specific…</preconditions>
  <deliverable>PARTE_UNIDAD payload per PROTOCOLO §2; evidence under evidencia/v2/uNN/ with sidecars</deliverable>
  <prohibitions>…unit-specific plus the standing set…</prohibitions>
  <anchor>This work order is bounded to the files named above and to measurements taken on this host.</anchor>
</construction_envelope>
```

### 3.2 `PROMPT_ARRANQUE_VENTANA_CONSTRUCTOR_U<NN>.xml` (FO)

```xml
<?xml version="1.0" encoding="UTF-8"?>
<construction_window_launch unit="U-NN" attempt="1">
  <identity>You are antigravity2-constructor, construction window for U-NN. English only.</identity>
  <first_actions><![CDATA[
cd /home/OPERATOR/Documentos/OpenSuperficies
sha256sum -c <(echo "<sobre_sha256>  /home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/prompts/PROMPT_CONSTRUCCION_U<NN>.xml")
scripts/ng/campana.sh parada && scripts/ng/campana.sh residuos && scripts/ng/campana.sh linea-base
  ]]></first_actions>
  <read_then_obey>/home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/prompts/PROMPT_CONSTRUCCION_U<NN>.xml</read_then_obey>
  <subagents>
    <subagent role="Implementer" model="flash">writes only the paths in the unit's writes list</subagent>
    <subagent role="Runner" model="flash">runs oracle then contrast with bash -o pipefail -c, tee to evidencia/v2/uNN/, records both rc; never edits sources</subagent>
    <subagent role="Auditor" model="flash">checks writes-scope, sidecars, INV list, residues, checkpoint; never appends to the journal</subagent>
  </subagents>
  <cage_rules>Commands already run inside the Newton cage; never nest `newton jaula`. Foreground only; a single test invocation ≤ 60 s unless the unit oracle states otherwise; unit wall clock ≤ 1800 s.</cage_rules>
  <closing><![CDATA[
scripts/ng/campana.sh sidecar evidencia/v2/uNN/*
scripts/ng/campana.sh residuos
scripts/ng/campana.sh checkpoint > evidencia/v2/uNN/checkpoint.json && scripts/ng/campana.sh sidecar evidencia/v2/uNN/checkpoint.json
# write the PARTE_UNIDAD payload to evidencia/v2/uNN/parte.json, seal it, then:
scripts/ng/campana.sh sidecar evidencia/v2/uNN/parte.json
scripts/ng/campana.sh apendar antigravity evidence evidencia/v2/uNN/parte.json
  ]]></closing>
  <stop>After the PARTE_UNIDAD line is written, print one summary line for the operator and stop. Do not adjudicate. Do not start another unit.</stop>
</construction_window_launch>
```

### 3.3 `PROMPT_VERIFICACION_U<NN>.xml` (FO)

Same identity block with `antigravity2-verificador`; `first_actions` identical; body: re-run the literal oracle and contrast from a fresh shell into `evidencia/v2/uNN/verificacion/`, compute `stdout_sha256`, sidecar, append `VERIFICACION_INDEPENDIENTE` to `verificador`; editing any source file is forbidden; stop.

### 3.4 `PROMPT_REPARACION_U<NN>_R<k>.xml` (MO)

`construction_envelope` with `attempt="k+1"`, plus `<findings>` (each finding: evidence path, what failed, the minimal correction) and `<unchanged>` (paths that must not change). Oracle and contrast are the plan's, unchanged. Maximum two repairs per unit (`reintentos_max_unidad = 2`).

## 4. The per-unit loop

```
 MO                         ROOM                       FO                      CW / VW                  OP
 │ 1 ORDEN_DE_TRABAJO ─────▶│                          │                        │                       │
 │   + PROMPT_CONSTRUCCION  │                          │                        │                       │
 │                          │◀──────── 2 PULSE ────────┼────────────────────────┼───────────────────────│
 │                          │─────────▶ reads order    │                        │                       │
 │                          │◀─ 3 ORDEN_RECIBIDA ──────│ writes PROMPT_ARRANQUE │                       │
 │                          │                          │── 4 shows copy cmd ───────────────────────────▶│
 │                          │                          │                        │◀── 5 pastes into new ─│
 │                          │                          │                        │    Antigravity window  │
 │                          │◀─ 6 PARTE_UNIDAD ────────┼────────────────────────│ CW builds, oracle,    │
 │                          │                          │                        │ contrast, sidecars    │
 │                          │◀──────── 7 PULSE ────────┼────────────────────────┼───────────────────────│
 │                          │◀─ 8 VERIFICACION_SOLICITADA (+ PROMPT_VERIFICACION)                      │
 │                          │                          │── 9 shows copy cmd ───────────────────────────▶│
 │                          │◀─ 10 VERIFICACION_INDEPENDIENTE ──────────────────│ VW re-runs            │
 │◀──────── 11 PULSE ───────┼──────────────────────────┼────────────────────────┼───────────────────────│
 │ 12 audits evidence       │                          │                        │                       │
 │ 13 VEREDICTO_UNIDAD ────▶│                          │                        │                       │
 │                          │◀──────── 14 PULSE ───────┼────────────────────────┼───────────────────────│
 │                          │◀─ 15 TURNO_REGISTRADO ───│ campana.sh turno;      │                       │
 │                          │                          │ snapshot               │                       │
```

| step | who | exact action | success condition |
|---|---|---|---|
| 1 | MO | `campana.sh parada` rc 0 → write `PROMPT_CONSTRUCCION_U<NN>.xml`, `newton-verbo tok` ≤ 12000, sidecar → `apendar opus handoff` (`ORDEN_DE_TRABAJO`) → rewrite `ESTADO-CAMPANA-OPUS.md` | line id `opus-<n>` printed |
| 2 | OP | types `PULSE` in FO | — |
| 3 | FO | verify order: envelope sha, dependencies `CONFORME` in journal, resources disjoint from any open attempt, preconditions met → write launch envelope, tok ≤ 12000, sidecar → `apendar antigravity ack` (`ORDEN_RECIBIDA`); otherwise `ORDEN_RECHAZADA` with cause | line id `antigravity-<n>` |
| 4 | FO | prints exactly: `xclip -selection clipboard < /home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/prompts/PROMPT_ARRANQUE_VENTANA_CONSTRUCTOR_U<NN>.xml` | — |
| 5 | OP | opens a new Antigravity 2 window in the repository and pastes | — |
| 6 | CW | executes, then `apendar antigravity evidence` (`PARTE_UNIDAD`), prints one line, stops | `fuera_de_writes == 0`, sidecars OK |
| 7 | OP | `PULSE` in FO | — |
| 8 | FO | writes the verification envelope, sidecar → `apendar antigravity handoff` (`VERIFICACION_SOLICITADA`) → prints the `xclip` command | — |
| 9–10 | OP → VW | new window, paste; VW re-runs and appends to `verificador` | both rc recorded |
| 11 | OP | `PULSE` in MO | — |
| 12 | MO | read-only audit: envelope and evidence sidecars (`sha256sum -c`), CW and VW rc agree, stdout content matches the claims, `fuera_de_writes == 0`, `campana.sh linea-base`, `residuos`, `auditar`, unit INV list | — |
| 13 | MO | `apendar opus verdict` (`VEREDICTO_UNIDAD`); on `DISCONFORME` also `ORDEN_REPARACION` + repair envelope, and a `BLOQUEO` line when the cause is outside the unit | — |
| 14 | OP | `PULSE` in FO | — |
| 15 | FO | `campana.sh turno` with the verdict (`veredicto_ref` = the MO line id); on `CONFORME` take the snapshot `_cas/checkpoints/<checkpoint>.tar`; `apendar antigravity ack` (`TURNO_REGISTRADO`) | journal turn printed |

Adjudication rule applied by MO: `CONFORME` only when CW and VW both report oracle rc 0 and contrast rc ≠ 0, the stdout hashes of the oracle are consistent with the claimed JSON values, and every precondition and invariant re-checks green. Any disagreement between CW and VW is `DISCONFORME` with a finding. `rc = 0` with contrast `rc = 0` is `ORACULO_MUERTO`.

## 5. Wave 0 execution (U-00, U-01, U-02, U-24)

### 5.1 Bootstrap (MO, once, before any order)

```bash
cd /home/OPERATOR/Documentos/OpenSuperficies
scripts/ng/campana.sh verificar-sello
scripts/ng/verificar-plan.py PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md
scripts/ng/campana.sh estado
scripts/ng/campana.sh auditar
```

Then: `ACEPTACION_RELEVO` (`ack`) and `CAMPANA_DECLARADA` (`open`) on `opus`, and a fresh `ESTADO-CAMPANA-OPUS.md`.

### 5.2 Orders

| unit | slot / resources | preconditions beyond the standard set | recommended dispatch |
|---|---|---|---|
| U-00 | `go.mod` writer | proxy.golang.org reachable | **first**, alone |
| U-01 | none | U-00 `ORDEN_RECIBIDA` exists (not required to be `CONFORME`) | in parallel with U-02 after U-00 is dispatched |
| U-02 | slot 79 probes, `:1` | v1 image `opensuperficies-browser-arm64:1.0.0` present | in parallel with U-01 |
| U-24 | A725 build, `guest/` | journal line `AUTORIZACION_OPERADOR` answering OQ-3 (kernel tarball download in the builder) | after the operator answers OQ-3 |

K = 4 is an upper bound. The recommended operator load is at most two construction windows plus one verification window at a time.

MO emits all four `ORDEN_DE_TRABAJO` lines in the bootstrap turn; for U-24 it also emits `PREGUNTA_OPERADOR` (OQ-3) and lists `AUTORIZACION_OPERADOR OQ-3` in `precondiciones`. FO refuses U-24 (`ORDEN_RECHAZADA`, cause `precondicion_pendiente`) until that journal line exists, then accepts it on a later `PULSE U-24`.

### 5.3 Wave-0 barrier (MO)

After four `CONFORME` verdicts and four `TURNO_REGISTRADO` acks:

```bash
scripts/ng/campana.sh parada && scripts/ng/campana.sh linea-base && scripts/ng/campana.sh residuos && scripts/ng/campana.sh auditar
scripts/ng/display1-normalizar.sh diff | wc -l          # 0   (INV-1, from U-02)
scripts/ng/display1-normalizar.sh foco                   # rc 0 (INV-2)
grep -rIilE 'st[e]alth|webdrive[r]|fingerprin[t]|undetecte[d]' $(ls -d src cmd cockpit scripts docker motor 2>/dev/null) | grep -v node_modules | wc -l   # 0 (INV-6)
grep -rnE 'exec\.Command|os\.StartProcess|syscall\.(ForkExec|Exec)\(' --include=*.go src cmd | grep -v '^src/kernelbook/lanzador/' | grep -v '_test\.go:' | wc -l   # 0 (INV-7)
bin/srf-cgtest --json | jq -e '.populated_final==0'       # INV-13
find evidencia/v2 -name '*.sha256' -execdir sha256sum -c --quiet {} +   # INV-14
CGO_ENABLED=0 go build ./...                              # B-01 headless, whole tree (barrier only)
(cd guest && sha256sum -c --quiet MANIFIESTO.sha256)      # B-33
scripts/ng/campana.sh checkpoint
```

All green → `BARRERA_OLA` verdict (`verde: true`) on `opus`; FO appends a `BARRERA_OLA` journal line; MO emits wave-1 orders (U-03, U-04, U-05, U-06). Any red → `verde: false`, a `BLOQUEO` line, and no wave-1 order.

## 6. Failure paths

| situation | who detects | action |
|---|---|---|
| `campana.sh parada` rc 3 | anyone | no mutation; MO and FO answer every pulse with state only |
| envelope sha mismatch | FO or CW | `ORDEN_RECHAZADA` cause `sobre_alterado`; MO re-emits `_R<k>` |
| a write outside `writes` | CW Auditor / MO | `DISCONFORME`; the stray file is listed in `hallazgos`; removal only through a repair order |
| oracle rc ≠ 0 | CW / VW | report as is; MO `DISCONFORME` + repair (max 2) |
| contrast rc = 0 | CW / VW | MO `ORACULO_MUERTO`; repair targets the contrast or the implementation, never the plan's oracle |
| CW and VW disagree | MO | `DISCONFORME`, finding `instrumentos_discrepan`, repair |
| rc 6 inside a unit | CW | stop; MO seals `EN_DUDA`, `BLOQUEO`, `PREGUNTA_OPERADOR`; never retried |
| rc 7 | CW | stop; operator takeover through Xpra recycling; never evaded |
| rc 126 or residues after a unit | CW / MO | stop the wave; `BLOQUEO`; operator decides cleanup |
| third failed attempt | MO | `DISCONFORME` terminal, `BLOQUEO` `ABIERTO`, plan amendment required before any retry |
| MO context > 700,000 tokens | MO | handover per PLAN Q11; a new MO session starts with the same system prompt and `ACEPTACION_RELEVO` |
| journal or room audit red | anyone | stop; `campana.sh auditar` output is quoted to the operator verbatim |

## 7. Operator cheat sheet

```bash
# see the last lines of every stream
tail -n 3 /home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/*.jsonl
# full state in one line
/home/OPERATOR/Documentos/OpenSuperficies/scripts/ng/campana.sh estado
# copy an envelope that FO announced
xclip -selection clipboard < /home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/prompts/<ENVELOPE>.xml
# emergency brake (both files)
printf 'PARADA %s\n' "$(date -Is)" | tee /home/OPERATOR/Documentos/OpenSuperficies/PARADA.txt > /home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/PARADA.txt
# release
printf 'LIBRE %s\n' "$(date -Is)" | tee /home/OPERATOR/Documentos/OpenSuperficies/PARADA.txt > /home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/PARADA.txt
```

---

## 8. Wave-batched loop (PLAN v3.4 · A-21 … A-26) — normative

### 8.1 What changed and what did not

| | §4 (waves 0, superseded) | §8 (from now on) |
|---|---|---|
| construction | one window per unit attempt | **one window per wave**, one Gemini subagent team per unit, `writes` disjoint by G5 |
| verification | one window per unit attempt | **one window per wave**, before the barrier |
| dispatch | whole wave after the previous barrier | **DAG-ready**: as soon as every dependency is `CONFORME` in the journal |
| oracle trust | executed for the first time by the construction window | **pre-flight** by the strategist before any order of the wave |
| instrument defect | blocker + operator question + full re-seal + attempt consumed | `ENMIENDA_INSTRUMENTO` + chat approval; attempt not consumed; re-seal at the barrier |
| unchanged | verdict rule `rc = 0 ∧ contraste_rc ≠ 0`, `ORACULO_MUERTO`, invariants, residues, sidecars, one journal line per unit, three attempts for code defects, `PARADA` | idem |

### 8.2 New and changed Plaza payloads

| evento | act | slug | writer | required keys |
|---|---|---|---|---|
| `PREVUELO_OLA` | `evidence` | `opus` | strategist | `ola`, `unidades`, `informe` (path), `informe_sha256`, `ok`, `hallazgos` (count), `plan_sha256` |
| `ORDEN_OLA` | `handoff` | `opus` | MO | `ola`, `unidades`, `sobre`, `sobre_sha256`, `sobre_tok_o200k` (≤ 24000), `tok_por_unidad` (map, each ≤ 12000), `autor`, `verificador`, `aprobador`, `precondiciones` (must list `PREVUELO_OLA` id), `prevuelo_ref` |
| `PARTE_UNIDAD` | `evidence` | `antigravity` | CW | unchanged, plus `ola` and `ventana` (the shared window id) |
| `VERIFICACION_OLA` | `evidence` | `verificador` | VW | `ola`, `unidades`, per unit `{oraculo_rc, contraste_rc, stdout_sha256, evidencia_dir}`, `discrepancias` (list of unit ids) |
| `ENMIENDA_INSTRUMENTO` | `claim` | `opus` | MO | `unidad`, `campo` (`oracle`/`contrast`), `literal_anterior`, `literal_nuevo`, `clase` (must be `instrumento`), `autorizacion` (operator literal, verbatim), `prevuelo_ref` |

`ORDEN_DE_TRABAJO` and `ORDEN_REPARACION` stay valid for a single dispatchable unit (a repair, or a DAG-ready unit alone).

### 8.3 The loop

| step | who | action | success condition |
|---|---|---|---|
| 1 | strategist | `python3 -B scripts/ng/prevuelo-oraculos.py --ola N --stubs contexto/prevuelo/ola-N.stubs.json --salida <room>/evidencia/PREVUELO-OLA-N.json`, sidecar, `apendar opus evidence` (`PREVUELO_OLA`) | rc 0; any finding is fixed as an amendment before orders |
| 2 | MO | `campana.sh parada` rc 0; list the dispatchable units (deps `CONFORME`, resources free); write one wave envelope; sidecar; `apendar opus handoff` (`ORDEN_OLA`) | `prevuelo_ref` green and current `plan_sha256` |
| 3 | FO | verify envelope sha, preconditions, G5 disjointness; write one launch envelope; `apendar antigravity ack` (`ORDEN_RECIBIDA`, key `unidades`); print one `xclip` line | — |
| 4 | OP | opens **one** Antigravity 2 window and pastes | — |
| 5 | CW | one subagent team per unit: build, oracle, contrast, sidecars; append one `PARTE_UNIDAD` per unit as each finishes; stop | per unit `fuera_de_writes == 0` |
| 6 | MO | per unit: read-only audit of evidence, sidecars, `linea-base`, `residuos`, `auditar` → `VEREDICTO_UNIDAD`; `DISCONFORME` only for a defect in the unit's own code or scope | — |
| 7 | FO | one `campana.sh turno` line per unit, snapshot on `CONFORME`, `TURNO_REGISTRADO` | journal contiguous |
| 8 | MO → OP → VW | when every unit of the wave has a `CONFORME` verdict: one verification envelope for the wave; the operator opens one window; VW re-runs every oracle and contrast literally into `evidencia/v2/uNN/verificacion/` and appends `VERIFICACION_OLA` | rc per unit recorded |
| 9 | MO | discrepancy against the construction rc: **one** re-run in the same verification window. If it persists, the unit reopens (`DISCONFORME`, repair). Otherwise the barrier set of §5.3 plus the invariants of every `CONFORME` unit → `BARRERA_OLA` | green = every unit agrees |
| 10 | strategist | fold every `ENMIENDA_INSTRUMENTO` of the wave into the plan ledger, re-seal FASE 0 once, `SELLO_FASE_0` | `verificar-plan` `fallos []` |

Steps 1–2 of the next wave may start as soon as the dependencies allow (A-25); the barrier of the previous wave is an audit gate, not a dispatch gate. A unit whose wave has no green `PREVUELO_OLA` is never dispatched.

### 8.4 Instrument amendment (A-24)

An `ENMIENDA_INSTRUMENTO` is admissible only when the change is mechanical: shell semantics (`pipefail`, SIGPIPE, `grep -c` returning 1 on a zero count), whitespace or quoting, a path or an evidence file, an exit-code plumbing detail. It may never change what is measured, a threshold, the mutant, or the invariant. Anything else is a plan amendment through the strategist, as before. The operator authorization is quoted verbatim in `autorizacion`; FO also journals it as `AUTORIZACION_OPERADOR`.

### 8.5 Operator load

One construction window and, later, one verification window per wave. `K = 4` stays the concurrency ceiling inside the construction window (one subagent team per unit).

---

## 9. Autonomous worker factory (PLAN v3.5 · A-28 … A-34) — normative

**Precedence.** §9 prevails over §4 and §8 wherever they differ. §8 stays normative for anything a human Antigravity window still executes. Everything in §9 runs inside the Newton cage; `PARADA.txt` (both files) still stops everything, and the operator is still sovereign.

### 9.1 Roles

| code | actor | model | may write |
|---|---|---|---|
| MO | `opus5-metaorquestador` | Claude Opus 5 (Claude Code) | `opus.jsonl`, `bloqueos.jsonl`, `ESTADO-CAMPANA-OPUS.md`, envelopes under the room `prompts/`, `LOG-CAMPANA.md` via `campana.sh turno`, `_estado/` |
| BW | builder worker, one per task | Gemini 3.8 Flash High (`agy-obrero` cage) or DeepSeek V4.1 Flash on alternating tasks | only the unit's `writes` and `evidencia/v2/uNN/` |
| AW | auditor worker, one per task | the other family (never the builder's process) | only `evidencia/v2/uNN/auditoria/` |
| SA | Claude subagent (Opus or Sonnet) | spawned by the MO for adversarial audit | nothing; it returns a verdict to the MO |
| RP | `antigravity2-constructor` | Antigravity 2 | `antigravity.jsonl` (`INFORME_PROGRESO` only); read-only on the repository |
| OP | `operador-humano` | — | both `PARADA.txt`; decisions |

Everyone reasons, writes and answers in **English only** (operator mandate 2026-09-17).

### 9.2 The only admitted launcher

```bash
scripts/ng/obrero.sh gemini   --unidad U-NN --sobre <envelope> --salida _estado/obreros/<id>.json [--tope-s 1800] [--rol constructor|auditor]
scripts/ng/obrero.sh deepseek --encargo <task.txt> --salida _estado/obreros/<id>.json [--permiso sintesis|lectura|newton] [--esquema <schema>] [--unidad U-NN]
scripts/ng/obrero.sh enjambre --encargos <tasks.txt>|--dir-encargos <dir> --dir _estado/obreros/<batch> [--k 6] [--permiso lectura]
scripts/ng/obrero.sh gate     --dir _estado/obreros/<batch> [--n <expected>]
scripts/ng/obrero.sh estado   --dir _estado/obreros/<batch>
```

The instrument refuses to run under `PARADA`, clamps DeepSeek concurrency to 6 (A-31) and appends one line per launch to `_estado/obreros/registro.jsonl`. The MO never types a raw model command and never reads a worker's full output: it reads the receipt printed by the instrument, then `obrero.sh estado` or `gate`, then at most one field of the worker JSON.

### 9.3 The task loop (one unit attempt = one task)

| step | who | action | success condition |
|---|---|---|---|
| 1 | MO | `campana.sh parada`, `estado`; confirm the unit is dispatchable (deps `CONFORME`, green `PREVUELO_OLA`, resources free) | rc 0 |
| 2 | MO | write the task envelope (Q7 block verbatim, oracle, contrast, `writes` allowlist, evidence rules, English-only rule, "never work around the instrument") ≤ 12,000 tok, sidecar; append `ORDEN_TAREA` | envelope sha recorded |
| 3 | MO | dispatch BW with `obrero.sh`; role assignment by A-29 alternation | receipt `ok: true` |
| 4 | MO | dispatch AW on the same task with the auditor envelope: re-run oracle and contrast from a fresh shell into `evidencia/v2/uNN/auditoria/`, verify sidecars, compare `writes` against what changed, look for forged or worked-around evidence | receipt `ok: true` |
| 5 | MO | `obrero.sh gate` / `estado` over both receipts; on any disagreement, or whenever the evidence claims a pass it cannot prove, spawn a Claude subagent (SA) for an adversarial audit | — |
| 6 | MO | `VEREDICTO_UNIDAD`, then `campana.sh turno` (the MO is the journal writer), then update `ESTADO-CAMPANA-OPUS.md` | journal contiguous |
| 7 | MO | `DISCONFORME` within budget → repair task (new attempt, same loop). Instrument-only defect → `ENMIENDA_INSTRUMENTO` (A-24), attempt not consumed | ≤ 3 attempts per code defect |
| 8 | MO | when every unit of the wave is `CONFORME`: wave verification batch (one worker per unit, `--k 6`), then the barrier set of §5.3 → `BARRERA_OLA`; the strategist folds instrument amendments and re-seals once | barrier green |

Tasks of different units run concurrently whenever their `writes` and `resources` are disjoint (G5) and their dependencies are `CONFORME` (A-25). Gemini builders are uncapped in number; DeepSeek batches never exceed 6.

### 9.4 Delegation rules for the MO (A-30)

| the MO needs | it dispatches | it never |
|---|---|---|
| a file path, a symbol, a corpus fact | DeepSeek worker (`--permiso lectura`, schema-bound answer) | greps the tree itself |
| a repository-wide search or a long log read | Gemini worker returning a summary under a schema | reads the log itself |
| "is this evidence genuine?" | Claude subagent (Opus for U-00-class evidence, Sonnet for routine) | decides from the raw stdout it has not read |
| a synthesis of several receipts | DeepSeek batch + `gate` | pastes the receipts into its own context |

### 9.5 Decision policy (A-32)

| class | examples | action |
|---|---|---|
| CRITICAL | containment or quarantine red, rc 6 / 7 / 126, residues, evidence that looks forged or evasive, third failed attempt, semantic plan amendment, new module or license, paid or network-downloading action, deleting or overwriting evidence, `git init`, seal or invariant change, anything under `politica_de_aprobacion` | stop dispatching, append `DECISION_CRITICA` (`question`, `opus`) with options and a recommendation, notify the operator, wait |
| NON-CRITICAL | envelope wording, worker retry after a transient failure, dispatch order, instrument-only oracle fix, naming, evidence file layout, which model audits next | append `DECISION_REGISTRADA` (`claim`, `opus`) with options, reason and the option taken — the recommended one — and continue without waiting |

### 9.6 New Plaza payloads

| evento | act | slug | writer | required keys |
|---|---|---|---|---|
| `ORDEN_TAREA` | `handoff` | `opus` | MO | `unidad`, `intento`, `sobre`, `sobre_sha256`, `constructor` (model), `auditor` (model), `alternancia` (`normal`/`forzada_gemini`), `tope_s` |
| `PARTE_OBRERO` | `evidence` | `opus` | MO (from the BW receipt) | `unidad`, `intento`, `rol`, `modelo`, `rc`, `segundos`, `tokens`, `oraculo_rc`, `contraste_rc`, `evidencia_dir`, `fuera_de_writes` |
| `AUDITORIA_OBRERO` | `evidence` | `opus` | MO (from the AW receipt) | `unidad`, `intento`, `modelo`, `oraculo_rc`, `contraste_rc`, `sidecars_ok`, `discrepancias`, `sospecha_forja` (bool) |
| `DECISION_REGISTRADA` | `claim` | `opus` | MO | `asunto`, `opciones`, `elegida`, `motivo`, `reversible` (bool) |
| `DECISION_CRITICA` | `question` | `opus` | MO | `asunto`, `opciones`, `recomendada`, `bloquea`, `evidencia` |
| `INFORME_PROGRESO` | `evidence` | `antigravity` | RP | `ola`, `unidades` (status map), `ultimo_turno`, `tareas_abiertas`, `siguiente_accion`, `preguntas_abiertas` |

`VEREDICTO_UNIDAD`, `BARRERA_OLA`, `BLOQUEO`, `SELLO_FASE_0`, `PREVUELO_OLA` and `ENMIENDA_INSTRUMENTO` keep their v3.4 shape.

### 9.8 Exhausted attempts: re-specify, never re-run (PLAN A-37)

A unit that has used its three attempts is never given a fourth against the same contract. The MO appends `DECISION_CRITICA` as before, and the answer is one of:

| path | when | who |
|---|---|---|
| re-specification | the blocking defects are outside what the oracle can measure (the failures converged on everything the oracle could see) | strategist amends the Q7 contract so each defect becomes a fixture, an assertion or a structural check; the budget resets **once**; the MO then dispatches attempt 1 of the new contract with an adversarial audit from the first attempt |
| split | the re-specified contract also fails, or the unit turns out to hold two properties that cannot be verified together | strategist, as a plan amendment; the DAG changes and the seal is re-issued |
| escalation | the design itself is wrong | operator |

The re-specification is recorded in the plan ledger, not in the room alone. An MO that asks for "one more attempt, same contract" is answered with this section.

### 9.9 Research before repair (PLAN A-38)

From the second failure of a unit on, the MO opens a research task before writing the repair envelope:

```bash
scripts/ng/investigar.sh estado
scripts/ng/investigar.sh consulta --unidad U-NN --tema '<question in English>' --contexto <evidence file> --salida _estado/investigacion/<id>.json
scripts/ng/investigar.sh registrar --salida _estado/investigacion/<id>.json --resumen '<finding>' --fuentes '<url,url>'   # when the engine was the MO itself
```

**Plan A-42: research is expected, not rationed.** Perplexity is authorized without limit through the campaign capsule (`scripts/perplex-box.sh consultar perplexity '<question>'`), a query is never a critical decision and never waits for the operator, and the MO researches at the first sign of a failure that is not obvious — not only after a second failure. When research shows the plan or the product could be more robust, more secure or more maintainable, the MO appends `MEJORA_PROPUESTA` and keeps working.

With `PPLX_API_KEY` exported the instrument queries the HTTP API as a fallback and returns citations; `SRF_TOPE_CONSULTAS` defaults to 0, meaning no cap. Without a key it writes a `PENDIENTE` task that the MO answers with its own `WebSearch` and `WebFetch`, with the `deepwiki` MCP for the semantics of a pinned library, and with the local corpus. The finding is appended as `INVESTIGACION` (`evidence`, `opus`) and quoted in the repair envelope. Research is never a critical decision and never waits for the operator.

### 9.10 Autonomous completion (PLAN A-54 … A-57) — normative

The metaorchestrator takes the campaign to U-23 without waking anyone.

| before every dispatch | what you append |
|---|---|
| preconditions probe (A-44) | `SONDA_PRECONDICIONES` |
| falsifiability probe (A-55): each assertion shown to fail today, or the observation that makes it falsifiable named | `SONDA_FALSABILIDAD` |
| if either probe proves the contract unsatisfiable or tautological | `ENMIENDA_CONTRATO` + re-seal, then dispatch (A-54) |

`ENMIENDA_CONTRATO` is void unless all five hold: stricter or merely satisfiable, never weaker · no invariant, gate, mutant or contrast removed or relaxed · no change to scope, objectives, `writes` or dependencies · no CONFORME unit's source touched · `verificar-plan.py` green and the seal re-issued in the same turn.

Dispatch saturates the DAG (A-56): every dependency-ready unit with disjoint `writes` and `resources` runs concurrently; Gemini builders are uncapped, DeepSeek batches stay at six.

Stop only for (A-57): containment or quarantine red · rc 6 / 7 / 126 · residues you cannot clear · evidence that looks forged · a last attempt failed against a contract you had proven falsifiable · a change of scope or objectives · money · destructive host operations · `PARADA`. Everything else: decide, record `DECISION_REGISTRADA`, continue.

At U-23: certify, seal, and write the operator a closing dossier — what was built, every gate with its evidence, every open debt with its owner, and the residue census at zero.

### 9.7 What never relaxes

`PARADA` is fail-closed · one journal line per unit, contiguous · `rc = 0 ∧ contraste_rc ≠ 0` for `CONFORME` · contrast must fail on the witness before the work (`ORACULO_MUERTO`) · sidecars for every evidence file · zero residues after a unit · writes confined to the unit's allowlist · no worker ever edits the plan, the seal, the protocol or another unit's files · a worker that cannot pass an oracle as written stops and reports, and never works around the instrument.
