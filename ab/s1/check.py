# SPDX-License-Identifier: AGPL-3.0-only
"""Verify product receipts and plant discriminating policy negatives."""
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "ab/s1/runs/round2"
sys.path.insert(0, str(ROOT / "components/studio/production/lib/viewpoint-studio"))
from viewpoint.episode_local import common as C, gpu, host, reopen
from blender_visual_qa.drive import launch

A2 = ROOT / "ab/runs/reaction/gate-det/cold/receipt.json"
A5D = ROOT / "ab/a5d/runs/envelope.json"
DRIVE_EXAMPLES = ROOT / "components/blender-visual-qa/examples"
DRIVE_GOLDEN = DRIVE_EXAMPLES / "golden/cube3/cycles-cpu-det.aarch64.json"
FRAMES = list(range(241, 279))


def scope(record, profile):
    high, cap = (14, 16) if profile == "prod-gpu" else (6, 8)
    C.require(record["limits_bytes"] == {"memory.high": high * host.GIB, "memory.max": cap * host.GIB,
                                        "memory.swap.max": 0} and record["cpu_affinity"] == list(range(16))
              and all(value >= host.FLOOR for value in record["checkpoints_bytes"])
              and record["launcher_rc"] == 0 and all(row["rc"] == 0 for row in record["commands"]),
              "HOLD_SCOPE")
    if profile == "prod-gpu":
        host.check_kernel_config(record["kernel_config"])
        cuda = record["cuda_preflight"][-1]
        C.require(0 < cuda.get("free_bytes", 0) <= cuda.get("total_bytes", 0), "HOLD_DEVICE", "CUDA preflight")
        C.require(not {"LIBGL_ALWAYS_SOFTWARE", "GALLIUM_DRIVER", "OMP_NUM_THREADS"} & record["environment"].keys(),
                  "HOLD_DEVICE", "production environment")


def verify(path, profile):
    C.require((path / "receipt.json").is_file(), "HOLD_PROOF", f"missing {path.name} receipt")
    receipt = C.load(path / "receipt.json")
    C.require(receipt["schema"] == "viewpoint.retained-shot/v1" and receipt["status"] == "PASS"
              and receipt["profile"] == profile, "HOLD_PROOF")
    C.require(receipt["render"]["shot_sha256"] == C.sha_file(ROOT / "ab/shot.json")
              and receipt["render"]["scene_sha256"] == C.load(ROOT / "ab/shot.json")["source"]["scene_sha256"],
              "HOLD_PAIR")
    for record in (receipt["scope"], receipt["reopen_scope"]):
        scope(record, profile)
    rows = receipt["render"]["iterations"][0]["frames"]
    C.require([row["frame"] for row in rows] == FRAMES, "HOLD_PROOF", "render frame roster")
    for row in rows:
        C.pin(path, {"path": f"frames/{row['frame']:04d}.png", "sha256": row["sha256"]})
    C.pin(path, {"path": "take.mp4", "sha256": receipt["encode"]["movie_sha256"]})
    witness = receipt["reopen"]
    C.require([row["frame"] for row in witness["frames"]] == [256], "HOLD_REOPEN")
    C.require(len(receipt["decoded"]["frame_digests"]) == len(FRAMES), "HOLD_REOPEN")
    by_frame = {row["frame"]: row for row in rows}
    for row in witness["frames"]:
        C.pin(path, {"path": f"reopen/frames/{row['frame']:04d}.png", "sha256": row["sha256"]})
    if profile == "prod-gpu":
        C.require(witness["method"] == "decoded-pixel-ssim-mae", "HOLD_REOPEN")
        C.require(receipt["render"]["samples"] == 8 and receipt["render"]["engine"] == "CYCLES",
                  "HOLD_DEVICE", "production defaults")
        encoder = receipt["encode"]
        C.require((encoder["encoder"] == "h264_nvenc" and encoder["listed"] and encoder["probe_rc"] == 0)
                  or (encoder["encoder"] == "libx264" and encoder.get("fallback_reason")),
                  "HOLD_ENCODE", "unbound encoder selection")
        for row in [*rows, *witness["frames"]]:
            gpu.require_guided_cuda(row)
            C.require(isinstance(row["retries"], list), "HOLD_DEVICE", "missing retry evidence")
        for row in witness["frames"]:
            comparison = row["comparison"]
            reopen.gate(comparison)
            C.require(comparison["reference_sha256"] == by_frame[row["frame"]]["sha256"]
                      and comparison["reopen_sha256"] == row["sha256"], "HOLD_REOPEN", "comparison provenance")
    else:
        archived = C.load(A2)
        C.require(witness["method"] == "exact-sha256"
                  and all(row["sha256"] == by_frame[row["frame"]]["sha256"] for row in witness["frames"])
                  and receipt["decoded"]["frame_digests"] == archived["frame_digests"]
                  and receipt["decoded"]["audio_sha256"] == archived["decoded"]["audio_sha256"]
                  and receipt["decoded"]["pts"] == archived["decoded"]["pts"]
                  and receipt["encode"]["movie_sha256"] == archived["files"]["take.mp4"]
                  and all(row["sha256"] == C.sha_file(A2.parent / f"frames/{row['frame']:04d}.png") for row in rows),
                  "HOLD_GATE_DET_DRIFT", "A2 exact delivery hashes")
    return receipt


