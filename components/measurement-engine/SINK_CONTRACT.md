# Measurement sink contract v0 (Medicion → emitters in ViewPoint), 3 Dec

Ruling: the operator, in vpmain-campaign/quotes/operator_1203_medicion_plumbing.txt.

Ownership:
- MAIN owns the emitters in the product tree.
- Medicion owns the adapters, the conformance checker, the cells and the judges.

Principle: emit raw native rows only. The engine projects and derives everything else. This follows the native-row → adapter → envelope pattern in `engine/contract/events.py` and `engine/ledger/sources.py`.

## Transport

- One append-only JSONL file per component per run, at `$VP_MEAS_DIR/<component>/<run_id>.jsonl`.
- Emission is off unless `VP_MEAS_DIR` is set. When it is unset the cost is one branch and nothing else: no allocation and no syscalls.
- Use one line per `write`, in `O_APPEND` mode. Never rotate a file during a run.
- Call `fsync` on close.
- No keys, no tokens and no paths under `$HOME/.config`. Nothing needs sudo.

## Row schema `vp.meas.row.v0` (canonical JSON, no NaN or Inf)

Required fields:

| Field | Type | Meaning |
|---|---|---|
| `schema` | string | Always `"vp.meas.row.v0"` |
| `component` | string | A stable id, for example `core.serve` or `adapter.frames` |
| `run_id` | string | Given by the harness through `VP_MEAS_RUN`; the emitter never invents it |
| `seq` | int | Starts at 0 and increases by 1 per file, with no gaps |
| `t_mono_ns` | int | `CLOCK_MONOTONIC` |
| `clock` | string | `"monotonic"` |
| `pid` | int | Process id of the emitter |
| `build` | string | Git commit of the binary |
| `kind` | string | See below |

`kind` values and their extra fields:

| `kind` | Extra fields |
|---|---|
| `run_open` | `argv_sha256`, `config_sha256` |
| `run_close` | `rows`, `status` (`ok`, `error` or `killed`) |
| `span` | `name`, `dur_ns`; optional `bytes`, `items` |
| `counter` | `name`, `value` (monotone counters only) |
| `gauge` | `name`, `value`, `unit` (for example RSS in KiB from `/proc/self/statm`, fds, queue depth) |
| `censored` | `name`, `reason` (`timeout`, `drop` or `backpressure`). Never drop a timed-out span silently. |

Optional fields: `pair_id`, `arm`, `order` and `block`. Only the harness passes these, through the env vars `VP_MEAS_ARM`, `VP_MEAS_PAIR` and so on, and emitters echo them unchanged.

## v0 amendment (3 Dec, requested by MAIN): optional `corr` object

The optional `corr` object is allowed on `span`, `counter`, `gauge` and `censored` rows. It lets the engine join the hops of one agent action: mvctl or vp_mcp, then the vp-direct router, Core, daemon-adapter, and QEMU or Firecracker.

The key set is closed. `sink_check` rejects unknown keys.

| Key | Type |
|---|---|
| `capsule_id` | string |
| `incarnation` | int ≥ 0 |
| `proposal_id` | string |
| `desk_run_id` | string |
| `lane` | `"cli"` or `"mcp"` |

Rules:

- Every string is non-empty and at most 128 bytes, with no `/` path components that point under `$HOME`.
- Each value is copied from the request already in hand. It is never invented or defaulted.
- Absent values are omitted. Do not write `null` or `""`.
- An empty `corr` object is forbidden; drop the field instead.

The engine never treats a missing `corr` as a join. A span without `corr` stays unjoined and is reported as a coverage gap.

## Forbidden in emitters

- Percentiles, means and rates, because derived statistics belong to the engine.
- Wall-clock timestamps used for durations.
- Sampling that depends on load. If an emitter samples at all, it uses a fixed rate declared in `run_open`.

## Seal

On `run_close` the harness writes `<run_id>.manifest.json` with these fields:

- `status` `CLOSED`
- the sha256 of each JSONL file
- the row counts
- the env snapshot of the `VP_MEAS_*` variables

The engine ingests only CLOSED manifests.

## Conformance

Medicion supplies `tools/sink_check.py` with golden fixtures. MAIN runs it in its tests. The writers of a unit never edit the checker or the judge.

## Engine-agnostic consumption (operator, 3 Dec: quotes/operator_1203_plumbing_multi_engine.txt)

The sink belongs to no single engine. Medicion, Toro or any other operator engine reads the same CLOSED manifests and JSONL files, read-only, through its own adapter. The emitters never change for a new engine.

When two engines measure the same cell:
1. The estimand and the operands are pre-registered first.
2. Each engine reduces the same sealed rows independently.
3. Disagreements are reported, never averaged away. This is the comparator pattern of dual cell 1, fixtures/dual/.

A result that only one engine can measure is labelled with that engine and is never treated as cross-checked.
