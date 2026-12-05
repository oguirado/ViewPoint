#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Freeze a reference envelope, qualify the bypass and screen retained OIDN outputs."""
from itertools import combinations
from pathlib import Path
import math
import stat
import sys
import time

HERE = Path(__file__).resolve().parent
AB = HERE.parent
RUN = HERE / "runs"
sys.path.insert(0, str(AB / "a5"))
import render_passes as prior
from denoise import read_pfm

M, R, a4 = prior.M, prior.R, prior.metrics
prior.RUN = RUN  # Only A5's comparison scratch is redirected.
FLOOR = RUN / "envelope.json"
PREREG = HERE / "prereg.json"
START = RUN / "comparison-start.json"
CONTROL = RUN / "control.json"
SCREEN = RUN / "screen.json"
A5_RUN = AB / "a5/runs/reaction"
FRESH = RUN / "ref-03"
REFS = (
    prior.REFERENCE,
    A5_RUN / "aa/prod-gpu/cold",
    FRESH / "prod-gpu/cold",
)
RETAINED_PINS = (
    prior.REFERENCE_SHA,
    "c49eb4f06f3deaee9e342274a01f8932cad7ea420848c85ee0b7927b21cbecf3",
)
BYPASS = A5_RUN / "control48-cold/cold"
ARMS = (4, 8, 16)

SSIM_MARGIN = 0.12
TEMPORAL_MULTIPLIER = 5
TILES = {
    "grid": [8, 6],
    "black_rgb8": 2,
    "black_reference_mean_rgb8": 16,
    "black_fraction": 0.99,
    "firefly_level_rgb8": 240,
    "firefly_surround_jump_rgb8": 96,
    "firefly_reference_jump_rgb8": 96,
    "firefly_fraction": 0.001,
}
METRICS = (
    "ssim_min", "ssim_mean", "rgb8_mae_max", "rgb8_mae_mean",
    "temporal_rgb8_mae_max", "temporal_rgb8_mae_mean",
    "tile_rgb8_mae_max", "tile_temporal_mae_max",
)


def capture_reference(shot, frames):
    FRESH.mkdir(mode=0o700, exist_ok=True)
    started = time.time_ns()
    R.arm(shot, prior.SHOT_SHA, frames, "prod-gpu", FRESH, prior.PILOT, ("cold",))
    prior.atomic_once(FRESH / "capture.json",
                      {"started_ns": started, "finished_ns": time.time_ns()})


def receipt_pin(path):
    return M.digest(path / "receipt.json")


def reference_record(phase, shot, frames, baseline):
    record = M.read(phase / "receipt.json")
    M.validate_arm(record, shot, prior.SHOT_SHA, "prod-gpu", frames)
    settings = ("engine", "device", "samples", "display", "code_sha256", "binary_sha256",
                "cycles_cuda_config", "blender", "decoded")
    M.require(record["iteration"] == "cold" and phase.name == "cold" and
              record["device"]["denoiser"] == "OFF" and
              all(record[key] == baseline[key] for key in settings),
              "HOLD_FLOOR", "cold reference settings or build drift")
    job = M.read(phase / "job.json")
    expected = {key: shot[key] for key in ("scene_name", "camera_cuts", "take_frames", "actions",
                                            "resolution", "display", "fps", "reference",
                                            "candidate", "threads")}
    M.require(all(job[key] == value for key, value in expected.items()) and
              job["scene_sha256"] == shot["source"]["scene_sha256"] and job["frames"] == frames and
              job["profile"] == "prod-gpu" and job["iterations"] == ["frames"] and
              Path(job["output"]) == phase and "-b" in record["argv"],
              "HOLD_FLOOR", "reference job binding")
    for field in ("render_scope", "encode_scope"):
        a4.scope_ok(record[field])
    M.require(all(M.digest(phase / file) == digest for file, digest in record["files"].items())
              and all(M.digest(phase / "frames" / f'{row["frame"]:04d}.png') == row["sha256"]
                      for row in record["frames"]), "HOLD_FLOOR", "reference artifact digests")
    native = M.device_log(phase / "blender.log", "prod-gpu", record["device"], frames, 48)
    M.require(native == record["native_cuda_log"] and
              "Compiling CUDA kernel" in (phase / "blender.log").read_text(errors="replace"),
              "HOLD_DEVICE", "native CUDA and empty kernel cache witnesses")
    return record


