"""Validate replay receipts against the delivered checkpoints and media."""
import subprocess
import sys

from inputs import EVIDENCE, ROOT, STAGES, U1B, U4, read, sha, verify_u4, write
import media

CONTROLS = {"bezel_instead_of_cap", "between_key_tunnel", "sliding_polish", "rigid_antenna"}


def positive_scene():
    row = read(EVIDENCE/"positive-scene.json")
    if row["rc"] != 0 or row["reference_sha256"] != sha(EVIDENCE/"reference.json"):
        raise ValueError("positive scene replay receipt is stale")
    if row["continuity_sha256"] != sha(EVIDENCE/"continuity.json"):
        raise ValueError("U4 continuity receipt is stale")
    cuts = read(EVIDENCE/"continuity.json")
    if cuts["failures"] or cuts["derived"] != verify_u4()["derived"]:
        raise ValueError("U4 continuity predicates")
    if tuple(stage["stage"] for stage in row["stages"]) != STAGES:
        raise ValueError("missing ordered replay checkpoint")
    markers = sorted(verify_u4()["markers"])
    for stage in row["stages"]:
        cp = stage["checkpoint"]
        path = (ROOT / cp["path"]).resolve()
        source = read(EVIDENCE/f"{stage['stage']}.json")
        if (ROOT not in path.parents or stage["failures"] or cp != source["checkpoint"]
                or stage["ignition"] != 219 or sorted(stage["markers"]) != markers
                or stage["plant_integer_frames"] != list(range(215,229))
                or stage["triangle_overlap_pairs"] != 0 or stage["slip_mm_max"] > 2
                or stage["fractional_samples"] < 100 or sha(path) != cp["sha256"]):
            raise ValueError(f"{stage['stage']}: invalid checkpoint evidence")
    return row


def negative_scene():
    row = read(EVIDENCE/"negative-scene.json")
    if (row["rc"] != 1 or row["missing_rejections"]
            or row["checkpoint_sha256"] != sha(ROOT/"take.blend")
            or row["reference_sha256"] != sha(EVIDENCE/"reference.json")
            or set(row["cases"]) != CONTROLS
            or not all(case["observed_rejection"] for case in row["cases"].values())):
        raise ValueError("one or more negative controls failed to discriminate")
    return row


def delivery_pose():
    row = read(EVIDENCE/"delivery-pose.json")
    if (row["rc"] != 0 or row["source_sha256"] != sha(U4/"take.blend")
            or row["take_sha256"] != sha(ROOT/"take.blend")
            or row["max_unchanged_arm_matrix_delta"] > 1e-5
            or row["max_unchanged_antenna_delta_m"] > 1e-5):
        raise ValueError("pose diverged outside the new picture ranges")


def face_clearance():
    row = read(EVIDENCE/"face-clearance.json")
    if (row["rc"] != 0 or row["checkpoint_sha256"] != sha(ROOT/"take.blend")
            or row["source_contract_sha256"] != sha(U1B/"face_axis.py")
            or row["samples"] != 109 or set(row["sides"]) != {"Left", "Right"}
            or any(side["lower_bound_mm"] <= 50 for side in row["sides"].values())):
        raise ValueError("U1B visor-arm clearance is unresolved")


def frozen_media():
    receipt = read(EVIDENCE/"media.json")
    current = {name: sha(ROOT/name) for name in receipt["phase_receipts"]}
    if current != receipt["phase_receipts"]:
        raise ValueError("media hash mismatch")
    if receipt["picture_sources_sha256"] != sha(EVIDENCE/"picture-sources.json"):
        raise ValueError("media picture lineage receipt changed")
    return receipt


def ready(which):
    predicates = {"positive":positive_scene, "negative":negative_scene, "render":media.frame_sources,
                  "package":frozen_media, "pose-coverage":delivery_pose, "face-clearance":face_clearance}
    if which == "build":
        for stage in STAGES:
            r = read(EVIDENCE / f"{stage}.json")
            cp = r["checkpoint"]
            if r["failures"] or cp["sha256"] != sha(ROOT/cp["path"]):
                raise ValueError(f"{stage} is incomplete")
    else:
        predicates[which]()


def main():
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "ready":
        try:
            ready(args[1])
            return 0
        except (ValueError, KeyError, OSError):
            return 1
    if len(args) != 1 or args[0] not in ("positive", "negative"):
        print("usage: ./check.sh positive|negative", file=sys.stderr)
        return 2
    mode, = args
    report = EVIDENCE / f"check-{mode}.json"
    try:
        verify_u4()
        if mode == "positive":
            scene = positive_scene()
            delivery_pose()
            face_clearance()
            historical = frozen_media()
            current = media.verify()
            if any(current[k] != historical[k] for k in current):
                raise ValueError("media replay differs from production")
            row = {"rc": 0, "verdict": "PASS_TECHNICAL",
                   "scene_receipt": "evidence/positive-scene.json", "layers": len(scene["stages"]),
                   "pose_coverage_receipt": "evidence/delivery-pose.json",
                   "face_clearance_receipt": "evidence/face-clearance.json",
                   "media": historical}
        else:
            contrast = negative_scene()
            row = {"rc": 1, "verdict": "REJECTED_AS_INTENDED", "scene_receipt": "evidence/negative-scene.json",
                   "controls": {name: case["failures"] for name,case in contrast["cases"].items()}}
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        row = {"rc": 2, "verdict": "HARNESS_ERROR", "reason": str(error)}
    write(report, row)
    print(f"{mode}: {row['verdict']} (rc {row['rc']})")
    return row["rc"]


if __name__ == "__main__":
    sys.exit(main())
