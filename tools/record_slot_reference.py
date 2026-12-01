#!/usr/bin/env python3
"""Record or verify the conformant Draft 2020-12 verdicts for the page fixtures.

The gate shipped in ``agents/metaviewer_agents/slots.py`` is a hand-written
subset of JSON Schema. A conformant reference validator must agree with it, and
that agreement has to be checkable where the repository's test setup runs: the
standard library alone, with no third-party package installed.

So the reference verdicts are recorded once, by a validator this file *pins*,
and bound three ways: to the shipped schema file, to the canonical fixture file
and to the digests of both. The validator itself is pinned by distribution
version and by the digest of its installed file list, and every file the
distribution's own ``RECORD`` hashes is re-read and compared before the
validation runs. A record that names a different file, a different validator or
a different file set is refused, so the record cannot drift to describing some
other tree.

    python3 tools/record_slot_reference.py --check   # verify the record
    python3 tools/record_slot_reference.py --write   # re-record it
    python3 tools/record_slot_reference.py --pin     # re-pin the validator

``--check`` needs the pinned validator, because agreement is not a property
this script can decide without one. An interpreter without it — or with a
version or file set the pin does not name — is refused as
``reference-validator-not-provisioned`` with exit 2, never reported as a pass.
"""

import base64
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / "agents" / "metaviewer_agents" / "schemas" / "sdk"

# The record is bound to these two files. They are named here, not taken from
# the record, so a record that names another file cannot choose what it pins.
SHIPPED_SCHEMA = "vp.slot.v1.schema.json"
SHIPPED_FIXTURES = "vp.slot.v1.pages.json"
SCHEMA = SDK / SHIPPED_SCHEMA
FIXTURES = SDK / SHIPPED_FIXTURES
RECORD = SDK / "vp.slot.v1.pages.reference.json"
PIN = SDK / "vp.slot.v1.reference.pin.json"

VALIDATOR = "jsonschema"
PIN_SCHEMA = "viewpoint.slot.reference.pin/v1"
MAX_BYTES = 1 << 20


class PinError(Exception):
    """One provisioning problem, named by a fixed token."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def refuse(reason, code="reference-not-verified"):
    """Write one fixed refusal record and return its exit code."""
    sys.stderr.write(json.dumps({"verdict": "refuse", "code": code,
                                 "reason": reason, "retry_after": None,
                                 "next_command": None},
                                sort_keys=True, separators=(",", ":")) + "\n")
    return 2


def _reject_duplicate_key(pairs):
    document = {}
    for key, value in pairs:
        if key in document:
            raise ValueError("duplicate object key")
        document[key] = value
    return document


def read_json(path):
    """Return one strict JSON document of at most ``MAX_BYTES`` bytes."""
    with open(path, "rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("document is above the read cap")
    return json.loads(data.decode("utf-8"),
                      object_pairs_hook=_reject_duplicate_key)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_names():
    """Return ``(schema, fixtures)`` after proving they are the shipped files."""
    if SCHEMA.name != SHIPPED_SCHEMA or FIXTURES.name != SHIPPED_FIXTURES:
        raise PinError("reference-source-unbound")
    return SCHEMA, FIXTURES


def _record_entries(dist):
    """Return ``[[path, sha256]]`` for the files ``dist``'s RECORD hashes.

    Bytecode caches are excluded: an import rewrites them, so they identify
    nothing. Every remaining entry is re-read and compared with its recorded
    digest, so a modified installed file is refused instead of trusted.
    """
    entries = []
    for item in dist.files or ():
        if "__pycache__" in item.parts or item.suffix == ".pyc":
            continue
        recorded = item.hash
        if recorded is None or recorded.mode != "sha256":
            continue
        try:
            data = Path(dist.locate_file(item)).read_bytes()
        except OSError:
            raise PinError("installed-file-missing") from None
        raw = hashlib.sha256(data).digest()
        # RECORD carries the digest urlsafe-base64 encoded and unpadded.
        if base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != recorded.value:
            raise PinError("installed-file-changed")
        entries.append([item.as_posix(), raw.hex()])
    entries.sort()
    return entries


def _files_digest(entries):
    """Return the digest of one verified file list, or ``None`` when empty."""
    if not entries:
        return None
    material = json.dumps(entries, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def package_identity(name):
    """Return one installed distribution's verified identity."""
    from importlib.metadata import PackageNotFoundError, distribution

    try:
        dist = distribution(name)
    except PackageNotFoundError:
        raise PinError("distribution-not-installed") from None
    entries = _record_entries(dist)
    return {"name": name,
            "version": dist.version,
            "files": len(entries),
            "files_sha256": _files_digest(entries)}


def required_packages():
    """Return the validator and the distributions it requires, extras aside."""
    from importlib.metadata import requires

    names = [VALIDATOR]
    for requirement in requires(VALIDATOR) or ():
        if "extra ==" in requirement:
            continue
        name = requirement
        for marker in ("[", " ", "<", ">", "=", "!", "~", ";"):
            name = name.split(marker)[0]
        name = name.strip()
        if name and name not in names:
            names.append(name)
    return names


