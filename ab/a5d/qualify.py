# SPDX-License-Identifier: AGPL-3.0-only
"""Seal the three-capture A/A floor, then evaluate the fixed A5D obligations."""
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time

import evidence
import pair
import screen
from reference import HERE, M, R, RUN, prior

FLOOR = RUN / "envelope.json"
PREREG = HERE / "prereg.json"
START = RUN / "comparison-start.json"
SCREEN = RUN / "screen.json"
NEGATIVES = {"envelope-n1", "prereg-after", "cpu-denoise", "label-leak"}


def envelope_gate(record, witnesses):
    replays = record["replays"]
    n = len(replays)
    M.require(record["schema"] == "vp3d.a5d-envelope/v1" and n >= 3
              and record["n"] == n and replays == witnesses
              and all(len({row[key] for row in replays}) == n for key in ("scope", "cache", "receipt_sha256"))
              and len({row["kernel_config_sha256"] for row in replays}) == 1,
              "HOLD_FLOOR", "at least three distinct cold scopes and caches with matching kernel configuration")
    expected = list(combinations(replays, 2))
    pairs = record["pairs"]
    common = sorted(set.intersection(*(set(row["frames"]) for row in replays)))
    M.require(len(common) >= 2 and record["common_frames"] == common and len(pairs) == len(expected),
              "HOLD_FLOOR", "pairwise floor coverage")
    for item, (left, right) in zip(pairs, expected, strict=True):
        M.require(item["receipt_sha256"] == [left["receipt_sha256"], right["receipt_sha256"]]
                  and [row["frame"] for row in item["frames"]] == sorted(set(left["frames"]) & set(right["frames"]))
                  and max(left["recorded_ns"], right["recorded_ns"]) <= item["compared_ns"] <= record["sealed_ns"]
                  and item["summary"] == screen.summary(item["frames"]),
                  "HOLD_FLOOR", "pairwise A/A inputs, ordering and statistics")
    M.require(record["limits"] == screen.bounds(pairs)
              and record["sealed_ns"] <= FLOOR.stat().st_mtime_ns, "HOLD_FLOOR", "worst observed A/A limits")


def load_envelope(references, shot, launch):
    witnesses = [item[2] for item in references]
    if launch and not FLOOR.exists():
        comparisons = screen.measure_envelope(references, shot)
        common = sorted(set.intersection(*(set(witness["frames"]) for witness in witnesses)))
        prior.atomic_once(FLOOR, {
            "schema": "vp3d.a5d-envelope/v1", "n": len(witnesses), "replays": witnesses,
            "common_frames": common, "pairs": comparisons, "limits": screen.bounds(comparisons),
            "sealed_ns": time.time_ns(),
        }, 0o444)
    floor = M.read(FLOOR)
    envelope_gate(floor, witnesses)
    return floor


def prereg_gate(policy, start, floor, first_metric_ns):
    floor_hash = M.digest(FLOOR)
    M.require(policy == screen.prereg_document(floor, floor_hash)
              and start["schema"] == "vp3d.a5d-comparison-start/v1" and prior.SHOT_SHA == start["shot_sha256"]
              and start["envelope_sha256"] == floor_hash and start["prereg_sha256"] == M.digest(PREREG)
              and floor["sealed_ns"] <= FLOOR.stat().st_mtime_ns
              < start["prereg_recorded_ns"] == PREREG.stat().st_mtime_ns
              < start["started_ns"] <= START.stat().st_mtime_ns < first_metric_ns
              and not PREREG.stat().st_mode & 0o222,
              "HOLD_PREREG", "sealed envelope, immutable preregistration and comparison chronology")


def seal(floor):
    floor_hash = M.digest(FLOOR)
    if not PREREG.exists():
        prior.atomic_once(PREREG, screen.prereg_document(floor, floor_hash), 0o444)
    M.require(M.read(PREREG) == screen.prereg_document(floor, floor_hash)
              and not PREREG.stat().st_mode & 0o222, "HOLD_PREREG", "preregistration bytes or permissions")
    if not START.exists():
        prior.atomic_once(START, {
            "schema": "vp3d.a5d-comparison-start/v1", "shot_sha256": prior.SHOT_SHA,
            "envelope_sha256": floor_hash, "prereg_sha256": M.digest(PREREG),
            "prereg_recorded_ns": PREREG.stat().st_mtime_ns, "started_ns": time.time_ns(),
        }, 0o444)
    return M.read(PREREG), M.read(START)


