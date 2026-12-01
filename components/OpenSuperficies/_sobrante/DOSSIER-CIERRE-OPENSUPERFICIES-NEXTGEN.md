# CLOSING DOSSIER · OpenSuperficies Next-Gen

Campaign `opensuperficies-nextgen` · plan v5.1 (ledger v5.2) · phase-0 seal revision 34 · prepared for the operator by the U-23 builder (doped Sonnet, attempt 2 of 3: the repair round after the DISCONFORME of attempt 1, journal t127), 2026-09-20.

> **Status: REPORT, NOT A CERTIFICATION.** This dossier lists what the disk and the Plaza show. It does not state that the campaign is certified: the metaorchestrator issues the certification after the judge of U-23 and after its own independent re-run of the oracle. Where a fact could not be traced it says `AUSENTE`. A figure is tagged `[CITED <source>]` (quoted from a record), `[TARGET]` (a goal, not a result) or with a MEASURED tag that carries a date and a figure id `Fnn` (read from an instrument or from disk on that date). **Every MEASURED figure is re-derived from the file and the key it names by `evidencia/v2/u23/verificar-cifras.sh`**, which prints OK or FAIL per figure id and fails when the dossier and its source disagree; the builder's run of it is `evidencia/v2/u23/cifras-2.txt`.

## 0. Conventions

- `t<N>` is a turn of `LOG-CAMPANA.md`; `opus-<N>` and `bloqueos-<N>` are Plaza records in `/home/OPERATOR/.openfresnel/plaza/sala-opensuperficies-nextgen/`; paths are relative to `/home/OPERATOR/Documentos/OpenSuperficies`.
- "Cage" is the Newton jail this builder ran in (`$NEWTON_JAULA=1`, profile `obrero`).
- The unit-level verdicts (CONFORME / DISCONFORME) belong to the metaorchestrator; U-23 re-derives what is re-derivable from disk and reports the rest.
- **Run A** is the builder's run of the U-23 oracle in the real tree (`certificacion.json` `.emitido` 2026-09-20T14:05:19Z, pid 85). A later run of `certificar.sh` replaces the per-run captures in `evidencia/v2/u23/` (the previous ones are archived under `_cas/sello/archivo/`, never deleted), so every figure that comes from a capture cites `evidencia/v2/u23/corrida-1-2/`, a stable copy of run A's certificate, gate captures, seal files and raw runs of the catalog piece.

## 1. Where the campaign stands

| item | state | source |
|---|---|---|
| units CONFORME | 24 of 25 (U-00..U-22 and U-24). U-23 is this unit: attempt 1 was DISCONFORME at t127 (Plaza `opus-399`) and consumed (`opus-400`); this dossier belongs to attempt 2, the repair round, which has no verdict yet | `LOG-CAMPANA.md` turns 63 to 127 `[MEASURED 2026-09-20 F01]` |
| journal | 127 turns, contiguous; `campana.sh auditar` rc 0 (`ultimo_turno` 127) | `evidencia/v2/u23/oraculo-2.txt` `[MEASURED 2026-09-20 F02]` |
| barriers | wave 4 `ola4-20260919T150456.json` GREEN, wave 6 `ola6-20260920T064027.json` GREEN (earlier red runs in section 4) | `_estado/barreras/` |
| U-23 oracle (builder run A, attempt 2) | rc 0; contrast rc 1 | `evidencia/v2/u23/oraculo-2.txt`, `contraste-2.txt` `[MEASURED 2026-09-20 F03]` |
| gates re-run cold by `certificar.sh` | 37 of 37 satisfy their plan expectation with every blocking mutant red; modes: 14 `vivo`, 18 `evidencia_sellada`, 5 `mixto` (section 11.2); three of them ran on slot 1 because slot 0 could not start (section 11.3) | `evidencia/v2/u23/corrida-1-2/certificacion.json` `[MEASURED 2026-09-20 F04]` |
| CAS Merkle seal | root `n1:e5d303c8708a22f8d40bfea4d7455d6d4524880366bbdb46ae1f9aa387b24c7f` re-derived three independent ways over 1337 artifacts, 0 hash discrepancies, cold verification rc 0 | `evidencia/v2/u23/corrida-1-2/sello.json` (`.raiz`, `.ficheros`, `.rederivacion`) and `corrida-1-2/certificacion.json` (`.sello.verificacion_en_frio.rc`) `[MEASURED 2026-09-20 F05]` |
| re-runnability and stable seal (repair of H-1, H-2) | in a scratch copy of the tree: run 1 and run 2 gave the same root and a byte-identical `sello.json` and inventory; a falsified byte made the next run read 36 of 37 (B-32) and, once the file was restored, the run after it read 37 of 37 with no manual cleanup and the same root; a run killed with SIGKILL while it ran gate B-18 (about half of the 37) was followed by a run that read 37 of 37 with the same root (section 11.9) | `evidencia/v2/u23/reproducibilidad-2.txt` `[MEASURED 2026-09-20 F06]` |
| frozen v1 set | `campana.sh linea-base` rc 0 (`fallos` 0, `pycache` 0) | `oraculo-2.txt` `[MEASURED 2026-09-20 F07]` |
| residue census | `campana.sh residuos` rc 0, every counter 0 (the operator-declared surface `newton-srf-perplexity` is discounted by `_estado/residuos/declarados.json`) | `oraculo-2.txt` `[MEASURED 2026-09-20 F08]` |
| open debts | DEUDA-01 open, DEUDA-02 AUSENTE, DEUDA-03 not verifiable in the cage, DEUDA-04 open and frozen (section 8) | `corrida-1-2/certificacion.json` `.deudas` `[MEASURED 2026-09-20 F09]` |
| operator-owned open items | BLQ-NG-12 (catalog registration of `guias/ng/`); the F-14 smoke check of the real Wails/WebKitGTK window has no `FIRMA_OPERADOR` line (section 10) | Plaza `opus-390`; `LOG-CAMPANA.md` |

The seal root is a function of stable inputs: a re-run of the oracle over an unchanged tree writes a byte-identical `sello.json` and inventory (section 11.4), so a re-run over an unchanged tree reads the root above.

## 2. The 25 units, their verdict turn and attempts

`Final verdict turn` is the turn of the last CONFORME line of the unit; `Verdict ref` is the Plaza record that carries the verdict. `Attempts` states the MO's own figure where a `MEDIDA_V5` record gives one (Plaza `opus-343`, `opus-383`) and otherwise the `intento` label written on the unit's last journal line (the first turns of U-00, U-01, U-02 and U-24 carry no `intento` and the number is read from the idempotency key). The last column lists every verdict line of the unit (`D` DISCONFORME, `C` CONFORME) by turn.

