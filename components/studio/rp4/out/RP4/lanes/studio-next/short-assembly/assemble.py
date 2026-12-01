"""Conform the bound story clay at delivery resolution and finish its soundtrack."""
import copy
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from shortlib import (ADAPTER, CUES, FFMPEG, FPS, FRAMES, HEIGHT, HERO, RATE, ROOT,
                      SPF, STEMS, STORY, TITLE, WIDTH, Rejected, capture, checkpoint,
                      load, need, refusal, sha, subtitles, write)

sys.path.insert(0, str(STORY))
import clay
import story

sys.path.insert(0, str(ADAPTER))
import episode_bind as adapter

DOOR_START, DOOR_STOP = 8, 30
SHEET = (
    (0, 'Establish'), (30, 'Door opens'), (100, 'GemDroid notices'),
    (120, 'Cut to master'), (185, 'Crosses the room'), (270, 'Loaded stop'),
    (322, 'Fork contacts PLAY'), (328, 'Cap down / CRT on'), (355, 'Release'),
    (408, 'Cut to lit CRT'), (528, 'Cut to reaction'), (719, 'End hold'),
)
BT709 = ['-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709',
         '-color_range', 'tv']


class ShortStage(clay.Stage):
    def door(self, view, draw, frame):
        # The wall pocket stays in world coordinates across the wide and master.
        t = min(1, max(0, (frame - DOOR_START) / (DOOR_STOP - DOOR_START)))
        opening = t * t * (3 - 2 * t)
        left, right, front, bottom, top = -4.86, -3.15, 2.39, .14, 2.93
        mid = left + (right - left) * opening

        def quad(lo, hi, y, low, high, fill):
            view.poly(draw, [(lo, y, low), (hi, y, low), (hi, y, high), (lo, y, high)], fill)

        quad(left - .09, right + .09, front, bottom - .06, top + .1, (43, 55, 56))
        quad(left, right, front - .01, bottom, top, (26, 39, 40))
        if mid < right:
            quad(mid, right, front - .02, bottom, top, (101, 116, 111))
            view.line(draw, [(mid, front - .025, bottom), (mid, front - .025, top)],
                      (165, 178, 162))
        view.line(draw, [(left - .10, front - .03, top + .05),
                         (right + .10, front - .03, top + .05)], (162, 157, 134), 2)
        view.line(draw, [(left, front - .035, bottom), (right, front - .035, bottom)],
                  (161, 132, 88), 2)

    def frame(self, camera_id, frame, crt_on, pose):
        view = self.views[camera_id]
        canvas = self.backgrounds[camera_id].copy()
        draw = ImageDraw.Draw(canvas)
        if camera_id in ('wide', 'master'):
            self.door(view, draw, frame)
        on = frame >= crt_on
        self.screen(view, draw, frame, pose, on)
        x, y, cap = self.set['cap_top']
        travel = self.set['cap_travel'] * pose['press']
        view.box(draw, (x, y, cap - .038 - travel), (.42, .26, .076), (209, 103, 62))
        if camera_id != 'crt':
            self.robot(view, draw, pose, on)
        return canvas.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


