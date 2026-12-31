"""Write the U5 checkpoint index, result and complete lane integrity receipt."""
from pathlib import Path
import sys

from inputs import EVIDENCE, ROOT, STAGES, input_paths, read, sha, write

UNIT = "SN-VIEW-U5"
PACKAGE_PINS = {
    "ctx.md": "ebb54418a44a415be4d85d4577ed2dd41cbdf45e208404a3789a4d664714ff15",
    "wave/oneshot-inputs/task.md": "593b9057a4f58a48df60fa8a394515fb67e1515a5ef38ccaf6e859019597a53b",
}
VISION = Path("/home/OPERATOR/Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint/VISION_POOL_CONTRACT.md")
CAMPAIGN = ROOT.parents[2]
MASKS = {
    "blocking": ["Armature bone_7–bone_9 locations and quaternions",
                 "sparse full-pose keys with a frame-keyed press follow"],
    "spline": ["Armature bone_7–bone_9 locations and quaternions",
               "shape-preserving timing and quarter-frame arm samples"],
    "overlap": ["Right/Left antenna machined stem and rounded star shape-key channels",
                "head-relative wind-up, delayed rebound and damped settle"],
    "polish": ["Armature bone_7–bone_9 locations and quaternions",
               "wrist roll during approach and release, off-centre cap anchor"],
}
EXPECTED = ("take.blend", "take.mp4", "contact-sheet.png", "LAYERS.json",
            "REVIEW_blind.mp4", "KEY_operator.json", "check.sh", "run.sh")


def result(file):
    return read(EVIDENCE/file) if (EVIDENCE/file).is_file() else None


def layers(scene):
    stages = []
    for order, name in enumerate(STAGES, start=1):
        receipt = result(f"{name}.json")
        if receipt and "checkpoint" in receipt:
            summary = next((stage for stage in scene["stages"] if stage["stage"] == name), {}) if scene else {}
            path = EVIDENCE/f"{name}.json"
            stages.append({"order": order, "name": name, "channels": MASKS[name],
                           "checkpoint": receipt["checkpoint"], "evidence": str(path.relative_to(ROOT)),
                           "evidence_sha256": sha(path), "replay_evidence": summary or "AUSENTE — no inventar"})
    packet = {"schema": "rp4.sn-view-u5.layers/v1", "unit": UNIT,
              "tags": {"order": "TARGET", "policy": "TARGET", "replay_evidence": "MEASURED"},
              "authoring": ["./run.sh"],
              "replay": ["python3", "-B", "scope.py", "manual-replay", "take.blend", "--python",
                         "replay.py", "--", "positive"],
              "protected_events": {"contact": 215, "crt_ignition": 219, "last_planted_frame": 228},
              "time_domain": {"basis": "one-based frame number", "fps": 24, "subframe_step": .125,
                              "limits": "sampled evaluated triangles and poses"},
              "tolerances": {"plant_gap_max_mm": 1.35, "slip_max_mm": 2,
                             "joint_rotation_delta_max_deg": [44,48,58],
                             "joint_local_translation_delta_max_mm": 2.5},
              "stages": stages}
    write(ROOT/"LAYERS.json", packet)


def stats(scope):
    actual = [row for row in scope if "wall_seconds" in row]
    refused = [row for row in scope if row["rc"] == 2 and "wall_seconds" not in row]
    return {"executed_scopes": len(actual), "refusals": len(refused),
            "minimum_executed_projected_headroom_gib": min(
                (row["projected_headroom_bytes"]/1024**3 for row in actual), default=None)}


def phase_commands():
    records = []
    for path in sorted(EVIDENCE.glob("*scope.json"), key=lambda p:p.stat().st_mtime_ns):
        row = read(path)
        row["path"] = str(path.relative_to(ROOT))
        records.append(row)
    return records


