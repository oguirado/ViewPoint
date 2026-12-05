"""C4 offline production replays and read-only sink custody."""

from collections import Counter
from collections.abc import Mapping
from contextlib import ExitStack, contextmanager
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from types import MappingProxyType

from engine.agent.episodes import valid_action_binding, verify_action_readback
from engine.lifecycle.c4_factory_cells import FACTORY_CELLS
from engine.trials.proportions import check_conservation, check_exact, check_identity
from engine.trials.stat_certificate import assigned_rank
from tools import sink_check


CELLS = MappingProxyType({
    **dict.fromkeys(FACTORY_CELLS, "fixture"),
    "rea_ingest_resume": "fixture",
    "rea_review_baseline": "fixture",
    "rea_slot_replay": "fixture",
    "lv_p2_exact_loss": "ACCOUNTING_ONLY",
    "lv_p4_memo": "fixture",
    "lv_p6_identity": "ACCOUNTING_ONLY",
    "lv_p7_recapture": "advisory",
    "scheduled_wa_action": "fixture",
})

REA_BASELINE_PIN = "5fac6bce1a53941ec9da74cf2f567867ae88effc"
REA_BASELINE_NEGATIVES = MappingProxyType({
    "stale_output": "fail",
    "missing_receipt": "fail",
    "valid_hash_wrong_crop": "fail",
    "stale_schema": "fail",
    "old_result": "fail",
    "unscoped_mp4": "refused",
})
_REA_FIELDS = frozenset({
    "offer_id", "field", "fixture_sha256", "inputs_sha256", "rc", "classification",
    "literals_sha256", "evidence_sha256", "origin", "receipt_present", "operational_failure",
})
_P6_CASES = ("full", "missing", "changed", "binary_only", "tessdata_only")
_P6_FIELDS = frozenset({
    "native_lib_sha256", "ocr_binary_path", "ocr_binary_sha256", "params_sha256",
    "producer_id", "python_version", "schema", "tessdata_eng_sha256", "ve_commit",
    "ve_worktree_state",
})
_DIGEST = re.compile(r"[a-f0-9]{64}")
_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _uint(value):
    return type(value) is int and value >= 0


def _digest(value):
    return type(value) is str and _DIGEST.fullmatch(value) is not None


def _hex_digest(value):
    _require(type(value) is str, "missing_artifact_bytes")
    return sha256(bytes.fromhex(value)).hexdigest()


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "duplicate_json_key")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("invalid_json_constant")


def _json(raw):
    return json.loads(raw, object_pairs_hook=_unique_json, parse_constant=_invalid_constant)


@contextmanager
def _evidence_directory(root, *parts, optional=False):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        try:
            fd = os.open(root, flags)
            stack.callback(os.close, fd)
            for index, part in enumerate(parts):
                try:
                    fd = os.open(part, flags, dir_fd=fd)
                except FileNotFoundError:
                    if not optional or index != len(parts) - 1:
                        raise
                    fd = None
                    break
                stack.callback(os.close, fd)
        except OSError as exc:
            raise ValueError("unavailable_evidence_directory") from exc
        yield fd


def _read_regular(root, *parts, optional=False):
    with _evidence_directory(root, *parts[:-1], optional=optional) as directory:
        if directory is None:
            return None
        try:
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=directory)
        except FileNotFoundError as exc:
            if optional:
                return None
            raise ValueError("missing_evidence_file") from exc
        except OSError as exc:
            raise ValueError("unavailable_evidence_file") from exc
        with os.fdopen(fd, "rb") as handle:
            _require(stat.S_ISREG(os.fstat(handle.fileno()).st_mode), "nonregular_evidence_file")
            return handle.read()


def _pinned(raw, expected_sha256):
    _require(_digest(expected_sha256) and sha256(raw).hexdigest() == expected_sha256,
             "evidence_digest_mismatch")
    value = _json(raw)
    _require(type(value) is dict, "evidence_object_required")
    return value


def _sink_finding(code, _detail):
    raise ValueError(code)


def _sink_inventory(root, builds, name):
    with _evidence_directory(root) as directory:
        for entry in os.listdir(directory):
            mode = os.stat(entry, dir_fd=directory, follow_symlinks=False).st_mode
            _require(not stat.S_ISLNK(mode) and not entry.endswith(".jsonl")
                     and (not stat.S_ISDIR(mode) or entry in builds), "sink_stream_roster_mismatch")
    for component in builds:
        with _evidence_directory(root, component) as directory:
            _require(set(os.listdir(directory)) == {name}, "sink_stream_roster_mismatch")


