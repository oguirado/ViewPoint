from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import inspect
import json
import os
from pathlib import Path
import shutil

import pytest

from engine.upstream import c4_production_adapters as c4


ROOT = Path(__file__).resolve().parents[3]
P6_INSTALLATIONS = ROOT / "runs/lv/p6-12020422/installations"
P6_PIN = "0d87069848c7785b0b878a15e08c30320a85462ca7b38bc1b82fb1f42432a4cc"
GOOD_SINK = ROOT / "tools/sink_fixtures/good"
SINK_PIN = "7d0b5493705696ed570bc818810991768c20a24e29e17ada4910dd188cbb54d9"
HASH = "a" * 64


def seal(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return encoded, sha256(encoded).hexdigest()


def run(cell, expected, observed):
    data, digest = seal({
        "cell": cell, "origin": "fixture", "expected": expected, "observed": observed,
        "producer": "fixture-producer", "reader": "fixture-reader",
    })
    return c4.replay_fixture(cell, data, expected_sha256=digest)


def test_registry():
    assert set(c4.CELLS) == {
        "blender_asset_delivery", "blender_worker_lifetime", "rea_ingest_resume",
        "rea_review_baseline", "rea_slot_replay", "lv_p2_exact_loss", "lv_p4_memo",
        "lv_p6_identity", "lv_p7_recapture", "scheduled_wa_action",
    }


@pytest.mark.parametrize("field,value,reason", [
    ("cell", None, "fixture_binding_mismatch"),
    ("origin", None, "fixture_binding_mismatch"),
    ("reader", None, "nonindependent_fixture"),
    ("producer", None, "nonindependent_fixture"),
    ("reader", "   ", "nonindependent_fixture"),
    ("producer", "   ", "nonindependent_fixture"),
    ("expected", None, "fixture_operands_required"),
    ("observed", None, "fixture_operands_required"),
    ("expected", [], "fixture_operands_required"),
    ("observed", 7, "fixture_operands_required"),
])
def test_fixture_envelope_rejects_missing_or_malformed_fields(field, value, reason):
    expected, observed = _ingest()
    fixture = {"cell": "rea_ingest_resume", "origin": "fixture", "expected": expected,
               "observed": observed, "producer": "fixture-producer", "reader": "fixture-reader"}
    if value is None:
        del fixture[field]
    else:
        fixture[field] = value
    data, digest = seal(fixture)
    with pytest.raises(ValueError, match=reason):
        c4.replay_fixture("rea_ingest_resume", data, expected_sha256=digest)


def _sink_builds():
    return dict.fromkeys(("adapter.frames", "agents.mvctl", "core.serve"),
                         "4f1381662ae3075bb4958047267e58db9dc7ede1")


def _sink(root, pin=SINK_PIN, builds=None):
    if builds is None:
        builds = _sink_builds()
    return c4.read_closed_sink(root, "sink-run", manifest_sha256=pin, builds=builds)


def test_sink_closed_and_read_only():
    rows = _sink(GOOD_SINK)
    assert {name: len(items) for name, items in rows.items()} == {
        "adapter.frames": 5, "agents.mvctl": 3, "core.serve": 4,
    }
    assert all(items[-1]["status"] == "ok" for items in rows.values())


@pytest.mark.parametrize("fault,reason", [
    ("open", "sink_run_not_closed"),
    ("bytes", "sink_stream_digest_mismatch"),
    ("build", "sink_row_binding"),
])
def test_sink_contrasts(tmp_path, fault, reason):
    root = tmp_path / "run"
    shutil.copytree(GOOD_SINK, root)
    pin, builds = SINK_PIN, _sink_builds()
    if fault == "open":
        path = root / "sink-run.manifest.json"
        manifest = json.loads(path.read_bytes())
        manifest["status"] = "OPEN"
        data, pin = seal(manifest)
        path.write_bytes(data)
    if fault == "bytes":
        path = root / "core.serve/sink-run.jsonl"
        path.write_bytes(path.read_bytes() + b"\n")
    if fault == "build":
        builds["agents.mvctl"] = "b" * 40
    with pytest.raises(ValueError, match=reason):
        _sink(root, pin, builds)


@pytest.mark.parametrize("variable", ["VP_MEAS_PAIR", "VP_MEAS_ARM", "VP_MEAS_ORDER", "VP_MEAS_BLOCK"])
def test_sink_rejects_unregistered_row_binding(tmp_path, variable, monkeypatch):
    root = tmp_path / "run"
    shutil.copytree(GOOD_SINK, root)
    path = root / "sink-run.manifest.json"
    manifest = json.loads(path.read_bytes())
    del manifest["env"][variable]
    data, pin = seal(manifest)
    path.write_bytes(data)

    with pytest.raises(ValueError, match="sink_row_binding"):
        _sink(root, pin)

    mutant = _mutant(
        c4.read_closed_sink, 'row.get(field) == env.get(variable)',
        'variable not in env or row.get(field) == env[variable]',
    )
    monkeypatch.setattr(c4, "read_closed_sink", mutant)
    assert _sink(root, pin)


def _ingest(fresh=False):
    frames, read_frames = [], []
    for index, pts in enumerate((0, 40) if fresh else (-40, -40, 0)):
        rgb, png = bytes([index]), b"png" + bytes([index])
        frame = {"index": index, "pts": pts, "rgb_sha256": sha256(rgb).hexdigest(),
                 "png_sha256": sha256(png).hexdigest()}
        frames.append(frame)
        read_frames.append({"index": index, "pts": pts, "repeated_pts": not fresh and index == 1,
                            "rgb_hex": rgb.hex(), "png_hex": png.hex()})
    file = b"chunk"
    proof = {"start": 0, "end": len(frames)}
    expected = {"source_sha256": HASH, "source_bytes": 17, "stream": "video",
                "time_base": [1, 1000], "mode": "fresh" if fresh else "resume",
                "prior_sha256": None if fresh else HASH, "frames": frames,
                "chunks": [] if fresh else [{**proof, "sha256": sha256(file).hexdigest()}]}
    observed = {**expected, "frames": read_frames,
                "chunks": [] if fresh else [{**proof, "bytes_hex": file.hex()}]}
    return expected, observed


@pytest.mark.parametrize("fresh,frames", [(False, 3), (True, 2)])
def test_rea_ingest_healthy_and_repeated_pts(fresh, frames):
    assert run("rea_ingest_resume", *_ingest(fresh))["verified_frames"] == frames


def _timed_ingest(expected, observed, finish, ends):
    window = {"clock": "fixture-clock", "start_ns": 10, "end_ns": 100_000_010}
    for data in (expected, observed):
        data.update(end_pts=finish, work_window=window)
        for frame, end in zip(data["frames"], ends):
            frame["end_pts"] = end
    return window


def test_rea_goodput_counts_repeated_pts_once_and_requires_a_bound_end():
    expected, observed = _ingest()
    window = _timed_ingest(expected, observed, 40, [0, 0, 40])
    assert run("rea_ingest_resume", expected, observed)["source_seconds_per_wall_second"] == Fraction(4, 5)
    for changed in ({**window, "clock": "other"}, {**window, "end_ns": 10}):
        observed["work_window"] = changed
        assert run("rea_ingest_resume", expected, observed)["source_seconds_per_wall_second"] is None
    observed.update(end_pts=39, work_window=window)
    assert run("rea_ingest_resume", expected, observed)["source_seconds_per_wall_second"] is None


@pytest.mark.parametrize("clock", ["   ", 7])
def test_rea_goodput_requires_string_clock(clock):
    expected, observed = _ingest()
    window = _timed_ingest(expected, observed, 40, [0, 0, 40])
    window["clock"] = clock
    result = run("rea_ingest_resume", expected, observed)
    assert result["verified_frames"] == len(expected["frames"])
    assert result["source_seconds_per_wall_second"] is None


@pytest.mark.parametrize("value", [True, 1.0])
def test_ingest_reference_size_requires_type_parity(value):
    expected, observed = _ingest()
    expected["source_bytes"], observed["source_bytes"] = 1, value
    with pytest.raises(ValueError, match="wrong_source_bytes"):
        run("rea_ingest_resume", expected, observed)


def test_rea_goodput_leaves_unobserved_gap_uncredited():
    expected, observed = _ingest(fresh=True)
    for data in (expected, observed):
        data["frames"][1]["pts"] = 960
    _timed_ingest(expected, observed, 1000, [40, 1000])
    observed["end_pts"] = 40
    assert run("rea_ingest_resume", expected, observed)["source_seconds_per_wall_second"] is None
    observed["end_pts"] = 1000
    assert run("rea_ingest_resume", expected, observed)["source_seconds_per_wall_second"] == Fraction(4, 5)
    del observed["frames"][0]["end_pts"]
    assert run("rea_ingest_resume", expected, observed)["source_seconds_per_wall_second"] is None


@pytest.mark.parametrize("time_base", [[1, 0], [1], [True, 1000], [1, 1000.0]])
def test_rea_rejects_invalid_time_base_without_window(time_base):
    expected, observed = _ingest()
    expected.update(time_base=time_base, work_window=None)
    observed["time_base"] = time_base
    with pytest.raises(ValueError, match="invalid_time_base"):
        run("rea_ingest_resume", expected, observed)


@pytest.mark.parametrize("fault,reason", [
    ("pts", "duplicate_pts_unaccounted"), ("chunk", "missing_resume_chunk"),
    ("chunk_bytes", "missing_resume_chunk"), ("chunk_start", "missing_resume_chunk"),
    ("chunk_end", "missing_resume_chunk"), ("chunk_bool", "missing_resume_chunk"),
    ("rgb", "frame_digest_mismatch"), ("png", "frame_digest_mismatch"),
])
def test_ingest_faults(fault, reason):
    expected, observed = _ingest()
    if fault == "pts":
        observed["frames"][1]["repeated_pts"] = False
    if fault == "chunk":
        observed["chunks"].clear()
    if fault == "chunk_bytes":
        observed["chunks"][0]["bytes_hex"] = "00"
    if fault == "chunk_start":
        observed["chunks"][0]["start"] = 1
    if fault == "chunk_end":
        observed["chunks"][0]["end"] -= 1
    if fault == "chunk_bool":
        observed["chunks"][0]["start"] = False
    if fault in ("rgb", "png"):
        observed["frames"][0][f"{fault}_hex"] = "77"
    with pytest.raises(ValueError, match=reason):
        run("rea_ingest_resume", expected, observed)


def _baseline():
    cases = {"known-good": "pass", "clean-sham": "pass", "partial": "incomplete",
             **c4.REA_BASELINE_NEGATIVES}
    rows = [
        {"offer_id": offer, "field": "admission", "fixture_sha256": HASH,
         "inputs_sha256": HASH, "rc": int(disposition != "pass"),
         "classification": disposition, "literals_sha256": HASH, "evidence_sha256": HASH,
         "origin": "fixture", "receipt_present": offer not in ("missing_receipt", "unscoped_mp4"),
         "operational_failure": "scoped PID namespace required" if offer == "unscoped_mp4" else None}
        for offer, disposition in cases.items()
    ]
    baseline = {"pin": c4.REA_BASELINE_PIN, "rows": rows}
    return baseline, deepcopy(baseline)


def test_rea_baseline_preserves_six_actual_rejections_and_incomplete():
    result = run("rea_review_baseline", *_baseline())
    assert result["rejected_controls"] == tuple(c4.REA_BASELINE_NEGATIVES)
    assert result["verified_rows"] == result["assigned_rows"] == 9
    assert result["counts"]["diff"]["incomplete"]["observed"] == 1


@pytest.mark.parametrize("control", tuple(c4.REA_BASELINE_NEGATIVES))
def test_rea_baseline_requires_each_negative(control):
    expected, observed = _baseline()
    for data in (expected, observed):
        next(row for row in data["rows"] if row["offer_id"] == control)["classification"] = "pass"
    with pytest.raises(ValueError, match=f"negative_not_rejected:{control}"):
        run("rea_review_baseline", expected, observed)


def test_rea_baseline_reopened_rows_and_incumbent_gap():
    expected, observed = _baseline()
    for rows in (expected["rows"], observed["rows"]):
        next(row for row in rows if row["offer_id"] == "old_result").update(
            incumbent_gap=True, classification="pass", rc=0)
    assert run("rea_review_baseline", expected, observed)["incumbent_gaps"] == ("old_result",)
    observed["rows"].pop()
    with pytest.raises(ValueError, match="review_row_roster_mismatch"):
        run("rea_review_baseline", expected, observed)


def _slot(occurrence="offered"):
    expected = {
        "occurrence": occurrence, "input_generation": 1, "provider": "fixture-provider",
        "schema_sha256": HASH, "transport": "mcp", "operation": "slot.inspect",
        "checkout": "pinned-fixture", "checkpoint": "intro", "manifest_sha256": HASH,
        "chunks": [HASH], "request": "req", "crop": [5, 6, 1, 1],
        "events": [["enter", 17]], "pixels_sha256": sha256(b"rgb").hexdigest(),
    }
    observed = {**deepcopy(expected), "terminal": "completed", "terminal_receipt": HASH,
                "pixel_hex": b"rgb".hex()}
    return expected, observed


def test_rea_slot_plant_and_clean():
    for occurrence in ("authored-checkpoint", "healthy"):
        assert run("rea_slot_replay", *_slot(occurrence))["verified"] == 1


@pytest.mark.parametrize("field,value,reason", [
    ("checkpoint", "previous", "wrong_checkpoint_occurrence"),
    ("terminal", None, "slot_terminal_unverified"),
    ("provider", "different", "wrong_slot_provider"),
    ("crop", [2, 4, 1, 1], "slot_pixel_mismatch"),
    ("events", [["leave", 17]], "slot_behaviour_mismatch"),
    ("pixel_hex", "ff", "slot_pixel_mismatch"),
])
def test_rea_slot_negatives(field, value, reason):
    expected, observed = _slot()
    observed[field] = value
    with pytest.raises(ValueError, match=reason):
        run("rea_slot_replay", expected, observed)


def _loss(dropped=2):
    expected = {"boundaries": {"vserve/png": {"eligible": 4, "emitted": 4 - dropped,
                                            "dropped": dropped},
                               "cli/raw": {"eligible": 0, "emitted": 0, "dropped": 0},
                               "toro.external.stage/v1": None},
                "stale_inodes": ["owned:1"], "foreign_files": {"other": ["dev:2", HASH]}}
    return expected, {**deepcopy(expected), "remaining_inodes": ["dev:2"]}


@pytest.mark.parametrize("dropped", [0, 2])
def test_lv_p2_over_cap_and_healthy(dropped):
    result = run("lv_p2_exact_loss", *_loss(dropped))
    assert result["boundaries"]["vserve/png"]["dropped"] == dropped
    assert result["boundaries"]["toro.external.stage/v1"] is None
    assert result["off_parity"] is None


@pytest.mark.parametrize("fault,reason", [
    ("foreign", "foreign_file_touch"), ("inode", "stale_inode_relocated"),
    ("missing", "missing_loss_denominator"), ("unexpected", "missing_loss_denominator"),
    ("null-inodes", "missing_inode_census"), ("string-inodes", "missing_inode_census"),
    ("exact", "loss_accounting_mismatch"), ("conservation", "loss_not_conserved"),
])
def test_lv_p2_negatives(fault, reason):
    expected, observed = _loss()
    if fault == "foreign":
        observed["foreign_files"] = {}
    if fault == "inode":
        observed["remaining_inodes"].append("owned:1")
    if fault == "missing":
        observed["boundaries"]["cli/raw"] = None
    if fault == "unexpected":
        observed["boundaries"]["toro.external.stage/v1"] = observed["boundaries"]["cli/raw"]
    if fault in ("null-inodes", "string-inodes"):
        observed["remaining_inodes"] = None if fault == "null-inodes" else "dev:2"
    if fault == "exact":
        observed["boundaries"]["vserve/png"].update(emitted=3, dropped=1)
    if fault == "conservation":
        for data in (expected, observed):
            data["boundaries"]["vserve/png"]["dropped"] = 3
    with pytest.raises(ValueError, match=reason):
        run("lv_p2_exact_loss", expected, observed)


def _memo(frames="abababa"):
    case = {"canonical_reply": HASH, "eligible_rows": [HASH], "file_content": [HASH],
            "stage_rows": [HASH], "params_sha256": HASH,
            "bypass": {"marks_out": ["inode1", HASH], "crop_dir": ["inode2", HASH],
                       "@session/mask": ["inode3", HASH]},
            "frames": list(frames)}
    expected = {"cases": {"alternating": case}}
    return expected, {**deepcopy(expected), "memo_counters": {"hits": 1000}}


@pytest.mark.parametrize("frames,hits,equal", [("abababa", 4, 0), ("abcdefg", 0, 0), ("aaa", 1, 2)])
def test_lv_p4_external_semantics_and_untrusted_counts(frames, hits, equal):
    result = run("lv_p4_memo", *_memo(frames))
    assert result["expected_repeat_hits"] == {"alternating": hits}
    assert result["current_eq_previous"] == {"alternating": equal}
    assert result["memo_counters_verified"] is False
    assert result["physical_floor"] is None


@pytest.mark.parametrize("field,value,error", [
    ("canonical_reply", "stale", "E_P4_PARITY"),
    ("eligible_rows", [], "E_P4_PARITY"),
    ("file_content", {}, "E_P4_PARITY"),
    ("stage_rows", [], "E_P4_PARITY"),
    ("params_sha256", "stale", "params_invalidation"),
    ("bypass", {}, "E_P4_BYPASS"),
    ("bypass", None, "E_P4_BYPASS"),
    ("frames", ["a", "a"], "memo_frames_mismatch"),
])
def test_lv_p4_negatives(field, value, error):
    expected, observed = _memo()
    observed["cases"]["alternating"][field] = value
    with pytest.raises(ValueError, match=error):
        run("lv_p4_memo", expected, observed)


def test_lv_p6_archived_installations():
    if not P6_INSTALLATIONS.is_dir():
        pytest.skip("AUSENTE: archived P6 installations carry host paths and stay out of the public tree")
    result = c4.replay_p6_archived(P6_INSTALLATIONS, fixture_sha256=P6_PIN)
    assert result["verified"] == result["assigned"] == 5
    assert result["claim"] == "ACCOUNTING_ONLY"
    assert all(case["exact_bytes"] for case in result["cases"].values())


@pytest.mark.parametrize("fault", ["P-tampered", "P-forged", "P-dirty-build", "always_absent"])
def test_lv_p6_negatives(tmp_path, fault):
    if not P6_INSTALLATIONS.is_dir():
        pytest.skip("AUSENTE: archived P6 installations carry host paths and stay out of the public tree")
    root = tmp_path / "installations"
    shutil.copytree(P6_INSTALLATIONS, root)
    if fault == "P-tampered":
        (root / "full/tesseract").write_bytes(b"changed")
    else:
        path = root / "full/observed.json"
        roster = json.loads(path.read_bytes())
        if fault == "P-forged":
            roster["ocr_binary_sha256"] = HASH
        if fault == "P-dirty-build":
            roster["ve_worktree_state"] = "dirty"
        if fault == "always_absent":
            roster.update(ocr_binary_sha256="absent", tessdata_eng_sha256="absent")
        path.write_text(json.dumps(roster), encoding="utf-8")
    result = c4.replay_p6_archived(root, fixture_sha256=P6_PIN)
    assert result["verified"] == 4
    assert result["cases"]["full"]["verified"] is False


def _recapture(visible=False):
    scene = "cursor_blink" if visible else "static_text"
    pairs = [{"session": "scene-session", "scene": scene,
              "captures": ["a", "b"], "byte_identical": not visible, "ve_changed": visible,
              "tiles": 4, "changed_tiles": int(visible)}]
    left = {"scene": scene, "tiles": ["01", "02", "03", "04"], "frame_hex": "01020304"}
    right = ({"scene": scene, "tiles": ["01", "02", "03", "05"], "frame_hex": "01020305"}
             if visible else deepcopy(left))
    return {"pairs": pairs}, {"pairs": deepcopy(pairs), "captures": {
        "scene-session": {"a": left, "b": right},
    }}


@pytest.mark.parametrize("visible", [False, True])
def test_lv_p7_known_change_and_static_sham(visible):
    result = run("lv_p7_recapture", *_recapture(visible))
    assert not result["threshold_binding"]
    assert result["totals"]["tile_identical_tiles"] == 4 - int(visible)


@pytest.mark.parametrize("field,value,reason", [
    ("changed_tiles", 1, "recapture_tile_mismatch"),
    ("byte_identical", False, "recapture_pair_mismatch"),
    ("scene", "widgets", "recapture_wrong_scene_or_pair"),
    ("captures", ["a", "a"], "recapture_wrong_scene_or_pair"),
])
def test_lv_p7_negatives(field, value, reason):
    expected, observed = _recapture()
    observed["pairs"][0][field] = value
    with pytest.raises(ValueError, match=reason):
        run("lv_p7_recapture", expected, observed)


def _wa():
    provenance = {"source_sha256": HASH, "capture_seq": 9, "params_sha256": HASH,
                  "reply_sha256": HASH}
    offer = {**provenance, "actor": "wa", "reader": "reader", "occurrence": "offer",
             "target": "known-toggle", "clock": "fixture-clock", "state": "on", "offer_ns": 10,
             "deadline_ns": 50, "fence_required": True}
    action = {"occurrence": "offer", "target": "known-toggle", "clock": "fixture-clock",
              "producer": "wa", "status": "completed", "tick_ns": 20, "fence": "drained"}
    readback = {**action, "producer": "reader", "state": "on", "tick_ns": 30}
    return {"offers": [offer]}, {"_DIFF_STAGE_DROPPED": 3, "attempts": {
        "offer": {**provenance, "action": action, "readback": readback, "retired": True},
    }}


@pytest.mark.parametrize("read_ns", [30, 50])
def test_wa_fixture_plant_and_inclusive_horizon(read_ns):
    expected, observed = _wa()
    observed["attempts"]["offer"]["readback"]["tick_ns"] = read_ns
    result = run("scheduled_wa_action", expected, observed)
    assert result["verified"] == result["assigned"] == 1
    assert result["assigned_p95"]["value_ns"] == read_ns - 10
    assert result["diff_result_ready"] == "progress"
    assert result["_DIFF_STAGE_DROPPED"] == 3


@pytest.mark.parametrize("fault,reason", [
    ("wrong-target", "wrong_action_target"),
    ("lost-readback", "observer_loss"),
    ("missing-action", "action_unverified"),
    ("null-action", "action_unverified"),
    ("retained", "retained_subprocess"),
    ("stale", "stale_capture_or_reply"),
])
def test_wa_negatives_remain_assigned(fault, reason):
    expected, observed = _wa()
    row = observed["attempts"]["offer"]
    if fault == "wrong-target":
        row["action"]["target"] = "other-toggle"
    if fault == "lost-readback":
        row["readback"] = None
    if fault == "missing-action":
        del row["action"]
    if fault == "null-action":
        row["action"] = None
    if fault == "retained":
        row["retired"] = False
    if fault == "stale":
        row["capture_seq"] = 8
    result = run("scheduled_wa_action", expected, observed)
    assert result["assigned"] == 1
    assert result["verified"] == 0
    assert result["unverified"] == {"offer": reason}
    assert result["assigned_p95"]["value_ns"] is None


@pytest.mark.parametrize("reason", [
    "DERIVED_FIELD", "CORR_KEY", "COUNTER_DECREASE", "HOME_PATH", "KEY_LIKE",
    "CENSORED_REASON", "ROW_FIELDS", "JSON_NONCANONICAL", "ROW_TYPE",
    "MANIFEST_ENV", "MANIFEST_FIELDS",
])
def test_sink_rejects_frozen_contract_faults(reason):
    root = GOOD_SINK.parent / "bad" / reason
    pin = sha256((root / "sink-run.manifest.json").read_bytes()).hexdigest()
    with pytest.raises(ValueError, match=reason):
        _sink(root, pin, {"core.serve": _sink_builds()["core.serve"]})


@pytest.mark.parametrize("case,reason", [
    ("manifest_array", "evidence_object_required"),
    ("invalid_build", "invalid_sink_registration"),
    ("extra_stream", "sink_stream_roster_mismatch"),
    ("root_jsonl", "sink_stream_roster_mismatch"),
    ("negative_duration", "ROW_VALUE"),
    ("bad_open_hash", "ROW_HASH"),
    ("row_array", "ROW_TYPE"),
])
def test_sink_rejects_repinned_invalid_data(tmp_path, case, reason):
    root = tmp_path / "run"
    shutil.copytree(GOOD_SINK, root)
    builds = _sink_builds()
    manifest_path = root / "sink-run.manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    path = root / "core.serve/sink-run.jsonl"
    if case == "manifest_array":
        manifest = []
    elif case == "invalid_build":
        builds["adapter.frames"] = "not-a-full-git-id"
    elif case in ("extra_stream", "root_jsonl"):
        parent = path.parent if case == "extra_stream" else root
        (parent / "other.jsonl").write_bytes(b"")
    else:
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        if case == "negative_duration":
            next(row for row in rows if row["kind"] == "span")["dur_ns"] = -1
        elif case == "bad_open_hash":
            rows[0]["argv_sha256"] = ""
        else:
            rows[1] = []
        raw = b"".join(seal(row)[0] + b"\n" for row in rows)
        path.write_bytes(raw)
        manifest["files"]["core.serve/sink-run.jsonl"]["sha256"] = sha256(raw).hexdigest()
    raw, pin = seal(manifest)
    manifest_path.write_bytes(raw)
    with pytest.raises(ValueError, match=reason):
        _sink(root, pin, builds)


def test_archive_allows_link_above_root_but_refuses_links_and_fifo_inside(tmp_path):
    if not P6_INSTALLATIONS.is_dir():
        pytest.skip("AUSENTE: archived P6 installations carry host paths and stay out of the public tree")
    actual = tmp_path / "actual"
    actual.mkdir()
    parent = tmp_path / "linked"
    parent.symlink_to(actual, target_is_directory=True)
    shutil.copytree(GOOD_SINK, actual / "run")
    shutil.copytree(P6_INSTALLATIONS, actual / "installations")
    assert _sink(parent / "run")["core.serve"]
    installations = parent / "installations"
    assert c4.replay_p6_archived(installations, fixture_sha256=P6_PIN)["verified"] == 5
    asset = installations / "full/tesseract"
    asset.rename(actual / "binary")
    asset.symlink_to(actual / "binary")
    with pytest.raises(ValueError, match="unavailable_evidence_file"):
        c4.replay_p6_archived(installations, fixture_sha256=P6_PIN)
    asset.unlink()
    os.mkfifo(asset)
    with pytest.raises(ValueError, match="nonregular_evidence_file"):
        c4.replay_p6_archived(installations, fixture_sha256=P6_PIN)
    component = parent / "run/core.serve"
    component.rename(actual / "component")
    component.symlink_to(actual / "component", target_is_directory=True)
    with pytest.raises(ValueError, match="sink_stream_roster_mismatch"):
        _sink(parent / "run")


def test_rea_controls_apply_to_each_bound_field():
    expected, observed = _baseline()
    for data in (expected, observed):
        row = next(row for row in data["rows"] if row["offer_id"] == "valid_hash_wrong_crop")
        row["field"] = "visible_difference"
    assert "valid_hash_wrong_crop" in run("rea_review_baseline", expected, observed)["rejected_controls"]
    for data in (expected, observed):
        row = next(row for row in data["rows"] if row["offer_id"] == "valid_hash_wrong_crop")
        data["rows"].append({**row, "field": "admission", "classification": "pass"})
    with pytest.raises(ValueError, match="negative_not_rejected:valid_hash_wrong_crop"):
        run("rea_review_baseline", expected, observed)


@pytest.mark.parametrize("reason", [None, "different refusal"])
def test_rea_unscoped_requires_namespace_refusal(reason):
    expected, observed = _baseline()
    for data in (expected, observed):
        next(row for row in data["rows"] if row["offer_id"] == "unscoped_mp4")["operational_failure"] = reason
    with pytest.raises(ValueError, match="negative_not_rejected:unscoped_mp4"):
        run("rea_review_baseline", expected, observed)


def test_rea_candidate_can_close_incumbent_gap_and_preserves_passes():
    expected, observed = _baseline()
    prior = next(row for row in expected["rows"] if row["offer_id"] == "old_result")
    prior.update(incumbent_gap=True, classification="pass", rc=0)
    with pytest.raises(ValueError, match="review_classification_mismatch"):
        run("rea_review_baseline", expected, observed)
    expected["comparison"] = "candidate"
    result = run("rea_review_baseline", expected, observed)
    assert result["incumbent_gaps"] == ()
    assert "old_result" in result["rejected_controls"]
    assert result["counts"]["status"] == "FAIL"
    assert {"incumbent": "pass", "observed": "fail", "rows": 1} in result["classification_transitions"]
    next(row for row in observed["rows"] if row["offer_id"] == "known-good")["classification"] = "unknown"
    with pytest.raises(ValueError, match="incumbent_pass_regression"):
        run("rea_review_baseline", expected, observed)


@pytest.mark.parametrize("mode,offer_id,before,after,flags,reason", [
    ("candidate", "known-good", "pass", "fail", (True, False), "false_incumbent_gap"),
    ("incumbent_replay", "known-good", "pass", "pass", (True, True), "false_incumbent_gap"),
    ("candidate", "known-good", "pass", "pass", (False, True), "false_incumbent_gap"),
    ("candidate", "stale_output", "fail", "pass", (True, False), "false_incumbent_gap"),
    ("candidate", "old_result", "unknown", "pass", (True, False), "negative_not_rejected:old_result"),
    ("candidate", "stale_output", "fail", "fail", (False, True), "false_incumbent_gap"),
    ("incumbent_replay", "stale_output", "fail", "fail", (False, True), "false_incumbent_gap"),
    ("candidate", "old_result", "unknown", "unknown", (True, True), "false_incumbent_gap"),
])
def test_rea_rejects_forged_or_regressed_gap(mode, offer_id, before, after, flags, reason):
    expected, observed = _baseline()
    expected["comparison"] = mode
    for data, classification, marked in zip((expected, observed), (before, after), flags):
        row = next(row for row in data["rows"] if row["offer_id"] == offer_id)
        row.update(classification=classification, incumbent_gap=marked)
    with pytest.raises(ValueError, match=reason):
        run("rea_review_baseline", expected, observed)


def test_rea_candidate_repairs_negative_without_incumbent_pass_regression():
    expected, observed = _baseline()
    expected["comparison"] = "candidate"
    row = next(row for row in expected["rows"] if row["offer_id"] == "old_result")
    row["classification"] = "pass"
    assert "old_result" in run("rea_review_baseline", expected, observed)["rejected_controls"]


@pytest.mark.parametrize("failure", [None, "different refusal"])
def test_rea_candidate_cannot_relabel_unscoped_gap(failure):
    expected, observed = _baseline()
    expected["comparison"] = "candidate"
    prior, reopened = (next(row for row in data["rows"] if row["offer_id"] == "unscoped_mp4")
                       for data in (expected, observed))
    prior.update(incumbent_gap=True, operational_failure="incumbent failure")
    reopened["operational_failure"] = prior["operational_failure"]
    assert run("rea_review_baseline", expected, observed)["incumbent_gaps"] == ("unscoped_mp4",)
    reopened["operational_failure"] = failure
    with pytest.raises(ValueError, match="negative_not_rejected:unscoped_mp4"):
        run("rea_review_baseline", expected, observed)


def test_rea_candidate_can_retain_unresolved_gap():
    expected, observed = _baseline()
    expected["comparison"] = "candidate"
    for data, marked in ((expected, True), (observed, False)):
        row = next(row for row in data["rows"] if row["offer_id"] == "old_result")
        row.update(classification="unknown", incumbent_gap=marked)
    assert run("rea_review_baseline", expected, observed)["incumbent_gaps"] == ("old_result",)


@pytest.mark.parametrize("field,value", [
    ("schema_sha256", "non-sha"), ("manifest_sha256", ""), ("chunks", ["invalid"]),
    ("provider", ""), ("checkpoint", ""),
])
def test_slot_rejects_shared_invalid_identity(field, value):
    expected, observed = _slot()
    expected[field] = observed[field] = value
    with pytest.raises(ValueError, match="wrong_"):
        run("rea_slot_replay", expected, observed)


@pytest.mark.parametrize("witness,change", [
    (None, "omit"), ("@session/mask", "omit"), ("marks_out", "omit"), ("crop_dir", "omit"),
    ("marks_out", "digest"), ("crop_dir", "inode"),
    ("marks_out", "omit_both"), ("crop_dir", "omit_both"), ("@session/mask", "omit_both"),
])
def test_lv_p4_checks_bypass_witnesses(witness, change):
    expected, observed = _memo()
    case = observed["cases"]["alternating"]
    if witness is None:
        del case["bypass"]
    elif change == "digest":
        case["bypass"][witness] = ["inode1", "b" * 64]
    elif change == "inode":
        case["bypass"][witness][0] = "different-inode"
    else:
        del case["bypass"][witness]
        if change == "omit_both":
            del expected["cases"]["alternating"]["bypass"][witness]
    with pytest.raises(ValueError, match="E_P4_BYPASS"):
        run("lv_p4_memo", expected, observed)


@pytest.mark.parametrize("field,value,reason", [
    ("params_sha256", "non-digest", "params_invalidation"),
    ("params_sha256", None, "params_invalidation"),
    ("bypass", {}, "E_P4_BYPASS"),
])
def test_lv_p4_shared_malformed_value_cannot_prove_parity(field, value, reason):
    expected, observed = _memo()
    for data in (expected, observed):
        data["cases"]["alternating"][field] = value
    with pytest.raises(ValueError, match=reason):
        run("lv_p4_memo", expected, observed)


@pytest.mark.parametrize("fault,case", [
    ("path_present", "missing"), ("path_absent", "full"),
    ("tessdata", "full"), ("changed_binary_and_observation", "full"),
])
def test_lv_p6_rejects_presence_and_byte_faults(tmp_path, fault, case):
    if not P6_INSTALLATIONS.is_dir():
        pytest.skip("AUSENTE: archived P6 installations carry host paths and stay out of the public tree")
    root = tmp_path / "installations"
    shutil.copytree(P6_INSTALLATIONS, root)
    path = root / case / "observed.json"
    roster = json.loads(path.read_bytes())
    if fault == "tessdata":
        (root / case / "tessdata/eng.traineddata").write_bytes(b"changed")
    elif fault == "changed_binary_and_observation":
        content = b"changed"
        (root / case / "tesseract").write_bytes(content)
        roster["ocr_binary_sha256"] = sha256(content).hexdigest()
    else:
        roster["ocr_binary_path"] = "/usr/bin/tesseract" if fault == "path_present" else "absent"
    path.write_bytes(seal(roster)[0])
    result = c4.replay_p6_archived(root, fixture_sha256=P6_PIN)
    assert result["verified"] == 4 and result["cases"][case]["verified"] is False


@pytest.mark.parametrize("path_value", ["", "   ", None, 123, "/other/install/tesseract"])
def test_lv_p6_observed_path_validation_preserves_location_exclusion(tmp_path, path_value):
    if not P6_INSTALLATIONS.is_dir():
        pytest.skip("AUSENTE: archived P6 installations carry host paths and stay out of the public tree")
    root = tmp_path / "installations"
    shutil.copytree(P6_INSTALLATIONS, root)
    path = root / "full/observed.json"
    roster = json.loads(path.read_bytes())
    roster["ocr_binary_path"] = path_value
    path.write_bytes(seal(roster)[0])
    result = c4.replay_p6_archived(root, fixture_sha256=P6_PIN)
    assert result["cases"]["full"]["verified"] is (path_value == "/other/install/tesseract")
    assert result["cases"]["full"]["ocr_binary_path"] == path_value


@pytest.mark.parametrize("case,path_value", [("full", "absent"), ("missing", "/other/install/tesseract")])
def test_lv_p6_pinned_expected_path_must_match_presence(tmp_path, case, path_value):
    if not P6_INSTALLATIONS.is_dir():
        pytest.skip("AUSENTE: archived P6 installations carry host paths and stay out of the public tree")
    root = tmp_path / "installations"
    shutil.copytree(P6_INSTALLATIONS, root)
    path = root / case / "expected.json"
    roster = json.loads(path.read_bytes())
    roster["ocr_binary_path"] = path_value
    path.write_bytes(seal(roster)[0])
    manifest = root / "fixtures.json"
    fixtures = json.loads(manifest.read_bytes())
    fixtures[case]["expected_roster"] = roster
    data, pin = seal(fixtures)
    manifest.write_bytes(data)
    result = c4.replay_p6_archived(root, fixture_sha256=pin)
    assert result["verified"] == 4 and result["cases"][case]["verified"] is False


@pytest.mark.parametrize("visible", [True, False])
def test_lv_p7_registered_blink_counts_remain_advisory(visible):
    expected, observed = _recapture(visible=True)
    if not visible:
        captures = observed["captures"]["scene-session"]
        captures["b"] = deepcopy(captures["a"])
        for data in (expected, observed):
            data["pairs"][0].update(byte_identical=True, changed_tiles=0, ve_changed=False)
    result = run("lv_p7_recapture", expected, observed)
    assert result["totals"]["changed_tiles"] == int(visible)
    assert result["totals"]["false_change_tiles"] == 0
    assert result["threshold_binding"] is False


@pytest.mark.parametrize("fault,reason", [
    ("ve_changed", "recapture_pair_mismatch"),
    ("same_capture", "recapture_pair_mismatch"),
    ("registered_tiles", "recapture_tile_mismatch"),
    ("frame_tile_contradiction", "recapture_frame_tile_contradiction"),
])
def test_lv_p7_blink_rejects_forged_or_contradictory_outcomes(fault, reason):
    expected, observed = _recapture(visible=True)
    captures = observed["captures"]["scene-session"]
    if fault == "ve_changed":
        observed["pairs"][0]["ve_changed"] = False
    elif fault == "same_capture":
        captures["b"] = deepcopy(captures["a"])
        observed["pairs"][0].update(byte_identical=True, changed_tiles=0, ve_changed=False)
    elif fault == "registered_tiles":
        expected["pairs"][0]["changed_tiles"] = 2
    else:
        captures["b"]["frame_hex"] = captures["a"]["frame_hex"]
        for data in (expected, observed):
            data["pairs"][0]["byte_identical"] = True
    with pytest.raises(ValueError, match=reason):
        run("lv_p7_recapture", expected, observed)


@pytest.mark.parametrize("fault,reason", [
    ("null_change", "recapture_pair_mismatch"), ("empty_frame", "missing_capture_bytes"),
    ("false_ve_change", "recapture_static_change"),
    ("empty_tile", "missing_capture_bytes"), ("single_pixel_jitter", "recapture_tile_mismatch"),
    ("changed_frame", "recapture_pair_mismatch"), ("acknowledged_jitter", "recapture_static_change"),
])
def test_lv_p7_recapture_bytes(fault, reason):
    expected, observed = _recapture()
    capture = observed["captures"]["scene-session"]["b"]
    if fault == "null_change":
        for data in (expected, observed):
            data["pairs"][0]["ve_changed"] = None
    elif fault == "false_ve_change":
        for data in (expected, observed):
            data["pairs"][0]["ve_changed"] = True
    elif fault == "empty_frame":
        capture["frame_hex"] = ""
    elif fault == "empty_tile":
        capture["tiles"][0] = ""
    elif fault == "changed_frame":
        capture["frame_hex"] = "01020305"
    else:
        capture["tiles"][0] = "ff"
        if fault == "acknowledged_jitter":
            for data in (expected, observed):
                data["pairs"][0]["changed_tiles"] = 1
    with pytest.raises(ValueError, match=reason):
        run("lv_p7_recapture", expected, observed)


@pytest.mark.parametrize("capture_seq,retired,reason", [
    (9, True, "late_readback"),
    (8, True, "stale_capture_or_reply"),
    (9, False, "retained_subprocess"),
    (8, False, "stale_capture_or_reply"),
])
def test_wa_only_fully_verified_late_evidence_can_censor(capture_seq, retired, reason):
    expected, observed = _wa()
    expected["offers"].append({**expected["offers"][0], "occurrence": "late"})
    row = deepcopy(observed["attempts"]["offer"])
    row.update(capture_seq=capture_seq, retired=retired)
    row["action"]["occurrence"] = row["readback"]["occurrence"] = "late"
    row["readback"]["tick_ns"] = 60
    observed["attempts"]["late"] = row
    result = run("scheduled_wa_action", expected, observed)
    assert result["assigned"] == 2 and result["verified"] == 1
    assert result["unverified"] == {"late": reason}
    assert result["assigned_p50"]["value_ns"] == (20 if reason == "late_readback" else None)
    if reason != "late_readback":
        assert result["assigned_p50"]["reason"] == "arbitrary_missingness"


@pytest.mark.parametrize("field,value,reason", [
    ("offer_ns", -1, "invalid_wa_schedule"),
    ("deadline_ns", 50.0, "invalid_wa_schedule"),
    ("deadline_ns", 9, "invalid_wa_schedule"),
    ("source_sha256", "junk", "invalid_wa_provenance"),
    ("capture_seq", True, "invalid_wa_provenance"),
])
def test_wa_refuses_unproved_registration(field, value, reason):
    expected, observed = _wa()
    expected["offers"][0][field] = value
    with pytest.raises(ValueError, match=reason):
        run("scheduled_wa_action", expected, observed)


def test_wa_rejects_shared_blank_action_identities_and_null_state():
    expected, observed = _wa()
    expected["offers"][0].update(actor="", target="", state=None)
    attempt = observed["attempts"]["offer"]
    attempt["action"].update(producer="", target="")
    attempt["readback"].update(target="", state=None)
    with pytest.raises(ValueError, match="invalid_wa_schedule"):
        run("scheduled_wa_action", expected, observed)


@pytest.mark.parametrize("field", ["actor", "reader", "target", "state", "occurrence", "clock"])
@pytest.mark.parametrize("has_attempt", [False, True])
def test_wa_requires_registered_fields_even_without_attempt(field, has_attempt):
    expected, observed = _wa()
    del expected["offers"][0][field]
    if not has_attempt:
        observed["attempts"] = {}
    with pytest.raises(ValueError, match="invalid_wa_schedule"):
        run("scheduled_wa_action", expected, observed)


@pytest.mark.parametrize("field,value", [
    ("occurrence", []), ("clock", " "), ("reader", " "), ("reader", "wa"), ("fence_required", 1),
])
def test_wa_refuses_malformed_assignment_with_no_attempt(field, value):
    expected, observed = _wa()
    expected["offers"][0][field] = value
    observed["attempts"] = {}
    with pytest.raises(ValueError, match="invalid_wa_schedule"):
        run("scheduled_wa_action", expected, observed)


@pytest.mark.parametrize("cell,fixture,field,reason", [
    ("scheduled_wa_action", _wa, "attempts", "wa_offer_roster_mismatch"),
    ("lv_p2_exact_loss", _loss, "boundaries", "loss_boundary_roster_mismatch"),
    ("lv_p4_memo", _memo, "cases", "memo_roster_mismatch"),
    ("rea_ingest_resume", _ingest, "frames", "frame_roster_mismatch"),
    ("rea_ingest_resume", _ingest, "chunks", "missing_resume_chunk"),
    ("rea_review_baseline", _baseline, "rows", "review_row_roster_mismatch"),
    ("lv_p7_recapture", _recapture, "pairs", "recapture_pair_roster_mismatch"),
    ("lv_p7_recapture", _recapture, "captures", "recapture_capture_roster_mismatch"),
])
def test_reducer_rejects_null_observed_collection(cell, fixture, field, reason):
    expected, observed = fixture()
    observed[field] = None
    with pytest.raises(ValueError, match=reason):
        run(cell, expected, observed)


@pytest.mark.parametrize("cell,fixture,path,value,reason", [
    ("rea_ingest_resume", _ingest, ("frames", 0), 7, "frame_roster_mismatch"),
    ("rea_ingest_resume", _ingest, ("frames", 0, "pts"), None, "duplicate_pts_unaccounted"),
    ("rea_ingest_resume", _ingest, ("chunks", 0), [], "missing_resume_chunk"),
    ("lv_p4_memo", _memo, ("cases", "alternating"), 7, "memo_roster_mismatch"),
    ("lv_p7_recapture", _recapture, ("pairs", 0), 7, "recapture_wrong_scene_or_pair"),
    ("lv_p7_recapture", _recapture, ("pairs", 0, "captures"), {}, "recapture_wrong_scene_or_pair"),
    ("lv_p7_recapture", _recapture, ("captures", "scene-session"), None, "recapture_capture_roster_mismatch"),
    ("lv_p7_recapture", _recapture, ("captures", "scene-session"), [], "recapture_capture_roster_mismatch"),
    ("lv_p7_recapture", _recapture, ("captures", "scene-session", "a"), None, "recapture_capture_roster_mismatch"),
    ("lv_p7_recapture", _recapture, ("captures", "scene-session", "a"), 7, "recapture_capture_roster_mismatch"),
    ("lv_p7_recapture", _recapture, ("captures", "scene-session", "a", "tiles"), None, "recapture_tile_bounds"),
])
def test_reducer_rejects_malformed_nested_evidence(cell, fixture, path, value, reason):
    expected, observed = fixture()
    entry = observed
    for part in path[:-1]:
        entry = entry[part]
    if value is None:
        del entry[path[-1]]
    else:
        entry[path[-1]] = value
    with pytest.raises(ValueError, match=reason):
        run(cell, expected, observed)


def _mutant(function, original, replacement):
    source = inspect.getsource(function)
    assert source.count(original) == 1
    namespace = vars(c4).copy()
    exec(compile(source.replace(original, replacement), "<c4-mutant>", "exec"), namespace)
    return namespace[function.__name__]


@pytest.mark.parametrize("cell,old,new,test,args", [
    ("rea_ingest_resume", '("rgb", "png")', '("rgb",)', test_ingest_faults,
     ("png", "frame_digest_mismatch")),
    ("rea_ingest_resume", 'type(observed[field]) is type(expected[field])', "True",
     test_ingest_reference_size_requires_type_parity, (True,)),
    ("rea_ingest_resume", '_hex_digest(got.get("bytes_hex")) == chunk["sha256"]', "True",
     test_ingest_faults, ("chunk_bytes", "missing_resume_chunk")),
    ("rea_review_baseline", 'not marked or (mode == "incumbent_replay" and known_gap and not agrees)', "True",
     test_rea_rejects_forged_or_regressed_gap,
     ("candidate", "stale_output", "fail", "fail", (False, True), "false_incumbent_gap")),
    ("rea_review_baseline", 'and row["operational_failure"] == incumbent["operational_failure"]', "",
     test_rea_candidate_cannot_relabel_unscoped_gap, (None,)),
    ("lv_p4_memo", '{"marks_out", "crop_dir", "@session/mask"}', '{"@session/mask"}',
     test_lv_p4_checks_bypass_witnesses, ("marks_out", "omit_both")),
    ("lv_p4_memo", 'bypass == got.get("bypass")', "True",
     test_lv_p4_checks_bypass_witnesses, ("marks_out", "digest")),
    ("lv_p4_memo", '_digest(want.get("params_sha256"))', '"params_sha256" in want',
     test_lv_p4_shared_malformed_value_cannot_prove_parity, ("params_sha256", "non-digest", "params_invalidation")),
    ("lv_p7_recapture", 'row["ve_changed"] is pair["ve_changed"]', "True",
     test_lv_p7_blink_rejects_forged_or_contradictory_outcomes, ("ve_changed", "recapture_pair_mismatch")),
    ("lv_p7_recapture", 'not (byte_identical and changed_tiles > 0)', "True",
     test_lv_p7_blink_rejects_forged_or_contradictory_outcomes,
     ("frame_tile_contradiction", "recapture_frame_tile_contradiction")),
    ("rea_review_baseline", 'row["classification"] == incumbent["classification"]', "True",
     test_rea_rejects_forged_or_regressed_gap,
     ("candidate", "old_result", "unknown", "pass", (True, False), "negative_not_rejected:old_result")),
    ("rea_review_baseline", 'not known_gap or not _control_agrees(name, incumbent)', "True",
     test_rea_rejects_forged_or_regressed_gap,
     ("candidate", "stale_output", "fail", "pass", (True, False), "false_incumbent_gap")),
    ("rea_slot_replay", 'observed["events"] == expected["events"]', "True", test_rea_slot_negatives,
     ("events", [["leave", 17]], "slot_behaviour_mismatch")),
    ("rea_slot_replay", '_hex_digest(observed.get("pixel_hex")) == expected["pixels_sha256"]',
     "True", test_rea_slot_negatives, ("pixel_hex", "ff", "slot_pixel_mismatch")),
    ("lv_p2_exact_loss", 'check_exact(want[boundary], counts)["status"] == "PASS"', "True",
     test_lv_p2_negatives, ("exact", "loss_accounting_mismatch")),
    ("lv_p2_exact_loss", 'check_conservation(counts["eligible"], counts["emitted"], counts["dropped"])\n'
     '                 ["status"] == "PASS"', "True",
     test_lv_p2_negatives, ("conservation", "loss_not_conserved")),
    *[
        ("lv_p4_memo", '("canonical_reply", "eligible_rows", "file_content", "stage_rows")',
         '("canonical_reply",)', test_lv_p4_negatives, (field, value, "E_P4_PARITY"))
        for field, value in (("eligible_rows", []), ("file_content", {}), ("stage_rows", []))
    ],
    ("lv_p7_recapture", 'and not row["ve_changed"]', 'and True',
     test_lv_p7_recapture_bytes, ("false_ve_change", "recapture_static_change")),
    ("scheduled_wa_action", 'and valid_action_binding(offer)', 'and True',
     test_wa_refuses_malformed_assignment_with_no_attempt, ("fence_required", 1)),
    ("lv_p7_recapture", 'changed_tiles = sum(a != b for a, b in zip(left_tiles, right_tiles))',
     'changed_tiles = row["changed_tiles"]',
     test_lv_p7_recapture_bytes, ("single_pixel_jitter", "recapture_tile_mismatch")),
    ("lv_p7_recapture", 'byte_identical = left_frame == right_frame', 'byte_identical = row["byte_identical"]',
     test_lv_p7_recapture_bytes, ("changed_frame", "recapture_pair_mismatch")),
    ("scheduled_wa_action", '<= {"late_readback"}', '<= {"late_readback", "stale_capture_or_reply"}',
     test_wa_only_fully_verified_late_evidence_can_censor, (8, False, "stale_capture_or_reply")),
])
def test_c4_regressions_kill_weakened_reducers(cell, old, new, test, args, monkeypatch):
    reducer = c4._FIXTURE_REDUCERS[cell]
    monkeypatch.setitem(c4._FIXTURE_REDUCERS, cell, _mutant(reducer, old, new))
    with pytest.raises((pytest.fail.Exception, AssertionError)):
        test(*args)


def test_rea_namespace_mutant_is_killed(monkeypatch):
    mutant = _mutant(
        c4._control_agrees,
        'name != "unscoped_mp4" or row["operational_failure"] == "scoped PID namespace required"',
        "True",
    )
    monkeypatch.setattr(c4, "_control_agrees", mutant)
    with pytest.raises(pytest.fail.Exception):
        test_rea_unscoped_requires_namespace_refusal(None)


def test_rea_clock_validation_mutant_is_killed(monkeypatch):
    mutant = _mutant(c4._source_rate, 'type(wall.get("clock")) is not str or not wall["clock"].strip()',
                     'not wall.get("clock")')
    monkeypatch.setattr(c4, "_source_rate", mutant)
    with pytest.raises(AssertionError):
        test_rea_goodput_requires_string_clock("   ")


@pytest.mark.parametrize("old,new,test,args", [
    ('type(path) is str and path.strip()', 'True',
     test_lv_p6_observed_path_validation_preserves_location_exclusion, ("   ",)),
    ('(expected["ocr_binary_path"], observed["ocr_binary_path"])', '(observed["ocr_binary_path"],)',
     test_lv_p6_pinned_expected_path_must_match_presence, ("full", "absent")),
])
def test_lv_p6_path_validation_mutants_are_killed(tmp_path, old, new, test, args, monkeypatch):
    monkeypatch.setattr(c4, "replay_p6_archived", _mutant(c4.replay_p6_archived, old, new))
    with pytest.raises(AssertionError):
        test(tmp_path, *args)


@pytest.mark.parametrize("fault,old,new", [
    ("tessdata", '            ("tessdata_eng_sha256", ("tessdata", "eng.traineddata")),\n', ""),
    ("changed_binary_and_observation", 'check_identity(expected, independent)["status"] == "PASS"', "True"),
])
def test_lv_p6_regressions_kill_weakened_rehash(tmp_path, fault, old, new, monkeypatch):
    mutant = _mutant(c4.replay_p6_archived, old, new)
    monkeypatch.setattr(c4, "replay_p6_archived", mutant)
    with pytest.raises(AssertionError):
        test_lv_p6_rejects_presence_and_byte_faults(tmp_path, fault, "full")
