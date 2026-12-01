#!/usr/bin/env python3
"""Verify the decoded cut, the scene performance and the two negative controls."""
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image

from assemble import (BASE, EVIDENCE, FFMPEG_ENV, FRAME_COUNT, KEY, REVIEW, ROOT, SIZE, TAKE,
                      decode_command, delivery_rows, frames_at, save_json)

RECEIPTS = Path(os.environ.get("RP4_CHECK_EVIDENCE",EVIDENCE))

CUTS = [55,203,222,240]
RENDER_CONFIGURATION = (24,.86,.30)
TOLERANCE = {
    "outside_plate_luma_mean": .8, "outside_plate_worst_frame_mean": 1.6,
    "outside_plate_luma_over_6_fraction": .012,
    "visible_reaction_fraction": .90, "visible_approach_fraction": .90,
    "notice_angle_degrees": 12, "min_hop_m": .060, "min_tip_offset_m": .025,
    "min_antenna_rebound_m": .012, "antenna_lag_frames": [2,8],
}


def probe(path, expected):
    command = ["ffprobe","-v","error","-select_streams","v:0","-show_streams","-show_frames",
               "-show_entries","stream=width,height,avg_frame_rate,r_frame_rate,nb_frames,time_base:"
               "frame=best_effort_timestamp","-of","json",str(path)]
    data = json.loads(subprocess.check_output(command,env=FFMPEG_ENV))
    if len(data["streams"]) != 1:
        raise ValueError("unexpected video stream count")
    stream = data["streams"][0]
    pts = [int(f["best_effort_timestamp"]) for f in data["frames"]]
    wanted = [frame*1000 for frame in range(expected)]
    valid = (stream["width"],stream["height"]) == SIZE and pts == wanted
    valid = (valid and stream["avg_frame_rate"] == stream["r_frame_rate"] == "24/1"
             and stream["time_base"] == "1/24000" and int(stream["nb_frames"]) == expected)
    return {"resolution":[stream["width"],stream["height"]],"fps":stream["avg_frame_rate"],
            "decoded_frames":len(pts),"clock_exact":pts==wanted,"valid":valid,
            "command":command,"rc":0}


def read_exact(pipe, n):
    data = pipe.read(n)
    if len(data) != n:
        raise ValueError(f"short rawvideo frame of {len(data)} bytes")
    return data


def pixel_identity(rows):
    width,height = SIZE
    bytes_per_frame = width*height
    commands = [decode_command(path,("extractplanes=y",),"gray") for path in (BASE,TAKE)]
    readers = [subprocess.Popen(command,stdout=subprocess.PIPE,env=FFMPEG_ENV) for command in commands]
    totals = [0,0,0]
    worst = 0
    worst_frame = 0
    max_mask_area = 0
    untouched_means = []
    cut_neighborhood = {f+offset for f in CUTS for offset in range(-2,3)}
    transitions = {}
    previous_sample = None
    try:
        for f in range(1,FRAME_COUNT+1):
            a,b = (np.frombuffer(read_exact(p.stdout,bytes_per_frame),dtype=np.uint8).reshape(height,width)
                   for p in readers)
            sample = b[::8,::8].astype(np.int16)
            if f in cut_neighborhood:
                transitions[f] = float(np.abs(sample-previous_sample).mean())
            previous_sample = sample
            if f >= 240:
                continue
            delta = np.abs(a.astype(np.int16)-b.astype(np.int16))
            box = rows.get(f,{}).get("box")
            if box:
                l,t,r,d = box
                area = (r-l)*(d-t)
                max_mask_area = max(area,max_mask_area)
                delta[t:d,l:r] = 0
            else:
                area = 0
            total = int(delta.sum())
            over = int(np.count_nonzero(delta>6))
            count = bytes_per_frame-area
            mean = total/count
            if mean>worst:
                worst,worst_frame = mean,f
            if not box:
                untouched_means.append(mean)
            totals[0] += total
            totals[1] += over
            totals[2] += count
        if any(p.stdout.read(1) for p in readers):
            raise ValueError("unexpected trailing decoded image")
    finally:
        for p in readers:
            p.stdout.close()
        codes = [p.wait() for p in readers]
    if any(codes):
        raise ValueError(f"luma decode failed {codes}")
    candidates = {f:{"decoded_cut_luma_step":transitions[f],
                     "largest_neighbor_luma_step":max(transitions[i] for i in range(f-2,f+3) if i!=f)}
                  for f in CUTS}
    return {"frames":239,"cut_witnesses":candidates,"mean_luma_codes":totals[0]/totals[2],
            "fraction_over_6_luma_codes":totals[1]/totals[2],
            "worst_frame_mean_luma_codes":worst,"worst_frame":worst_frame,
            "contact_ignition_max_mean_luma_codes":max(untouched_means),
            "max_excluded_pixels":max_mask_area,"max_excluded_fraction":max_mask_area/bytes_per_frame,
            "evaluated_pixels":totals[2],
            "commands":[{"command":c,"rc":r} for c,r in zip(commands,codes)]}