def measurements(ref, arms, shot, frames, policy):
    reports = {}
    folder, record, witness = ref
    with TemporaryDirectory(prefix="screen-", dir=RUN) as temp:
        scratch = Path(temp)
        reference = screen.decoded(folder, record, frames, shot, scratch)
        for name, arm in arms.items():
            candidate, location, pfms = arm["record"], arm["folder"], arm["pfms"]
            M.require(candidate["decoded"] == record["decoded"],
                      "HOLD_PAIR", "identical decoded audio, frame count and timestamps")
            operand = screen.decoded(location, candidate, frames, shot, scratch)
            rows = screen.compare(reference, operand, frames, shot, scratch, rules=policy["tile_rules"], pfms=pfms)
            operand[1].unlink()
            failures = screen.failures(rows, policy)
            reports[name] = {
                "receipt_sha256": M.digest(location / "receipt.json"), "movie_sha256": candidate["files"]["take.mp4"],
                "summary": screen.summary(rows), "frames": rows, "failures": failures,
                "pass": not any(failures.values()), "cost": arm["cost"],
            }
            if pfms is not None:
                reports[name]["retained_a5b_display_s"] = arm["display_wall_s"]
                reports[name]["retained_a5b_encode_s"] = arm["encode_wall_s"]
    passing = [str(n) for n in evidence.ARMS if reports[str(n)]["pass"]]
    winner = min(passing, key=lambda n: reports[n]["cost"]["warm"]["wall_s_per_footage_s"], default=None)
    return {"reference_sha256": witness["receipt_sha256"], "arms": reports, "cheapest_warm_samples": winner}


def qualify(launch):
    shot, frames, _ = prior.binding()
    scene, audio = R.source(shot, prior.PILOT)
    references = evidence.references(shot, frames, scene, audio)
    floor = load_envelope(references, shot, launch)
    policy, start = seal(floor) if launch else (M.read(PREREG), M.read(START))
    metric_start = time.time_ns()
    prereg_gate(policy, start, floor, metric_start)
    arms = evidence.candidates(shot, frames, scene, audio)
    if launch and not SCREEN.exists():
        print("A/A envelope and preregistration sealed. Comparing all delivery frames.", flush=True)
        measured = measurements(references[0], arms, shot, frames, policy)
        prior.atomic_once(SCREEN, {
            "schema": "vp3d.a5d-screen/v1", "comparison_start_sha256": M.digest(START),
            "prereg_sha256": M.digest(PREREG), "first_metric_ns": metric_start,
            "finished_ns": time.time_ns(), **measured,
        }, 0o444)
    report = M.read(SCREEN)
    prereg_gate(policy, start, floor, report["first_metric_ns"])
    M.require(report["schema"] == "vp3d.a5d-screen/v1" and report["prereg_sha256"] == M.digest(PREREG)
              and report["comparison_start_sha256"] == M.digest(START)
              and report["first_metric_ns"] < report["finished_ns"] <= SCREEN.stat().st_mtime_ns,
              "HOLD_PREREG", "first candidate comparison and immutable screen receipt")
    if not launch:
        measured = measurements(references[0], arms, shot, frames, policy)
        M.require({key: report[key] for key in measured} == measured,
                  "HOLD_SCREEN", "reopened source frames and candidate screen")
    winner = report["cheapest_warm_samples"]
    if launch:
        pair.stage(winner, arms, shot, frames)
    hashes = pair.verify_pair(winner, arms, shot, frames)
    expected = pair.run_quick(hashes, frames) if launch else pair.binding(hashes, frames)
    if launch and not pair.BINDING.exists():
        prior.atomic_once(pair.BINDING, expected, 0o444)
    M.require(M.read(pair.BINDING) == expected, "HOLD_REA", "REA receipt and staged media digests")


def negative(case):
    if case == "label-leak":
        entries = [path.name for path in pair.PAIR.iterdir()]
        pair.audit_labels(entries)
        pair.audit_labels(["labeled-candidate.mp4", *entries])
        return
    if case == "cpu-denoise":
        path = evidence.A5_RUN / "cuda-4" / "warm" / "receipt.json"
        restored = M.read(path)
        row = deepcopy(restored["post"]["frames"][0])
        capture = restored["passes"]["frames"][0]
        prior.verify_pipeline(row, capture, True)
        row["oidn_device"] = {"name": "CPU", "type": "cpu", "backend": "cpu", "version": "2.5.1"}
        prior.verify_pipeline(row, capture, True)
        return
    floor = M.read(FLOOR)
    envelope_gate(floor, floor["replays"])
    if case == "envelope-n1":
        fixture = floor | {"n": 1, "replays": floor["replays"][:1]}
        envelope_gate(fixture, fixture["replays"])
    if case == "prereg-after":
        policy, start, metrics = M.read(PREREG), M.read(START), M.read(SCREEN)
        prereg_gate(policy, start, floor, metrics["first_metric_ns"])
        prereg_gate(policy, start, floor, start["prereg_recorded_ns"] - 1)


def main(action):
    if action in NEGATIVES:
        negative(action)
        return 0
    qualify(action == "run")
    print("PASS_A5D_SCREEN_AND_BOUND_REA_QUICK")
    return 0


if __name__ == "__main__":
    action = sys.argv[1]
    try:
        sys.exit(main(action))
    except M.Hold as error:
        print(error.code if action in NEGATIVES else f"{error.code} {error}")
        sys.exit(1)
    except (OSError, ValueError, KeyError) as error:
        print(f"HOLD_EVIDENCE {error}")
        sys.exit(1)
