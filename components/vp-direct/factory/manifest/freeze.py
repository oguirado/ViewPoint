"""Export the Phase F owner policy and its locally pinned factory sources."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from manifest import ASSET_FACTORY, REPO, TOOL, _contracts, _validation
else:
    from .manifest import ASSET_FACTORY, REPO, TOOL, _contracts, _validation


DESTINATION = Path(__file__).with_name("owner_matrix_phase_f.json")
FACTORY_REVISION = "733b849aa07a2a3f8e42ecb9744747118e59088f"


def _source_bytes(pin):
    path = (REPO / pin["path"]).resolve(strict=True)
    if not path.is_relative_to(ASSET_FACTORY.resolve()):
        raise ValueError(f"Factory source is outside the checkout: {pin['path']}")
    raw = path.read_bytes()
    if (sha256(raw).hexdigest() != pin["sha256"]
            or not 1 <= pin["line_start"] <= pin["line_end"] <= len(raw.splitlines())):
        raise ValueError(f"Factory source pin changed: {pin['path']}")
    return raw


def matrix():
    args, _, _, policy = _contracts()
    rows = {}
    for op, row in policy.items():
        binding = row["binding"]
        if row["binding_sha256"] != _validation.binding_digest(op, binding):
            raise ValueError(f"Invalid binding digest for {op}")
        _source_bytes(binding["source"])
        details = row["factory"]
        if "native_entry" in details:
            _source_bytes(details["native_entry"]["source"])
        if "parameter_contract" in details:
            _source_bytes(details["parameter_contract"])
        export = dict(row, arguments=args["$defs"][f"{op}.args"],
                      reply=args["$defs"][f"{op}.result"])
        for stem, resource in (("args", export["arguments"]), ("reply", export["reply"])):
            if row[f"{stem}_schema_sha256"] != sha256(_validation.canonical_bytes(resource)).hexdigest():
                raise ValueError(f"Invalid {stem} schema digest for {op}")
        if "slot_contract" in details:
            slot = json.loads(_source_bytes(details["slot_contract"]))
            export["slot_schema"] = slot
        rows[op] = export
    args_sha256 = sha256(_validation.canonical_bytes(args)).hexdigest()
    return {
        "schema": "vp.factory_owner_matrix/phase-f",
        "tool": TOOL,
        "factory_revision": FACTORY_REVISION,
        "args_schema_sha256": args_sha256,
        "artifact_ref": _validation._store()["urn:vp.artifact_ref:v1"],
        "selectors": list(rows),
        "slots": {row["factory"]["slot"]: op for op, row in policy.items() if "slot" in row["factory"]},
        "ops": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args(argv)
    raw = _validation.canonical_bytes(matrix())
    if options.check:
        if DESTINATION.read_bytes() != raw:
            print("Frozen factory owner matrix is stale", file=sys.stderr)
            return 1
    else:
        DESTINATION.write_bytes(raw)
    print(sha256(raw).hexdigest(), DESTINATION)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
