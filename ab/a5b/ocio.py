# SPDX-License-Identifier: AGPL-3.0-only
"""Reapply the retained compositor's opaque MIX before Blender's display save."""
import os
from pathlib import Path
import sys
import time

WORKER = Path(__file__).resolve()
sys.path.insert(0, str(WORKER.parent))
from evaluate import AB, M, R, RUN, a4, prior, receipt_pin


REPAIR = RUN / "ocio-repair"


def retained_mix(tree):
    composites = [node for node in tree.nodes if node.type == "COMPOSITE"]
    M.require(len(composites) == 1 and len(composites[0].inputs["Image"].links) == 1,
              "HOLD_COLOR", "one retained compositor output")
    composite = composites[0]
    mix = composite.inputs["Image"].links[0].from_node
    M.require(mix.type == "MIX_RGB" and not mix.mute and mix.blend_type == "MIX"
              and not mix.use_alpha and not mix.use_clamp and not mix.inputs[0].is_linked
              and not tree.animation_data and not composite.inputs["Alpha"].is_linked,
              "HOLD_COLOR", "retained opaque compositor MIX")
    return mix.inputs[0].default_value


def worker(job_path):
    import bpy
    from denoise import display_scene, save_display
    from viewpoint.episode_local import episode_shot as retained

    job = M.read(job_path)
    shot, source_path = job["shot"], Path(job["scene"])
    M.require(bpy.app.background and bpy.app.version == (4, 0, 2)
              and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"))
              and M.digest(source_path) == shot["source"]["scene_sha256"],
              "HOLD_COLOR", "headless Blender and source scene")
    source = retained.open_scene(source_path)
    prior.image_settings(source.render)
    source.render.threads_mode, source.render.threads = "FIXED", shot["threads"]
    M.require(source.use_nodes and source.render.use_compositing and not source.render.film_transparent
              and retained.display_settings(source) == shot["display"], "HOLD_COLOR", "retained display")
    width, height = shot["resolution"]
    scene, image = display_scene(bpy, source, width, height)
    tree = scene.node_tree
    composite = next(node for node in tree.nodes if node.type == "COMPOSITE")
    factor = retained_mix(source.node_tree)
    mix = tree.nodes.new("CompositorNodeMixRGB")
    mix.inputs[0].default_value = factor
    # Apply the same floating-point MIX arithmetic to the selected opaque PFM
    # on both inputs. This leaves its intended linear color mathematically unchanged.
    for socket in mix.inputs[1:]:
        tree.links.new(image.outputs["Image"], socket)
    tree.links.new(mix.outputs["Image"], composite.inputs["Image"])
    rows = []
    for entry in job["inputs"]:
        frame, pfm = entry["frame"], Path(entry["path"])
        M.require(M.digest(pfm) == entry["sha256"], "HOLD_COLOR", f"selected linear PFM at {frame}")
        source.frame_set(frame)
        scene.frame_set(frame)
        M.require(retained_mix(source.node_tree) == factor
                  and retained.display_settings(source) == retained.display_settings(scene) == shot["display"]
                  and scene.render.dither_intensity == source.render.dither_intensity,
                  "HOLD_COLOR", f"retained MIX, OCIO and dither at {frame}")
        png = job_path.parent / "frames" / f"{frame:04d}.png"
        save_display(bpy, scene, image, png, pfm, {"stages": []}, width, height, M.require)
        rows.append({"frame": frame, "input_sha256": entry["sha256"], "png_sha256": M.digest(png)})
    M.write(job_path.parent / "post.json", {
        "display": retained.display_settings(scene), "dither": scene.render.dither_intensity,
        "mix_factor": factor, "frames": rows,
    })


def display_job(source, scene, shot, original):
    name = "filtered.pfm" if original["oidn"] else "beauty.pfm"
    return {"scene": str(scene), "shot": shot, "inputs": [
        {"frame": row["frame"], "path": str(source / "frames" / f'{row["frame"]:04d}' / name),
         "sha256": row["files"][name]} for row in original["post"]["frames"]
    ]}


def run_display(target, source, shot, frames, original):
    target.mkdir(mode=0o700, parents=True)
    (target / "frames").mkdir()
    scene, audio = R.source(shot, prior.PILOT)
    job_path = target / "job.json"
    M.write(job_path, display_job(source, scene, shot, original))
    argv = R.launch.studio_retained_shot_argv(WORKER, job_path, "gate-det", shot["threads"])
    reads = [AB, R.STUDIO_RUNTIME, R.QA, scene.parent]
    started_ns = time.time_ns()
    _, display_s, _, display_scope = R.invoke(argv, target, reads, log=target / "post.log")
    encode = R.encode(shot, frames, target / "frames", audio)
    encode[-1] = str(target / "take.mp4")
    _, encode_s, _, encode_scope = R.invoke(encode, target, [audio.parent], log=target / "encode.log")
    decoded, hashes, _ = M.decode(target / "take.mp4", target, shot, frames, R.capture)
    prior.atomic_once(target / "receipt.json", {
        "schema": "vp3d.a5b-ocio/v1", "source_receipt_sha256": receipt_pin(source),
        "worker_sha256": M.digest(WORKER), "argv": [argv, encode],
        "started_ns": started_ns, "finished_ns": time.time_ns(),
        "display_s": display_s, "encode_s": encode_s, "scopes": [display_scope, encode_scope],
        "decoded": decoded, "frame_digests": hashes, "files": {
            name: M.digest(target / name) for name in ("job.json", "post.json", "post.log", "encode.log", "take.mp4")
        },
    }, 0o444)


def verified_display(target, source, shot, frames, original):
    record = M.read(target / "receipt.json")
    scene, audio = R.source(shot, prior.PILOT)
    job_path = target / "job.json"
    argv = R.launch.studio_retained_shot_argv(WORKER, job_path, "gate-det", shot["threads"])
    encode = R.encode(shot, frames, target / "frames", audio)
    encode[-1] = str(target / "take.mp4")
    job, post = M.read(job_path), M.read(target / "post.json")
    M.require(record["schema"] == "vp3d.a5b-ocio/v1" and record["source_receipt_sha256"] == receipt_pin(source)
              and record["worker_sha256"] == M.digest(WORKER) and record["argv"] == [argv, encode]
              and job == display_job(source, scene, shot, original) and post["display"] == shot["display"]
              and set(record["files"]) == {"job.json", "post.json", "post.log", "encode.log", "take.mp4"}
              and all(M.digest(target / name) == digest for name, digest in record["files"].items())
              and [row["frame"] for row in post["frames"]] == frames,
              "HOLD_COLOR", "reopened OCIO repair inputs and outputs")
    for scope in record["scopes"]:
        a4.scope_ok(scope)
    for output, input_row in zip(post["frames"], job["inputs"], strict=True):
        frame = output["frame"]
        M.require(output["input_sha256"] == input_row["sha256"]
                  and M.digest(target / "frames" / f"{frame:04d}.png") == output["png_sha256"],
                  "HOLD_COLOR", f"reopened OCIO repair frame {frame}")
    return record


if __name__ == "__main__":
    worker(Path(sys.argv[sys.argv.index("--") + 2]))
