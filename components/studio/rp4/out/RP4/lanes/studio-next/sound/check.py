"""Measure AAC and picture lock and prove the gate detects three real media faults."""

import json
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import correlate

from generate import PCM_SCALE, STEMS, TARGET, band, click, crt_attack, db, json_read, make_take, pcm24, render, sample
from media import COMMANDS, FACE, FPS, FRAMES, PICTURE, RATE, ROOT, SAMPLES, SPF, decode, ffmpeg, loudness, mux, streams, video_hash
from scope import EVIDENCE, checkpoint, refusal, save


def video_signature(path, track):
    return dict(sha256=video_hash(path), extradata_hash=track["extradata_hash"])


def detect(mix, waveform, expected, low, high, seconds):
    ref = band(waveform[:round(seconds * RATE)], low, high)
    filtered = band(mix.mean(axis=1, dtype=np.float64), low, high)
    start = sample(expected) - 9 * SPF
    area = filtered[start:sample(expected) + 9 * SPF + len(ref)]
    matched = correlate(area, ref, mode="valid")
    edges = np.r_[0, np.cumsum(area**2)]
    energy = edges[len(ref):] - edges[:-len(ref)]
    ref_energy = ref @ ref
    peak = int(np.argmax(matched))
    score = matched[peak] / np.sqrt(max(1e-16, ref_energy * energy[peak]))
    relative_gain = matched[peak] / ref_energy
    onset = start + peak
    lag = onset - sample(expected)
    return dict(expected_frame=expected, detected_frame=onset / SPF + 1, detected_sample=onset,
                expected_sample=sample(expected), time_s=onset / RATE, lag_samples=lag,
                lag_ms=lag / RATE * 1000, score=float(score), relative_gain=float(relative_gain),
                accepted=bool(abs(lag) <= SPF and score >= .32 and relative_gain >= .035))


def measure(path, reference, shots):
    inventory = streams(path)
    picture = next(stream for stream in inventory if stream["codec_type"] == "video")
    audio = next(stream for stream in inventory if stream["codec_type"] == "audio")
    video = video_signature(path, picture)
    video_ok = (picture["codec_name"], picture["width"], picture["height"],
                Fraction(picture["avg_frame_rate"]), int(picture["nb_frames"])) == (
        "h264", 1920, 1080, FPS, FRAMES)
    duration = Fraction(audio["time_base"]) * int(audio["duration_ts"])
    channels_ok = (audio["codec_name"], int(audio["sample_rate"]), audio["channels"],
                   audio.get("channel_layout")) == ("aac", RATE, 2, "stereo")
    audio_count_ok = sum(stream["codec_type"] == "audio" for stream in inventory) == 1
    audio_ok = channels_ok and audio_count_ok and abs(duration - 12) <= Fraction(1, FPS)
    audio_ok &= abs(Fraction(audio["start_time"])) <= Fraction(1, RATE)
    raw = decode(path, samples=None)
    declared_samples = round(duration * RATE)
    pcm = raw[:declared_samples]
    sample_ok = len(pcm) > 0 and abs(len(pcm) - SAMPLES) <= SPF
    peak = float(np.abs(pcm).max())
    loud = loudness(path)
    button = detect(pcm, click(), shots["hand_contact_frame"], 1420, 6700, .022)
    crt = detect(pcm, crt_attack(), shots["screen_on_frame"], 265, 1450, .023)
    gates = dict(video_bitstream=video == reference and video_ok,
                 audio_format_duration=bool(audio_ok and sample_ok),
                 integrated_loudness=abs(loud["integrated_lufs"] - TARGET) <= 1.5,
                 true_peak=loud["true_peak_dbtp"] <= -1.0,
                 no_digital_clipping=bool(np.all(np.isfinite(pcm)) and peak < 1),
                 button_sync=button["accepted"], crt_sync=crt["accepted"])
    return dict(gates=gates, rejected=[gate for gate in gates if not gates[gate]], video=video,
                audio=dict(codec=audio["codec_name"], channels=audio["channels"],
                           sample_rate=int(audio["sample_rate"]), layout=audio.get("channel_layout"),
                           duration_s=float(duration), duration_ts=int(audio["duration_ts"]),
                           time_base=audio["time_base"], measured_samples=len(pcm),
                           untrimmed_decode_samples=len(raw), coded_tail_padding_samples=max(0, len(raw) - len(pcm)),
                           start_time_s=float(audio["start_time"]), peak_dbfs=float(20 * np.log10(peak))),
                loudness=loud, onsets=dict(button=button, crt=crt))


