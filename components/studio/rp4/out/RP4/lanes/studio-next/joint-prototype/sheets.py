"""Assemble identical-scale views with an orthographic millimeter reference."""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT/"evidence/sheets"
OUT.mkdir(exist_ok=True)
renders = json.loads((ROOT/"evidence/renders/RENDERS.json").read_text())
entries = renders["entries"]
font = ImageFont.load_default(size=15)
small = ImageFont.load_default(size=13)
TITLE = (227,236,240)
MUTED = (159,181,193)
ACCENT = (247,176,84)
BACKGROUND = (22,28,34)


def tiled_image(entry, dims):
    with Image.open(ROOT/entry["file"]) as image:
        return image.convert("RGB").resize(dims, Image.Resampling.LANCZOS)


def sweep(frame, joint, views):
    w = h = 325
    gutter, x0, y0 = 8, 90, 70
    routes = ("incumbent","articulated")
    board = Image.new("RGB", (x0+6*(w+gutter), y0+2*(h+gutter)+36), BACKGROUND)
    draw = ImageDraw.Draw(board)
    label = joint or "Full assembly diagnostic"
    draw.text((12,13), f"GemDroid joint sweep | SET frame {frame:g} | {label}", TITLE, font=font)
    for i, route in enumerate(routes):
        y = y0+i*(h+gutter)
        draw.text((9,y+9), route, TITLE, font=small)
        for e in sorted((e for e in views if e["route"]==route), key=lambda e:e["angle"]):
            x = x0+(e["angle"]-1)*(w+gutter)
            board.paste(tiled_image(e,(w,h)), (x,y))
            if i==0:
                draw.text((x,42), f'{e["azimuth_deg"]}° azimuth  /  {e["elevation_deg"]}° elevation', MUTED, font=small)
                px = 20/e["mm_per_px"]*w/540
                bottom = y0+2*(h+gutter)+9
                draw.line((x,bottom,x+px,bottom), fill=ACCENT, width=2)
                draw.text((x+px+7,bottom-8), "20 mm", MUTED, font=small)
            elif joint:
                draw.text((x+8,y+8), f'{e["max_projected_lip_gap_mm"]:.2f} mm projected lip gap', TITLE, font=small)
    token = f"{int(frame):03d}_{round((frame-int(frame))*100):02d}_{joint or 'full'}"
    board.save(OUT/f"sweep_{token}.png")


def matched_set():
    w,h = (512,288)
    frames = renders["set_anchor_frames"]
    cols = 3
    pair_w = 2*w+20
    pair_h = h+44
    board = Image.new("RGB", (cols*pair_w, ((len(frames)+cols-1)//cols)*pair_h+50), BACKGROUND)
    draw = ImageDraw.Draw(board)
    draw.text((12,16), f'GemDroid | matched SET camera · {renders["camera"]}',
              TITLE, font=font)
    keyed = {(e["set_frame"],e["route"]):e for e in entries if e["kind"]=="matched_set"}
    for i, frame in enumerate(frames):
        y = 50+(i//cols)*pair_h
        x = 10+(i%cols)*pair_w
        draw.text((x,y), f"SET {frame:03d}  ·  incumbent", TITLE, font=font)
        draw.text((x+w+6,y), f"SET {frame:03d}  ·  articulated", TITLE, font=font)
        for j, route in enumerate(("incumbent","articulated")):
            board.paste(tiled_image(keyed[frame,route],(w,h)), (x+j*(w+6),y+24))
    board.save(OUT/"matched_set.png")


for frame, joint in renders["sweep_poses"]:
    sweep(frame, joint, [e for e in entries if e["kind"]=="sweep" and (e["set_frame"], e["joint"])==(frame,joint)])
matched_set()