| unit | wave | title | final verdict turn | verdict ref | attempts | verdict lines |
|---|---|---|---|---|---|---|
| U-00 | 0 | KernelBook L0 | 72 | opus-46 | journal label 3 | 63D, 71D, 72C |
| U-01 | 0 | SrfPlanPuertos | 64 | opus-16 | journal label 1 | 64C |
| U-02 | 0 | Quarantine Oracle, 14 Doors, :1 Normalizer | 69 | opus-24 | journal label 2 | 65D, 69C |
| U-03 | 1 | Pure-Go Docker Engine API Client | 75 | opus-59 | journal label 1 | 75C |
| U-04 | 1 | SrfLibroConsumo | 79 | opus-72 | journal label 3 | 77D, 78D, 79C |
| U-05 | 1 | SrfGobernador | 76 | opus-61 | journal label 1 | 76C |
| U-06 | 1 | Scoped Anti-Evasion Census | 74 | opus-57 | journal label 2 | 73D, 74C |
| U-07 | 2 | SrfArrendador | 86 | opus-122 | journal label 3 | 80D, 84D, 86C |
| U-08 | 2 | BrowserCapsule v2 and CDP Relay | 92 | opus-149 | journal label 4 | 82D, 87C, 90C, 92C |
| U-09 | 3 | Xpra Layer Recycler | 94 | opus-157 | journal label 3 | 91D, 93D, 94C |
| U-10 | 2 | TerminalCapsule | 89 | opus-129 | journal label 3 | 81D, 88D, 89C |
| U-11 | 3 | CDP Engine and Gate Ladder | 104 | opus-234 | journal label 5 | 95D, 96D, 97D, 99D, 104C |
| U-12 | 2 | Harvest Post-Processor and CAS | 85 | opus-118 | journal label 2 | 83D, 85C |
| U-13 | 3 | DesktopCapsule | 105 | opus-240 | journal label 3 | 98D, 103D, 105C |
| U-14 | 3 | MicroVMCapsule (Unprivileged QEMU/KVM) | 109 | opus-267 | journal label 4 | 100D, 106D, 109C |
| U-15 | 4 | SurfaceManager and srfd | 115 | opus-330 | 3 (opus-343: 1 before doping + 2 doped builds) | 111D, 113D, 115C |
| U-16 | 4 | Synchronized Recording Bridge | 117 | opus-340 | 3 (opus-343) | 112D, 114D, 117C |
| U-17 | 4 | OpenSwitchboard PBX Bridge | 110 | opus-285 | journal label 6 | 101D, 102D, 107D, 108D, 110C |
| U-18 | 5 | Cockpit Shell | 119 | opus-355 | 1 consumed, 2 rounds (opus-383) | 116D, 119C |
| U-19 | 6 | Virtualized Multislot Stack | 121 | opus-365 | 1 (opus-383) | 121C |
| U-20 | 6 | Capsule Cards and Hot Switch | 120 | opus-363 | 1 (opus-383) | 120C |
| U-21 | 6 | Terminal Drawer | 124 | opus-380 | 2 (opus-383) | 123D, 124C |
| U-22 | 7 | Guides, Exit-Code Table and Catalog Resolution | 126 | opus-393 | 2 (opus-388, opus-393) | 125D, 126C |
| U-23 | 8 | Certification and Seal | pending (attempt 1: turn 127, DISCONFORME) | opus-399 (attempt 1 DISCONFORME) | 1 consumed (opus-400); attempt 2 is this repair round | 127D |
| U-24 | 0 | MicroVM Guest Image Pipeline | 70 | opus-25 | journal label 2 | 66D, 70C |

Notes on the table.
- The journal's own `veredicto_ref` for U-12 (t85) and for U-14 (t109) reads `opus-117` and `opus-266`; those Plaza records are an auditor report (`AUDITORIA_OBRERO`, U-12) and a handoff (`ORDEN_TAREA`, U-17). The `VEREDICTO_UNIDAD` records that carry the verdicts are `opus-118` and `opus-267`, which the table gives `[CITED opus.jsonl]`.
- U-08 carries three CONFORME lines: attempt 2 (t87) and two follow-up repairs recorded as CONFORME again, the `srf-capsula pid` defect BLQ-NG-06 (t90) and U09-F1 `pgrep -o` (t92), both found by U-09's work (`LOG-CAMPANA.md` t87, t90, t92).
- The `intento` labels of U-14 (last label 4, lines labelled 1 and 2 recorded) and U-17 (last label 6, lines labelled 1 to 4 recorded) skip numbers that no journal line explains: `AUSENTE` for the missing attempts.
- Total verdict lines of the campaign in the journal: 61, of which 35 DISCONFORME and 26 CONFORME `[MEASURED 2026-09-20 F10]` (`LOG-CAMPANA.md` turns 63 to 127; turn 127 is the DISCONFORME of U-23 attempt 1). The plan's baseline before doping was 48 verdicts, 29 DISCONFORME, 19 CONFORME, about 2.5 attempts per unit `[CITED PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md, ledger A16]`.

## 3. Attempts consumed and the frozen metric (A-65)

| record | scope | figure | source |
|---|---|---|---|
| baseline | before doping | 2.5 attempts per unit, 60 percent rejection `[CITED plan A-65]` | plan ledger A16 |
| target | eight open units under doping | 1.3 attempts per unit or fewer `[TARGET]` | plan A-65 |
| `MEDIDA_V5` wave 4 | U-15, U-16 | 2.0 attempts per unit, 50 percent rejection under doping `[CITED opus-343, 2026-09-19]` | Plaza `opus-343` |
| `MEDIDA_V5` wave 6 | U-18, U-19, U-20, U-21 | 1.25 attempts per unit, 1 of 5 doped attempts rejected `[CITED opus-383, 2026-09-20]` | Plaza `opus-383` |
| closing waves consumed | U-18 1 (a second round after a contract defect that did not consume), U-19 1, U-20 1, U-21 2, U-22 2 `[CITED task envelope of U-23, journal t126]`; U-23 1 (attempt 1 DISCONFORME, consumed) `[CITED opus-400]` | | `t119`, `t120`, `t121`, `t124`, `t126`, `t127` |

No `MEDIDA_V5` record covers U-22 (it closed after `opus-383`): `AUSENTE`. No record I found decides the reversal rule of A-65 either way: `AUSENTE`.

## 4. Barrier results

Source: `_estado/barreras/*.json` (rows `INV-*` and the four `B-*` rows the barrier instrument carries). `no_aplicables`: INV-5 (needs a live OCI capsule) and INV-16 (needs a live microVM) in every barrier.

| barrier file | wave | result | red rows and values | checkpoint |
|---|---|---|---|---|
| `ola4-20260919T030048.json` | 4 | RED | INV-6 (rc 1 with count 0: the literal exits 1 under `pipefail` when the count is 0, see BLQ-NG-11), INV-7 read 8, INV-14 rc 1 | `75f36735…d585e` |
| `ola4-20260919T144956.json` | 4 | RED | INV-7 read 8, INV-14 rc 1 | `75f36735…d585e` |
| `ola4-20260919T150152.json` | 4 | RED | INV-7 read 8, INV-14 rc 1 | `75f36735…d585e` |
| `ola4-20260919T150456.json` | 4 | GREEN | none; INV-7 0, INV-7b 7, INV-14 rc 0 | `66b1ea5b…fdf30e` |
| `ola6-20260919T200631.json` | 6 (partial) | GREEN | none; INV-11 and INV-12 present | `7390a8f6…c9b611` |
| `ola6-20260920T064027.json` | 6 | GREEN | none; INV-7 0, INV-7b 7, INV-11 true, INV-12 true, INV-14 rc 0, INV-17 `ultimo_turno` 124 | `6ce3f5e6…7fe81a9` |

`[CITED _estado/barreras/*.json]`, read 2026-09-20. Waves 0 to 3 have no file in `_estado/barreras/`, but their results are in the Plaza as `BARRERA_OLA` records `[CITED opus.jsonl]`: waves 0 and 1 RED in `opus-73` and `opus-74` (2026-09-17) and GREEN in `opus-78` and `opus-79` (seal revision 11); wave 2 GREEN in `opus-130`; wave 3 GREEN in `opus-279` (seal revision 23, with the limitation of U-09 declared in the record). Wave 5 (U-18 alone) has no `BARRERA_OLA` record and no file: `AUSENTE`. The barrier of waves 0 and 1 is also discussed in BLQ-NG-05, Plaza `bloqueos-10` and `bloqueos-11`.

## 5. Amendments, repairs and seal revisions

Authorization for all rows below: the operator's live directives of 2026-09-19 and 2026-09-20 (`PROMPT_SONNET_ORQUESTADOR_CAMPANA_OPENSUPERFICIES.xml` steps 2 and 3; the answer `A` to `DECISION_CRITICA opus-368`), recorded in each Plaza record.

