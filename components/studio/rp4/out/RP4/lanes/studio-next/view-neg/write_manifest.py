"""Inventory the lane, pinned inputs and observed command results."""
from common import ROOT, SCENE, SOURCE, VIEW, digest, read_json, write_json

REA = ROOT.parents[5] / "rea/out/vision-sdk-1130"
SHARED = ROOT.home() / "Música/ORQUESTADOR_WAVEMIND_PROYECTOS/shared/viewpoint"


def main():
    target = ROOT / "MANIFEST.json"
    evidence = ROOT / "evidence"
    inputs = [SCENE, VIEW, VIEW.parent / "VIEW.md", VIEW.parent / "MANIFEST.json",
              VIEW.parent / "snapshots.jsonl", ROOT.parents[2] / "RP4_PLAN.md",
              ROOT.parents[4] / "w_visible/goal_view_neg.md",
              *[SOURCE / name for name in ("check.py", "scene_gate.py", "face_axis.py",
                                           "scene_adapter.py", "rig_contract.py", "rest-frame.json",
                                           "MANIFEST.json", "take.mp4", "render_take.py", "scope.py",
                                           "evidence/render-frames.jsonl")],
              *[REA / name for name in ("VISION_SDK_CONTRACT.md", "UNITS_VISION_SDK.md")],
              SHARED / "REA_REVIEW_CONTRACT.md"]
    commands = []
    for path in sorted(evidence.glob("*-scope.json"), key=lambda path: path.stat().st_mtime_ns):
        trace = read_json(path)
        commands.append({"command": trace["command"], "rc": trace["rc"], "started": "wall_seconds" in trace,
                         "receipt": path.relative_to(ROOT).as_posix(),
                         "projected_headroom_bytes": trace["projected_headroom_bytes"]})
    assembly = evidence / "assemble.json"
    assembled = read_json(assembly)
    commands.append({"command": assembled["command"], "rc": assembled["rc"], "replay_rc": assembled["replay_rc"],
                     "receipt": assembly.relative_to(ROOT).as_posix()})
    gate = {}
    for name in ("positive", "negative"):
        for suffix in ("-before", ""):
            path = evidence / f"check-{name}{suffix}.json"
            run = read_json(path)
            commands.append({"command": ["./check.sh", name], "rc": run["rc"], "status": run["status"],
                             "receipt": path.relative_to(ROOT).as_posix()})
        gate[name] = run
    for command, filename in ((["python3", "-B", "retain.py"], "retained.log"),
                              (["python3", "-B", "-"], "component-controls.json"),
                              (["python3", "-B", "-"], "fix-controls.json")):
        path = evidence / filename
        run = read_json(path)
        commands.append({"command": command, "rc": run.get("rc"), "status": run["status"],
                         "receipt": path.relative_to(ROOT).as_posix()})
    result = all((ROOT / variant / "input-manifest.json").exists() for variant in (
        "positive", "visor_rotated_toward_arm", "asymmetric_eye_centres"))
    controls = gate["negative"].get("controls", {})
    accepted = (result and assembled["rc"] == 0
                and (gate["positive"]["rc"], gate["positive"]["status"]) == (0, "PASS")
                and (gate["negative"]["rc"], gate["negative"]["status"]) == (1, "NEGATIVES_REJECTED")
                and {name: (row["check"], row["status"]) for name, row in controls.items()}
                == {"wrong_defect": ("occurrence.defect_binding", "REJECT"),
                    "mismatched_camera": ("occurrence.camera_binding", "REJECT")})
    admissions = [item for item in commands if "started" in item]
    blocked = admissions and all(not item["started"] for item in admissions)
    status = "PASS" if accepted else "BLOCKED_RAM_ADMISSION" if blocked else "UNVERIFIED"
    write_json(target, {
        "schema": "rp4.sn-view-neg.manifest/v1", "unit": "SN-VIEW-NEG", "consumer": "REA Vision SDK U07 / U11 M1",
        "status": status,
        "input_pins": {str(path): digest(path) if path.is_file() else None for path in inputs},
        "source_package_cited": {
            "ctx.md": "3f9ef40c9f5a03747462e511483dfeda3798156b0c0f0cbe7d09a87f6a8d4b44",
            "wave/oneshot-inputs/task.md": "4849023d277ac4a907f4910f610b55bbe504ab7a88125290a08898b9d348ad48",
        },
        "previous_task_sha256": "f583b31ef7a4279023ae78039fa9411774c993eee4d68e1f8a0eb8953a8c4beb",
        "commands": commands,
        "rea_input_manifests": {variant: digest(path) if path.is_file() else None
                                 for variant in ("positive", "visor_rotated_toward_arm", "asymmetric_eye_centres")
                                 for path in (ROOT / variant / "input-manifest.json",)},
        "files": {path.relative_to(ROOT).as_posix(): digest(path)
                  for path in sorted(ROOT.rglob("*")) if path != target and path.is_file()},
    })


if __name__ == "__main__":
    main()
