#!/usr/bin/env python3
"""Check that the independent pose result is pinned to the delivered rig."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
BASELINE = ROOT.parent / "hero-take/evidence/round3/current-rig"
ORACLE = ROOT.parent / "pose-oracle"
BASELINE_RIG = "37f5a06ca2c29f62813be368ae39279027a5376b1c8db5707e43c823e7a9756d"
REJECTION_CLASSES = {"floor_penetration", "interpenetration", "joint_gap_visible", "joint_stop_exceeded",
                     "seam_see_through", "socket_exposed", "sole_contact_insufficient"}
FORBIDDEN = {"seam_see_through", "socket_exposed"}


def read(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def insist(condition, reason):
    if not condition:
        raise ValueError(reason)


def verified_comparison(path, rig_sha):
    row = read(path)
    insist(row["schema"] == "rp4.pose-oracle.compare.v1" and row["unit"] == "SN-C-ORACLE"
           and row["matched"] is True and row["matched_motion"] is True,
           "independent comparison is not matched")
    insist(row["candidate"]["file_sha256"] == rig_sha, "comparison is for different rig bytes")
    expected = [r["pose_id"] for r in read(ORACLE / "fixtures/selection.json")["poses"]]
    insist(len(expected) == 20 and [pose["pose_id"] for pose in row["poses"]] == expected,
           "registered pose roster changed")
    for role in ("candidate", "incumbent"):
        detail = path.with_name(f"{path.stem}.{role}.json")
        insist(sha(detail) == row["measurement_sha256"][role], "comparison detail digest changed")
        report = read(detail)
        insist(report["asset"]["file_sha256"] == row[role]["file_sha256"]
               and [p["pose_id"] for p in report["poses"]] == expected, "detail binding changed")
        scoped = report["asset_failures"] + report["rest_failures"]
        scoped += [failure for pose in report["poses"] for failure in pose["failures"]]
        insist(set(row[role]["classes"]) == {f["class"] for f in scoped}
               and row[role]["poses_passed"] == sum(p["verdict"] == "PASS" for p in report["poses"]),
               "summary is inconsistent with independent measurements")
    return row


def main():
    mode = sys.argv[1] if len(sys.argv) == 2 else "invalid"
    rerun = ["./check.sh", mode if mode != "invalid" else "positive"]
    try:
        manifest = read(ROOT / "MANIFEST.json")
        filing = manifest["oracle_revision"]
        self_hash = manifest.pop("self_sha256_canonical_json_excluding_this_field")
        encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
        insist(hashlib.sha256(encoded).hexdigest() == self_hash and manifest["unit"] == "SN-C-JOINT",
               "lane manifest identity changed")
        if mode == "negative":
            path = BASELINE / "compare.json"
            insist(sha(path) == filing["before_comparison_sha256"], "baseline receipt digest changed")
            row = verified_comparison(path, BASELINE_RIG)
            verdict = row["candidate"]
            insist(row["comparator"] == "candidate_rejected" and verdict["verdict"] == "REJECT"
                   and verdict["poses_passed"] == 0 and set(verdict["classes"]) == REJECTION_CLASSES,
                   "baseline no longer supplies the intended rejection")
            print(json.dumps({"status": "REJECTED_AS_EXPECTED", "reason": "baseline fails the registered oracle",
                              "candidate_sha256": BASELINE_RIG, "passes": 0, "classes": verdict["classes"],
                              "retry_when": "with the repaired candidate", "next_command": ["./check.sh", "positive"]}))
            return 1
        insist(mode == "positive", "invalid gate mode")
        rig = (ROOT / filing["file"]).resolve()
        report = (ROOT / filing["comparison"]).resolve()
        insist(rig.is_relative_to(ROOT) and report.is_relative_to(ROOT), "delivered files outside the lane")
        rig_sha = sha(rig)
        insist(rig_sha == filing["file_sha256"] and sha(report) == filing["comparison_sha256"],
               "candidate or oracle receipt digest changed")
        row = verified_comparison(report, rig_sha)
        result = row["candidate"]
        passes = result["poses_passed"]
        exterior_failure = sorted(FORBIDDEN.intersection(result["classes"]))
        budget_ok = result["triangle_budget"]["status"] == "PASS"
        closure_ok = result["exterior_closure"]["status"] == "PASS"
        status = "PASS" if passes >= 18 and not exterior_failure and budget_ok and closure_ok else "REJECT"
        response = {"status": status, "candidate_sha256": rig_sha, "poses_passed": passes, "poses_target": 18,
                    "classes": result["classes"], "triangles": result["triangles"],
                    "exterior_closure": result["exterior_closure"], "measurement_tag": "[MEASURED]"}
        if status == "REJECT":
            response.update({"reason": "candidate fails the registered acceptance criteria",
                             "retry_when": "after correcting the assembly and replaying the registered comparison",
                             "next_command": rerun})
        print(json.dumps(response, sort_keys=True))
        return 0 if status == "PASS" else 1
    except (OSError, ValueError, TypeError, KeyError, IndexError) as error:
        print(json.dumps({"reason": str(error), "retry_when": "after restoring the sealed inputs",
                          "next_command": rerun}, sort_keys=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
