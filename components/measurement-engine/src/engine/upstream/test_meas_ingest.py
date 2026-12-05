from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from engine.upstream import meas_ingest


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "units" / "MEAS-INGEST"
PY_RUN = FIXTURES / "emit-py-r8"
CORE_RUN = FIXTURES / "core-g-r2"
KINDS = ("run_open", "run_close", "span", "counter", "gauge", "censored")
COUNTS = {
    PY_RUN: {
        "agents.client": (1, 1, 26, 0, 0, 1),
        "agents.vcore": (1, 1, 7, 0, 1, 0),
        "mvctl": (1, 1, 3, 0, 0, 0),
        "vp-direct.router": (1, 1, 9, 0, 0, 0),
        "vp_mcp": (1, 1, 3, 2, 0, 0),
    },
    CORE_RUN: {"core.serve": (1, 1, 116, 1, 19, 0)},
}


@pytest.mark.parametrize("run", COUNTS, ids=lambda run: run.name)
def test_real_run_projects_sealed_rows_and_reduces_exact_spans(run):
    checksums = {
        path: digest for digest, path in
        (line.split() for line in (FIXTURES / "SHA256SUMS").read_text().splitlines())
    }
    manifest, = run.glob("*.manifest.json")
    manifest_digest = checksums[f"./{run.name}/{manifest.name}"]
    assert sha256(manifest.read_bytes()).hexdigest() == manifest_digest
    stream_digests = {}
    expected_events = []
    expected_spans = {}
    expected_unjoined = {}
    for path in sorted(run.glob("*/*.jsonl")):
        relative = path.relative_to(run).as_posix()
        digest = checksums[f"./{run.name}/{relative}"]
        data = path.read_bytes()
        assert sha256(data).hexdigest() == digest
        stream_digests[relative] = digest
        offset = 0
        spans = defaultdict(list)
        unjoined = defaultdict(int)
        for line, raw in enumerate(data.splitlines(keepends=True), 1):
            row = json.loads(raw)
            expected_events.append((row, digest, line, [offset, offset + len(raw)]))
            offset += len(raw)
            if row["kind"] == "span":
                spans[row["name"]].append(row["dur_ns"])
                if "corr" not in row:
                    unjoined[row["name"]] += 1
        expected_spans[path.parent.name] = spans
        expected_unjoined[path.parent.name] = unjoined

    ingestion, summary = meas_ingest.ingest_run(run, ingested_at_utc=123)
    assert ingestion.issues == ()
    assert len(ingestion.events) == len(expected_events)
    assert len({tuple(event.as_dict()["native_key"]) for event in ingestion.events}) == len(expected_events)
    for event, (row, digest, line, extent) in zip(ingestion.events, expected_events, strict=True):
        evidence = event.as_dict()
        assert evidence["schema"] == "work.event.v1"
        assert evidence["kind"] == "tool_observed"
        assert evidence["native_schema"] == "vp.meas.row.v0"
        assert evidence["native_key"] == [row["run_id"], row["component"], row["seq"]]
        assert evidence["producer"] == row["component"]
        assert evidence["producer_version"] == row["build"]
        assert evidence["measurement"] == row
        assert evidence["field_origins"]["measurement"]["grade"] == "observed"
        assert evidence["observed_at_utc"] is None
        assert evidence["ingested_at_utc"] == 123
        claim = [evidence["kind"], evidence["observed_at_utc"], {"measurement": evidence["measurement"]}]
        assert event.claim_digest == sha256(
            json.dumps(claim, separators=(",", ":"), sort_keys=True).encode("ascii")
        ).hexdigest()
        assert (evidence["source_digest"], evidence["source_line"], evidence["source_byte_range"]) == (
            digest, line, extent,
        )
        unjoined = row["kind"] == "span" and "corr" not in row
        assert evidence["attribution_reason"] == ("missing_sink_correlation" if unjoined else None)
        assert event.exact is (not unjoined)

    fixture_identity = {"manifest_sha256": manifest_digest, "streams": stream_digests}
    assert summary["run_id"] == manifest.name.removesuffix(".manifest.json")
    assert summary["manifest_sha256"] == manifest_digest
    assert summary["fixture_sha256"] == sha256(
        json.dumps(fixture_identity, separators=(",", ":"), sort_keys=True).encode("ascii")
    ).hexdigest()
    assert [entry["component"] for entry in summary["components"]] == sorted(COUNTS[run])
    for entry in summary["components"]:
        component = entry["component"]
        assert entry["row_counts"] == {
            kind: count for kind, count in zip(KINDS, COUNTS[run][component], strict=True) if count
        }
        assert entry["unjoined_spans"] == expected_unjoined[component]
        assert entry["spans"].keys() == expected_spans[component].keys()
        for name, durations in expected_spans[component].items():
            ordered = sorted(durations)
            count = len(ordered)
            assert entry["spans"][name] == {
                "count": count, "p50_ns": ordered[(count + 1) // 2 - 1],
                "p95_ns": ordered[count - count // 20 - 1], "max_ns": ordered[-1],
            }


def _cli(run, out, *options):
    return subprocess.run(
        [sys.executable, "-B", "-m", "engine.upstream.meas_ingest", str(run),
         *options, "--out", str(out)],
        capture_output=True, check=False,
    )


@pytest.mark.parametrize("fixture", COUNTS, ids=lambda run: run.name)
def test_cli_summary_is_byte_identical_with_rediscovered_or_external_seal(fixture, tmp_path):
    run = shutil.copytree(fixture, tmp_path / "run")
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    for out in (first, second):
        result = _cli(run, out)
        assert result.returncode == 0, result.stderr
    assert first.read_bytes() == second.read_bytes()
    seal, = run.glob("*.manifest.json")
    external = seal.rename(tmp_path / "external.json")
    result = _cli(run, second, "--manifest", str(external))
    assert result.returncode == 0, result.stderr
    assert first.read_bytes() == second.read_bytes()


def test_run_beneath_symlinked_parent_keeps_evidence_and_summary(tmp_path):
    alias = tmp_path / "fixtures-link"
    alias.symlink_to(FIXTURES, target_is_directory=True)
    manifest, = CORE_RUN.glob("*.manifest.json")
    expected = meas_ingest.ingest_run(CORE_RUN, ingested_at_utc=123)
    run = alias / CORE_RUN.name
    assert meas_ingest.ingest_run(run, ingested_at_utc=123) == expected
    assert meas_ingest.ingest_run(
        run, manifest=run / manifest.name, ingested_at_utc=123,
    ) == expected


def test_symlinked_run_leaf_is_refused(tmp_path):
    alias = tmp_path / "run-link"
    alias.symlink_to(CORE_RUN, target_is_directory=True)
    with pytest.raises(meas_ingest.SinkRefusal, match="^run_directory_symlink$"):
        meas_ingest.ingest_run(alias)


@pytest.mark.parametrize("fault", ("missing-run", "missing-manifest", "symlinked-manifest"))
def test_unavailable_input_returns_checker_refusal(fault, tmp_path):
    run = shutil.copytree(CORE_RUN, tmp_path / "run")
    seal, = run.glob("*.manifest.json")
    options = {}
    if fault == "missing-run":
        run = tmp_path / "missing"
    elif fault == "missing-manifest":
        options["manifest"] = tmp_path / seal.name
    else:
        seal.symlink_to(seal.rename(tmp_path / seal.name))
    with pytest.raises(meas_ingest.SinkRefusal, match="^sink_check_refused$") as refusal:
        meas_ingest.ingest_run(run, **options)
    assert refusal.value.codes == ()


@pytest.mark.parametrize("fault", ("missing-manifest", "symlinked-manifest", "symlinked-run"))
def test_pre_admission_refusal_preserves_earlier_checker_findings(fault, tmp_path):
    run = shutil.copytree(PY_RUN, tmp_path / "run")
    seal, = run.glob("*.manifest.json")
    stream = run / "agents.client/emit-py-r8.jsonl"
    stream.write_bytes(b"".join(stream.read_bytes().splitlines(keepends=True)[:-1]))
    options = {}
    if fault == "missing-manifest":
        options["manifest"] = tmp_path / seal.name
    elif fault == "symlinked-manifest":
        seal.symlink_to(seal.rename(tmp_path / seal.name))
    else:
        alias = tmp_path / "run-link"
        alias.symlink_to(run, target_is_directory=True)
        run = alias
    with pytest.raises(meas_ingest.SinkRefusal) as refusal:
        meas_ingest.ingest_run(run, **options)
    assert "RUN_CLOSE" in refusal.value.codes


@pytest.mark.parametrize("count", (0, 2))
def test_manifest_discovery_requires_one_candidate(count, monkeypatch, tmp_path):
    run = shutil.copytree(CORE_RUN, tmp_path / "run")
    seal, = run.glob("*.manifest.json")
    if count == 0:
        seal.unlink()
    else:
        shutil.copyfile(seal, run / "extra.manifest.json")
    out = tmp_path / "summary.json"
    result = _cli(run, out)
    assert result.returncode == 1
    assert json.loads(result.stderr)["reason"] == "sink_check_refused"
    assert not out.exists()
    # Even a successful checker response cannot establish which initial seal to pin.
    monkeypatch.setattr(meas_ingest, "_check_run", lambda *_: None)
    with pytest.raises(meas_ingest.SinkRefusal, match="^manifest_selection_changed$"):
        meas_ingest.ingest_run(run)


@pytest.mark.parametrize("location", (
    "inside-run", "run-ancestor", "external-manifest", "symlinked-output-parent",
    "symlinked-run", "symlinked-manifest", "run-dotdot", "symlink-before-dotdot",
))
def test_cli_refuses_to_write_over_input(location, tmp_path):
    run = shutil.copytree(CORE_RUN, tmp_path / "run")
    run_arg = run
    out = run / "out.json"
    options = []
    if location == "run-ancestor":
        out = tmp_path
    elif location in {"external-manifest", "symlinked-manifest"}:
        seal, = run.glob("*.manifest.json")
        out = seal.rename(tmp_path / seal.name)
        manifest_arg = out
        if location == "symlinked-manifest":
            manifest_arg = tmp_path / "link.manifest.json"
            manifest_arg.symlink_to(out)
        options = ["--manifest", str(manifest_arg)]
    elif location == "symlinked-output-parent":
        alias = tmp_path / "alias"
        alias.symlink_to(run, target_is_directory=True)
        out = alias / out.name
    elif location == "symlinked-run":
        run_arg = tmp_path / "link_run"
        run_arg.symlink_to(run, target_is_directory=True)
    elif location == "run-dotdot":
        run_arg = run / "core.serve" / ".."
        out, = run.glob("*.manifest.json")
    elif location == "symlink-before-dotdot":
        other = shutil.copytree(CORE_RUN, tmp_path / "other")
        alias = run / "alias"
        alias.symlink_to(other / "core.serve", target_is_directory=True)
        run_arg = alias / ".."
        out = other / out.name

    expected = out.read_bytes() if out.is_file() else None
    result = _cli(run_arg, out, *options)
    assert result.returncode == 1
    assert json.loads(result.stderr)["reason"] == "summary_output_overlaps_input"
    if location == "run-ancestor":
        assert list(out.iterdir()) == [run]
    else:
        assert (out.read_bytes() if out.exists() else None) == expected


def test_cli_refuses_symlink_output(tmp_path):
    run = shutil.copytree(CORE_RUN, tmp_path / "run")
    target = tmp_path / "external.json"
    target.write_bytes(b"existing contents\n")
    out = tmp_path / "summary.json"
    out.symlink_to(target)

    result = _cli(run, out)
    assert result.returncode == 1
    assert json.loads(result.stderr)["reason"] == "summary_output_unavailable"
    assert out.readlink() == target
    assert target.read_bytes() == b"existing contents\n"


@pytest.mark.parametrize("name", ("existing", "bad\x00.json", ".", "core.serve/.."))
def test_cli_refuses_invalid_output_before_writing(name, monkeypatch, tmp_path, capsys):
    out = tmp_path / name if name in {"existing", "bad\x00.json"} else name
    if name == "existing":
        out.mkdir()
    monkeypatch.chdir(CORE_RUN)

    def unexpected_write(*_):
        pytest.fail("invalid output reached the summary writer")

    monkeypatch.setattr(meas_ingest, "_write_summary", unexpected_write)
    assert meas_ingest.main([str(CORE_RUN), "--out", str(out)]) == 1
    assert json.loads(capsys.readouterr().err)["reason"] == "summary_output_unavailable"


def _write_rows(path, rows):
    path.write_text("".join(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n" for row in rows),
                    encoding="utf-8")


@pytest.mark.parametrize("layout", ("root-level", "second-stream"))
def test_noncontract_stream_layout_is_refused(layout, tmp_path):
    run = shutil.copytree(CORE_RUN, tmp_path / "run")
    seal, = run.glob("*.manifest.json")
    stream, = run.glob("*/*.jsonl")
    path = run / stream.name if layout == "root-level" else stream.with_name("another-run.jsonl")
    rows = [json.loads(line) for line in stream.read_bytes().splitlines()]
    for row in rows:
        row["run_id"] = path.stem
    _write_rows(path, rows)
    manifest = json.loads(seal.read_bytes())
    manifest["files"][path.relative_to(run).as_posix()] = {
        "sha256": sha256(path.read_bytes()).hexdigest(), "rows": len(rows),
    }
    seal.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(meas_ingest.SinkRefusal) as refusal:
        meas_ingest.ingest_run(run)
    assert refusal.value.codes == ("MANIFEST_FILES",)


@pytest.mark.parametrize(("mutation", "expected"), (
    ("truncated", "RUN_CLOSE"),
    ("home_path", "HOME_PATH"),
    ("seq_gap", "SEQ_GAP"),
    ("manifest_hash", "MANIFEST_SHA"),
    ("mixed_clock", "CLOCK_INVALID"),
))
def test_invalid_component_refuses_whole_run(mutation, expected, tmp_path):
    run = shutil.copytree(PY_RUN, tmp_path / "run")
    manifest = run / "emit-py-r8.manifest.json"
    relative = "vp_mcp/emit-py-r8.jsonl"
    stream = run / relative
    rows = [json.loads(line) for line in stream.read_bytes().splitlines()]
    if mutation == "truncated":
        del rows[-1]
    elif mutation == "home_path":
        rows[1]["name"] = "/home/fixture/private-input"
    elif mutation == "seq_gap":
        rows[1]["seq"] += 1
    elif mutation == "mixed_clock":
        rows[1]["clock"] = "realtime"
    _write_rows(stream, rows)

    seal = json.loads(manifest.read_bytes())
    seal["files"][relative] = {
        "sha256": "0" * 64 if mutation == "manifest_hash" else sha256(stream.read_bytes()).hexdigest(),
        "rows": len(rows),
    }
    manifest.write_text(json.dumps(seal), encoding="utf-8")
    with pytest.raises(meas_ingest.SinkRefusal) as refusal:
        meas_ingest.ingest_run(run)
    assert refusal.value.codes == (expected,)

    out = tmp_path / "summary.json"
    result = _cli(run, out)
    assert result.returncode == 1
    assert [finding["code"] for finding in json.loads(result.stderr)["findings"]] == [expected]
    assert not out.exists()


@pytest.mark.parametrize(("returncode", "ok", "has_findings"), (
    (0, True, True),
    (1, True, False),
    (0, False, False),
    (0, "true", False),
    (0, 1, False),
), ids=("findings", "nonzero-exit", "false-ok", "string-ok", "integer-ok"))
def test_checker_requires_all_success_signals(returncode, ok, has_findings, monkeypatch):
    findings = [{"file": "vp_mcp/emit-py-r8.jsonl", "line": 2, "code": "SEQ_GAP", "detail": "fixture"}]
    if not has_findings:
        findings = []

    def checker_result(command, **_):
        assert command[:3] == [sys.executable, "-I", "-B"]
        return subprocess.CompletedProcess(
            command, returncode, stdout=json.dumps({"ok": ok, "findings": findings}).encode("utf-8"),
        )

    monkeypatch.setattr(meas_ingest.subprocess, "run", checker_result)
    with pytest.raises(meas_ingest.SinkRefusal, match="^sink_check_refused$") as refusal:
        meas_ingest.ingest_run(PY_RUN)
    assert refusal.value.findings == tuple(findings)


@pytest.mark.parametrize("stdout", (None, b"not JSON"), ids=("os-error", "invalid-json"))
def test_unavailable_checker_result_refuses_run(stdout, monkeypatch):
    def checker_result(command, **_):
        if stdout is None:
            raise OSError("checker unavailable")
        return subprocess.CompletedProcess(command, 0, stdout=stdout)

    monkeypatch.setattr(meas_ingest.subprocess, "run", checker_result)
    with pytest.raises(meas_ingest.SinkRefusal, match="^sink_check_result_unavailable$"):
        meas_ingest.ingest_run(CORE_RUN)


@pytest.mark.parametrize("stdout", (
    b"[]",
    b"{}",
    b'{"ok":false}',
    b'{"ok":true,"findings":{}}',
    b'{"ok":true,"findings":[null]}',
    b'{"ok":true,"findings":[{}]}',
    b'{"ok":true,"findings":[{"code":4}]}',
))
def test_invalid_checker_result_refuses_run(stdout, monkeypatch):
    def checker_result(command, **_):
        return subprocess.CompletedProcess(command, 0, stdout=stdout)

    monkeypatch.setattr(meas_ingest.subprocess, "run", checker_result)
    with pytest.raises(meas_ingest.SinkRefusal, match="^sink_check_result_invalid$"):
        meas_ingest.ingest_run(CORE_RUN)


@pytest.mark.parametrize("changed", ("manifest", "stream"))
def test_input_replacement_after_checker_is_refused(changed, monkeypatch, tmp_path):
    run = shutil.copytree(CORE_RUN, tmp_path / "run")
    target, = run.glob("*.manifest.json" if changed == "manifest" else "*/*.jsonl")
    original_checker = meas_ingest._check_run

    def check_then_change(root, manifest):
        original_checker(root, manifest)
        target.write_bytes(target.read_bytes() + b"\n")

    monkeypatch.setattr(meas_ingest, "_check_run", check_then_change)
    with pytest.raises(meas_ingest.SinkRefusal, match=f"{changed}_changed_"):
        meas_ingest.ingest_run(run)


def test_manifest_replacement_preserving_size_and_mtime_is_refused(monkeypatch, tmp_path):
    run = shutil.copytree(CORE_RUN, tmp_path / "run")
    target, = run.glob("*.manifest.json")
    replacement = tmp_path / "replacement.json"
    replacement.write_bytes(target.read_bytes())
    original_checker = meas_ingest._check_run

    def check_then_replace(root, manifest):
        original_checker(root, manifest)
        original = target.stat()
        os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
        os.replace(replacement, target)
        current = target.stat()
        assert current.st_ino != original.st_ino
        assert (current.st_size, current.st_mtime_ns) == (original.st_size, original.st_mtime_ns)

    monkeypatch.setattr(meas_ingest, "_check_run", check_then_replace)
    with pytest.raises(meas_ingest.SinkRefusal, match="^manifest_changed_during_admission$"):
        meas_ingest.ingest_run(run)


def test_nearest_rank_keeps_integers_above_float_precision():
    base = 2 ** 53
    assert meas_ingest._span_summary(list(range(base + 39, base, -2))) == {
        "count": 20, "p50_ns": base + 19, "p95_ns": base + 37, "max_ns": base + 39,
    }


def test_measurement_claim_changes_at_same_native_identity_and_uses_physical_line():
    stream, = CORE_RUN.glob("*/*.jsonl")
    data = stream.read_bytes()
    row = next(row for row in map(json.loads, data.splitlines()) if row["kind"] == "span")
    digest = sha256(data).hexdigest()
    line = row["seq"] + 2
    event = meas_ingest._measurement_event(row, digest, line, 0, 1, 123)
    changed = meas_ingest._measurement_event(
        {**row, "dur_ns": row["dur_ns"] + 1}, digest, line, 0, 1, 123,
    )
    assert event.as_dict()["source_line"] == line
    assert event.event_id == changed.event_id
    assert event.claim_digest != changed.claim_digest


def test_archive_error_is_a_sink_refusal(monkeypatch):
    def unavailable(*_):
        raise meas_ingest.ArchiveError("source_not_regular")

    monkeypatch.setattr(meas_ingest, "_admitted_manifest", unavailable)
    with pytest.raises(meas_ingest.SinkRefusal, match="^sink_input_unavailable_or_unprojectable$"):
        meas_ingest.ingest_run(CORE_RUN)


def test_empty_admitted_run_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(meas_ingest, "_admitted_manifest", lambda *_: b'{"files":{}}')
    with pytest.raises(meas_ingest.SinkRefusal, match="^empty_run$"):
        meas_ingest.ingest_run(tmp_path)


@pytest.mark.parametrize("encoded", (b"{}", b"[]", b'{"files":[]}'))
def test_unprojectable_admitted_manifest_refuses_run(encoded, monkeypatch, tmp_path):
    monkeypatch.setattr(meas_ingest, "_admitted_manifest", lambda *_: encoded)
    with pytest.raises(meas_ingest.SinkRefusal, match="^sink_input_unavailable_or_unprojectable$"):
        meas_ingest.ingest_run(tmp_path)


@pytest.mark.parametrize(("fault", "reason"), (
    ("mixed-component", "stream_component_changed"),
    ("empty", "empty_stream"),
    ("missing-field", "sink_input_unavailable_or_unprojectable"),
    ("non-object", "sink_input_unavailable_or_unprojectable"),
))
def test_invalid_admitted_stream_refuses_run(fault, reason, monkeypatch, tmp_path):
    run = shutil.copytree(CORE_RUN, tmp_path / "run")
    stream, = run.glob("*/*.jsonl")
    seal, = run.glob("*.manifest.json")
    rows = [json.loads(line) for line in stream.read_bytes().splitlines()]
    if fault == "mixed-component":
        rows[1]["component"] = "agents.client"
    elif fault == "empty":
        rows.clear()
    elif fault == "missing-field":
        del rows[1]["build"]
    else:
        rows[1] = []
    _write_rows(stream, rows)

    manifest = json.loads(seal.read_bytes())
    manifest["files"][stream.relative_to(run).as_posix()] = {
        "sha256": sha256(stream.read_bytes()).hexdigest(),
        "rows": len(rows),
    }
    encoded = json.dumps(manifest).encode("utf-8")
    monkeypatch.setattr(meas_ingest, "_admitted_manifest", lambda *_: encoded)
    with pytest.raises(meas_ingest.SinkRefusal, match=f"^{reason}$"):
        meas_ingest.ingest_run(run)


def test_summary_writer_accepts_non_ascii_canonical_json(monkeypatch, tmp_path):
    monkeypatch.setattr(meas_ingest, "_canonical", lambda value: json.dumps(value, ensure_ascii=False))
    out = tmp_path / "summary.json"
    meas_ingest._write_summary(out, {"component": "métrique"})
    assert out.read_bytes() == '{"component": "métrique"}\n'.encode("utf-8")


def test_cli_refusal_carries_recovery_contract_and_settles_same_run(tmp_path):
    run = shutil.copytree(PY_RUN, tmp_path / "run")
    stream = run / "vp_mcp" / "emit-py-r8.jsonl"
    original = stream.read_bytes()
    rows = [json.loads(line) for line in original.splitlines()]
    span = next(row for row in rows if row["kind"] == "span")
    span["dur_ns"] += 1
    stream.write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )
    out = tmp_path / "summary.json"
    result = _cli(run, out)
    assert result.returncode == 1
    payload = json.loads(result.stderr)
    assert payload["ok"] is False
    assert payload["reason"] == "sink_check_refused"
    assert payload["retry_after"] is None
    assert payload["retry_on"] == "sealed_input_changed"
    assert payload["next_command"]["scope"] == "after_required_evidence"
    assert [finding["code"] for finding in payload["findings"]] == ["MANIFEST_SHA"]
    argv = payload["next_command"]["argv"]
    again = subprocess.run(argv, capture_output=True, check=False)
    assert again.returncode == 1
    assert json.loads(again.stderr)["reason"] == "sink_check_refused"
    assert b"Traceback" not in again.stderr
    stream.write_bytes(original)
    settled = subprocess.run(argv, capture_output=True, check=False)
    assert settled.returncode == 0, settled.stderr
    summary = json.loads(out.read_bytes())
    manifest, = run.glob("*.manifest.json")
    assert summary["run_id"] == manifest.name.removesuffix(".manifest.json")


def test_cli_refusal_survives_unavailable_stderr(tmp_path):
    run = FIXTURES / "bad" / "RUN_CLOSE"
    out = tmp_path / "summary.json"
    with open("/dev/full", "wb") as sink:
        result = subprocess.run(
            [sys.executable, "-B", "-m", "engine.upstream.meas_ingest", str(run),
             "--out", str(out)],
            stdout=subprocess.PIPE, stderr=sink, check=False,
        )
    assert result.returncode == 1
    assert result.stdout == b""
    assert not out.exists()
