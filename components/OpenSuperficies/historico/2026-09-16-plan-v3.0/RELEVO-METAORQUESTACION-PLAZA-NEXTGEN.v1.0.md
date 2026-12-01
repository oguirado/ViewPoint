<!-- RELEVO: OPUS 5 -> FABLE 5.1 -> ANTIGRAVITY 2 -->
<!-- autor: Claude Opus 5 -->
<!-- fecha: 2026-09-16 -->

# OPERATIONAL HANDOVER · CLAUDE OPUS 5 → CLAUDE FABLE 5.1 → ANTIGRAVITY 2

## 1. Role partition

| Attribute | Claude Opus 5 | Claude Fable 5.1 | Antigravity 2 (Gemini 3.8 Flash High) | Human Operator |
|---|---|---|---|---|
| Role | Campaign Strategist / Plan Designer | Metaorchestrator & Gate Auditor (`BUILDER_A`) | Physical Construction Factory (`WORKER`) | Sovereign Director |
| Runtime | Claude Code CLI inside the Newton cage | Claude Code CLI (`claude -p`) / web | Antigravity 2 IDE / `agy` CLI in the cage | physical terminal |
| Context | 1,000,000 tok [CITED] | 1,000,000 tok [CITED] | 1,000,000 tok [CITED] | unbounded |
| Host shell | plan emission and read-only measurement | **none** | direct, under `newton jaula --perfil obrero` | unrestricted |
| Filesystem mutation | plan and spec artifacts only | Plaza directives only | direct RW in workspace and Plaza | unrestricted |
| Forbidden | writing implementation code | running commands on the host | altering the DAG or skipping a contrast | generating envelopes by hand |
| Plaza stream | `opus.jsonl` | `fable.jsonl` | `antigravity.jsonl` | `PARADA.txt` |

## 2. The Plaza room

Mission target: `~/.openfresnel/plaza/sala-opensuperficies-v2/`.
Host reality: **the room does not exist** [MEASURED 2026-09-16]. 53 rooms are present; the only one of this lineage is `sala-docker-xpra`.

Canonical room for this campaign, to be created by the Operator in FASE 0, with the mission's name recorded as an alias (DEC-12):

```
/home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/
├── opus.jsonl                  # strategy, plan identity, refutations        (writer: opus5-estratega)
├── fable.jsonl                 # ORDEN_DE_TRABAJO, gate verdicts, repairs    (writer: fable51-auditor)
├── antigravity.jsonl           # PARTE_UNIDAD, evidence, checkpoints         (writer: antigravity2-constructor)
├── bloqueos.jsonl              # blocker ledger, append-only transitions     (writer: fable51-auditor)
├── ESTADO-CAMPANA-OPUS.md      # human-readable dashboard
├── PARADA.txt                  # physical brake                              (writer: operador-humano)
├── prompts/                    # immutable XML envelopes, one per unit
│   ├── PROMPT_CONSTRUCCION_U00.xml
│   ├── PROMPT_ARRANQUE_VENTANA_CONSTRUCTOR_U00.xml
│   └── …
└── evidencia/                  # stdout captures, mutant witnesses
    ├── u00/ … u23/
```

One file per writer (OFPW). No agent writes into another agent's stream. Every line is a single `O_APPEND` write of ≤ 4096 bytes, so the kernel guarantees atomicity without a lock.

## 3. Bootstrap sequence (FASE 0, before wave 0)

These six steps are preconditions. None of them is a unit, and none of them may be performed by an agent alone.

