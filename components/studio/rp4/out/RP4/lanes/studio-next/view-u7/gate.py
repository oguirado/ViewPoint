"""Bind stage witnesses to their input pins and replay the two timing contrasts."""
from pathlib import Path
import sys

from audit import main as audit
from contract import ARTIFACTS, BASE, CONTROLS, CUT, EDIT_FRAMES, EVIDENCE, ROOT, TAKE, U6, input_pins, read, sha, verify_inherited, write
from timing import calibrate, delivery_failures, failures

STAGES = {
    "build": ("build.json", ("contract.py", "motion.py", "scope.py")),
    "measure": ("scene-check.json", ("measure.py", "timing.py", "motion.py", "contract.py", "scope.py")),
    "render": ("render.json", ("render.py", "motion.py", "contract.py", "scope.py")),
    "package": ("media.json", ("media.py", "timing.py", "contract.py", "scope.py")),
}
EXPECTED = {"coast": ["root_coast_stop"], "early-wrist": ["wrist_before_weight"]}


def pins():
    verify_inherited()
    current = input_pins()
    path = EVIDENCE / "input-pins.json"
    if path.exists() and read(path) != current:
        raise ValueError("pinned incumbent or inherited contract changed")
    if not path.exists():
        write(path, current)
    return sha(path)


def require_file(path, digest):
    if not path.is_file() or sha(path) != digest:
        raise ValueError(f"unverified artifact {path.relative_to(ROOT)}")


def witness(stage):
    name, _ = STAGES[stage]
    path = EVIDENCE / name
    row = read(path)
    if row["rc"] != 0:
        raise ValueError(f"{stage} did not complete")
    files = {str(path.relative_to(ROOT)): sha(path)}
    if stage == "build":
        if row["incumbent_sha256"] != sha(BASE) or set(row["scenes"]) != {*CONTROLS, "candidate"}:
            raise ValueError("build incumbent or contrast set changed")
        files.update({r["path"]: r["sha256"] for r in row["scenes"].values()})
    if stage == "measure":
        if row["candidate_sha256"] != sha(TAKE):
            raise ValueError("scene gate belongs to a different candidate")
        files.update({"evidence/timing.json": row["timing_witness_sha256"],
                      "evidence/timing-calibration.json": row["timing_calibration_sha256"]})
    if stage == "render":
        build = read(EVIDENCE / "build.json")["scenes"]
        if (row["candidate_scene_sha256"] != sha(TAKE)
                or [item["frame"] for item in row["candidate_frames"]] != list(EDIT_FRAMES)
                or set(row["control_frames"]) != set(CONTROLS)):
            raise ValueError("render frame list or candidate changed")
        for group, records in ("candidate", row["candidate_frames"]), *row["control_frames"].items():
            if not records:
                raise ValueError(f"no render records for {group}")
            for item in records:
                if (item["scene_sha256"] != build[group]["sha256"]
                        or item["render_code_sha256"] != sha(ROOT/"render.py")
                        or item["path"] not in item["files"] or item["samples"] != 24
                        or "llvmpipe" not in item["renderer"].lower()):
                    raise ValueError(f"unproven render frame for {group}")
                files.update(item["files"])
    if stage == "package":
        if (row["candidate_scene_sha256"] != sha(TAKE) or set(row["files"]) != set(ARTIFACTS)
                or row["source_take_sha256"] != sha(U6/"take.mp4")
                or row["identical_contact_and_later_decoded_frames"] != 289-CUT
                or row["identical_aac_packets"] <= 0):
            raise ValueError("media witness cannot prove the reviewed candidate")
        files.update(row["files"])
        files.update({"evidence/picture-sources.json": row["picture_sources_sha256"],
                      "evidence/render.json": row["render_receipt_sha256"],
                      "evidence/image-calibration.json": row["image_calibration_sha256"],
                      "evidence/u6-decoded-fallback.json": row["incumbent_recovery_sha256"]})
        recovery = read(EVIDENCE / "u6-decoded-fallback.json")
        if recovery["source_sha256"] != row["source_take_sha256"]:
            raise ValueError("the recovered pictures belong to a different source")
        for recovered in recovery["recovered_frames"].values():
            name = str(Path(recovered["path"]).resolve().relative_to(ROOT))
            files[name] = recovered["sha256"]
    for filename, digest in files.items():
        require_file(ROOT / filename, digest)
    return path, files


def dependencies(stage):
    order = tuple(STAGES)
    return {f"evidence/{name}-seal.json": sha(EVIDENCE / f"{name}-seal.json")
            for name in order[:order.index(stage)]}


