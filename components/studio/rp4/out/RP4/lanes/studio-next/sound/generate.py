#!/usr/bin/env python3
"""Synthesize GemDroid sound, master additive stems and mux the locked picture."""

import json
import tempfile
import wave
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import butter, chirp, sosfilt

from media import COMMANDS, FACE, FPS, FRAMES, PICTURE, RATE, ROOT, SAMPLES, SPF, ffmpeg, loudness, mux
from scope import EVIDENCE, checkpoint, save


STEMS = ("ambience", "foley", "music")
TARGET = -16.0
PCM_SCALE = 2**23


def timeline(seconds):
    return np.arange(round(seconds * RATE)) / RATE


def db(level):
    return 10 ** (level / 20)


def sample(frame):
    return (frame - 1) * SPF


def json_read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def band(values, low, high):
    return sosfilt(butter(2, (low, high), btype="bandpass", fs=RATE, output="sos"), values)


def noise(t, low, high, seed):
    return band(np.random.default_rng(seed).standard_normal(len(t)), low, high)


def tone(freq, t):
    return np.sin(2 * np.pi * freq * t)


def swell(t, attack, release):
    return np.minimum(t / attack, 1) ** 1.5 * np.minimum((t[-1] - t) / release, 1) ** 2


def hit(t, rise, decay):
    return (1 - np.exp(-t / rise)) * np.exp(-t / decay) * np.minimum((t[-1] - t) / .007, 1)


def place(stereo, values, start, gain, pan):
    if start >= len(stereo):
        return
    length = min(len(values), len(stereo) - start)
    weights = np.sqrt((1 - pan, 1 + pan))
    stereo[start:start + length] += values[:length, None] * (gain * weights)


def room_reflections(stereo, reflections):
    wet = stereo.copy()
    for milliseconds, level in reflections:
        delay = round(milliseconds * RATE / 1000)
        wet[delay:] += level * stereo[:-delay, ::-1]
    return wet


def click():
    t = timeline(.096)
    snap = hit(t, .00055, .0047) * (.60 * noise(t, 1450, 6700, 459)
                                  + .33 * tone(2260, t) + .25 * tone(3290, t))
    detent = hit(t, .0008, .009) * (.63 * tone(860, t) + .24 * tone(1550, t))
    delay = round(.0068 * RATE)
    snap[delay:] += .57 * detent[:-delay]
    return snap


def crt_attack():
    t = timeline(.305)
    surge = hit(t, .0021, .059) * chirp(t, 121, .14, 63, method="quadratic")
    relay = hit(t, .00065, .0062) * (.70 * noise(t, 300, 1430, 3801) + .33 * tone(520, t))
    return .79 * surge + .64 * relay


def footstep(seed, heavy):
    t = timeline(.205)
    heel = hit(t, .0014, .026) * (.61 * chirp(t, 114, .11, 55)
                                + .28 * noise(t, 190, 820, seed))
    shell = hit(t, .00062, .017) * (.50 * noise(t, 980, 4400, 11 + seed)
                                   + .28 * tone(698 + seed % 79, t) + .34 * tone(1101 + seed % 251, t))
    toe = hit(t, .0011, .013) * (.47 * tone(320, t) + .43 * noise(t, 315, 1630, 31 + seed))
    delay = round((.033 if heavy else .019 + seed % 4 * .004) * RATE)
    heel[delay:] += (.57 if heavy else .38) * toe[:-delay]
    return heel + .74 * shell


def servo(seconds, pitch, seed):
    t = timeline(seconds)
    phase = 2 * np.pi * (pitch * t + 76 * seconds / (2 * np.pi) * (1 - np.cos(2 * np.pi * t / seconds)))
    scrape = .36 * noise(t, 550, 1650, seed) * (1 + .39 * tone(47, t))
    motor = .43 * np.sin(phase) + .16 * np.sin(2.01 * phase) + .07 * np.sin(3 * phase)
    return swell(t, .062, .105) * (motor + scrape)


