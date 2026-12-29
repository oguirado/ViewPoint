"""Decode and verify the private delivery and demonstrate the expected refusals."""
import copy
import hashlib
import json
import sys
import tempfile
import wave
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

from shortlib import (CUES, FFMPEG, FPS, FRAMES, HEIGHT, RATE, ROOT, SPF,
                      STEMS, STORY, TITLE, WIDTH, Rejected, capture, checkpoint,
                      load, need, read, refusal, sha, subtitles)

MOVIE = ROOT / 'short.mp4'
ARCHIVE = ROOT / 'picture-lossless.mkv'
CUTS = (120, 408, 528)
ROSTER = ('establish', 'approach-press', 'discovery', 'reaction-end')
SAMPLES = FRAMES * SPF


def probe(path, *args):
    return json.loads(capture(('ffprobe', '-v', 'error', '-of', 'json', *args, path)))


def stream_specs(path):
    streams = probe(path, '-show_streams')['streams']
    need([s['codec_type'] for s in streams] == ['video', 'audio', 'subtitle'], 'stream_roster')
    video, audio, caption = streams
    need((video['codec_name'], video['width'], video['height'], video['pix_fmt'],
          video['field_order'], Fraction(video['avg_frame_rate'])) ==
         ('h264', WIDTH, HEIGHT, 'yuv420p', 'progressive', FPS), 'picture_spec')
    need((video.get('color_space'), video.get('color_transfer'), video.get('color_primaries')) ==
         ('bt709', 'bt709', 'bt709'), 'picture_color')
    need((audio['codec_name'], int(audio['sample_rate']), audio['channels']) == ('aac', RATE, 2),
         'audio_spec')
    need((caption['codec_name'], caption.get('tags', {}).get('language'),
          caption['disposition']['default']) == ('mov_text', 'eng', 1), 'caption_language')
    need(int(video['duration_ts']) * Fraction(video['time_base']) == Fraction(FRAMES, FPS),
         'picture_duration')
    need(int(audio['duration_ts']) * Fraction(audio['time_base']) == Fraction(FRAMES, FPS),
         'audio_duration')
    return video, audio


def packets(path, selector):
    return probe(path, '-select_streams', selector, '-show_packets',
                 '-show_entries', 'packet=pts,duration,flags')['packets']


def packet_clock(path, video, audio):
    vp = packets(path, 'v:0')
    video_step = Fraction(1, FPS) / Fraction(video['time_base'])
    video_pts = [p['pts'] for p in vp]
    need(video_pts == [i * video_step for i in range(FRAMES)] and
         all(p['duration'] == video_step for p in vp), 'video_packet_pts')
    need(all('K' in vp[i]['flags'] for i in (0, *CUTS)), 'cut_without_keyframe')
    ap = packets(path, 'a:0')
    a_pts = [p['pts'] for p in ap]
    need(a_pts and all(b > a for a, b in zip(a_pts, a_pts[1:])), 'audio_packet_pts')
    need(all(a['pts'] + a['duration'] == b['pts'] for a, b in zip(ap, ap[1:])),
         'audio_packet_gap')
    need((ap[-1]['pts'] + ap[-1]['duration']) * Fraction(audio['time_base']) == Fraction(FRAMES, FPS),
         'audio_packet_end')
    return {'video_packets': len(vp), 'video_pts_ticks': [video_pts[0], video_pts[-1]],
            'video_time_base': video['time_base'], 'audio_packets': len(ap),
            'audio_pts_ticks': [a_pts[0], a_pts[-1]], 'audio_time_base': audio['time_base']}


def framehash(path, position=None):
    seek = [] if position is None else ['-ss', position]
    limit = [] if position is None else ['-frames:v', '2']
    output = capture([*FFMPEG, *seek, '-threads', '4', '-i', path, '-map', '0:v:0',
                      '-fps_mode', 'passthrough', *limit, '-threads:v', '2',
                      '-f', 'framehash', '-hash', 'sha256', 'pipe:1'])
    return [line.split(',') for line in output.decode().splitlines() if not line.startswith('#')]