def verified_packages():
    """Return the pin's packages after proving each one is the pinned install."""
    document = read_json(PIN)
    pinned = document.get("packages")
    if (document.get("schema") != PIN_SCHEMA or not isinstance(pinned, list)
            or not pinned or document.get("validator") != VALIDATOR):
        raise PinError("reference-pin-malformed")
    resolved = []
    for entry in pinned:
        if not isinstance(entry, dict) or type(entry.get("name")) is not str:
            raise PinError("reference-pin-malformed")
        current = package_identity(entry["name"])
        if current["version"] != entry.get("version"):
            raise PinError("distribution-version-unpinned")
        if current["files_sha256"] != entry.get("files_sha256"):
            raise PinError("distribution-files-unpinned")
        resolved.append(current)
    return resolved


def provisioning_problem():
    """Return the fixed token for why the pinned validator is unusable."""
    try:
        verified_packages()
    except PinError as error:
        return error.reason
    except (OSError, ValueError):
        return "reference-pin-unreadable"
    try:
        from jsonschema import Draft202012Validator  # noqa: F401
    except Exception:
        return "reference-validator-not-importable"
    return None


def provisioning():
    """Return ``(validator, identity)``, or ``(None, reason)`` when unpinned."""
    problem = provisioning_problem()
    if problem is not None:
        return None, problem
    from jsonschema import Draft202012Validator

    resolved = verified_packages()
    validator = next(entry for entry in resolved
                     if entry["name"] == VALIDATOR)
    return Draft202012Validator, {
        "validator": VALIDATOR,
        "version": validator["version"],
        "files_sha256": validator["files_sha256"],
        "packages": resolved,
    }


def evaluate():
    """Return ``(record, problem)``; exactly one of them is ``None``."""
    validator_class, identity = provisioning()
    if validator_class is None:
        return None, identity
    try:
        schema_path, fixtures_path = _source_names()
        root = read_json(schema_path)
        fixtures = read_json(fixtures_path)
    except (OSError, ValueError):
        return None, "fixtures-or-schema-unreadable"
    except PinError as error:
        return None, error.reason
    # The validation root keeps the shipped ``$defs`` beside the ``$ref`` so the
    # local references resolve exactly as they do in the shipped document.
    validator = validator_class({"$schema": root["$schema"],
                                 "$defs": root["$defs"],
                                 "$ref": "#/$defs/SlotPage"})
    decided = [{"case": case["case"],
                "expect": "valid" if not list(validator.iter_errors(
                    case["instance"])) else "invalid"}
               for case in fixtures["cases"]]
    return {"schema_id": root["$id"],
            "schema_file": SHIPPED_SCHEMA,
            "schema_sha256": digest(schema_path),
            "fixtures_file": SHIPPED_FIXTURES,
            "fixtures_sha256": digest(fixtures_path),
            "validator": identity["validator"],
            "validator_version": identity["version"],
            "validator_files_sha256": identity["files_sha256"],
            "packages": identity["packages"],
            "draft": root["$schema"],
            "note": ("Reference verdicts for the checked-in page fixtures, "
                     "decided by a pinned, file-verified Draft 2020-12 "
                     "validator. The record is bound to the shipped schema and "
                     "fixture files and their digests, so a changed fixture, "
                     "schema or validator must be re-recorded here."),
            "cases": decided}, None


def reference_record():
    """Return the record this tree should carry, or ``None`` without one."""
    return evaluate()[0]


def difference(recorded, decided):
    """Return one line per field the record and the tree disagree on."""
    problems = []
    for field in ("schema_id", "schema_file", "schema_sha256", "fixtures_file",
                  "fixtures_sha256", "validator", "validator_version",
                  "validator_files_sha256", "draft", "packages"):
        if recorded.get(field) != decided[field]:
            problems.append("%s: recorded %r, resolved %r"
                            % (field, recorded.get(field), decided[field]))
    if recorded.get("cases") != decided["cases"]:
        problems.append("cases: recorded and resolved verdicts differ")
    return problems


def write_pin():
    """Pin the validator and its locked dependencies as installed here."""
    packages = [package_identity(name) for name in required_packages()]
    document = {"schema": PIN_SCHEMA, "validator": VALIDATOR,
                "note": ("The distributions the reference verdicts were "
                         "decided with, pinned by version and by the digest of "
                         "each installed file list. Every file a distribution's "
                         "RECORD hashes is verified before it is used; a "
                         "distribution that ships no hashes is version-locked "
                         "only, and says so with a null digest."),
                "packages": packages}
    PIN.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print("SLOT_REFERENCE_PINNED %d packages" % len(packages))
    return 0


def main(argv):
    """Verify, re-record or re-pin the reference; return the process exit code."""
    mode = argv[1:] or ["--check"]
    if mode not in (["--check"], ["--write"], ["--pin"]):
        return refuse("usage: record_slot_reference.py [--check|--write|--pin]",
                      "invalid-arguments")
    if mode == ["--pin"]:
        try:
            return write_pin()
        except PinError as error:
            return refuse(error.reason, "reference-validator-not-provisioned")
        except (OSError, ValueError):
            return refuse("reference-pin-unreadable")
    decided, problem = evaluate()
    if decided is None:
        return refuse(problem, "reference-validator-not-provisioned")
    if mode == ["--write"]:
        RECORD.write_text(json.dumps(decided, indent=2) + "\n", encoding="utf-8")
        print("SLOT_REFERENCE_WRITTEN %d cases" % len(decided["cases"]))
        return 0
    try:
        recorded = read_json(RECORD)
    except (OSError, ValueError):
        return refuse("reference-record-unreadable")
    problems = difference(recorded, decided)
    if problems:
        for line in problems:
            sys.stderr.write(line + "\n")
        return 1
    print("SLOT_REFERENCE_OK %d cases" % len(decided["cases"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
