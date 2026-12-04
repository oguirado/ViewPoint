"""C3 custody, transport and physical eligibility controls."""

import json
from hashlib import sha256
from inspect import getsource
from pathlib import Path

import pytest

from engine.capture.test_ui_c3_cells import READY, _benign, _weaken, fixture, fixture_bytes
from engine.capture.ui_c3_cells import CELLS, C3EvidenceError
from engine.trials.stat_certificate import canonical_bytes
from engine.upstream import c3_ui_adapters as adapter


ROOT = Path(__file__).resolve().parents[3]
UNIT = ROOT / "fixtures/units/COV-C3-UI"
GOLDEN = ROOT / "tools/sink_fixtures/good"
PIN = "7d0b5493705696ed570bc818810991768c20a24e29e17ada4910dd188cbb54d9"
BUILD = "4f1381662ae3075bb4958047267e58db9dc7ede1"
BUILDS = dict.fromkeys(("adapter.frames", "agents.mvctl", "core.serve"), BUILD)
LIVE = dict.fromkeys(("MV_GATE_PERF_LIVE", "node", "xvfb-run", "electron_executable"), True)


def _sha(data):
    return sha256(data).hexdigest()


def _open(spec, evidence, *, spec_hash=None, evidence_hash=None, cell=READY):
    return adapter.replay_fixture(cell, spec, evidence, spec_sha256=spec_hash or _sha(spec),
                                  evidence_sha256=evidence_hash or _sha(evidence))


@pytest.mark.parametrize("cell", CELLS)
def test_stored_receipts_reopen_exact_fixture_and_benign_variant(cell):
    receipt = json.loads((UNIT / "fixture_receipts.json").read_bytes())[cell]
    registration, evidence = fixture(cell)
    for name in ("healthy", "benign"):
        if name == "benign":
            _benign(cell, registration, evidence)
        spec, capture = fixture_bytes(cell, registration, evidence)
        expected = receipt[name]
        result = _open(spec, capture, spec_hash=expected["spec_sha256"],
                       evidence_hash=expected["evidence_sha256"], cell=cell)
        assert result["origin"] == "fixture" and result["status"] == "QUALIFIED"
        assert canonical_bytes(result) == canonical_bytes(expected)


def test_registration_and_capture_bytes_each_need_original_pin():
    spec, evidence = fixture_bytes(READY, *fixture(READY))
    for registration, capture, reason in ((spec + b" ", evidence, "registration_seal_mismatch"),
                                          (spec, evidence + b" ", "evidence_seal_mismatch")):
        with pytest.raises(C3EvidenceError, match=reason):
            _open(registration, capture, spec_hash=_sha(spec), evidence_hash=_sha(evidence))
    with pytest.raises(C3EvidenceError, match="noncanonical_c3_fixture"):
        _open(spec + b" ", evidence)


def test_capture_cannot_move_to_different_registration_or_be_relabelled_live():
    spec, evidence = fixture(READY)
    _, capture = fixture_bytes(READY, spec, evidence)
    spec["launcher"] = "different-launcher"
    other_registration, _ = fixture_bytes(READY, spec, evidence)
    with pytest.raises(C3EvidenceError, match="fixture_parent_mismatch"):
        _open(other_registration, capture)
    spec, capture = fixture_bytes(READY, *fixture(READY))
    changed = json.loads(capture)
    changed["origin"] = "live"
    with pytest.raises(C3EvidenceError, match="fixture_registration_mismatch"):
        _open(spec, canonical_bytes(changed))


@pytest.mark.parametrize("field,value,guard", [
    ("schema", "foreign-fixture/v1", 'obj.get("schema") == FIXTURE_SCHEMA'),
    ("cell", CELLS[1], 'obj.get("cell") == cell'),
])
@pytest.mark.parametrize("envelope", ["registration", "capture"])
def test_fixture_schema_and_cell_are_bound(monkeypatch, field, value, guard, envelope):
    registration, capture = fixture_bytes(READY, *fixture(READY))
    changed = json.loads(capture)
    if envelope == "registration":
        registration = canonical_bytes({**json.loads(registration), field: value})
        changed["spec_sha256"] = _sha(registration)
    else:
        changed[field] = value
    capture = canonical_bytes(changed)
    with pytest.raises(C3EvidenceError, match="fixture_registration_mismatch"):
        _open(registration, capture)
    monkeypatch.setattr(adapter, "replay_fixture", _weaken(adapter.replay_fixture, guard, "True"))
    assert _open(registration, capture)["status"] == "QUALIFIED"