def spring():
    t = timeline(.57)
    # A bending metal spring excites a near-harmonic mode and two weaker partials.
    phase = 2 * np.pi * (380 * t + 9.5 * (1 - np.exp(-t / .048))
                         - 1.2 * np.sin(2 * np.pi * 8 * t) * np.exp(-t / .23))
    resonances = .75 * np.sin(phase) + .22 * np.sin(1.99 * phase) + .08 * np.sin(2.69 * phase)
    return resonances * hit(t, .0041, .12)


def keys(midi, seconds):
    t = timeline(seconds)
    freq = 440 * 2 ** ((midi - 69) / 12)
    bend = .26 * tone(2.007 * freq, t) * np.exp(-t / .052)
    body = np.sin(2 * np.pi * freq * t + bend) + .27 * tone(2.001 * freq, t) * np.exp(-t / .30)
    tine = (.17 * tone(3.997 * freq, t) + .10 * tone(6.727 * freq, t)) * np.exp(-t / .088)
    return (body + tine) * swell(t, .011, .13) * np.exp(-1.9 * t)


def chord(midi, seconds):
    t = timeline(seconds)
    freq = 440 * 2 ** ((midi - 69) / 12)
    cents = .00132
    return swell(t, .16, .26) * (tone(freq * (1 - cents), t) + tone(freq * (1 + cents), t)
                                 + .26 * tone(2 * freq, t) + .08 * tone(3 * freq, t)) / 2


def find_contacts(shots, scene):
    trace = json_read(EVIDENCE / "sole-trace.json")["frames"]
    if [item["frame"] for item in trace] != list(range(1, FRAMES + 1)):
        raise RuntimeError("Sole trace does not cover the locked frame range")
    if max(trace[239:], key=lambda row: row["root_z_m"])["frame"] != scene["reaction"]["root_peak_frame"]:
        raise RuntimeError("Sole trace and Face receipt disagree on hop apex")
    result = []
    for side in ("left", "right"):
        airborne = []
        for row in trace[:shots["shots"][1]["frames"][1]]:
            sole = row[side]
            if sole["sole_z_m"] > .0005:
                airborne.append(row)
                continue
            if airborne and max(item[side]["sole_z_m"] for item in airborne) >= .020:
                on_screen = all(0 <= coord <= 1 for coord in sole["image_xy"])
                item = dict(frame=row["frame"], swing_start=airborne[0]["frame"], foot=side,
                            sole_in_camera=on_screen, sole_image_xy=sole["image_xy"],
                            previous_sole_z_m=airborne[-1][side]["sole_z_m"], sole_z_m=sole["sole_z_m"])
                result.append(item)
            airborne.clear()
    touches = sorted(result, key=lambda item: item["frame"])
    if not touches:
        raise RuntimeError("No walking plant found in the evaluated scene")
    after_apex = trace[scene["reaction"]["root_peak_frame"]:]
    landing = next(row["frame"] for row in after_apex if row["root_z_m"] <= 0)
    return touches, landing