def decode_seek(path):
    frames = framehash(path)
    need(len(frames) == FRAMES, 'decoded_video_frame_count')
    need([int(line[2]) for line in frames] == list(range(FRAMES)), 'decoded_video_pts')
    hashes = [line[-1].strip() for line in frames]
    result = []
    for cut in CUTS:
        # Seek just before the final frame of the outgoing shot.
        position = f'{(cut - 1) / FPS - .00025:.6f}'
        found = [line[-1].strip() for line in framehash(path, position)]
        need(found == hashes[cut - 1:cut + 1], f'cut_seek_{cut}')
        result.append({'cut_frame': cut, 'seek_s': position, 'matched_frames': [cut - 1, cut],
                       'decoded_sha256': found})
    order = hashlib.sha256(''.join(hashes).encode()).hexdigest()
    return result, order


def rgb_frames(path, filtergraph, width, height):
    payload = capture([*FFMPEG, '-threads', '4', '-i', path, '-map', '0:v:0',
                       '-filter_threads', '2', '-vf', filtergraph, '-fps_mode', 'passthrough',
                       '-threads:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'])
    return np.frombuffer(payload, dtype=np.uint8).reshape(-1, height, width, 3)


def screen_measure(path, timeline):
    spots = [timeline['picture']['screen_probe_xy'][shot['camera']] for shot in timeline['shots']]

    def coordinate(axis):
        value = str(spots[-1][axis] - 8)
        for cut, spot in reversed(list(zip(CUTS, spots[:-1], strict=True))):
            value = f'if(lt(n,{cut}),{spot[axis] - 8},{value})'
        return f"'{value}'"

    samples = rgb_frames(path, f'crop=16:16:{coordinate(0)}:{coordinate(1)}', 16, 16)
    green = samples[:, :, :, 1].mean(axis=(1, 2))
    need(len(green) == FRAMES and green[:15].max() < 65 and green[-15:].min() > 95,
         'crt_probe_not_discriminating')
    first_on = int(np.flatnonzero(green > 95)[0])
    need(first_on == timeline['marks']['crt_on'] and green[:first_on].max() < 65 and
         green[first_on:].min() > 95, 'crt_activation_frame')
    return {'decoded_crt_on_frame': first_on, 'crt_green_before': round(float(green[first_on - 1]), 3),
            'crt_green_after': round(float(green[first_on]), 3), 'crt_stays_on_through_end': True}


def contact_measure(path, timeline):
    x, y = timeline['picture']['play_probe_xy']
    start, end = CUTS[:2]
    crop = f"select='between(n,{start},{end - 1})',crop=96:102:{x-48}:{y-51}"
    frames = rgb_frames(path, crop, 96, 102)
    need(len(frames) == end - start, 'contact_decode_frame_count')
    contact = []
    gaps = {}
    for frame, pixels in enumerate(frames, start):
        r, g, b = np.moveaxis(pixels.astype(np.int16), -1, 0)
        cap = np.argwhere((r > 125) & (r - g > 52) & (g - b > 17))
        fork = np.argwhere((g > 133) & (b > 130) & (b - r > 24) & (g - r > 33))
        need(len(cap) >= 400, 'decoded_play_cap_ambiguous')
        if len(fork) < 3:
            continue
        distance = float(np.sqrt(((cap[:, None] - fork[None, :]) ** 2).sum(axis=2).min()))
        gaps[frame] = distance
        if distance <= 3:
            contact.append(frame)
    first, last = timeline['contact_frames_inclusive']
    need(contact == list(range(first, last + 1)), 'decoded_fork_contact')
    return {'decoded_contact_frames_inclusive': [first, last],
            'fork_to_cap_px_at_first_touch': round(gaps[first], 3),
            'fork_to_cap_px_previous_frame': round(gaps[first - 1], 3)}


