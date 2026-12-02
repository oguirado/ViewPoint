"""Freeze incumbent takes and resolve recorded input hashes against local copies."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import sys
from zoneinfo import ZoneInfo

from verify import ROOT, SEALED_OUTPUTS, load, sha, validate_pins, validate_seal

LANES = ROOT.parents[1]
RP4 = LANES.parents[2]
LIVE = LANES / "GEM-PIPELINE-PREP" / "LIVE"
OLD_CONTROL = "run-infx_1_f"
JUDGED = ("run-0bhjdoq1", "run-ewu6p9lm", "run-67jezr1z",
          "run-2w3vbl6k", "run-e6lig4ue", "run-mck55gvf")
STAGES = ("intake_geo", "intake_pbr", "look_lod", "rig", "motion", "render")
JUDGES = {
    OLD_CONTROL: "out/RP4/lanes/STUDIO-ANIM-POLISH/JUDGE_take1.json",
    "run-0bhjdoq1": "w_anim/goal_rigid.md",
    "run-ewu6p9lm": "w_anim/judge_ewu6p9lm.json",
    **{run: f"w_anim/judge_loop_in_{number}.json"
       for number, run in enumerate(JUDGED[2:], 1)},
}
SOURCES = [
    "CONTEXT_RP4.md", "out/RP4/RP4_PLAN.md", "out/RP4/RP4_UNITS.jsonl",
    "out/RP4/lanes/NIGHT-CTX-1127/STRATEGY_1127B.md",
    "out/RP4/lanes/GEM-PIPELINE-PREP/LIVE_INPUTS.md",
    "w_anim/loop.out", "w_anim/loop.sh", "w_anim/post_loop_3.sh",
    "w_movie_judge/oneshot.json", "w_movie_judge/wave/receipts/slot_001.receipt.json",
    *[f"w_anim/goal_loop_{number}.md" for number in range(1, 5)],
]
LANE_FILES = {
    "E2E-SET": ("MANIFEST.json", "RESULT.md", "SET.json", "receipt.json", "set.py"),
    "GEM-PIPELINE-PREP": ("run_morning.sh", "common.py", "live.py", "morning.py",
                          "stages.py", "mesh.py", "rig.py", "render_blender.py"),
    "STUDIO-RIG-TEMPLATE": ("MANIFEST.json", "RESULT.md", "template-rig.glb",
                            "template_rig.py", "blender_template.py", "pose_metrics.py"),
    "STUDIO-RIGID-SKIN": ("MANIFEST.json", "RESULT.md", "baseline-floor.json",
                         "rigid_skin.py", "rigid_motion.py", "rigid_render.py",
                         "rigid_distance.py", "work/rig/template-rig.glb"),
    "STUDIO-KEYANIM": ("MANIFEST.json", "RESULT.md", "keyed_motion.py", "keyed_scene.py",
                       "work/keyed-replay.json", "work/check-chxoklmr/mocap-replay.json",
                       "work/check-chxoklmr/mocap/retargeted.glb"),
    "STUDIO-QLOOP-4": ("evidence/check-positive.json",
                       "evidence/check-negative.json", "evidence/mocap-replay.json",
                       "evidence/mocap-cpu/retargeted.glb"),
}
KNOWN_VERSIONS = (
    LANES / "GEM-PIPELINE-PREP", LANES / "STUDIO-QLOOP-1" / "work" / "source",
    LANES / "STUDIO-QLOOP-2" / "evidence" / "before",
    LANES / "STUDIO-QLOOP-3" / "evidence" / "before",
    LANES / "STUDIO-QLOOP-4" / "evidence" / "before",
    LANES / "STUDIO-KEYANIM", LANES / "STUDIO-ANIM-POLISH",
    LANES / "STUDIO-RIGID-SKIN", LANES / "STUDIO-RIG-TEMPLATE",
    RP4 / "w_anim" / "STUDIO-RIG-TEMPLATE.pre-rigid",
)
EXTRA_RECEIPTS = ("run-q5cqcka5", "run-jkjhxn64")


def pin(path):
    return {"sha256": sha(path), "bytes": path.stat().st_size}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class Capture:
    def __init__(self):
        self.frozen = {}
        self.sources = {}

    def copy(self, src, dest=None, expected=None):
        if not src.is_file():
            return None
        src = src.resolve(strict=True)
        # Only the lane evidence, named CMU inputs, and executable digests are in scope.
        if not (src.is_relative_to(RP4) or
                (src.parent == Path("/home/OPERATOR/AIModelos_hf/mocap/cmu-bvh")
                 and src.name in {"07_01.bvh", "143_23.bvh"})):
            raise ValueError(f"unexpected source outside assigned evidence: {src}")
        if not dest:
            if src.is_relative_to(LIVE):
                dest = Path("frozen/takes") / src.relative_to(LIVE)
            elif src.is_relative_to(RP4):
                dest = Path("frozen/sources") / src.relative_to(RP4)
            else:
                dest = Path("frozen/mocap") / src.name
        dest = str(dest)
        if dest not in self.frozen:
            actual = pin(src)
            if expected and any(actual[key] != value for key, value in expected.items()):
                return None
            dst = ROOT / dest
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.is_file() or pin(dst) != actual:
                stage = dst.with_name(f".{dst.name}.capture")
                shutil.copyfile(src, stage)
                if pin(stage) != actual:
                    stage.unlink()
                    raise ValueError(f"source_changed_while_copying:{src}")
                stage.replace(dst)
            self.frozen[dest] = actual
            self.sources[dest] = str(src)
        elif expected and any(self.frozen[dest][key] != value for key, value in expected.items()):
            return None
        return dest

    def need(self, src, dest=None, expected=None):
        frozen = self.copy(src, dest, expected)
        if frozen is None:
            raise ValueError(f"required_source_absent_or_changed:{src}")
        return frozen

    def match(self, historical):
        src = Path(historical["path"])
        wanted = {"sha256": historical["sha256"]}
        if "bytes" in historical:
            wanted["bytes"] = historical["bytes"]
        found = self.copy(src, expected=wanted)
        if found:
            return {**historical, "frozen": found, "status": "VERIFIED"}
        if src.suffix == ".py":
            dst = Path("frozen/historical") / wanted["sha256"] / src.name
            for directory in KNOWN_VERSIONS:
                for candidate in sorted(directory.glob(f"{src.name}*")):
                    found = self.copy(candidate, dest=dst, expected=wanted)
                    if found:
                        return {**historical, "frozen": found, "status": "RECOVERED_BY_SHA256"}
        current = pin(src) if src.is_file() else None
        return {**historical, "frozen": "AUSENTE", "observed_at_original_path": current,
                "status": "AUSENTE — exact historical bytes"}

    def take(self, run):
        directory = LIVE / run
        root_path = self.need(directory / "receipt.json")
        root = read(ROOT / root_path)
        if root["status"] != "PASS_LIVE_RENDER" or root["rc"] != 0:
            raise ValueError(f"unexpected live state: {run}")
        stages = {}
        for stage in STAGES:
            receipt = self.match(root["stage_receipts"][stage])
            if receipt["status"] != "VERIFIED":
                raise ValueError(f"stage_receipt_unverified:{run}:{stage}")
            data = read(ROOT / receipt["frozen"])
            stages[stage] = {"receipt": receipt["frozen"], "status": data["status"],
                             "commands": data["commands"]}
            for key in ("inputs", "outputs"):
                stages[stage][key] = {label: self.match(value) for label, value in data[key].items()}
            if any(item["frozen"] == "AUSENTE" for item in stages[stage]["outputs"].values()):
                raise ValueError(f"stage_output_unverified:{run}:{stage}")
        binding = read(directory / "render/render-binding.json")
        frame_hashes = binding["frame_sha256s"]
        if len(frame_hashes) != 288:
            raise ValueError(f"historical_frame_count:{run}")
        for frame, digest in enumerate(frame_hashes):
            src = directory / "render" / "frames" / f"{frame:03d}.png"
            self.need(src, expected={"bytes": src.stat().st_size, "sha256": digest})
        for name in ("render/settings.json", "rig/weighting.json", "rig/pose-rotations.json"):
            self.need(directory / name)
        movie = stages["render"]["outputs"]["movie"]
        clock = read(directory / "render/clock.json")
        if clock["decoded_to_eof"] != 288 or clock["decode_index_origin"] != 0:
            raise ValueError(f"historical_decode_clock:{run}")
        motion = read(directory / "motion/receipt.json")["evidence"]
        recorded_mode = root.get("motion_mode", motion.get("motion_mode", "AUSENTE"))
        mocap_inputs = {"07_01", "143_23"} <= set(stages["motion"]["inputs"])
        mode = "mocap" if recorded_mode == "AUSENTE" and mocap_inputs else recorded_mode
        return {"pipeline_status": root["status"], "production_admission": root["production_admission"],
                "root_receipt": root_path, "root_commands": root["commands"],
                "look_mode": root["look_mode"], "rig_mode": root["rig_mode"],
                "motion_mode": mode, "recorded_motion_mode": recorded_mode,
                "motion_mode_basis": "CMU BVH receipt inputs" if mocap_inputs else "receipt mode field",
                "motion_receipt_evidence": motion, "movie": movie, "clock": clock,
                "stages": stages, "measurement_tag": "[CITED]"}


def take_roster():
    recent = {}
    for directory in sorted(LIVE.glob("run-*")):
        receipt = directory / "receipt.json"
        if receipt.is_file():
            date = datetime.fromtimestamp(receipt.stat().st_mtime, ZoneInfo("Europe/Madrid")).date()
            if date.isoformat() == "2026-11-27":
                recent[directory.name] = read(receipt)["status"]
    return recent


def main():
    output = ROOT / "MANIFEST.json"
    final_outputs = any((ROOT / path).exists() for path in SEALED_OUTPUTS | {"proof", "evidence"})
    if output.exists():
        manifest = load(output)
        if final_outputs or manifest.get("status") == "PASS_INCUMBENT_FREEZE":
            validate_seal(manifest)
        else:
            validate_pins(manifest, sealed=False)
        print(json.dumps({"status": "PRESERVED_EXISTING_MANIFEST", "manifest_sha256": sha(output)},
                         sort_keys=True))
        return
    if final_outputs:
        raise ValueError("manifest_missing_for_existing_outputs")

    capture = Capture()
    recent = take_roster()
    runs = (OLD_CONTROL, *JUDGED, *sorted(set(run for run, status in recent.items()
                                             if status == "PASS_LIVE_RENDER") - set(JUDGED)))
    takes = {run: capture.take(run) for run in runs}
    for run, source in JUDGES.items():
        takes[run]["judge_source"] = capture.need(RP4 / source)
    for run in runs:
        takes[run].setdefault("judge_source", "AUSENTE")
    holds = {}
    for run in sorted(set(EXTRA_RECEIPTS) | {run for run in recent if run not in takes}):
        path = capture.need(LIVE / run / "receipt.json")
        receipt = read(ROOT / path)
        holds[run] = {"receipt": path, "status": receipt["status"], "reason": receipt["reason"],
                      "production_admission": receipt["production_admission"]}
    for source in SOURCES:
        capture.need(RP4 / source)
    optional_sources = [
        "out/RP4/lanes/STUDIO-QLOOP-4/evidence/first-check-positive.json",
        "w_movie_judge2/ctx.md", "w_movie_judge2/oneshot.json",
        "w_movie_judge2/wave/receipts/slot_001.receipt.json", "w_movie_judge2/wave/result.md",
    ]
    missing = []
    for source in optional_sources:
        path = RP4 / source
        if not path.is_file() or not path.stat().st_size or not capture.copy(path):
            missing.append({"source": str(path), "status": "AUSENTE at capture"})
    new_take = "run-i58fatf1"
    judge_dir = ROOT / "frozen/sources/w_movie_judge2"
    if new_take in takes and all(str((judge_dir / name).relative_to(ROOT)) in capture.frozen
                                 for name in ("oneshot.json", "ctx.md", "wave/result.md",
                                              "wave/receipts/slot_001.receipt.json")):
        card = read(judge_dir / "oneshot.json")
        requested = (judge_dir / "ctx.md").read_text(encoding="utf-8").splitlines()[1]
        result = (judge_dir / "wave/result.md").read_text(encoding="utf-8")
        if (requested.startswith("Movie: " + takes[new_take]["movie"]["path"] + " ")
                and card["rc"] == 0 and card["result"].strip() == result.strip()):
            for label, name in (("judge_source", "oneshot.json"), ("judge_context", "ctx.md"),
                                ("judge_receipt", "wave/receipts/slot_001.receipt.json"),
                                ("judge_result", "wave/result.md")):
                takes[new_take][label] = str((judge_dir / name).relative_to(ROOT))
    for lane, names in LANE_FILES.items():
        for name in names:
            capture.need(LANES / lane / name)
    for round_id in range(1, 5):
        for filename in ("MANIFEST.json", "RESULT.md"):
            capture.need(LANES / f"STUDIO-QLOOP-{round_id}" / filename)
        capture.need(LANES / f"REV-STUDIO-QLOOP-{round_id}" / "review.json")
    for path in ("check.sh", "verify.py", "render_proxy.py", "capture.py"):
        capture.frozen[path] = pin(ROOT / path)
    provenance = {
        path: {**capture.frozen[path], "source": source} for path, source in capture.sources.items()
    }
    manifest = {
        "schema": "rp4.studio-incumbent.v1", "unit": "SN-A-INCUMBENT",
        "measurement_tag": "[MEASURED]", "strategy": str(LANES / "NIGHT-CTX-1127/STRATEGY_1127B.md"),
        "context_sources": {
            "ctx.md": {"sha256": "ad8c601a936d0198dbf65efbb10a693c93ea2d02c735a6bc620eb224ef71e3b6",
                       "bytes": 3450, "measurement_tag": "[CITED]"},
            "wave/oneshot-inputs/task.md": {
                "sha256": "c14805c86cfc13f1b7d8a1857993117f679015b240c5cb8e54517a99b6decb25",
                "bytes": 1643, "measurement_tag": "[CITED]"},
        },
        "snapshot_utc": datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds"),
        "live_receipt_date_basis": "2026-11-27 Europe/Madrid, receipt mtime and terminal status",
        "observed_same_day": recent, "takes": takes, "holds": holds,
        "optional_sources_missing": missing,
        "input_pins": provenance, "files": capture.frozen,
        "executables": {path: {**pin(Path(path)), "realpath": str(Path(path).resolve(strict=True))}
                        for path in ("/usr/bin/blender", "/usr/bin/ffmpeg", "/usr/bin/ffprobe",
                                     "/usr/bin/python3", "/usr/bin/systemd-run", "/usr/bin/bwrap", "/usr/bin/eglinfo",
                                     "/usr/share/glvnd/egl_vendor.d/50_mesa.json")},
        "historical_launcher": {
            "cwd": str(LIVE.parent),
            "argv": ["./run_morning.sh", "--live", "--look-mode", "studio", "--rig-mode", "template"],
            "keyed_default": "RP4_MOTION_MODE unset",
            "mocap_override": "RP4_MOTION_MODE=mocap",
            "purpose": "Historical production entry point. The scoped check reopens the packed SET.",
        },
        "commands": [{"argv": ["python3", "-B", "capture.py"], "rc": 0}],
        "baseline_assets": {
            "smooth_template_reference": "frozen/sources/out/RP4/lanes/STUDIO-RIG-TEMPLATE/template-rig.glb",
            "damaged_smooth_rig": takes["run-0bhjdoq1"]["stages"]["rig"]["outputs"]["rig"]["frozen"],
            "latest_template_rigid_rig": takes[new_take]["stages"]["rig"]["outputs"]["rig"]["frozen"],
            "latest_keyed_motion": takes[new_take]["stages"]["motion"]["outputs"]["motion"]["frozen"],
            "mocap_motion": takes["run-ewu6p9lm"]["stages"]["motion"]["outputs"]["motion"]["frozen"],
            "mocap_sources": ["frozen/mocap/07_01.bvh", "frozen/mocap/143_23.bvh"],
            "set_registration": "frozen/sources/out/RP4/lanes/E2E-SET/SET.json",
            "set_assembly_script": "frozen/sources/out/RP4/lanes/E2E-SET/set.py",
            "latest_set_renderer": "frozen/sources/out/RP4/lanes/GEM-PIPELINE-PREP/render_blender.py",
            "latest_production_set": takes[new_take]["stages"]["render"]["outputs"]["blend"]["frozen"],
            "replay_set": takes["run-mck55gvf"]["stages"]["render"]["outputs"]["blend"]["frozen"],
        },
        "reused_judge_slot": {
            "path": str(RP4 / "w_movie_judge2/wave/receipts/slot_001.receipt.json"),
            "historical_run": "run-mck55gvf",
            "historical_sha256": "1d7584edb0596b12ab186adeebd6e4f3b72ceaab1777ecbd69c28670047eca6e",
            "historical_receipt_bytes": "AUSENTE — slot reused",
            "historical_card": takes["run-mck55gvf"]["judge_source"],
        },
        "self_digest": "AUSENTE — self-reference excluded from files",
    }
    staged = ROOT / ".MANIFEST.capture"
    staged.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    staged.replace(output)
    print(json.dumps({"takes": list(runs), "holds": list(holds), "files": len(capture.frozen)}))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError) as error:
        print(json.dumps({"reason": str(error), "retry_when": "restore the expected capture inputs",
                          "next_command": ["python3", "-B", "capture.py"]}, sort_keys=True))
        sys.exit(2)
