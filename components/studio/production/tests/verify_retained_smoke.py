# SPDX-License-Identifier: AGPL-3.0-only
"""Verify the live S1B launcher responses against the retained-shot evidence."""

import sys
from pathlib import Path

from viewpoint.episode_local import common as C, gpu, host, reopen

ROOT = Path(__file__).resolve().parents[4]
SHOT = ROOT / "ab/shot.json"
A2 = ROOT / "ab/runs/reaction/gate-det/cold"
A2_RECEIPT_SHA256 = "f8a64b99b7bb0248b075e980e8dfbaec02e5c24a046b5a3a7e92d20af2043598"
FRAMES = [241, 242, 243, 244]


def verify_scope(record, profile, blender, media):
    high, cap = (14, 16) if profile == "prod-gpu" else (6, 8)
    commands = record["commands"]
    C.require(
        record["cgroup"].endswith(".scope")
        and record["limits_bytes"] == {"memory.high": high * host.GIB, "memory.max": cap * host.GIB,
                                       "memory.swap.max": 0}
        and record["cpu_affinity"] == list(range(16))
        and len(record["checkpoints_bytes"]) > len(commands)
        and all(value >= host.FLOOR for value in record["checkpoints_bytes"])
        and record["launcher_rc"] == 0
        and [row["name"] for row in commands] == [blender, media]
        and all(row["rc"] == 0 for row in commands)
        and commands[0]["argv"][:2] == ["/usr/bin/blender", "-b"],
        "HOLD_SCOPE", profile,
    )


def verify(run, profile, a2):
    work = run / profile
    if profile == "prod-gpu" and (run / "prod-gpu-first.json").is_file():
        work = run / "prod-gpu-retry"
    dispatch = C.load(run / f"{profile}.json")
    receipt_path = C.pin(work, {"path": "receipt.json", "sha256": dispatch["receipt_sha256"]}, "HOLD_PROOF")
    C.require(dispatch["status"] == "PASS" and dispatch["receipt"] == str(receipt_path),
              "HOLD_PROOF", "public receipt binding")
    receipt = C.load(receipt_path)
    C.require(receipt["schema"] == "viewpoint.retained-shot/v1" and receipt["status"] == "PASS"
              and receipt["profile"] == profile, "HOLD_PROOF", profile)
    verify_scope(receipt["scope"], profile, "blender-render", "encode")
    verify_scope(receipt["reopen_scope"], profile, "blender-reopen", "decode")

    render = receipt["render"]
    shot = C.load(SHOT)
    C.require(render["shot_sha256"] == a2["shot_sha256"] == C.sha_file(SHOT)
              and render["scene_sha256"] == a2["scene_sha256"] == shot["source"]["scene_sha256"],
              "HOLD_PAIR", "retained source")
    rows = render["iterations"][0]["frames"]
    witness = receipt["reopen"]
    C.require([row["frame"] for row in rows] == FRAMES
              and [row["frame"] for row in witness["frames"]] == FRAMES[:1],
              "HOLD_REOPEN", "render and reopen rosters")
    expected = {row["frame"]: row for row in a2["frames"]}
    reopened, = witness["frames"]
    for row in rows:
        frame = row["frame"]
        C.require(row["camera"] == expected[frame]["camera"], "HOLD_PAIR", f"camera at {frame}")
        C.pin(work, {"path": f"frames/{frame:04d}.png", "sha256": row["sha256"]}, "HOLD_PROOF")
    C.pin(work, {"path": f"reopen/frames/{reopened['frame']:04d}.png", "sha256": reopened["sha256"]}, "HOLD_REOPEN")
    C.require(reopened["camera"] == rows[0]["camera"], "HOLD_PAIR", "reopen camera")

    encoder, decoded = receipt["encode"], receipt["decoded"]
    C.pin(work, {"path": "take.mp4", "sha256": encoder["movie_sha256"]}, "HOLD_PROOF")
    num, den = decoded["time_base"]
    C.require(len(decoded["frame_digests"]) == len(decoded["pts"]) == len(FRAMES)
              and all(C.DIGEST.fullmatch(digest) for digest in decoded["frame_digests"])
              and C.DIGEST.fullmatch(decoded["audio_sha256"])
              and all(pts * num * shot["fps"] == i * den for i, pts in enumerate(decoded["pts"])),
              "HOLD_REOPEN", "decoded audio and frame cadence")

    if profile == "prod-gpu":
        C.require(render["engine"] == "CYCLES" and render["samples"] == 8,
                  "HOLD_DEVICE", "production defaults")
        for row in [*rows, reopened]:
            gpu.require_guided_cuda(row)
        C.require((encoder["encoder"] == "h264_nvenc" and encoder["listed"] and encoder["probe_rc"] == 0)
                  or (encoder["encoder"] == "libx264" and encoder.get("fallback_reason")),
                  "HOLD_ENCODE", "unbound encoder selection")
        comparison = reopened["comparison"]
        reopen.gate(comparison)
        C.require(witness["method"] == comparison["method"] and comparison["reference_sha256"] == rows[0]["sha256"]
                  and comparison["reopen_sha256"] == reopened["sha256"], "HOLD_REOPEN", "comparison provenance")
    else:
        C.require(encoder["encoder"] == "libx264" and witness["method"] == "exact-sha256"
                  and reopened["sha256"] == rows[0]["sha256"], "HOLD_REOPEN", "gate-det exact replay")
        for row in rows:
            frame = row["frame"]
            C.require(row["sha256"] == expected[frame]["sha256"], "HOLD_GATE_DET_DRIFT", str(frame))
            C.pin(A2, {"path": f"frames/{frame:04d}.png", "sha256": row["sha256"]}, "HOLD_GATE_DET_DRIFT")
    return receipt