def seal(stage):
    path, files = witness(stage)
    _, scripts = STAGES[stage]
    code = {name: sha(ROOT / name) for name in scripts}
    scope = None
    earliest = max([path.stat().st_mtime_ns, *((ROOT / name).stat().st_mtime_ns for name in scripts)])
    receipts = sorted(EVIDENCE.glob(f"{stage}-*-scope.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    for receipt in receipts:
        if receipt.stat().st_mtime_ns >= earliest and read(receipt)["rc"] == 0:
            scope = receipt
            break
    if scope is None:
        raise ValueError(f"{stage} has no matching successful scope")
    record = {"stage": stage, "rc": 0, "input_pins_sha256": pins(),
              "dependencies": dependencies(stage), "scripts": code, "files": files,
              "scope": str(scope.relative_to(ROOT)), "scope_sha256": sha(scope)}
    write(EVIDENCE / f"{stage}-seal.json", record)


def ready(stage):
    record = read(EVIDENCE / f"{stage}-seal.json")
    _, files = witness(stage)
    if (record["rc"] != 0 or record["stage"] != stage or record["files"] != files
            or record["input_pins_sha256"] != pins() or record["dependencies"] != dependencies(stage)
            or record["scripts"] != {name: sha(ROOT / name) for name in STAGES[stage][1]}):
        raise ValueError(f"stale stage seal {stage}")
    require_file(ROOT / record["scope"], record["scope_sha256"])
    if read(ROOT / record["scope"])["rc"] != 0:
        raise ValueError(f"failed scope attached to {stage}")


def fixtures():
    """Exercise the discriminator while waiting for an admitted Blender scope."""
    from math import sin, pi
    # Deliberately separate only the two quantities in the named contrasts.
    rows = {}
    for mode in ("incumbent", "candidate", *CONTROLS):
        result = {}
        for f in range(148, 216):
            u = min(1., (f-148)/24)
            advance = u if mode == "coast" else 2*u-u*u
            rise = min(1., max(0., (f-(162 if mode == "early-wrist" else 178))/16))
            if mode == "incumbent":
                rise = min(1., max(0., (f-174)/19))
            lead = (f-177)*5 if f >= 177 else 0
            settle = f-179 if mode == "incumbent" else .1*sin(f*pi/20)
            wrist = [float(f)-205, 206.-f]
            result[str(f)] = {"root_fixed_px": [advance*100, 0.],
                              "chest_fixed_px": [0., settle],
                              "wrist_to_shoulder_height_mm": rise*250,
                              "shoulder_to_chest_crop_px": [lead, 0.],
                              "wrist_to_play_crop_px": wrist, "wrist_to_play_contact_view_px": wrist,
                              "in_crop": {"wrist": f >= 203, "shoulder": True}}
        rows[mode] = result
    return rows["incumbent"], rows["candidate"], {mode: rows[mode] for mode in CONTROLS}


def check(mode):
    if mode not in ("positive", "negative"):
        write(EVIDENCE / "check-invalid.json", {"rc": 2, "reason": "expected positive or negative"})
        return 2
    timing_file = EVIDENCE / "timing.json"
    evaluated = (EVIDENCE / "scene-check.json").is_file()
    if not timing_file.is_file() and (evaluated or (EVIDENCE / "measure-seal.json").exists()):
        raise ValueError("the completed scene gate lost its timing witness")
    if timing_file.exists():
        data = read(timing_file)
        incumbent, candidate, controls = (data[key] for key in ("incumbent", "candidate", "controls"))
        policy = calibrate(incumbent, controls)
        if policy != read(EVIDENCE / "timing-calibration.json"):
            raise ValueError("measured timing calibration changed")
        lane = "SCENE_MEASURED" if evaluated else "TIMING_MEASURED"
        if (EVIDENCE / "measure-seal.json").exists():
            ready("measure")
        if (EVIDENCE / "package-seal.json").exists():
            for stage in STAGES:
                ready(stage)
            lane = "PASS_TECHNICAL"
    else:
        if audit() != 0:
            raise ValueError("static scan failed")
        incumbent, candidate, controls = fixtures()
        policy = calibrate(incumbent, controls)
        lane = "HARNESS_READY"
    control_failures = {name: failures(rows, policy) for name, rows in controls.items()}
    violations = delivery_failures(candidate, policy)
    if lane == "HARNESS_READY":
        violations = failures(candidate, policy)
    if mode == "positive":
        rc = int(bool(violations) or control_failures != EXPECTED)
    else:
        rc = 1 if control_failures == EXPECTED else 0
    write(EVIDENCE / f"check-{mode}.json", {"rc": rc, "status": lane, "candidate_failures": violations,
          "control_failures": control_failures,
          "basis": str(timing_file.relative_to(ROOT)) if timing_file.exists() else "synthetic gate fixture"})
    print(f"{mode}: {lane}; candidate={violations}; controls={control_failures}", flush=True)
    return rc


def main():
    EVIDENCE.mkdir(exist_ok=True)
    command, *args = sys.argv[1:]
    try:
        if command == "pin" and not args:
            pins()
        elif command in ("ready", "seal") and len(args) == 1 and args[0] in STAGES:
            (ready if command == "ready" else seal)(args[0])
        elif command == "check":
            pins()
            return check(args[0] if len(args) == 1 else "")
        else:
            return 2
    except (OSError, ValueError, KeyError, TypeError, StopIteration, ZeroDivisionError) as error:
        print(f"{command}: {error}", file=sys.stderr)
        if command == "check":
            write(EVIDENCE / "check-error.json", {"rc": 2, "reason": str(error)})
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