def render(click_shift=0):
    shots = json_read(FACE / "SHOTS.json")
    scene = json_read(FACE / "evidence" / "scene-positive.json")
    press = shots["hand_contact_frame"]
    power = shots["screen_on_frame"]
    if (shots["fps"], shots["frame_count"], press, power) != (
            FPS, FRAMES, scene["precut"]["hand"]["contact_frame"], scene["precut"]["crt_on_frame"]):
        raise RuntimeError("Face shot map and evidence disagree")
    cap = scene["precut"]["press_cap_y"]
    bottom = min(int(f) for f, travel in cap.items() if travel == max(cap.values()))
    contacts, landing = find_contacts(shots, scene)
    cues = []
    stems = {name: np.zeros((SAMPLES, 2)) for name in STEMS}

    def cue(stem, frame, sound, description, gain=1, pan=0, delay=0):
        start = sample(frame) + round(delay * RATE)
        place(stems[stem], sound, start, gain, pan)
        onset_frame = start // SPF + 1
        item = dict(stem=stem, frame=onset_frame, time=round(start / RATE, 9), sample=start,
                    description=description)
        if onset_frame != frame:
            item["picture_event_frame"] = frame
        cues.append(item)

    t = timeline(SAMPLES / RATE)
    air = (.030 * noise(t, 78, 535, 1701) + .009 * noise(t, 540, 1500, 3388)
           + .011 * tone(53.2, t) + .007 * tone(118.4, t)) * swell(t, .22, .33)
    cue("ambience", 1, air, "Dim room air and distant transformer bed")
    cue("ambience", 1, .021 * noise(t, 112, 810, 1932) * swell(t, .29, .35),
        "Diffuse wall reflection of the room air", pan=-.63)
    cue("ambience", 1, .018 * noise(t, 127, 790, 4426) * swell(t, .32, .35),
        "Diffuse wall reflection of the room air", pan=.59)

    cue("foley", 13, servo(.45, 372, 33), "Quiet neck gimbal as GemDroid notices the set", .091, -.28)
    for i, contact in enumerate(contacts):
        side = contact["foot"]
        frame = contact["frame"]
        lift = contact["swing_start"]
        last = i == len(contacts) - 1
        pan = np.clip(2.1 * (contact["sole_image_xy"][0] - .5) + (.052 if side == "left" else -.052), -.7, .7)
        distance = 1 if contact["sole_in_camera"] else .79
        cue("foley", lift, servo(.24 + (frame - lift) / FPS * .30, 306 + 23 * (i % 3), 61 + i),
            f"{side.title()} knee and ankle servo as the boot swings", .081 * distance, pan)
        cue("foley", frame, footstep(125 + i * 53, last),
            f"{side.title()} boot {'plants to brake' if last else 'touches down'}"
            f"{' below the Approach crop' if not contact['sole_in_camera'] else ' in Notice'}",
            (.28 if last else .24) * distance, pan)

    cue("foley", 207, servo(.28, 436, 77), "Wrist servo extends toward PLAY", .080, .24)
    cue("foley", press + click_shift, click(), "PLAY microswitch click at first hand contact", .51, .33)
    cap_t = timeline(.099)
    seat = hit(cap_t, .0013, .018) * (.78 * chirp(cap_t, 303, .095, 140)
                                      + .38 * noise(cap_t, 780, 3100, 563))
    cue("foley", bottom, seat, "PLAY cap seats in the bezel", .132, .37, delay=.015)
    cue("foley", power, crt_attack(), "CRT relay and transformer power-up thump", .52, .50)
    ct = timeline((FRAMES + 1 - power) / FPS)
    whine = .59 * chirp(ct, 510, .53, 2240, method="logarithmic")[:round(.64 * RATE)]
    wt = ct[:len(whine)]
    whine *= swell(wt, .063, .22) * np.exp(-.89 * wt)
    cue("foley", power, whine, "Flyback whine rises as the scan appears", .088, .51, delay=.025)
    st = timeline(.37)
    grains = .27 + .73 * np.maximum(0, tone(38, st)) ** 4
    static = noise(st, 1360, 6480, 765) * grains * swell(st, .018, .20)
    cue("foley", power, static, "Dry bursts of static resolve into the CRT signal", .161, .48, delay=.044)
    hum = (.54 * tone(111, ct) + .34 * tone(222, ct) + .18 * tone(444, ct) + .10 * tone(888, ct))
    cue("ambience", power, hum * swell(ct, .38, .18), "Steady CRT buzz under the reaction", .039, .47)

    cue("foley", 251, servo(.24, 472, 290), "Preloaded joints uncoil into the reaction hop", .110, -.20)
    tips = scene["reaction"]["tips"]
    cue("foley", tips["Right antenna | rounded star"]["peak_frame"], spring(),
        "Springy antenna boing at the right tip's first rebound", .189, -.22)
    spring_t = timeline(.36)
    shimmer = hit(spring_t, .007, .080) * chirp(spring_t, 810, .27, 565, method="logarithmic")
    cue("foley", tips["Left antenna | rounded star"]["peak_frame"], shimmer,
        "Lighter answering vibration at the left tip's first rebound", .074, -.06)
    cue("foley", landing, footstep(820, True), "Both boots hit the floor after the hop", .43, -.15)

    # The opening three-note figure returns in a higher register over D major.
    for frame, note, length, gain, pan, name in (
        (10, 57, .81, .094, -.22, "Muted A3"), (22, 62, .86, .116, .07, "Muted D4"),
        (37, 64, 1.11, .108, .25, "Muted E4"), (77, 57, .79, .076, -.17, "A3 motif echo"),
        (94, 62, .88, .088, .11, "D4 motif echo"), (110, 64, .96, .082, .23, "E4 motif echo"),
        (155, 59, .81, .091, -.20, "B3 question"), (181, 61, .97, .087, .06, "C-sharp4 tension"),
        (223, 69, .89, .127, -.11, "A4 starts the illuminated answer"),
        (229, 74, .98, .145, .09, "D5 opens the major resolution"),
        (236, 76, 1.10, .142, .24, "E5 adds a warm ninth"),
        (254, 81, .75, .123, -.18, "A5 hop accent"),
        (270, 78, .78, .155, .13, "F-sharp5 reaction cadence"),
        (277, 74, .50, .115, .02, "D5 closing bell"),
    ):
        available = (FRAMES + 1 - frame) / FPS
        cue("music", frame, keys(note, min(length, available)), name, gain, pan)

    for frame, notes, duration, level, description in (
        (148, (45, 52, 59, 64), 2.52, .020, "Quiet suspended harmony behind anticipation"),
        (220, (50, 57, 61, 66, 76), 2.08, .056, "Warm D-major-ninth chord blooms at ignition"),
        (263, (50, 57, 62, 66, 69), 26 / FPS, .056, "D-major resolution carries the reaction"),
    ):
        for i, note in enumerate(notes):
            cue("music", frame, chord(note, duration), f"{description} (MIDI {note})", level, (i % 3 - 1) * .37)

    stems["foley"] = room_reflections(stems["foley"], [(31, .115), (59, .073), (94, .039), (139, .022)])
    stems["music"] = room_reflections(stems["music"], [(46, .172), (87, .113), (131, .068), (189, .042), (251, .025)])
    duck = np.zeros(SAMPLES)
    for frame, depth, hold, release in ((press, 7.0, .056, .13), (power, 7.5, .109, .27),
                                         (landing, 4.5, .055, .19)):
        relative = t - sample(frame) / RATE
        engagement = np.clip((relative + .019) / .019, 0, 1) * np.clip(1 - (relative - hold) / release, 0, 1)
        duck = np.maximum(duck, depth * engagement ** 2)
    stems["music"] *= db(-duck)[:, None]
    tail = np.clip((SAMPLES - 1 - np.arange(SAMPLES)) / (RATE * .17), 0, 1) ** 1.5
    for stem in STEMS:
        stems[stem] *= tail[:, None]
    return stems, sorted(cues, key=lambda item: item["sample"]), contacts, landing


