"""Mux the verified append and construct a counterbalanced, unlabeled blind."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys

import numpy as np
from PIL import Image, ImageOps

from audio import FFMPEG, FFPROBE, build, pcm, run, verify_prefix
from contract import (END, EVIDENCE, FPS, HEIGHT, INSERT, LAST, RETURN, ROOT, RUNTIME, SPF,
                      WIDTH, CUTS, read, sha, write)
from recognition import stats

VIDEO = ROOT/"take.mp4"
BLIND = ROOT/"REVIEW_blind.mp4"
KEY = ROOT/"KEY_operator.json"
SHEET = ROOT/"contact-sheet.png"
GAP = 12
LIMIT = 25*1024**2
CONTACT, = (f for f,name in read(CUTS)["markers"] if name.endswith("· Contact"))
SHEET_FRAMES = (289, 291, 298, 307, 312, 313, 321, 330, 340, 348)
CODEC = ["-c:v","libx264","-threads:v","4","-preset","fast","-pix_fmt","yuv420p",
         "-color_range","tv","-colorspace","bt709","-color_trc","bt709","-color_primaries","bt709"]
COLOR = "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p"


def video_facts(path, commands):
    stream, = json.loads(run([*FFPROBE,"-count_frames","-select_streams","v:0","-show_entries",
                               "stream=width,height,pix_fmt,nb_read_frames,avg_frame_rate,start_pts,duration_ts,time_base",
                               "-of","json",path],commands).stdout)["streams"]
    return stream


def frame_hashes(path, commands):
    data = run([*FFMPEG,"-threads","2","-i",path,"-map","0:v:0","-an","-threads:v","1",
                "-f","framemd5","pipe:1"],commands).stdout
    return [line.rsplit(b", ",1)[-1].decode() for line in data.splitlines() if not line.startswith(b"#")]


def validate_render(design):
    rows = {}
    renderer = Path(ROOT/"render.py")
    for frame in range(INSERT,END+1):
        png = RUNTIME/"renders"/f"{frame:04d}.png"
        receipt = EVIDENCE/"render"/f"{frame:04d}.json"
        data = read(receipt)
        if (data["scene_sha256"], data["render_sha256"], data["png_sha256"], data["frame"],
                data["variant"]) != (design["candidate_scene_sha256"], sha(renderer), sha(png), frame,"candidate"):
            raise ValueError(f"unverified rendered frame {frame}")
        rows[str(frame)] = sha(receipt)
    return rows


def encode_take(source, sound, commands):
    prefix,tail = RUNTIME/"prefix.mp4",RUNTIME/"append.mp4"
    run([*FFMPEG,"-i",source,"-map","0:v:0","-an","-c:v","copy","-map_metadata","-1",prefix],commands)
    run([*FFMPEG,"-framerate",str(FPS),"-start_number",str(INSERT),"-i",RUNTIME/"renders/%04d.png",
         "-frames:v",str(END-LAST),"-vf",COLOR,"-filter_threads","2",*CODEC,
         "-qp","0","-video_track_timescale","12288",tail],commands)
    playlist = RUNTIME/"picture.ffconcat"
    playlist.write_text("ffconcat version 1.0\nfile prefix.mp4\nduration 12.000\nfile append.mp4\n")
    pending = RUNTIME/"take.pending.mp4"
    run([*FFMPEG,"-f","concat","-safe","1","-i",playlist,"-i",sound,"-map","0:v:0","-map","1:a:0",
         "-c:v","copy","-c:a","alac","-sample_fmt","s16p","-map_metadata","-1",
         "-map_chapters","-1","-video_track_timescale","12288","-movflags","+faststart",pending],commands)
    pending.replace(VIDEO)


def private_choice():
    path = RUNTIME/"blind-order"
    if not path.exists():
        fd = os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as stream:
            stream.write(str(secrets.randbits(1))+"\n")
    if path.stat().st_mode & 0o077:
        raise ValueError("the blind order is publicly readable")
    value = int(path.read_text())
    if value not in (0,1):
        raise ValueError("invalid blind counterbalance")
    return (value,1-value,1-value,value)


def encode_blind(source):
    order = private_choice()
    begins = [CONTACT-1,CONTACT-1]
    ends = [LAST,END]
    filters = []
    for i, (begin,end) in enumerate(zip(begins,ends)):
        filters.extend((f"[{i}:v]trim=start_frame={begin}:end_frame={end},setpts=N/({FPS}*TB),split=2[v{i}a][v{i}b]",
                        f"[{i}:a]atrim=start_sample={begin*SPF}:end_sample={end*SPF},"
                        f"asetpts=N/SR/TB,aformat=sample_fmts=s16,asplit=2[a{i}a][a{i}b]"))
    counts = [0,0]
    clips = []
    for i in order:
        branch = "ab"[counts[i]]
        counts[i] += 1
        clips.append(f"[v{i}{branch}][a{i}{branch}]")
    for k in range(len(order)):
        filters.extend((f"color=black:s={WIDTH}x{HEIGHT}:r={FPS},trim=end_frame={GAP}[vg{k}]",
                        f"anullsrc=r=48000:cl=stereo,atrim=end_sample={GAP*SPF}[ag{k}]"))
    filters.append("".join(f"{clip}[vg{k}][ag{k}]" for k,clip in enumerate(clips))+"concat=n=8:v=1:a=1[v][a]")
    commands = []
    pending = RUNTIME/"review.pending.mp4"
    for crf in (17,20,23,26):
        run([*FFMPEG,"-threads","2","-i",source,"-threads","2","-i",VIDEO,
             "-filter_complex_threads","2","-filter_complex",";".join(filters),"-map","[v]","-map","[a]",
             *CODEC,"-crf",str(crf),"-r",str(FPS),"-c:a","alac","-sample_fmt","s16p","-map_metadata","-1",
             "-map_chapters","-1","-movflags","+faststart",pending],commands)
        if pending.stat().st_size <= LIMIT:
            pending.replace(BLIND)
            break
    else:
        raise ValueError("blind exceeds 25 MiB")
    position = 1
    segments = []
    for i in order:
        length = ends[i]-begins[i]
        segments.append({"take":("U11","U12R")[i],"blind_start_frame":position,
                         "blind_end_frame":position+length-1,"source_frames":[begins[i]+1,ends[i]],
                         "gap_frames":GAP})
        position += length+GAP
    tmp = KEY.with_suffix(".pending")
    fd = os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,"w") as stream:
        json.dump({"schema":"rp4.sn-view-u12r.review-key/v1","operator_only":True,
                   "comparison":"X/Y 15","review_sha256":sha(BLIND),"segments":segments,
                   "private_encode_commands":commands},stream,indent=2)
        stream.write("\n")
    tmp.chmod(0o600)
    tmp.replace(KEY)
    return {"size_bytes":BLIND.stat().st_size,"sha256":sha(BLIND),"segments":len(order),
            "contact_entry_frame":CONTACT,"fps":FPS,"matched_post_playback_gap_frames":GAP,
            "counterbalance":"ABBA or BAAB","private_command_receipt_sha256":sha(KEY),
            "encode_attempt_rcs":[row["rc"] for row in commands]}


def rgb_frames(path, frames, name, commands):
    folder = RUNTIME/name
    folder.mkdir(exist_ok=True)
    expression = "+".join(f"eq(n\\,{n-1})" for n in frames)
    color = "scale=in_color_matrix=bt709:in_range=tv:out_range=pc:flags=accurate_rnd+full_chroma_int"
    run([*FFMPEG,"-threads","2","-i",path,"-an","-filter_threads","2","-vf",
         f"select={expression},{color}","-fps_mode","vfr","-pix_fmt","rgb24","-threads:v","2",
         folder/"%04d.png"],commands)
    return {f:folder/f"{i:04d}.png" for i,f in enumerate(frames,1)}


def verify_blind(source, commands):
    facts = video_facts(BLIND,commands)
    key = read(KEY)
    clips = key["segments"]
    order = [c["take"] for c in clips]
    if KEY.stat().st_mode & 0o077 or order not in (
            ["U11","U12R","U12R","U11"],["U12R","U11","U11","U12R"]):
        raise ValueError("blind has an invalid or public counterbalance")
    if key["review_sha256"] != sha(BLIND):
        raise ValueError("blind hash and key do not match")
    count = clips[-1]["blind_end_frame"]+GAP
    if (facts["nb_read_frames"],facts["width"],facts["height"],facts["avg_frame_rate"]) != (
            str(count),WIDTH,HEIGHT,f"{FPS}/1"):
        raise ValueError("blind timing or crop changed")
    decoded = pcm(BLIND,commands)
    if len(decoded) != count*SPF*4:
        raise ValueError("blind audio length differs from its video")
    sources = {"U11": pcm(source,commands,LAST*SPF),"U12R": pcm(VIDEO,commands,END*SPF)}
    edges = [c[k] for c in clips for k in ("blind_start_frame","blind_end_frame")]
    gap_starts = [c["blind_end_frame"]+1 for c in clips]
    pictures = rgb_frames(BLIND,sorted(edges+gap_starts),"blind-verification",commands)
    entry = rgb_frames(source,[CONTACT],"incumbent-entry",commands)[CONTACT]
    end_frames = {"U11":rgb_frames(source,[LAST],"incumbent-exit",commands)[LAST],
                  "U12R":rgb_frames(VIDEO,[END],"candidate-exit",commands)[END]}
    for c in clips:
        start, stop = c["blind_start_frame"], c["blind_end_frame"]
        a,b = c["source_frames"]
        if a != CONTACT or stop-start != b-a or c["gap_frames"] != GAP:
            raise ValueError("blind segment was cut or padded")
        expected = sources[c["take"]][(a-1)*SPF*4:b*SPF*4]
        if decoded[(start-1)*SPF*4:stop*SPF*4] != expected or any(
                decoded[stop*SPF*4:(stop+GAP)*SPF*4]):
            raise ValueError("blind segment gain, cue or gap changed")
        for f,ref in ((start,entry),(stop,end_frames[c["take"]])):
            with Image.open(ref) as expected, Image.open(pictures[f]) as actual:
                diff = np.abs(np.asarray(expected,dtype=float)-np.asarray(actual,dtype=float)).mean()
                if diff > 4:
                    raise ValueError(f"blind endpoint image differs by {diff:.3f}")
        with Image.open(pictures[stop+1]) as gap:
            if np.asarray(gap).max() > 5:
                raise ValueError("blind visual gap is not black")
    metadata = json.loads(run([*FFPROBE,"-show_chapters","-show_format","-of","json",BLIND],commands).stdout)
    if metadata["chapters"] or any(k.lower() in metadata["format"].get("tags",{}) for k in (
            "title","description","comment")):
        raise ValueError("blind carries chapter or label metadata")
    return {"frame_count":count,"gain_and_gap_verified":True,
            "crop_and_segment_endpoints_verified":True,"labels_or_chapters":False}


def make_sheet(frames):
    canvas = Image.new("RGB",(5*384,2*216))
    for i,f in enumerate(SHEET_FRAMES):
        with Image.open(frames[f]) as image:
            canvas.paste(ImageOps.contain(image,(384,216),Image.Resampling.LANCZOS),(i%5*384,i//5*216))
    canvas.save(SHEET)


def main(source):
    commands = []
    design = read(RUNTIME/"design/projection.json")
    rows = validate_render(design)
    sound = build(source,[])
    encode_take(source,sound,commands)
    facts = video_facts(VIDEO,commands)
    if (facts["nb_read_frames"],facts["width"],facts["height"],facts["avg_frame_rate"],
            facts["start_pts"],facts["duration_ts"],facts["time_base"]) != (
            str(END),WIDTH,HEIGHT,f"{FPS}/1",0,END*512,"1/12288"):
        raise ValueError(f"take raster or timing differs from delivery: {facts}")
    original = frame_hashes(source,commands)
    revised = frame_hashes(VIDEO,commands)
    if len(original) != LAST or len(revised) != END or original != revised[:LAST]:
        raise ValueError("decoded incumbent frames changed")
    prefix_hash = hashlib.sha256("\n".join(original).encode()).hexdigest()
    sound_facts = verify_prefix(source,VIDEO,commands)
    indexes = sorted(set(range(INSERT,RETURN))|set(SHEET_FRAMES))
    photos = rgb_frames(VIDEO,indexes,"take-check",commands)
    readings = {str(f): stats(photos[f],design["insert_frames"][str(f)]["vertices_px"])
                for f in range(INSERT,RETURN)}
    if not all(row["recognized"] for row in readings.values()):
        write(EVIDENCE/"decoded-recognition-hold.json",readings)
        raise ValueError("the PLAY silhouette fails in the delivered insert")
    make_sheet(photos)
    result = encode_blind(source)
    result.update(verify_blind(source,commands))
    write(EVIDENCE/"media.json",{"rc":0,"format":facts,"same_decoded_prefix_frames":LAST,
          "prefix_framemd5_sha256":prefix_hash,"sound":sound_facts,"recognition":readings,
          "blind":result,"render_witnesses":rows,"commands":commands,
          "artifact_sha256":{path.name:sha(path) for path in (VIDEO,BLIND,KEY,SHEET)}})


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