def picture_check(path, timeline):
    sample = 'scale=160:90:flags=area'
    mv = rgb_frames(path, sample, 160, 90)
    src = rgb_frames(ARCHIVE, sample, 160, 90)
    need(len(mv) == len(src) == FRAMES, 'picture_archive_frame_count')
    worst = max(np.abs(a.astype(np.int16) - b).mean() for a, b in zip(mv, src, strict=True))
    need(worst < 3, 'picture_source_correspondence')
    return {'archive_frames': len(src), 'maximum_frame_mean_rgb_error': round(float(worst), 4),
            **screen_measure(path, timeline), **contact_measure(path, timeline)}


def timeline_check(timeline):
    need((timeline['unit'], timeline['fps'], timeline['resolution'], timeline['total_edit_frames']) ==
         ('SN-EF-SHORT', FPS, [WIDTH, HEIGHT], FRAMES), 'timeline_format')
    shots = timeline['shots']
    need(tuple(shot['id'] for shot in shots) == ROSTER, 'timeline_shot_order')
    marks = timeline['marks']
    upstream = load(STORY / 'EDL.json')
    bound = load(ROOT / 'evidence' / 'episode-binding.json')
    need(marks == upstream['marks'], 'timeline_marks')
    for shot, source, bind, lo, hi in zip(shots, upstream['shots'], bound['shots'],
                                          (0, *CUTS), (*CUTS, FRAMES), strict=True):
        need(shot['edit'] == [lo, hi] and shot['source'] == [1, hi - lo]
             and shot['handles'] == [0, 0], 'timeline_frame_map')
        need(all(shot[k] == source[k] for k in ('camera', 'in', 'out', 'transition_in')), 'prop_continuity')
        need(shot['clip'] == bind['clip'] and shot['source_assets'] == bind['assets'], 'shot_binding')
    need(timeline['contact_frames_inclusive'] == [marks['first_touch'], marks['cap_up']]
         and marks['first_touch'] <= marks['cap_bottom'] == marks['crt_on'] <= marks['cap_up'],
         'timeline_contact_causality')
    expected_captions = [(s, e, text) for s, e, text in CUES]
    captions = [(row['start_frame'], row['end_frame_exclusive'], row['text']) for row in timeline['captions']]
    need(captions == expected_captions and timeline['caption_language'] == 'en', 'timeline_caption_cues')
    need(timeline['picture']['movie_sha256'] == sha(MOVIE) and
         timeline['picture']['lossless_sha256'] == sha(ARCHIVE), 'stale_picture')


def caption_check(path):
    sidecar = read(ROOT / 'captions.en.srt')
    need(sidecar == subtitles(), 'sidecar_cue_content')
    decoded = capture([*FFMPEG, '-i', path, '-map', '0:s:0', '-f', 'srt', 'pipe:1']).decode()
    need(decoded.strip() == sidecar.strip(), 'muxed_caption_mismatch')
    return len(CUES)


def load_stems():
    stems = {}
    for name in STEMS:
        with wave.open(str(ROOT / 'stems' / f'{name}.wav'), 'rb') as source:
            need((source.getnchannels(), source.getsampwidth(), source.getframerate(), source.getnframes())
                 == (2, 2, RATE, SAMPLES), f'stem_spec_{name}')
            samples = source.readframes(SAMPLES)
        stems[name] = np.frombuffer(samples, dtype='<i2').reshape(-1, 2).astype(np.int32)
    return stems