def verify_drive(path):
    C.require((path / "capture.receipt.json").is_file(), "HOLD_PROOF", "missing DRIVE capture")
    receipt_path = path / "capture.receipt.json"
    receipt = C.load(receipt_path)
    metadata = C.load(path / "render/drive.meta.json")
    binding = path / "capture.prod-gpu.json"
    C.require(receipt["profile_id"] == "prod-gpu" and receipt["env_sha256"] == metadata["env_sha256"]
              and receipt["blend_sha256"] == C.sha_file(DRIVE_EXAMPLES / "cube3.blend")
              and C.load(binding) == launch.production_binding(path)
              and C.load(path.with_suffix(".log"))["production_binding_sha256"] == C.sha_file(binding),
              "HOLD_PROOF", "DRIVE capture binding")
    C.require(metadata["configuration"]["denoiser"] == "OIDN_CUDA_GUIDED"
              and isinstance(metadata["configuration"]["retries"], list), "HOLD_DEVICE", "DRIVE configuration")
    C.require(metadata["scope"]["limits_bytes"] == {"memory.high": 14 * host.GIB,
              "memory.max": 16 * host.GIB, "memory.swap.max": 0}
              and metadata["scope"]["cpus"] == list(range(16)), "HOLD_SCOPE", "DRIVE scope")
    roster = [(row["kind"], row["render_index"]) for row in metadata["device_readbacks"]]
    C.require(roster == [("frame", 1), ("frame", 5), ("frame", 9), ("still", 1)],
              "HOLD_DEVICE", "DRIVE device roster")
    for row in metadata["device_readbacks"]:
        gpu.require_guided_cuda(row)
    launch.check(path, receipt_path)
    C.pin(path, {"path": "clip.mp4", "sha256": receipt["mp4_sha256"]})


def verify_preview(path):
    C.require((path / "receipt.json").is_file(), "HOLD_PROOF", "missing EEVEE preview")
    receipt = C.load(path / "receipt.json")
    rows = receipt["render"]["iterations"][0]["frames"]
    witnesses = receipt["reopen"]["frames"]
    C.require(receipt["status"] == "PASS" and receipt["profile"] == "prod-gpu"
              and receipt["render"]["engine"] == "BLENDER_EEVEE"
              and [row["frame"] for row in rows] == [255, 256, 257]
              and [row["frame"] for row in witnesses] == [256], "HOLD_PROOF", "EEVEE preview roster")
    for row in [*rows, *witnesses]:
        device = row["device"]
        C.require(device["backend"] == "EGL" and "NVIDIA" in device["vendor"] and "GB10" in device["name"],
                  "HOLD_DEVICE", "EEVEE EGL device")
    reopen.gate(witnesses[0]["comparison"])
    C.pin(path, {"path": "take.mp4", "sha256": receipt["encode"]["movie_sha256"]})


def positive():
    envelope = C.load(A5D)
    C.require(C.sha_file(A5D) == reopen.ENVELOPE["sha256"]
              and envelope["n"] == reopen.ENVELOPE["replays"]
              and envelope["limits"]["ssim_min"] == reopen.ENVELOPE["observed_ssim_min"]
              and envelope["limits"]["rgb8_mae_max"] == reopen.ENVELOPE["observed_rgb8_mae_max"],
              "HOLD_REOPEN", "A5D envelope pin")
    references = envelope["replays"]
    C.require(len({row["receipt_sha256"] for row in references}) == envelope["n"] >= 3,
              "HOLD_REOPEN", "independent converged reference roster")
    for replay in references:
        reference = C.pin(ROOT, {"path": replay["path"], "sha256": replay["receipt_sha256"]}, "HOLD_REOPEN")
        C.require(C.load(reference)["samples"] == reopen.ENVELOPE["samples"], "HOLD_REOPEN", "reference sample count")
    cold, warm = (verify(RUNS / path, "prod-gpu") for path in ("optimized-cold", "optimized-warm"))
    verify(RUNS / "gate-det-fresh", "gate-det")
    launch.check(RUNS / "drive-gate-det", DRIVE_GOLDEN)
    C.require(cold["gpu_cache"]["path"] == warm["gpu_cache"]["path"]
              and cold["gpu_cache"]["initial_kernels"] == {}
              and warm["gpu_cache"]["initial_kernels"], "HOLD_PROOF", "cold/warm cache binding")
    verify_drive(RUNS / "drive-smoke")
    verify_preview(RUNS / "preview-egl")


def negative(mode):
    if mode == "gate-det-16g":
        with patch.dict("os.environ", {"VP_EPISODE_MEMORY_MAX": "16G"}):
            host.cap_bytes("gate-det")
    elif mode == "cpu-denoise":
        gpu.require_guided_cuda({"device": {"backend": "CUDA", "name": "GB10",
                                           "nodes": ["/dev/nvidia0", "/dev/nvidiactl"]},
                                 "oidn": {"backend": "CPU", "name": "CPU", "version": 20501}})
    elif mode == "exact-reopen-gpu":
        reopen.gate({"method": "exact-sha256", "envelope": reopen.ENVELOPE, "limits": reopen.LIMITS})
    else:
        host.check_kernel_config({"status": "HOLD_CONFIG", "observed_sha256": "0" * 64})


if __name__ == "__main__":
    mode, = sys.argv[1:]
    try:
        positive() if mode == "positive" else negative(mode)
    except C.Refusal as exc:
        print(exc.reason)
        if mode == "positive":
            print(str(exc), file=sys.stderr)
        sys.exit(1)
    if mode != "positive":
        print("negative control unexpectedly passed", file=sys.stderr)
        sys.exit(3)
    print("PASS_S1")