def blind():
    key = json.loads(KEY.read_text())
    if ({key.get("X"),key.get("Y")} != {"face/take.mp4","cine2/take.mp4"}
            or key.get("schema") != "rp4.sn-v-face.operator-key/v1"
            or len(key.get("nonce","")) != 64):
        raise ValueError("operator key is malformed")
    if KEY.stat().st_mode & 0o077:
        raise ValueError("operator key must only be readable by owner")
    f = 259
    review = frames_at(REVIEW,[f,f+288])
    references = {
        "cine2/take.mp4":frames_at(BASE,[f])[f],
        "face/take.mp4":frames_at(TAKE,[f])[f],
    }

    def thumb(image):
        return np.asarray(image.crop((0,160,1920,1080)).resize((192,92),Image.Resampling.BILINEAR)
                          .convert("L"),dtype=np.int16)
    distances = []
    others = []
    overlays = []
    for letter,(frame,image) in zip(("X","Y"),review.items()):
        ref = key[letter]
        errors = {name:float(np.abs(thumb(image)-thumb(original)).mean()) for name,original in references.items()}
        distances.append(errors[ref])
        others.append(min(errors[n] for n in errors if n != ref))
        label = np.asarray(image.crop((50,33,100,95)).convert("L"))
        overlays.append(int(np.count_nonzero(label>225)))
    # Evidence deliberately excludes clip-to-letter assignments.
    return {"largest_binding_error":max(distances),"smallest_other_error":min(others),
            "smallest_label_bright_pixels":min(overlays),
            "binding_verified":max(distances)<2.5 and min(others)>max(distances)+3 and min(overlays)>120}


def media():
    movies = {"source":probe(BASE,288),"take":probe(TAKE,288),"review":probe(REVIEW,576)}
    rows = delivery_rows()
    configuration = [all(abs(x-y)<.000001 for x,y in zip(
        (r["samples"],r["denoise_mix"],r["shutter_frames"]),RENDER_CONFIGURATION)) for r in rows.values()]
    pixels = pixel_identity(rows)
    key_witness = blind()
    results = {"movies":movies,"precut_luma":pixels,"blind":key_witness,
               "settings_match_cine2":all(configuration)}
    save_json(RECEIPTS/"media.json",results)
    return results


def scope(label,*args):
    return subprocess.call([sys.executable,"scope.py",label,*args],cwd=ROOT,env=FFMPEG_ENV)


def scene(mode):
    label = f"gate-{mode}"
    out = RECEIPTS/f"scene-{mode}.json"
    rc = scope(label,"--python","measure_scene.py","--",mode,str(out))
    if rc:
        raise RuntimeError(f"{mode} Blender scope returned {rc}, see evidence/{label}-scope.json")
    return json.loads(out.read_text())