def reference_set(shot, frames, baseline):
    M.require(tuple(map(receipt_pin, REFS[:2])) == RETAINED_PINS, "HOLD_FLOOR", "retained receipt pins")
    records = [reference_record(path, shot, frames, baseline) for path in REFS]
    capture = M.read(FRESH / "capture.json")
    M.require(capture["started_ns"] <= (REFS[-1] / "receipt.json").stat().st_mtime_ns
              <= capture["finished_ns"], "HOLD_FLOOR", "fresh capture chronology")
    witnesses = [
        {"receipt": str((phase / "receipt.json").relative_to(AB)),
         "receipt_sha256": receipt_pin(phase), "movie_sha256": record["files"]["take.mp4"],
         "scope": record["render_scope"]["cgroup"],
         "recorded_ns": (phase / "receipt.json").stat().st_mtime_ns}
        for phase, record in zip(REFS, records, strict=True)
    ]
    return records, witnesses


def worst(pairs):
    return {key: (min if key in prior.LOWER else max)(pair["summary"][key] for pair in pairs)
            for key in METRICS}


def check_envelope(record, frames):
    replays = record["replays"]
    n = len(replays)
    M.require(n >= 3 and record["n"] == n and
              len({row["scope"] for row in replays}) == len({row["receipt_sha256"] for row in replays}) == n,
              "HOLD_FLOOR", "fewer than three independent cold reference captures")
    expected = list(combinations([row["receipt_sha256"] for row in replays], 2))
    pairs = record["pairs"]
    M.require([tuple(pair["receipt_sha256"]) for pair in pairs] == expected and
              all([row["frame"] for row in pair["frames"]] == frames and
                  pair["compared_ns"] <= record["sealed_ns"] and
                  set(pair["summary"]) == set(METRICS) and
                  all(math.isfinite(value) for value in pair["summary"].values())
                  for pair in pairs) and record["limits"] == worst(pairs),
              "HOLD_FLOOR", "all pairwise observations and componentwise worst values")


def measure_envelope(shot, frames, baseline):
    records, witnesses = reference_set(shot, frames, baseline)
    pairs = []
    for left, right in combinations(range(len(records)), 2):
        pairs.append(prior.compare(REFS[right], records[right], shot, frames, records[left],
                                   reference_dir=REFS[left]) | {"compared_ns": time.time_ns()})
    return {"schema": "vp3d.a5b-envelope/v1", "shot_sha256": prior.SHOT_SHA,
            "n": len(witnesses), "replays": witnesses, "pairs": pairs, "limits": worst(pairs),
            "sealed_ns": time.time_ns()}


def prereg_document(floor):
    limits = floor["limits"]
    return {
        "schema": "vp3d.a5b-gross-screen/v1",
        "envelope_sha256": M.digest(FLOOR),
        "shot_sha256": prior.SHOT_SHA,
        "arms_samples": list(ARMS),
        "quality_phase": "warm",
        "control": "A5 cold 48-sample bypass versus retained A2 cold, all envelope metrics",
        "frames": [241, 278],
        "ssim_min": max(-1.0, limits["ssim_min"] - SSIM_MARGIN),
        "temporal_rgb8_mae_max": TEMPORAL_MULTIPLIER * limits["temporal_rgb8_mae_max"],
        "tile_rules": TILES,
        "derivation": {
            "ssim": "Subtract 0.12 absolute SSIM to allow substantial smoothing before rejecting a gross structural defect.",
            "temporal": "Allow five times the worst adjacent-frame residual MAE across the reference replays. Screen for severe instability.",
            "black": "Flag a nearly black tile only when the corresponding reference tile has appreciable signal.",
            "firefly": "Flag a tile with at least 0.1% isolated very bright pixels, each far above its four neighbours and the reference.",
            "nonfinite": "Reject a tile containing any nonfinite OIDN output before display conversion.",
            "decision": "No objective metric makes a visibility or preference determination.",
        },
    }


def check_prereg(floor, start):
    M.require(not PREREG.is_symlink() and stat.S_IMODE(PREREG.stat().st_mode) == 0o444
              and start["prereg_sha256"] == M.digest(PREREG)
              and start["envelope_sha256"] == M.digest(FLOOR)
              and M.read(PREREG) == prereg_document(floor)
              and max(row["recorded_ns"] for row in floor["replays"]) <= floor["sealed_ns"]
              <= FLOOR.stat().st_mtime_ns <= PREREG.stat().st_mtime_ns <= start["started_ns"]
              <= START.stat().st_mtime_ns, "HOLD_PREREG", "preregistration digest, derivation or chronology")


