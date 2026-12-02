# LAND-CIPORT

Uncommitted changes in `/home/OPERATOR/Documentos/publish/wt-studio-pipeline` on `feat/studio-pipeline` at `a6468fa4a4809f250f3c79d364c9e2ef83c915f3` [MEASURED]. Both `test_layout_and_clay_cli_make_reopenable_artifacts` and `test_missing_evidence_resumes_without_repeating_passed_parents` initially failed with `effective_scope_mismatch` [MEASURED]. The motion-scene fixture now supplies declared scope and RAM readings to the CLI and background Blender worker. The production CLI validates the kernel readings. A direct production layout succeeded in the admitted scope and returned a structured refusal in the mismatched scope [MEASURED].

| Component | 8 GiB scope, passed/run [MEASURED] | 16 GiB scope, passed/run [MEASURED] | Hosted command replay, passed/run [MEASURED] |
|---|---:|---:|---:|
| `look` | 7/7 | 7/7 | 6/6 |
| `rig` | 17/17 | 16/17 | 15/15 |
| `motion_scene` | 9/9 | 9/9 | 9/9 |
| `production` | 19/19 | 19/19 | 18/18 |
| **Total** | **52/52** | **51/52** | **48/48** |

The scope matrix ran `python3 -B -m unittest discover -s tests` from each component directory. `test_oracle_compares_explicit_native_scene_inputs` requires an effective 8 GiB scope and reported `effective_scope_mismatch` in the 16 GiB run. The rig synth case passed after retrying its `ram_admission_hold` [MEASURED].

The `studio` job in `.github/workflows/ci.yml` runs the hosted test selection during CI. Its local replay used the installed dependencies and an unavailable user systemd bus. GitHub-hosted execution and dependency installation are AUSENTE. The job logs the host prerequisites for `test_build_resume_and_vision_disposition`, `test_oracle_compares_explicit_native_scene_inputs`, `test_oracle_synth_reopens_fixture_and_measures_neutral_bind`, and `test_episode_background_render_archive_restore_and_resume`.

`./check.sh positive` returned `0` [MEASURED]. `./check.sh negative` returned `1` [MEASURED] after confirming `effective_scope_mismatch` against the measured 16 GiB cap. `./check.sh matrix` returned `0` [MEASURED] after verifying the expected rig refusal and all other outcomes. The commands and receipt hashes are in [MANIFEST.json](MANIFEST.json). Contract stubs are AUSENTE.