def read_closed_sink(run_dir, run_id, *, manifest_sha256, builds):
    """Read an externally pinned CLOSED vp.meas.row.v0 run using its roster.

    Builds come from the registered producer inventory. The returned native
    rows retain component and sequence coordinates and terminal dispositions.
    """
    _require(type(run_id) is str and _LABEL.fullmatch(run_id)
             and isinstance(builds, Mapping) and builds and all(
                 type(name) is str and _LABEL.fullmatch(name)
                 and type(build) is str and sink_check.BUILD_HASH.fullmatch(build)
                 for name, build in builds.items()), "invalid_sink_registration")
    root = Path(run_dir).absolute()
    manifest = _pinned(_read_regular(root, f"{run_id}.manifest.json"), manifest_sha256)
    sink_check.check_content(manifest, _sink_finding, manifest=True)
    _require(manifest.keys() == {"status", "files", "env"}, "MANIFEST_FIELDS")
    _require(manifest["status"] == "CLOSED", "sink_run_not_closed")
    env = manifest["env"]
    _require(type(env) is dict and all(key.startswith("VP_MEAS_") and type(value) is str
                                     for key, value in env.items())
             and env.get("VP_MEAS_RUN", run_id) == run_id, "MANIFEST_ENV")
    name = f"{run_id}.jsonl"
    files = manifest["files"]
    _require(type(files) is dict and files.keys() == {f"{component}/{name}" for component in builds},
             "sink_stream_roster_mismatch")
    _sink_inventory(root, builds, name)

    streams = {}
    for component, build in builds.items():
        spec = files[f"{component}/{name}"]
        _require(type(spec) is dict and spec.keys() == {"sha256", "rows"}, "MANIFEST_FIELDS")
        raw = _read_regular(root, component, name)
        digest = spec["sha256"]
        _require(type(digest) is str and sha256(raw).hexdigest() == digest.lower(),
                 "sink_stream_digest_mismatch")
        rows = []
        previous = -1
        counters = {}
        _require(_uint(spec["rows"]) and spec["rows"] >= 2, "sink_row_count_mismatch")
        for seq, payload in enumerate(raw.splitlines(keepends=True)):
            row = sink_check.parse_json(payload, _sink_finding, jsonl=True)
            _require(type(row) is dict, "ROW_TYPE")
            sink_check.check_content(row, _sink_finding)
            kind = row.get("kind")
            _require(type(kind) is str and kind in sink_check.KIND_FIELDS, "KIND_UNKNOWN")
            sink_check.check_fields(row, kind, component, run_id, _sink_finding)
            _require((kind == "run_open") == (seq == 0)
                     and (kind == "run_close") == (seq == spec["rows"] - 1),
                     "sink_terminal_mismatch")
            _require(row["seq"] == seq and row["build"] == build and row["t_mono_ns"] >= previous,
                     "sink_row_binding")
            for field, variable in (("pair_id", "VP_MEAS_PAIR"), ("arm", "VP_MEAS_ARM"),
                                    ("order", "VP_MEAS_ORDER"), ("block", "VP_MEAS_BLOCK")):
                _require(row.get(field) == env.get(variable), "sink_row_binding")
            if kind == "run_close":
                _require(row["rows"] == spec["rows"], "sink_terminal_mismatch")
            if kind == "counter":
                key = row["pid"], row["name"]
                value = row["value"]
                _require(key not in counters or value >= counters[key], "COUNTER_DECREASE")
                counters[key] = value
            previous = row["t_mono_ns"]
            rows.append(row)
        _require(len(rows) == spec["rows"], "sink_row_count_mismatch")
        streams[component] = tuple(rows)
    return streams


