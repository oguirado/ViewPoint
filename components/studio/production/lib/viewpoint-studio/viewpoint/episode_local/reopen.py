# SPDX-License-Identifier: AGPL-3.0-only
"""A5D-calibrated gross-defect screen for decoded production replay pixels."""
import re
import subprocess
import tempfile
from pathlib import Path

from . import common as C

# A5D limits from the three independent, 256-sample replays over the common
# Reaction window. Margins screen gross changes between lower-sample replays.
ENVELOPE = {
    "source": "A5D / vp3d.a5d-envelope/v1",
    "sha256": "f4437c81d503b10208be16805219c344465e3347e86987ed77852b0aa73ab4f0",
    "samples": 256, "replays": 3, "common_frames": [252, 269],
    "observed_ssim_min": 0.985249, "observed_rgb8_mae_max": 1.3667250192901235,
    "ssim_margin": 0.12, "rgb8_mae_margin": 2.0,
}

LIMITS = {"ssim_min": ENVELOPE["observed_ssim_min"] - ENVELOPE["ssim_margin"],
          "rgb8_mae_max": ENVELOPE["observed_rgb8_mae_max"] + ENVELOPE["rgb8_mae_margin"]}


def gate(witness, *, passed=True):
    C.require(witness.get("method") == "decoded-pixel-ssim-mae" and witness.get("envelope") == ENVELOPE
              and witness.get("limits") == LIMITS, "HOLD_REOPEN", "GPU reopen requires the bound R6 screen")
    if passed:
        C.require(witness["ssim"] >= LIMITS["ssim_min"]
                  and witness["rgb8_mae"] <= LIMITS["rgb8_mae_max"], "HOLD_REOPEN",
                  f"SSIM={witness['ssim']:.6f}, RGB8 MAE={witness['rgb8_mae']:.6f}")


def compare(bpy, reference, expected_sha, candidate):
    import numpy as np

    C.require(reference.is_file() and C.sha_file(reference) == expected_sha, "HOLD_REOPEN", "reference PNG changed")

    def decode(path):
        image = bpy.data.images.load(str(path), check_existing=False)
        try:
            # Treat PNG as data to read its display RGB8 samples directly.
            image.colorspace_settings.name = "Non-Color"
            width, height = image.size
            data = np.empty((height, width, 4), dtype=np.float32)
            image.pixels.foreach_get(data.ravel())
            return np.rint(data[:, :, :3] * 255).astype(np.int16)
        finally:
            bpy.data.images.remove(image)

    left, right = decode(reference), decode(candidate)
    C.require(left.shape == right.shape, "HOLD_REOPEN", "reopened image dimensions changed")
    height, width, _ = left.shape
    # Compute FFmpeg SSIM on decoded PNG channels for the reopen screen.
    with tempfile.TemporaryDirectory(prefix=".reopen-", dir=candidate.parent) as folder:
        files = [Path(folder) / name for name in ("left.rgb", "right.rgb")]
        for pixels, path in zip((left, right), files, strict=True):
            pixels.astype(np.uint8).tofile(path)
        argv = ["/usr/bin/ffmpeg", "-hide_banner", "-nostdin", "-v", "info", "-filter_complex_threads", "1"]
        for path in files:
            argv += ["-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{width}x{height}", "-i", str(path)]
        result = subprocess.run([*argv, "-lavfi", "ssim", "-frames:v", "1", "-f", "null", "-"],
                                capture_output=True, text=True, timeout=30)
    match = re.search(r"\bAll:([0-9.]+)", result.stderr)
    C.require(result.returncode == 0 and match is not None, "HOLD_REOPEN", "FFmpeg SSIM readback failed")
    witness = {"method": "decoded-pixel-ssim-mae", "envelope": ENVELOPE, "limits": LIMITS,
               "reference_sha256": expected_sha, "reopen_sha256": C.sha_file(candidate),
               "ssim": float(match[1]), "rgb8_mae": float(np.abs(left - right).mean())}
    gate(witness)
    return witness
