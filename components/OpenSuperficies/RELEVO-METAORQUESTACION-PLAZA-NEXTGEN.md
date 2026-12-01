<!-- RELEVO: opus5-estratega -> opus5-metaorquestador -> antigravity2-constructor · v1.1 -->
<!-- author: Claude Opus 5 · 2026-09-16 -->
<!-- supersedes: v1.0 sha256 cc272747aa7b77817e0d13c47b10439b40ce97d361ccd8631e274ceb86a20ea2 (roles changed by operator ratification) -->

# OPERATIONAL HANDOVER · STRATEGIST → METAORCHESTRATOR → FACTORY · v1.1

The live turn loop is specified in `PROTOCOLO-PLAZA-VIVO-NEXTGEN.md`. This file records who holds which authority, what FASE 0 closed, and what travels.

## 1. Role partition (operator-ratified 2026-09-16)

| attribute | `opus5-metaorquestador` | `antigravity2-constructor` (master window) | `antigravity2-constructor` (construction window) | `antigravity2-verificador` | `operador-humano` | `fable51-auditor` |
|---|---|---|---|---|---|---|
| model / runtime | Claude Opus 5 in Claude Code (Claude Desktop, Code tab) | Antigravity 2, Gemini 3.8 Flash High | Antigravity 2 window + Gemini Flash subagents | Antigravity 2 window, distinct from the author | human | Claude Fable 5.1 |
| system prompt | `prompts/PROMPT_SISTEMA_METAORQUESTADOR_OPUS5.xml` | `prompts/PROMPT_SISTEMA_FABRICA_ANTIGRAVITY2.xml` | `prompts/PROMPT_ARRANQUE_VENTANA_CONSTRUCTOR_U<NN>.xml` | `prompts/PROMPT_VERIFICACION_U<NN>.xml` | — | — |
| host commands | read-only verification only | read + prompt emission + turn append + snapshots | build, test, oracle, contrast | oracle and contrast re-run only | unrestricted | none |
| writes | Plaza `opus.jsonl`, `bloqueos.jsonl`, `ESTADO-CAMPANA-OPUS.md`, `prompts/PROMPT_CONSTRUCCION_*`, `prompts/PROMPT_REPARACION_*` | Plaza `antigravity.jsonl`, `prompts/PROMPT_ARRANQUE_*`, `prompts/PROMPT_VERIFICACION_*`, `LOG-CAMPANA.md` (via `campana.sh turno`), `_cas/checkpoints/` | the unit's `writes` and `evidencia/v2/uNN/`, Plaza `antigravity.jsonl` | `evidencia/v2/uNN/verificacion/`, Plaza `verificador.jsonl` | both `PARADA.txt`, approvals | nothing (reserve) |
| forbidden | writing code, running builds or tests, adjudicating without evidence | altering the DAG, writing code, adjudicating | touching paths outside `writes`, skipping the contrast, adjudicating | editing sources, adjudicating | — | emitting orders while Opus holds the role |

Room: `/home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/` (alias `sala-opensuperficies-v2`). Every Plaza line goes through `scripts/ng/campana.sh apendar`.

## 2. FASE 0 closure record

| step | owner | state [MEASURED 2026-09-16] |
|---|---|---|
| 1 · room created with ledgers, `prompts/`, `evidencia/`, alias symlink | operator | closed; `verificador.jsonl` added by this audit |
| 2 · `PARADA.txt` = `LIBRE 2026-09-16T10:43:29+02:00` in repository and room | operator | closed; effective state read by `campana.sh parada` |
| 3 · adapter amended and sealed | operator + strategist | v2.0.0 closed at 10:44, then amended to v2.1.0 by this audit (nested-cage invocation, blind 4 g, dual authority, read-only metaorchestrator host access, verifier stream, geometry, MicroVM, CPU map) |
| 4 · `pack:enrich` emitted | Antigravity 2 + strategist | v1 emitted at 10:45 with wrong gate map and unresolvable citations; v2 re-emitted by this audit |
| 5 · root actions for vsock | operator | not needed: superseded by the unprivileged QEMU blueprint (DEC-14) |
| 6 · metaorchestrator verification and first order | `opus5-metaorquestador` | pending — first act of the metaorchestrator session |
| + · FASE 0 instruments (`go.mod`, `LINEA-BASE-V1.sha256`, `campana.sh`, `verificar-plan.py`) and `SELLO-FASE-0-NEXTGEN.json` | strategist | closed by this audit |

## 3. What travels (N1–N6)

| N | item | value |
|---|---|---|
| `N1` | plan and hash | `PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md` v3.1, hash in `SELLO-FASE-0-NEXTGEN.json` |
| `N2` | checkpoint and last turn | FASE 0 checkpoint in the seal; last contiguous turn **61**; next turn **62** |
| `N3` | pending queue | 25 units `pendiente`; wave 0 = `U-00, U-01, U-02, U-24` |
| `N4` | live executors | none; `campana.sh residuos` rc 0 at seal time |
| `N5` | open decisions | OQ-1 panel geometry, OQ-2 catalog globs, OQ-3 kernel download for U-24, OQ-4 Fable reserve |
| `N6` | next concrete action | operator starts the metaorchestrator session with its system prompt; the metaorchestrator runs the bootstrap audit and emits the wave-0 orders |

⛔ The metaorchestrator signs plan identity, checkpoint, last turn and assumed authority with an `ack` line before its first order.

## 4. Standing prohibitions

1. No mutation while `campana.sh parada` returns non-zero.
2. No paid query, `git init`, catalog tier-2 registration, rollback, modprobe/udev, or Fable activation without an operator line.
3. `rc 6` is never retried; `rc 7` is never evaded; `rc 126` stops the wave.
4. A MicroVM workload is never degraded to Docker; MicroVM egress stays off.
5. The 21 files of `contexto/LINEA-BASE-V1.sha256` stay byte-identical.
6. Every quantity carries `[MEASURED]`, `[CITED]` or `[TARGET]`; a host measurement overrides any document, including this one.
7. What is not on disk is declared **AUSENTE — no inventar**.