def _source_rate(expected, observed, time_base):
    wall = expected.get("work_window")
    finish = expected.get("end_pts")
    if (type(wall) is not dict or observed.get("work_window") != wall
            or type(wall.get("clock")) is not str or not wall["clock"].strip()
            or not _uint(wall.get("start_ns")) or not _uint(wall.get("end_ns"))
            or wall["end_ns"] <= wall["start_ns"] or type(finish) is not int
            or type(observed.get("end_pts")) is not int or observed["end_pts"] != finish):
        return None

    # Each verified frame needs its own coverage end. Gaps contribute no ticks.
    intervals = []
    for want, got in zip(expected["frames"], observed["frames"]):
        start, end = want["pts"], want.get("end_pts")
        if (type(end) is not int or not start < end <= finish
                or type(got.get("end_pts")) is not int or got["end_pts"] != end):
            return None
        intervals.append((start, end))
    ticks = 0
    covered_until = min(intervals)[0]
    for start, end in sorted(intervals):
        ticks += max(0, end - max(start, covered_until))
        covered_until = max(end, covered_until)
    num, den = time_base
    return Fraction(ticks * num * 10**9, den * (wall["end_ns"] - wall["start_ns"]))


def _rea_ingest(expected, observed):
    for field in ("source_sha256", "source_bytes", "stream", "time_base", "mode", "prior_sha256"):
        _require(field in expected and field in observed
                 and type(observed[field]) is type(expected[field]) and observed[field] == expected[field],
                 f"wrong_{field}")
    _require(_digest(expected["source_sha256"]) and _uint(expected["source_bytes"])
             and expected["mode"] in ("fresh", "resume"), "invalid_ingest_assignment")
    time_base = expected["time_base"]
    _require(type(time_base) is list and len(time_base) == 2
             and all(_uint(unit) and unit > 0 for unit in time_base)
             and type(observed["time_base"]) is list
             and all(_uint(unit) for unit in observed["time_base"]), "invalid_time_base")
    source, frames = expected.get("frames"), observed.get("frames")
    _require(type(source) is list and source and type(frames) is list
             and len(source) == len(frames), "frame_roster_mismatch")
    seen_pts = set()
    for index, (want, got) in enumerate(zip(source, frames)):
        _require(isinstance(want, Mapping) and isinstance(got, Mapping), "frame_roster_mismatch")
        _require(type(want.get("pts")) is int and type(got.get("pts")) is int
                 and _uint(want.get("index")) and _uint(got.get("index"))
                 and want["index"] == got["index"] == index and want["pts"] == got["pts"]
                 and got.get("repeated_pts") is (want["pts"] in seen_pts),
                 "duplicate_pts_unaccounted")
        for kind in ("rgb", "png"):
            digest = want.get(f"{kind}_sha256")
            _require(_digest(digest) and _hex_digest(got.get(f"{kind}_hex")) == digest,
                     "frame_digest_mismatch")
        seen_pts.add(want["pts"])
    chunks = expected.get("chunks")
    _require(type(chunks) is list, "invalid_chunk_roster")
    if expected["mode"] == "resume":
        _require(chunks and _digest(expected["prior_sha256"]), "missing_resume_assignment")
    got_chunks = observed.get("chunks")
    _require(type(got_chunks) is list and len(chunks) == len(got_chunks), "missing_resume_chunk")
    end = 0
    for chunk, got in zip(chunks, got_chunks):
        _require(isinstance(chunk, Mapping) and _uint(chunk.get("start")) and _uint(chunk.get("end"))
                 and chunk["start"] == end and end < chunk["end"] <= len(source)
                 and _digest(chunk.get("sha256")), "invalid_chunk_roster")
        _require(isinstance(got, Mapping) and _uint(got.get("start")) and _uint(got.get("end"))
                 and chunk["start"] == got["start"] and chunk["end"] == got["end"]
                 and _hex_digest(got.get("bytes_hex")) == chunk["sha256"], "missing_resume_chunk")
        end = chunk["end"]
    _require(not chunks or end == len(source), "incomplete_chunk_roster")
    return {"assigned_frames": len(source), "verified_frames": len(frames),
            "source_seconds_per_wall_second": _source_rate(expected, observed, time_base)}


def _review_rows(rows):
    by_key = {}
    for row in rows:
        _require(type(row) is dict and _REA_FIELDS <= row.keys() <= _REA_FIELDS | {"incumbent_gap"},
                 "bad_review_fields")
        key = (row["offer_id"], row["field"])
        _require(all(type(part) is str and part for part in key) and key not in by_key
                 and row["classification"] in ("pass", "fail", "unknown", "refused", "incomplete")
                 and type(row["receipt_present"]) is bool and type(row["rc"]) is int
                 and all(_digest(row[name]) for name in (
                     "fixture_sha256", "inputs_sha256", "literals_sha256", "evidence_sha256")),
                 "bad_review_row")
        _require(row["operational_failure"] is None or
                 (type(row["operational_failure"]) is str and row["operational_failure"]),
                 "bad_review_failure")
        _require(row["origin"] in ("fixture", "replay")
                 and type(row.get("incumbent_gap", False)) is bool, "bad_review_origin")
        by_key[key] = row
    return by_key


