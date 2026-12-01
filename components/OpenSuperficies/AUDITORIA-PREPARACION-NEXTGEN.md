<!-- AUDITORIA: FASE 0 cold audit before metaorchestration · OpenSuperficies Next-Gen -->
<!-- auditor: Claude Opus 5 (opus5-estratega) · 2026-09-16 -->
<!-- mandate: PROMPT_SOBERANO_CLAUDE_OPUS_AUDITORIA_Y_SELLADO_FINAL.xml sha256 3a37afa5f69ebb17025ee94f0387e800788a47dbb75bba35636e091b2739e5f9 -->

# FASE 0 READINESS AUDIT · OPENSUPERFICIES NEXT-GEN

## 1. Verdict

**RATIFIED FOR WAVE-0 DISPATCH, AFTER CORRECTION.** The envelope's baseline was re-measured claim by claim; 9 of its 13 assertions held, 4 were wrong or incomplete and are corrected below. Seventeen defects in the v3.0 plan, the adapter and the enrichment pack were found and fixed; every fix was re-verified by instrument. The only item that still gates a wave-0 unit is operator question OQ-3 (network download of a kernel tarball for U-24).

## 2. Envelope baseline, claim by claim

| # | claim in the envelope | host measurement 2026-09-16 | result |
|---|---|---|---|
| 1 | plan v3.0 sha `16dfbad2…`, 75,251 B | identical | held (now superseded by v3.1) |
| 2 | spec sha `3aec0cac…`, 30,407 B | identical | held (superseded by v1.1) |
| 3 | handover sha `cc272747…`, 9,900 B | identical | held (superseded by v1.1) |
| 4 | adapter v2.0.0 sha `390e93cd…` | identical; content defective (A-01…A-05 below) | held as a hash, corrected as content (v2.1.0) |
| 5 | pack:enrich sha `67a6f19d…`, "Tier M, sealed", all 24 units grounded | hash identical, 2,904 tok; gate map wrong for most units, two paths invented, CPU misidentified, several citations unresolvable | **refuted as grounding**; v2 emitted |
| 6 | research sha `db4efe99…`, 49,545 B | identical; 12,140 tok | held |
| 7 | `PARADA.txt` = `LIBRE 2026-09-16T10:43:29+02:00` in repo and room | identical bytes in both | held |
| 8 | room `sala-opensuperficies-nextgen` + symlink `sala-opensuperficies-v2` | present; six ledgers, `prompts/`, `evidencia/` | held; `verificador.jsonl` added by the protocol |
| 9 | catalog domain `opensuperficies`: 25 books, 10 rows, 72 ms | 25 books, **0 nodes**, 10 rows, 827,201 B; cached build 0 ms | held with limitation (no node retrieval) |
| 10 | Newton 3.9.1 sha `78d3c092…` | identical; binary reinstalled 09:49 (the earlier pin `061c335a…` is stale) | held |
| 11 | "20 Neoverse-V2 cores (10 X925 + 10 A725)" | 10 × `0xd85` Cortex-X925 on CPUs 5-9,15-19; 10 × `0xd87` Cortex-A725 on CPUs 0-4,10-14 | **refuted wording** (not Neoverse-V2) |
| 12 | `/dev/kvm` O_RDWR OK; `/dev/vhost-vsock` EACCES | reproduced | held |
| 13 | geometry: 1280 × 1064 window, 1271 innerWidth, canvas 1280 × 1024 / 1280 × 2088 "multiple of 16" | X screen 3840 × 2160 at 119.88 Hz confirmed; 1280 > 1271 and 2088 = 16 × 130.5 | **corrected** to 1264 × 1024 and 1264 × 2080 |
| 14 | Perplexity blueprint (user-net `restrict=on`, virtio-serial UDS, seccomp sandbox, X925 pinning, `pmu=off`) | full flag set executed paused under KVM inside the cage: `query-kvm` enabled, `Seccomp_filters` 1 → 2, `hostfwd` listening on 127.0.0.1, four `CPU n/KVM` threads pinned 1:1 to 5-8, QMP `quit` rc 0, 0 residues | **certified for the host side**; guest boot pending U-24 |
| 15 | "FASE 0 all 4 steps closed" | steps 1-2 closed; steps 3-4 closed with defects; FASE 0 instruments and seal absent | closed by this audit |

## 3. Defects found and fixed

