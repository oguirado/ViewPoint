"""Inventory the delivered files and hash the source and command receipts."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from pose_oracle import common  # noqa: E402
from prepare import JOINT, RIG, TAKE  # noqa: E402

INPUTS = [
    ROOT.parent / "ctx-1127c/STRATEGY_1127C.md",
    ROOT.parents[1] / "NIGHT-CTX-1127/STRATEGY_1127B.md",
    ROOT.parents[1] / "REV-studio-next/pose-oracle/review.json",
    ROOT.parents[1] / "E2E-VISION/BLIND.md",
    ROOT.parents[1] / "E2E-VISION/RUBRIC.md",
    ROOT.parent / "incumbent/FAILURE_INDEX.json",
    ROOT.parent / "incumbent/frozen/sources/out/RP4/lanes/E2E-SET/SET.json",
    ROOT.parent / "review-protocol/protocol/PROTOCOL.json",
    ROOT.parent / "review-protocol/anchors/ACTION_CONTRACT.json",
    ROOT.parent / "review-protocol/anchors/intended_action.txt",
    ROOT.parent / "review-protocol/rp_review.py",
    ROOT.parent / "review-protocol/rpr_panel.py",
    ROOT.parent / "review-protocol/rpr_runner.py",
    JOINT / "TOLERANCES.json", JOINT / "INPUT_PINS.json", JOINT / "ASSEMBLY.json",
    JOINT / "FIT_CONTRACT.json", JOINT / "RESULT.md",
    JOINT / "evidence/author-c8.scope.json",
    JOINT / "evidence/pipeline-panel-articulated.scope.json",
    JOINT / "evidence/pipeline-panel-incumbent.scope.json",
    JOINT / "evidence/panel-movies/articulated.json", JOINT / "evidence/panel-movies/incumbent.json",
    JOINT / "evidence/panel-movies/MOVIES.json",
    JOINT / "evidence/pipeline-hip-repair.scope.json",
    JOINT / "evidence/panel-render-articulated.pipeline.json",
    JOINT / "evidence/panel-render-incumbent.pipeline.json",
    RIG, TAKE / "receipt.json", TAKE / "motion/motion-report.json",
    TAKE / "render/receipt.json", TAKE / "render/clock.json", TAKE / "render/take.mp4",
    TAKE / "render/take.blend",
]


def pin(path, local=False):
    data = {"path": str(path.relative_to(ROOT) if local else path), "status": "AUSENTE"}
    if path.is_file():
        data.update({"status": "[MEASURED]", "sha256": common.sha256(path), "bytes": path.stat().st_size})
    return data


def delivered(path):
    parts = path.relative_to(ROOT).parts
    return (path.name != "MANIFEST.json" and not any(p.startswith(".") or p == "__pycache__" for p in parts)
            and path.is_file())


def main():
    inputs = [pin(p) for p in INPUTS]
    for path, sha in (("ctx.md", "dc03bac7e35ce03bc2afcca7a33166fa2cf64030b29a100f3354e5d364bb1194"),
                      ("wave/oneshot-inputs/task.md", "bfa3e1e575334716db46a3c40d886913c8d9858f4cf63a450946a7cacb5e0aae")):
        inputs.append({"path": path, "sha256": sha, "status": "[CITED]", "source": "inline context package"})
    candidate = common.load_json(ROOT / "evidence/candidate-source.json")
    inputs += [{"path": candidate["path"], "sha256": candidate["sha256"],
                "snapshot": candidate["file"], "status": "[MEASURED]"},
               {"path": candidate["pin_path"], "sha256": candidate["pin_sha256"],
                "status": "[MEASURED]", "source": "at time of candidate snapshot"}]
    commands = [{"argv": ["./check.sh", mode], "rc": common.load_json(p)["rc"],
                 "receipt": str(p.relative_to(ROOT)),
                 "children": common.load_json(p)["commands"]}
                for mode in ("positive", "negative")
                for p in sorted((ROOT / "evidence/gate" / mode).glob("*/receipt.json"))]
    for path in sorted((ROOT / "evidence").glob("compare-*.command.json")):
        profile = path.name.removeprefix("compare-").removesuffix(".command.json")
        commands.append({"argv": ["./compare.sh", profile], "rc": common.load_json(path)["rc"],
                         "receipt": str(path.relative_to(ROOT))})
        for name in ("candidate", "incumbent"):
            report_path = ROOT / f"evidence/compare-{profile}.{name}.json"
            if report_path.is_file():
                report = common.load_json(report_path)
                commands += [{"argv": shard["command"], "rc": shard["rc"], "asset": name,
                              "profile": profile, "scope": shard.get("scope"),
                              "admission": report["admission"]} for shard in report["shards"]]
    extract = common.load_json(ROOT / "evidence/extracted/extract-run-mck55gvf.json")
    commands.append({"argv": extract["command"]["argv"], "rc": extract["command"]["rc"],
                     "admission": extract["admission"]})
    for receipt in ("evidence/supplemental.commands.json", "evidence/final-verification.json",
                    "evidence/review-initial.commands.json", "evidence/review-opposed.commands.json",
                    "evidence/review-replay.commands.json", "evidence/review-static.commands.json",
                    "panel/preparation.commands.json", "panel/verification.commands.json"):
        path = ROOT / receipt
        if path.is_file():
            commands.extend(common.load_json(path))
    for path in sorted((ROOT / "evidence").glob("revision-*.commands.json")):
        commands.extend({**entry, "receipt": str(path.relative_to(ROOT))}
                        for entry in common.load_json(path))
    scene = ROOT / "evidence/scene-binding.json"
    if scene.is_file():
        data = common.load_json(scene)
        commands.append({"argv": data["command"]["argv"], "rc": data["command"]["rc"],
                         "admission": data["admission"]})
    output = {"schema": "rp4.pose-oracle.manifest.v1", "unit": "SN-C-ORACLE",
              "write_surface": str(ROOT), "environment": common.ENV, "measurement_tag": "[MEASURED]",
              "inputs": inputs, "commands": commands,
              "excluded": ["MANIFEST.json (self)", "hidden scratch and prior interrupted temporary work", "__pycache__"],
              "files": [pin(p, local=True) for p in sorted(ROOT.rglob("*")) if delivered(p)]}
    common.dump_json(ROOT / "MANIFEST.json", output)
    print(f"{len(output['files'])} files hashed")


if __name__ == "__main__":
    main()