| record | date | class | what changed | evidence in the record | seal revision |
|---|---|---|---|---|---|
| `opus-345` | 2026-09-19 | contract amendment, U-18 writes | `cockpit/go.mod` and `cockpit/go.sum` added to U-18's `writes` (the nested module `wails build` needs); root `go.mod` keeps its sha256 | attempt-1 oracle failed with `Unable to find Wails in go.mod` (`opus-335`); after the change `CGO_ENABLED=0 go build ./...` rc 0 | 32 (plan sha256 `20e264a8…da296`) |
| `opus-346` | 2026-09-19 | contract amendment, INV-7 | INV-7 gains the dated exception for the 7 unmediated calls of `src/displaybook/desktop/desktop.go` (DEUDA-04) and a companion row INV-7b freezing that count at 7 | INV-7 read 8 before (7 in `desktop.go` + `pbx/barge.go:173`), 0 after; INV-7b read 7 | 33 (plan sha256 `8bba13b5…1ec93`) |
| `opus-347` | 2026-09-19 | atomic repair, U-17 | `src/surfacebook/pbx/barge.go`: the SIGSTOP dummy process now comes from `lanzador.Command` instead of a direct `exec.Command` | sha256 before `713e7e61…0569`, after `43545f19…e05593`; `go test` and `go test -race` ok on `pbx`; live barge epoch 1 to 2 | within 33 |
| `opus-348` | 2026-09-19 | evidence repair, U-13 | 10 bare-hash sidecars in `evidencia/v2/u13/` rewritten to the standard `<sha256>  <name>` form after each hash was proved equal to its file; originals kept in `_estado/residuos/sidecars-u13-original/` | `INV14_rc` 0; no evidence file itself modified | none |
| `opus-369` | 2026-09-19 | contract amendment, U-21 and U-18 writes | `cockpit/frontend/package.json` and `package-lock.json` transfer from U-18's `writes` to U-21's (the add-only form was refused by `verificar-plan.py` G1, single writer); `@xterm/xterm` 5.5.0 pinned exact and installed offline | `npm ci --offline` of the new lockfile verified in a scratch copy | 34 (plan sha256 `c31b59f4…38cdc37c`, the sha256 the phase-0 seal carries today) |
| `opus-370` | 2026-09-19 | atomic repair, U-20 | `cockpit/frontend/src/lib/cards/visor.ts`: two comments and the constant `AUTO_OCULTAR_MS = 2000` respelled so that U-18's geometry census (`geometria.test.ts`, which scans every file under `cockpit/frontend/src/`) stops counting them | cross-unit regression found by re-running U-18's oracle after U-20 landed: 95 passed, 1 failed | none |

Blockers of the register, latest state per id (`bloqueos.jsonl` and `opus.jsonl`): BLQ-NG-01 to BLQ-NG-11 RESUELTO (BLQ-NG-09, -10 and -11 on 2026-09-19 by `opus-345..349`; BLQ-NG-11 is the INV-6 exit-code artifact above); **BLQ-NG-12 ABIERTO** (section 6). Journal `t118` (BARRERA wave 4) records seal revisions 32 and 33, and `t122` (ENMIENDA) records revision 34; `campana.sh verificar-sello` on the phase-0 seal reads rc 0 (`evidencia/v2/u23/corrida-1-2/certificacion.json` `.sello_de_fase_0.verificar_sello_rc`) `[MEASURED 2026-09-20 F11]`.

## 6. Operator-owned open item: BLQ-NG-12

Plaza `opus-390` (2026-09-20, unit U-22): OBJ-17 asks for catalog-resolvable guides, but the domain registry's books glob (`catalog_domain_registry.json:227-230`) does not descend into `guias/ng/`, so `guias/ng/GUIA-*.md` and `RUNBOOK-*.md` are not catalog books. Registration is tier-2 and CRITICAL (A-32), owner the operator, outside this repository. After the glob is extended and the catalog index rebuilt the census should read 29 books `[CITED opus-390]`; it reads 26 in the sealed census `evidencia/v2/u22/censo.json` (`.dominios.opensuperficies.libros`) `[MEASURED 2026-09-20 F12]`, which satisfies the clause `>= 25` that U-22's oracle and gate B-37 assert. The item does not block any oracle; it blocks the plan's intent of OBJ-17 until the operator acts.

## 7. Rulings by the metaorchestrator taken AGAINST a judge's recommendation