def positive(run):
    a2 = C.load(C.pin(A2, {"path": "receipt.json", "sha256": A2_RECEIPT_SHA256}, "HOLD_GATE_DET_DRIFT"))
    envelope = ROOT / "ab/a5d/runs/envelope.json"
    C.require(C.sha_file(envelope) == reopen.ENVELOPE["sha256"], "HOLD_REOPEN", "S1 envelope pin")
    production, gate = (verify(run, profile, a2) for profile in ("prod-gpu", "gate-det"))
    C.require(production["decoded"]["audio_sha256"] == gate["decoded"]["audio_sha256"],
              "HOLD_REOPEN", "smoke excerpts must share decoded audio")
    sys.stdout.buffer.write(C.encoded({
        "a2_receipt_sha256": A2_RECEIPT_SHA256,
        "gate_det_png_sha256": {row["frame"]: row["sha256"] for row in gate["render"]["iterations"][0]["frames"]},
        "prod_gpu_encoder": production["encode"]["encoder"],
        "prod_gpu_reopen": production["reopen"]["frames"][0]["comparison"],
    }))


def cpu_denoise():
    row = {"device": {"backend": "CUDA", "name": "GB10", "nodes": ["/dev/nvidia0", "/dev/nvidiactl"]},
           "oidn": {"backend": "CUDA", "name": "OIDN", "version": 20501}}
    gpu.require_guided_cuda(row)
    row["oidn"]["backend"] = "CPU"
    try:
        gpu.require_guided_cuda(row)
    except C.Refusal as exc:
        if exc.reason == "HOLD_DEVICE":
            print(exc.reason)
            return 1
        raise
    print("CPU denoise control unexpectedly passed", file=sys.stderr)
    return 3


if __name__ == "__main__":
    try:
        if sys.argv[1] == "cpu-denoise":
            sys.exit(cpu_denoise())
        positive(Path(sys.argv[1]).resolve(strict=True))
    except C.Refusal as exc:
        print(f"{exc.reason}: {exc}", file=sys.stderr)
        sys.exit(1)
