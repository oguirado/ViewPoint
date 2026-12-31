"""Verify stage seals and expose the RP4 positive, negative and invalid gates."""
import sys

from common import BASE, EVIDENCE, FILES, GLB, ROOT, RUNTIME, TAKE, U5, foley_contract, input_pins, read, sha, verify_inherited, write

STAGES = ("build", "scene-check", "render", "package")
SCRIPTS = {
    "build": ("common.py", "assets.py", "bone_map.py", "bones.py", "retarget.py", "stride.py"),
    "scene-check": ("verify_scene.py",),
    "render": ("render.py",),
    "package": ("media.py",),
}


def phase_files(stage):
    if stage == "build":
        return [TAKE, ROOT / "BONEMAP.json", EVIDENCE / "build.json",
                *(RUNTIME / name for name in ("slide.blend", "frozen.blend", "frozen-incumbent.blend"))]
    if stage == "scene-check":
        return [EVIDENCE / name for name in ("scene-check.json", "calibration.json")]
    if stage == "render":
        record = read(EVIDENCE / "render.json")
        return [EVIDENCE / "render.json",
                *(ROOT / path for name in ("candidate_frames", "control_frames")
                  for row in record[name] for path in row["files"])]
    return [ROOT / file for file in FILES if file not in ("take.blend", "BONEMAP.json")] + [
            EVIDENCE / "media.json", EVIDENCE / "picture-sources.json"]


def stage_seal(stage):
    prior = STAGES.index(stage)
    dependencies = ([BASE, GLB, EVIDENCE / "input-pins.json", EVIDENCE / "ual-action.json", EVIDENCE / "rest-map.json", EVIDENCE / "foley-fit-inputs.json"] if not prior else
                    [EVIDENCE / f"{STAGES[prior - 1]}-seal.json"])
    return {"stage": stage, "dependencies": {
                str(p): sha(p) for p in (ROOT / "scope.py", *(ROOT / s for s in SCRIPTS[stage]), *dependencies)},
            "files": {str(p.relative_to(ROOT)): sha(p) for p in phase_files(stage)}}


def admission(stage):
    paths = sorted(EVIDENCE.glob(f"{stage}-*-scope.json"), key=lambda p: int(p.name.split("-")[-2]))
    if not paths or read(paths[-1]).get("rc") != 0:
        raise ValueError(f"{stage} lacks a successful scope receipt")
    return {"path": str(paths[-1].relative_to(ROOT)), "sha256": sha(paths[-1])}


def seal(stage):
    write(EVIDENCE / f"{stage}-seal.json", stage_seal(stage) | {"scope_receipt": admission(stage)})


def ready(stage):
    receipt = read(EVIDENCE / f"{stage}-seal.json")
    scope_path = ROOT / receipt["scope_receipt"]["path"]
    return (sha(scope_path) == receipt["scope_receipt"]["sha256"] and read(scope_path)["rc"] == 0
            and receipt == stage_seal(stage) | {"scope_receipt": receipt["scope_receipt"]})


def gate(mode):
    verify_inherited()
    if read(EVIDENCE / "input-pins.json") != input_pins():
        raise ValueError("input pins changed")
    for stage in STAGES if mode == "positive" else STAGES[:2]:
        if not ready(stage):
            raise ValueError(f"unverified {stage} seal")
    row = read(EVIDENCE / "scene-check.json")
    if row["candidate_sha256"] != sha(TAKE):
        raise ValueError("scene checks belong to another take")
    if mode == "negative":
        cases = row["controls"]
        if (cases["planted_sole_slide"]["failures"] != ["support_slide"]
                or cases["frozen_upper_body"]["failures"] != ["hero_view_motion"]
                or any(not item["independent"] for item in cases.values())):
            raise ValueError("a negative lacked its intended isolated rejection")
        write(EVIDENCE / "check-negative.json", {"rc": 1, "candidate_sha256": sha(TAKE), "controls": cases})
        return 1
    media = read(EVIDENCE / "media.json")
    if (row["failures"] or media["rc"] != 0 or media["candidate_scene_sha256"] != sha(TAKE)
            or media["source_take_sha256"] != sha(U5 / "take.mp4")
            or any(sha(ROOT / path) != digest for path, digest in media["files"].items())):
        raise ValueError("positive evidence does not bind to the delivery")
    write(EVIDENCE / "check-positive.json", {"rc": 0, "candidate_sha256": sha(TAKE),
          "scene_check_sha256": sha(EVIDENCE / "scene-check.json"), "media_sha256": sha(EVIDENCE / "media.json")})
    return 0


def main(args):
    try:
        if args == ["pin"]:
            verify_inherited()
            pins = input_pins()
            path = EVIDENCE / "input-pins.json"
            if not path.exists() or read(path) != pins:
                write(path, pins)
            fit = foley_contract()
            path = EVIDENCE / "foley-fit-inputs.json"
            if not path.exists() or read(path) != fit:
                write(path, fit)
            return 0
        if len(args) == 2 and args[0] == "ready" and args[1] in STAGES:
            try:
                return 0 if ready(args[1]) else 2
            except FileNotFoundError:
                return 2
        if len(args) == 2 and args[0] == "seal" and args[1] in STAGES:
            seal(args[1])
            return 0
        if len(args) == 1 and args[0] in ("positive", "negative"):
            return gate(args[0])
        raise ValueError("expected ./check.sh positive or ./check.sh negative")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(exc, file=sys.stderr)
        if args in (["positive"], ["negative"], ["invalid"]):
            write(EVIDENCE / f"check-{args[0]}-error.json", {"rc": 2, "reason": str(exc)})
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
