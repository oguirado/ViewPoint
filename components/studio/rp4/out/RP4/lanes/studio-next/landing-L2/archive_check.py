#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Replay the product CLIs on the supplied archived CPU fixtures."""
from datetime import datetime
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

LANE = Path(__file__).resolve().parent
RIG = Path("/home/OPERATOR/Documentos/publish/wt-studio-pipeline/components/studio/rig")
SOURCES = LANE.parent.parent
sys.path.insert(0, str(RIG / "pose"))
from pose_oracle import common


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def emit(obj):
    print(json.dumps(obj, sort_keys=True), flush=True)


def replay(mode, scratch):
    selected = SOURCES / "GEM-PIPELINE-PREP/LIVE/run-9kj1jva1/look_lod/selected.glb"
    template, mapping = (SOURCES / "E2E-CLIPS-MAP-3" / name for name in ("retargeted.glb", "JOINT_MAP.json"))
    out = scratch / mode
    if mode == "unirig":
        sys.path.insert(0, str(RIG))
        from glb_utils import primitive, unpack
        from template_rig import accessor
        pins = common.load_json(SOURCES / "STUDIO-UNIRIG-PROD/inputs.json")["pins"]
        reference = SOURCES / "STUDIO-RIG-TEMPLATE/evidence/determinism/template-rig.glb"
        expected = {key: pins[key] for key in ("a3h", "v3_1_rig", "v3_1_inference", "studio", "joint_map")}
        expected["template"] = {"sha256": pins["template"]["sha256"], "path": str(reference)}
        for key, ref in expected.items():
            if digest(Path(ref["path"])) != ref["sha256"]:
                raise ValueError("archived_input_pin_mismatch:" + key)
        doc, data = unpack(reference.read_bytes())
        pos = accessor(doc, data, primitive(doc)["attributes"]["POSITION"])
        height = float(pos[:, 1].max()-pos[:, 1].min())
        args = ["unirig-transfer", "--original", pins["a3h"]["path"], "--source", pins["v3_1_rig"]["path"],
                "--inference", pins["v3_1_inference"]["path"], "--selected", pins["studio"]["path"],
                "--joint-map", pins["joint_map"]["path"], "--height-m", str(height), "--out-dir", out]
    else:
        args = ["template", "--method", mode, "--selected", selected, "--template", template, "--joint-map", mapping,
                "--out-dir", out]
    argv = [sys.executable, "-B", str(RIG / "cli.py"), *map(str, args)]
    run = subprocess.run(argv, text=True, capture_output=True, timeout=120, check=False)
    observation = json.loads(run.stdout) if run.stdout else {}
    report = common.load_json(out / "report.json") if (out / "report.json").is_file() else {}
    pose = report.get("pose_report") or {}
    minimum = pose.get("min_local_volume_ratio")
    measurements = report.get("measurements", report)
    return {"mode": mode, "argv": argv, "rc": run.returncode, "status": report.get("status"),
            "reason": observation.get("reason"), "stderr": run.stderr[-700:],
            "weights": report.get("weights"), "vertices": measurements.get("vertices"),
            "triangles": measurements.get("triangles"), "joint_count": report.get("source_receipt", {}).get(
                "joint_count", measurements.get("joints")), "max_bind_bound_m": measurements.get("max_bbox_joint_bind_error_m"),
            "maximum_hull_loss": 1 - minimum if minimum is not None else None,
            "step_shell_m": pose.get("max_step_lower_body_shell_displacement_m"),
            "flagged_sections": pose.get("flagged_sections"),
            "output_sha256": {name: digest(out / name) for name in ("rig.glb", "joint-map.json", "report.json")
                              if (out / name).is_file()}}


def scoped(scratch, modes):
    effective, scope = common.effective_scope()
    if not effective:
        raise ValueError("archived_scope_mismatch")
    emit({"scope": scope})
    errors = []
    for mode in modes:
        common.checkpoint()
        row = replay(mode, scratch)
        emit(row)
        if mode == "auto" and row["rc"] == 0:
            repeat = replay(mode, scratch)
            emit(repeat)
            if repeat["rc"] or repeat["output_sha256"] != row["output_sha256"]:
                errors.append("auto_byte_replay")
            emit({"auto_byte_idempotent": repeat["rc"] == 0 and repeat["output_sha256"] == row["output_sha256"]})
        if mode == "unirig":
            if row["rc"] != 1 or row["status"] != "HOLD" or row["reason"] != "template_step_distorts_lower_shell":
                errors.append(mode)
        elif row["rc"] != 0 or row["status"] != "PASS":
            errors.append(mode)
    return 2 if errors else 0


def main(argv):
    if argv and argv[0] == "--scoped":
        return scoped(Path(argv[1]), argv[2:])
    modes = argv or ["auto", "rigid", "unirig"]
    if any(mode not in {"auto", "rigid", "unirig"} for mode in modes):
        raise ValueError("unknown_archived_mode")
    now = datetime.now(ZoneInfo("Europe/Madrid"))
    if (0, 10) <= (now.hour, now.minute) < (8, 45):
        raise ValueError("night_lease_window")
    emit({"admission": common.require_admission()})
    with tempfile.TemporaryDirectory(prefix=".archive-", dir=LANE) as scratch:
        env = os.environ | common.ENV | {"TMPDIR": scratch, "XDG_CONFIG_HOME": scratch,
              "XDG_CACHE_HOME": scratch, "BLENDER_USER_CONFIG": scratch, "CUDA_VISIBLE_DEVICES": "",
              "NVIDIA_VISIBLE_DEVICES": "none", "OPENBLAS_NUM_THREADS": "1"}
        for key in ("DISPLAY", "WAYLAND_DISPLAY"):
            env.pop(key, None)
        cmd = common.scope_command() + ["nice", "-n", "15", sys.executable, "-B", str(__file__),
                                        "--scoped", scratch, *modes]
        result = subprocess.run(cmd, cwd=RIG, env=env, timeout=420, check=False)
        emit({"argv": cmd, "scope_rc": result.returncode})
        return result.returncode


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (common.Refusal, OSError, ValueError, subprocess.TimeoutExpired) as error:
        emit({"reason": str(error), "retry_when": "Correct the replay precondition and rerun.",
              "next_command": [sys.executable, "-B", str(__file__), *sys.argv[1:]]})
        sys.exit(2)