| unit and attempt | judge's recommendation | MO ruling | grounds recorded | record |
|---|---|---|---|---|
| U-21 attempt 2 | DISCONFORME | CONFORME with hardening carried | the blocking property of attempt 1 is fixed: the real published canvas and webgl addons are refused through every route the tree uses and closed in the same tick through the one route left open (`Terminal.prototype.loadAddon.call` from hostile code: 0 canvases at the first microtask and at the first animation frame); the residual items are hardening (R2-1 guard the prototype, R2-2 watchdog depth) and a test gap (R2-3: mutation OWN1 leaves 58 of 58 green); MO re-run oracle rc 0 (155.3 s), contrast rc 1, `fuera_de_writes` empty, U-18 oracle rc 0 with the drawer in the tree | `opus-380`, findings `opus-381` |
| U-22 attempt 1 | CONFORME with 3 mediums | DISCONFORME | two misleading statements in the operator-facing guides (srf-motor's engine code lives in the JSON `.rc` while its process status is always 0; the cockpit section presents U-19/U-20/U-21 components as shipped though `App.svelte` composes none) and five operator-critical mutants left green by the builder's checker; 83 claims true and the exit-code table matches source | `opus-388`; attempt 2 CONFORME `opus-393` (checker compares 342 citations, 1,401 checks) |

Both rulings are `[CITED]` from the Plaza records; the judges' reports are `evidencia/VEREDICTO-U21-INTENTO-2.json` (sha256 `1954dec6…ed5702`) and `evidencia/VEREDICTO-U22-INTENTO-1.json` (sha256 `01bc9927…9a6892`).

## 8. Debts (DEUDA-01 to DEUDA-04)

Debt registry: plan ledger A16. Status measured by `certificar.sh` and recorded in `evidencia/v2/u23/corrida-1-2/certificacion.json` `.deudas` and `.observaciones_del_entorno` `[MEASURED 2026-09-20 F09]`.

| id | debt | owner | status at U-23 | measured basis |
|---|---|---|---|---|
| DEUDA-01 | `extractClase` must resolve a capsule's class from persisted slot state instead of defaulting to `browser` | owner of `cmd/srf-capsula` | **open** | `cmd/srf-capsula/main.go:57-67`: the function `extractClase` still returns `"browser"` when `--clase` is absent `[MEASURED 2026-09-20 F13]` |
| DEUDA-02 | guest-side Xpra endpoint and guest networking in the MicroVM image | successor unit to U-24 | `AUSENTE` (not scoped by the plan: "when scoped") | nothing to measure |
| DEUDA-03 | U-14's `estado` on the paused path was asserted against a value derived from the same expression (M-A); compare against QEMU answering the certifier directly (A-59) | U-23 certification | **not verified**: a paused guest cannot be started in this cage | `bin/srf-capsula iniciar --clase microvm --slot 3 --pausado --json` fails with `create sibling cgroup srf-ng-3: ... mkdir /sys/fs/srf-ng-3 failed: permission denied` (rc 98 of the probe); the sealed report `evidencia/v2/u14/pausado.json` holds `estado` "paused" and `estado_qmp` "prelaunch", and its `rundir` no longer exists `[MEASURED 2026-09-20 F14]` |
| DEUDA-04 | the 7 unmediated calls of `src/displaybook/desktop/desktop.go` are excepted from INV-7 (dated 2026-09-19) | owner of `src/displaybook/desktop` | **open, frozen at 7** by INV-7b | INV-7b census read 7 (`evidencia/v2/u23/corrida-1-2/gates/B-10.cruce1.stdout`) `[MEASURED 2026-09-20 F15]` |

Observation for the metaorchestrator on DEUDA-03: the plan's command compares QEMU's `query-status` answer with `.estado` of `pausado.json` (`paused`), while the same file records that the unit read `estado_qmp` `prelaunch` from QEMU. If QEMU answers `prelaunch` for a guest started with `-S`, the command as written would not hold. I could not run it to find out (`AUSENTE`); it needs an environment where the microVM starts. `certificar.sh` carries the attempt: in such an environment it starts the paused guest, asks QEMU directly, compares with the fresh report, tears the guest down and records both comparisons. The probe removes every file it creates on every path, the slot lock included (repair H-6, test D1).

## 9. Accepted findings that stay open (Plaza `MEJORA_PROPUESTA`)

| record | unit | finding (abridged) | what U-23 did with it |
|---|---|---|---|
| `opus-356` | U-18 | (1) `medir-cls` counts WebGL contexts once at ready + 500 ms while U-19..U-21 mount surfaces after start-up, so a runtime re-count belongs in `medir-cockpit`; (2) a test that the GL canvas CSS size equals the canvas token; (3) cover `Bind` (`window.go.main.App.Enviar`) in the F-14 smoke check; (4) the contract oracle `.contextos_webgl<=1` accepts 0; (5) add `cockpit/app_test.go` to U-18's writes | (4) done: `medir-cockpit.mjs` asserts exactly one context (`un-contexto-gl`, test C2). (1) **not done**: the aggregator reads `medir-cls`'s count and its second sources, it does not re-count after all surfaces mount. (2), (3), (5) are outside U-23's writes |
| `opus-364` | U-20 | (1) six judge mutants of `cards.test.ts` stay green; (2) ESPEC F-08 and 3.4 overstate the tokens (`--text-silver` on `--surface-cockpit` 6.5558:1, `--text-muted` 4.185:1); (3) the hot switch `ms<800` had 2 of 10 loaded runs within 9 ms of the limit, U-23 should re-run it in a quiet window; (4) `/tmp/srf-capsula/slot-6.json` keeps the CDP bearer token world-readable while the capsule lives | (3) one live sample through the card, whose host load is `AUSENTE` (opus-364 asked for a quiet window): 552 ms through the card `[MEASURED 2026-09-20 F16]` (`evidencia/v2/u23/corrida-1-2/gates/B-31.cruce1.stderr`, key `.ms`) against 667.9 ms sealed `[MEASURED 2026-09-20 F17]` (`evidencia/v2/u20/conmutacion.json`, key `.ms`); the sample varies from run to run (attempt 1's run and the metaorchestrator's re-run read 587.1 ms and 569.6 ms `[CITED _estado/verificacion/U-23-juez/dossier-claims.json C43]`), and one sample does not close the margin. (2) see section 10. (1) and (4): not measured, `AUSENTE` |
| `opus-367` | U-19 | (1) no wheel or touch test fails when the three scroll-snap declarations are removed; (2) `modoDePila('1/3')` and the fold/screen scroll correction have no failing test; (3) the residue test of `stack.test.ts` audits every `srf-medir-scroll-*` in the shared tmpdir; (4) `mutante.aplicado` and `mutante.compilado_sha256` are declared, not read back from Vite | not addressed: outside U-23's writes |
| `opus-381` | U-21 | (1) guard `Terminal.prototype.loadAddon` before activation; (2) the DOM watchdog observes only direct children; (3) test that the drawer's only `new Terminal(` is wrapped; (4) plain-text pane decoding and reconnect text untested; (5) label `addons_solicitados` in `procedencia`; (6) `wsstream.ts` wire widths remain `[TARGET]` with two conflicting definitions in the corpus | not addressed: outside U-23's writes |
| `opus-394` | U-22 | (1) `verificar-guias.sh` does not compare the free prose of operator rules; (2) figure tags are checked for presence, not correctness; (3) code lists omit some producers, `wal-verify` returns rc 0 on a mistyped path; (4) the checker binds claims to source lines, not behaviour; (5) run `verificar-guias.sh` in the U-23 cold verification; (6) BLQ-NG-12 | (5) done: the B-37 cross-check ran `bash evidencia/v2/u22/verificar-guias.sh`, rc 0, `SUMMARY citations=342 rows=342 pass=1401 fail=0` `[MEASURED 2026-09-20 F18]` (`evidencia/v2/u23/corrida-1-2/gates/B-37.cruce1.stdout`). (6) section 6. (1)-(4) remain open |

The Plaza register holds 17 `MEJORA_PROPUESTA` records `[MEASURED 2026-09-20 F31]`; the five above are the ones the campaign envelope names as accepted findings that stay open. The other twelve (`opus-183`, `-192`, `-203`, `-207`, `-230`, `-239`, `-277`, `-287`, `-306`, `-331`, `-341`, `-374`) are not summarized here: `AUSENTE`.

## 10. What is UNTESTED

No instrument of this campaign exercised the following. None of it is hidden by a green number.

1. **The real Wails/WebKitGTK window.** DEC-18 makes Playwright Chromium headless a measurement proxy; the plan (Q12 note) requires a `FIRMA_OPERADOR` journal line recording the operator's smoke check of the real window at 1280x1064 before the seal (F-14). The journal has two `FIRMA_OPERADOR` lines, t54 and t60, both of the v1 campaign about U-11 and U-13: the F-14 line is `AUSENTE` `[MEASURED 2026-09-20 F19]`. `cockpit/frontend/src/App.svelte` composes none of the U-19/U-20/U-21 components (Plaza `opus-388`), so the shipped shell does not yet mount the stack.
2. **A live terminal WebSocket fabric.** `cmd/srf-terminal` has no serving verb; `medir-terminal.mjs` talks to a stand-in server it starts itself (header of `scripts/ng/medir-terminal.mjs`), so the 56-panel figures (`renderer` dom, scrollback 2000, drawer 240) describe the client against a stand-in, not against a real PTY fabric. The wire widths of `wsstream.ts` are `[TARGET]` (`opus-381` item 6).
3. **U-20's switch-time margin.** The hot switch `ms<800` is the tightest timing gate. Recorded: 2 of 10 loaded runs within 9 ms of 800 `[CITED opus-364]`; one live sample today (host load `AUSENTE`), 552 ms through the card `[MEASURED 2026-09-20 F16]`, and the raw `srf-xpra` switches in the sealed files at 538 and 533 ms `[MEASURED 2026-09-20 F20]` (`evidencia/v2/u09/intervenir.json`, `blindar.json`, key `.ms`). The margin under a loaded host has not been re-measured.
4. **The spec F-08 AAA claim against the measured token ratios.** ESPEC line 428: "F-08 all text tokens AAA except `--text-muted` (large text only)", instrument `medir-contraste.mjs --tokens`. The instrument reports `aaa_fallos` 0 because it judges the declared policy pairs only; among its 26 informational pairs `--text-silver` on `--surface-cockpit` is 6.5558:1 in the dark theme (minimum 7), and `--text-muted` is 4.185:1 on `--canvas-void` and 3.5322:1 on `--surface-cockpit` (`evidencia/v2/u20/contraste.json`, `.informativos`) `[MEASURED 2026-09-20 F21]` (the sealed file reads `aaa_fallos` 0; gate B-31 of run A passed, and its `cumple_todo` requires the `aaa` property both live and sealed). Gate B-31's "AAA" is therefore the policy verdict, not the blanket claim; either the spec or the tokens need an operator decision (`opus-364` item 2).
5. **Live microVM and cgroup behaviour in this cage.** `bin/srf-cgtest --json` run live here returns `nacido_en_hermano` false (`mkdir /sys/fs/srf-cgtest: permission denied`) `[MEASURED 2026-09-20 F22]`, and a paused microVM cannot start (section 8). Gates B-03 and B-30 therefore read the sealed evidence, as their plan rows say; their live re-run is untested here.
6. **The unit-level mutants that need a live guest or 50 live sessions.** B-24 (`-tags mutante_sin_cgroup_kill`) and B-30 (`-tags mutante_restrict_off`) were not re-executed; B-24 relies on a copy mutant plus the unit's sealed raw run `evidencia/v2/u10/contraste-3.txt`, B-30 on copy mutants (section 11.2).
7. **The operator's `:1` display for gate B-08.** The plan's mutant maps an `srf-*` window on `:1`; that is forbidden on the operator's desktop, so B-08's mutant is an appended line in a copy of `display1.diff` and the live INV-1 read (`scripts/ng/display-alcance.sh diff`, 0 lines) is an informative cross-check.

## 11. The certification instrument and the builder's run

### 11.1 What U-23 built

| artifact | role |
|---|---|
| `scripts/ng/certificar.sh` | re-runs the 37 gates cold; stages every capture outside `evidencia/v2` and promotes them, with their sidecars, only after every gate has run; subcommands `sellar`, `verificar-sello`, `auditar-sidecars`, `tabla`, `juzgar` and the test hooks `sonda-deuda03`, `contenedores-srf` |
| `scripts/ng/medir-cockpit.mjs` | aggregator behind B-31: runs the four unit instruments live and reads the six sealed files of those four units, judges ten properties on both (unchanged in attempt 2; its `renderer-dom` conjuncts now have a test each) |
| `evidencia/v2/u23/` | per-run files, rewritten by every run: `certificacion.json`, `gates-evidencia.jsonl`, `gates/` (raw stdout and stderr of every leg, each with a sidecar), `sello.json`, `sello-corrida-*`, `sello-universo-*`. Stable files: `corrida-1-2/` (copy of run A), the tests `autopruebas.sh` and their mutation driver `mutar.sh`, the checker `verificar-cifras.sh`, and the captures `oraculo-2.txt` (run A), `oraculo-2b.txt` (the second run, section 11.9), `contraste-2.txt`, `contraste-2-C.txt` (the same contrast under `LC_ALL=C`), `contraste-control-2.txt`, `pruebas-2.txt`, `mutaciones-2.txt`, `reproducibilidad-2.txt`, `cifras-2.txt`, `cifras-mutacion-2.txt`, `parte.json`; attempt 1's captures keep the suffix -1 |
| `_cas/sello/INVENTARIO-ARTEFACTOS-NEXTGEN.json` | every sealed artifact with its sha256 (1337 files, 4720395 bytes `[MEASURED 2026-09-20 F23]`); never overwritten in place: an identical inventory is left alone, a different one is copied to `_cas/sello/archivo/inventario/` first |
| `_cas/sello/archivo/` | what runs replaced or abandoned, in dated directories (never deleted; outside the sealed tree) |
| this dossier | outside the seal by design: it reports on the seal |

How a gate is judged: the executor runs the literal of the plan row under `bash -o pipefail -c` from the repository root and captures stdout and stderr raw; the judge applies the expectation written in the row to the captured values, so rc 0 is never green by itself (B-07 expects rc 1 and stdout `false`; B-17 expects rc 1 and stdout `0`; B-08 stdout `0`; B-22 a stdout matching `P0=x P1=x P2=x`). A gate passes only when the primary expectation holds, every blocking mutant is red for the reason it names (rc and, where the tool prints one, its output) and every blocking cross-check holds. Rows are read from the plan at run time; a plan that is not exactly B-01..B-37 stops the run. `gates-evidencia.jsonl` carries one line per gate: literal executed, raw rc, sha256 of the captured stdout and stderr, and the expectation copied from the plan row.

**The gate table is always the plan's (repair of H-3).** It is derived from the plan rows on every run and its sha256 is recorded in the certificate (`.tabla`: origin, sha256, sha256 derived from the plan, `coincide`; `certificar.sh tabla` prints the table so a third party can hash it). A substitute table (`SRF_CERT_TABLA`) or another campaign instrument (`SRF_CAMPANA`) is refused with rc 2 unless `SRF_CERT_MODO_PRUEBA=1` stamps the run as a test; a test run, a table that differs from the derived one, a plan that is not the one the phase-0 seal pins, or a run on another tree than the script's own report `gates_pass` as `no_certificable` and `ok` false. The judge's `tabla-mentirosa.jsonl` (37 literals equal to `true`) now returns rc 2 and `false` from the oracle's `jq` (`reproducibilidad-2.txt`, the block `the judge's forgery replay`; tests X1 to X6).

**The run never writes into `evidencia/v2` while it works (repair of H-1).** Captures and derived files are staged in `_cas/sello/.salida.*` (same file system) and promoted together after the last gate; each file a promotion replaces is first moved to `_cas/sello/archivo/<UTC>-<pid>/`, its sidecar before it, so a gate that scans `evidencia/v2` (B-32) only ever sees complete, consistent pairs. A run that ends early prints one JSON report (`terminacion_anticipada`, `gates_pass` `no_certificable`) and moves its raw captures to the archive; a run killed without its trap leaves a staging area and a temporary directory that the next run archives and removes when their owner process is dead.

### 11.2 The 37 gates (run A `[MEASURED 2026-09-20 F24]`)

Columns: gate mode (H-8); expectation applied by the judge; raw rc of the primary literal; mutants red over mutants run, with their kinds; cross-checks (blocking and informative); verdict; notes. The modes are `vivo` (the verdict comes from executing something now: a build, a test binary, a capsule, the daemon, a census over the live tree, a hash re-verification of the tree), `evidencia_sellada` (the verdict comes from a sealed unit evidence file read by the plan literal; nothing is started) and `mixto` (execution plus sealed evidence in the primary: B-34; a sealed primary with a blocking live cross-check: B-16, B-18, B-21; or an aggregator that runs live instruments and reads the sealed unit files itself: B-31). Counts: **14 `vivo`, 18 `evidencia_sellada`, 5 `mixto`** `[MEASURED 2026-09-20 F04]`. The certificate carries `modo` per gate and the generator refuses a declaration that contradicts the literal (test M2). Twenty-two of the 37 gates have a primary that is, wholly or in part, the plan literal applied to a sealed unit evidence file (the 18 `evidencia_sellada` gates plus B-16, B-18, B-21 and B-34), and B-31's aggregator reads the six sealed files of U-18..U-21 next to its live run: this is what "re-run cold from disk" means for them, and it is weaker than a live re-run of the unit.

| gate | unit | plan row | mode | expectation applied by the judge | rc | mutants red (kinds) | cross-checks | verdict | notes |
|---|---|---|---|---|---|---|---|---|---|
| B-01 | U-15/U-23 | headless zero-CGO; static daemon | vivo | `rc == 0` | 0 | 1/1 (literal) | — | pass | — |
| B-02 | U-00 | MPSC wait-free, zero allocation | evidencia_sellada | `rc == 0` | 0 | 1/1 (literal) | — | pass | — |
| B-03 | U-00 | capsule born in a sibling cgroup, `populated 0` after kill | evidencia_sellada | `rc == 0` | 0 | 1/1 (copia) | — | pass | — |
| B-04 | U-01 | port plan | vivo | `rc == 0 and jq -e '.xpra==10020 and .cdp==9220' over the stdout is true` | 0 | 1/1 (literal) | — | pass | — |
| B-05 | U-01 | slot exclusivity rc 69 | evidencia_sellada | `rc == 0` | 0 | 1/1 (copia) | — | pass | — |
| B-06 | U-02 | 14 doors enumerated | evidencia_sellada | `rc == 0` | 0 | 1/1 (copia) | — | pass | — |
| B-07 | U-02 | poisoned witness red | vivo | `rc == 1 and stdout == 'false'` | 1 | 1/1 (literal) | 1/1 blocking | pass | literal completed (`completado_de`) |
| B-08 | U-02 | no undeclared campaign window on `:1` | evidencia_sellada | `rc == 0 and stdout == '0'` | 0 | 1/1 (copia) | 1/1 informative | pass | — |
| B-09 | U-02 | the campaign never holds the focus undeclared | vivo | `rc == 0` | 0 | 1/1 (literal) | — | pass | — |
| B-10 | U-00/U-03 | spawn mediation; no docker CLI | vivo | `rc == 0` | 0 | 1/1 (literal) | 1/1 blocking | pass | literal completed (`completado_de`) |
| B-11 | U-03 | exec hijack demux | vivo | `rc == 0` | 0 | 1/1 (literal) | — | pass | — |
| B-12 | U-04 | flush before dispatch | vivo | `rc == 0` | 0 | 1/1 (literal) | — | pass | literal completed (`completado_de`) |
| B-13 | U-04 | ≤ 1 dispatch per key | vivo | `rc == 0` | 0 | 1/1 (literal) | — | pass | literal completed (`completado_de`) |
| B-14 | U-04 | RC table complete | evidencia_sellada | `rc == 0` | 0 | 1/1 (copia) | — | pass | — |
| B-15 | U-05 | 24-capsule admission arithmetic | evidencia_sellada | `rc == 0` | 0 | 1/1 (literal) | — | pass | — |
| B-16 | U-05 | live memory source | mixto | `rc == 0` | 0 | 1/1 (copia) | 1/1 blocking | pass | — |
| B-17 | U-06 | anti-evasion census 0 | vivo | `rc == 1 and stdout == '0'` | 1 | 1/1 (literal) | — | pass | literal completed (`completado_de`) |
| B-18 | U-06 | census excludes markdown, no literal pattern | mixto | `rc == 0` | 0 | 1/1 (copia) | 1/1 blocking | pass | literal completed (`completado_de`) |
| B-19 | U-07 | fencing epoch rejects zombie write | evidencia_sellada | `rc == 0` | 0 | 1/1 (literal) | — | pass | — |
| B-20 | U-08 | Chromium loopback-only | vivo | `rc == 0` | 0 | 1/1 (literal) | 1/1 informative | pass | literal completed (`completado_de`); slot 1 substituted for slot 0; plan mutant INERT, labelled SUBSTITUTE runs (section 11.3 item 6) |
| B-21 | U-08 | relay is sole, authenticated ingress | mixto | `rc == 0` | 0 | 1/1 (literal) | 1/1 blocking | pass | literal completed (`completado_de`); slot 1 substituted for slot 0 |
| B-22 | U-09 | hot switch keeps Chromium PID | vivo | `rc == 0 and stdout matches /^P0=(\d+) P1=\1 P2=\1$/` | 0 | 1/1 (literal) | — | pass | literal completed (`completado_de`); slot 1 substituted for slot 0 |
| B-23 | U-09 | hot switch < 800 ms | evidencia_sellada | `rc == 0 and stdout == 'true\ntrue'` | 0 | 2/2 (copia) | 1/1 informative | pass | literal completed (`completado_de`) |
| B-24 | U-10 | zero orphans after 50 sessions | evidencia_sellada | `rc == 0` | 0 | 2/2 (copia, sellado) | — | pass | — |
| B-25 | U-11 | truncated chip resolved by aria-label | evidencia_sellada | `rc == 0` | 0 | 1/1 (copia) | — | pass | — |
| B-26 | U-11 | challenge halts at rc 7, no dispatch | evidencia_sellada | `rc == 0` | 0 | 1/1 (copia) | — | pass | — |
| B-27 | U-11/all | frozen v1 set intact | vivo | `rc == 0 and jq -e '.ok==true and .fallos==0' over the stdout is true` | 0 | 1/1 (literal) | — | pass | — |
| B-28 | U-12 | harvest clean and unique | evidencia_sellada | `rc == 0` | 0 | 1/1 (literal) | — | pass | — |
| B-29 | U-13 | desktop private bus; host bus unreachable | evidencia_sellada | `rc == 0` | 0 | 2/2 (copia, sellado) | 1/1 informative | pass | literal completed (`completado_de`) |
| B-30 | U-14 | MicroVM boots unprivileged; V-A…V-I green; guest Xpra on loopback | evidencia_sellada | `rc == 0 and stdout == 'true\ntrue'` | 0 | 2/2 (copia) | — | pass | literal completed (`completado_de`) |
| B-31 | U-18…U-21 | cockpit geometry, CLS 0, one GL context, p95 ≤ 16.6 ms, 0 unmounts, DOM renderer, AAA | mixto | `rc == 0` | 0 | 3/3 (literal) | 1/1 informative | pass | literal completed (`completado_de`) |
| B-32 | U-23 | cold seal re-verifies | vivo | `rc == 0` | 0 | 1/1 (literal) | — | pass | — |
| B-33 | U-24 | guest image immutable, pinned, built-ins present | vivo | `rc == 0` | 0 | 1/1 (literal) | — | pass | literal completed (`completado_de`) |
| B-34 | U-15 | complete mediation at the daemon | mixto | `rc == 0` | 0 | 1/1 (literal) | — | pass | literal completed (`completado_de`) |
| B-35 | U-16 | recording artifacts at `t0`; ambiguous target fails closed | evidencia_sellada | `rc == 0` | 0 | 2/2 (literal) | — | pass | — |
| B-36 | U-17 | PBX extension bound to `<pid, starttime>` | evidencia_sellada | `rc == 0` | 0 | 1/1 (literal) | — | pass | — |
| B-37 | U-22 | canonical exit-code table and catalog resolution | evidencia_sellada | `rc == 0 and stdout == 'true'` | 0 | 1/1 (literal) | 2/2 informative | pass | literal completed (`completado_de`) |

How mutants were obtained: 27 mutants are literal (`literal`), 15 are copy mutants (`copia`) and 2 are read from the unit's sealed raw run (`sellado`) `[MEASURED 2026-09-20 F25]`. Literal contrasts of the plan or of the unit's own sealed contrast: go tests with `-tags mutante_*`, `srf-wal-verify` on a reordered or `doble-envio` ledger, `sondas-cuarentena.sh arrancar-veneno`, the U-15 PARADA daemon contrast, the U-22 v1 guide, the aggregator's `--envolver-if`, `--sin-arranque-sincrono` and degraded-token modes; a scratch copy of the module with a cgo-only package imported by a `cmd` (B-01) or of `src/` with a direct `exec.Command` (B-10); the focused window's own class fed to `SRF_PATRON` (B-09). For the gates that read a sealed JSON file (B-03, B-05, B-06, B-08, B-14, B-16, B-18, B-23..B-26, B-29, B-30) the copy mutant is the same literal run on a scratch copy of the file with the guarded field flipped, preceded by a control run on the untouched copy (the mutation must change bytes and the control must pass, or the leg is an instrument error). Two mutants are read from the unit's sealed raw run instead of re-executed (B-24 `evidencia/v2/u10/contraste-3.txt`, B-29 `evidencia/v2/u13/contraste-3.txt`). **Neither a copy mutant nor a sealed one executes the mutant the plan names on live code**: they are stand-ins that show the gate literal turns red when the evidence it guards is wrong.

### 11.3 Where the run departs from the plan's text (for the metaorchestrator to ratify or reject)

1. **B-20, B-21, B-22 ran on slot 1.** Slot 0 cannot start while the operator-declared research surface `newton-srf-perplexity` holds `127.0.0.1:10020` (`_estado/residuos/declarados.json` `.puertos` [10020, 9240]; `docker port newton-srf-perplexity`). Every run first attempts slot 0 and records the raw engine error (`Bind for 127.0.0.1:10020 failed: port is already allocated`) in `gates/B-20.primario.stderr` and `gates-evidencia.jsonl` `.ranura_sustituta` `[MEASURED 2026-09-20 F29]`; only then does it run the identical checks on slot 1 (`srf-ng-1`, ports 10021/9221, same class, image and relay). `certificacion.json` lists them in `.gates_con_ranura_sustituta`. If the slot substitution is not accepted, those three gates are not re-run and `gates_pass` is 34. B-21's primary reads the sealed `evidencia/v2/u08/version.json`; only its cross-check and its mutant used slot 1.
2. **Literal completions.** 16 of the 37 literals are not a span of the plan row: where a row is prose or omits a file, a ledger or a predicate, the certificate records how the literal was completed, per gate, in `completado_de` `[MEASURED 2026-09-20 F30]`. From a unit oracle: B-07 (the U-02 contrast), B-12 and B-13 (U-04 oracle, ledger `fixture/ng/wal/correcto.jsonl`), B-18 (U-06 oracle, `evidencia/v2/u06/censo.json`), B-20 (U-08 oracle on a fresh capsule), B-21 (U-08 oracle, `evidencia/v2/u08/version.json`), B-22 (U-09 oracle: P0/P1/P2 around `srf-xpra intervenir` and `blindar`, never written to disk by U-09), B-30 (the predicate for `arranque.json`, U-14 oracle), B-33 (the U-24 clauses), B-37 (U-22 oracle). From Q4 at run time: B-10 (INV-7 census plus the `go test` span) and B-17 (INV-6). From the row's own prose: B-23 (one `jq` per switch file), B-29 (`bus.txt` non-empty), B-31 (`node scripts/ng/medir-cockpit.mjs --json` plus the six sealed files of U-18..U-21), B-34 (socket mode 600 and `jq -e '.ajenos==0' evidencia/v2/u15/mediacion.json`; its literal starts a private `srfd` on a temporary socket to measure the mode, as U-15's oracle does). The other 21 literals are spans of the plan row.
3. **B-30 wording.** The row reads `jq -e '.verde'` for `vgates.json` and `arranque.json`, but `arranque.json` has no `.verde` (measured: prints `null`, rc 1); the predicate used for it is the one of U-14's oracle (`.estado=="listo" and .agente_control=="listo" and .hostfwd_tcp==true`).
4. **`go test` rows** run with `GOFLAGS=-count=1` so that a cached result is not read as a cold re-run; the literal itself is unchanged (test R6 fails without the export).
5. **B-17.** INV-6's literal exits 1 under `bash -o pipefail -c` when the census is clean (the first `grep` and `grep -v` select nothing); the judge therefore expects rc 1 and stdout `0`, the same reading the barrier instrument applies (BLQ-NG-11).
6. **B-20's plan mutant is inert on this Chromium (H-7).** The plan's mutant `--remote-debugging-address=0.0.0.0` cannot go red by construction: given that flag, Chromium 152.0.7977.82 still listens on `127.0.0.1:9222` only. An informative live cross-check of B-20 measures it in a throwaway container (`gates/B-20.cruce1.stdout` prints the `ss` line, `plan_mutant_flag_inert=true` and the version) `[MEASURED 2026-09-20 F26]`. The gate itself is sound: its detector fires on a genuine listener, which the mutant that runs (labelled `SUBSTITUTE for the plan's mutant` in the table, the certificate and `gates-evidencia.jsonl`) creates; the certificate discloses it in `.divulgaciones.mutante_del_plan_inerte`.

