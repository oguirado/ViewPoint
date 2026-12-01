# OpenSuperficies Next-Gen · closing report of the master orchestrator

Written by `sonnet5-metaorquestador` (Claude Sonnet 5, xhigh) · 2026-09-20T18:22:25+0200 · English · every figure is read from disk.

## Verdict

**CERTIFICADA CON RESERVAS: 25 of 25 units CONFORME; 37 of 37 gates adjudicated PASS under the deviations R-01 and R-02 (34 of 37 without the slot substitution); the seal re-derives; the open items R-03, R-05..R-09 are the operator's**

25 of 25 units are CONFORME (journal turns up to 128); the final barrier is green with 0 red rows; `certificar.sh` reads 37 of 37 gates and its `n1:` root re-derives (three ways: the catalog piece twice and python from the inventory, 1,337 hashes, 0 mismatches). This is the metaorchestrator's certification under A-57. The operator's own items are below: nothing in this report replaces the F-14 smoke check on the real window.

## Pins, held OUTSIDE the tree (copy them somewhere the tree cannot rewrite)

| what | value |
|---|---|
| plan sha256 | `c31b59f4f2f4879290214073c85636f82790f1878557f89d8867a0d938cdc37c` |
| FASE-0 seal | revision 34, sha256 `faf6e99d87876e9dd5e4fb1807eb696944961fea398006e17cf049f9e63ac467` |
| n1 root | `n1:e5d303c8708a22f8d40bfea4d7455d6d4524880366bbdb46ae1f9aa387b24c7f` |
| `certificacion.json` sha256 | `d5a65e166f954fe5a7e7f23f22f9ed44ba06a96c7bf0892ef2968c1886fee378` |
| `gates-evidencia.jsonl` sha256 | `21a96175d55d8be3eab3aa7a8fdab4e8c36fb3aa6b2996f11e77bcc666cb7c62` |
| inventory sha256 | `7e2e27673a2ac9cfa72a3d89cfefeceb01595651825991cbe42939867080ccb1` |
| `certificar.sh` sha256 | `88395dce20aaffdf2938847207cc381552cde582ccc1d62d8af9eb4e8934c6eb` |
| dossier sha256 | `a486f999e9cf2bd1517c0d7be1382b9e3aa48610ad230932b55b8ca93fb79cf7` |
| tree checkpoint | `15791287623431383a0be16f2f009b6f94d62dac772fd208c8078b7807f0dedd` |
| final barrier | `_estado/barreras/ola8-20260920T182139.json` |

Re-derive the certificate with: `scripts/ng/certificar.sh --json | tee evidencia/v2/u23/certificacion.json | jq -e '.gates_pass==37 and .gates_total==37'` (it now re-runs: two runs over an unchanged tree give the same root). Adjudicate on `certificacion.json .ok` and the root compared with the pin above, not on the oracle alone.

## What this session did (2026-09-19 to 2026-09-20)