| id | where | defect | fix | proof |
|---|---|---|---|---|
| F-01 | plan | `git diff` oracles; the repository is not a git repository | manifest oracle `campana.sh linea-base` | `git rev-parse` fails; `linea-base` rc 0 |
| F-02 | plan | INV-4 froze `scripts/` while units wrote there | frozen set = 21 enumerated files; new files under `*/ng/` | `contexto/LINEA-BASE-V1.sha256` |
| F-03 | plan | 9 oracles called `bin/srf <verb>` before `bin/srf` existed | one `srf-<verb>` command per unit, built in its own oracle | checker `BIN` rule green |
| F-04 | plan | same-wave units editing one Go package | one package per unit; classes are separate commands | checker `G1` green |
| F-05 | plan | `go build ./...` / `./cmd/...` in parallel-wave oracles | whole-tree builds only at barriers and U-23 | checker `CMD` rule; grep |
| F-06 | plan | U-09 needed U-08's live capsule in the same wave; U-14 used U-08's dispatcher without a dependency | explicit dependencies; waves = exact Kahn levels | checker `KAHN` green; three planted mutants caught |
| F-07 | plan | `pgrep -c -f` counts its own shell | residue census by `ps -eo comm=`, docker, ss, sibling cgroups | false "3 residues" reproduced, then 0 |
| F-08 | plan | gate V-C read `Seccomp: 2`, which every cage process already shows | V-C compares `Seccomp_filters` with the cage baseline | baseline 1, QEMU 2 |
| F-09 | plan | per-capsule cgroups under the command cage | siblings under `ia.slice`; affinity instead of `cpu.max` | `EBUSY` reproduced; sibling mkdir/move/`cgroup.kill`/rmdir OK |
| F-10 | plan | B-10 relied on tracing; `ptrace` is denied | structural spawn mediation (`lanzador` + `go list -deps`) | `strace` fails with EPERM |
| F-11 | plan | blanket zero-cgo rule contradicts Wails on Linux | cockpit is the single cgo artifact behind `//go:build cockpit` | OpenNewton `build-local.sh` precedent; Wails 2.12.0, webkit2gtk-4.1 2.52.3, gcc 13.3.0 present |
| F-12 | plan | PBX assumed an `sbd` socket | `sbd` v1.0.0 CLI verbs through the launcher | `sbd version`; no socket string in its source |
| F-13 | plan + spec | conference acts `propose, concede, commit, delegate, inquire` | closed set shared by `sbd` and `apendar.py` | grep of `PlazaBook.go`, `apendar.py` |
| F-14 | plan | runtime mutant flags in product binaries | build-tag mutants | plan text |
| F-15 | adapter | nested `newton jaula` invocation; `memory: 4g` for 24 capsules; two metaorchestrators; metaorchestrator without read-only host access; no verifier stream | v2.1.0 | JSON diff; v2.0.0 archived |
| F-16 | pack | wrong gate map, invented paths, wrong CPU identity, unresolvable citations, Spanish, filename invisible to the catalog glob | pack v2, English, verified node ids, bidirectional gate check | 25 units, 37 gates, 0 mismatches |
| F-17 | corpus | `coder/websocket` labelled MIT | ISC, read from its `LICENSE.txt` | module download |

## 4. Artifacts produced or amended by this audit

| artifact | state |
|---|---|
| `PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md` | v3.1 — 25 units, 9 waves, 37 gates; checker green |
| `ESPEC-FRONTEND-COCKPIT-CLAUDE-DESIGN.md` | v1.1 — canonical geometry |
| `RELEVO-METAORQUESTACION-PLAZA-NEXTGEN.md` | v1.1 — ratified roles, FASE 0 record |
| `PROTOCOLO-PLAZA-VIVO-NEXTGEN.md` | v1.0 — live loop, schemas, skeletons, wave-0 schedule |
| `adaptador/ADAPTADOR-ENTORNO-CAMPANA.json` | v2.1.0 |
| `contexto/PAQUETE-ENRIQUECIMIENTO-CATALOGOS-OPENSUPERFICIES-V2.md` | new (v1 retained unchanged) |
| `contexto/LINEA-BASE-V1.sha256` | new |
| `go.mod` | new (module skeleton) |
| `scripts/ng/campana.sh`, `scripts/ng/verificar-plan.py` | new instruments, tested on scratch copies |
| room `prompts/PROMPT_SISTEMA_METAORQUESTADOR_OPUS5.xml` | new |
| room `prompts/PROMPT_SISTEMA_FABRICA_ANTIGRAVITY2.xml` | new |
| `PROMPT_PERPLEXITY_IMAGEN_INVITADO_MICROVM.xml` | new, optional |
| `historico/2026-09-16-plan-v3.0/` | prior versions with manifest |
| `SELLO-FASE-0-NEXTGEN.json` | seal over all of the above |

## 5. Open questions

| id | question | blocks |
|---|---|---|
| OQ-1 | EDID reports 1200 × 340 mm while X runs 3840 × 2160; is the 49" panel scaling anisotropically? | nothing (layout is in logical pixels) |
| OQ-2 | Extend the `opensuperficies` catalog books to `guias/ng/` and the root plan/spec? | nothing |
| OQ-3 | May U-24's Docker builder download a kernel.org longterm tarball? | **answered 2026-09-16: authorized by the operator** (literal recorded as `RESPUESTA_OPERADOR` in the room; FO transcribes it to the journal before U-24 is accepted) |
| OQ-4 | Keep Fable 5.1 in reserve for the whole campaign? | nothing |

## 6. Not verified here (by design)

Guest kernel boot, guest Xpra behaviour, input-to-photon latency, WebKitGTK rendering of the cockpit, and MPSC latency on this silicon are unit-level measurements (U-24, U-14, U-18…U-21, U-00). None of them is asserted in this audit.

## 7. Addendum · revision 2 of the seal (2026-09-16)

- Operator answered OQ-3: kernel download for U-24 authorized.
- Operator language mandate hardened in both system prompts and in the protocol: agents reason and write in English; only `<operator_summary_es>` is Spanish; operator literals are quoted verbatim with an English gloss.
- Answer relay added: answers given to MO are recorded as `RESPUESTA_OPERADOR` and transcribed by FO as `AUTORIZACION_OPERADOR` journal lines.
- `scripts/ng/sellar-fase0.py` added so every future re-seal is reproducible; the authoritative seal is the `SELLO_FASE_0` Plaza line with the highest id.
