"""Validate synthetic Go evidence and planted negatives against the local contracts."""

import copy
import json
import sys
from collections import defaultdict
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(log_path):
    root = Path(__file__).resolve().parents[2]
    v03 = load(root / "contracts/v0.3/docker_managed_contract.schema.json")
    v04 = load(root / "contracts/v0.4/docker_capsule_contract.schema.json")
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in (v03, v04)
    )
    validator = Draft202012Validator(v04, registry=registry)
    output_by_test = defaultdict(list)
    with log_path.open(encoding="utf-8") as log:
        for line in log:
            row = json.loads(line)
            if row.get("Test") and row.get("Action") == "output":
                output_by_test[row["Package"], row["Test"]].append(row["Output"])
    samples = {}
    marker = "U1_JSON "
    for chunks in output_by_test.values():
        for line in "".join(chunks).splitlines():
            if marker in line:
                sample, payload = line.split(marker, 1)[1].split(" ", 1)
                if sample in samples:
                    raise ValueError(f"duplicate evidence sample {sample}")
                samples[sample] = json.loads(payload)
    required = {"attempt", "receipt", "config_only", "recovered", "nil_ledger", "psi_refusal"}
    if not required <= samples.keys():
        raise ValueError(f"missing evidence samples: {sorted(required - samples.keys())}")
    for name, sample in sorted(samples.items()):
        validator.validate(sample)
        print(f"PASS U1 emitted {name}")

    complete = samples["attempt"]
    receipt = samples["receipt"]
    if receipt != complete["receipts"][0]:
        raise ValueError("standalone receipt differs from receipt embedded in attempt evidence")
    for name, record in {
        "container_binding": complete["binding"]["container"],
        "command_summary": receipt["command"],
        "artifact_ref": receipt["artifacts"][0],
        "custody_event_body": complete["events"][0],
        "recording_summary": complete["recording"],
        "teardown_summary": samples["recovered"]["teardown"],
    }.items():
        reference = {"$ref": f"{v03['$id']}#/$defs/{name}"}
        Draft202012Validator(reference, registry=registry).validate(record)
        print(f"PASS v0.3 compatibility {name}")

    scope_drift = copy.deepcopy(complete)
    scope_drift["binding"]["cap_proof"]["scope"] = "/sys/fs/cgroup" + complete["binding"]["cap_proof"]["scope"]
    config_work = copy.deepcopy(samples["config_only"])
    config_work["receipts"] = [receipt]
    release_unknown = copy.deepcopy(samples["recovered"])
    release_unknown["witness"]["verdict"] = "held_unknown"
    psi_code = copy.deepcopy(complete)
    psi_code["events"][0]["refusal_code"] = "PSI_PRESSURE_EXCEEDED"
    for name, bad in {
        "mount-prefixed scope": scope_drift,
        "work with config-only proof": config_work,
        "release with held_unknown witness": release_unknown,
        "v0.3 PSI refusal code": psi_code,
    }.items():
        if validator.is_valid(bad):
            raise ValueError(f"schema accepted planted negative {name}")
        print(f"PASS U1 rejects {name}")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