def master(stems, gain, ceiling=-2.4):
    total = sum(stems.values()) * gain
    peak = maximum_filter1d(np.max(np.abs(total), axis=1), 1537, mode="nearest")
    attenuation = np.minimum(1, db(ceiling) / np.maximum(1e-12, peak))
    envelope = uniform_filter1d(attenuation, 625, mode="nearest")
    return {name: np.rint(pcm * (gain * PCM_SCALE * envelope[:, None])).astype(np.int32)
            for name, pcm in stems.items()}


def pcm24(path, pcm):
    if np.max(pcm) >= PCM_SCALE or np.min(pcm) <= -PCM_SCALE:
        raise RuntimeError(f"Digital clipping in {path.name}")
    rgba = pcm.astype("<i4", copy=False).view(np.uint8).reshape(-1, 4)
    with wave.open(str(path), "wb") as output:
        output.setparams((2, 3, RATE, len(pcm), "NONE", "not compressed"))
        output.writeframes(rgba[:, :3].tobytes())


def make_take(stems, folder, path, target=TARGET, ceiling=-2.4):
    attempts = []
    gain = 3.1
    for _ in range(8):
        checkpoint()
        tracks = master(stems, gain, ceiling)
        wav = folder / "mix.wav"
        pcm24(wav, sum(tracks.values()))
        mux(wav, path)
        measured = loudness(path)
        attempts.append(dict(gain_db=round(20 * np.log10(gain), 4), **measured))
        error = target - measured["integrated_lufs"]
        if abs(error) <= .12 and measured["true_peak_dbtp"] <= -1:
            return tracks, attempts
        if measured["true_peak_dbtp"] > -1:
            ceiling -= measured["true_peak_dbtp"] + 1.25
        gain *= db(error)
    raise RuntimeError(f"AAC master did not converge: {attempts}")