| step | result |
|---|---|
| Wave 4 barrier | GREEN after INV-7 (dated exception DEUDA-04 for the 7 `desktop.go` calls, frozen by the new row INV-7b = 7; `barge.go:173` through `lanzador.Command`), INV-14 (10 U-13 sidecars rewritten, originals archived) and INV-6 (plumbing): opus-345..349, seal revisions 32 and 33 |
| U-18 | CONFORME on attempt 2 after the operator-authorized writes amendment (turn 119) |
| U-19, U-20 | CONFORME on attempt 1 (turns 121, 120) |
| U-21 | operator answered A: `@xterm/xterm` 5.5.0 pinned offline, the two package files moved from U-18's writes to U-21's (the plan's single-writer gate refused the add-only form), seal revision 34; attempt 1 DISCONFORME (name-based addon guard), attempt 2 CONFORME with the judge's prototype-route finding accepted as hardening (turn 124) |
| U-22 | attempt 1 DISCONFORME (two misleading operator statements), attempt 2 CONFORME (turn 126) |
| U-23 | attempt 1 DISCONFORME (the certifier passed only on its first run), attempt 2 CONFORME (turn 128) |
| a cross-unit regression | U-20's `visor.ts` broke U-18's geometry census; repaired atomically (opus-370), all three oracles re-run rc 0 |
| MEDIDA_V5 | wave 5-6 doped units: 1.25 attempts per unit against the ≤ 1.3 target (opus-383) |

## Reservations (the operator's list)

- **R-01** B-20, B-21 and B-22 were re-run on slot 1, not slot 0: the operator's declared research surface newton-srf-perplexity holds 127.0.0.1:10020 (declarados.json; docker port and ss confirm it). Identical checks, a working Chromium bind mutant on slot 1; without the substitution gates_pass is 34. *State:* declared deviation, sound; the operator may ratify it or free port 10020 and re-run.
- **R-02** B-30's plan row applies jq -e '.verde' to evidencia/v2/u14/arranque.json, which has no .verde (prints null, rc 1); the certifier uses U-14's own oracle predicate for that file and vgates.json .verde. *State:* plan wording defect, declared in the dossier and gates-evidencia.jsonl (.completado_de) but NOT in certificacion.json or parte.json; disclosed here.
- **R-03** DEUDA-03 (U-14's paused-path estado compared with QEMU answering the certifier directly) is NOT verified: no paused guest can start in this cage (mkdir /sys/fs/srf-ng-3: permission denied). It is counted by no gate. *State:* OPEN debt, outside the 37.
- **R-04** 22 of the 37 primaries are the plan literal applied to the unit's own SEALED evidence (modes: 14 vivo, 18 evidencia_sellada, 5 mixto); the plan mutants needing a live guest, 50 live sessions or a window on :1 (B-08, B-24, B-30) were replaced by copy mutants or the units' sealed contrast runs, labelled as such; the plan's B-20 mutant (--remote-debugging-address=0.0.0.0) is inert on this Chromium and a labelled substitute runs. *State:* declared in certificacion.json .gates[] (modo) and the dossier.
- **R-05** gate B-09's mutant needs a focused window on the operator's :1: with none the gate reads no_reproducible and a clean cold re-run reads 36 (fail-closed; 1 of 14 clean judge runs, 0 of the MO's 4 runs). *State:* plan-level precondition; hardening carried (stand-in display :160-:169).
- **R-06** the real Wails/WebKitGTK window (1280x1064, 9 px border, WebGL eviction, Bind at run time) was never opened by any builder, judge or the MO; the cockpit was proven in a headless Chromium harness; src/App.svelte composes none of the U-19/U-20/U-21 components, so the shipped window shows the U-18 shell only. *State:* F-14 operator smoke check (FIRMA_OPERADOR) OPEN.
- **R-07** no terminal WebSocket fabric exists in the tree: the drawer's wire (wsstream.ts) is [TARGET] and two conflicting frame definitions exist in the corpus; U-21's guard closes a real canvas/webgl addon after the fact when loaded through Terminal.prototype.loadAddon (MO ruling against the judge, opus-380/381). *State:* carried hardening.
- **R-08** spec F-08 claims all text tokens are AAA but --text-silver on --surface-cockpit measures 6.5558:1 and --text-muted 4.185:1 (U-18's app.css, CONFORME); U-20's switch time has a thin margin (575 to 798 ms under load against 800; 640/668 quiet). *State:* operator decision: fix the spec or lift the tokens.
- **R-09** the U-22 guides are not catalog-resolvable: the registry books glob does not cover guias/ng/ (BLQ-NG-12, tier-2, operator-owned); the free prose of the operator's retry rules is outside the guides' checker. *State:* OPEN operator item.
- **R-10** the certifier is hardened but not adversary-proof: no flock on concurrent runs, symlinks under evidencia/v2 and a poisoned PATH are not detected, 13 of the last judge's 16 mutants of certificar.sh stay green under the 66 autopruebas; the anchor against a forged tree is the plan sha and the n1 root pinned OUTSIDE the tree (this file and the Plaza record). *State:* carried hardening (opus-404).
- **R-11** MO rulings taken AGAINST a judge's recommendation, each with its reasoning in the Plaza: U-21 attempt 2 CONFORME (opus-380/381), U-22 attempt 1 DISCONFORME (opus-388), U-23 attempt 2 CONFORME (opus-403/404); and MO edits of CONFORME units' files under the operator's mandate: barge.go (opus-347), U-13 sidecars (opus-348), U-20 visor.ts (opus-370). *State:* declared; the operator may reopen any of them.
- **R-12** the harness _estado/sondas/verificar_unidad.py misreads a unit whose instrument writes into evidencia/v2/uNN/ by itself (U-23 read rc 2); the plan's literal was run directly instead. *State:* instrument note.

## What the operator has to do or decide

1. **F-14 smoke check** of the real Wails window (`cockpit/build/bin/srf-cockpit`): size, border, one GL context, and the fact that the shell does not yet compose the stack, the cards or the drawer.
2. **BLQ-NG-12**: extend the catalog registry's books glob to `guias/ng/GUIA-*.md` and `guias/ng/RUNBOOK-*.md` and rebuild the index (29 books expected).
3. **R-01**: ratify the slot-1 substitution for B-20/B-21/B-22, or free port 10020 and re-run.
4. **R-08**: fix the spec's AAA claim or lift `--text-silver` and `--text-muted` in U-18's `app.css`.
5. **R-03**: DEUDA-03 needs an environment where a paused guest can start (outside this cage).
6. Read the rulings the MO took against a judge (R-11) and reopen any you disagree with.

## Where everything is

Journal `LOG-CAMPANA.md` (turns 118 to 128 are this session), Plaza `~/.openfresnel/plaza/sala-opensuperficies-nextgen/` (`opus-345` to the final record), state `ESTADO-CAMPANA-OPUS.md`, certificate `evidencia/v2/u23/`, inventory `_cas/sello/INVENTARIO-ARTEFACTOS-NEXTGEN.json`, dossier `DOSSIER-CIERRE-OPENSUPERFICIES-NEXTGEN.md`, certification `CERTIFICACION-OPENSUPERFICIES-NEXTGEN.json`, verdicts `evidencia/VEREDICTO-U*-INTENTO-*.json`, rulings `evidencia/HALLAZGOS-U*-INTENTO-*.json`, verifications `_estado/verificacion/`.
