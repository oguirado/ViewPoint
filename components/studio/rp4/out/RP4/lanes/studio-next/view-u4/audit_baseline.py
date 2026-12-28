"""Read the pinned U2 camera records and measure the existing cut independently."""
import json
import math
from pathlib import Path

from cut_rules import WINDOWS, signed_axis
from media import ROOT, U3, U1B, EVIDENCE, audio_signature, read, sha, stream_properties, write

U2 = ROOT.parent / "view-u2"


def transform(matrix, point):
    return [sum(matrix[i + j] * value for j, value in enumerate(point)) for i in range(0, 16, 4)]


def project_camera_record(snapshot, point):
    """Replay the U2 view/projection matrices and the recorded delivery crop."""
    space = transform(snapshot["view_matrix"], [*point, 1])
    clip = transform(snapshot["projection_matrix"], space)
    if clip[3] <= 0:
        raise ValueError("published camera projects the world point behind the optical centre")
    raster = snapshot["raster"]
    w, h = raster["width"], raster["height"]
    crop = raster["crop"] or [0, 0, w, h]
    x = (1 + clip[0] / clip[3]) * w / 2 - crop[0]
    y = (1 - clip[1] / clip[3]) * h / 2 - crop[1]
    return (x, y), bool(0 <= x < crop[2] - crop[0] and 0 <= y < crop[3] - crop[1])


def main():
    shots = read(U3 / "SHOTS.json")
    geo = read(U3 / "evidence/geometry.json")
    with (U2 / "snapshots.jsonl").open() as stream:
        source = {r["frame"]: r for r in map(json.loads, stream)}
    required = {f for _, out, incoming, _ in WINDOWS.values() for f in out + incoming}
    required.update(range(190, 194))
    records = {}
    mismatches = []
    for frame in sorted(required):
        rig = read(U1B / "facts" / f"{frame:04d}.json")
        name, pose = rig["camera"]["object"], rig["camera"]["world_from_camera"]
        view = geo["frames"][frame-1]["view"] if frame <= 202 else source[frame]["views"][name]
        if frame > 202:
            diff = max(abs(a - b) for a, b in zip(pose, view["world_from_camera"], strict=True))
            if diff > 1e-6 or rig["camera"]["lens_mm"] != view["optics"]["lens_mm"]:
                raise RuntimeError(f"U2 published Contact camera disagrees with U1b at frame {frame}")
        cap = rig["play_cap_position_m"]
        wrist = rig["world_from_bone"]["bone_9"][3:12:4]
        play_px, play_framed = project_camera_record(view, cap)
        wrist_px, wrist_framed = project_camera_record(view, wrist)
        if frame <= 202:
            published = geo["frames"][frame-1]["play_px"]
            mismatches.append(math.dist(published, play_px))
        row = {"frame": frame, "axis_root": rig["world_from_bone"]["bone_0"][3:12:4],
               "camera_world": view["world_from_camera"][3:12:4], "play_world": cap,
               "view_source": "U3 geometry" if frame <= 202 else "U2 snapshot",
               "camera": name, "play_px": play_px, "play_in_frame": play_framed,
               "wrist_px": wrist_px, "wrist_in_frame": wrist_framed,
               "reach_to_play_dx_px": play_px[0] - wrist_px[0],
               "maximum_eye_to_play_deg": max(eye["aim_error_deg"] for eye in rig["eyes"].values())}
        row["action_side_m"] = signed_axis(row)
        records[frame] = row
    if max(mismatches) > .001:
        raise RuntimeError("delivery projection did not reproduce the U3 U2 witness")
    video, audio = stream_properties(U3 / "take.mp4")
    if video["avg_frame_rate"] != "24/1" or int(video["nb_frames"]) != 288:
        raise RuntimeError("upstream take has unexpected frame format")
    play_jump = math.dist(records[202]["play_px"], records[203]["play_px"])
    output = {"status": "MEASURED_BASELINE", "tag": "MEASURED", "command": ["python3", "-B", "audit_baseline.py"],
              "rc": 0, "source_markers": shots["cut_frames"], "source_contact_frame": shots["contact_frame"],
              "maximum_play_projection_delta_vs_u3_px": max(mismatches), "source_cut_target_jump_px": play_jump,
              "source_take": {"sha256": sha(U3 / "take.mp4"), "frames": int(video["nb_frames"]),
                              "dimensions": [video["width"], video["height"]], "fps": video["avg_frame_rate"],
                              "audio": audio["codec_name"], "audio_packets": len(audio_signature(U3 / "take.mp4"))},
              "frame_observations": list(records.values())}
    write(EVIDENCE / "u3-projection-replay.json", output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
