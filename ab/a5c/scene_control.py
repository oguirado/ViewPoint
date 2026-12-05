# SPDX-License-Identifier: AGPL-3.0-only
"""Isolate depth of field and the CRT light ramp in unsaved scene copies."""
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture import AB, M, PREREG, R, RUN, START, prior
from filters import COLD, render_stage
from inspect_scene import bind

SAMPLES = 48
CONTROL_ARMS = ("dof-off", "crt-lights-held")
FRAMES = [249, 250, 251, 258, 259, 260]
LIGHTS = ("CINE · CRT practical", "CINE · CRT table spill")


def render_worker(job):
    from viewpoint.episode_local import episode_shot as retained

    open_scene = retained.open_scene
    info = M.read(job)

    def override(path):
        scene = open_scene(path)
        reading = {"variant": info["variant"], "changes": {}}
        if info["variant"] == "dof-off":
            camera = scene.objects["CINE E · Reaction"].data
            M.require(camera.dof.use_dof, "HOLD_EVIDENCE", "DOF originally active")
            camera.dof.use_dof = False
            reading["changes"][camera.name] = {"dof_use_dof": camera.dof.use_dof}
        elif info["variant"] == "camera-held":
            import bpy

            scene.frame_set(250)
            camera = scene.camera
            matrix = camera.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()
            camera.animation_data_clear()
            camera.constraints.clear()
            camera.parent = None
            camera.matrix_world = matrix
            reading["changes"][camera.name] = {"held_at_frame": 250, "world_matrix": [list(row) for row in matrix]}
        else:
            scene.frame_set(250)
            for name in LIGHTS:
                light = scene.objects[name].data
                energy = light.energy
                light.animation_data_clear()
                light.energy = energy
                reading["changes"][name] = {"held_at_frame": 250, "energy": light.energy}
        M.write(job.parent / "intervention.json", reading)
        return scene

    retained.open_scene = override
    prior.blender_worker(job, "passes")


def collect(stage, variants):
    shot, scene, _ = bind()
    target = RUN / stage
    target.mkdir()
    started = time.time_ns()
    M.require(M.digest(PREREG) == M.read(START)["prereg_sha256"] and M.read(START)["started_ns"] < started,
              "HOLD_PREREG", "study start seal")
    shutil.copytree(COLD.parent / "cuda-cache", target / "cuda-cache")
    arms = {}
    for variant in variants:
        phase = target / variant
        phase.mkdir()
        job = phase / "job.json"
        M.write(job, {"shot": shot, "scene": str(scene), "frames": FRAMES,
                      "samples": SAMPLES, "oidn": False, "variant": variant})
        argv = R.launch.studio_retained_shot_argv(Path(__file__), job, "prod-gpu", shot["threads"])
        _, seconds, rss, scope = R.invoke(argv, phase, [AB, R.STUDIO_RUNTIME, R.QA, scene.parent],
                                          "prod-gpu", phase / "blender.log", timeout=240)
        passes = M.read(phase / "passes.json")
        native = M.device_log(phase / "blender.log", "prod-gpu", passes["device"], FRAMES, SAMPLES)
        paths = ["job.json", "intervention.json", "passes.json", "blender.log"]
        paths += [f"frames/{f:04d}/{name}" for f in FRAMES
                  for name in ("beauty.exr", "albedo.exr", "normal.exr", "native.png")]
        arms[variant] = {"argv": argv, "wall_s": seconds, "scope": scope, "rss_kib": rss,
                         "native_cuda": native["frame_device_handles"],
                         "files": {name: M.digest(phase / name) for name in paths}}
    prior.atomic_once(target / "receipt.json", {
        "prereg_sha256": M.digest(PREREG), "start_sha256": M.digest(START), "started_ns": started,
        "finished_ns": time.time_ns(), "scene_sha256": M.digest(scene), "frames": FRAMES,
        "samples": SAMPLES, "arms": arms,
    }, 0o444)
    render_stage(stage)


if __name__ == "__main__":
    if "--" in sys.argv:
        render_worker(Path(sys.argv[sys.argv.index("--") + 2]))
    else:
        if sys.argv[1:] == ["camera"]:
            collect("camera-control", ("camera-held",))
        else:
            collect("scene-control", CONTROL_ARMS)
