"""Validate the managed Docker and capsule contract fixtures offline."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource


def load(path):
    with path.open(encoding="utf-8") as source:
        return json.load(source)


root = Path(__file__).resolve().parents[2]
paths = [
    root / "contracts/v0.3/docker_managed_contract.schema.json",
    root / "contracts/v0.4/docker_capsule_contract.schema.json",
]
schemas = {path.name.removesuffix(".schema.json"): load(path) for path in paths}
registry = Registry().with_resources(
    (schema["$id"], Resource.from_contents(schema))
    for path in sorted((root / "contracts").glob("v*/*.schema.json"))
    if "$id" in (schema := load(path))
)
checks = []
for version, name, valid_min, invalid_min in (
    ("v0.3", "docker_managed_contract", 7, 4),
    ("v0.4", "docker_capsule_contract", 8, 12),
):
    folder = root / "contracts/examples" / version
    for kind, minimum in (("valid", valid_min), ("invalid", invalid_min)):
        fixtures = sorted(folder.glob(f"{name}.{kind}.*.json"))
        plain = folder / f"{name}.{kind}.json"
        if plain.is_file():
            fixtures.append(plain)
        if len(fixtures) < minimum:
            raise SystemExit(f"FAIL {version} {name} {kind} fixture coverage: {len(fixtures)} < {minimum}")
        checks.extend((path, kind == "valid") for path in fixtures)
for name, schema in schemas.items():
    Draft202012Validator.check_schema(schema)
    print(f"PASS schema {name}")

failed = 0
for path, expect_valid in checks:
    name = path.name.split(".")[0]
    validator = Draft202012Validator(schemas[name], registry=registry)
    errors = list(validator.iter_errors(load(path)))
    if bool(errors) != expect_valid:
        print(f"PASS {path.relative_to(root)}")
        continue
    failed += 1
    print(f"FAIL {path.relative_to(root)} expected valid={expect_valid}")
    for error in errors:
        print(f"  {error.message}")
if failed:
    raise SystemExit(1)