def test_retirement_ledger_reopens_source_and_display_from_distinct_byte_ranges():
    cell = CELLS[3]
    spec, capture = fixture_bytes(cell, *fixture(cell))
    result = _open(spec, capture, cell=cell)
    assert len({row["event_id"] for row in result["release_events"]}) == 2
    recovered = {}
    for row in result["release_events"]:
        start, end = row["source_byte_range"]
        raw = json.loads(capture[start:end])
        assert row["lease_kind"] == raw["kind"]
        recovered[raw["kind"]] = raw["lease"]
    assert recovered == {"source": "src-3", "display": "display-3"}


def _sink(*, pin=PIN, builds=None):
    return adapter.read_closed_run(GOLDEN, "sink-run", manifest_sha256=pin,
                                   builds=BUILDS if builds is None else builds)


def test_frozen_closed_sink_reopens_and_preserves_censoring_and_coordinates():
    run = _sink()
    assert len(run.rows) == 12 and run.manifest_sha256 == PIN
    records = {row.raw["kind"]: row for row in run.rows if row.component == "adapter.frames"}
    assert records["censored"].raw["reason"] == "timeout"
    assert records["censored"].coordinate.line == 4
    assert records["censored"].coordinate.digest == "241a097e9eae93118a86fc31ec130b0f2f94a80bf290359febc201a7f982c697"


@pytest.mark.parametrize("key, value, reason", [
    ("pin", "0" * 64, "sink_manifest_seal_mismatch"),
    ("builds", {"adapter.frames": BUILD}, "sink_file_roster_mismatch"),
    ("builds", {**BUILDS, "core.serve": "0" * 40}, "STREAM_READBACK_IDENTITY"),
])
def test_closed_run_refuses_wrong_pin_roster_or_build(key, value, reason):
    with pytest.raises(C3EvidenceError, match=reason):
        _sink(**{key: value})


@pytest.mark.parametrize("mutation,reason", [
    ("open", "sink_run_not_closed"),
    ("changed_stream", "sink_stream_seal_mismatch"),
    ("false_rows", "STREAM_BOUNDARY"),
])
def test_closed_run_uses_the_same_immutable_bytes(monkeypatch, mutation, reason):
    read = adapter._read
    manifest_path = GOLDEN / "sink-run.manifest.json"
    stream_path = GOLDEN / "adapter.frames/sink-run.jsonl"
    manifest = json.loads(read(manifest_path))
    if mutation == "open":
        manifest["status"] = "OPEN"
    elif mutation == "false_rows":
        manifest["files"]["adapter.frames/sink-run.jsonl"]["rows"] += 1
    manifest = canonical_bytes(manifest)

    def replace_one(path):
        if path == manifest_path:
            return manifest
        if path == stream_path and mutation == "changed_stream":
            return read(path) + b" "
        return read(path)

    monkeypatch.setattr(adapter, "_read", replace_one)
    with pytest.raises(C3EvidenceError, match=reason):
        _sink(pin=_sha(manifest))


def test_sink_join_requires_registered_correlation_and_exposes_gaps():
    run = _sink()
    registered = {"occurrence": "assigned", "component": "adapter.frames", "seq": 1,
                  "kind": "counter", "name": "published_frames",
                  "corr": {"incarnation": 0, "lane": "cli", "proposal_id": "proposal-fixture-1"}}
    censored = {**registered, "seq": 3, "kind": "censored", "name": "frame_readback", "corr": None}
    result = adapter.join_sink_diagnostics(run, [registered, censored])
    assert len(result["joined"]["assigned"]) == 1
    assert result["missing"] == (("assigned", "adapter.frames", 3),)
    assert len(result["unjoined"]) == 5
    with pytest.raises(C3EvidenceError, match="duplicate_or_invalid_diagnostic_coordinate"):
        adapter.join_sink_diagnostics(run, [registered, registered])


@pytest.mark.parametrize("field,value", [
    ("kind", "gauge"),
    ("name", "different_frames"),
    ("corr", {"incarnation": 0, "lane": "mcp", "proposal_id": "proposal-fixture-1"}),
    ("corr", {"incarnation": False, "lane": "cli", "proposal_id": "proposal-fixture-1"}),
    ("corr", {"incarnation": 0.0, "lane": "cli", "proposal_id": "proposal-fixture-1"}),
    ("corr", None),
])
def test_sink_join_requires_exact_diagnostic_identity(field, value):
    registration = {"occurrence": "assigned", "component": "adapter.frames", "seq": 1,
                    "kind": "counter", "name": "published_frames",
                    "corr": {"incarnation": 0, "lane": "cli", "proposal_id": "proposal-fixture-1"}}
    run = _sink()
    assert adapter.join_sink_diagnostics(run, [registration])["joined"]["assigned"]
    registration[field] = value
    result = adapter.join_sink_diagnostics(run, [registration])
    assert result["joined"] == {}
    assert result["missing"] == (("assigned", "adapter.frames", 1),)
    assert any(row.component == "adapter.frames" and row.raw["seq"] == 1 for row in result["unjoined"])