def pcm_check(path, timeline, stems):
    raw = capture([*FFMPEG, '-i', path, '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 's16le', 'pipe:1'])
    decoded = np.frombuffer(raw, dtype='<i2').reshape(-1, 2).astype(np.int32)
    need(SAMPLES <= len(decoded) <= SAMPLES + 1023, 'decoded_audio_duration')
    signal = decoded[:SAMPLES]
    peak = int(np.abs(signal).max())
    need(peak >= 1000, 'silent_mux_audio')
    need(peak < 32767, 'clipped_mux_audio')
    baseline = sum(stems.values())
    frames = timeline['audio_event_frames']
    onsets = {}
    for name, stem in stems.items():
        onset = int(np.flatnonzero(np.any(stem != 0, axis=1))[0])
        need(onset // SPF == frames[name][0], f'stem_onset_{name}')
        onsets[name] = onset
    first_touch = timeline['contact_frames_inclusive'][0] * SPF
    need(not (np.any(stems['play'][:first_touch]) or np.any(stems['crt'][:first_touch])),
         'precontact_stem_activity')
    quiet_start = (timeline['marks']['loaded_stop'] + 10) * SPF
    early_error = int(np.abs(signal[quiet_start:first_touch] - baseline[quiet_start:first_touch]).max())
    need(early_error < 700, 'leading_mux_effect')
    sync = {}
    for name, samples in frames.items():
        if name == 'room':
            continue
        for frame in samples:
            onset = frame * SPF
            end = onset + (14000 if name == 'crt' else 4200)
            expected = stems[name][onset:end].astype(np.float64)
            isolated = signal[onset:end] - (baseline[onset:end] - expected)
            relative = float(np.linalg.norm(isolated - expected) / np.linalg.norm(expected))
            need(relative < .45, f'cue_sync_{name}_{frame}')
            if name in ('play', 'crt'):
                nominal = onsets[name]
                rest = baseline - stems[name]
                actual = (signal - rest).astype(np.float64)
                # Center the transient around the procedural witness and measure decode lag.
                ref = stems[name][nominal:nominal + 1200, 1].astype(np.float64)
                search = actual[nominal - 96:nominal + 1296, 1]
                lag = int(np.argmax(np.correlate(search, ref, mode='valid'))) - 96
                need(abs(lag) <= 24, f'cue_audio_lag_{name}')
                sync[name] = {'event_frame': frame, 'lag_samples': lag,
                              'relative_rms_error': round(relative, 5)}
    return {'sample_rate': RATE, 'logical_samples': SAMPLES, 'decoded_samples': len(decoded),
            'decoded_surplus_samples': len(decoded) - SAMPLES, 'peak_int16': peak,
            'peak_dbfs': round(float(20 * np.log10(peak / 32768)), 3),
            'precontact_frames_half_open': [quiet_start // SPF, first_touch // SPF],
            'precontact_max_error_int16': early_error,
            'stem_onset_samples': onsets, 'decoded_contact_sync': sync}


def manifest_check():
    manifest = load(ROOT / 'MANIFEST.json')
    need(manifest['unit'] == 'SN-EF-SHORT', 'manifest_unit')
    expected = {str(path.relative_to(ROOT)) for path in ROOT.rglob('*')
                if path.is_file() and path != ROOT / 'MANIFEST.json'
                and not any(part.startswith('.') for part in path.relative_to(ROOT).parts)}
    need(expected == set(manifest['files']), 'manifest_file_list')
    for name, record in manifest['files'].items():
        item = ROOT / name
        need(item.stat().st_size == record['bytes'] and sha(item) == record['sha256'], f'file_digest_{name}')
    for path, digest in manifest['input_pins'].items():
        need(sha(path) == digest, f'input_digest_{path}')


def positive(timeline):
    manifest_check()
    timeline_check(timeline)
    video, audio = stream_specs(MOVIE)
    clock = packet_clock(MOVIE, video, audio)
    seeks, order = decode_seek(MOVIE)
    picture = picture_check(MOVIE, timeline)
    pcm = pcm_check(MOVIE, timeline, load_stems())
    captions = caption_check(MOVIE)
    with Image.open(ROOT / 'contact-sheet.png') as sheet:
        sheet.verify()
    need(probe(MOVIE, '-show_format')['format']['tags']['title'] == TITLE, 'title_metadata')
    checkpoint()
    return {'status': 'PASS_PRIVATE_CLAY_TECHNICAL', 'manifest_verified': True,
            'decoded_eof': {'video': True, 'audio': True, 'subtitles': True, 'archive': True},
            'frames': FRAMES, 'resolution': [WIDTH, HEIGHT], 'fps': FPS, 'captions': captions,
            'packet_clock': clock, 'decoded_frame_order_sha256': order, 'cut_seeks': seeks,
            'picture': picture, 'audio': pcm}


def negative(timeline):
    timeline_check(timeline)
    stream_specs(MOVIE)
    stems = load_stems()
    result = {}

    def reject(name, expected, operation):
        try:
            operation()
        except Rejected as error:
            if str(error) == expected:
                result[name] = expected
                return
            raise RuntimeError(f'{name}: unexpected refusal {error}') from error
        raise RuntimeError(f'{name}: expected refusal did not fire')

    for label, roster in {'dropped': [0, 1, 3], 'reordered': [0, 2, 1, 3],
                          'duplicated': [0, 1, 1, 3]}.items():
        altered = copy.deepcopy(timeline)
        altered['shots'] = [altered['shots'][i] for i in roster]
        reject(label, 'timeline_shot_order', lambda: timeline_check(altered))

    with tempfile.TemporaryDirectory(prefix='.controls-', dir=ROOT) as folder:
        dest = Path(folder)

        def mux(name, tail, audio_input=None):
            path = dest / f'{name}.mp4'
            inputs = [] if audio_input is None else ['-i', audio_input]
            captures = ['-map', '0:a:0', '-c:a', 'copy'] if not inputs else [
                '-map', '1:a:0', '-c:a', 'aac', '-b:a', '192k']
            capture([*FFMPEG, '-y', '-i', MOVIE, *inputs, '-map', '0:v:0', '-c:v', 'copy',
                     *captures, '-map', '0:s:0', '-c:s', 'copy', *tail, path])
            return path

        language = mux('language', ['-metadata:s:s:0', 'language=spa'])
        reject('wrong_language', 'caption_language', lambda: stream_specs(language))
        truncated = mux('tail', ['-t', '29'])
        reject('truncated_tail', 'picture_duration', lambda: stream_specs(truncated))
        early_crt = dest / 'early-crt.mp4'
        x, y = timeline['picture']['screen_probe_xy']['master']
        # Change only the measured screen region during the pre-contact interval.
        box = f"drawbox=x={x-10}:y={y-10}:w=20:h=20:color=0x589c73:t=fill:enable='between(n,304,327)'"
        capture([*FFMPEG, '-y', '-threads', '4', '-i', MOVIE, '-map', '0:v:0', '-an', '-sn',
                 '-filter_threads', '2', '-vf', box, '-threads:v', '4', '-c:v', 'libx264',
                 '-preset', 'ultrafast', early_crt])
        reject('early_crt', 'crt_activation_frame', lambda: screen_measure(early_crt, timeline))
        for label, signal, expected in (
            ('silent', np.zeros_like(stems['room']), 'silent_mux_audio'),
            ('leading', sum(stems.values()) - stems['play'] + np.roll(stems['play'], -12 * SPF, axis=0),
             'leading_mux_effect'),
        ):
            wav = dest / f'{label}.wav'
            with wave.open(str(wav), 'wb') as file:
                file.setparams((2, 2, RATE, SAMPLES, 'NONE', 'not compressed'))
                file.writeframes(signal.astype('<i2').tobytes())
            fault = mux(label, [], wav)
            reject(label, expected, lambda: pcm_check(fault, timeline, stems))
    checkpoint()
    return {'status': 'REJECTED_AS_INTENDED', 'controls': result}


if __name__ == '__main__':
    mode = sys.argv[1]
    try:
        timeline = load(ROOT / 'timeline.json')
        result = positive(timeline) if mode == 'positive' else negative(timeline)
        print(json.dumps(result, sort_keys=True))
        sys.exit(0 if mode == 'positive' else 1)
    except Exception as error:
        refusal(error, ['./check.sh', mode], 'after the gate inputs or execution problem is corrected')
        sys.exit(2)
