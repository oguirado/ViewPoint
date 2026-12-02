"""Append procedural sound to the incumbent's exact presented 16-bit audio."""
from pathlib import Path
import re
import subprocess
import sys
import wave

import numpy as np

from contract import END, EVIDENCE, FPS, LANES, LAST, RATE, RUNTIME, SPF, cues, sha, write

FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror", "-y"]
FFPROBE = ["ffprobe", "-v", "error"]
PREFIX = LAST * SPF
TOTAL = END * SPF


def run(args, commands, **kwargs):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)
    commands.append({"command": [str(arg) for arg in args], "rc": result.returncode})
    if result.returncode:
        raise ValueError(f"{args[0]} rc {result.returncode}: {result.stderr.decode()[-1500:]}")
    return result


def pcm(path, commands, end=None):
    trim = [] if end is None else ["-af", f"atrim=end_sample={end}"]
    return run([*FFMPEG, "-i", path, "-map", "0:a:0", *trim, "-ac", "2", "-ar", str(RATE),
                "-f", "s16le", "-c:a", "pcm_s16le", "pipe:1"], commands).stdout


def write_wav(path, data):
    with wave.open(str(path), "wb") as target:
        target.setparams((2, 2, RATE, len(data)//4, "NONE", "not compressed"))
        target.writeframes(data)


def generate(ignition, gain):
    # Load the source lane's synthesis primitives, allowing its sibling imports to resolve there.
    sys.path.insert(0, str(LANES/"sound"))
    try:
        from generate import chord, noise, place, room_reflections, timeline, tone
    finally:
        sys.path.pop(0)
    full = timeline(END/FPS)
    t = full[PREFIX:]
    air = (.030 * noise(full, 78, 535, 1701) + .009 * noise(full, 540, 1500, 3388))[PREFIX:]
    air += .011 * tone(53.2, t) + .007 * tone(118.4, t)
    buzz_time = t - (ignition-1)/FPS
    buzz = sum(weight*tone(freq,buzz_time) for weight,freq in
               ((.54,111),(.34,222),(.18,444),(.10,888)))
    room = np.zeros((len(t), 2))
    place(room,air,0,1,0)
    place(room,.021*noise(full,112,810,1932)[PREFIX:],0,1,-.63)
    place(room,.018*noise(full,127,790,4426)[PREFIX:],0,1,.59)
    place(room,buzz,0,.039,.47)
    score = np.zeros_like(room)
    for i, note in enumerate((50,57,62,66,69)):
        place(score, chord(note,2.50),0,.055,(i%3-1)*.37)
    for i, note in enumerate((62,66,69)):
        place(score, chord(note,1.40),round(.96*RATE),.030,(i-1)*.38)
    score = room_reflections(score, [(46,.172),(87,.113),(131,.068),(189,.042),(251,.025)])
    # The committed prefix reaches its existing fade before the splice. Enter the
    # continuation at the exact boundary with zero slope and resolve at the new end.
    elapsed = np.arange(len(t))/RATE
    join = np.sin(np.minimum(elapsed/.24, 1)*np.pi/2)**2
    tail = np.sin(np.minimum(elapsed[::-1]/.36, 1)*np.pi/2)**2
    stereo = gain*(room+score)*(join*tail)[:,None]
    if np.max(np.abs(stereo)) >= 1:
        raise ValueError("the procedural tail clips before integer conversion")
    return np.rint(stereo*32767).astype("<i2")


def loudness(path, commands):
    out = run(["ffmpeg","-hide_banner","-nostdin","-i",path,"-map","0:a:0",
               "-af","ebur128=peak=sample+true","-f","null","-"],commands).stderr.decode()
    summary = out.split("Summary:")[-1]
    matches = [
        re.search(r"I:\s+(-?[\d.]+) LUFS",summary),
        re.search(r"Sample peak:\s+Peak:\s+(-?[\d.]+) dBFS",summary),
        re.search(r"True peak:\s+Peak:\s+(-?[\d.]+) dBFS",summary),
    ]
    if any(match is None for match in matches):
        raise ValueError("ffmpeg audio meter did not yield all required measurements")
    integrated,sample,true = [float(m.group(1)) for m in matches]
    return {"integrated_lufs":integrated,"sample_peak_dbfs":sample,"true_peak_dbtp":true}


def verify_prefix(source, result, commands):
    raw = pcm(source,commands)
    prefix = pcm(source,commands,PREFIX)
    delivered = pcm(result,commands)
    if len(raw)//4-PREFIX != 512 or len(prefix) != 4*PREFIX or len(delivered) != 4*TOTAL:
        raise ValueError("decoded source or delivery lengths disagree with the AAC presentation boundary")
    if prefix != raw[:len(prefix)] or delivered[:len(prefix)] != prefix:
        raise ValueError("the presented decoded audio prefix changed")
    samples = np.frombuffer(delivered,dtype="<i2").reshape(-1,2).astype(float)/32768
    delta = float(np.max(np.abs(samples[PREFIX]-samples[PREFIX-1])))
    before = float(np.max(np.abs(samples[PREFIX-96:PREFIX])))
    after = float(np.max(np.abs(samples[PREFIX:PREFIX+96])))
    ending = float(np.max(np.abs(samples[-96:])))
    meter = loudness(result,commands)
    original = loudness(source,commands)
    if delta > .003 or ending > .003 or meter["true_peak_dbtp"] > -1 or (
            abs(meter["integrated_lufs"] - original["integrated_lufs"]) > 1.5):
        raise ValueError(f"join, fade or loudness fails: {delta}, {ending}, {meter}, {original}")
    sheet,press,ignition = cues()
    return {"pcm_domain":"decoded stereo s16le at 48 kHz, as in U11",
            "source_pcm_samples":len(raw)//4,"presented_prefix_samples":PREFIX,
            "discarded_aac_padding_samples":len(raw)//4-PREFIX,"delivered_samples":len(delivered)//4,
            "equal_prefix":True,"join_step_fs":delta,"pre_join_2ms_peak_fs":before,
            "post_join_2ms_peak_fs":after,"final_2ms_peak_fs":ending,"take_loudness":meter,
            "incumbent_loudness":original,"cue_count":len(sheet["cues"]),
            "unchanged_cue_samples":[row["sample"] for row in sheet["cues"]],
            "press_frame":press,"ignition_frame":ignition,"press_sample":(press-1)*SPF,
            "ignition_sample":(ignition-1)*SPF}


def build(source, commands):
    import json
    stream, = json.loads(run([*FFPROBE,"-select_streams","a:0","-show_entries",
                              "stream=codec_name,start_pts,duration_ts,time_base","-of","json",source],
                             commands).stdout)["streams"]
    if stream != {"codec_name":"aac","time_base":"1/48000","start_pts":0,"duration_ts":PREFIX}:
        raise ValueError(f"incumbent AAC PTS does not establish the required cut: {stream}")
    prefix = pcm(source,commands,stream["duration_ts"])
    _, _, ignition = cues()
    result = RUNTIME/"sound.wav"
    write_wav(result,prefix+generate(ignition,2.50).tobytes())
    row = verify_prefix(source,result,commands)
    row["source_audio_stream"] = stream
    row["mix_sha256"] = sha(result)
    row["commands"] = commands
    write(EVIDENCE/"sound.json",row)
    return result


if __name__ == "__main__":
    build(Path(sys.argv[1]),[])
