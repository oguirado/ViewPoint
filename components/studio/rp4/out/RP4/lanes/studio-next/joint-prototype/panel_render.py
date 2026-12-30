"""Render matched continuous 24 fps proxies for the blind panel on CPU."""
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import sys

import bpy


ROOT = Path(__file__).resolve().parent
OUT = ROOT/"evidence/panel-movies"
OUT.mkdir(exist_ok=True)
SCENE = bpy.context.scene
SPEC = json.loads(SCENE["sn_b_joint"])
ASSEMBLY = bpy.data.collections[SPEC["collection"]]
INCUMBENT = [bpy.data.objects[name] for name in SPEC["incumbent_objects"]]
SCENE.render.resolution_x, SCENE.render.resolution_y = 384, 216
SCENE.render.resolution_percentage = 100
SCENE.eevee.taa_render_samples = 1
SCENE.render.threads_mode, SCENE.render.threads = "FIXED", 4
SCENE.render.image_settings.file_format = "PNG"
SCENE.render.image_settings.color_mode = "RGB"


def digest(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def checkpoint():
    line = next(line for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemAvailable:"))
    if int(line.split()[1])*1024 < 20*1024**3:
        raise RuntimeError("RAM checkpoint during continuous panel rendering")


candidate = digest(bpy.data.filepath)
scratch = OUT/f".{candidate}"
scratch.mkdir(exist_ok=True)
movies = {}
args = sys.argv[sys.argv.index("--")+1:]
routes = tuple(args) or ("articulated", "incumbent")
if any(route not in ("articulated", "incumbent") for route in routes):
    raise ValueError("unknown panel movie route")
for route in routes:
    ASSEMBLY.hide_render = route == "incumbent"
    for obj in INCUMBENT:
        obj.hide_render = route != "incumbent"
    sequence = scratch/route
    sequence.mkdir(exist_ok=True)
    for frame in range(SCENE.frame_start,SCENE.frame_end+1):
        checkpoint()
        frame_path = sequence/f"{frame:04d}.png"
        if frame_path.is_file():
            continue
        SCENE.frame_set(frame)
        pending = sequence/"pending.png"
        SCENE.render.filepath = str(pending)
        bpy.ops.render.render(write_still=True)
        pending.rename(frame_path)
    intermediate = scratch/f"{route}.mp4"
    subprocess.run(["/usr/bin/ffmpeg","-loglevel","error","-y","-threads","4","-framerate","24",
                    "-start_number",str(SCENE.frame_start),"-i",str(sequence/"%04d.png"),"-map_metadata","-1",
                    "-c:v","libx264","-threads","4","-preset","veryfast","-crf","15","-pix_fmt","yuv420p",
                    "-movflags","+faststart",str(intermediate)],check=True)
    track = subprocess.check_output(["/usr/bin/ffprobe","-v","error","-select_streams","v:0","-show_frames",
                                      "-show_entries","frame=pts","-of","json",str(intermediate)])
    pts = [row["pts"] for row in json.loads(track)["frames"]]
    expected = SCENE.frame_end-SCENE.frame_start+1
    if len(pts) != expected or pts != list(range(0,512*expected,512)):
        raise RuntimeError(f"movie frame or PTS mismatch: {route}")
    identifier = digest(intermediate)[:16]
    destination = OUT/f"{identifier}.mp4"
    intermediate.replace(destination)
    movies[route] = {"movie":str(destination.relative_to(ROOT)),"sha256":digest(destination),"frames":len(pts),
                     "first_pts":pts[0],"last_pts":pts[-1],"pts_step":512,"time_base":"1/12288",
                     "width":384,"height":216,"camera":SCENE.camera.name,"fps":24}
    (OUT/f"{route}.json").write_text(json.dumps({"candidate_sha256":candidate,"route":route,
                                                **movies[route]},sort_keys=True,indent=2)+"\n")