def sound(directory, marks):
    rng = np.random.default_rng(1127)
    t = np.arange(FRAMES * SPF) / RATE
    room = (.007 * np.sin(2 * np.pi * 52 * t) + .004 * np.sin(2 * np.pi * 117 * t)
            + .0012 * rng.normal(size=len(t)))
    mono = {name: np.zeros_like(room) for name in STEMS}
    mono['room'] = room

    def impact(stem, frame, seconds, gain, hz, delay=0, decay=6):
        length = round(seconds * RATE)
        x = np.arange(length) / RATE
        grit = rng.normal(0, .48, length)
        transient = (grit * .35 + .65 * np.cos(2 * np.pi * hz * x)) * np.exp(-decay * x / seconds)
        start = frame * SPF + delay
        mono[stem][start:start + length] += gain * transient

    slide = (DOOR_STOP - DOOR_START) * SPF
    x = np.arange(slide) / RATE
    grit = rng.normal(size=slide + 8)
    grit = np.convolve(grit, np.full(9, 1 / 9), mode='valid')
    envelope = np.sin(np.pi * (np.arange(slide) + 1) / (slide + 1)) ** 1.4
    mono['door'][DOOR_START * SPF:DOOR_STOP * SPF] = envelope * (
        .063 * grit + .031 * np.sin(2 * np.pi * (91 * x + 20 * x**2)))
    impact('door', DOOR_START, .08, .052, 274)
    impact('door', DOOR_STOP, .35, .20, 70)
    impact('door', DOOR_STOP, .11, .11, 192, 540)
    for i, frame in enumerate(marks['footfalls']):
        impact('steps', frame, .20, .25 if frame == marks['loaded_stop'] else .174, 82 + 25 * (i % 2))
        impact('steps', frame, .13, .15, 185 + 32 * (i % 2), 367)
    impact('play', marks['cap_bottom'], .08, .36, 640)
    impact('play', marks['cap_bottom'], .037, .15, 1110, 132)
    impact('crt', marks['crt_on'], .41, .127, 385, 115)
    seconds_on = t - marks['crt_on'] / FPS
    hum = np.clip(seconds_on * 5, 0, 1) * np.clip((30 - t) / 1.9, 0, 1)
    mono['crt'] += hum * (.033 * np.sin(2 * np.pi * 106 * t)
                          + .011 * np.sin(2 * np.pi * 212 * t) + .004 * np.sin(2 * np.pi * 424 * t))
    pan = {'room': (.97, .96), 'door': (1., .68), 'steps': (.97, .91),
           'play': (.84, 1.), 'crt': (.76, 1.)}
    (directory / 'stems').mkdir()

    def pcm(path, signal):
        with wave.open(str(path), 'wb') as wav:
            wav.setparams((2, 2, RATE, len(t), 'NONE', 'not compressed'))
            wav.writeframes(signal.astype('<i2').tobytes())

    mix = np.zeros((len(t), 2), dtype=np.int32)
    for stem, signal in mono.items():
        stereo = np.rint(signal[:, None] * pan[stem] * 32767).astype(np.int32)
        pcm(directory / 'stems' / f'{stem}.wav', stereo)
        mix += stereo
    need(np.abs(mix).max() < 32767, 'source_mix_clipped')
    pcm(directory / 'mix.wav', mix)
    (directory / 'captions.en.srt').write_text(subtitles(), encoding='utf-8')


def picture(directory, shots, poses, stage, marks):
    cuts = ','.join(f'{shot["edit_start"] / FPS:.3f}' for shot in shots[1:])
    argv = [*FFMPEG, '-y', '-filter_threads', '2', '-f', 'rawvideo', '-pixel_format', 'rgb24',
            '-video_size', f'{WIDTH}x{HEIGHT}', '-framerate', str(FPS), '-i', 'pipe:0',
            '-an', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
            '-c:v', 'libx264', '-threads', '5', '-crf', '15', '-preset', 'fast',
            '-g', '24', '-bf', '0', '-sc_threshold', '0', '-force_key_frames', cuts,
            '-video_track_timescale', '24000', *BT709, str(directory / 'picture.mp4'),
            '-an', '-c:v', 'ffv1', '-level', '3', '-threads', '3', '-pix_fmt', 'bgr0',
            str(directory / 'picture-lossless.mkv')]
    with subprocess.Popen(argv, stdin=subprocess.PIPE) as encoder:
        try:
            for shot in shots:
                camera = shot['camera_definition']['id']
                samples = poses[shot['clip']['name']]
                first, last = shot['source']['in'], shot['source']['out']
                for source in range(first, last + 1):
                    edit_frame = shot['edit_start'] + source - first
                    frame = stage.frame(camera, edit_frame, marks['crt_on'], samples[source - 1])
                    encoder.stdin.write(frame.tobytes())
                print(f"Rendered {shot['id']} through edit frame {shot['edit_end']}", flush=True)
                checkpoint()
        finally:
            try:
                encoder.stdin.close()
            except BrokenPipeError:
                pass
        if encoder.wait():
            raise RuntimeError('picture encoder failed')
    return argv


