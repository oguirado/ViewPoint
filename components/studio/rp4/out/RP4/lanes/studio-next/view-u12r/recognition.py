"""Measure optical separation of the PLAY silhouette before full production."""
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

from contract import EVIDENCE, HEIGHT, INSERT, RUNTIME, WIDTH, read, sha, write


def polygon(points):
    mask = Image.new("1",(WIDTH,HEIGHT))
    ImageDraw.Draw(mask).polygon([tuple(point) for point in points],fill=1)
    return np.asarray(mask)


def shape_masks(vertices):
    xy = np.array(vertices)
    center = xy.mean(axis=0)
    inside = polygon(center + (xy-center)*.80)
    outer = polygon(center + (xy-center)*1.25)
    middle = polygon(center + (xy-center)*1.10)
    tri = polygon(xy)
    x0,y0 = xy.min(axis=0)
    x1,y1 = xy.max(axis=0)
    reverse = xy.copy()
    reverse[:,0] = x0+x1-reverse[:,0]
    backwards = polygon(reverse)
    guard = outer & ~middle
    crop = polygon([[x0,y0],[x1,y0],[x1,y1],[x0,y1]]) | outer
    return inside, guard, tri, backwards, crop


def stats(path,vertices):
    with Image.open(path) as image:
        if image.size != (WIDTH,HEIGHT):
            raise ValueError(f"{path.name} is not the delivery crop")
        im = np.asarray(image.convert("RGB"),dtype=np.float32)
    luma = im @ np.array((.2126,.7152,.0722),dtype=np.float32)
    inside, guard, tri, backwards, crop = shape_masks(vertices)
    # The mirrored triangle occupies much of the same region. Compare only the
    # non-overlapping lobes so brightness alone cannot pass the oriented test.
    contrast = float(luma[inside].mean()-luma[guard].mean())
    orientation = float(luma[tri & ~backwards].mean()-luma[backwards & ~tri].mean())
    bright = float(luma[crop].mean())
    return {"edge_contrast_luma":contrast,"right_over_left_template_luma":orientation,
            "matched_region_mean_luma":bright,"recognized":contrast >= 18 and orientation >= 15}


def pilot():
    design = read(RUNTIME/"design/projection.json")
    frame = INSERT+2
    files = {"candidate": RUNTIME/"renders"/f"{frame:04d}.png","uniform":RUNTIME/"uniform.png"}
    vertices = design["insert_frames"][str(frame)]["vertices_px"]
    rows = {name: {**stats(path,vertices),"sha256":sha(path)} for name,path in files.items()}
    difference = abs(rows["candidate"]["matched_region_mean_luma"]-rows["uniform"]["matched_region_mean_luma"])
    # The row always records a pixel-level match, even if a fixture needs recalibration.
    write(EVIDENCE/"pilot.json", {"candidate_scene_sha256":design["candidate_scene_sha256"],
          "analysis_sha256":sha(Path(__file__)), "frame":frame,"frames_at_native_speed":len(design["insert_frames"]),
          "pulse_dwell_seconds":len(design["insert_frames"])/design["fps"],
          "uniform_mean_luma_delta":difference,"brightness_match":difference <= 4,
          "recognition_pass": rows["candidate"]["recognized"] and not rows["uniform"]["recognized"], **rows})
    return 0 if rows["candidate"]["recognized"] and not rows["uniform"]["recognized"] and difference <= 4 else 3


if __name__ == "__main__":
    sys.exit(pilot())