def inspect_stems():
    stems = {}
    for stem in STEMS:
        rate, pcm = wavfile.read(ROOT / "stems" / f"{stem}.wav")
        if rate != RATE or pcm.shape != (SAMPLES, 2) or pcm.dtype != np.int32:
            raise RuntimeError(f"Stem layout or duration failed: {stem}")
        stems[stem] = pcm.astype(np.float64) / 2**31
    peak = float(np.abs(sum(stems.values())).max())
    if peak >= 1 or any(np.abs(track).max() >= 1 for track in stems.values()):
        raise RuntimeError("A stem or the summed PCM clips")
    return dict(mix_sample_peak_dbfs=20 * np.log10(peak), samples=SAMPLES,
                rms_dbfs={k: float(10 * np.log10(np.mean(v**2))) for k, v in stems.items()})


def review_picture(path):
    data = ffmpeg("-v", "error", "-threads", "4", "-i", path, "-map", "0:v:0", "-an", "-sn", "-dn",
                  "-filter_threads", "2", "-vf", "crop=iw:ih-160:0:160,scale=96:48,format=gray",
                  "-threads:v", "1", "-c:v", "rawvideo", "-f", "rawvideo", "-").stdout
    return np.frombuffer(data, dtype=np.uint8).reshape(-1, 96 * 48).astype(np.int16)


def label_region(path, time):
    data = ffmpeg("-v", "error", "-ss", time, "-threads", "4", "-i", path, "-map", "0:v:0", "-an",
                  "-frames:v", "1", "-filter_threads", "1", "-vf", "crop=166:48:63:50,format=gray",
                  "-threads:v", "1", "-c:v", "rawvideo", "-f", "rawvideo", "-").stdout
    return np.frombuffer(data, dtype=np.uint8).reshape(48, 166)


def inspect_review(path):
    video, audio = streams(path)
    picture_ok = (int(video["nb_frames"]) == 2 * FRAMES and Fraction(video["avg_frame_rate"]) == FPS
                  and Fraction(video["duration"]) == 24)
    audio_ok = int(audio["sample_rate"]) == RATE and Fraction(audio["duration"]) == 24
    a = decode(path, 2 * SAMPLES)
    source_audio = decode(ROOT / "take.mp4")
    max_silent = float(np.abs(a[:SAMPLES]).max())
    correlation = float(np.corrcoef(a[SAMPLES:].ravel(), source_audio.ravel())[0, 1])
    source = review_picture(PICTURE)
    review = review_picture(path)
    means = np.abs(review - np.tile(source, (2, 1))).mean(axis=1)
    ROI = [label_region(path, time) for time in (0, 12)]
    label_pixels = [int((pixels >= 225).sum()) for pixels in ROI]
    distinct_pixels = int(np.count_nonzero((ROI[0] > 225) != (ROI[1] > 225)))
    accepted = (picture_ok and audio_ok and max_silent < .0001 and correlation > .99
                and float(means.max()) < 1.8 and min(label_pixels) > 280 and distinct_pixels > 250)
    return dict(accepted=bool(accepted), frames=len(review), audio_samples=len(a),
                silent_half_linear_peak=max_silent, sound_half_waveform_correlation=correlation,
                worst_frame_mean_luma_error_outside_label=float(means.max()),
                bright_label_pixels=dict(silent=label_pixels[0], sound=label_pixels[1]),
                differing_bright_label_pixels=distinct_pixels)


