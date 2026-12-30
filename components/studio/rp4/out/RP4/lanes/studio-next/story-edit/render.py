#!/usr/bin/env python3
"""Cold-render the resolved clay fixture and the matched early-activation contrast."""
import hashlib
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

from clay import Stage
from story import ROOT, OUTPUT_FILES, SOURCE_FILES, Refusal, bind_clay, digest, inputs, refusal, write

FFMPEG = '/usr/bin/ffmpeg'
FFPROBE = '/usr/bin/ffprobe'


def audio(edl, cues, directory):
    rate = cues['sample_rate']
    rng = np.random.default_rng(1127)
    t = np.arange(rate*30, dtype=np.float64)/rate
    room = .009*np.sin(2*np.pi*52*t) + .005*np.sin(2*np.pi*117*t+.3*np.sin(t)) + .0018*rng.normal(size=len(t))
    sound = {'room': room, **{name: np.zeros_like(t) for name in ('steps', 'play', 'crt')}}

    def impulse(stem, f, seconds, strength, tone, delay=0):
        offset = f*(rate//24)+delay
        x = np.arange(round(seconds*rate))/rate
        source = strength*(.35*rng.normal(size=len(x))+.65*np.sin(2*np.pi*tone*x))*np.exp(-x/(seconds/7))
        sound[stem][offset:offset+len(x)] += source

    marks = edl['marks']
    for i, frame in enumerate(marks['footfalls']):
        impulse('steps', frame, .19, .25 if frame == marks['loaded_stop'] else .16, 82+(i%2)*25)
        impulse('steps', frame, .10, .17, 192+(i%2)*27, delay=390)
    impulse('play', marks['cap_bottom'], .075, .40, 624)
    impulse('crt', marks['crt_on'], .37, .12, 389, delay=81)
    onset = marks['crt_on']/24
    envelope = np.clip((t-onset)*4, 0, 1)*np.clip((30-t)/(40/24), 0, 1)
    sound['crt'] += envelope*(.033*np.sin(2*np.pi*106*t) + .012*np.sin(2*np.pi*213*t) + .006*np.sin(2*np.pi*426*t))
    stems = directory / 'stems'
    stems.mkdir()

    def encode(path, stereo):
        with wave.open(str(path), 'wb') as out:
            out.setparams((2, 2, rate, len(t), 'NONE', 'not compressed'))
            out.writeframes(np.rint(np.clip(stereo, -1, 1)*32767).astype('<i2').tobytes())

    mix = np.zeros((len(t), 2))
    for stem, sample in sound.items():
        pan = {'room': (1,.93), 'steps': (.95,1), 'play': (.82,1), 'crt': (.73,1)}[stem]
        stereo = sample[:,None]*pan
        encode(stems / f'{stem}.wav', stereo)
        mix += stereo
    encode(directory / 'mix.wav', mix)

    def stamp(frame):
        ms = round(frame*1000/24)
        sec, ms = divmod(ms, 1000)
        mins, sec = divmod(sec, 60)
        return f'00:{mins:02}:{sec:02},{ms:03}'

    captions = [item for item in cues['cues'] if item['caption']]
    (directory / 'captions.en.srt').write_text('\n\n'.join(
        f"{i}\n{stamp(cue['start'])} --> {stamp(cue['end'])}\n{cue['caption']}"
        for i, cue in enumerate(captions, 1))+'\n', encoding='utf-8')


def encoder(directory, video_name, archive=None):
    common = [FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
              '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '640x360', '-framerate', '24', '-i', 'pipe:0',
              '-i', str(directory/'mix.wav')]
    cmd = common + ['-map', '0:v:0', '-map', '1:a:0', '-c:v', 'libx264', '-crf', '17',
                    '-pix_fmt', 'yuv420p', '-preset', 'fast', '-threads:v', '2', '-g', '24',
                    '-c:a', 'aac', '-b:a', '160k', '-video_track_timescale', '24000', '-movflags', '+faststart',
                    str(directory/video_name)]
    if archive:
        cmd += ['-map', '0:v:0', '-c:v', 'ffv1', '-level', '3', '-pix_fmt', 'bgr0', '-threads:v', '2',
                str(directory/archive)]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def build():
    edl, _, assets, cues = inputs()
    binding, clips = bind_clay(edl, assets, cues)
    contrast_binding, contrast_clips = bind_clay(edl, assets, cues, fork_clear=True)
    stage = Stage(assets)
    marks = edl['marks']
    onset = marks['crt_on']
    early = edl['controls']['early_activation']
    with tempfile.TemporaryDirectory(prefix='.build-', dir=ROOT) as scratch:
        target = Path(scratch)
        audio(edl, cues, target)
        (target/'controls').mkdir()
        processes, shots = [], []
        try:
            processes.append(encoder(target, 'animatic.mp4', 'picture-lossless.mkv'))
            processes.append(encoder(target, 'comparison.mp4'))
            processes.append(encoder(target, 'controls/fork-clear.mp4'))
            candidate, control, fork_clear = processes
            for shot, contrast in zip(binding['shots'], contrast_binding['shots'], strict=True):
                camera = shot['camera_definition']['id']
                clip, changed_clip = shot['clip'], contrast['clip']
                poses, changed_poses = clips[clip['name']], contrast_clips[changed_clip['name']]
                if (shot['source'], shot['camera_definition'], shot['prop_state']) != (
                        contrast['source'], contrast['camera_definition'], contrast['prop_state']):
                    raise Refusal('fork_control_changed_edit')
                native_rgb, fork_clear_rgb = hashlib.sha256(), hashlib.sha256()
                differences = 0
                for source in range(shot['source']['in'], shot['source']['out']+1):
                    frame = shot['edit_start'] + source - shot['source']['in']
                    pose, changed_pose = poses[source-1], changed_poses[source-1]
                    nominal = stage.frame(camera, frame, onset, pose).tobytes()
                    mutated = stage.frame(camera, frame, early, pose).tobytes() if early <= frame < onset else nominal
                    cleared = (stage.frame(camera, frame, onset, changed_pose).tobytes()
                               if pose != changed_pose else nominal)
                    candidate.stdin.write(nominal)
                    control.stdin.write(mutated)
                    fork_clear.stdin.write(cleared)
                    native_rgb.update(nominal)
                    fork_clear_rgb.update(cleared)
                    differences += cleared != nominal
                shots.append({'id': shot['id'], 'source': shot['source'], 'clip': clip,
                              'fork_clear_clip': changed_clip, 'raw_rgb_sha256': native_rgb.hexdigest(),
                              'fork_clear_raw_rgb_sha256': fork_clear_rgb.hexdigest(),
                              'fork_clear_changed_frames': differences})
                print(f"encoded {shot['id']} through edit frame {shot['edit_end']}", file=sys.stderr, flush=True)
        finally:
            statuses = []
            for process in processes:
                try:
                    process.stdin.close()
                except BrokenPipeError:
                    pass
                statuses.append(process.wait())
        if any(statuses):
            raise RuntimeError(f'ffmpeg failed: {statuses}')
        if [shot['id'] for shot in shots if shot['fork_clear_changed_frames']] != ['approach-press']:
            raise Refusal('fork_control_not_isolated_to_bound_clip')
        (target/'mix.wav').unlink()
        outputs = sorted(p for p in target.rglob('*') if p.is_file())
        if {str(path.relative_to(target)) for path in outputs} != OUTPUT_FILES:
            raise RuntimeError('cold render output roster mismatch')
        bound_path = target/'adapter-bind.json'
        contrast_path = target/'adapter-fork-clear-bind.json'
        write(bound_path, binding)
        write(contrast_path, contrast_binding)
        receipt = {
            'schema': 'rp4.story-render-receipt/v1', 'status': 'RENDERED_CLAY_FIXTURE', 'unit': edl['unit'],
            'frames_encoded': edl['shots'][-1]['edit'][1], 'fps': edl['fps'], 'resolution': edl['resolution'],
            'source_sha256': {name: digest(ROOT / name) for name in SOURCE_FILES},
            'adapter_bind_sha256': digest(bound_path),
            'adapter_fork_clear_bind_sha256': digest(contrast_path),
            'bound_clip_render': shots,
            'screen_probe_xy': {shot['camera']: stage.screen_probe(shot['camera']) for shot in edl['shots']},
            'outputs': {str(path.relative_to(target)): digest(path) for path in outputs},
            'ffmpeg_encoder_rcs': statuses,
        }
        for path in outputs:
            dest = ROOT / path.relative_to(target)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(path, dest)
        bound_path.replace(ROOT/'evidence'/'adapter-bind.json')
        contrast_path.replace(ROOT/'evidence'/'adapter-fork-clear-bind.json')
        write(ROOT/'evidence'/'render.json', receipt)


if __name__ == '__main__':
    try:
        build()
    except (OSError, ValueError, KeyError, RuntimeError, Refusal) as exc:
        refusal(str(exc), ['./build.sh'])
        sys.exit(2)
