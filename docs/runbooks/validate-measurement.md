# Validate a measurement run

## How do I validate a sealed measurement run whose lane correlation is wrong?

Answers: measurement sink, CLOSED manifest, JSONL seal, sink_check, CORR_LANE, optional corr, unjoined span, coverage gap.

Run the sink checker on the selected sealed run directory. A well-formed lane value outside `cli` and `mcp` produces `CORR_LANE`. A span with omitted optional `corr` stays unjoined and is a coverage gap. `components/measurement-engine/tools/sink_check.py:234` · `components/measurement-engine/SINK_CONTRACT.md:69`

### Prerequisites and input provenance

Run from the repository root. Set `RUN_DIR` to the directory of the original run selected from the harness output, or to a repository fixture for offline CI. The harness binds the opt-in `VP_MEAS_DIR` output to `VP_MEAS_RUN`. For this command, the run directory must contain the harness's sole `<run_id>.manifest.json` and its regular `<component>/<run_id>.jsonl` files. Require a `CLOSED` manifest listing all streams, their SHA-256 digests and row counts, and the `VP_MEAS_*` environment snapshot. `components/measurement-engine/SINK_CONTRACT.md:13` · `components/measurement-engine/SINK_CONTRACT.md:27` · `components/measurement-engine/SINK_CONTRACT.md:77` · `components/measurement-engine/tools/sink_check.py:372` · `components/measurement-engine/tools/sink_check.py:413`

### Check the sealed run

<!-- ci: test_validate_measurement -->
```bash
M=components/measurement-engine
python3 -B "$M/tools/sink_check.py" "$RUN_DIR" --json
```

Exit `0` and `{"ok":true,"findings":[]}` [CITED] indicate sink conformance. Exit `1` [CITED] with `ok: false` reports findings with `file`, `line`, `code` and `detail`. Exit `2` [CITED] with `ok: false` and a stderr diagnostic indicates an input error, such as a missing or ambiguous seal or an unreadable directory. Always check the exit result alongside the fields. `components/measurement-engine/tools/sink_check.py:50` · `components/measurement-engine/tools/sink_check.py:435` · `components/measurement-engine/tools/sink_check.py:446`

### Refusal and recovery

Withhold the run from analysis if validation fails. If the run is still open, wait for the harness to close it. Resolve the original run directory if the input is unreadable or ambiguous. For a manifest mismatch, obtain the intact original bundle. For invalid `corr`, locate the row by `file` and `line`, compare it with the original request, then have the emitter owner correct the producer and capture a fresh sealed run. Preserve the failed seal and rows. `components/measurement-engine/SINK_CONTRACT.md:65` · `components/measurement-engine/SINK_CONTRACT.md:77` · `components/measurement-engine/tools/sink_check.py:394` · `components/measurement-engine/tools/sink_check.py:446`

`corr` is optional on `span`, `counter`, `gauge` and `censored` rows. The permitted keys are `capsule_id`, `incarnation`, `proposal_id`, `desk_run_id` and `lane`. Copy values from the request and omit unavailable keys or the whole object when no values are available. An empty object, invalid type or value, unknown key, or invalid row placement yields a finding. If `corr` is omitted, keep the row unjoined and report the gap in correlation coverage. `components/measurement-engine/SINK_CONTRACT.md:48` · `components/measurement-engine/SINK_CONTRACT.md:69` · `components/measurement-engine/tools/sink_check.py:213` · `components/measurement-engine/tools/sink_check.py:280`

### Offline CI case

`test_validate_measurement` in the planned `tests/test_architecture_docs.py` runs the marked block with `RUN_DIR` set to `$M/tools/sink_fixtures/good` and then `$M/tools/sink_fixtures/bad/CORR_LANE`, with `M=components/measurement-engine`. The good fixture must return exit `0`, `ok: true` and no findings [TARGET]. The negative fixture must return exit `1`, `ok: false` and `CORR_LANE` at `core.serve/sink-run.jsonl:2` [TARGET]. Both fixtures carry a `CLOSED` manifest, isolating the invalid lane from a missing seal. `components/measurement-engine/tools/sink_fixtures/good/sink-run.manifest.json:1` · `components/measurement-engine/tools/sink_fixtures/bad/CORR_LANE/sink-run.manifest.json:1` · `components/measurement-engine/tools/sink_fixtures/bad/CORR_LANE/core.serve/sink-run.jsonl:2` · `components/measurement-engine/tools/sink_check.py:234`

### Live-only qualification and stewardship

Verify live emitter coverage on a sealed run from the named build and surface. For cross-component coverage, verify that the engine joined the expected hops and record any gaps. The checker establishes sink conformance. The `measurement-engine` steward maintains this page. MAIN owns the emitters, and Medicion owns the adapters, checker, cells and judges. Update this page in the same change as parser flags, output fields, the authority boundary or recovery behavior. `components/measurement-engine/SINK_CONTRACT.md:5` · `components/measurement-engine/SINK_CONTRACT.md:48` · `components/measurement-engine/SINK_CONTRACT.md:69` · `components/measurement-engine/tools/sink_check.py:446`
