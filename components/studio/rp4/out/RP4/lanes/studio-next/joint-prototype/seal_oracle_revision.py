#!/usr/bin/env python3
"""Seal the inspected rig attempts and replayable gate results."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

from oracle_gate import BASELINE, BASELINE_RIG, ROOT, read, sha, verified_comparison

WORK = ROOT / "evidence/oracle-repair"
MANIFEST = ROOT / "MANIFEST.json"
ORIGINAL = WORK / "prior-manifest.json"
SELF = "self_sha256_canonical_json_excluding_this_field"
TICK = chr(96)


def code(value):
    return TICK + str(value) + TICK


def write(path, obj):
    temp = path.with_name(f".{path.name}.pending")
    temp.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")
    temp.replace(path)


def relative(path):
    return str(Path(path).resolve().relative_to(ROOT))


def pin(path):
    return {"path": relative(path), "sha256": sha(path), "bytes": path.stat().st_size}


def main():
    revision = sys.argv[1]
    rig = WORK / f"candidate-{revision}.blend"
    report = WORK / revision / "compare.json"
    comparison = verified_comparison(report, sha(rig))
    verdict = comparison["candidate"]
    assembly = read(rig.with_suffix(".assembly.json"))
    classes = set(verdict["classes"])
    accepted = (verdict["poses_passed"] >= 18 and not {"seam_see_through", "socket_exposed"} & classes
                and verdict["triangle_budget"]["status"] == verdict["exterior_closure"]["status"] == "PASS")
    if sha(rig) != verdict["file_sha256"]:
        raise RuntimeError("selected candidate digest differs")
    manifest = read(ORIGINAL)
    baseline = BASELINE / "compare.json"
    original_comparison = read(baseline)
    if original_comparison["candidate"]["file_sha256"] != BASELINE_RIG:
        raise RuntimeError("baseline comparison identity differs")
    admission = read(report.parent / "command.json")["admission_sample_before_launch"]
    passes = verdict["poses_passed"]
    pose_count = len(comparison["poses"])
    report_title = "PASS" if accepted else "REJECT"
    result = [
        "# SN-C-JOINT · GemDroid independent pose comparison",
        "",
        f"**{report_title}.** The independent oracle passed **{passes}/{pose_count} [MEASURED]** "
        f"of the registered poses. Acceptance requires **18/{pose_count} [TARGET]** and zero "
        f"occurrences of {code('socket_exposed')} or {code('seam_see_through')} [TARGET]. "
        f"Production is {code('WITHHELD')}.",
        "",
        "| Evidence | Result |",
        "|---|---|",
        f'| Baseline | {code(BASELINE_RIG)}. {code(original_comparison["comparator"])}, '
        f'{original_comparison["candidate"]["poses_passed"]}/{pose_count} passed [MEASURED]. '
        "[Comparison](../hero-take/evidence/round3/current-rig/compare.json) |",
        f'| Revised rig | {code(verdict["file_sha256"])}. {code(comparison["comparator"])}, '
        f'{verdict["triangles"]:,} triangles [MEASURED]. [Blend]({relative(rig)}) |',
        f'| Independent comparison | Matched inputs and motion. {comparison["seconds"]:.3f} s and '
        f'{admission["projected_headroom_bytes"]/2**30:.2f} GiB projected RAM headroom [MEASURED]. '
        f'[Comparison]({relative(report)}) · [Command]({relative(report.parent / "command.json")}) |',
        "| Remaining oracle classes | " + (", ".join(map(code, sorted(classes))) or "None") + " |",
    ]
    for mode in ("positive", "negative", "invalid"):
        path = WORK / f"check-{mode}.rc"
        if path.exists():
            result.append(f'| Lane gate, {mode} | rc {path.read_text().strip()} [MEASURED]. |')
    def failure_counts(path):
        return Counter(failure["class"] for pose in read(path)["poses"] for failure in pose["failures"])

    before = failure_counts(BASELINE / "compare.candidate.json")
    after = failure_counts(report.with_name("compare.candidate.json"))
    changed = ("joint_stop_exceeded", "joint_gap_visible", "interpenetration", "socket_exposed", "seam_see_through")
    result += ["", "Pose-level failure counts [MEASURED] changed from baseline to revision by " +
               ", ".join(f"{code(name)} {before[name]} → {after[name]}" for name in changed) + "."]
    pending = [p for p in sorted(WORK.glob("candidate-v*.blend"))
               if not (WORK / p.stem.removeprefix("candidate-") / "compare.json").exists()]
    if pending:
        latest = pending[-1]
        tag = latest.stem.removeprefix("candidate-")
        result += ["", f"Latest built candidate {code(sha(latest))} has an independent full-roster verdict "
                   f"of AUSENTE. [Blend]({relative(latest)})"]
        bake_log = WORK / f"build-{tag}-16g.log"
        if bake_log.exists():
            baked = [line for line in bake_log.read_text().splitlines() if line.startswith("TRIANGLES baked ")]
            if baked:
                result[-1] += f" · {int(baked[-1].split()[-1]):,} baked triangles [MEASURED]."
        admission_log = WORK / tag / "admission.jsonl"
        if admission_log.exists():
            result[-1] += f" · [RAM admission journal]({relative(admission_log)})"
    if not accepted:
        result += ["", "The previously accepted technical prototype remains at " + code("GemDroid-template.blend") + "."]
    result += ["", "The fit recomputes bearing centres from their pinned pivots, sizes the mechanical mouth "
               "to the registered commands and archived SET motion, and mills rigid part clearance "
               "envelopes. The oracle executable, thresholds, camera registration and pose roster "
               "are byte-pinned to the baseline comparison."]
    if "rest_floor_tread_adjustment_m" in assembly["sole_suspension"]["R"]:
        soles = [f"{side} {row['rest_floor_tread_adjustment_m']*1000:+.3f} mm"
                 for side, row in sorted(assembly["sole_suspension"].items())]
        result += ["", "Rest tread floor corrections [MEASURED] were " + ", ".join(soles) + "."]
    author_admission = WORK / f"build-{revision}-16g.admission.json"
    if author_admission.exists():
        adm = read(author_admission)
        result += ["", f"The voxel authoring scope used a {adm['scope_max_bytes']/2**30:.0f} GiB memory ceiling "
                   f"[TARGET] with {adm['projected_headroom_bytes']/2**30:.2f} GiB projected headroom [MEASURED]."]
    result += ["", "Out-of-roster qualification and production promotion are AUSENTE.",
               "", "[Assembly metadata](" + relative(rig.with_suffix(".assembly.json")) +
               ") · [Manifest](MANIFEST.json) · [Gate](check.sh)"]
    (ROOT / "RESULT.md").write_text("\n".join(result) + "\n")
    included = {entry["path"]: entry for entry in manifest["files"]}
    added = [ROOT / name for name in ("assembly.py", "assembly_revision.py", "compare_oracle.py", "oracle_gate.py",
                                     "seal_oracle_revision.py", "waist_bearing.py", "closed_surface.py",
                                     "fork_repair.py", "geodesic_race.py", "RESULT.md", "check.sh")]
    for path in WORK.rglob("*"):
        if not path.is_file() or any(part.startswith(".") or part == "runtime"
                                     for part in path.relative_to(WORK).parts):
            continue
        if path.name == "admission.jsonl" and not any((path.parent / done).exists()
                                                      for done in ("command.json", "superseded.json")):
            continue
        if path.name == "fit-v6-wait.admission.jsonl" and not (WORK / "fit-v6.json").exists():
            continue
        added.append(path)
    for path in added:
        included[relative(path)] = pin(path)
    manifest["files"] = [included[name] for name in sorted(included)]
    manifest["oracle_revision"] = {"status": report_title, "file": relative(rig), "file_sha256": verdict["file_sha256"],
                                   "comparison": relative(report), "comparison_sha256": sha(report),
                                   "before_comparison_sha256": sha(baseline), "headroom": admission,
                                   "before_candidate_sha256": BASELINE_RIG,
                                   "poses_passed": passes, "pose_count": pose_count, "classes": sorted(classes)}
    manifest["oracle_revision"]["inputs"] = read(report.parent / "command.json")["inputs"]
    manifest["oracle_revision"]["context_package"] = [
        {"path": "ctx.md", "bytes": 3446,
         "sha256": "c8dea219a05322dc1bef977bcfd3c3a03ff4cf6e418eb3fe901475d3c57fce99", "tag": "[CITED]"},
        {"path": "wave/oneshot-inputs/task.md", "bytes": 1832,
         "sha256": "f1c5c14de3d0fef229c8c78057260783040a4a3ea1d6ff003cabd0f4356dd493",
         "tag": "[CITED]"},
    ]
    manifest["oracle_revision"]["resolver"] = {"cierre": "vacio", "clave": "n1:644c6c746dfac636"}
    manifest["oracle_revision"]["candidates"] = []
    for candidate in sorted(WORK.glob("candidate-v*.blend")):
        candidate_report = WORK / candidate.stem.removeprefix("candidate-") / "compare.json"
        measured = candidate_report.exists()
        manifest["oracle_revision"]["candidates"].append({
            **pin(candidate),
            "assembly": relative(candidate.with_suffix(".assembly.json")),
            "comparison": relative(candidate_report) if measured else "AUSENTE",
            "independent_verdict": read(candidate_report)["candidate"]["verdict"] if measured else "AUSENTE",
        })
    commands = {}
    for path in sorted(WORK.glob("v*/command.json")):
        receipt = read(path)
        commands[path.parent.name] = {"argv": receipt["replay_argv"], "rc": receipt["rc"],
                                      "receipt": relative(path)}
    for path in sorted(WORK.glob("v*/superseded.json")):
        tag = path.parent.name
        commands[tag] = {"argv": [sys.executable, "-IB", str(ROOT / "compare_oracle.py"),
                                   str(WORK / f"candidate-{tag}.blend"), str(path.parent)],
                         "rc": read(path)["rc"], "receipt": relative(path)}
    for mode in ("positive", "negative", "invalid"):
        rc = WORK / f"check-{mode}.rc"
        if rc.exists():
            commands[f"check-{mode}"] = {"argv": ["./check.sh", mode], "rc": int(rc.read_text())}
    build_commands = WORK / "build-commands.json"
    if build_commands.exists():
        commands.update(read(build_commands))
    manifest["oracle_revision"]["commands"] = commands
    manifest["verdicts"]["independent_pose"] = report_title
    manifest.pop(SELF, None)
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    manifest[SELF] = hashlib.sha256(canonical).hexdigest()
    write(MANIFEST, manifest)


if __name__ == "__main__":
    main()