@pytest.mark.parametrize("guard,field,value", [
    ('or item.raw["kind"] != spec["kind"]', "kind", "gauge"),
    ('or item.raw.get("name") != spec["name"]', "name", "different_frames"),
    ('or not _same_correlation(spec.get("corr"), item.raw.get("corr"))',
     "corr", {"incarnation": 0, "lane": "mcp", "proposal_id": "proposal-fixture-1"}),
])
def test_sink_join_controls_kill_mutants(monkeypatch, guard, field, value):
    monkeypatch.setattr(adapter, "join_sink_diagnostics", _weaken(adapter.join_sink_diagnostics, guard, ""))
    with pytest.raises(AssertionError):
        test_sink_join_requires_exact_diagnostic_identity(field, value)


def test_sink_join_boolean_control_kills_mutant(monkeypatch):
    guard = "canonical_bytes(assigned) == canonical_bytes(captured)"
    monkeypatch.setattr(adapter, "_same_correlation", _weaken(adapter._same_correlation, guard, "assigned == captured"))
    with pytest.raises(AssertionError):
        test_sink_join_requires_exact_diagnostic_identity(
            "corr", {"incarnation": False, "lane": "cli", "proposal_id": "proposal-fixture-1"})


def _live_receipt():
    return {"perf_leg": "PASS", "live_probe": "PASS", "executed": True, "origin": "live",
            "workload": "named-shell-workload", "run_id": "registered-run"}


@pytest.mark.parametrize("missing", LIVE)
def test_live_perf_prerequisites_are_independent(missing):
    result = adapter.live_perf_gate(prerequisites={**LIVE, missing: False},
                                    receipt=_live_receipt(), workload="named-shell-workload")
    assert result == {"status": "BLOCKED", "reason": "live_perf_prerequisites_absent"}


def _assert_skipped(gate):
    simulated_skip = {**_live_receipt(), "perf_leg": "SKIPPED", "exit_code": 0}
    result = gate(prerequisites=LIVE, receipt=simulated_skip, workload="named-shell-workload")
    assert result == {"status": "BLOCKED", "reason": "live_perf_execution_absent"}


def test_skipped_perf_leg_must_block_even_with_zero_exit():
    _assert_skipped(adapter.live_perf_gate)


def test_skipped_perf_mutation_killed():
    def trust_exit_code(*, prerequisites, receipt, workload):
        if receipt.get("exit_code") == 0:
            receipt = {**receipt, "perf_leg": "PASS", "live_probe": "PASS", "executed": True}
        return adapter.live_perf_gate(prerequisites=prerequisites, receipt=receipt, workload=workload)

    with pytest.raises(AssertionError):
        _assert_skipped(trust_exit_code)


def test_skipped_live_probe_cannot_be_overridden_by_wrapper_pass():
    receipt = {**_live_receipt(), "live_probe": "SKIPPED"}
    assert adapter.live_perf_gate(prerequisites=LIVE, receipt=receipt,
                                  workload="named-shell-workload")["status"] == "BLOCKED"


@pytest.mark.parametrize("patch,guard", [
    ({"perf_leg": "SKIPPED"}, 'or receipt.get("perf_leg") != "PASS"'),
    ({"executed": False}, 'or receipt.get("executed") is not True'),
])
def test_live_perf_requires_each_execution_field(patch, guard):
    receipt = {**_live_receipt(), **patch}
    operands = {"prerequisites": LIVE, "receipt": receipt, "workload": "named-shell-workload"}
    assert adapter.live_perf_gate(**operands) == {"status": "BLOCKED", "reason": "live_perf_execution_absent"}
    assert _weaken(adapter.live_perf_gate, guard, "")(**operands)["status"] == "HOLD"


def test_live_perf_requires_a_receipt():
    operands = {"prerequisites": LIVE, "receipt": None, "workload": "named-shell-workload"}
    assert adapter.live_perf_gate(**operands) == {"status": "BLOCKED", "reason": "live_perf_execution_absent"}
    with pytest.raises(AttributeError):
        _weaken(adapter.live_perf_gate, "receipt is None or ", "")(**operands)


