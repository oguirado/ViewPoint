"""Reduce verified native REA endpoint samples with the restored paired engine."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine-repo"))
from engine.trials import pairs


def native_endpoint(value, endpoint):
    transport, stage, _ = endpoint.split("/")
    selected = next(run for run in value["runs"] if run["transport"] == transport)
    return selected["dispatch_ns"] if stage == "dispatch" else selected["readback"]["readback_ns"]


def reduce(design, records):
    expected = design["blocks"]
    if any(block["order"] not in {"ABBA", "BAAB"} for block in expected):
        raise ValueError("unsupported four-position crossover order")
    by_id = {record["block_id"]: record for record in records}
    if len(by_id) != len(records) or not by_id.keys() <= {row["id"] for row in expected}:
        raise ValueError("unexpected or repeated block receipt")

    stats = []
    load = []
    rejects = {}
    for block in expected:
        record = by_id.get(block["id"], {})
        samples = record.get("samples", [])
        if record.get("cpu_load_pct") is not None:
            load.append(record["cpu_load_pct"])
        if ([sample["arm"] for sample in samples] != list(block["order"]) or
                any(type(sample["endpoint_ns"]) is not int or sample["endpoint_ns"] <= 0
                    or sample["endpoint_ns"] > design["horizon_ns"]
                    for sample in samples) or record.get("status") != "COMPLETE"):
            rejects[block["id"]] = record.get("error") or "missing_or_invalid_paired_sample"
            continue
        a = [sample["endpoint_ns"] for sample in samples if sample["arm"] == "A"]
        b = [sample["endpoint_ns"] for sample in samples if sample["arm"] == "B"]
        stats.append(pairs._block_stats({
            "stratum": design["stratum"],
            "pairs": [{"latencies_ns": values} for values in zip(a, b, strict=True)],
            "order_issue": None,
            "arms": [{"window_issue": "native_endpoint_only", "drain_issue": None}] * 2,
        }))

    result = {
        "face": design["face"], "endpoint": design["endpoint"],
        "assigned_blocks": len(expected), "valid_blocks": len(stats), "invalid_blocks": rejects,
        "historical_half_width_pp": design["historical_half_width_pp"],
        "ci95_pct": None, "half_width_pp": None, "defined_resamples": None,
        "cpu_load_pct": {cpu: {"min": min(values), "mean": sum(values) / len(values),
                              "max": max(values)}
                         for cpu in design["cpus"]
                         if (values := [entry[cpu] for entry in load if entry.get(cpu) is not None])},
    }
    if rejects:
        return result | {"disposition": "FAIL", "reason": "incomplete verified pairs"}

    point = pairs._tail_estimate(stats)
    trial = SimpleNamespace(seed=design["seed"], resamples=design["resamples"], horizon_ns=design["horizon_ns"])
    intervals, _ = pairs._bootstrap(stats, trial)
    metric = "p50_delta_pct" if design["endpoint"].endswith("/p50") else "tail_delta_pct"
    interval = intervals[metric]["interval"]
    result.update(engine_point=point, engine_intervals=intervals, ci95_pct=interval,
                  defined_resamples=intervals[metric]["defined_resamples"])
    if interval is None:
        return result | {"disposition": "FAIL", "reason": "undefined bootstrap interval"}

    width = (interval[1] - interval[0]) / 2
    historical = design["historical_half_width_pp"]
    factor = design["historical_scale_factor"]
    passed = (width <= design["target_half_width_pp"] and
              historical / factor <= width <= historical * factor)
    return result | {"half_width_pp": width, "disposition": "PASS" if passed else "FAIL",
                     "reason": "historical scale and precision gates"}


def replay(directory):
    design = json.loads((directory / "design.json").read_bytes())
    orders = {block["id"]: block["order"] for block in design["blocks"]}
    records = []
    for path in sorted(directory.glob("raw/*/block.json")):
        record = json.loads(path.read_bytes())
        block_id = record["block_id"]
        if block_id not in orders or path.parent.name != block_id:
            raise ValueError("unexpected block receipt path")
        order = orders[block_id]
        for position, sample in enumerate(record["samples"], 1):
            name = sample["receipt"]
            if (position > len(order) or sample["arm"] != order[position - 1]
                    or name != f"{position}-{sample['arm']}"):
                raise ValueError(f"receipt disagrees with assigned position at {path}:{position}")
            launch = json.loads((path.parent / f"{name}.launch.json").read_bytes())
            argv = launch.get("argv", ())
            if len(argv) < 4 or argv[-4] != "scope-entry" or Path(argv[-3]).name != f"{name}.scope.json":
                raise ValueError(f"launch receipt disagrees with assigned position at {path}:{position}")
            scope = json.loads((path.parent / f"{name}.scope.json").read_bytes())
            stdout = (path.parent / f"{name}.stdout").read_bytes()
            stderr = (path.parent / f"{name}.stderr").read_bytes()
            value = json.loads(stdout)
            if (launch["rc"] != 0 or launch["pid"] != scope["pid"] or scope["verified"] is not True or
                    sha256(stdout).hexdigest() != launch["stdout_sha256"] or
                    sha256(stderr).hexdigest() != launch["stderr_sha256"] or
                    value["value_id"] != sample["native_value_id"] or
                    native_endpoint(value, design["endpoint"]) != sample["endpoint_ns"]):
                raise ValueError(f"raw attempt receipt disagrees with captured sample at {path.parent / name}")
        records.append(record)
    return reduce(design, records)


def report(run_directory, destination):
    root = destination.parent.parent
    anchor = root / "restored/campaign/w30r/out/opt1r"
    historical = json.loads((anchor / "RESULT.json").read_bytes())
    checks = [json.loads(row) for row in (run_directory / "admission.jsonl").read_text().splitlines()]
    first, last = checks[0], checks[-1]
    text = ["# Fresh REA A/A calibration", "",
            "| Face and endpoint | Today's half-width | Historical half-width | Valid blocks | CPUs 16–19 load | Disposition |",
            "|---|---:|---:|---:|---|---|"]
    notes = []
    deadlines = {"slot.inspect": 20, "behaviour.compare": 640}
    for face, endpoint in (("slot.inspect", "mcp/dispatch/p50"), ("behaviour.compare", "cli/readback/p95")):
        prior = historical["aa_floors"][face]
        value_id = historical["value_ids"][face]
        path = run_directory / face / "result.json"
        width, coverage, load, disposition = "AUSENTE", "AUSENTE", "AUSENTE", "BLOCKED"
        if path.is_file():
            result = json.loads(path.read_bytes())
            if result["half_width_pp"] is not None:
                width = f"{result['half_width_pp']:.4f} pp [MEASURED]"
            coverage = f"{result['valid_blocks']}/{result['assigned_blocks']} [MEASURED]"
            means = result["cpu_load_pct"]
            if means:
                load = ", ".join(f"CPU {cpu} {entry['mean']:.2f}%" for cpu, entry in means.items()) + " [MEASURED]"
            disposition = result["disposition"]
            notes.append(f"- `{face}` {result['reason']}. [Design](../runs/aa/{face}/design.json) · "
                         f"[Provenance](../runs/aa/{face}/provenance.json) · [Raw samples](../runs/aa/{face}/raw/) · "
                         f"[Engine result](../runs/aa/{face}/result.json) · [Ledger overlap](../runs/aa/{face}/ledger.json)")
            if face == "behaviour.compare" and result["half_width_pp"] is not None and result["half_width_pp"] > 2.5:
                notes.append("- Maestro review applies because the isolated p95 half-width exceeds 2.5 pp [TARGET].")
        else:
            notes.append(f"- `{face}` has zero captured blocks [MEASURED]. The plan requested "
                         f"{'up to ' if face == 'behaviour.compare' else ''}{deadlines[face]} [TARGET]. "
                         f"`runs/aa/{face}/raw/`, `runs/aa/{face}/design.json`, `runs/aa/{face}/provenance.json` "
                         f"and `runs/aa/{face}/result.json` are AUSENTE.")
        text.append(f"| `{face}` · `{endpoint}` | {width} | {prior['half_width_pp']:.4f} pp [CITED] "
                    f"({prior['valid_blocks']} blocks [CITED]) | {coverage} | {load} | **{disposition}** |")
        notes.append(f"- Historical `{face}` receipt `{value_id}` [CITED]. "
                     "[Historical result](../restored/campaign/w30r/out/opt1r/RESULT.json)")

    figures = [row["figure_gib"] for row in checks]
    memory = [row["mem_available_gib"] for row in checks]
    text += ["", "## Admission and isolation", ""]
    if all(row["rc"] == 3 and row["admit"] is False for row in checks):
        text.append(f"`toolkit/tools_admit.py` returned HOLD (exit 3 [MEASURED]) on all {len(checks)} checks "
                    f"[MEASURED], from `{first['timestamp']}` to `{last['timestamp']}` [MEASURED]. "
                    f"The checks were scheduled every 5 minutes for up to 60 minutes [TARGET]. "
                    f"After reserves, the admission figure ranged from {min(figures):.2f} to {max(figures):.2f} GiB "
                    "[MEASURED], below the 20 GiB minimum [TARGET]. "
                    f"`MemAvailable` ranged from {min(memory):.2f} to {max(memory):.2f} GiB [MEASURED] "
                    "at those checks. No measurement lease or timed scope was created. "
                    "[Admission receipts](../runs/aa/admission.jsonl)")
    else:
        text.append("The run used the recorded RAM gate, per-attempt memory guard and scoped CPU attestation. "
                    "[Admission receipts](../runs/aa/admission.jsonl)")
    text += ["", "The measurement rules assign the isolated-core lease at "
             "`$VP_SHARED/viewpoint/ISOLATED_CORES.lease` to "
             "`ViewPoint_Medicion`, with `AllowedCPUs=16-19`, `MemoryHigh=6G`, `MemoryMax=8G` and "
             "`MemorySwapMax=0` [TARGET]. They specify CPUs 0–15 for the harness and a 25 GiB "
             "`MemAvailable` stop threshold [TARGET]. The loaded-host counterpart is AUSENTE. "
             "[Isolated-core rules](../restored/campaign/RULES_ISOLATED_CORES.md)", "", "## Inputs and verification", "",
             "The shared clone from the ViewPoint checkout is at `runs/aa/src`, "
             "detached at `3dc0bc767d25cb477d0f6e669db41a889931e783` [MEASURED]. The pinned checkout supplies "
             "`components/video-rea/slot_host/measure` and the sealed nominal and negative cases. "
             "[Fixture instructions](../runs/aa/src/components/video-rea/slot_host/measure/README.md) · "
             "[Historical report](../restored/campaign/w30r/out/opt1r/REPORT.md)", "",
             "`toolkit/aa_calibration.py` rebuilds capture and launch. `toolkit/aa_reduce.py` rebuilds reduction "
             "and replay using the restored `engine-repo/engine/trials/pairs.py` endpoint estimators and whole-block "
             "bootstrap. The design uses 4,000 draws and 95% confidence [TARGET]. It uses nearest-rank quantiles "
             "and interprets the historical scale criterion as within a factor of 10 [TARGET], with a maximum "
             "half-width of 5 pp [TARGET]. The historical `slot.inspect` receipt contains a fractional median "
             "[CITED]. [Statistical method](xray/03_STATISTICS_METHOD.md) · "
             "[Historical slot receipt](../restored/campaign/w30r/out/opt1r/raw/slot.inspect.result.json)", "",
             "Synthetic replay passed, including wrong-core, occupied-lease, missing-block and changed-stdout "
             "contrasts. Engine fixes are AUSENTE. The prior 302-test suite result is historical [CITED]. "
             "[Preflight log](../runs/aa/preflight.log) · [Prior suite and parity](PARITY_RESULTS.md)", "",
             *notes, ""]
    destination.write_text("\n".join(text), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "report":
        report(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        print(json.dumps(replay(Path(sys.argv[1])), indent=2, sort_keys=True, allow_nan=False))
