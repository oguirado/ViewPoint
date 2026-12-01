#!/usr/bin/env python3
"""Assemble full-density head plates, the Reaction, and the operator review."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent/"cine2"/"take.mp4"
EVIDENCE = ROOT/"evidence"
RUNTIME = ROOT/".runtime"
DELIVERY = RUNTIME/"delivery"
TAKE = ROOT/"take.mp4"
REVIEW = ROOT/"REVIEW_blind.mp4"
KEY = ROOT/"KEY_operator.json"
SIZE = (1920,1080)
FRAME_COUNT = 288
FPS = 24
PATCH_LAST = 202
REACTION_FIRST = 240
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FFMPEG = ["ffmpeg","-hide_banner","-nostdin","-v","error","-xerror"]
COLOR = ["-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709","-color_range","tv"]
ENCODE = ["-an","-c:v","libx264","-threads","4","-preset","fast","-crf","12",
          "-pix_fmt","yuv420p",*COLOR,"-video_track_timescale","24000",
          "-movflags","+faststart","-map_metadata","-1"]
FFMPEG_ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC")


def save_json(path, data):
    tmp = path.with_suffix(".pending")
    tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")
    tmp.replace(path)


def delivery_rows():
    rows = [json.loads(line) for line in (EVIDENCE/"delivery-frames.jsonl").read_text().splitlines()]
    indexed = {row["frame"]:row for row in rows}
    expected = set(range(1,PATCH_LAST+1)) | set(range(REACTION_FIRST,FRAME_COUNT+1))
    if expected != indexed.keys() or len(rows) != len(expected):
        raise ValueError("incomplete or duplicate render receipts")
    for frame,row in indexed.items():
        box = row["box"]
        expected_camera = ("CINE A · Notice" if frame < 55 else "CINE B · Approach"
                           if frame < 203 else "CINE E · Reaction")
        if row["camera"] != expected_camera:
            raise ValueError(f"unexpected scene camera at frame {frame}")
        if frame <= PATCH_LAST:
            if not box or len(box) != 4:
                raise ValueError(f"missing head plate for frame {frame}")
            left,top,right,bottom = box
            max_fraction = .22 if 8 <= frame <= 51 else .13
            if not (0 <= left < right <= 1920 and 0 <= top < bottom <= 1080
                    and (right-left)*(bottom-top) <= 1920*1080*max_fraction):
                raise ValueError(f"out-of-range head plate {box} for frame {frame}")
        elif box is not None:
            raise ValueError(f"Reaction frame {frame} must have full resolution")
    return indexed


def decode_command(path, filters=(), fmt="rgb24"):
    command = FFMPEG + ["-threads","2","-i",str(path),"-map","0:v:0","-an","-filter_threads","2"]
    if filters:
        command += ["-vf",",".join(filters)]
    return command + ["-pix_fmt",fmt,"-f","rawvideo","pipe:1"]


def frame_alpha(box):
    left,top,right,bottom = box
    width,height = SIZE
    fade = 24
    horizontal = np.ones(right-left,dtype=np.float32)
    vertical = np.ones(bottom-top,dtype=np.float32)
    if left:
        horizontal[:fade] = np.linspace(0,1,fade)
    if right < width:
        horizontal[-fade:] = np.linspace(1,0,fade)
    if top:
        vertical[:fade] = np.linspace(0,1,fade)
    if bottom < height:
        vertical[-fade:] = np.linspace(1,0,fade)
    return vertical[:,None]*horizontal[None,:]


def to_bt709(rgb):
    """Return limited-range BT.709 channels before chroma subsampling."""
    red,green,blue = rgb.transpose(2,0,1)
    luma = .2126*red + .7152*green + .0722*blue
    return (16 + (219/255)*luma,
            128 + (224/255)*(blue-luma)/(2*(1-.0722)),
            128 + (224/255)*(red-luma)/(2*(1-.2126)))


def quantize(channel):
    return np.rint(channel).clip(0,255).astype(np.uint8)


def half(channel):
    height,width = channel.shape
    return channel.reshape(height//2,2,width//2,2).mean(axis=(1,3))


def render_rgb(frame, size):
    with Image.open(DELIVERY/f"{frame:04d}.png") as plate:
        if plate.size != size:
            raise ValueError(f"frame {frame} has crop {plate.size}, expected {size}")
        return np.asarray(plate.convert("RGB"),dtype=np.float32)


def render_full(frame):
    y,u,v = to_bt709(render_rgb(frame,SIZE))
    return quantize(y).tobytes()+quantize(half(u)).tobytes()+quantize(half(v)).tobytes()


def render_plate(raw,frame,box):
    left,top,right,bottom = box
    alpha = frame_alpha(box)
    yuv = to_bt709(render_rgb(frame,(right-left,bottom-top)))
    frame_data = bytearray(raw)
    width,height = SIZE
    luma_count = width*height
    planes = np.frombuffer(frame_data,dtype=np.uint8)
    luma = planes[:luma_count].reshape(height,width)[top:bottom,left:right]
    luma[:] = quantize(luma*(1-alpha)+yuv[0]*alpha)
    # Preserve the source chroma outside the feather even on odd crop boundaries.
    pad = ((top%2,bottom%2),(left%2,right%2))
    alpha_half = half(np.pad(alpha,pad))
    for i in (0,1):
        a = luma_count+i*luma_count//4
        b = a+luma_count//4
        plane = planes[a:b].reshape(height//2,width//2)
        zone = plane[top//2:(bottom+1)//2,left//2:(right+1)//2]
        color = half(np.pad(yuv[i+1]*alpha,pad))
        zone[:] = quantize(zone*(1-alpha_half)+color)
    return frame_data


def take():
    rows = delivery_rows()
    decoder = decode_command(BASE,fmt="yuv420p")
    pending = RUNTIME/"take.pending.mp4"
    encode = FFMPEG + ["-y","-filter_threads","2","-f","rawvideo","-pix_fmt","yuv420p","-s","1920x1080",
                        "-r","24","-i","pipe:0",*ENCODE,str(pending)]
    source = subprocess.Popen(decoder,stdout=subprocess.PIPE,env=FFMPEG_ENV)
    target = subprocess.Popen(encode,stdin=subprocess.PIPE,env=FFMPEG_ENV)
    try:
        byte_count = SIZE[0]*SIZE[1]*3//2
        for frame in range(1,FRAME_COUNT+1):
            raw = source.stdout.read(byte_count)
            if len(raw) != byte_count:
                raise ValueError(f"source stream truncated at frame {frame}")
            if frame >= REACTION_FIRST:
                raw = render_full(frame)
            elif frame <= PATCH_LAST:
                raw = render_plate(raw,frame,rows[frame]["box"])
            target.stdin.write(raw)
        if source.stdout.read(1):
            raise ValueError("source exceeds expected frame count")
    finally:
        source.stdout.close()
        target.stdin.close()
        source_rc = source.wait()
        target_rc = target.wait()
        save_json(EVIDENCE/"take-commands.json",[
            {"command":decoder,"rc":source_rc},{"command":encode,"rc":target_rc}
        ])
    if source_rc or target_rc:
        raise RuntimeError("FFmpeg take assembly failed")
    pending.replace(TAKE)


def frames_at(path, frames):
    wanted = "+".join(f"eq(n\\,{f-1})" for f in sorted(frames))
    command = FFMPEG + ["-threads","2","-i",str(path),"-an","-filter_threads","2","-vf",
                        f"select={wanted}","-fps_mode","passthrough","-c:v","png","-threads","2",
                        "-f","image2pipe","pipe:1"]
    # PIL can read each complete PNG from the stream once the chunk lengths are parsed.
    data = subprocess.check_output(command,env=FFMPEG_ENV)
    result = {}
    start = 0
    import io
    for frame in sorted(frames):
        end = start+8
        if data[start:end] != b"\x89PNG\r\n\x1a\n":
            raise RuntimeError(f"missing PNG signature for frame {frame}")
        while True:
            length = int.from_bytes(data[end:end+4],"big")
            token = data[end+4:end+8]
            end += length + 12
            if token == b"IEND":
                break
            if end >= len(data):
                raise RuntimeError("short PNG stream")
        with Image.open(io.BytesIO(data[start:end])) as image:
            result[frame] = image.convert("RGB")
        start = end
    if start != len(data):
        raise RuntimeError("extra image payload")
    return result


def sheets():
    reference = frames_at(BASE,[251,259,266])
    rendered = frames_at(TAKE,[29,127,215,232,251,259,266])
    reference[259].save(ROOT/"before-reaction.png")
    rendered[259].save(ROOT/"after-reaction.png")
    font = ImageFont.truetype(FONT,22)
    style = (18,21,28)
    comparison = Image.new("RGB",(1584,1476),style)
    d = ImageDraw.Draw(comparison)
    for col,label in enumerate(("Cine2","Face revision")):
        d.text((20+col*784,10),label,fill=(232,240,246),font=font)
    for row,frame in enumerate((251,259,266)):
        for col,images in enumerate((reference,rendered)):
            comparison.paste(images[frame].resize((764,430),Image.Resampling.LANCZOS),
                             (20+784*col,46+477*row))
        d.text((20,481+477*row),f"Reaction  ·  frame {frame}",fill=(184,202,216),font=font)
    comparison.save(ROOT/"before-after-reaction.png")
    sheet = Image.new("RGB",(1560,650),style)
    d = ImageDraw.Draw(sheet)
    shots = [(29,"Notice",32),(127,"Approach",43),(215,"Contact",63),
             (232,"Ignition",52),(259,"Reaction",75)]
    for index,(frame,label,lens) in enumerate(shots):
        x = 20 + index*513 if index < 3 else 276+(index-3)*513
        y = 20 if index < 3 else 334
        sheet.paste(rendered[frame].resize((494,278),Image.Resampling.LANCZOS),(x,y))
        d.text((x,y+282),f"{label}  ·  {lens} mm",fill=(232,240,246),font=font)
    sheet.save(ROOT/"contact-sheet.png")
    save_json(EVIDENCE/"still-frames.json",{
        "source_paths":[str(BASE),str(TAKE)],
        "before_after":[251,259,266], "standalone_pair":259,
        "contact_sheet":[{"frame":f,"shot":name,"lens_mm":lens} for f,name,lens in shots],
    })


def review():
    # The command and log receipts never disclose the randomized input order.
    if KEY.exists() or REVIEW.exists():
        raise FileExistsError("an original blind review or key already exists")
    order = (0,1) if secrets.randbits(1) else (1,0)
    pending = RUNTIME/"review.pending.mp4"
    label = ("drawtext=fontfile="+FONT+":fontsize=46:fontcolor=white:x=54:y=39:"
             "box=1:boxcolor=black@0.85:boxborderw=14")
    selected = [f"[{slot}:v]setpts=PTS-STARTPTS,{label}:text={letter}[{letter}]"
                for slot,letter in zip(order,("X","Y"))]
    graph = ";".join((*selected,"[X][Y]concat=n=2:v=1:a=0[review]"))
    command = FFMPEG+["-y","-filter_complex_threads","2","-threads","2","-i",str(BASE),
                      "-threads","2","-i",str(TAKE),"-filter_complex",graph,
                      "-map","[review]",*ENCODE,str(pending)]
    # A failed private filter is never echoed with its selected input order.
    rc = subprocess.call(command,stderr=subprocess.DEVNULL,env=FFMPEG_ENV)
    save_json(EVIDENCE/"review-command.json",
              {"command":["python3","assemble.py","review"],"rc":rc})
    if rc:
        raise RuntimeError(f"blind review encoder returned {rc}")
    key = {letter:("cine2/take.mp4","face/take.mp4")[slot]
           for slot,letter in zip(order,("X","Y"))}
    key.update({"schema":"rp4.sn-v-face.operator-key/v1","nonce":secrets.token_hex(32)})
    fd = os.open(KEY,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    try:
        with os.fdopen(fd,"w") as result:
            json.dump(key,result,indent=2)
            result.write("\n")
        pending.replace(REVIEW)
    except BaseException:
        KEY.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    {"take":take,"sheets":sheets,"review":review}[sys.argv[1]]()