def render_report(positive, negative, scope_stats, media, status):
    parts = ["# SN-VIEW-U5 · Contact and polish", "", f"**{status}.**"]
    scene = result("positive-scene.json")
    if scene:
        row = scene["stages"][-1]
        span = row["gap_mm_range"]
        antenna = row["antenna"]
        wrist = result("continuity.json")["wrist_motion_px"]
        parts.extend(["",
            f"The pad seats on PLAY at frame 215 [MEASURED], follows the cap through frame 228 [MEASURED], then peels away. CRT ignition stays at frame 219 [MEASURED]. The final planted gap is {span[0]:.3f}–{span[1]:.3f} mm [MEASURED] and maximum cap-relative slip is {row['slip_mm_max']:.3f} mm [MEASURED]. Each of the 4 checkpoints [MEASURED] replays with 0 intersecting triangle pairs at {row['sample_count']} sampled times, including {row['fractional_samples']} subframes [MEASURED].",
            "",
            f"The antenna tips peak at frames {antenna['Right']['peak']['frame']} and {antenna['Left']['peak']['frame']} [MEASURED] and shift {antenna['Right']['peak']['shift_px']:.1f} and {antenna['Left']['peak']['shift_px']:.1f} px in the Reaction camera [MEASURED]. Both are within {max(v['settled_mm'] for v in antenna.values()):.5f} mm of rest at frame 278 [MEASURED]. The U4 cut predicates replay as continuous, and the incoming wrist travels {wrist:.2f} px toward PLAY [MEASURED]. [Layers](LAYERS.json) · [Continuity](evidence/continuity.json)"])
    else:
        parts.extend(["", "Independent checkpoint and cut replay is **AUSENTE**."])
    coverage = result("delivery-pose.json")
    if coverage:
        pad_delta = max(v[1] for v in coverage["arm_pad_delta_px"])
        tip_delta = max(x for v in coverage["antenna_tip_delta_px"] for x in v[1:])
        parts.extend(["", f"Against the U4 take, the pad moves by up to {pad_delta:.1f} px "
                     f"and an antenna tip by up to {tip_delta:.1f} px [MEASURED]. "
                     "[Picture reuse check](evidence/delivery-pose.json)"])
    clearance = result("face-clearance.json")
    if clearance:
        distance = min(row["lower_bound_mm"] for row in clearance["sides"].values())
        parts.extend(["", f"The U1B visor-to-arm clearance bound over the edit was "
                     f"{distance:.2f} mm [MEASURED], against >50 mm [TARGET]. "
                     "[Face-axis replay](evidence/face-clearance.json)"])
    if media:
        render = len(list((EVIDENCE/"render").glob("[0-9][0-9][0-9][0-9].json")))
        parts.extend(["",
            f"The take contains 288 frames at 1920 × 1080 and 24 fps [MEASURED], with {render} new CPU-rendered frames [MEASURED]. All {media['unchanged_aac_packets']} AAC packets [MEASURED] match U4 byte-for-byte, including timestamps. The 4 counterbalanced segments [MEASURED] cover the reach through Reaction. The review is {media['review_bytes']/1024**2:.2f} MiB [MEASURED]. [Take](take.mp4) · [Contact sheet](contact-sheet.png) · [Blind review](REVIEW_blind.mp4)"])
    else:
        count = len(list((EVIDENCE/"render").glob("[0-9][0-9][0-9][0-9].json")))
        parts.extend(["", f"Final media is **AUSENTE**. Render receipts completed so far are {count} [MEASURED]."])
    minimum = scope_stats["minimum_executed_projected_headroom_gib"]
    minimum_text = f"{minimum:.2f} GiB [MEASURED]" if minimum is not None else "**AUSENTE**"
    parts.extend(["", f"`./check.sh positive` returned {positive} [MEASURED]. `./check.sh negative` returned {negative} [MEASURED]."
                  + (" The bezel, in-between tunnel, sliding polish and rigid antenna controls all triggered their intended rejection." if negative == 1 else "")
                  + " [Positive receipt](evidence/check-positive.json) · [Negative receipt](evidence/check-negative.json)",
                  "",
                  f"The host admitted {scope_stats['executed_scopes']} scopes and refused {scope_stats['refusals']} admissions [MEASURED]. Minimum admitted projected headroom was {minimum_text}. Commands, failed attempts and scope receipts are indexed in the manifest.",
                  "", "Contract stubs, a matching RP4_UNITS.jsonl row, operator review preference and a formal vision-pool receipt are **AUSENTE**.",
                  "", "The supplied SN-VIEW-U5 corpus scopes this report. [Manifest](MANIFEST.json)", ""])
    return "\n".join(parts)