def contact_sheet(target):
    chosen = '+'.join(f'eq(n\\,{frame})' for frame, _ in SHEET)
    argv = [*FFMPEG, '-threads', '4', '-i', target / 'short.mp4', '-an', '-sn', '-filter_threads', '2',
            '-vf', f'select={chosen},scale=512:288:flags=lanczos', '-fps_mode', 'passthrough',
            '-threads:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1']
    raw = capture(argv)
    tile = 512 * 288 * 3
    need(len(raw) == len(SHEET) * tile, 'contact_sheet_frame_count')
    sheet = Image.new('RGB', (1624, 1448), '#171e20')
    draw = ImageDraw.Draw(sheet)
    regular = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    heading = ImageFont.truetype(clay.FONT, 32)
    label = ImageFont.truetype(regular, 18)
    draw.text((28, 20), TITLE, font=heading, fill='#f2ebdb')
    draw.text((29, 62), 'Private clay cut  /  Frames from the final MP4  /  Edit frame numbers start at zero',
              font=label, fill='#bdc7be')
    for i, (frame, name) in enumerate(SHEET):
        row, column = divmod(i, 3)
        x, y = 28 + column * 528, 103 + row * 328
        sheet.paste(Image.frombytes('RGB', (512, 288), raw[i * tile:(i + 1) * tile]), (x, y))
        draw.text((x, y + 296), f'{frame:03d}    {name}', font=label, fill='#e2e2d1')
    sheet.save(target / 'contact-sheet.png')
    return argv


