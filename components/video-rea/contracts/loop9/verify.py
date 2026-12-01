# SPDX-License-Identifier: AGPL-3.0-only
"""Offline pin and occurrence readback for the Loop 9 companion contracts."""

from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from contracts.pins import TABLE, canonical_digest, unique_keys


# The three evidence documents an acceptance record has to reopen.
ACCEPTANCE_PARENTS = ("scorecard.json", "closure.json", "review.json")


class ContractError(ValueError):
    def __init__(self, code, detail):
        self.code = code
        super().__init__(f"{code}: {detail}")


def raw_digest(data):
    return hashlib.sha256(data).hexdigest()


def _invalid_constant(value):
    raise ValueError(f"non-JSON constant {value!r}")


def decode_json(data):
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique_keys,
                          parse_constant=_invalid_constant)
    except ValueError as error:
        raise ContractError("invalid_json", str(error)) from error


def decode_jsonl(data):
    """Read whole LF-terminated JSON objects in their physical row order."""
    if not data:
        return []
    if not data.endswith(b"\n") or b"\r" in data:
        raise ContractError("jsonl_framing", "expected LF-terminated rows")
    rows = [decode_json(line) for line in data[:-1].split(b"\n")]
    if any(not isinstance(row, dict) for row in rows):
        raise ContractError("jsonl_row", "expected a JSON object on every line")
    return rows


def _open_file(path):
    if path.is_symlink() or not path.is_file():
        raise ContractError("file_absent", str(path))
    return path.read_bytes()


def _open_manifest(path, expected, schema, fields, label):
    data = _open_file(path)
    if raw_digest(data) != expected:
        raise ContractError(f"{label}_manifest_sha256", str(path))
    doc = decode_json(data)
    if (not isinstance(doc, dict) or doc.keys() != fields or doc["schema"] != schema
            or not isinstance(doc["files"], dict)):
        raise ContractError(f"{label}_manifest_shape", str(path))
    return doc


def _reopen_files(root, pinned, names, label):
    if names != pinned.keys() or not names:
        missing = sorted(pinned.keys() - names)
        extra = sorted(names - pinned.keys())
        raise ContractError(f"{label}_inventory", f"missing={missing}, extra={extra}")
    documents = {}
    for name in sorted(names):
        doc = decode_json(_open_file(root / name))
        if canonical_digest(doc) != pinned[name]:
            raise ContractError(f"{label}_schema_sha256", name)
        documents[name] = doc
    return documents


def verify_pins(root, *, root_manifest_sha256, loop9_manifest_sha256, legacy_examples):
    """Reopen both directories using byte digests supplied by the caller.

    Schema and op-table contents use the existing canonical JSON hash. Example
    pins address the exact frozen file bytes. Return the verified nested table
    and decoded schemas from the same read used to verify each hash.
    """
    legacy = _open_manifest(root / "PINS.json", root_manifest_sha256,
                            "rea.contract_pins/v1", {"schema", "files"}, "root")
    names = {path.name for path in root.glob("*.schema.json")} | {TABLE}
    root_docs = _reopen_files(root, legacy["files"], names, "root")

    nested_root = root / "loop9"
    nested = _open_manifest(nested_root / "PINS.json", loop9_manifest_sha256,
                            "rea.loop9.contract_pins/v1",
                            {"schema", "files", "artifacts", "legacy_examples"}, "nested")
    names = {path.name for path in nested_root.glob("*.schema.json")}
    nested_docs = _reopen_files(nested_root, nested["files"], names, "nested")
    artifacts = nested["artifacts"]
    if not isinstance(artifacts, dict) or len(artifacts) != len(nested_docs):
        raise ContractError("nested_artifact_table", "expected one primary artifact per schema")
    mapped = set()
    artifact_names = set(artifacts)
    for artifact, entry in artifacts.items():
        if (not isinstance(entry, dict)
                or entry.keys() != {"file", "format", "schema", "aliases"}
                or entry["file"] not in nested_docs
                or entry["schema"] != nested_docs[entry["file"]]["title"]
                or (artifact.endswith(".jsonl") and entry["format"] != "jsonl")
                or (artifact.endswith(".json") and entry["format"] != "json")
                or not artifact.endswith((".json", ".jsonl"))):
            raise ContractError("nested_artifact_table", artifact)
        if not isinstance(entry["aliases"], list):
            raise ContractError("nested_artifact_table", artifact)
        for alias in entry["aliases"]:
            if not isinstance(alias, str) or not alias or alias in artifact_names:
                raise ContractError("nested_artifact_table", f"invalid or repeated alias for {artifact}")
            artifact_names.add(alias)
        mapped.add(entry["file"])
    if mapped != names:
        raise ContractError("nested_artifact_table", "schema without a primary artifact")

    if legacy_examples != nested["legacy_examples"]:
        raise ContractError("legacy_example_manifest", "external example pins differ")
    for path, expected in legacy_examples.items():
        if raw_digest(_open_file(root / path)) != expected:
            raise ContractError("legacy_example_sha256", path)
    return nested, root_docs, nested_docs