def _control_agrees(name, row):
    return row["classification"] == REA_BASELINE_NEGATIVES[name] and (
        name != "unscoped_mp4" or row["operational_failure"] == "scoped PID namespace required")


def _rea_baseline(expected, observed):
    _require(expected.get("pin") == observed.get("pin") == REA_BASELINE_PIN, "wrong_baseline_pin")
    assigned, rows = expected.get("rows"), observed.get("rows")
    _require(type(assigned) is list and type(rows) is list, "review_row_roster_mismatch")
    want, got = _review_rows(assigned), _review_rows(rows)
    mode = expected.get("comparison", "incumbent_replay")
    _require(mode in ("incumbent_replay", "candidate"), "invalid_review_comparison")
    _require(want and want.keys() == got.keys(), "review_row_roster_mismatch")

    controls = {name: [] for name in REA_BASELINE_NEGATIVES}
    transitions = Counter()
    for key, row in got.items():
        incumbent = want[key]
        _require(all(row[field] == incumbent[field] for field in ("fixture_sha256", "inputs_sha256")),
                 "review_obligation_mismatch")
        name, _ = key
        before, after = incumbent["classification"], row["classification"]
        transitions[before, after] += 1
        known_gap = incumbent.get("incumbent_gap", False)
        marked = row.get("incumbent_gap", False)
        if name in controls:
            _require(not known_gap or not _control_agrees(name, incumbent), "false_incumbent_gap")
            controls[name].append((incumbent, row))
        else:
            _require(not known_gap and not marked, "false_incumbent_gap")
            if mode == "candidate":
                _require(before != "pass" or after == "pass", "incumbent_pass_regression")

    gaps, rejected = [], []
    for name, cases in controls.items():
        _require(cases, "missing_rea_negative")
        has_gap = False
        for incumbent, row in cases:
            agrees = _control_agrees(name, row)
            marked = row.get("incumbent_gap", False)
            known_gap = incumbent.get("incumbent_gap", False)
            _require(not marked or (mode == "incumbent_replay" and known_gap and not agrees),
                     "false_incumbent_gap")
            retained = (row["classification"] == incumbent["classification"]
                        if mode == "candidate" else marked)
            if name == "unscoped_mp4":
                retained = retained and row["operational_failure"] == incumbent["operational_failure"]
            _require(agrees or (known_gap and retained), f"negative_not_rejected:{name}")
            has_gap |= not agrees
        (gaps if has_gap else rejected).append(name)

    classified = Counter(row["classification"] for row in got.values())
    counts = check_exact(Counter(row["classification"] for row in want.values()), classified)
    if mode == "incumbent_replay":
        _require(counts["status"] == "PASS", "review_classification_mismatch")
        _require(want == got, "review_row_mismatch")
    return {"assigned_rows": len(want), "verified_rows": len(got), "counts": counts,
            "rejected_controls": tuple(rejected), "incumbent_gaps": tuple(gaps),
            "classification_transitions": tuple(
                {"incumbent": before, "observed": after, "rows": count}
                for (before, after), count in sorted(transitions.items())
            )}


def _rea_slot(expected, observed):
    identifiers = ("occurrence", "provider", "transport", "operation", "checkout", "checkpoint", "request")
    for field in (*identifiers, "input_generation", "schema_sha256", "manifest_sha256", "chunks"):
        value = expected.get(field)
        reason = ("wrong_checkpoint_occurrence" if field in ("occurrence", "checkpoint")
                  else f"wrong_slot_{field}")
        _require(value is not None and type(observed.get(field)) is type(value)
                 and observed[field] == value, reason)
        if field in identifiers:
            _require(type(value) is str and value.strip(), reason)
        elif field == "input_generation":
            _require(_uint(value), reason)
        elif field == "chunks":
            _require(type(value) is list and value and all(map(_digest, value)), reason)
        else:
            _require(_digest(value), reason)
    receipt = observed.get("terminal_receipt")
    _require(observed.get("terminal") == "completed" and type(receipt) is str and receipt.strip(),
             "slot_terminal_unverified")
    _require("events" in expected and "events" in observed
             and observed["events"] == expected["events"], "slot_behaviour_mismatch")
    _require(expected.get("crop") and observed.get("crop") == expected["crop"]
             and _digest(expected.get("pixels_sha256"))
             and _hex_digest(observed.get("pixel_hex")) == expected["pixels_sha256"],
             "slot_pixel_mismatch")
    return {"verified": 1}