def positive(reference, shots):
    data = measure(ROOT / "take.mp4", reference, shots)
    data["stems"] = inspect_stems()
    checkpoint()
    data["review"] = inspect_review(ROOT / "REVIEW.mp4")
    if not data["review"]["accepted"]:
        data["rejected"].append("review")
    data.update(reference_video=reference, rc=int(bool(data["rejected"])), commands=COMMANDS,
                final_mem_available_bytes=checkpoint())
    save(EVIDENCE / "check-positive.json", data)
    print(json.dumps({key: data[key] for key in ("rc", "loudness", "onsets", "review", "rejected")}))
    return data["rc"]


def loud_fixture(folder, output):
    # Isolate the loudness gate with an overcompressed mix that still meets true peak.
    source = sum(wavfile.read(ROOT / "stems" / f"{name}.wav")[1].astype(np.float64)
                 for name in STEMS) / 2**31
    drive = 8.65
    ceiling = -3.42
    attempts = []
    for _ in range(12):
        checkpoint()
        wav = folder / "hot-mix.wav"
        pcm24(wav, np.rint(np.tanh(source * drive) * (db(ceiling) * PCM_SCALE)).astype(np.int32))
        mux(wav, output)
        measured = loudness(output)
        attempts.append(dict(drive=drive, ceiling_dbfs=ceiling, **measured))
        difference = -6.0 - measured["integrated_lufs"]
        if abs(difference) <= .035 and measured["true_peak_dbtp"] <= -1:
            return attempts
        if measured["true_peak_dbtp"] > -1:
            ceiling -= measured["true_peak_dbtp"] + 1.15
        drive *= db(1.6 * difference)
    raise RuntimeError(f"Excessive-loudness control did not converge: {attempts}")


def negative(reference, shots):
    outcomes = {}
    with tempfile.TemporaryDirectory(prefix=".negative-", dir=ROOT) as scratch:
        folder = Path(scratch)
        shifted = folder / "shifted-click.mp4"
        excessive = folder / "loud.mp4"
        reencoded = folder / "reencoded.mp4"
        _, shifted_attempts = make_take(render(click_shift=4)[0], folder, shifted)
        loud_attempts = loud_fixture(folder, excessive)
        checkpoint()
        ffmpeg("-v", "error", "-i", ROOT / "take.mp4", "-map", "0:v:0", "-map", "0:a:0",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-threads:v", "6",
               "-pix_fmt", "yuv420p", "-c:a", "copy", reencoded)
        for name, path, expected in (("shifted_click", shifted, "button_sync"),
                                     ("excessive_loudness", excessive, "integrated_loudness"),
                                     ("reencoded_video", reencoded, "video_bitstream")):
            outcomes[name] = measure(path, reference, shots)
            item = outcomes[name]
            item["expected_rejection"] = expected
            item["rejected_as_expected"] = item["rejected"] == [expected]
        shifted_click = outcomes["shifted_click"]["onsets"]["button"]
        loudness_value = outcomes["excessive_loudness"]["loudness"]["integrated_lufs"]
        discriminating = abs(shifted_click["lag_samples"] - 4 * SPF) <= RATE // 200
        discriminating &= abs(loudness_value - (-6.0)) <= .2
    rejected = all(item["rejected_as_expected"] for item in outcomes.values()) and discriminating
    data = dict(rc=1 if rejected else 2, controls=outcomes, discriminating=bool(discriminating),
                shifted_master_attempts=shifted_attempts, loud_master_attempts=loud_attempts,
                commands=COMMANDS, final_mem_available_bytes=checkpoint())
    save(EVIDENCE / "check-negative.json", data)
    print(json.dumps(dict(rc=data["rc"], shifted_click=shifted_click, excessive_lufs=loudness_value,
                          rejected={k: v["rejected"] for k, v in outcomes.items()})))
    return data["rc"]


def main():
    try:
        (mode,) = sys.argv[1:]
        checkpoint()
        reference = video_signature(PICTURE, streams(PICTURE)[0])
        shots = json_read(FACE / "SHOTS.json")
        return {"positive": positive, "negative": negative}[mode](reference, shots)
    except (ValueError, KeyError, IndexError, RuntimeError, OSError, StopIteration) as error:
        refusal(error, ["./check.sh", *sys.argv[1:]])
        return 2


if __name__ == "__main__":
    sys.exit(main())