| # | Actor | Action | Blocking because |
|---|---|---|---|
| 1 | Operator | `mkdir -p ~/.openfresnel/plaza/sala-opensuperficies-nextgen/{prompts,evidencia}` and touch the six ledger files | agents must never create a room they were not given |
| 2 | Operator | Write `PARADA.txt` containing `LIBRE` plus an ISO-8601 timestamp | the file is ABSENT, and absence is read as `PARADA` [MEASURED] |
| 3 | Operator | Amend and re-seal `adaptador/ADAPTADOR-ENTORNO-CAMPANA.json` with the Q11 amendment events, then record the new sha256 | the plan binds the adapter hash; the v1 hash lacks the Next-Gen roles and toolchain |
| 4 | Antigravity 2 | Emit `contexto/PAQUETE_ENRIQUECIMIENTO_CATALOGOS_OPENSUPERFICIES.md` (Tier M, ≤ 12,000 tok) | `pack:enrich` is AUSENTE and U-22 reads it |
| 5 | Operator (root) | *Optional, unblocks MicroVM:* `modprobe vhost_vsock`, grant `admin` read/write on `/dev/vhost-vsock`, and place a guest kernel plus an Xpra-bearing aarch64 rootfs on disk | Gate M-09 is RED on three independent causes; `sudo` is blocked inside the cage by NoNewPrivs |
| 6 | Fable 5.1 | Verify the four preceding steps, append `campana.declare` to `fable.jsonl`, and emit `ORDEN_DE_TRABAJO` for U-00 | nothing executes without a work order |

If step 5 is skipped the campaign still completes: U-14 ships the MicroVM class complete and denied (`DENY-CLEAN`), which is a declared success state, not a failure.

## 4. The seven-step turn machine

```
S1  Opus emits the Campaign Plan and the Frontend Specification        (done — this handover)
S2  Antigravity pre-distills Tanda 0 and initializes Fable
S3  Fable metaorchestrates unit N: drafts prompts/PROMPT_CONSTRUCCION_U<N>.xml
S4  Operator dispatches the envelope:
      cat ~/.openfresnel/plaza/sala-opensuperficies-nextgen/prompts/PROMPT_ARRANQUE_VENTANA_CONSTRUCTOR_U<N>.xml | xclip -selection clipboard
S5  Antigravity spawns the subagent factory and builds unit N
S6  Antigravity appends PARTE_UNIDAD to antigravity.jsonl with evidence and sidecars
S7  Fable audits the gates
      green & not last  -> S3 with N+1
      green & last      -> seal the campaign
      red               -> emit prompts/PROMPT_REPARACION_U<N>.xml and return to S4
```

## 5. Work-order envelope contract (Fable → Antigravity)

```json
{"ts":"2026-09-17T09:02:11+02:00","emisor":"fable51-auditor","evento":"ORDEN_DE_TRABAJO",
 "plan_id":"opensuperficies-nextgen","unidad":"U-00","ola":0,"turno_previsto":62,
 "sobre":"prompts/PROMPT_CONSTRUCCION_U00.xml","sobre_sha256":"<sha256>","sobre_bytes":0,
 "sobre_tok_o200k":0,
 "ventana":"prompts/PROMPT_ARRANQUE_VENTANA_CONSTRUCTOR_U00.xml","ventana_sha256":"<sha256>",
 "techo_prompt_unidad":12000,
 "autor":"antigravity2-constructor","verificador":"fable51-auditor","aprobador":"operador-humano"}
```

Envelope rules:

- `sobre_tok_o200k ≤ 12000` (Gate G3). Measure with `newton-verbo tok`, never estimate.
- `autor ≠ verificador` (Gate G0). The instrument that builds never signs its own verdict.
- Envelopes are pure `.xml`, immutable once written, and referenced by sha256. A corrected envelope is a new file, never an edit.
- Exactly one envelope may be in flight per unit; concurrency is bounded by `k_max_por_ola = 4` and by resource disjointness (Gate G5).

## 6. Evidence contract (Antigravity → Fable)