def _p2(expected, observed):
    want, got = expected.get("boundaries"), observed.get("boundaries")
    _require(isinstance(want, Mapping) and want and isinstance(got, Mapping)
             and want.keys() == got.keys(), "loss_boundary_roster_mismatch")
    for boundary, counts in got.items():
        _require((want[boundary] is None) == (counts is None), "missing_loss_denominator")
        if counts is None:
            continue
        fields = {"eligible", "emitted", "dropped"}
        _require(type(want[boundary]) is dict and type(counts) is dict
                 and want[boundary].keys() == counts.keys() == fields, "loss_accounting_mismatch")
        _require(check_exact(want[boundary], counts)["status"] == "PASS",
                 "loss_accounting_mismatch")
        _require(check_conservation(counts["eligible"], counts["emitted"], counts["dropped"])
                 ["status"] == "PASS", "loss_not_conserved")
    _require("foreign_files" in expected and "foreign_files" in observed
             and observed["foreign_files"] == expected["foreign_files"], "foreign_file_touch")
    _require(all(type(items) is list and all(type(item) is str and item for item in items)
                 for items in (expected.get("stale_inodes"), observed.get("remaining_inodes"))),
             "missing_inode_census")
    _require(set(expected["stale_inodes"]).isdisjoint(observed["remaining_inodes"]),
             "stale_inode_relocated")
    return {"boundaries": got, "off_parity": None, "claim": "ACCOUNTING_ONLY"}


def _p4(expected, observed):
    cases, results = expected.get("cases"), observed.get("cases")
    _require(isinstance(cases, Mapping) and cases and isinstance(results, Mapping)
             and cases.keys() == results.keys(), "memo_roster_mismatch")
    repeat_hits, current_eq_previous = {}, {}
    for name, want in cases.items():
        got = results[name]
        _require(isinstance(want, Mapping) and isinstance(got, Mapping), "memo_roster_mismatch")
        for field in ("canonical_reply", "eligible_rows", "file_content", "stage_rows"):
            _require(field in want and field in got and got[field] == want[field], "E_P4_PARITY")
        _require(_digest(want.get("params_sha256")) and got.get("params_sha256") == want["params_sha256"],
                 "params_invalidation")
        bypass = want.get("bypass")
        _require(isinstance(bypass, Mapping) and {"marks_out", "crop_dir", "@session/mask"} <= bypass.keys()
                 and bypass == got.get("bypass"), "E_P4_BYPASS")
        frames = want.get("frames")
        _require(type(frames) is list and frames and all(type(frame) is str and frame for frame in frames)
                 and got.get("frames") == frames, "memo_frames_mismatch")
        pair_keys = list(zip(frames, frames[1:]))
        repeat_hits[name] = len(pair_keys) - len(set(pair_keys))
        current_eq_previous[name] = sum(current == previous for previous, current in pair_keys)
    return {"verified_cases": len(cases), "expected_repeat_hits": repeat_hits,
            "current_eq_previous": current_eq_previous,
            "memo_counters": observed.get("memo_counters"),
            "memo_counters_verified": False, "physical_floor": None}


def replay_p6_archived(installations, *, fixture_sha256):
    """Compare archived rosters and independently hash their installed operands."""
    root = Path(installations).absolute()
    fixtures = _pinned(_read_regular(root, "fixtures.json"), fixture_sha256)
    _require(fixtures.keys() == set(_P6_CASES), "identity_fixture_roster_mismatch")
    results = {}
    for case in _P6_CASES:
        expected_raw = _read_regular(root, case, "expected.json")
        observed_raw = _read_regular(root, case, "observed.json")
        expected, observed = _json(expected_raw), _json(observed_raw)
        _require(type(expected) is dict and type(observed) is dict
                 and expected == fixtures[case]["expected_roster"] and
                 expected.keys() == _P6_FIELDS == observed.keys() and
                 observed["schema"] == "vqa.measurer-identity/v1", "identity_roster_mismatch")
        independent = dict(expected)
        for field, names in (
            ("ocr_binary_sha256", ("tesseract",)),
            ("tessdata_eng_sha256", ("tessdata", "eng.traineddata")),
        ):
            raw = _read_regular(root, case, *names, optional=True)
            independent[field] = "absent" if raw is None else sha256(raw).hexdigest()
        comparison = check_identity(independent, observed, ignore=("ocr_binary_path",))
        results[case] = {
            "comparison": comparison,
            "exact_bytes": expected_raw == observed_raw,
            "verified": (
                comparison["status"] == "PASS"
                and check_identity(expected, independent)["status"] == "PASS"
                and all(type(path) is str and path.strip()
                        and (independent["ocr_binary_sha256"] == "absent") == (path == "absent")
                        for path in (expected["ocr_binary_path"], observed["ocr_binary_path"]))
            ),
            "ocr_binary_path": observed["ocr_binary_path"],
        }
    return {"cases": results, "assigned": len(_P6_CASES),
            "verified": sum(case["verified"] for case in results.values()),
            "claim": "ACCOUNTING_ONLY"}