@pytest.mark.parametrize("patch", [{"origin": "fixture"}, {"workload": "foreign"}, {"run_id": ""}])
def test_live_perf_workload_origin_and_run_are_bound(patch):
    assert adapter.live_perf_gate(prerequisites=LIVE, receipt={**_live_receipt(), **patch},
                                  workload="named-shell-workload")["status"] == "BLOCKED"


def test_valid_perf_execution_is_only_execution_eligibility():
    assert adapter.live_perf_gate(prerequisites=LIVE, receipt=_live_receipt(),
                                  workload="named-shell-workload")["status"] == "HOLD"


@pytest.mark.parametrize("cell, backend, reason", [
    (CELLS[4], None, "independent_pty_transcript_and_target_witness_absent"),
    (CELLS[0], "Wayland", "qualified_wayland_viewport_witness_absent"),
    (CELLS[2], "Wayland", "qualified_wayland_viewport_witness_absent"),
])
def test_physical_pty_and_wayland_block_without_witnesses(cell, backend, reason):
    assert adapter.physical_status(cell, backend=backend) == {"status": "BLOCKED", "reason": reason}


@pytest.mark.parametrize("cell,backend", [
    *((cell, backend) for cell in (CELLS[0], CELLS[2]) for backend in ("X11", None)),
    *((cell, "Wayland") for cell in (CELLS[1], CELLS[3], CELLS[5], CELLS[6])),
])
def test_physical_status_blocks_without_cell_and_backend_witness(cell, backend):
    reason = "qualified_physical_c3_evidence_absent"
    assert adapter.physical_status(cell, backend=backend) == {"status": "BLOCKED", "reason": reason}
    fallback = _weaken(adapter.physical_status, f'reason = "{reason}"', 'return {"status": "QUALIFIED"}')
    assert fallback(cell, backend=backend)["status"] == "QUALIFIED"
    if cell in (CELLS[0], CELLS[2]):
        without_backend = _weaken(adapter.physical_status, 'and backend == "Wayland"', "")
        assert without_backend(cell, backend=backend)["reason"] == "qualified_wayland_viewport_witness_absent"


def test_physical_status_refuses_unregistered_cell():
    with pytest.raises(C3EvidenceError, match="unregistered_c3_cell"):
        adapter.physical_status("unregistered-cell")
    without_cell = _weaken(adapter.physical_status, 'cell in CELLS', "True")
    assert without_cell("unregistered-cell")["reason"] == "qualified_physical_c3_evidence_absent"


@pytest.mark.parametrize("field,value", [
    ("witness", "fixture-ui-product"),
    ("lease", "wrong-lease"),
    ("occurrence", "other-frame"),
])
def test_unaccepted_release_cannot_emit_an_exact_ledger_event(field, value):
    cell = CELLS[3]
    registration, evidence = fixture(cell)
    evidence["releases"][1][field] = value
    spec, capture = fixture_bytes(cell, registration, evidence)
    result = _open(spec, capture, cell=cell)
    assert result["status"] == "REJECTED"
    assert result["metrics"]["display_release_ns"] is None
    assert [row["lease_kind"] for row in result["release_events"]] == ["source"]


def _sealed_core(directory, *, row_patch=None, env_patch=None, uppercase=False):
    name = "core.serve/sink-run.jsonl"
    source = (GOLDEN / name).read_bytes().splitlines()
    fields = {"pair_id", "arm", "order", "block"}
    rows = [{key: value for key, value in json.loads(line).items() if key not in fields} for line in source]
    for row in rows:
        row.update(row_patch or {})
        if uppercase:
            row["build"] = row["build"].upper()
    data = b"".join(canonical_bytes(row) + b"\n" for row in rows)
    stream = directory / name
    stream.parent.mkdir()
    stream.write_bytes(data)
    digest = _sha(data)
    manifest = canonical_bytes({"status": "CLOSED", "env": {"VP_MEAS_RUN": "sink-run", **(env_patch or {})},
                                "files": {name: {"sha256": digest.upper() if uppercase else digest,
                                                 "rows": len(rows)}}})
    (directory / "sink-run.manifest.json").write_bytes(manifest)
    return _sha(manifest), digest


def _read_core(directory, pin):
    return adapter.read_closed_run(directory, "sink-run", manifest_sha256=pin, builds={"core.serve": BUILD})


def test_closed_run_accepts_case_insensitive_digests(tmp_path):
    pin, digest = _sealed_core(tmp_path, uppercase=True)
    findings = []
    adapter.sink_check.check_run(tmp_path, None, findings)
    assert findings == []
    run = _read_core(tmp_path, pin.upper())
    assert run.manifest_sha256 == pin
    assert all(row.coordinate.digest == digest for row in run.rows)
    mixed = _sink(builds={**BUILDS, "core.serve": BUILD.upper()})
    assert mixed == _sink()