def _verify_coverage(coverage, coordinate):
    if coverage["witnessed"] > coverage["eligible"]:
        raise ContractError("coverage_denominator", coordinate)


def _verify_accepted_review(acceptance, review):
    """Require the reopened review to judge the accepted candidate independently.

    A schema-valid review may name another candidate and may reuse the author's
    identity, so a standing acceptance reads both from the reopened bytes
    instead of trusting the reference digest alone.
    """
    if review["candidate_sha256"] != acceptance["candidate_sha256"]:
        raise ContractError("acceptance_review_candidate", review["assignment_id"])
    verify_review_independence(review)


def _pinned_validators(manifest, pinned_schemas, names):
    """Compile validators from the offline registry supplied by the caller.

    Each supplied document must reproduce the canonical digest pinned for its
    file, so a caller cannot validate a parent against a substituted schema.
    """
    if pinned_schemas is None:
        raise ContractError("acceptance_evidence_schema", "offline registry AUSENTE — no inventar")
    try:
        for name in names:
            if canonical_digest(pinned_schemas[name]) != manifest["files"][name]:
                raise ContractError("acceptance_evidence_schema", name)
        registry = Registry().with_resources(
            (doc["$id"], Resource.from_contents(doc, default_specification=DRAFT202012))
            for doc in pinned_schemas.values()
        )
        return {name: Draft202012Validator(pinned_schemas[name], registry=registry)
                for name in names}
    except (AttributeError, KeyError, TypeError) as error:
        raise ContractError("acceptance_evidence_schema", str(error)) from error


def verify_record_binding(row, artifact, manifest, manifest_sha256, *,
                          request_data=None, acceptance_evidence=None,
                          pinned_schemas=None):
    """Verify a schema-validated row against the manifest and reopened parent bytes.

    Status readback takes the independently reopened request. Acceptance
    readback takes the independently reopened scorecard, closure and review,
    keyed by their artifact names, and validates each one against its pinned
    schema from the offline registry.
    """
    artifacts = manifest["artifacts"]
    entry = artifacts.get(artifact)
    if entry is None:
        entry = next((value for value in artifacts.values() if artifact in value["aliases"]), None)
    if (entry is None or row.get("schema") != entry["schema"]
            or row.get("schema_sha256") != manifest["files"][entry["file"]]
            or row.get("contract_manifest_sha256") != manifest_sha256):
        raise ContractError("record_schema_binding", artifact)

    schema = entry["schema"]
    if schema == "rea.loop9.status/v1":
        if request_data is None or raw_digest(request_data) != row["manifest_sha256"]:
            raise ContractError("status_request_binding", artifact)
    elif schema == "rea.loop9.scorecard/v1":
        _verify_coverage(row["coverage"], artifact)
        for case in row["cases"]:
            _verify_coverage(case["coverage"], f"{artifact}/{case['case_id']}")
    elif schema == "rea.loop9.acceptance/v1":
        _verify_coverage(row["coverage"], artifact)
        validators = None
        parents = {}
        for field in ("scorecard", "closure", "review"):
            parent = f"{field}.json"
            entry = artifacts[parent]
            data = acceptance_evidence.get(parent) if acceptance_evidence is not None else None
            ref = row[field]
            if (data is None or ref["schema"] != entry["schema"]
                    or raw_digest(data) != ref["sha256"]):
                raise ContractError("acceptance_evidence_binding", parent)
            parent_row = decode_json(data)
            if not isinstance(parent_row, dict) or parent_row.get("schema") != ref["schema"]:
                raise ContractError("acceptance_evidence_binding", parent)
            if validators is None:
                validators = _pinned_validators(
                    manifest, pinned_schemas, [artifacts[name]["file"] for name in ACCEPTANCE_PARENTS])
            if not validators[entry["file"]].is_valid(parent_row):
                raise ContractError("acceptance_evidence_schema", parent)
            if (parent_row.get("schema_sha256") != manifest["files"][entry["file"]]
                    or parent_row.get("contract_manifest_sha256") != manifest_sha256):
                raise ContractError("acceptance_parent_binding", parent)
            parents[parent] = parent_row
        if row["disposition"] == "accepted":
            _verify_accepted_review(row, parents["review.json"])


def admit_fixture_request(request):
    """Refuse admission unless the request explicitly binds the offline fixture route."""
    if (request.get("mode") != "offline_fixture" or request.get("origin") != "fixture"
            or request.get("promotion") is not False):
        raise ContractError("LIVE_EXECUTION_PARKED", "live admission gates AUSENTE — no inventar")


def _occurrence_key(value):
    return value["stream"], value["ingest_generation"], value["decode_ordinal"]