def build():
    need(HERO.is_dir() and not (HERO / 'take.mp4').exists(), 'hero_take_status_changed')
    available = checkpoint()
    catalog = load(ROOT / 'evidence' / 'asset-db-resolved.json')
    need(catalog['schema'] == 'viewpoint.assemble-resolved/v1'
         and len(catalog['shots']) == 1, 'asset_db_resolution_invalid')
    edl, resolved, assets, source_cues = story.inputs()
    binding, poses = story.bind_clay(edl, assets, source_cues)
    marks = edl['marks']
    current_layout = adapter.layout(copy.deepcopy(binding['shots']), FPS)
    need(current_layout['total_edit_frames'] == FRAMES and current_layout['cues'] == binding['cues'],
         'current_adapter_layout_mismatch')
    need(resolved['schema'] == adapter.RESOLVED, 'resolved_clay_schema')
    master = next(shot for shot in binding['shots'] if shot['id'] == 'approach-press')
    need(master['source']['in'] == 1 and master['source']['out'] == master['clip']['frames'] == 288,
         'continuous_master_missing')
    clay.W, clay.H = WIDTH, HEIGHT
    for camera in assets['cameras'].values():
        camera['px_per_meter'] *= WIDTH / edl['resolution'][0]
    stage = ShortStage(assets)
    contact_frames = []
    master_poses = poses[master['clip']['name']]
    for i, pose in enumerate(master_poses, master['edit_start']):
        _, _, _, tip, top = stage.hand(pose)
        cap_x, cap_y, _ = assets['set']['cap_top']
        if (abs(tip[0] - cap_x) <= .21 and abs(tip[1] - cap_y) <= .13 and abs(tip[2] - top) <= .001):
            contact_frames.append(i)
    need(contact_frames == list(range(marks['first_touch'], marks['cap_up'] + 1)),
         'clay_contact_changed')
    commands = []
    with tempfile.TemporaryDirectory(prefix='.build-', dir=ROOT) as folder:
        target = Path(folder)
        sound(target, marks)
        commands.append({'argv': picture(target, binding['shots'], poses, stage, marks), 'rc': 0})
        mux = [*FFMPEG, '-y', '-i', target / 'picture.mp4', '-i', target / 'mix.wav',
               '-i', target / 'captions.en.srt', '-map', '0:v:0', '-map', '1:a:0', '-map', '2:s:0',
               '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-c:s', 'mov_text',
               '-metadata:s:a:0', 'language=und', '-metadata:s:s:0', 'language=eng',
               '-metadata:s:s:0', 'handler_name=English accessibility captions',
               '-disposition:s:0', 'default', '-metadata', f'title={TITLE}',
               '-video_track_timescale', '24000', '-movflags', '+faststart', target / 'short.mp4']
        capture(mux)
        commands.append({'argv': mux, 'rc': 0})
        commands.append({'argv': contact_sheet(target), 'rc': 0})
        timeline = {
            'schema': 'rp4.private-short-timeline/v1', 'unit': 'SN-EF-SHORT',
            'title': TITLE, 'delivery_status': 'private_clay_cut', 'fps': FPS,
            'resolution': [WIDTH, HEIGHT], 'total_edit_frames': FRAMES,
            'edit_ranges': 'zero-based half-open, source one-based inclusive',
            'picture': {'hero_take': 'AUSENTE', 'shot_two': 'continuous_clay_master',
                        'movie_sha256': sha(target / 'short.mp4'),
                        'lossless_sha256': sha(target / 'picture-lossless.mkv'),
                        'screen_probe_xy': {s['camera']: stage.screen_probe(s['camera']) for s in edl['shots']},
                        'play_probe_xy': [xy // clay.AA for xy in stage.views['master'].point(assets['set']['cap_top'])]},
            'asset_db': {'snapshot': catalog['snapshot'], 'resolution_receipt': 'evidence/asset-db-resolved.json',
                         'resolved_shot': catalog['shots'][0]['id'],
                         'status': 'example_resolved_without_admitted_hero_render'},
            'episode_binding': 'evidence/episode-binding.json',
            'caption_language': 'en', 'captions': [
                {'start_frame': a, 'end_frame_exclusive': b, 'text': text} for a, b, text in CUES],
            'sample_rate': RATE, 'audio_stems': {name: f'stems/{name}.wav' for name in STEMS},
            'audio_event_frames': {'room': [0], 'door': [DOOR_START, DOOR_STOP], 'steps': marks['footfalls'],
                                   'play': [marks['cap_bottom']], 'crt': [marks['crt_on']]},
            'contact_frames_inclusive': [contact_frames[0], contact_frames[-1]],
            'marks': marks,
            'shots': [dict(line, clip=bound['clip'], source_assets=bound['assets'])
                      for line, bound in zip(edl['shots'], binding['shots'], strict=True)],
        }
        write(target / 'timeline.json', timeline)
        binding['delivery_resolution'] = [WIDTH, HEIGHT]
        binding['delivery_backend'] = 'native 1080p CPU procedural clay'
        binding['delivery_adapter_layout'] = adapter.pin(ADAPTER / 'episode_bind.py')
        write(ROOT / 'evidence' / 'episode-binding.json', binding)
        for name in ('short.mp4', 'picture-lossless.mkv', 'captions.en.srt', 'contact-sheet.png',
                     'timeline.json'):
            (target / name).replace(ROOT / name)
        (ROOT / 'stems').mkdir(exist_ok=True)
        for name in STEMS:
            (target / 'stems' / f'{name}.wav').replace(ROOT / 'stems' / f'{name}.wav')
    for command in commands:
        command['argv'] = [str(x) for x in command['argv']]
    write(ROOT / 'evidence' / 'render.json',
          {'status': 'RENDERED_NATIVE_CLAY', 'commands': commands,
           'checkpoints_mem_available_bytes': [available, checkpoint()],
           'contact_geometry_frames': contact_frames, 'sheet_frames': [frame for frame, _ in SHEET]})


if __name__ == '__main__':
    try:
        build()
    except (OSError, ValueError, KeyError, RuntimeError, Rejected, story.Refusal,
            adapter.Refused, subprocess.SubprocessError) as error:
        refusal(error, ['./run.sh', 'build'], 'with the same admitted inputs and a healthy CPU scope')
        sys.exit(2)