def _capture_bytes(value):
    _require(type(value) is str and value, "missing_capture_bytes")
    data = bytes.fromhex(value)
    _require(data, "missing_capture_bytes")
    return data


def _p7(expected, observed):
    want = expected.get("pairs")
    got = observed.get("pairs")
    capture_roster = observed.get("captures")
    seen = set()
    totals = Counter(false_change_tiles=0)
    _require(type(want) is list and want and type(got) is list
             and len(want) == len(got), "recapture_pair_roster_mismatch")
    _require(isinstance(capture_roster, Mapping), "recapture_capture_roster_mismatch")
    for pair, row in zip(want, got):
        for entry in (pair, row):
            _require(isinstance(entry, Mapping) and type(entry.get("session")) is str
                     and type(entry.get("scene")) is str and type(entry.get("captures")) is list
                     and len(entry["captures"]) == 2
                     and all(type(capture) is str for capture in entry["captures"]),
                     "recapture_wrong_scene_or_pair")
        identity = (row["session"], row["scene"], tuple(row["captures"]))
        _require(identity[2][0] != identity[2][1]
                 and identity == (pair["session"], pair["scene"], tuple(pair["captures"])),
                 "recapture_wrong_scene_or_pair")
        key = identity[:2] + (frozenset(identity[2]),)
        _require(key not in seen, "recapture_duplicate_pair")
        seen.add(key)
        captures = capture_roster.get(row["session"])
        _require(isinstance(captures, Mapping), "recapture_capture_roster_mismatch")
        left, right = (captures.get(capture) for capture in identity[2])
        _require(all(isinstance(item, Mapping) for item in (left, right)), "recapture_capture_roster_mismatch")
        _require(left.get("scene") == right.get("scene") == row["scene"], "recapture_wrong_scene_or_pair")
        _require(all(type(item.get("tiles")) is list for item in (left, right)), "recapture_tile_bounds")
        left_frame, right_frame = (_capture_bytes(item.get("frame_hex")) for item in (left, right))
        left_tiles, right_tiles = (
            tuple(_capture_bytes(tile) for tile in item["tiles"]) for item in (left, right)
        )
        _require(left_tiles and len(left_tiles) == len(right_tiles), "recapture_tile_bounds")
        byte_identical = left_frame == right_frame
        changed_tiles = sum(a != b for a, b in zip(left_tiles, right_tiles))
        _require(byte_identical is row.get("byte_identical")
                 and type(row.get("ve_changed")) is bool
                 and type(pair.get("ve_changed")) is bool, "recapture_pair_mismatch")
        _require(_uint(row.get("tiles")) and _uint(pair.get("tiles"))
                 and row["tiles"] == pair["tiles"] == len(left_tiles)
                 and _uint(row.get("changed_tiles")) and row["changed_tiles"] == changed_tiles,
                 "recapture_tile_mismatch")
        if row["scene"] != "cursor_blink":
            _require(changed_tiles == 0 and byte_identical and not row["ve_changed"],
                     "recapture_static_change")
        _require(not (byte_identical and changed_tiles > 0), "recapture_frame_tile_contradiction")
        _require(byte_identical is pair.get("byte_identical")
                 and row["ve_changed"] is pair["ve_changed"], "recapture_pair_mismatch")
        _require(_uint(pair.get("changed_tiles")) and pair["changed_tiles"] == changed_tiles,
                 "recapture_tile_mismatch")
        totals["pairs"] += 1
        totals["byte_identical_pairs"] += byte_identical
        totals["ve_changed_pairs"] += row["ve_changed"]
        totals["tiles"] += row["tiles"]
        totals["tile_identical_tiles"] += row["tiles"] - row["changed_tiles"]
        field = "changed_tiles" if row["scene"] == "cursor_blink" else "false_change_tiles"
        totals[field] += row["changed_tiles"]
    return {"totals": dict(totals), "threshold_binding": False}


