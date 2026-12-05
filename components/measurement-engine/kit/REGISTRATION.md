# Connect a component

1. **Register the boundary.** Use one registration line per stream. Supply the actual native entry point, units and independent endpoint. Keep job, shot, frame and occurrence identities in digest-pinned companions. The closed `corr` keys are `capsule_id`, `incarnation`, `proposal_id`, `desk_run_id` and `lane`. Follow the [sink contract](../SINK_CONTRACT.md).

   ```text
   component | owner | entry_point | schema | build_pin | operations_and_units | clock_domain | corr_sources | consumers | workload_and_assignment | oracle_and_sidecar_pins | golden_fixture | negative_control
   ```

   Use these fields as keys in [`registry.jsonl`](registry.jsonl), one JSON object per line. Record unavailable evidence as `"ABSENT"`. Fixture paths are relative to the component directory. Source coordinates refer to the recorded `build_pin`.

2. **Instrument the operation and its terminal outcome.** Use the sink operations `open`, `span`, `counter`, `gauge`, `censored` and `close`. Wrap the outer request and record raw durations, bytes, items, failures and timeouts. Record writer time in `t_mono_ns` and operation duration in `dur_ns`. Derive percentiles and rates in the reader.
3. **Run conformance.** With `VP_MEAS_DIR` unset, verify normal product behavior and the absence of sink I/O. With emission enabled, exercise concurrent append, gapless sequence, privacy, drop accounting, timeout censoring and missing correlation. Reopen a golden seal twice and compare receipts byte for byte. Require whole-run refusal for `RUN_CLOSE`, `HOME_PATH`, `SEQ_GAP`, `MANIFEST_SHA` and `CLOCK_INVALID`. A foreign correlation stays unjoined.

   Declare the expected roster in the registry before running conformance. Each row has an `expected_in_runs` list of sealed run IDs that require that stream. Use `[]` for a registered stream that is optional for every listed run. A run with no declared expected roster is refused.

   From the component directory, write the receipt outside the input run directory.

   ```sh
   PYTHONPATH=src python3 -m kit.conformance "$run_dir" --out "$receipt"
   ```

   Add `--manifest "$manifest"` to select an explicit seal or `--registry "$registry"` to use a candidate registry. The receipt includes `ok`, `findings`, `summary_sha256`, `unregistered_streams` and `missing_streams`. The digest covers the exact summary bytes emitted by the reader, including the final newline. The digest is null when admission fails before projection.

4. **Consume a real candidate run.** Freeze assignment, workload, build roster, estimand, native oracle and control before launch. Give each registered reader the same seal and companion pins. Retain its summary, independent readback and control result. Count the component only when its required readers have returned them.