def prepare(shot, frames, baseline):
    if not FLOOR.exists():
        floor = measure_envelope(shot, frames, baseline)
        check_envelope(floor, frames)
        prior.atomic_once(FLOOR, floor, 0o444)
    floor = M.read(FLOOR)
    check_envelope(floor, frames)
    if not PREREG.exists():
        prior.atomic_once(PREREG, prereg_document(floor), 0o444)
    if not START.exists():
        prior.atomic_once(START, {"prereg_sha256": M.digest(PREREG), "envelope_sha256": M.digest(FLOOR),
                                 "started_ns": time.time_ns()}, 0o444)
    check_prereg(floor, M.read(START))
    print("SEALED_ENVELOPE", floor["n"], floor["limits"], flush=True)


def trial_record(phase, shot, frames, samples, use_oidn):
    record = M.read(phase / "receipt.json")
    prior.verify_trial(phase, record, shot, frames, samples, use_oidn, files=True)
    for scope in record["scopes"]:
        a4.scope_ok(scope)
    job = M.read(phase / "job.json")
    scene, audio = R.source(shot, prior.PILOT)
    encode = R.encode(shot, frames, phase / "frames", audio)
    encode[-1] = str(phase / "take.mp4")
    M.require(job == {"scene": str(scene), "frames": frames, "samples": samples,
                      "oidn": use_oidn, "shot": shot} and record["argv"][-1] == encode,
              "HOLD_PAIR", "retained pass job and movie settings")
    M.require(record["started_ns"] < record["end_ns"] and record["decoded"]["count"] == len(frames)
              and math.isclose(record["timing"]["wall_s_per_decoded_s"],
                               record["timing"]["wall_s"] / (len(frames) / shot["fps"])),
              "HOLD_TIMING", "retained timing receipt")
    return record


def measure_control(shot, frames, baseline, floor, *, repaired=False, launch=False):
    M.require(receipt_pin(BYPASS) == "c4b63862d28136aa14224022e356e5f2b1238a71823ca65f962c20f2a3ac76ea",
              "HOLD_COLOR", "retained cold bypass receipt")
    control = trial_record(BYPASS, shot, frames, 48, False)
    path, record = BYPASS, control
    if repaired:
        from color_diagnosis import EVIDENCE
        from ocio import REPAIR, run_display, verified_display

        path = REPAIR / "control"
        if launch and not (path / "receipt.json").exists():
            run_display(path, BYPASS, shot, frames, control)
        record = verified_display(path, BYPASS, shot, frames, control)
        diagnostic = M.read(EVIDENCE)
        M.require(START.stat().st_mtime_ns <= record["started_ns"] <= record["finished_ns"]
                  <= (path / "receipt.json").stat().st_mtime_ns, "HOLD_PREREG", "repaired bypass chronology")
        M.require(diagnostic["control_sha256"] == M.digest(CONTROL)
                  and diagnostic["prereg_sha256"] == M.digest(PREREG)
                  and diagnostic["envelope_sha256"] == M.digest(FLOOR)
                  and record["files"]["take.mp4"] == diagnostic["native_vs_a2"]["movie_sha256"][1],
                  "HOLD_COLOR", "repaired bypass must encode identically to the same-render native save")
    measurement = prior.compare(path, record, shot, frames, baseline)
    limits = floor["limits"]
    misses = {}
    rows = measurement["frames"]
    locations = {
        "ssim_min": min(rows, key=lambda row: row["ssim"]),
        "rgb8_mae_max": max(rows, key=lambda row: row["rgb8_mae"]),
        "temporal_rgb8_mae_max": max(rows[1:], key=lambda row: row["temporal_rgb8_mae"]),
        "tile_rgb8_mae_max": max(rows, key=lambda row: max((t["mae"] for t in row["regions_rgb8"]), default=0)),
        "tile_temporal_mae_max": max(rows, key=lambda row: max((t["mae"] for t in row["regions_temporal"]), default=0)),
    }
    for key, value in measurement["summary"].items():
        limit = limits[key]
        if (value < limit if key in prior.LOWER else value > limit):
            row = locations[key.replace("_mean", "_min" if key.startswith("ssim") else "_max")]
            misses[key] = {"observed": value, "limit": limit, "extreme_frame": row["frame"],
                           "spatial_tiles": row["regions_rgb8"], "temporal_tiles": row["regions_temporal"]}
    return measurement | {"misses": misses, "status": "HOLD_COLOR" if misses else "PASS_CONTROL"}