def _scheduled_wa(expected, observed):
    offers, rows = expected.get("offers"), observed.get("attempts")
    _require(type(offers) is list and offers and isinstance(rows, Mapping), "wa_offer_roster_mismatch")
    digests = ("source_sha256", "params_sha256", "reply_sha256")
    identities = set()
    for offer in offers:
        _require(isinstance(offer, Mapping) and valid_action_binding(offer)
                 and _uint(offer.get("offer_ns")) and _uint(offer.get("deadline_ns"))
                 and offer["deadline_ns"] >= offer["offer_ns"], "invalid_wa_schedule")
        occurrence = offer["occurrence"]
        _require(occurrence not in identities, "wa_offer_roster_mismatch")
        identities.add(occurrence)
        _require(_uint(offer.get("capture_seq")) and all(_digest(offer.get(field)) for field in digests),
                 "invalid_wa_provenance")
    _require(rows.keys() <= identities, "wa_offer_roster_mismatch")
    reasons, effects = {}, []
    for offer in offers:
        occurrence = offer["occurrence"]
        row = rows.get(occurrence)
        if not isinstance(row, Mapping):
            reason = "missing_attempt"
        elif (not _uint(row.get("capture_seq"))
              or any(row.get(field) != offer[field] for field in (*digests, "capture_seq"))):
            reason = "stale_capture_or_reply"
        elif row.get("retired") is not True:
            reason = "retained_subprocess"
        else:
            reason = verify_action_readback(offer, row.get("action"), row.get("readback"))
        if reason is None:
            effects.append((occurrence, row["readback"]["tick_ns"] - offer["offer_ns"]))
        else:
            reasons[occurrence] = reason
    horizons = {(offer["clock"], offer["deadline_ns"] - offer["offer_ns"]) for offer in offers}
    common = len(horizons) == 1 and set(reasons.values()) <= {"late_readback"}
    ranks = {
        name: assigned_rank(effects, len(offers), probability, common_censoring=common)
        for name, probability in (("assigned_p50", Fraction(1, 2)),
                                  ("assigned_p95", Fraction(19, 20)))
    }
    if len(horizons) != 1:
        ranks = {name: {**value, "value_ns": None, "occurrence_id": None,
                        "reason": "unmatched_clock_or_horizon"} for name, value in ranks.items()}
    dropped = observed.get("_DIFF_STAGE_DROPPED")
    _require(dropped is None or _uint(dropped), "invalid_stage_drop_count")
    return {
        "assigned": len(offers), "verified": len(effects), "unverified": reasons,
        **ranks,
        "diff_result_ready": "progress", "_DIFF_STAGE_DROPPED": dropped,
    }


_FIXTURE_REDUCERS = {
    "rea_ingest_resume": _rea_ingest,
    "rea_review_baseline": _rea_baseline,
    "rea_slot_replay": _rea_slot,
    "lv_p2_exact_loss": _p2,
    "lv_p4_memo": _p4,
    "lv_p7_recapture": _p7,
    "scheduled_wa_action": _scheduled_wa,
}


def replay_fixture(cell, encoded, *, expected_sha256):
    """Replay a pinned offline projection of offered and independently read data."""
    _require(cell in _FIXTURE_REDUCERS, "unregistered_fixture_cell")
    fixture = _pinned(encoded, expected_sha256)
    _require(fixture.get("cell") == cell and fixture.get("origin") == "fixture",
             "fixture_binding_mismatch")
    reader, producer = fixture.get("reader"), fixture.get("producer")
    _require(type(reader) is str and reader.strip() and type(producer) is str and producer.strip()
             and reader != producer, "nonindependent_fixture")
    expected, observed = fixture.get("expected"), fixture.get("observed")
    _require(isinstance(expected, Mapping) and isinstance(observed, Mapping), "fixture_operands_required")
    result = _FIXTURE_REDUCERS[cell](expected, observed)
    return {**result, "cell": cell, "origin": "fixture", "evidence_sha256": expected_sha256}