### 11.4 The seal

Piece: `newton run scr-ds-arbol-merkle --repo ev=… --repo fuente=… --repo fase0=… --indice … --sin-cache` (resolver bundle `scr-ds-arbol-merkle (--registro … | --repo id=ruta ...) [--indice dir] [--sin-cache]`), over a temporary stage that copies exactly the sealed artifacts. **The seal is a function of stable inputs (repair of H-2).**

- **It covers** every regular file under `evidencia/v2` for the units U-00..U-22 and U-24 and for `evidencia/v2/fo/` (the phase-0 orders and answers), sidecars included; `evidencia/v2/u23/autopruebas.sh` and `mutar.sh` with their sidecars (the unit's tests); the campaign source trees (`go.mod go.sum Makefile cmd src cockpit scripts/ng docker/ng fixture/ng guias contexto`, without `node_modules`, `dist`, `wailsjs`, `build/bin`, `*.pyc`); the phase-0 seal, the plan and their sidecars, `contexto/LINEA-BASE-V1.sha256`, `guest/MANIFIESTO.sha256`, `guest/PROCEDENCIA.json` and `guest/kernel.config`.
- **It does not cover** the per-run captures of the certifier (`evidencia/v2/u23/gates/`, `gates-evidencia.jsonl`, `sello-corrida-*`, `sello-universo-*`: they carry pids, temporary names and timings, and the certificate lists their hashes), every other file of `evidencia/v2/u23/` (the rule `EXCLUIDOS_DEL_SELLO`): the unit's records about its own delivery (`certificacion.json`, `oraculo-*`, `contraste-*`, `mutaciones-*`, `pruebas-*`, `reproducibilidad-*`, `cifras-*`, `parte*`, `corrida-1-2/`, any file added there), `sello.json` itself (it carries the root) and the inventory file (pinned by `sello.json` `.inventario.sha256`), this dossier, `bin/`, `runtime/`, `_estado/` and `_cas/`. The list is in `sello.json` `.alcance` (`cubre` and `no_cubre`).
- **How a third party pins the certificate.** The seal cannot cover the certificate that carries it: `certificacion.json` is pinned by its own sha256 (`sha256sum evidencia/v2/u23/certificacion.json`), which the operator records where the operator holds it (a journal line of the certification turn); `sello.json` is pinned by the root it carries and by `sello.json.sha256`.

Root `n1:e5d303c8708a22f8d40bfea4d7455d6d4524880366bbdb46ae1f9aa387b24c7f` `[MEASURED 2026-09-20 F05]`: the piece run twice from two fresh stages, and an independent python derivation (`leaf = sha256("leaf:" + path + NUL + digest)`, `node = sha256("node:" + left + right)`, odd node duplicated, byte order) from the bytes on disk, all three equal; the per-artifact hashes of the piece equal python's own hashing for all 1337 files. The same root, a byte-identical `sello.json` and a byte-identical inventory were derived in the real tree (run A) and in a scratch copy of it (runs 1, 2, 4 and 6: run 3 read a falsified file and run 5 was killed; section 11.9). A third party re-derives with `scripts/ng/certificar.sh verificar-sello` (rc 0 only when the piece and python both equal `.raiz` from a stage rebuilt from disk); it does not touch the sealed files.

### 11.5 Sidecar audit

At run A, `evidencia/v2` held 854 files and 726 sidecars; all 726 verify, none is orphan, malformed or empty (`.auditoria_de_sidecars.integra` true) `[MEASURED 2026-09-20 F27]`. 128 files had no sidecar (they are not covered by INV-14): 123 older ones in `u03`..`u17`, all under an `auditoria/`, `auditoria2/` or `auditoria3/` subdirectory (120 files) or under `u11/repeticion/` (3 files), listed by unit in `certificacion.json`; plus 5 files of `evidencia/v2/u23/`: the oracle's `tee` output `certificacion.json` and the builder's own captures, which were written before their sidecars (every sidecar is written last). The inventory reports `sin_sidecar` 123 for the sealed set. No `intento*/` file lacks a sidecar.

### 11.6 What the builder measured about the cage

`[MEASURED 2026-09-20 F22]`, raw in `certificacion.json` `.observaciones_del_entorno`: sibling cgroups cannot be created (`bin/srf-cgtest --json` live: `nacido_en_hermano` false; microVM start: `mkdir /sys/fs/srf-ng-3 failed: permission denied`); `/dev/kvm` is readable and writable (`kvm_rw_ok`); slot 0's ports are held by the operator's declared surface; toolchain go1.26.4, node v24.14.0, docker 29.2.1. The run leaves no lock file, `/tmp/srf-*` entry, staging area or campaign container (`.residuos_de_la_corrida` all empty, `campana.sh residuos` rc 0), including on a clean checkout, where the DEUDA-03 probe used to leave a 0-byte slot lock (it now removes it).

### 11.7 Tests of the instrument

`evidencia/v2/u23/autopruebas.sh`: 66 tests, 0 failures `[MEASURED 2026-09-20 F28]` (`pruebas-2.txt`). `evidencia/v2/u23/mutar.sh`: for each test the production line it guards was neutered in a scratch copy: 72 mutations, all turn their test red, 0 instrument errors, and the same tests pass on the restored scripts (`mutaciones-2.txt`).

### 11.8 Attempt 1's findings and how attempt 2 answers them

Rulings: `evidencia/HALLAZGOS-U23-INTENTO-1.json` (the metaorchestrator) on the judge's report `_estado/verificacion/U-23-juez/juicio.json`. Each answer names its test (in `autopruebas.sh`) and the mutation (in `mutar.sh`) that turns it red.

| finding | answer | test / mutation |
|---|---|---|
| H-1 blocking: not re-runnable (a gate scanned its own captures; a stale sidecar failed every later run) | captures staged outside `evidencia/v2`, promoted with sidecars after the last gate, previous ones archived; orphans of a killed run swept | R1, R2, R3 / `H1-en-el-sitio`, `H1-borrar-en-vez-de-archivar`, `H1-sin-barrido-de-huerfanos` |
| H-2 unstable seal and inventory overwritten in place | the seal covers stable inputs only; `sello.json` and the inventory carry nothing per run; the inventory is left alone when identical and archived before it is replaced | S4, S6, I1, I2 / `S4`, `S6`, `H2-*` |
| H-3 one environment variable forged 37 of 37 | table always derived from the plan, its hash recorded; substitutions refused without the test stamp; test, foreign table, foreign plan or foreign tree is `no_certificable` | X1 to X6 / `H3-*` |
| H-4, H-12 dossier figures and drift | eight claims fixed, every MEASURED figure carries an id and is re-derived by `verificar-cifras.sh`; the dossier does not say the campaign is certified | `cifras-2.txt` |
| H-5 sidecar of `parte.json` did not verify at delivery | every sidecar is written last, after the final edit of its file; the delivery ends with INV-14 rc 0 and a re-run of the oracle | section 11.9 |
| H-6 DEUDA-03 probe left a slot lock on a clean checkout | the probe's trap removes the lock and the directories it created, and leaves a lock that already existed | D1 / `H6-*` |
| H-7 the plan's B-20 mutant is inert | disclosed in the certificate, `parte.json` and this dossier; a working mutant runs, labelled SUBSTITUTE; a live cross-check measures the inertness | L1 / `H7-*` |
| H-8 no mode per gate | `modo` per gate (`vivo`, `evidencia_sellada`, `mixto`) and the counts; mutant kinds counted | M1, M2 / `H8-*` |
| H-9 four judge mutants stayed green | a named test each: stale sidecar of the certificate (R4, R4b), renderer-dom conjuncts (C10 to C13), early-termination report (R5), cold go test (R6) | `H9-*`, `C10` to `C13` |
| H-10 an error thrown away where a number is printed | a failed docker call prints null with its error; a failed count in the early report and a failed checkpoint print null | D2 / `H10-*` |
| H-11 what the seal covers and how the certificate is pinned | `sello.json` `.alcance`, the certificate's `.divulgaciones`, and section 11.4 | S3, S4, S6 |

### 11.9 Reproducibility proof

`reproducibilidad-2.txt` is the raw log of six runs of `certificar.sh` in a scratch copy of the tree (the real tree is only read), followed by the replay of the judge's forgery. Run 1 and run 2: 37 of 37, the same root, `sello.json` and inventory byte-identical (`cmp` rc 0). A byte appended to a sealed file: run 3 read 36 of 37 (B-32) and rc 1. The file restored and nothing else touched: run 4 read 37 of 37 with the same root. A run killed with SIGKILL while it ran gate B-18 (about half of the 37): `find evidencia/v2 -name '*.sha256' -execdir sha256sum -c --quiet {} +` read rc 0 right after the kill, and the next run read 37 of 37 with the same root and reported the orphans it swept `[MEASURED 2026-09-20 F06]`. The scratch tree ended with INV-14 rc 0 and no staging area, temporary directory, container or lock file. The last lines of the log are the second run in the real tree (run B, `oraculo-2b.txt`): the oracle run again from the delivered state with every sidecar written, its result and the comparison of its `sello.json` and inventory with run A's.

## 12. What is still needed to issue the certification

These are the metaorchestrator's and the operator's; U-23 does not decide them.
1. The judge of U-23 attempt 2 and the metaorchestrator's own re-run of the oracle under a different pid (`certificar.sh` archives the previous captures under `_cas/sello/archivo/`, rewrites `certificacion.json` through the oracle's `tee` and leaves `sello.json` and the inventory byte-identical over an unchanged tree; the stale sidecar of `certificacion.json` is removed at start and rewritten by whoever captures the run).
2. A ruling on the three slot-1 gates (11.3 item 1), on the B-30 wording (item 3), on the inert B-20 plan mutant and its substitute (item 6) and on the DEUDA-03 command (section 8).
3. The operator's F-14 smoke check of the real window and its `FIRMA_OPERADOR` line (section 10, item 1).
4. The operator's registration of `guias/ng/` (BLQ-NG-12) if OBJ-17's catalog resolution is to be complete.
5. The operator's decision on ESPEC F-08 against the token ratios (section 10, item 4).
6. A decision on DEUDA-01 and DEUDA-04: both remain open by construction.
7. The pin of the certificate: the sha256 of `certificacion.json` recorded where the operator holds it (section 11.4).

