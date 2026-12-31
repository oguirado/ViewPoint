# SPDX-License-Identifier: AGPL-3.0-only
"""Verify the hero handoff or query the live owner gate."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
PERF = ROOT.parent / "performance"
OWNER = PERF / "replay-qualified.sh"
CHECK = ROOT / "check.sh"
PANEL = ROOT / "panel" / "RUN_AT_DEPTH0.sh"
OUTPUTS = ("take.blend", "take.mp4", "miss.blend", "matched-miss.mp4", "contact-sheet.png")
BINDING = PERF / "layout-replay/evidence/closure_wave_b_probe.json"
ASSEMBLY = ROOT.parent / "joint-prototype/GemDroid-template.blend"
TEMPLATE_TAKE = ROOT / "evidence/template-take.json"
BINDING_RETRY = "After Wave B passes and the orchestrator seals the qualification and retarget binding."
PANEL_RETRY = "After the fresh hero and matched miss are verified and their blind packs are staged."


class Rejection(Exception):
    pass


def emit(value):
    print(json.dumps(value, sort_keys=True))


def refusal(reason, retry_when, command, rc):
    emit({"reason": reason, "retry_when": retry_when, "next_command": list(map(str, command))})
    return rc


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_pin(row):
    path = Path(row["path"])
    if path.resolve(strict=True) != path or not path.is_file():
        raise Rejection(f"noncanonical_input:{path}")
    if path.stat().st_size != row["bytes"] or digest(path) != row["sha256"]:
        raise Rejection(f"input_digest_mismatch:{path}")


def owner_preflight(args):
    result = subprocess.run(
        [str(OWNER), "preflight", *map(str, args)],
        cwd=PERF,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    response = json.loads(result.stdout)
    if not isinstance(response, dict) or result.returncode not in (0, 1, 2):
        raise RuntimeError("invalid_owner_preflight_response")
    if result.returncode and not {"reason", "retry_when", "next_command"} <= response.keys():
        raise RuntimeError("owner_refusal_unverified")
    return result.returncode, response


def verify_reference(by_path):
    evidence = read(ROOT / "evidence/reference-frames.json")
    sheet = ROOT / "reference/clay-contact-sheet.png"
    frames = [sample["index"] for sample in evidence["samples"]]
    for role in ("hit", "miss"):
        movie = evidence[role]
        if (
            movie["sha256"] != by_path[movie["path"]]["sha256"]
            or movie["frame_count"] != 288
            or not movie["decode_to_eof"]
        ):
            raise RuntimeError(f"reference_decode_unverified:{role}")
    if (
        evidence["scope"] != "WAVE_C_CLAY_REFERENCE"
        or len(frames) != 12
        or frames != sorted(set(frames))
        or (frames[0], frames[-1]) != (0, 287)
        or digest(sheet) != evidence["sheet_sha256"]
    ):
        raise RuntimeError("reference_sheet_unverified")


def read_lane_pin(row):
    path = Path(row["path"])
    if not path.is_relative_to(ROOT):
        raise RuntimeError("receipt_outside_hero_lane")
    verify_pin(row)
    return read(path)


def verify_wait(qualification, invocation):
    admission = qualification["admission_log"]
    path = Path(admission["path"])
    if not path.is_relative_to(ROOT):
        raise RuntimeError("admission_log_outside_hero_lane")
    verify_pin(admission)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    samples = [row for row in rows if not row["event"].startswith("launch_refused:")
               and row["event"] != "admission_deadline"]
    required = 20 * 2**30
    if (not samples or len(samples) != qualification["sample_count"]
            or qualification["required_headroom_bytes"] != required
            or max(row["projected_headroom_bytes"] for row in samples)
            != qualification["peak_projected_headroom_bytes"]):
        raise RuntimeError("wait_sample_summary_unverified")
    intervals = [b["elapsed_seconds"] - a["elapsed_seconds"] for a, b in zip(samples, samples[1:])]
    if any(interval < 119 for interval in intervals[:-1]) or any(interval < 0 for interval in intervals):
        raise RuntimeError("wait_poll_interval_unverified")
    if qualification["wait_seconds"] != samples[-1]["elapsed_seconds"]:
        raise RuntimeError("wait_elapsed_unverified")
    for row in samples:
        if (row["available_bytes"] - row["outstanding_bytes"] - row["new_scope_bytes"]
                != row["projected_headroom_bytes"] or row["new_scope_bytes"] != 8 * 2**30):
            raise RuntimeError("wait_headroom_arithmetic_unverified")
        if row["event"] == "admitted" and (row["projected_headroom_bytes"] < required
                or row["pipeline"]["projected_headroom_bytes"] < required):
            raise RuntimeError("wait_admission_false_positive")
    last_sample = invocation["admission_sample_before_launch"]
    if any(samples[-1][key] != value for key, value in last_sample.items()):
        raise RuntimeError("wait_launch_sample_unbound")
    if invocation["rc"] in (0, 1) and samples[-1]["event"] != "admitted":
        raise RuntimeError("wait_comparison_without_admission")
    if qualification["status"] == "ADMISSION_HELD" and (rows[-1]["event"] != "admission_deadline"
            or qualification["wait_seconds"] < 3 * 60 * 60 - 1):
        raise RuntimeError("wait_ended_before_deadline")


def verify_work(assembly, status):
    qualification = status["qualification"]
    invocation = read_lane_pin(qualification["command"])
    if invocation["candidate_sha256"] != assembly["sha256"]:
        raise Rejection("oracle_candidate_digest_mismatch")
    for row in invocation["inputs"]:
        verify_pin(row)
    if status.get("round", 0) >= 3:
        verify_wait(qualification, invocation)
        owner = read_lane_pin(status["owner_preflight"])
        if owner["reason"] != "joint_prototype_hold":
            raise RuntimeError("live_owner_refusal_unverified")
    rc = invocation["rc"]
    if rc in (0, 1):
        comparison = read_lane_pin(qualification["comparison"])
        expected = "PASS" if rc == 0 else "REJECT"
        if (qualification["status"] != expected or comparison["candidate"]["verdict"] != expected
                or comparison["candidate"]["file_sha256"] != assembly["sha256"]
                or comparison["matched"] is not True or comparison["matched_motion"] is not True):
            raise RuntimeError("live_oracle_verdict_unverified")
        for role, row in qualification["measurements"].items():
            report = read_lane_pin(row)
            if (row["sha256"] != comparison["measurement_sha256"][role]
                    or report["asset"]["file_sha256"] != comparison[role]["file_sha256"]):
                raise RuntimeError("live_oracle_measurement_unverified")
        if set(qualification["measurements"]) != {"candidate", "incumbent"}:
            raise RuntimeError("live_oracle_measurement_roster")
    elif rc == 2 and qualification["comparison"] is None:
        refusal = json.loads(invocation["stdout"])
        if qualification["reason"] != refusal["reason"]:
            raise RuntimeError("live_oracle_refusal_unverified")
        if qualification["status"] == "ADMISSION_HELD" and status.get("round", 0) < 3:
            admission = qualification["admission_log"]
            verify_pin(admission)
            samples = [json.loads(line) for line in Path(admission["path"]).read_text().splitlines()]
            if (not samples or not Path(admission["path"]).is_relative_to(ROOT)
                    or refusal["reason"] != "ram_admission_hold"
                    or qualification["peak_projected_headroom_bytes"]
                    != max(sample["projected_headroom_bytes"] for sample in samples)):
                raise RuntimeError("live_oracle_admission_unverified")
        elif qualification["status"] not in ("ADMISSION_HELD", "HARNESS_ERROR"):
            raise RuntimeError("live_oracle_status_unverified")
    else:
        raise RuntimeError("live_oracle_rc_unverified")

    replay = read_lane_pin(status["clay_replay"])
    for row in replay["inputs"]:
        verify_pin(row)
    hit, miss = (replay["roles"][role] for role in ("hit", "miss"))
    if (replay["status"] != "PASS_CLAY_PAIR" or replay["annotation_status"] != "AUSENTE"
            or [row["rc"] for row in replay["commands"]] != [0, 1]
            or replay["frame_count_per_movie"] != 288
            or hit["feet"] != miss["feet"] or hit["movie"]["sha256"] == miss["movie"]["sha256"]
            or hit["first_powered_scene_frame"] != 195 or miss["first_powered_scene_frame"] is not None):
        raise RuntimeError("clay_replay_unverified")
    control = read_lane_pin(status["contact_control"]["positive"])
    contrast = read_lane_pin(status["contact_control"]["negative"])
    verify_pin(control["sheet"])
    if (control["movie"] != hit["movie"] or control["status"] != "PASS"
            or control["decode_to_eof"] is not True or len(control["samples"]) != 12
            or contrast["reason"] != "movie_raster_or_rate_mismatch"
            or status["contact_control"]["negative_rc"] != 1):
        raise RuntimeError("contact_sheet_contrast_unverified")
    return qualification["status"]


def verify_snapshot(negative):
    status = read(ROOT / "evidence/hero-status.json")
    revision_mode = status.get("round", 0) >= 5
    refreshed = ROOT / "ROUND3_PINS.json"
    pins_path = refreshed if refreshed.is_file() or status.get("round") == 3 else ROOT / "CURRENT_PINS.json"
    if revision_mode:
        pins = read_lane_pin(status["input_snapshot"])
        read_lane_pin(pins["prior_snapshot"])
    else:
        pins = read(pins_path)
    verify_pin(pins["prior_pins"])
    if "prior_current_snapshot" in pins:
        verify_pin(pins["prior_current_snapshot"])
    review_path = pins["revised_review_pin"]["current"]["path"]
    inputs = [row for row in pins["inputs"] if row["path"] != review_path]
    for row in inputs:
        verify_pin(row)
    by_path = {row["path"]: row for row in inputs}
    assembly = by_path[str(ASSEMBLY)]
    candidate = read(ASSEMBLY.parent / "evidence/CANDIDATE_PIN.json")
    joint = read(ASSEMBLY.parent / "MANIFEST.json")
    if (
        (candidate["sha256"], candidate["bytes"]) != (assembly["sha256"], assembly["bytes"])
        or [row["sha256"] for row in joint["files"] if row["path"] == ASSEMBLY.name]
        != [assembly["sha256"]]
        or joint["verdicts"]["geometry"] != "PASS"
        or joint["verdicts"]["production"] != "WITHHELD"
    ):
        raise RuntimeError("wave_b_snapshot_drift")

    if revision_mode:
        revision = joint["oracle_revision"]
        candidate_path = ASSEMBLY.parent / revision["file"]
        if not candidate_path.is_relative_to(ASSEMBLY.parent) or candidate_path.resolve() != candidate_path:
            raise RuntimeError("oracle_revision_path_unverified")
        assembly = by_path[str(candidate_path)]
        if (assembly["sha256"] != revision["file_sha256"]
                or assembly["sha256"] != status["candidate_sha256"]):
            raise RuntimeError("oracle_revision_digest_unverified")

    rc, response = owner_preflight([BINDING, by_path[str(BINDING)]["sha256"]])
    if rc != 1 or response["reason"] != "joint_prototype_hold":
        raise RuntimeError("recorded_wave_b_hold_not_reproduced")
    if any((ROOT / name).exists() for name in OUTPUTS):
        raise RuntimeError("fresh_media_requires_its_own_verification")
    verify_reference(by_path)
    oracle_status = verify_work(assembly, status)

    if negative:
        # Keep the path, content and byte count from the verified producer.
        sha = assembly["sha256"]
        changed = ("1" if sha[0] == "0" else "0") + sha[1:]
        expected = f"input_digest_mismatch:{assembly['path']}"
        try:
            verify_pin({**assembly, "sha256": changed})
        except Rejection as error:
            if str(error) != expected:
                raise
            return refusal(expected, "With the producer's original candidate digest.", [CHECK, "positive"], 1)
        raise RuntimeError("altered_candidate_pin_was_accepted")

    emit({
        "status": "PASS_HOLD_HANDOFF",
        "unit": "SN-D-HERO",
        "production": "WITHHELD",
        "fresh_take": "AUSENTE",
        "current_rig_oracle": oracle_status,
        "clay_replay": "PASS_CLAY_PAIR",
        "independent_viewing_stance": "AUSENTE",
        "input_pins_verified": len(by_path),
        "owner_preflight_rc": rc,
        "owner_refusal": response,
        "reference_contact_frames": 12,
        "measurement_tag": "[MEASURED]",
    })
    return 0


def check_template_movie(path, reference):
    if digest(path) != reference["sha256"]:
        raise Rejection("movie_sha256_mismatch")
    if path.stat().st_size != reference["bytes"]:
        raise Rejection("movie_size_mismatch")


def verify_template_take(negative):
    from fractions import Fraction
    from types import SimpleNamespace

    sys.path.insert(0, str(ROOT))
    from contact_sheet import make_sheet

    if TEMPLATE_TAKE.resolve(strict=True) != TEMPLATE_TAKE:
        raise Rejection("template_take_seal_path_invalid")
    seal = read(TEMPLATE_TAKE)
    if (seal["schema"], seal["rig_mode"], seal["status"]) != (
            "rp4.hero.template-take/v1", "template", "PASS_TEMPLATE_HERO"):
        raise Rejection("template_take_seal_invalid")

    required = ("pipeline", "render", "contact_sheet", "actor_materials")
    if set(seal["receipts"]) != set(required):
        raise Rejection("template_receipt_roster_invalid")
    receipts = {}
    for name, reference in seal["receipts"].items():
        path = ROOT / reference["path"]
        if (path.resolve(strict=True) != path or not path.is_relative_to(ROOT / "evidence")
                or digest(path) != reference["sha256"] or path.stat().st_size != reference["bytes"]):
            raise Rejection(f"template_receipt_digest_mismatch:{name}")
        receipts[name] = read(path)
    pipeline, render, contact, actor = (receipts[name] for name in required)
    render_ref = pipeline["stage_receipts"]["render"]
    if (pipeline["status"] != "PASS_LIVE_RENDER" or pipeline["rc"] != 0 or pipeline["rig_mode"] != "template"
            or Path(pipeline["run"]).name != render["run_id"] or render["run_id"] != seal["run_id"]
            or render["status"] != "PASS" or render["evidence"]["rigid_skin"] is not True
            or render["evidence"]["scene_reopened"] is not True
            or any(render_ref[key] != seal["receipts"]["render"][key] for key in ("sha256", "bytes"))):
        raise Rejection("template_render_lineage_unverified")
    if (actor["blend_sha256"] != render["outputs"]["blend"]["sha256"] or actor["status"] != "PASS"
            or not actor["materials"]
            or any(row["blend_method"] != "OPAQUE" or row["shadow_method"] != "OPAQUE"
                   for row in actor["materials"])):
        raise Rejection("template_actor_not_opaque")

    movie, sheet = ROOT / "take.mp4", ROOT / "contact-sheet.png"
    if any(path.resolve(strict=True) != path for path in (movie, sheet)):
        raise Rejection("template_delivery_path_invalid")
    reference = render["outputs"]["movie"]
    check_template_movie(movie, reference)
    if (contact["status"] != "PASS" or contact["decode_to_eof"] is not True
            or (contact["raster"], contact["fps"], contact["frame_count"]) != ([1920, 1080], "24", 288)
            or contact["movie"]["sha256"] != reference["sha256"]
            or contact["movie"]["bytes"] != reference["bytes"]
            or digest(sheet) != contact["sheet"]["sha256"] or sheet.stat().st_size != contact["sheet"]["bytes"]):
        raise Rejection("template_contact_sheet_binding_invalid")

    with TemporaryDirectory(prefix=".hero-check-", dir=ROOT) as scratch:
        work = Path(scratch)
        if negative:
            changed = work / movie.name
            shutil.copyfile(movie, changed)
            with changed.open("r+b") as stream:
                stream.seek(-1, os.SEEK_END)
                byte = stream.read(1)[0]
                stream.seek(-1, os.SEEK_END)
                stream.write(bytes([byte ^ 1]))
            try:
                check_template_movie(changed, reference)
            except Rejection as error:
                if str(error) != "movie_sha256_mismatch":
                    raise
                return refusal(str(error), "With the original sealed movie.", [CHECK, "positive"], 1)
            raise Rejection("altered_movie_was_accepted")
        replay = make_sheet(SimpleNamespace(
            movie=movie, sha256=reference["sha256"], out=work / sheet.name,
            indexes=[row["index"] for row in contact["samples"]],
            raster=[1920, 1080], fps=Fraction(24), frame_count=288))
        if replay["samples"] != contact["samples"] or replay["sheet"]["sha256"] != contact["sheet"]["sha256"]:
            raise Rejection("template_contact_sheet_replay_changed")

    emit({"status": seal["status"], "rig_mode": "template", "run_id": seal["run_id"],
          "movie_sha256": reference["sha256"], "sheet_sha256": contact["sheet"]["sha256"],
          "raster": replay["raster"], "fps": replay["fps"], "frames": replay["frame_count"],
          "contact_frames": len(replay["samples"]), "decode_to_eof": replay["decode_to_eof"],
          "actor_material": "OPAQUE", "measurement_tag": "[MEASURED]"})
    return 0


def main(args):
    if args in (["positive"], ["negative"]):
        if TEMPLATE_TAKE.exists() or TEMPLATE_TAKE.is_symlink():
            return verify_template_take(args == ["negative"])
        return verify_snapshot(args == ["negative"])
    if args and args[0] == "preflight" and len(args) in (1, 3):
        rc, response = owner_preflight(args[1:])
        if rc:
            # The owner launches relative to its own surface. The retry entry
            # point stays callable from any working directory.
            return refusal(response["reason"], response["retry_when"], [CHECK, *args], rc)
        return refusal(
            "wave_c_qualified_replay_and_hero_live_adapter_ausente",
            "After Wave C acceptance and the articulated adapter are sealed.",
            [CHECK, *args],
            1,
        )
    if args == ["panel"]:
        try:
            depth = max(int(os.environ.get(key, "0")) for key in
                        ("SWARM_DEPTH", "NEWTON_DEPTH", "NEWTON_PROFUNDIDAD"))
        except ValueError:
            depth = 1
        if depth != 0:
            return refusal("recursion_obrero_vetada", "From an eligible depth-0 shell.", [PANEL], 5)
        missing = [name for name in OUTPUTS if not (ROOT / name).is_file()]
        reason = "hero_media_ausente" if missing else "hero_panel_staging_ausente"
        return refusal(reason, PANEL_RETRY, [PANEL], 1)
    return refusal("invalid_arguments", "Use a supported check mode.", [CHECK, "positive"], 2)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ImportError, KeyError, OSError, Rejection, RuntimeError, TypeError, ValueError,
            subprocess.TimeoutExpired) as error:
        sys.exit(refusal(str(error), "After restoring the specified handoff inputs.", [CHECK, *sys.argv[1:]], 2))