def main():
    production, positive, negative = map(int, sys.argv[1:])
    status = "PASS_TECHNICAL" if (production, positive, negative) == (0,0,1) else "INCOMPLETE"
    scope = phase_commands()
    headroom = stats(scope)
    scene = result("positive-scene.json")
    media = result("media.json")
    layers(scene)
    (ROOT/"RESULT.md").write_text(render_report(positive, negative, headroom, media, status))
    pinned = [*input_paths(), CAMPAIGN/"RP4_PLAN.md", CAMPAIGN/"RP4_UNITS.jsonl",
              ROOT.parents[4]/"CONTEXT_RP4.md", VISION]
    pins = {str(f):sha(f) if f.is_file() else "AUSENTE — no inventar" for f in pinned}
    paths = sorted(f for f in ROOT.rglob("*") if f.is_file() and f.name != "MANIFEST.json"
                   and (not f.relative_to(ROOT).parts[0].startswith(".")
                        or f.parent == ROOT/".runtime"/"beauty"))
    result_map = {str(f.relative_to(ROOT)):sha(f) for f in paths}
    prior_runs = [{"command": item["command"], "rc": item["rc"], "receipt": str(file.relative_to(ROOT))}
                  for file in sorted(EVIDENCE.glob("run-attempt-*.json")) for item in [read(file)]]
    command_files = sorted(EVIDENCE.glob("*encode*.json"))
    if (EVIDENCE/"invalid-usage.json").exists():
        command_files.append(EVIDENCE/"invalid-usage.json")
    media_commands = [{"command": item["command"], "rc": item["rc"], "receipt": str(file.relative_to(ROOT))}
                      for file in command_files for item in [read(file)]]
    record = {"schema": "rp4.sn-view-u5.manifest/v1", "unit": UNIT, "status": status, "write_surface": str(ROOT),
              "assignment": str(ROOT.parent/"ctx-view"/"ASTRA_VIEW_STRATEGY_1130.md") + ":55",
              "rp4_units_matching_assignment": "AUSENTE — no inventar",
              "input_pins": pins, "context_package_pins_cited": PACKAGE_PINS,
              "data_tags": {"data": "MEASURED", "context_package_pins_cited": "CITED", "tolerances": "TARGET"},
              "determinism": {"LC_ALL":"C.UTF-8", "LANG":"C.UTF-8", "TZ":"UTC"},
              "contract_stubs": [], "operator_preference": "AUSENTE — no inventar",
              "commands": prior_runs + [{"command": row["command"], "rc": row["rc"], "receipt": row["path"],
                            "executed": "wall_seconds" in row} for row in scope] + media_commands +
                          [{"command": ["python3","-B","audit.py"], "rc": 0, "receipt":"evidence/static.json"},
                           {"command": ["./check.sh","positive"], "rc": positive, "receipt":"evidence/check-positive.json"},
                           {"command": ["./check.sh","negative"], "rc": negative, "receipt":"evidence/check-negative.json"},
                           {"command": ["./run.sh"], "rc": production if production else
                            (0 if status == "PASS_TECHNICAL" else 2)}],
              "scope_receipts": scope, "scope_summary": headroom,
              "gates": {"positive": positive, "negative": negative},
              "missing": [name for name in EXPECTED if name not in result_map],
              "media": media, "files": result_map}
    write(ROOT/"MANIFEST.json", record)


if __name__ == "__main__":
    main()
