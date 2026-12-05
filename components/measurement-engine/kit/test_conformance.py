from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from engine.upstream import meas_ingest


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "units" / "MEAS-INGEST"
REGISTRY = Path(__file__).with_name("registry.jsonl")
PY_RUN = FIXTURES / "emit-py-r8"


def _cli(run, out, *options):
    return subprocess.run(
        [sys.executable, "-B", "-m", "kit.conformance", str(run), *options, "--out", str(out)],
        capture_output=True, check=False,
    )


@pytest.mark.parametrize("run_name", ("emit-py-r8", "core-g-r2"))
def test_main_run_receipt_is_byte_identical_on_rerun(run_name, tmp_path):
    run = FIXTURES / run_name
    manifest, = run.glob("*.manifest.json")
    receipt = tmp_path / "receipt.json"
    result = _cli(run, receipt)
    assert result.returncode == 0, result.stderr
    original = receipt.read_bytes()

    summary = tmp_path / "summary.json"
    assert meas_ingest.main([str(run), "--out", str(summary)]) == 0
    assert json.loads(original) == {
        "ok": True,
        "findings": [],
        "summary_sha256": sha256(summary.read_bytes()).hexdigest(),
        "unregistered_streams": [],
        "missing_streams": [],
    }

    result = _cli(run, receipt, "--manifest", str(manifest), "--registry", str(REGISTRY))
    assert result.returncode == 0, result.stderr
    assert receipt.read_bytes() == original


def test_corrupted_copy_is_refused(tmp_path):
    run = shutil.copytree(PY_RUN, tmp_path / "run")
    stream = run / "vp_mcp" / "emit-py-r8.jsonl"
    rows = [json.loads(line) for line in stream.read_bytes().splitlines()]
    span = next(row for row in rows if row["kind"] == "span")
    span["dur_ns"] += 1
    stream.write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )

    receipt = tmp_path / "receipt.json"
    result = _cli(run, receipt)
    assert result.returncode == 1, result.stderr
    report = json.loads(receipt.read_bytes())
    assert report["ok"] is False
    assert report["summary_sha256"] is None
    assert [finding["code"] for finding in report["findings"]] == ["MANIFEST_SHA"]


def test_unregistered_stream_is_refused(tmp_path):
    registry = tmp_path / "registry.jsonl"
    lines = REGISTRY.read_text(encoding="utf-8").splitlines(keepends=True)
    registry.write_text(
        "".join(line for line in lines if json.loads(line)["component"] != "vp_mcp"),
        encoding="utf-8",
    )

    receipt = tmp_path / "receipt.json"
    result = _cli(PY_RUN, receipt, "--registry", str(registry))
    assert result.returncode == 1, result.stderr
    report = json.loads(receipt.read_bytes())
    assert report["ok"] is False
    assert report["findings"] == [{"code": "UNREGISTERED_STREAM", "stream": "vp_mcp"}]
    assert report["unregistered_streams"] == ["vp_mcp"]
    assert report["missing_streams"] == []


def test_missing_expected_stream_is_refused(tmp_path):
    run = shutil.copytree(PY_RUN, tmp_path / "run")
    shutil.rmtree(run / "vp_mcp")
    manifest, = run.glob("*.manifest.json")
    seal = json.loads(manifest.read_bytes())
    del seal["files"]["vp_mcp/emit-py-r8.jsonl"]
    manifest.write_text(json.dumps(seal), encoding="utf-8")

    receipt = tmp_path / "receipt.json"
    result = _cli(run, receipt)
    assert result.returncode == 1, result.stderr
    report = json.loads(receipt.read_bytes())
    assert report["ok"] is False
    assert report["findings"] == [{"code": "MISSING_STREAM", "stream": "vp_mcp"}]
    assert report["unregistered_streams"] == []
    assert report["missing_streams"] == ["vp_mcp"]


def test_run_without_expected_roster_is_refused(tmp_path):
    registry = tmp_path / "registry.jsonl"
    rows = [json.loads(line) for line in REGISTRY.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        row["expected_in_runs"] = []
    registry.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    receipt = tmp_path / "receipt.json"
    result = _cli(PY_RUN, receipt, "--registry", str(registry))
    assert result.returncode == 1, result.stderr
    report = json.loads(receipt.read_bytes())
    assert report["ok"] is False
    assert report["findings"] == [{"code": "EXPECTED_ROSTER_ABSENT"}]


def test_overlap_refusal_is_canonical_and_recoverable(tmp_path):
    result = _cli(PY_RUN, PY_RUN / "receipt.json")
    assert result.returncode == 1, result.stderr
    payload = json.loads(result.stderr)
    assert payload["ok"] is False
    assert payload["reason"] == "receipt_output_unavailable_or_overlaps_input"
    assert payload["retry_after"] is None
    assert payload["retry_on"] == "output_path_changed"
    argv = payload["next_command"]["argv"]
    fixed_out = tmp_path / "receipt.json"
    argv[argv.index("--out") + 1] = str(fixed_out)
    settled = subprocess.run(argv, capture_output=True, check=False)
    assert settled.returncode == 0, settled.stderr
    assert json.loads(fixed_out.read_bytes())["ok"] is True


@pytest.mark.parametrize("code", ("RUN_CLOSE", "HOME_PATH", "SEQ_GAP", "MANIFEST_SHA", "CLOCK_INVALID"))
def test_pinned_bad_fixtures_are_refused_by_shipped_reader(code):
    with pytest.raises(meas_ingest.SinkRefusal) as refusal:
        meas_ingest.ingest_run(FIXTURES / "bad" / code)
    assert refusal.value.codes == (code,)