def face_checks(metrics):
    counts = metrics["reaction_counts"]
    approach = metrics["approach_counts"]
    older,newer = metrics["emission"]["218"],metrics["emission"]["219"]
    old_scale,peak_scale = metrics["openness"]["218"],metrics["openness"]["255"]
    reactions = metrics["reaction"]
    rubber = reactions["tips"].values()
    precut = metrics["precut"]
    lag_low,lag_high = TOLERANCE["antenna_lag_frames"]
    return {
        "eyes_in_reaction":counts["both_visible"]/counts["total"]>=TOLERANCE["visible_reaction_fraction"],
        "eyes_in_approach":approach["both_visible"]/approach["total"]>=TOLERANCE["visible_approach_fraction"],
        "eyes_respond_to_ignition":(older is not None and newer >= older*1.25 and peak_scale >= old_scale*1.20),
        "notice_tilt":(metrics["notice"]["max_additional_degrees"]>=TOLERANCE["notice_angle_degrees"]
                       and metrics["notice"]["screenward_component_gain"]>.08),
        "press_camera_and_stage":(metrics["cuts"] == CUTS and precut["crt_on_frame"]==219
                                  and max(precut["camera_root_light_cap_max_delta"],
                                          precut["other_bones_max_delta"],
                                          precut["other_head_frames_max_delta"])<=precut["tolerance"]
                                  and precut["hand"]["contact_frame"]==215
                                  and precut["hand"]["contact_residual_mm"]<.02),
        "room_side_and_warm_crt":(reactions["focal_mm"]==[75] and reactions["camera_room_side_max_m"]<0
                                   and reactions["crt_min_watts"]>=20
                                   and reactions["face_azimuth_degrees"] is not None
                                   and 20<=min(reactions["face_azimuth_degrees"])
                                   and max(reactions["face_azimuth_degrees"])<=46),
        "bounce":reactions["root_lift_m"]>=TOLERANCE["min_hop_m"],
        "antenna_lag":all(lag_low<=tip["lag_frames"]<=lag_high
                           and tip["peak_displacement_m"]>=TOLERANCE["min_tip_offset_m"]
                           and tip["opposite_displacement_m"]<=-TOLERANCE["min_antenna_rebound_m"]
                           for tip in rubber),
    }


def media_checks(results):
    p = results["precut_luma"]
    return {
        "decode":all(movie["valid"] for movie in results["movies"].values()),
        "precut_luma_match":(p["mean_luma_codes"]<=TOLERANCE["outside_plate_luma_mean"]
                             and p["worst_frame_mean_luma_codes"]<=TOLERANCE["outside_plate_worst_frame_mean"]
                             and p["fraction_over_6_luma_codes"]<=TOLERANCE["outside_plate_luma_over_6_fraction"]),
        "render_settings":results["settings_match_cine2"],
        "decoded_cuts":all(r["decoded_cut_luma_step"]>r["largest_neighbor_luma_step"]+4
                           for r in p["cut_witnesses"].values()) and
                       sorted(map(int,p["cut_witnesses"])) == CUTS,
        "blind_review":results["blind"]["binding_verified"],
    }


def main(mode):
    result = {"mode":mode,"tolerances":TOLERANCE}
    if mode == "positive":
        metrics = scene("positive")
        rc = scope("gate-media","--exec",sys.executable,"check_face.py","media")
        if rc:
            raise RuntimeError(f"media scope returned {rc}, see evidence/gate-media-scope.json")
        checks = face_checks(metrics) | media_checks(json.loads((RECEIPTS/"media.json").read_text()))
        result.update({"checks":checks,"rc":0 if all(checks.values()) else 1})
    elif mode == "negative":
        original = face_checks(scene("cine2"))
        rigid = face_checks(scene("rigid"))
        first = not original["eyes_in_reaction"]
        second = not rigid["antenna_lag"] and all(ok for key,ok in rigid.items() if key!="antenna_lag")
        result.update({"cine2_checks":original,"rigid_checks":rigid,
                       "observed_rejections":{"cine2_no_visible_eyes":first,"rigid_antennae_only":second},
                       "rc":1 if first and second else 2})
    else:
        result.update({"rc":2,"reason":"mode must be positive or negative",
                       "retry_when":"a valid gate mode is selected","next_command":"./check.sh positive"})
    return result


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv)==2 else "invalid"
    if mode == "media":
        media()
    else:
        try:
            result = main(mode)
        except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError) as error:
            result = {"mode":mode,"rc":2,"reason":str(error),
                      "retry_when":"the recorded prerequisite is available","next_command":["./check.sh",mode]}
        receipt = mode if mode in {"positive","negative"} else "invalid"
        save_json(RECEIPTS/f"check-{receipt}.json",result)
        print(json.dumps(result))
        sys.exit(result["rc"])