def count_tiles(mask, rules):
    x, y = rules["grid"]
    height, width = mask.shape
    return mask.reshape(y, height // y, x, width // x).sum(axis=(1, 3))


def screen_tiles(phase, frames, shot, rules, *, displayed):
    import numpy as np
    from PIL import Image

    width, height = shot["resolution"]
    x, y = rules["grid"]
    tile_width, tile_height = width // x, height // y
    area = tile_width * tile_height
    result = []
    for frame in frames:
        pfm = phase / "frames" / f"{frame:04d}" / "filtered.pfm"
        # Parse the same PFM format as the A5 compositor. Record payload failures per frame.
        try:
            read_pfm(pfm, width, height, M.require)
        except M.Hold:
            result.append({"frame": frame, "invalid_pfm": True, "black": [], "fireflies": []})
            continue
        with Image.open(displayed / "frames" / f"{frame:04d}.png") as image:
            observed = np.asarray(image).max(axis=2).astype(np.int16)
        with Image.open(prior.REFERENCE / "frames" / f"{frame:04d}.png") as image:
            reference = np.asarray(image).max(axis=2).astype(np.int16)
        reference_mean = count_tiles(reference, rules) / area
        near_black = count_tiles(observed <= rules["black_rgb8"], rules) / area
        black_tiles = (near_black >= rules["black_fraction"]) & (reference_mean >= rules["black_reference_mean_rgb8"])
        neighbours = np.maximum.reduce((observed[:-2, 1:-1], observed[2:, 1:-1],
                                        observed[1:-1, :-2], observed[1:-1, 2:]))
        spikes = np.zeros_like(observed, dtype=bool)
        centre = observed[1:-1, 1:-1]
        spikes[1:-1, 1:-1] = (
            (centre >= rules["firefly_level_rgb8"]) &
            (centre - neighbours >= rules["firefly_surround_jump_rgb8"]) &
            (centre - reference[1:-1, 1:-1] >= rules["firefly_reference_jump_rgb8"])
        )
        firefly_counts = count_tiles(spikes, rules)
        firefly_tiles = firefly_counts >= math.ceil(area * rules["firefly_fraction"])
        result.append({
            "frame": frame, "invalid_pfm": False,
            "black": [[int(tx), int(ty)] for ty, tx in np.argwhere(black_tiles)],
            "fireflies": [[int(tx), int(ty), int(firefly_counts[ty, tx])] for ty, tx in np.argwhere(firefly_tiles)],
        })
    return result


def arm_path(samples, phase):
    return A5_RUN / f"cuda-{samples}" / phase


def measure_screen(shot, frames, baseline, prereg, *, repaired=False, launch=False):
    reports = {}
    for samples in ARMS:
        trial = {}
        for phase in ("cold", "warm"):
            path = arm_path(samples, phase)
            record = trial_record(path, shot, frames, samples, True)
            trial[phase] = {"receipt_sha256": receipt_pin(path), "timing": record["timing"]}
        displayed, display_pin = path, {}
        if repaired:
            from ocio import REPAIR, run_display, verified_display

            repaired_path = REPAIR / f"arm-{samples}"
            if launch and not (repaired_path / "receipt.json").exists():
                run_display(repaired_path, path, shot, frames, record)
            repaired_record = verified_display(repaired_path, path, shot, frames, record)
            control_time = (REPAIR / "control.json").stat().st_mtime_ns
            M.require(control_time <= repaired_record["started_ns"] <= repaired_record["finished_ns"]
                      <= (repaired_path / "receipt.json").stat().st_mtime_ns,
                      "HOLD_PREREG", "repaired screen follows the sealed repaired control")
            display_pin["display_receipt_sha256"] = receipt_pin(repaired_path)
            displayed = repaired_path
            scores = prior.compare(repaired_path, repaired_record, shot, frames, baseline)
        else:
            scores = prior.compare(path, record, shot, frames, baseline)
        tiles = screen_tiles(path, frames, shot, prereg["tile_rules"], displayed=displayed)
        failures = {
            "ssim_frames": [row["frame"] for row in scores["frames"] if row["ssim"] < prereg["ssim_min"]],
            "temporal_frames": [row["frame"] for row in scores["frames"][1:]
                                if row["temporal_rgb8_mae"] > prereg["temporal_rgb8_mae_max"]],
            "tile_frames": [row["frame"] for row in tiles if row["invalid_pfm"] or row["black"] or row["fireflies"]],
        }
        reports[str(samples)] = scores | display_pin | {"tiles": tiles, "failures": failures, "trials": trial,
                                          "passes_screen": not any(failures.values())}
    passing = [samples for samples in ARMS if reports[str(samples)]["passes_screen"]]
    winner = min(passing, key=lambda n: reports[str(n)]["trials"]["warm"]["timing"]["wall_s_per_decoded_s"],
                 default=None)
    control_file = REPAIR / "control.json" if repaired else CONTROL
    return {"arms": reports, "cheapest_warm_samples": winner, "prereg_sha256": M.digest(PREREG),
            "control_sha256": M.digest(control_file)}


def evaluate(shot, frames, baseline, floor):
    if not CONTROL.exists():
        control = measure_control(shot, frames, baseline, floor)
        prior.atomic_once(CONTROL, control | {"measured_ns": time.time_ns()}, 0o444)
    # Screening retained media can collect diagnostic evidence under a plumbing hold.
    # The release check still returns HOLD_COLOR.
    control = M.read(CONTROL)
    if not SCREEN.exists():
        screen = measure_screen(shot, frames, baseline, M.read(PREREG))
        prior.atomic_once(SCREEN, screen | {"measured_ns": time.time_ns()}, 0o444)
    print("SCREEN_CHEAPEST", M.read(SCREEN)["cheapest_warm_samples"], control["status"], flush=True)


def verify_envelope(shot, frames, baseline, floor):
    records, witnesses = reference_set(shot, frames, baseline)
    M.require(floor["replays"] == witnesses, "HOLD_FLOOR", "reference receipts changed")
    for pair, (left, right) in zip(floor["pairs"], combinations(range(len(records)), 2), strict=True):
        observed = prior.compare(REFS[right], records[right], shot, frames, records[left], reference_dir=REFS[left])
        M.require(observed == {key: value for key, value in pair.items() if key != "compared_ns"},
                  "HOLD_FLOOR", "a pairwise measurement changed")


def active_records():
    from ocio import REPAIR

    return REPAIR / "control.json", REPAIR / "screen.json"


def repair_color(shot, frames, baseline, floor):
    repair_control, repair_screen = active_records()
    if not repair_control.is_file():
        result = measure_control(shot, frames, baseline, floor, repaired=True, launch=True)
        prior.atomic_once(repair_control, result | {"measured_ns": time.time_ns()}, 0o444)
    control = M.read(repair_control)
    print(control["status"], flush=True)
    M.require(not control["misses"], "HOLD_COLOR", f"repaired bypass outside the envelope. See {repair_control}")
    if not repair_screen.is_file():
        result = measure_screen(shot, frames, baseline, M.read(PREREG), repaired=True, launch=True)
        prior.atomic_once(repair_screen, result | {"measured_ns": time.time_ns()}, 0o444)
    print("SCREEN_CHEAPEST", M.read(repair_screen)["cheapest_warm_samples"], flush=True)


def verify_control(shot, frames, baseline, floor, start):
    control_path, _ = active_records()
    control = M.read(control_path)
    M.require(start["started_ns"] <= START.stat().st_mtime_ns <= control["measured_ns"]
              <= control_path.stat().st_mtime_ns, "HOLD_PREREG", "control comparison precedes the freeze")
    observed = measure_control(shot, frames, baseline, floor, repaired=True)
    M.require(observed == {key: value for key, value in control.items() if key != "measured_ns"},
              "HOLD_COLOR", "bypass measurement changed")
    M.require(not observed["misses"], "HOLD_COLOR",
              f"bypass outside the sealed envelope. See {control_path.relative_to(HERE)}")
    print("PASS_CONTROL", flush=True)


def verify_screen(shot, frames, baseline):
    control_path, screen_path = active_records()
    screen = M.read(screen_path)
    M.require(control_path.stat().st_mtime_ns <= screen["measured_ns"] <= screen_path.stat().st_mtime_ns,
              "HOLD_PREREG", "screen comparison predates the control or was modified")
    expected = measure_screen(shot, frames, baseline, M.read(PREREG), repaired=True)
    M.require(expected == {key: value for key, value in screen.items() if key != "measured_ns"},
              "HOLD_SCREEN", "screen measurements changed")
    print("PASS_OIDN_CUDA_AND_SCREEN_EVIDENCE", flush=True)
    return screen


def positive(shot, frames, baseline):
    from blind import verify_pairs

    failures = []

    def check(operation, *args, **kwargs):
        try:
            return True, operation(*args, **kwargs)
        except M.Hold as error:
            failures.append((1, f"{error.code} {error}"))
        except (OSError, KeyError, ValueError, R.launch.DriveError, R.Refusal) as error:
            failures.append((3, f"HOLD_EVIDENCE {error}"))
        return False, None

    def frozen():
        floor, start = M.read(FLOOR), M.read(START)
        check_envelope(floor, frames)
        check_prereg(floor, start)
        return floor, start

    frozen_ok, pins = check(frozen)
    control_ok, screen_ok, screen = False, False, None
    if frozen_ok:
        floor, start = pins
        check(verify_envelope, shot, frames, baseline, floor)
        control_ok, _ = check(verify_control, shot, frames, baseline, floor, start)
        screen_ok, screen = check(verify_screen, shot, frames, baseline)
        if screen_ok and screen["cheapest_warm_samples"] is None:
            failures.append((1, "HOLD_SCREEN no eligible OIDN arm"))

    pairs_ok, _ = check(verify_pairs, shot, frames, baseline, screen if control_ok else None,
                        independent_only=not (frozen_ok and screen_ok))
    if pairs_ok:
        print("PASS_BLIND_AND_REA_QUICK_BINDINGS", flush=True)
    for _, diagnostic in failures:
        print(diagnostic, file=sys.stderr)
    if failures:
        return max(code for code, _ in failures)
    print("PASS_A5B PENDING_REA_FULL PENDING_OPERATOR_BLIND")
    return 0


def negative(case, frames):
    from blind import audit_inventory

    if case == "label-leak":
        audit_inventory()
        audit_inventory({"ab/a5b/blind/pair-1/cuda-4.mp4"})
    elif case == "cpu-denoise":
        record = M.read(arm_path(4, "warm") / "receipt.json")
        row, capture = record["post"]["frames"][0], record["passes"]["frames"][0]
        prior.verify_pipeline(row, capture, True)
        cpu = prior.device_readback("  Device    : CPU\n    Type    : CPU\n  device=CPU, version=2.5.1, msec=1\n")
        prior.verify_pipeline(row | {"oidn_device": cpu}, capture, True)
    elif case in ("envelope-n1", "prereg-after"):
        floor, start = M.read(FLOOR), M.read(START)
        check_envelope(floor, frames)
        check_prereg(floor, start)
        if case == "envelope-n1":
            check_envelope(floor | {"n": 1, "replays": floor["replays"][:1], "pairs": []}, frames)
        else:
            check_prereg(floor, start | {"started_ns": PREREG.stat().st_mtime_ns - 1})
    raise M.Hold("HOLD_CONTROL", "planted mutation did not reject")


def main(args):
    shot, frames, baseline = prior.binding()
    R.launch.studio_media_scope()
    if args == ["capture"]:
        capture_reference(shot, frames)
    elif args == ["prepare"]:
        prepare(shot, frames, baseline)
    elif len(args) == 2 and args[0] == "negative":
        negative(args[1], frames)
    elif args == ["positive"]:
        return positive(shot, frames, baseline)
    elif args in (["evaluate"], ["stage"], ["diagnose-color"], ["repair-color"]):
        floor, start = M.read(FLOOR), M.read(START)
        check_envelope(floor, frames)
        check_prereg(floor, start)
        if args == ["evaluate"]:
            evaluate(shot, frames, baseline, floor)
        elif args == ["diagnose-color"]:
            from color_diagnosis import diagnose

            diagnose(shot, frames, baseline, floor)
        elif args == ["repair-color"]:
            repair_color(shot, frames, baseline, floor)
        else:
            from blind import stage

            control_path, screen_path = active_records()
            control_passed = control_path.is_file() and not M.read(control_path)["misses"]
            screen = None
            if control_passed and screen_path.is_file():
                verify_control(shot, frames, baseline, floor, start)
                screen = verify_screen(shot, frames, baseline)
            stage(shot, frames, baseline, screen)
    else:
        return 2
    return 0


if __name__ == "__main__":
    try:
        # Keep blind.py and the entry point on the same module instance.
        sys.modules["evaluate"] = sys.modules[__name__]
        sys.exit(main(sys.argv[1:]))
    except M.Hold as error:
        print(error.code if sys.argv[1:2] == ["negative"] else f"{error.code} {error}", file=sys.stderr)
        sys.exit(1)
    except (OSError, KeyError, ValueError, R.launch.DriveError, R.Refusal) as error:
        print(f"HOLD_EVIDENCE {error}", file=sys.stderr)
        sys.exit(3)
