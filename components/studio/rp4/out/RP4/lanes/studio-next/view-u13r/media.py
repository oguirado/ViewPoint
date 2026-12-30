"""Preserve the accepted picture prefix and entire mix, then build the blind."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess

from PIL import Image, ImageDraw

from factory import render_origins

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent/"view-u12r"
U11 = ROOT.parent/"view-u11"
RUNTIME = ROOT/".runtime"
EVIDENCE = ROOT/"evidence"
VIDEO = ROOT/"take.mp4"
BLIND = ROOT/"REVIEW_blind.mp4"
KEY = ROOT/"KEY_operator.json"
SHEET = ROOT/"contact-sheet.png"
FPS, WIDTH, HEIGHT = 24, 1920, 1080
INSERT, FIRST, LAST, GAP, SPF = 289, 313, 348, 12, 2000
FRAMES = LAST-FIRST+1
LIMIT = 25*1024**2
FFMPEG = ["ffmpeg","-hide_banner","-nostdin","-v","error","-xerror","-y"]
FFPROBE = ["ffprobe","-v","error"]
CODEC = ["-c:v","libx264","-threads:v","4","-preset","fast","-pix_fmt","yuv420p",
         "-color_range","tv","-colorspace","bt709","-color_trc","bt709","-color_primaries","bt709"]
COLOR = "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n")
    pending.replace(path)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def run(args, commands, private=False):
    row = {"command":[str(arg) for arg in args]}
    result = subprocess.run(row["command"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=ROOT)
    row["rc"] = result.returncode
    commands.append(row)
    if result.returncode:
        # Keep the counterbalance in the operator key if a blind command fails.
        details = "" if private else f" {result.stderr.decode()[-1500:]}"
        raise ValueError(f"{args[0]} rc {result.returncode}.{details}")
    return result.stdout


def pcm(path, commands):
    return run([*FFMPEG,"-i",path,"-map","0:a:0","-c:a","pcm_s16le","-f","s16le","pipe:1"],commands)


def frame_hashes(path, commands):
    data = run([*FFMPEG,"-threads","2","-i",path,"-map","0:v:0","-an","-threads:v","1",
                "-f","framemd5","pipe:1"],commands)
    return [line.rsplit(b", ",1)[-1].decode() for line in data.splitlines() if not line.startswith(b"#")]


def inspect(path, commands):
    result = run([*FFPROBE,"-count_frames","-show_streams","-show_chapters","-show_format","-of","json",path],
                 commands)
    return json.loads(result)


def audio_packets(path, commands):
    result = run([*FFPROBE,"-select_streams","a:0","-show_packets","-show_data_hash","sha256",
                  "-show_entries","packet=pts,dts,duration,size,data_hash","-of","json",path],commands)
    return json.loads(result)["packets"]


def validated_inputs(scene_sha):
    receipts, inserts = {}, {}
    sequence = RUNTIME/"sequence"
    sequence.mkdir(exist_ok=True)
    source = read(BASE/"evidence/factory-receipt.json")
    source_media = BASE/"evidence/media.json"
    incumbent = read(U11/"evidence/factory-receipt.json")
    require(source["status"] == "PASS_TECHNICAL" and source["rc"] == 0 and
            source["media_evidence_sha256"] == sha(source_media) and
            source["candidate_artifacts"]["take.mp4"] == sha(BASE/"take.mp4"),
            "U12R factory or indexed take no longer agrees")
    require(incumbent["status"] == "PASS_TECHNICAL" and incumbent["rc"] == 0 and
            incumbent["candidate_artifacts"]["take.mp4"] == sha(U11/"take.mp4") and
            source["incumbent_receipt_sha256"] == sha(U11/"evidence/factory-receipt.json"),
            "U11 prefix no longer matches U12R's pinned incumbent")
    upstream = read(source_media)["render_witnesses"]
    origins = render_origins(scene_sha)
    for frame in range(INSERT,LAST+1):
        name = f"{frame:04d}"
        if frame < FIRST:
            receipt = BASE/"evidence/render"/f"{name}.json"
            png = BASE/".runtime/renders"/f"{name}.png"
        else:
            receipt = EVIDENCE/"render"/f"{name}.json"
            png = RUNTIME/"renders"/f"{name}.png"
        row = read(receipt)
        receipt_sha = sha(receipt)
        require(row["frame"] == frame and row["png_sha256"] == sha(png),
                f"render witness did not verify for {frame}")
        if frame < FIRST:
            require(receipt_sha == upstream[str(frame)], f"unsealed U12R insert frame {frame}")
            inserts[str(frame)] = receipt_sha
        else:
            require(row["scene_sha256"] in origins and row["render_sha256"] == sha(ROOT/"render.py")
                    and "llvmpipe" in row["cpu_renderer"], f"unsealed CPU return frame {frame}")
            receipts[str(frame)] = receipt_sha
        link = sequence/f"{name}.png"
        if link.is_symlink() and link.resolve() == png:
            continue
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(os.path.relpath(png, sequence))
    return inserts,receipts


def encode_take(commands):
    prefix,tail = RUNTIME/"prefix.mp4",RUNTIME/"append.mp4"
    source = BASE/"take.mp4"
    run([*FFMPEG,"-i",U11/"take.mp4","-map","0:v:0","-an","-c:v","copy","-map_metadata","-1",prefix],commands)
    run([*FFMPEG,"-framerate",str(FPS),"-start_number",str(INSERT),"-i",RUNTIME/"sequence/%04d.png",
         "-frames:v",str(LAST-INSERT+1),"-vf",COLOR,"-filter_threads","2",*CODEC,
         "-qp","0","-video_track_timescale","12288",tail],commands)
    playlist = RUNTIME/"picture.ffconcat"
    playlist.write_text("ffconcat version 1.0\nfile prefix.mp4\nduration 12.000\nfile append.mp4\n")
    pending = RUNTIME/"take.pending.mp4"
    run([*FFMPEG,"-f","concat","-safe","1","-i",playlist,"-i",source,"-map","0:v:0","-map","1:a:0",
         "-c","copy","-map_metadata","-1","-map_chapters","-1","-video_track_timescale","12288",
         "-movflags","+faststart",pending],commands)
    pending.replace(VIDEO)


def video_facts(doc):
    v,a = doc["streams"]
    require(v["codec_type"] == "video" and a["codec_type"] == "audio","delivery is missing video or audio")
    return {"raster":[v["width"],v["height"]],"fps":v["avg_frame_rate"],
            "frames":int(v["nb_read_frames"]),"video_time_base":v["time_base"],
            "video_duration_ts":v["duration_ts"],"video_start_pts":v["start_pts"],
            "audio_codec":a["codec_name"],"audio_rate":a["sample_rate"],"audio_channels":a["channels"],
            "audio_time_base":a["time_base"],"audio_duration_ts":a["duration_ts"],"audio_start_pts":a["start_pts"]}


def verify_take(commands):
    source = BASE/"take.mp4"
    original = video_facts(inspect(source,commands))
    candidate = video_facts(inspect(VIDEO,commands))
    require(original == candidate and (candidate["raster"],candidate["fps"],candidate["frames"])
            == ([WIDTH,HEIGHT],f"{FPS}/1",LAST),"incumbent audio/video presentation timing changed")
    old_frames = frame_hashes(source,commands)
    new_frames = frame_hashes(VIDEO,commands)
    require(old_frames[:FIRST-1] == new_frames[:FIRST-1],"decoded picture prefix changed")
    changed = [f for f in range(FIRST,LAST+1) if old_frames[f-1] != new_frames[f-1]]
    require(len(changed) >= 26 and 326 in changed, "the rendered return did not contain the authored reach")
    old_audio, new_audio = pcm(source,commands),pcm(VIDEO,commands)
    sample_count = LAST*SPF
    require(old_audio == new_audio and len(new_audio) == sample_count*4,"presented PCM changed")
    old_packets, new_packets = audio_packets(source,commands),audio_packets(VIDEO,commands)
    require(old_packets == new_packets,"audio coded payload or packet timestamps changed")
    hash_pcm = hashlib.sha256(new_audio).hexdigest()
    facts = {**candidate,"exact_prefix_frames":FIRST-1,"different_return_frames":changed,
             "pcm_s16le_sha256":hash_pcm,"exact_stereo_samples":sample_count,
             "exact_audio_packets":len(new_packets)}
    return facts, (old_frames,new_frames), old_audio


def exclusive_key(path,data):
    pending = path.with_suffix(".pending")
    descriptor = os.open(pending,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(descriptor,"w") as stream:
        json.dump(data,stream,indent=2)
        stream.write("\n")
    pending.chmod(0o600)
    pending.replace(path)


def encode_blind(old_frames, new_frames, sound, commands):
    choice = RUNTIME/"blind-order"
    if not choice.exists():
        fd = os.open(choice,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as target:
            target.write(str(secrets.randbits(1))+"\n")
    require(choice.stat().st_mode & 0o077 == 0,"stored blind order is public")
    lead = int(choice.read_text())
    require(lead in (0,1),"invalid blind order")
    order = lead,1-lead,1-lead,lead
    filters = []
    for i in range(2):
        filters.extend((f"[{i}:v]trim=start_frame={FIRST-1}:end_frame={LAST},setpts=PTS-STARTPTS,split=2[v{i}a][v{i}b]",
                        f"[{i}:a]atrim=start_sample={(FIRST-1)*SPF}:end_sample={LAST*SPF},"
                        f"asetpts=PTS-STARTPTS,aformat=sample_fmts=s16,asplit=2[a{i}a][a{i}b]"))
    counts = [0,0]
    clips = []
    segments = []
    labels = ["U12R","U13R"]
    for k,i in enumerate(order):
        branch = "ab"[counts[i]]
        counts[i] += 1
        filters.extend((f"color=black:s={WIDTH}x{HEIGHT}:r={FPS},trim=end_frame={GAP}[vg{k}]",
                        f"anullsrc=r=48000:cl=stereo,atrim=end_sample={GAP*SPF}[ag{k}]"))
        clips.append(f"[v{i}{branch}][a{i}{branch}][vg{k}][ag{k}]")
        first = 1+k*(FRAMES+GAP)
        segments.append({"take":labels[i],"blind_start_frame":first,"blind_end_frame":first+FRAMES-1,
                         "source_frames":[FIRST,LAST],"gap_frames":GAP})
    filters.append("".join(clips)+"concat=n=8:v=1:a=1[vc][a]")
    filters.append(f"[vc]setpts=N/({FPS}*TB)[v]")
    private = []
    pending = RUNTIME/"review.pending.mp4"
    run([*FFMPEG,"-threads","2","-i",BASE/"take.mp4","-threads","2","-i",VIDEO,
         "-filter_complex_threads","2","-filter_complex",";".join(filters),"-map","[v]","-map","[a]",
         *CODEC,"-qp","0","-r",str(FPS),"-c:a","alac","-sample_fmt","s16p","-map_metadata","-1",
         "-map_chapters","-1","-movflags","+faststart",pending],private,True)
    require(pending.stat().st_size <= LIMIT,"blind exceeds 25 MiB")
    pending.replace(BLIND)
    picture = frame_hashes(BLIND,commands)
    black = hashlib.md5(bytes([16])*(WIDTH*HEIGHT)+bytes([128])*(WIDTH*HEIGHT//2)).hexdigest()
    sources = (old_frames,new_frames)
    expected = []
    for i in order:
        expected.extend(sources[i][FIRST-1:LAST])
        expected.extend([black]*GAP)
    require(picture == expected,"blind picture, matched crop or exact segment order changed")
    audio = pcm(BLIND,commands)
    return_sound = sound[(FIRST-1)*SPF*4:LAST*SPF*4]
    expected_audio = (return_sound+bytes(GAP*SPF*4))*len(order)
    require(audio == expected_audio,"blind return audio, gain, or silent gap changed")
    metadata = inspect(BLIND,commands)
    facts = video_facts(metadata)
    require(facts["raster"] == [WIDTH,HEIGHT] and facts["frames"] == len(expected) and facts["fps"] == f"{FPS}/1"
            and not metadata["chapters"] and not ({"title","comment","description"} &
                                                     metadata["format"].get("tags",{}).keys()),
            "blind has a changed raster, timing or visible identifier")
    digest = sha(BLIND)
    exclusive_key(KEY,{"schema":"rp4.sn-view-u13r.review-key/v1","operator_only":True,
                       "comparison":"X/Y 16","review_sha256":digest,"segments":segments,
                       "private_encode_commands":private})
    return {"size_bytes":BLIND.stat().st_size,"sha256":digest,"segments":len(order),
            "segment_frames":FRAMES,"gap_frames":GAP,"frame_count":len(expected),"fps":FPS,
            "counterbalance":"ABBA or BAAB","exact_picture_and_audio":True,
            "private_command_receipt_sha256":sha(KEY),"private_command_rcs":[row["rc"] for row in private]}


def make_sheet():
    picks = ((313,"Return"),(317,"Reach"),(322,"Reach"),(326,"Stop"),
             (329,"Pause"),(331,"Pause"),(335,"Withdraw"),(340,"Withdraw"),(344,"Settle"),(348,"Hold"))
    width,height = 480,270
    sheet = Image.new("RGB",(5*width,2*(height+27)),(17,19,23))
    labels = ImageDraw.Draw(sheet)
    for i,(frame,phase) in enumerate(picks):
        x,y = i%5*width,i//5*(height+27)
        with Image.open(RUNTIME/"renders"/f"{frame:04d}.png") as source:
            tile = source.resize((width,height),Image.Resampling.LANCZOS)
            sheet.paste(tile,(x,y))
        labels.text((x+10,y+height+6),f"{frame}  {phase}",fill=(224,230,238))
    sheet.save(SHEET)
    return [f for f,_ in picks]


def main():
    commands = []
    scene = RUNTIME/"take.blend"
    incumbent = read(BASE/"evidence/factory-receipt.json")
    try:
        inserts,renders = validated_inputs(sha(scene))
        encode_take(commands)
        take,pictures,sound = verify_take(commands)
        blind = encode_blind(*pictures,sound,commands)
        sheet_frames = make_sheet()
        shutil.copyfile(scene,ROOT/"take.blend.pending")
        (ROOT/"take.blend.pending").replace(ROOT/"take.blend")
        write(EVIDENCE/"media.json",{"rc":0,"artifact_sha256":{p.name:sha(p) for p in (VIDEO,BLIND,KEY,SHEET,ROOT/"take.blend")},
                    "take":take,"blind":blind,"sheet_frames":sheet_frames,"commands":commands,
                    "inherited_cue_measurements":read(BASE/"evidence/media.json")["sound"],
                    "incumbent_take_sha256":incumbent["candidate_artifacts"]["take.mp4"],
                    "insert_witnesses":inserts,"return_witnesses":renders})
    except (OSError,ValueError,KeyError) as error:
        write(EVIDENCE/"media-failure.json",{"rc":2,"reason":str(error),"commands":commands})
        raise


if __name__ == "__main__":
    main()