## 13. Source index

`LOG-CAMPANA.md` (turns 62-127); Plaza `opus.jsonl` (`opus-73`, `-74`, `-78`, `-79`, `-117`, `-118`, `-130`, `-266`, `-267`, `-279`, `-335`, `-343`, `-345` to `-349`, `-356`, `-364`, `-367`, `-369`, `-370`, `-380`, `-381`, `-383`, `-388`, `-390`, `-393`, `-394`, `-399`, `-400`, `-401`) and `bloqueos.jsonl` (`bloqueos-3` to `-22`); `_estado/barreras/*.json`; `SELLO-FASE-0-NEXTGEN.json` (revision 34, plan sha256 `c31b59f4…38cdc37c`); `PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md` (Q4, Q12, ledger A15, A16, debt registry); `evidencia/v2/**` and the files named in the text; the verdict records named in the table of section 2; `evidencia/VEREDICTO-U21-INTENTO-2.json`, `evidencia/VEREDICTO-U22-INTENTO-1.json`, `evidencia/VEREDICTO-U23-INTENTO-1.json`, `evidencia/HALLAZGOS-U23-INTENTO-1.json`, `_estado/verificacion/U-23-juez/juicio.json` and `dossier-claims.json`; `ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md` line 428; `_estado/residuos/declarados.json`.
