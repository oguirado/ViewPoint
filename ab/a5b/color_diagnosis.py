# SPDX-License-Identifier: AGPL-3.0-only
"""Use the native PNGs from the bypass capture to isolate the color round trip."""
import shutil
import time

from evaluate import BYPASS, CONTROL, FLOOR, HERE, M, PREREG, R, RUN, a4, prior, trial_record


ROOT = RUN / "color-diagnosis"
PHASE = ROOT / "native"
EVIDENCE = ROOT / "receipt.json"


def png_observations(frames, root, control):
    import numpy as np
    from PIL import Image

    rows = []
    for frame, post in zip(frames, control["post"]["frames"], strict=True):
        source = BYPASS / "frames" / f"{frame:04d}" / "native.png"
        native = root / f"{frame:04d}.png"
        bypass = BYPASS / "frames" / native.name
        M.require(post["frame"] == frame and M.digest(bypass) == post["png_sha256"]
                  and control["started_ns"] <= source.stat().st_mtime_ns <= control["end_ns"]
                  and M.digest(native) == M.digest(source),
                  "HOLD_EVIDENCE", f"same-render PNG inputs at {frame}")
        with Image.open(native) as left, Image.open(bypass) as right:
            M.require(left.mode == right.mode == "RGB" and left.size == right.size,
                      "HOLD_EVIDENCE", f"RGB PNG layout at {frame}")
            delta = np.asarray(left, dtype=np.int16) - np.asarray(right, dtype=np.int16)
        rows.append({"frame": frame, "native_sha256": M.digest(native),
                     "bypass_sha256": post["png_sha256"],
                     "changed_channels": int(np.count_nonzero(delta)),
                     "max_channel_delta": int(np.abs(delta).max())})
    return rows


def measure(shot, frames, baseline, floor):
    control = trial_record(BYPASS, shot, frames, 48, False)
    pngs = PHASE / "frames"
    _, audio = R.source(shot, prior.PILOT)
    argv = R.encode(shot, frames, pngs, audio)
    movie, log = PHASE / "take.mp4", PHASE / "encode.log"
    argv[-1] = str(movie)
    receipt = PHASE / "receipt.json"
    if not receipt.is_file():
        pngs.mkdir(parents=True, mode=0o700, exist_ok=True)
        for frame in frames:
            name = f"{frame:04d}"
            shutil.copyfile(BYPASS / "frames" / name / "native.png", pngs / f"{name}.png")
        _, _, _, scope = R.invoke(argv, PHASE, [audio.parent], log=log)
        decoded, hashes, _ = M.decode(movie, PHASE, shot, frames, R.capture)
        prior.atomic_once(receipt, {
            "argv": argv, "encode_scope": scope, "decoded": decoded, "frame_digests": hashes,
            "files": {"take.mp4": M.digest(movie), "encode.log": M.digest(log)},
        }, 0o444)

    native = M.read(receipt)
    M.require(native["argv"] == argv and all(M.digest(PHASE / name) == digest
                                            for name, digest in native["files"].items()),
              "HOLD_EVIDENCE", "native encode binding")
    a4.scope_ok(native["encode_scope"])
    png_rows = png_observations(frames, pngs, control)
    native_vs_a2 = prior.compare(PHASE, native, shot, frames, baseline)
    native_vs_bypass = prior.compare(BYPASS, control, shot, frames, native, reference_dir=PHASE)
    limits = floor["limits"]
    misses = {}
    for key, observed in native_vs_a2["summary"].items():
        limit = limits[key]
        if (observed < limit if key in prior.LOWER else observed > limit):
            misses[key] = {"observed": observed, "limit": limit}

    return {"schema": "vp3d.a5b-color-diagnosis/v1", "shot_sha256": prior.SHOT_SHA,
            "scene_sha256": shot["source"]["scene_sha256"], "envelope_sha256": M.digest(FLOOR),
            "prereg_sha256": M.digest(PREREG), "control_sha256": M.digest(CONTROL),
            "same_render_pngs": png_rows, "native_vs_a2": native_vs_a2, "native_vs_bypass": native_vs_bypass,
            "native_misses": misses, "shared_misses": sorted(set(misses) & M.read(CONTROL)["misses"].keys())}


def diagnose(shot, frames, baseline, floor):
    observed = measure(shot, frames, baseline, floor)
    if EVIDENCE.exists():
        expected = M.read(EVIDENCE)
        M.require(observed == {key: value for key, value in expected.items() if key != "measured_ns"},
                  "HOLD_EVIDENCE", "same-render color diagnosis changed")
    else:
        prior.atomic_once(EVIDENCE, observed | {"measured_ns": time.time_ns()}, 0o444)
    print(f"COLOR_DIAGNOSIS {EVIDENCE.relative_to(HERE)} shared_misses={observed['shared_misses']}", flush=True)