REVIEW_LABEL = ("drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf:"
                "text={label}:fontsize=44:fontcolor=white:x=64:y=52:box=1:"
                "boxcolor=black@0.74:boxborderw=18")


def create_review(take, path):
    labels = ("[0:v]split=2[original][mixed];"
              f"[original]setpts=PTS-STARTPTS,{REVIEW_LABEL.format(label='silent')}[va];"
              f"[mixed]setpts=PTS-STARTPTS,{REVIEW_LABEL.format(label='sound')}[vb];"
              "[va][vb]concat=n=2:v=1:a=0[v];"
              f"[2:a]atrim=end_sample={SAMPLES},asetpts=PTS-STARTPTS[blank];"
              f"[1:a]atrim=end_sample={SAMPLES},asetpts=PTS-STARTPTS[mix];"
              "[blank][mix]concat=n=2:v=0:a=1[a]")
    ffmpeg("-v", "error", "-filter_complex_threads", "2", "-i", PICTURE, "-i", take,
           "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-filter_complex", labels,
           "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
           "-threads:v", "6", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
           "-color_trc", "bt709", "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", path)


def main():
    import sys
    from scope import refusal

    try:
        checkpoint()
        (ROOT / "stems").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".build-", dir=ROOT) as scratch:
            folder = Path(scratch)
            stems, cues, contacts, landing = render()
            take = folder / "take.mp4"
            review = folder / "REVIEW.mp4"
            tracks, attempts = make_take(stems, folder, take)
            checkpoint()
            create_review(take, review)
            checkpoint()
            for name, samples in tracks.items():
                pcm24(ROOT / "stems" / f"{name}.wav", samples)
            save(EVIDENCE / "build.json", dict(master_attempts=attempts, commands=COMMANDS,
                                               final_mem_available_bytes=checkpoint()))
            save(ROOT / "CUES.json", dict(schema="rp4.sn-v-sound.cues/v1", fps=FPS,
                                          sample_rate=RATE, frame_convention="one-based",
                                          time_convention="seconds from the first video frame", cues=cues,
                                          foot_contacts=contacts, hop_landing_frame=landing))
            take.replace(ROOT / take.name)
            review.replace(ROOT / review.name)
        print(json.dumps(attempts[-1]))
        return 0
    except (ValueError, RuntimeError, OSError) as error:
        refusal(error, ["python3", "-B", "scope.py", "build", "python3", "-B", "generate.py"])
        sys.exit(2)


if __name__ == "__main__":
    raise SystemExit(main())
