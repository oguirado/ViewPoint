"""Reopen C3 offline evidence and read sealed native sink rows without writes.

The fixture codec is local to Medición. The sink contains native product
diagnostics. External pixel, transcript and census witnesses have their own
custody and cannot be synthesized from a sink row.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat

from engine.capture.ui_c3_cells import CELLS, C3EvidenceError, _require, reduce_fixture
from engine.contract.events import EventLedger, make_event
from engine.custody.archive import ArchiveError, _checked_digest, _digest, _integer, _open_export, _parent_fd, _parse
from engine.observation.stages import Coordinate, _opaque
from engine.trials.stat_certificate import canonical_bytes
from tools import sink_check


FIXTURE_SCHEMA = "medicion.c3.fixture/v1"
_PATH_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


@dataclass(frozen=True)
class NativeRow:
    component: str
    coordinate: Coordinate
    raw: dict


@dataclass(frozen=True)
class ClosedRun:
    run_id: str
    manifest_sha256: str
    rows: tuple[NativeRow, ...]


def _pin(data, expected_sha256, reason):
    try:
        _require(type(data) is bytes and _digest(data) == _checked_digest(expected_sha256), reason)
    except ArchiveError as exc:
        raise C3EvidenceError(reason) from exc


def _fixture_object(encoded, expected_sha256, reason):
    _pin(encoded, expected_sha256, reason)
    try:
        data = _parse(encoded)
        _require(type(data) is dict and canonical_bytes(data) == encoded, "noncanonical_c3_fixture")
        return data
    except C3EvidenceError:
        raise
    except (ArchiveError, ValueError, UnicodeError) as exc:
        raise C3EvidenceError("invalid_c3_fixture_json") from exc


def _retirement_events(spec, rows, encoded, digest):
    ledger = EventLedger()
    ingested = spec.get("fixture_ingested_at_utc_ms")
    _require(_integer(ingested), "fixture_ingestion_time_absent")
    for row in rows:
        canonical = canonical_bytes(row)
        offset = encoded.find(canonical)
        _require(offset >= 0 and encoded.find(canonical, offset + 1) < 0, "ambiguous_release_coordinate")
        event = make_event(kind="tool_observed", producer=spec["witness"], producer_version=FIXTURE_SCHEMA,
                           native_schema=FIXTURE_SCHEMA, native_key=(spec["occurrence"], row["kind"]),
                           native_row=row, closed=True, attribution_grade="exact", ingested_at_utc=ingested,
                           source_digest=digest, source_byte_range=(offset, offset + len(canonical)))
        _require(ledger.add(event) == "INSERTED", "conflicting_release_event")
    return tuple({"event_id": event.event_id, "lease_kind": envelope["native_key"][1],
                  "source_byte_range": envelope["source_byte_range"]}
                 for event in ledger.exact_events() for envelope in (event.as_dict(),))


def replay_fixture(cell, spec_bytes, evidence_bytes, *, spec_sha256, evidence_sha256):
    """Reopen separate, caller-pinned registration and fixture evidence bytes."""
    spec = _fixture_object(spec_bytes, spec_sha256, "registration_seal_mismatch")
    evidence = _fixture_object(evidence_bytes, evidence_sha256, "evidence_seal_mismatch")
    _require(cell in CELLS and all(obj.get("schema") == FIXTURE_SCHEMA
                                  and obj.get("origin") == "fixture" and obj.get("cell") == cell
                                  for obj in (spec, evidence)), "fixture_registration_mismatch")
    _require(evidence.get("spec_sha256") == spec_sha256, "fixture_parent_mismatch")
    _require(type(spec.get("registration")) is dict and type(evidence.get("observations")) is dict,
             "invalid_fixture_envelope")
    registration, observations = spec["registration"], evidence["observations"]
    result = reduce_fixture(cell, registration, observations, evidence_sha256=evidence_sha256)
    if cell == "C3-frame-retirement":
        accepted = [row for row in observations["releases"]
                    if result["metrics"][f'{row["kind"]}_release_ns'] is not None]
        result["release_events"] = _retirement_events(registration, accepted, evidence_bytes, evidence_sha256)
    return {"cell": cell, "origin": "fixture", "spec_sha256": spec_sha256, "evidence_sha256": evidence_sha256,
            **result}


def _one_path(part):
    return type(part) is str and _PATH_PART.fullmatch(part) is not None


def _read(path):
    with _open_export(path) as (source, _):
        return source.read()


def _finding(code, _detail):
    raise C3EvidenceError(code)


def _sink_digest(value, reason):
    _require(type(value) is str and sink_check.SHA256.fullmatch(value), reason)
    return value.lower()


def _inventory(root, run_id, components):
    with _parent_fd(root / f"{run_id}.manifest.json") as directory:
        for name in os.listdir(directory):
            mode = os.stat(name, dir_fd=directory, follow_symlinks=False).st_mode
            _require(not stat.S_ISLNK(mode) and (not stat.S_ISDIR(mode) or name in components),
                     "unregistered_sink_directory")
    for component in components:
        with _parent_fd(root / component / f"{run_id}.jsonl") as directory:
            _require(os.listdir(directory) == [f"{run_id}.jsonl"], "sink_file_roster_mismatch")


def _native_rows(encoded, component, run_id, build, expected_count, digest, env):
    rows = []
    counters = {}
    prior_ns = None
    # Check the same bytes whose digest was verified, one LF-terminated row at a time.
    for seq, payload in enumerate(encoded.splitlines(keepends=True)):
        row = sink_check.parse_json(payload, _finding, jsonl=True)
        _require(type(row) is dict, "ROW_TYPE")
        sink_check.check_content(row, _finding)
        kind = row.get("kind")
        _require(type(kind) is str and kind in sink_check.KIND_FIELDS, "KIND_UNKNOWN")
        sink_check.check_fields(row, kind, component, run_id, _finding)
        _require((kind == "run_open") == (seq == 0)
                 and (kind == "run_close") == (seq == expected_count - 1), "STREAM_BOUNDARY")
        _require(row["seq"] == seq and row["build"].lower() == build, "STREAM_READBACK_IDENTITY")
        for field, variable in (("pair_id", "VP_MEAS_PAIR"), ("arm", "VP_MEAS_ARM"),
                                ("order", "VP_MEAS_ORDER"), ("block", "VP_MEAS_BLOCK")):
            _require(row.get(field) == env.get(variable), "STREAM_HARNESS_BINDING")
        _require(prior_ns is None or prior_ns <= row["t_mono_ns"], "TIME_DECREASE")
        prior_ns = row["t_mono_ns"]
        if kind == "run_close":
            _require(row["rows"] == expected_count, "ROWS_MISMATCH")
        if kind == "counter":
            key = row["pid"], row["name"]
            _require(key not in counters or counters[key] <= row["value"], "COUNTER_DECREASE")
            counters[key] = row["value"]
        rows.append(NativeRow(component, Coordinate(digest, seq + 1), row))
    _require(len(rows) == expected_count, "MANIFEST_ROWS")
    return rows


def read_closed_run(run_dir, run_id, *, manifest_sha256, builds):
    """Read the exact registered component streams in a vp.meas.row.v0 run.

    The manifest digest and component-to-build map come from the caller's
    registration. Files outside that roster are never opened.
    """
    _require(_one_path(run_id) and type(builds) is dict and builds and all(
        _one_path(component) and type(build) is str and sink_check.BUILD_HASH.fullmatch(build)
        for component, build in builds.items()), "invalid_sink_registration")
    root = Path(run_dir).absolute()
    expected_files = {f"{component}/{run_id}.jsonl": component for component in builds}
    try:
        encoded = _read(root / f"{run_id}.manifest.json")
        manifest_sha256 = _sink_digest(manifest_sha256, "sink_manifest_seal_mismatch")
        _pin(encoded, manifest_sha256, "sink_manifest_seal_mismatch")
        manifest = sink_check.parse_json(encoded, _finding)
        _require(type(manifest) is dict and manifest.keys() == {"status", "files", "env"}
                 and manifest["status"] == "CLOSED", "sink_run_not_closed")
        sink_check.check_content(manifest, _finding, manifest=True)
        files = manifest["files"]
        _require(type(files) is dict and files.keys() == expected_files.keys(), "sink_file_roster_mismatch")
        env = manifest["env"]
        _require(type(env) is dict and all(key.startswith("VP_MEAS_") and type(value) is str
                                          for key, value in env.items())
                 and ("VP_MEAS_RUN" not in env or env["VP_MEAS_RUN"] == run_id), "MANIFEST_ENV")
        _inventory(root, run_id, builds)
        rows = []
        for name, component in sorted(expected_files.items()):
            seal = files[name]
            _require(type(seal) is dict and seal.keys() == {"sha256", "rows"} and type(seal["rows"]) is int
                     and seal["rows"] >= 2, "MANIFEST_ROWS")
            encoded = _read(root / name)
            digest = _sink_digest(seal["sha256"], "sink_stream_seal_mismatch")
            _pin(encoded, digest, "sink_stream_seal_mismatch")
            rows.extend(_native_rows(encoded, component, run_id, builds[component].lower(),
                                     seal["rows"], digest, env))
        return ClosedRun(run_id, manifest_sha256, tuple(rows))
    except (ArchiveError, OSError) as exc:
        raise C3EvidenceError("sink_artifact_unavailable") from exc


def _same_correlation(assigned, captured):
    try:
        return (type(assigned) is dict and bool(assigned)
                and canonical_bytes(assigned) == canonical_bytes(captured))
    except ValueError:
        return False


def join_sink_diagnostics(run, registration):
    """Reconcile explicitly assigned native coordinates and account for unjoined rows."""
    diagnostics = {(item.component, item.raw["seq"]): item for item in run.rows
                   if item.raw["kind"] not in ("run_open", "run_close")}
    joined, missing = {}, []
    used, matched = set(), set()
    for spec in registration:
        occurrence, component, seq = spec["occurrence"], spec["component"], spec["seq"]
        key = component, seq
        _require(_opaque(occurrence, component) and type(seq) is int and seq > 0
                 and key not in used, "duplicate_or_invalid_diagnostic_coordinate")
        used.add(key)
        item = diagnostics.get(key)
        if (item is None or item.raw["kind"] != spec["kind"] or item.raw.get("name") != spec["name"]
                or not _same_correlation(spec.get("corr"), item.raw.get("corr"))):
            missing.append((occurrence, component, seq))
        else:
            joined.setdefault(occurrence, []).append(item)
            matched.add(key)
    return {"joined": joined, "missing": tuple(missing),
            "unjoined": tuple(item for key, item in diagnostics.items() if key not in matched)}


def live_perf_gate(*, prerequisites, receipt, workload):
    """Check execution eligibility only. Product perf receipts require upstream qualification."""
    if not all(prerequisites.get(name) is True for name in
               ("MV_GATE_PERF_LIVE", "node", "xvfb-run", "electron_executable")):
        return {"status": "BLOCKED", "reason": "live_perf_prerequisites_absent"}
    if (receipt is None or receipt.get("perf_leg") != "PASS" or receipt.get("live_probe") != "PASS"
            or receipt.get("executed") is not True):
        return {"status": "BLOCKED", "reason": "live_perf_execution_absent"}
    if (receipt.get("origin") != "live" or not _opaque(workload)
            or receipt.get("workload") != workload or not _opaque(receipt.get("run_id"))):
        return {"status": "BLOCKED", "reason": "live_perf_workload_or_origin_unbound"}
    return {"status": "HOLD", "reason": "physical_endpoint_qualification_absent"}


def physical_status(cell, *, backend=None):
    """W7 has fixture and replay authority only."""
    _require(cell in CELLS, "unregistered_c3_cell")
    if cell == CELLS[4]:
        reason = "independent_pty_transcript_and_target_witness_absent"
    elif cell in (CELLS[0], CELLS[2]) and backend == "Wayland":
        reason = "qualified_wayland_viewport_witness_absent"
    else:
        reason = "qualified_physical_c3_evidence_absent"
    return {"status": "BLOCKED", "reason": reason}