@pytest.mark.parametrize("row_patch,env_patch", [
    ({"arm": "B"}, {}),
    ({"pair_id": "unregistered"}, {}),
    ({"order": "BA"}, {}),
    ({"block": "unregistered"}, {}),
    ({}, {"VP_MEAS_ARM": "A"}),
    ({"arm": "B"}, {"VP_MEAS_ARM": "A"}),
])
def test_closed_run_requires_harness_bindings(tmp_path, row_patch, env_patch):
    pin, _ = _sealed_core(tmp_path, row_patch=row_patch, env_patch=env_patch)
    with pytest.raises(C3EvidenceError, match="STREAM_HARNESS_BINDING"):
        _read_core(tmp_path, pin)


@pytest.mark.parametrize("kind,reason", [
    ("extra", "sink_file_roster_mismatch"),
    ("symlink", "unregistered_sink_directory"),
    ("stream_symlink", "sink_artifact_unavailable"),
])
def test_closed_run_refuses_unregistered_entries(tmp_path, kind, reason):
    pin, _ = _sealed_core(tmp_path)
    assert _read_core(tmp_path, pin).rows
    if kind == "extra":
        (tmp_path / "core.serve/unregistered.jsonl").touch()
    elif kind == "symlink":
        (tmp_path / "unregistered").symlink_to(tmp_path / "core.serve", target_is_directory=True)
    else:
        stream = tmp_path / "core.serve/sink-run.jsonl"
        stream.unlink()
        stream.symlink_to(GOLDEN / "core.serve/sink-run.jsonl")
    with pytest.raises(C3EvidenceError, match=reason):
        _read_core(tmp_path, pin)


BAD = GOLDEN.parent / "bad"


def _read_bad_sink(case):
    run = BAD / case
    return _read_core(run, _sha((run / "sink-run.manifest.json").read_bytes()))


@pytest.mark.parametrize("case", sorted(path.name for path in BAD.iterdir() if path.is_dir()))
def test_closed_run_rejects_frozen_bad_sinks(case):
    with pytest.raises(C3EvidenceError):
        _read_bad_sink(case)


@pytest.mark.parametrize("guard,case", [
    ("sink_check.check_content", "DERIVED_FIELD"),
    ("TIME_DECREASE", "TIME_DECREASE"),
    ("ROWS_MISMATCH", "ROWS_MISMATCH"),
    ("COUNTER_DECREASE", "COUNTER_DECREASE"),
])
def test_bad_sinks_kill_row_validation_mutants(monkeypatch, guard, case):
    original = adapter._native_rows
    line, = [line for line in getsource(original).splitlines() if guard in line]
    mutant = _weaken(original, line, " " * (len(line) - len(line.lstrip())) + "pass")
    with pytest.raises(C3EvidenceError, match=case):
        _read_bad_sink(case)
    monkeypatch.setattr(adapter, "_native_rows", mutant)
    with pytest.raises(pytest.fail.Exception, match="DID NOT RAISE"):
        test_closed_run_rejects_frozen_bad_sinks(case)


def test_harness_binding_control_kills_mutant(monkeypatch, tmp_path):
    check = '_require(row.get(field) == env.get(variable), "STREAM_HARNESS_BINDING")'
    mutant = _weaken(adapter._native_rows, check, "pass")
    monkeypatch.setattr(adapter, "_native_rows", mutant)
    with pytest.raises(pytest.fail.Exception, match="DID NOT RAISE"):
        test_closed_run_requires_harness_bindings(tmp_path, {"arm": "B"}, {})


def test_inventory_control_kills_mutant(monkeypatch, tmp_path):
    mutant = _weaken(adapter.read_closed_run, "_inventory(root, run_id, builds)", "pass")
    monkeypatch.setattr(adapter, "read_closed_run", mutant)
    with pytest.raises(pytest.fail.Exception, match="DID NOT RAISE"):
        test_closed_run_refuses_unregistered_entries(tmp_path, "extra", "sink_file_roster_mismatch")


def test_release_attribution_control_kills_mutant(monkeypatch):
    guard = """if result["metrics"][f'{row["kind"]}_release_ns'] is not None"""
    monkeypatch.setattr(adapter, "replay_fixture", _weaken(adapter.replay_fixture, guard, ""))
    with pytest.raises(AssertionError):
        test_unaccepted_release_cannot_emit_an_exact_ledger_event("lease", "wrong-lease")