def reopen_occurrences(data, *, expected_sha256):
    """Index typed occurrence rows from the independently pinned ledger bytes."""
    if raw_digest(data) != expected_sha256:
        raise ContractError("occurrence_ledger_sha256", "ledger differs from the readback pin")
    rows = {}
    last_ordinal = {}
    stream_clock = {}
    presented = set()
    for row in decode_jsonl(data):
        key = _occurrence_key(row["occurrence"])
        source = key[:2]
        if key in rows:
            raise ContractError("occurrence_duplicate", repr(key))
        if source in last_ordinal and key[2] != last_ordinal[source] + 1:
            raise ContractError("occurrence_order", repr(key))
        last_ordinal[source] = key[2]
        binding = row["source_sha256"], row["clock"]["time_base"]
        if stream_clock.setdefault(source, binding) != binding:
            raise ContractError("occurrence_source_clock", repr(key))
        if row["presentation_index"] is not None:
            position = (*source, row["presentation_index"])
            if position in presented:
                raise ContractError("presentation_index_duplicate", repr(position))
            presented.add(position)
        rows[key] = row
    return rows


def verify_capture_bindings(occurrences, *, scope_sha256, masks):
    """Reconcile typed mask rows with the pinned scope and occurrence seals.

    A resolved mask set hashes the canonical array of its rows, ordered by
    mask ID. An empty but resolved set therefore has its own digest.
    """
    masks_by_occurrence = {}
    mask_ids = set()
    for mask in masks:
        key = _occurrence_key(mask["occurrence"])
        if key not in occurrences or mask["scope_sha256"] != scope_sha256:
            raise ContractError("mask_occurrence_scope", repr(key))
        if mask["mask_id"] in mask_ids:
            raise ContractError("mask_duplicate", mask["mask_id"])
        mask_ids.add(mask["mask_id"])
        masks_by_occurrence.setdefault(key, []).append(mask)
    for key, occurrence in occurrences.items():
        if occurrence["scope_sha256"] != scope_sha256:
            raise ContractError("occurrence_scope", repr(key))
        resolved = sorted(masks_by_occurrence.get(key, []), key=lambda mask: mask["mask_id"])
        pinned = occurrence["mask_set_sha256"]
        if (pinned is not None or resolved) and canonical_digest(resolved) != pinned:
            raise ContractError("mask_set_sha256", repr(key))


@dataclass(frozen=True)
class ObservationArtifact:
    """Recorded schema and stream/generation binding from independent custody."""

    data: bytes
    sha256: str
    schema: str
    stream: str
    ingest_generation: int


def _legacy_pts_ms(clock):
    base = clock["time_base"]
    value = Fraction(clock["original_pts"] * base["numerator"] * 1000, base["denominator"])
    # The frozen legacy schema stores the projection as a JSON number.
    return value.numerator if value.denominator == 1 else float(value)


def verify_observation_links(occurrences, artifacts, links):
    """Require exact link coverage for schema-validated legacy observations.

    Use independently reopened occurrence rows and artifact bindings. Legacy
    frame_index is presentation order. The ledger maps it to the decode ordinal.
    A row digest alone cannot pick an occurrence or distinguish equal rows.
    """
    expected = {}
    for artifact in artifacts:
        if raw_digest(artifact.data) != artifact.sha256:
            raise ContractError("observation_artifact_sha256", artifact.sha256)
        if artifact.schema not in {"rea.ui_element/v1", "rea.screen/v1"}:
            raise ContractError("observation_schema", artifact.schema)
        source = artifact.stream, artifact.ingest_generation
        for ordinal, row in enumerate(decode_jsonl(artifact.data)):
            address = (artifact.sha256, *source, ordinal)
            if address in expected:
                raise ContractError("observation_duplicate_artifact", repr(address))
            if row["schema"] != artifact.schema:
                raise ContractError("observation_schema", row["schema"])
            expected[address] = row

    seen = set()
    for link in links:
        key = _occurrence_key(link["occurrence"])
        address = (link["artifact_sha256"], *key[:2], link["row_ordinal"])
        if address not in expected or address in seen:
            raise ContractError("observation_link_coverage", repr(address))
        seen.add(address)
        row = expected[address]
        if canonical_digest(row) != link["row_sha256"]:
            raise ContractError("observation_row_sha256", repr(address))
        occurrence = occurrences.get(key)
        provenance = row["provenance"]
        if (occurrence is None or occurrence["kind"] != "frame"
                or provenance["video_sha256"] != occurrence["source_sha256"]
                or provenance["frame_sha256"] != occurrence["permitted_view_sha256"]
                or provenance["frame_index"] != occurrence["presentation_index"]):
            raise ContractError("observation_occurrence", repr(key))
        if (link["run_id"], link["generation"]) != (occurrence["run_id"], occurrence["generation"]):
            raise ContractError("observation_run_binding", repr(key))
        if (link["clock"] != occurrence["clock"]
                or provenance["pts_ms"] != _legacy_pts_ms(occurrence["clock"])):
            raise ContractError("observation_clock", repr(key))
    if seen != expected.keys():
        raise ContractError("observation_link_coverage", f"missing={sorted(expected.keys() - seen)}")


def verify_review_independence(review):
    """Require the review and author identities to differ in ID and family."""
    author, reviewer = review["author"], review["reviewer"]
    if author["id"] == reviewer["id"] or author["family"] == reviewer["family"]:
        raise ContractError("reviewer_not_independent", review["assignment_id"])
