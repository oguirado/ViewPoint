<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# LAND-L2 · Studio rig product landing

Product code is in `components/studio/rig` on `feat/studio-pipeline`. The supplied worktree is at `origin/main` (`4ebcabab490c345a1ad725fc34ce86164c4635a9`). The local `main` ref has no common ancestor with this checkout. [Usage](/home/OPERATOR/Documentos/publish/wt-studio-pipeline/components/studio/rig/USAGE.md) · [Manifest](MANIFEST.json)

| Source | Source status | Product entry point |
|---|---|---|
| `STUDIO-RIG-TEMPLATE` | `PASS_TEMPLATE_ISOLATED` | `cli.py template --method auto` |
| `STUDIO-RIGID-SKIN` | `PASS_RIGID_SKIN_CPU_REPLAY` | `cli.py template --method rigid`, `cli.py rigidity` |
| `STUDIO-UNIRIG-PROD` | `HOLD`, `template_step_distorts_lower_shell` | `cli.py unirig-plan`, `cli.py unirig-transfer` |
| `STUDIO-UNIRIG-DIAG` | Harness ready, GPU diagnosis `PENDING` in source result | `cli.py diagnose-prepare`, `cli.py diagnose-report` |
| `STUDIO-RIG-FIT` | `PASS_CPU` | `cli.py weld` |
| `E2E-BINDFIX` | `PASS_OFFLINE_BIND_RECOMPUTATION` | `cli.py bindfix` |
| `studio-next/pose-oracle` | `candidate_rejected` against `run-mck55gvf`, production `WITHHELD` | `pose/oracle` |

`check.sh positive` exited 0 with 17 passing tests [MEASURED]. `check.sh negative` exited 1 after `rigidity_exceeded` at 53.557 mm [MEASURED] against 0.5 mm [TARGET]. Invalid mode exited 2 [MEASURED]. The 8 GiB systemd test scopes left at least 20.55 GiB projected headroom [MEASURED]. [Positive receipt](check-positive.log) · [Negative receipt](check-negative.log) · [Invalid receipt](check-invalid.log)

Archived CPU replay passed auto and rigid modes. Auto produced 31,764 triangles with 20.20% peak local hull loss [MEASURED], and repeated its GLB and report byte for byte. Rigid produced 36,122 triangles with a 0.121 µm bind bound [MEASURED]. The archived UniRig transfer produced a 0.061 µm bind bound and reproduced `HOLD` with rc 1 [MEASURED]. [Archived replay](check-archived.log)

The auto-weight implementation reconstructs Blender bone heat from the archived weighting receipt and uses a chassis constraint to prevent limb-weight leakage. UniRig inference uses an authorized external provider. Fresh provider invocations were 0 [MEASURED]. Contract stubs and a matching `LAND-L2` row in `RP4_UNITS.jsonl` are AUSENTE. The supplied `wave/oneshot-inputs/task.md` is the unit contract.
