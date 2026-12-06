# SPDX-License-Identifier: AGPL-3.0-only
"""Rank cut-contained windows on a pinned Blender scene without rendering."""

import hashlib
import json
import math
import sys
from pathlib import Path

import bpy


P1 = Path(__file__).resolve().parents[1]
SHOT = P1.parent / "shot.json"


def project(matrix, point, resolution):
    clip = matrix @ point.to_4d()
    if clip.w <= 0:
        return None
    result = ((clip.x / clip.w + 1) * resolution[0] / 2,
              (clip.y / clip.w + 1) * resolution[1] / 2)
    if all(0 <= axis <= extent for axis, extent in zip(result, resolution, strict=True)):
        return result
    return None


def rms(values):
    return math.sqrt(math.fsum(value * value for value in values) / len(values))


def main(source, destination):
    shot = json.loads(SHOT.read_text())
    source_files = shot["source"]
    scene_path = source / source_files["root"] / source_files["scene"]
    if hashlib.sha256(scene_path.read_bytes()).hexdigest() != source_files["scene_sha256"]:
        raise ValueError("Pinned scene digest changed")
    bpy.ops.wm.open_mainfile(filepath=str(scene_path), use_scripts=False, load_ui=False)
    scene = bpy.data.scenes[shot["scene_name"]]
    resolution = shot["resolution"]
    rig = scene.objects["Armature"]
    bones = sorted(bone.name for bone in rig.pose.bones)
    first, last = shot["take_frames"]
    scores = {}
    previous = None
    for frame in range(first, last + 1):
        scene.frame_set(frame)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(depsgraph)
        declared_camera = next(name for start, name in reversed(shot["camera_cuts"]) if start <= frame)
        if camera.name != declared_camera:
            raise ValueError(f"Camera binding changed at frame {frame}")
        matrix = camera.calc_matrix_camera(depsgraph, x=resolution[0], y=resolution[1])
        matrix @= camera.matrix_world.normalized().inverted()
        evaluated_rig = rig.evaluated_get(depsgraph)
        points = [evaluated_rig.matrix_world @ evaluated_rig.pose.bones[name].head for name in bones]
        if previous is not None and previous[0] == camera.name:
            _, old_matrix, old_points = previous
            subject, camera_motion = [], []
            for old, new in zip(old_points, points, strict=True):
                initial = project(old_matrix, old, resolution)
                camera_only = project(matrix, old, resolution)
                final = project(matrix, new, resolution)
                if initial is not None and camera_only is not None and final is not None:
                    camera_motion.append(math.dist(initial, camera_only))
                    subject.append(math.dist(camera_only, final))
            if len(subject) >= 3:
                scores[frame] = (rms(camera_motion), rms(subject))
        previous = (camera.name, matrix, points)

    rank = []
    for length in range(24, 49):
        for start in range(first, last - length + 2):
            end = start + length - 1
            if not (end < shot["excerpt_frames"][0] or start > shot["excerpt_frames"][1]):
                continue
            rows = [scores.get(frame) for frame in range(start + 1, end + 1)]
            if None in rows:
                continue
            camera_mean, subject_mean = [math.fsum(values) / len(rows) for values in zip(*rows, strict=True)]
            rank.append((max(camera_mean, subject_mean), start, end, camera_mean, subject_mean))
    rank.sort(key=lambda row: (-row[0], row[1], row[2]))
    score, start, end, camera_mean, subject_mean = rank[0]
    camera = next(name for first, name in reversed(shot["camera_cuts"]) if first <= start)
    selection = {
        "rule": "Search every 24–48 frame inclusive window outside Reaction, within a single camera cut. "
                "Rank by the larger of mean camera-only and mean subject-only per-transition RMS "
                "screen displacement of Armature joint heads. Compare only anchors on screen in "
                "all three projections, with at least three eligible anchors per transition. "
                "Break ties by earliest start, then earliest end.",
        "camera": camera,
        "windows_ranked": len(rank),
        "camera_mean_px_per_frame": camera_mean,
        "subject_mean_px_per_frame": subject_mean,
        "winning_score_px_per_frame": score,
        "armature_joint_count": len(bones),
        "reaction_shot_sha256": hashlib.sha256(SHOT.read_bytes()).hexdigest(),
    }
    shot["excerpt_frames"] = [start, end]
    shot["selection"] = selection
    with destination.open("x") as output:
        json.dump(shot, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main(*(Path(argument) for argument in sys.argv[sys.argv.index("--") + 1:]))