```json
{"ts":"2026-09-17T10:41:08+02:00","emisor":"antigravity2-constructor","evento":"PARTE_UNIDAD",
 "plan_id":"opensuperficies-nextgen","unidad":"U-00","turno":62,
 "oraculo":"CGO_ENABLED=0 go test -bench BenchmarkMPSCPush -benchmem ./src/kernelbook/...","rc":0,
 "contraste":"go test -run TestMPSCStubNotReenqueued ./src/kernelbook/...","contraste_rc":1,
 "veredicto":"CONFORME","evidencia":["evidencia/v2/u00-mpsc-bench.txt"],
 "sidecars":["evidencia/v2/u00-mpsc-bench.txt.sha256"],
 "checkpoint":"<git sha>","residuos":0}
```

`CONFORME` requires `rc == 0` **and** `contraste_rc != 0`. A green oracle with a green contrast is `ORACULO_MUERTO`: the test does not discriminate, and the unit is not closed.

## 7. Subagent factory discipline (inside Antigravity 2)

| Subagent | Mandate | Must not |
|---|---|---|
| A · Implementer | modify source files, create fixtures and adapters, bounded to the unit's `writes` set | touch any path outside `writes` |
| B · Oracle & Contrast Runner | run the positive oracle and the negative mutant, capture stdout | edit source to make a test pass |
| C · Auditor & Hash | static checks, gate invariants, `.sha256` sidecars | append to the journal |

Execution invariants:

- Everything runs in the inherited Newton cage. **Do not nest `newton jaula`**; a nested call warns `{"aviso":"jaula_heredada"}` and returns rc 126 under `--estricto`.
- Foreground only. A `&` or `nohup` inside a command dies when the command returns; long-lived servers use the harness's background facility.
- Timeouts ≤ 60 s per test invocation [TARGET]; a unit's total wall clock ≤ `timeout_unidad_s = 1800`.
- Zero orphan processes in the host table after every command [MEASURED standard from v1].

## 8. What travels in this handover (N1–N6)

| N | Item | Value |
|---|---|---|
| `N1` | Plan and hash | `PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md` — hash recorded in `opus.jsonl` at delivery |
| `N2` | Checkpoint and last turn | v1 closure checkpoint `d33f69d05ecb7e11c3292f1c26b86aa0b6654b469800308445462c07e261378a`; last contiguous turn **61** [MEASURED]; Next-Gen starts at turn 62 |
| `N3` | Pending queue | 24 units, U-00 … U-23, all `pendiente`; wave 0 is `{U-00, U-01, U-02}` |
| `N4` | Live executors to adopt | none. 0 containers, 0 networks, 0 ports, 0 processes at v1 closure [MEASURED] |
| `N5` | Open decisions | `DEC-7` (MicroVM denial scope) and `DEC-12` (room name) require operator ratification; step 5 of FASE 0 requires root authority |
| `N6` | Re-measured resources and next action | 124,609 MiB RAM total / 80,400 MiB available; Go 1.26.4; Newton 3.9.1 `dentro:true`; QEMU 8.2.2; `vhost_vsock` unloaded [all MEASURED 2026-09-16]. **Next concrete action:** Operator executes FASE 0 steps 1–3, then Fable emits `ORDEN_DE_TRABAJO` for U-00 |

⛔ `aceptacion_del_relevo`: Fable 5.1 signs plan identity, checkpoint, last turn and assumed authority in `fable.jsonl` before issuing the first order.

## 9. Standing prohibitions for both recipients

1. No unit begins while `PARADA.txt` is absent or reads `PARADA`.
2. No paid query, git commit, catalog mutation or `modprobe` without explicit operator approval.
3. `rc 6` (`RC_AMBIGUO`) is never retried. `rc 7` (`RC_HUMANO`) is never evaded.
4. A MicroVM workload is never degraded to Docker, including on explicit request.
5. `motor/` and `scripts/` stay byte-identical; the Go rewrite lives under `src/`.
6. Every quantitative claim in any Plaza line carries `[MEASURED]`, `[CITED]` or `[TARGET]`. A host measurement overrides any cited document, including this one.
7. What is not on disk is declared **AUSENTE — no inventar**.
