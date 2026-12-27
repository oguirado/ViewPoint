#!/usr/bin/env python3
"""Check the actual decoded movies and the editable fixture handoff."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import wave
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

from clay import AA, Stage
from story import ROOT, OUTPUT_FILES, SOURCE_FILES, Refusal, bind_clay, digest, inputs, read, refusal, validate

BASE = ['./check.sh']
WIDTH, HEIGHT = 640, 360
FRAME_BYTES = WIDTH*HEIGHT*3
CLIP = 'animatic.mp4'
CONTROL = 'comparison.mp4'
ARCHIVE = 'picture-lossless.mkv'
FORK_CONTROL = 'controls/fork-clear.mp4'
MAX_CONTACT_GAP_SQUARED = 5
FFPROBE = '/usr/bin/ffprobe'
FFMPEG = '/usr/bin/ffmpeg'


def need(ok, reason):
    if not ok:
        raise Refusal(reason)


def probe(path):
    info = json.loads(subprocess.check_output([FFPROBE, '-v', 'error', '-show_streams',
        '-show_entries', 'stream=codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,time_base,channels,sample_rate,duration',
        '-show_frames', '-show_entries', 'frame=media_type,best_effort_timestamp', '-of', 'json', str(path)]))
    video = [s for s in info['streams'] if s['codec_type'] == 'video']
    audio = [s for s in info['streams'] if s['codec_type'] == 'audio']
    need(len(video) == 1, 'picture_track')
    video = video[0]
    video_pts = [frame['best_effort_timestamp'] for frame in info['frames'] if frame['media_type'] == 'video']
    need(len(video_pts) == 720, 'video_frame_count')
    need((video['width'],video['height'],video['avg_frame_rate']) == (WIDTH, HEIGHT, '24/1'), 'video_clock')
    need(all(a < b for a,b in zip(video_pts, video_pts[1:])), 'nonmonotonic_pts')
    clock = Fraction(video['time_base'])
    if path.suffix == '.mp4':
        need(all(pts*clock == Fraction(index,24) for index,pts in enumerate(video_pts)), 'retimed_picture')
        need(video['codec_name'] == 'h264' and video['pix_fmt'] == 'yuv420p', 'picture_codec')
        need(len(audio) == 1 and (audio[0]['codec_name'], audio[0]['channels'], audio[0]['sample_rate'],
             Fraction(audio[0]['duration'])) == ('aac', 2, '48000', 30), 'audio_clock')
    else:
        need(not audio and video['codec_name'] == 'ffv1' and
             all(abs(pts*clock-Fraction(i,24)) <= clock/2 for i,pts in enumerate(video_pts)), 'archive_clock')
    return video_pts, video['time_base']


def raw_frames(path):
    proc = subprocess.Popen([FFMPEG,'-nostdin','-hide_banner','-loglevel','error','-xerror','-threads','2',
                             '-i',str(path),'-map','0:v:0','-an','-sn','-filter_threads','1',
                             '-fps_mode','passthrough','-f','rawvideo','-pix_fmt','rgb24','-threads:v','2','pipe:1'],
                            stdout=subprocess.PIPE)
    try:
        while data := proc.stdout.read(FRAME_BYTES):
            if len(data) != FRAME_BYTES:
                raise RuntimeError('short RGB picture during decode')
            yield data
    finally:
        proc.stdout.close()
        rc = proc.wait()
    if rc:
        raise RuntimeError(f'full picture decode failed with rc {rc}')


def fork_gap_squared(region):
    """Measure the gap between the orange cap and the visible cyan fork tips in RGB."""
    r, g, b = np.moveaxis(region.astype(np.int16), -1, 0)
    cap = np.argwhere((r > 125) & (r-g > 52) & (g-b > 17))
    fork = np.argwhere((g > 133) & (b > 130) & (b-r > 24) & (g-r > 33))
    if len(cap) < 60:
        raise Refusal('decoded_play_cap_ambiguous')
    if len(fork) < 3:
        return None
    distances = ((cap[:, None, :] - fork[None, :, :]) ** 2).sum(axis=2)
    return int(distances.min())


def picture(path, edl, stage):
    points = {camera: stage.screen_probe(camera) for camera in stage.views}
    cameras = tuple(stage.views)

    def thumbnail(image):
        return np.asarray(image.resize((48, 27), Image.Resampling.BOX), dtype=np.int16)

    # The static set composition identifies the camera independently of EDL cut points.
    references = np.stack([thumbnail(stage.backgrounds[camera]) for camera in cameras])
    pts, clock = probe(path)
    screen = []
    observed = []
    margins = []
    contact_gaps = {}
    cap_x, cap_y = (value//AA for value in stage.views['master'].point(stage.set['cap_top']))
    contact_roi = [cap_x-16, cap_y-17, cap_x+16, cap_y+17]
    left, top, right, bottom = contact_roi
    dig = hashlib.sha256()
    for buffer in raw_frames(path):
        thumbnail_rgb = thumbnail(Image.frombytes('RGB', (WIDTH, HEIGHT), buffer))
        errors = np.abs(references - thumbnail_rgb).mean(axis=(1, 2, 3))
        winner, runner_up = np.argsort(errors)[:2]
        margin = float(errors[runner_up] - errors[winner])
        need(margin >= 1.0 and errors[winner] <= 25, 'picture_camera_ambiguous')
        camera = cameras[winner]
        margins.append(margin)
        if not observed or observed[-1]['camera'] != camera:
            observed.append({'camera': camera, 'first_frame': len(screen), 'first_pts': pts[len(screen)]})
        pic = np.frombuffer(buffer, dtype=np.uint8).reshape(HEIGHT,WIDTH,3)
        if camera == 'master':
            contact_gaps[len(screen)] = fork_gap_squared(pic[top:bottom, left:right])
        x,y = points[camera]
        need(2 <= x < WIDTH-2 and 2 <= y < HEIGHT-2, 'screen_roi')
        screen.append(float(pic[y-2:y+3,x-2:x+3,1].mean()))
        dig.update(buffer)
    need(len(screen) == 720, 'decode_frame_count')
    marks = edl['marks']
    expected = marks['crt_on']
    lit = [value >= 80 for value in screen]
    onset = next((f for f, status in enumerate(lit) if status), None)
    transitions = [f for f in range(1, len(lit)) if lit[f-1] != lit[f]]
    dark_peak = round(max(screen[:expected]), 2)
    light_floor = round(min(screen[expected:]), 2)
    contact = [f for f, gap in contact_gaps.items() if gap is not None and gap <= MAX_CONTACT_GAP_SQUARED]
    return {'sha256': digest(path), 'decoded_rgb_sha256': dig.hexdigest(), 'frames': len(screen),
            'time_base': clock, 'pts_first': pts[0], 'pts_last': pts[-1], 'camera_runs': observed,
            'cut_frames': [run['first_frame'] for run in observed[1:]],
            'cut_pts': [run['first_pts'] for run in observed[1:]],
            'minimum_camera_match_margin': round(min(margins), 3),
             'decoded_contact': {'method': 'nearest visible fork tip and PLAY cap pixels',
                                 'roi_xyxy': contact_roi, 'max_squared_pixel_gap': MAX_CONTACT_GAP_SQUARED,
                                 'frames': contact, 'first_frame': contact[0] if contact else None,
                                 'first_pts': pts[contact[0]] if contact else None,
                                 'gap_squared_px_by_frame': {f: gap for f, gap in contact_gaps.items()
                                                             if gap is not None}},
            'crt_first_lit': onset, 'crt_transitions': transitions, 'crt_early': onset is not None and onset < expected,
            'crt_all_lit_after_contact': all(lit[expected:]),
            'green_pre_onset_max': dark_peak, 'green_post_onset_min': light_floor}


def assert_picture_edit(stats, edl):
    measured = [(run['camera'], run['first_frame']) for run in stats['camera_runs']]
    expected = [(shot['camera'], shot['edit'][0]) for shot in edl['shots']]
    need(measured == expected, 'decoded_shot_order')


def assert_contact(stats, edl):
    start, end = (edl['marks'][key] for key in ('first_touch', 'cap_up'))
    contact = stats['decoded_contact']
    if contact['frames'] != list(range(start, end+1)):
        raise Refusal('decoded_fork_contact', contact)


def audio_samples(path):
    pcm = subprocess.check_output([FFMPEG,'-nostdin','-v','error','-xerror','-i',str(path),'-vn',
                                    '-c:a','pcm_s16le','-f','s16le','pipe:1'])
    return np.frombuffer(pcm, dtype='<i2').reshape(-1, 2).astype(np.int32)


def compare_audio(path, mix, room, edl, frame_samples, sample_rate):
    samples = audio_samples(path)
    count = len(mix)
    need(count <= len(samples) < count+1024, 'mux_audio_decode_duration')
    peak = int(np.max(np.abs(samples)))
    need(1000 < peak < 32767, 'mux_audio_peak')
    marks = edl['marks']
    before = marks['first_touch']*frame_samples
    early = slice(before-4*frame_samples, before)
    precontact_error = int(np.max(np.abs(samples[early]-room[early])))
    need(precontact_error <= 700, 'mux_audio_precontact')
    windows = {'play': (marks['cap_bottom'], 0, .068), 'crt': (marks['crt_on'], .084, .28)}
    sync = {}
    for cue, (frame, start, end) in windows.items():
        onset = frame*frame_samples
        window = slice(onset+round(start*sample_rate), onset+round(end*sample_rate))
        observed = samples[window].astype(np.float64)-room[window]
        reference = (mix[window]-room[window]).astype(np.float64)
        reference_norm = np.linalg.norm(reference)
        need(reference_norm > 0, f'silent_reference_cue:{cue}')
        error = float(np.linalg.norm(observed-reference)/reference_norm)
        if error > .40:
            raise Refusal(f'mux_audio_{cue}_sync', {'relative_rms_error': error})
        sync[cue] = {'first_sample': window.start, 'last_sample_exclusive': window.stop,
                     'relative_rms_error': round(error, 5)}
    return {'sample_frames_decoded_including_aac_padding': len(samples), 'peak_int16': peak,
            'precontact_max_error_int16': precontact_error, 'cue_sync': sync}


def audio_stems(edl, cues):
    report = {}
    tracks = {}
    sample_rate = cues['sample_rate']
    frame_samples = sample_rate // edl['fps']
    marks = edl['marks']
    onsets = {'room': 0, 'steps': marks['footfalls'][0], 'play': marks['cap_bottom'], 'crt': marks['crt_on']}
    for stem, first in onsets.items():
        with wave.open(str(ROOT/'stems'/f'{stem}.wav')) as source:
            shape = (source.getnchannels(), source.getsampwidth(), source.getframerate(), source.getnframes())
            need(shape == (2, 2, sample_rate, 720*frame_samples), 'stem_clock')
            samples = np.frombuffer(source.readframes(shape[-1]), dtype='<i2').reshape(-1, 2)
        seen = np.flatnonzero(np.any(samples, axis=1))
        need(len(seen) and seen[0]//frame_samples == first, 'stem_onset')
        tracks[stem] = samples.astype(np.int32)
        report[stem] = {'first_nonzero_sample': int(seen[0]), 'frame': int(seen[0]//frame_samples),
                         'peak_int16': int(np.max(np.abs(tracks[stem])))}
    return tracks, report, frame_samples


def audio_check(edl, cues):
    tracks, report, frame_samples = audio_stems(edl, cues)
    return report | {'mux': compare_audio(ROOT/CLIP, sum(tracks.values()), tracks['room'],
                                          edl, frame_samples, cues['sample_rate']),
                     'captions': captions_check(cues)}


def captions_check(cues):
    def millis(stamp):
        hrs, mins, secs = stamp.split(':')
        sec, ms = secs.split(',')
        return ((int(hrs)*60+int(mins))*60+int(sec))*1000+int(ms)

    expected = [cue for cue in cues['cues'] if cue['caption']]
    entries = (ROOT/'captions.en.srt').read_text().strip().split('\n\n')
    need(len(entries) == len(expected), 'caption_count')
    for index, (entry,cue) in enumerate(zip(entries, expected), 1):
        number, clock, caption = entry.splitlines()
        start, end = map(millis, clock.split(' --> '))
        need((number, start, end, caption) == (str(index), round(cue['start']*1000/24),
             round(cue['end']*1000/24), cue['caption']), 'caption_sync')
    return len(entries)


def measure_proxy(edl, stage, poses):
    marks = edl['marks']
    cx, cy, rest_z = stage.set['cap_top']
    actual_contact = []
    cap_drop = []
    approach_clear = []
    start, end = edl['shots'][1]['edit']
    for frame in range(start, end):
        _, _, _, tip, top = stage.hand(poses[frame-start])
        cap_drop.append(rest_z-top)
        both_over_cap = abs(tip[0]-cx) <= .21 and abs(tip[1]-cy)+.058 <= .13
        if both_over_cap and frame < marks['first_touch']:
            approach_clear.append(tip[2]-top)
        if both_over_cap and abs(tip[2]-top) < 1e-8:
            actual_contact.append(frame)
    need(approach_clear and min(approach_clear) > 0, 'proxy_reach_penetration')
    need(actual_contact == list(range(marks['first_touch'], marks['cap_up']+1)), 'proxy_hand_contact')
    need(120+cap_drop.index(max(cap_drop)) == marks['cap_bottom'], 'proxy_cap_bottom')
    planted_poses = poses[marks['loaded_stop']-start:marks['reach_start']-start+1]
    need(all(p['lift'] == [0, 0] and p['feet'] == planted_poses[0]['feet'] for p in planted_poses), 'proxy_stop_foot_slide')
    return {'tip_locator_contact_inclusive': [actual_contact[0], actual_contact[-1]],
            'tip_locator_min_precontact_clearance_m': round(min(approach_clear), 6),
            'cap_travel_m': round(max(cap_drop), 6), 'fixed_stop_boots_inclusive': [marks['loaded_stop'], marks['reach_start']]}


def verify_inputs_and_files():
    edl, assembly, assets, cues = inputs()
    receipt = read(ROOT/'evidence'/'render.json')
    assert_receipt(receipt, edl)
    bound, clips = bind_clay(edl, assets, cues)
    alternative, contrast_clips = bind_clay(edl, assets, cues, fork_clear=True)
    for name, expected in (('adapter-bind', bound), ('adapter-fork-clear-bind', alternative)):
        path = ROOT/'evidence'/f'{name}.json'
        need(digest(path) == receipt[name.replace('-', '_')+'_sha256'] and read(path) == expected,
             'stale_adapter_binding')
    for index, (shot, contrast, rendered) in enumerate(zip(bound['shots'], alternative['shots'],
                                                            receipt['bound_clip_render'], strict=True)):
        need((shot['id'], shot['source'], shot['clip'], contrast['clip']) ==
             (rendered['id'], rendered['source'], rendered['clip'], rendered['fork_clear_clip']),
             'clip_render_binding')
        differs = index == 1
        need((shot['clip'] != contrast['clip']) == differs and
             (rendered['raw_rgb_sha256'] != rendered['fork_clear_raw_rgb_sha256']) == differs and
             (rendered['fork_clear_changed_frames'] > 0) == differs, 'fork_control_not_isolated_to_bound_clip')
    main_poses = clips[bound['shots'][1]['clip']['name']]
    alternative_poses = contrast_clips[alternative['shots'][1]['clip']['name']]
    changed = {channel for main, alt in zip(main_poses, alternative_poses, strict=True)
               for channel in main if main[channel] != alt[channel]}
    need(changed == {'fork_lift_m'}, 'fork_control_changed_other_pose_channels')
    return edl, assembly, assets, cues, receipt, main_poses


def assert_receipt(receipt, edl):
    need((receipt.get('schema'), receipt.get('status'), receipt.get('unit'), receipt.get('frames_encoded'),
          receipt.get('fps'), receipt.get('resolution'), receipt.get('ffmpeg_encoder_rcs')) ==
         ('rp4.story-render-receipt/v1', 'RENDERED_CLAY_FIXTURE', edl['unit'], edl['shots'][-1]['edit'][1],
           edl['fps'], edl['resolution'], [0, 0, 0]), 'render_receipt')
    for field, required in (('source_sha256', SOURCE_FILES), ('outputs', OUTPUT_FILES)):
        pinned = receipt.get(field)
        need(isinstance(pinned, dict) and pinned.keys() == required, f'incomplete_render_{field}')
        for name, expected in pinned.items():
            path = ROOT/name
            need(path.is_file() and path.resolve().is_relative_to(ROOT) and digest(path) == expected, 'stale_render_bytes')


def expect_rejection(case, operation, expected):
    try:
        operation()
    except Refusal as exc:
        if str(exc) == expected:
            return {'case': case, 'reason': str(exc)}
        raise RuntimeError(f'{case} refused for the wrong reason: {exc}') from exc
    raise RuntimeError(f'{case} was accepted')


def media_pins(receipt, *names):
    return {'render_receipt_sha256': digest(ROOT/'evidence'/'render.json'),
            'tested_media_sha256': {name: receipt['outputs'][name] for name in names}}


def swap_lit_segments(path, edl):
    first, second = (shot['edit'][0] for shot in edl['shots'][2:])
    third = second + second - first
    total = edl['shots'][-1]['edit'][1]
    segments = [(0, first), (second, third), (first, second), (third, total)]
    graph = '[0:v]split=4[v0][v1][v2][v3];'
    graph += ''.join(f'[v{i}]trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS[s{i}];'
                     for i, (a, b) in enumerate(segments))
    graph += '[s0][s1][s2][s3]concat=n=4:v=1:a=0[v]'
    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-xerror', '-threads', '2', '-i', str(ROOT/CLIP),
                    '-filter_complex_threads', '1', '-filter_complex', graph, '-map', '[v]', '-map', '0:a:0',
                    '-c:v', 'libx264', '-preset', 'fast', '-crf', '17', '-threads:v', '2', '-pix_fmt', 'yuv420p',
                    '-r', '24', '-c:a', 'copy', '-video_track_timescale', '24000', str(path)], check=True)


def advance_play_click(path, edl, cues):
    tracks, _, frame_samples = audio_stems(edl, cues)
    reference = sum(tracks.values())
    click = tracks['play']
    advance = 8*frame_samples
    shifted = np.zeros_like(click)
    shifted[:-advance] = click[advance:]
    mixed = reference-click+shifted
    rate = cues['sample_rate']
    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-f', 's16le', '-ar', str(rate), '-ac', '2',
                    '-i', 'pipe:0', '-c:a', 'aac', '-b:a', '160k', str(path)],
                   input=np.clip(mixed, -32768, 32767).astype('<i2').tobytes(), check=True)
    return expect_rejection('leading_mux_play_click',
                            lambda: compare_audio(path, reference, tracks['room'], edl, frame_samples, rate),
                            'mux_audio_precontact') | {'click_advanced_samples': advance}


def negative(edl, assembly, assets, cues, receipt, stage):
    def model(kind, mutate, expected, alter_assets=lambda data: None):
        altered, changed_assets = copy.deepcopy((assembly, assets))
        mutate(altered['shots'])
        alter_assets(changed_assets)
        return expect_rejection(kind, lambda: validate(edl, altered, changed_assets), expected)

    def missing_pin(field, file):
        altered = copy.deepcopy(receipt)
        del altered[field][file]
        return expect_rejection(f'missing_pin:{file}', lambda: assert_receipt(altered, edl),
                                f'incomplete_render_{field}')

    def stale_final(shots):
        shots[-1]['assets']['rig']['sha256'] = '0'*64

    def corrupt_final(shots):
        stale_final(shots)
        shots[-1]['camera_definition'] = {}

    model_controls = [model('dropped_shot', lambda shots: shots.pop(2), 'shot_order'),
        model('duplicated_shot', lambda shots: shots.__setitem__(2, shots[1]), 'shot_order'),
        model('reordered_shots', lambda shots: shots.reverse(), 'shot_order'),
        model('ambiguous_camera', lambda shots: shots[1]['camera_definition'].update(id='crt'), 'ambiguous_camera'),
        model('short_clip_roster_and_corrupt_final_shot', corrupt_final, 'motion_clip_count',
              lambda data: data['motion']['clips'].pop()),
        model('stale_final_shot_companion', stale_final, 'stale_companion'),
        missing_pin('outputs', CLIP), missing_pin('source_sha256', 'inputs/assemble-resolved.fixture.json')]
    measured = picture(ROOT/CONTROL, edl, stage)
    assert_picture_edit(measured, edl)
    assert_contact(measured, edl)
    if not (measured['crt_early'] and measured['crt_transitions'] == [edl['controls']['early_activation']]
            and measured['crt_first_lit'] < measured['decoded_contact']['first_frame']
            and measured['crt_all_lit_after_contact']):
        raise RuntimeError(f'negative movie did not exhibit the intended early activation: {measured}')
    fork = picture(ROOT/FORK_CONTROL, edl, stage)
    assert_picture_edit(fork, edl)
    if (fork['crt_transitions'] != [edl['marks']['crt_on']] or not fork['crt_all_lit_after_contact'] or
            fork['decoded_contact']['first_frame'] is not None):
        raise RuntimeError('fork-clear control must retain CRT timing and lack decoded contact')
    fork_rejection = expect_rejection('bound_fork_clear_clip',
                                     lambda: assert_contact(fork, edl), 'decoded_fork_contact')
    with tempfile.TemporaryDirectory(prefix='.check-media-', dir=ROOT) as scratch:
        swapped = Path(scratch)/'swapped-lit-segments.mp4'
        swap_lit_segments(swapped, edl)
        reordered = picture(swapped, edl, stage)
        if reordered['crt_transitions'] != [edl['marks']['crt_on']] or not reordered['crt_all_lit_after_contact']:
            raise RuntimeError('media-order control changed CRT timing')
        media_control = expect_rejection('swapped_lit_movie_segments', lambda: assert_picture_edit(reordered, edl),
                                         'decoded_shot_order') | {'measured': reordered}
        audio_control = advance_play_click(Path(scratch)/'leading-play.m4a', edl, cues)
    print(json.dumps({'reason': 'early_crt_activation', 'retry_when': 'use the picture with contact-bound CRT onset',
                      'next_command': BASE+['positive'], 'status': 'CONTROL_REJECTED',
                      'measured': measured, 'model_controls': model_controls, 'media_control': media_control,
                      'fork_control': fork_rejection | {'measured': fork}, 'audio_control': audio_control,
                      **media_pins(receipt, CONTROL, FORK_CONTROL)}, sort_keys=True))
    return 1


def main(args):
    if args not in (['positive'], ['negative']):
        refusal('invalid_check_mode', BASE+['positive'])
        return 2
    try:
        edl, assembly, assets, cues, receipt, poses = verify_inputs_and_files()
        stage = Stage(assets)
        if args == ['negative']:
            return negative(edl, assembly, assets, cues, receipt, stage)
        candidate = picture(ROOT/CLIP, edl, stage)
        archive = picture(ROOT/ARCHIVE, edl, stage)
        for stats in (candidate, archive):
            assert_picture_edit(stats, edl)
            assert_contact(stats, edl)
            need(stats['crt_transitions'] == [edl['marks']['crt_on']] and stats['crt_first_lit'] == edl['marks']['crt_on']
                 and stats['crt_all_lit_after_contact'], 'candidate_crt_timing')
        print(json.dumps({'status': 'PASS_FIXTURE_TECHNICAL', 'candidate': candidate, 'archive': archive,
                          'audio': audio_check(edl, cues), 'cut_frames': candidate['cut_frames'],
                          'proxy_geometry': measure_proxy(edl, stage, poses),
                          'contact_frame': candidate['decoded_contact']['first_frame'],
                          **media_pins(receipt, CLIP, ARCHIVE)}, sort_keys=True))
        return 0
    except (Refusal, OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        refusal(str(exc), BASE+args, detail=getattr(exc, 'detail', None))
        return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
