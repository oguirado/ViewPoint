#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Bind the unchanged Reaction shot and qualify the external denoising path."""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

HERE = Path(__file__).resolve().parent
AB = HERE.parent
RUN = HERE / 'runs' / 'reaction'
REFERENCE = AB / 'runs' / 'reaction' / 'prod-gpu' / 'cold'
REFERENCE_SHA = 'bc5413028dd3ef212285bac45d4374e708635419b484b6d87331c25a025885d5'
SHOT_SHA = '653c08e8bf532d0b74fbedb9e59b7620133a1e5c9d72a176baf7b5227b5f937f'
PILOT = (Path.home() / 'Documentos/vp3d-pilot')
sys.path[:0] = [str(HERE), str(AB)]
import render as R
import measure as M


def binding():
    M.require(M.digest(R.SHOT) == SHOT_SHA, 'HOLD_PAIR', 'A2 shot digest')
    shot = M.read(R.SHOT)
    frames = list(range(shot['excerpt_frames'][0], shot['excerpt_frames'][1] + 1))
    M.require(M.digest(REFERENCE / 'receipt.json') == REFERENCE_SHA, 'HOLD_PAIR', 'A2 reference receipt')
    reference = M.read(REFERENCE / 'receipt.json')
    M.validate_arm(reference, shot, SHOT_SHA, 'prod-gpu', frames)
    M.require(M.digest(REFERENCE / 'take.mp4') == reference['files']['take.mp4'], 'HOLD_PAIR', 'A2 reference movie')
    return shot, frames, reference


def rerun():
    shot, frames, _ = binding()
    root = RUN / 'aa'
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    # Use the A2 cold cache policy and its original worker, including native PNG save.
    R.arm(shot, SHOT_SHA, frames, 'prod-gpu', root, PILOT, ('cold',))




def image_settings(render):
    render.image_settings.file_format = 'PNG'
    render.image_settings.color_mode = 'RGB'
    render.image_settings.color_depth = '8'
    render.image_settings.compression = 12


def blender_worker(job_file, mode):
    import bpy
    from viewpoint.episode_local import episode_shot as retained
    from denoise import PASSES, process_frames

    job = M.read(job_file)
    shot, frames = job['shot'], job['frames']
    start = time.monotonic()
    M.require(bpy.app.background and bpy.app.version == (4, 0, 2)
              and not (os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY')), 'HOLD_SCOPE', 'Blender headless')
    path = Path(job['scene'])
    M.require(M.digest(path) == shot['source']['scene_sha256'], 'HOLD_PAIR', 'scene digest')
    scene = retained.open_scene(path)
    render = scene.render
    load_s = time.monotonic() - start
    width, height = shot['resolution']
    M.require(scene.name == shot['scene_name'] and [render.resolution_x, render.resolution_y, render.resolution_percentage]
              == [width, height, 100] and [render.fps, render.fps_base] == [shot['fps'], 1]
              and [scene.frame_start, scene.frame_end] == shot['take_frames']
              and not (render.use_border or render.use_motion_blur or render.film_transparent)
              and all(name in bpy.data.actions for name in shot['actions']), 'HOLD_PAIR', 'shot readback')
    M.require(retained.display_settings(scene) == shot['display'], 'HOLD_COLOR', 'source display readback')
    image_settings(render)
    render.threads_mode, render.threads = 'FIXED', shot['threads']
    render.use_sequencer = False
    for name in retained.STAMPS:
        if hasattr(render, name):
            setattr(render, name, False)
    phase = job_file.parent
    rows = []
    if mode == 'post':
        result = process_frames(bpy, scene, phase, frames, shot, job['oidn'], M.require, M.digest,
                                retained.display_settings)
        M.write(phase / 'post.json', result)
        return

    M.require(render.engine == shot['reference']['engine'], 'HOLD_PAIR', 'source engine')
    device = retained.host.report_cuda(bpy, scene, denoise=False)
    scene.cycles.samples = job['samples']
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_animated_seed = False
    render.use_persistent_data = True
    layer, = [layer for layer in scene.view_layers if layer.use]
    layer.cycles.denoising_store_passes = True
    tree = scene.node_tree
    sources = [node for node in tree.nodes if node.type == 'R_LAYERS' and node.layer == layer.name]
    M.require(scene.use_nodes and render.use_compositing and len(sources) == 1,
              'HOLD_PAIR', 'retained render-layer binding')
    for node in tree.nodes:
        if node.type == 'OUTPUT_FILE':
            node.mute = True
    output = tree.nodes.new('CompositorNodeOutputFile')
    output.format.file_format = 'OPEN_EXR'
    output.format.color_depth = '32'
    output.format.color_mode = 'RGB'
    output.format.exr_codec = 'NONE'
    output.file_slots.remove(output.inputs[0])
    sockets = ('Image', 'Denoising Albedo', 'Denoising Normal')
    for name, socket in zip(PASSES, sockets, strict=True):
        target = output.file_slots.new(name)
        output.file_slots[-1].path = f'{name}_'
        source = sources[0].outputs.get(socket)
        M.require(source is not None and source.enabled, 'HOLD_COLOR', f'missing Cycles {socket} socket')
        tree.links.new(source, target)

    for frame in frames:
        scene.frame_set(frame)
        camera = next(name for first, name in reversed(shot['camera_cuts']) if first <= frame)
        M.require(scene.camera and scene.camera.name == camera, 'HOLD_PAIR', f'camera at {frame}')
        M.require(retained.display_settings(scene) == shot['display'], 'HOLD_COLOR', f'display at {frame}')
        folder = phase / 'frames' / f'{frame:04d}'
        folder.mkdir(parents=True)
        output.base_path = str(folder)
        render.filepath = str(folder / 'render')
        print(f'VP_FRAME_BEGIN passes {frame}', flush=True)
        start = time.monotonic()
        status = bpy.ops.render.render()
        rendered = time.monotonic()
        M.require(status == {'FINISHED'}, 'HOLD_DEVICE', f'render at {frame}')
        for name in PASSES:
            (folder / f'{name}_{frame:04d}.exr').rename(folder / f'{name}.exr')
        if not job['oidn']:
            bpy.data.images['Render Result'].save_render(str(folder / 'native.png'), scene=scene)
        nodes = retained.open_cuda_nodes()
        print('VP_CUDA_FRAME ' + json.dumps({'frame': frame, 'nodes': nodes}), flush=True)
        print(f'VP_FRAME_END passes {frame}', flush=True)
        rows.append({'frame': frame, 'camera': camera, 'cycles_and_pass_writes_s': rendered - start,
                     'exr_written_ns': time.time_ns()})
    M.write(phase / 'passes.json', {'engine': render.engine, 'device': device, 'load_s': load_s,
            'samples': scene.cycles.samples, 'persistent': render.use_persistent_data, 'passes': dict(zip(PASSES, sockets)),
            'exr': {'format': output.format.file_format, 'depth': output.format.color_depth,
                    'codec': output.format.exr_codec, 'space': 'scene_linear'}, 'frames': rows})


# Shared decoded SSIM, tile locations and statistics use the accepted A4 methods.
sys.path.insert(0, str(AB / 'a4'))
import run as metrics

from denoise import INSTALL, OIDN, PASSES, SOURCE_SHA, command, device_readback, is_allocation_failure, valid_device

PREREG = HERE / 'prereg.json'
FLOOR = RUN / 'aa-floor.json'
START = RUN / 'comparison-start.json'
CONTROL = RUN / 'control48-cold' / 'cold'
ARMS = (4, 8, 16)
PHASES = ('cold', 'warm')
LOWER = {'ssim_min', 'ssim_mean'}
MARGINS = {'ssim_min': 0.005, 'ssim_mean': 0.003,
           'rgb8_mae_max': 1.0, 'rgb8_mae_mean': 0.75,
           'temporal_rgb8_mae_max': 0.75, 'temporal_rgb8_mae_mean': 0.50,
           'tile_rgb8_mae_max': 2.0, 'tile_temporal_mae_max': 1.5}
CONTROL_LIMIT = 3


def atomic_once(path, record, mode=0o600):
    with TemporaryDirectory(prefix='.publish-', dir=path.parent) as temp:
        staging = Path(temp) / path.name
        M.write(staging, record)
        staging.chmod(mode)
        os.link(staging, path)


def trial(phase, frames, shot, samples, use_oidn):
    started_ns = time.time_ns()
    started = time.monotonic()
    load_start = list(os.getloadavg())
    phase.mkdir(parents=True, mode=0o700)
    (phase.parent / 'cuda-cache').mkdir(mode=0o700, exist_ok=True)
    scene, audio = R.source(shot, PILOT)
    job = phase / 'job.json'
    M.write(job, {'shot': shot, 'scene': str(scene), 'frames': frames, 'samples': samples, 'oidn': use_oidn})
    reads = [AB, R.STUDIO_RUNTIME, R.QA, scene.parent]
    argv = R.launch.studio_retained_shot_argv(Path(__file__), job, 'prod-gpu', shot['threads'])
    index = argv.index('--retained-shot')
    argv[index] = 'passes'
    post_argv = argv[:index] + ['post', str(job)]
    post_argv.remove('--debug-cycles')
    _, render_s, render_rss, render_scope = R.invoke(argv, phase, reads, 'prod-gpu', phase / 'blender.log')
    try:
        _, post_s, post_rss, post_scope = R.invoke(post_argv, phase, [*reads, INSTALL], 'prod-gpu', phase / 'post.log')
    except M.Hold as error:
        atomic_once(phase / 'hold.json', {'status': error.code, 'detail': str(error),
                    'render_wall_s': render_s, 'render_scope': render_scope, 'post_failure': error.observed})
        raise
    pngs = phase / 'frames'
    encode_argv = R.encode(shot, frames, pngs, audio)
    movie = phase / 'take.mp4'
    encode_argv[-1] = str(movie)
    _, encode_s, encode_rss, encode_scope = R.invoke(encode_argv, phase, [audio.parent], log=phase / 'encode.log')
    wall = time.monotonic() - started
    load_end = list(os.getloadavg())
    end_ns = time.time_ns()
    passes = M.read(phase / 'passes.json')
    post = M.read(phase / 'post.json')
    native = M.device_log(phase / 'blender.log', 'prod-gpu', passes['device'], frames, samples)
    decoded, hashes, _ = M.decode(movie, phase, shot, frames, R.capture)
    duration = decoded['count'] / shot['fps']
    timing = {'wall_s': wall, 'wall_s_per_decoded_s': wall / duration, 'decoded_seconds': duration,
              'render_load_s': passes['load_s'], 'render_wall_s': render_s, 'post_wall_s': post_s,
              'cycles_and_pass_writes_s': sum(row['cycles_and_pass_writes_s'] for row in passes['frames']),
              'encode_s': encode_s, 'peak_rss_kib': max(render_rss, post_rss, encode_rss),
              'load_average_start': load_start, 'load_average_end': load_end}
    for key in ('conversion_s', 'denoise_s', 'display_write_s'):
        timing[key] = sum(row[key] for row in post['frames'])
    receipt = {'schema': 'vp3d.a5-arm/v1', 'shot_sha256': SHOT_SHA, 'samples': samples, 'oidn': use_oidn,
               'prereg_sha256': M.digest(PREREG) if use_oidn else None,
               'started_ns': started_ns, 'end_ns': end_ns, 'passes': passes, 'post': post,
               'native_cuda': native['frame_device_handles'], 'argv': [argv, post_argv, encode_argv],
               'timing': timing, 'scopes': [render_scope, post_scope, encode_scope],
               'decoded': decoded, 'frame_digests': hashes,
               'oidn_provenance': {'source_sha256': SOURCE_SHA, 'binary_sha256': M.digest(OIDN)} if use_oidn else None,
               'files': {name: M.digest(phase / name) for name in ('take.mp4', 'blender.log', 'post.log', 'encode.log',
                                                                  'job.json', 'passes.json', 'post.json')}}
    verify_trial(phase, receipt, shot, frames, samples, use_oidn, files=False)
    atomic_once(phase / 'receipt.json', receipt)
    return receipt


def verify_pipeline(row, capture, use_oidn):
    expected = ['linear_exr', 'linear_pfm'] + (['cuda_oidn'] if use_oidn else []) + ['agx_srgb_png']
    stages = row['stages']
    times = [stage['ns'] for stage in stages]
    M.require([stage['stage'] for stage in stages] == expected
              and capture['exr_written_ns'] <= times[0]
              and all(left < right for left, right in zip(times, times[1:])),
              'HOLD_COLOR', 'scene-linear through OIDN, then AgX/sRGB')
    if use_oidn:
        M.require(valid_device(row['oidn_device']), 'HOLD_DEVICE', 'OIDN executed on NVIDIA GB10 / CUDA')


def verify_trial(phase, receipt, shot, frames, samples, use_oidn, *, files):
    passes, post = receipt['passes'], receipt['post']
    M.require(receipt['shot_sha256'] == SHOT_SHA and receipt['samples'] == passes['samples'] == samples
              and receipt['oidn'] is use_oidn and passes['persistent'] is True
              and passes['engine'] == 'CYCLES' and passes['passes'] == dict(zip(PASSES, ('Image', 'Denoising Albedo', 'Denoising Normal')))
              and [row['frame'] for row in passes['frames']] == frames == [row['frame'] for row in post['frames']]
              and all(row['camera'] == next(name for first, name in reversed(shot['camera_cuts']) if first <= row['frame'])
                      for row in passes['frames']), 'HOLD_PAIR', 'shot, samples, passes or frame roster')
    M.valid_device('prod-gpu', passes)
    M.require([row['name'] for row in passes['device']['devices'] if row['enabled']] == ['NVIDIA GB10'],
              'HOLD_DEVICE', 'Cycles NVIDIA GB10 readback')
    M.require(post['display'] == shot['display'] and passes['exr'] == {'format': 'OPEN_EXR', 'depth': '32',
              'codec': 'NONE', 'space': 'scene_linear'}, 'HOLD_COLOR', 'float EXR and display settings')
    M.require(all(scope['cpus'] == list(range(16))
                  and scope['limits_bytes'] == {'memory.high': 6 << 30, 'memory.max': 8 << 30, 'memory.swap.max': 0}
                  for scope in receipt['scopes']), 'HOLD_SCOPE', 'effective phase scope')
    if use_oidn:
        start = M.read(START)
        M.require(receipt['prereg_sha256'] == start['prereg_sha256'] == M.digest(PREREG)
                  and start['started_ns'] <= receipt['started_ns'] < receipt['end_ns'],
                  'HOLD_PREREG', 'trial follows sealed preregistration')
        M.require(receipt['oidn_provenance'] == {'source_sha256': SOURCE_SHA, 'binary_sha256': M.digest(OIDN)},
                  'HOLD_DEVICE', 'OIDN binary or source pin')
    if files:
        M.require(all(M.digest(phase / name) == digest for name, digest in receipt['files'].items()),
                  'HOLD_PAIR', 'trial file digest')
        native = M.device_log(phase / 'blender.log', 'prod-gpu', passes['device'], frames, samples)
        M.require(receipt['native_cuda'] == native['frame_device_handles'], 'HOLD_DEVICE', 'Cycles frame handles')
    for row, capture in zip(post['frames'], passes['frames'], strict=True):
        verify_pipeline(row, capture, use_oidn)
        folder = phase / 'frames' / f"{row['frame']:04d}"
        if use_oidn:
            M.require(row['oidn_argv'] == command(folder) and row['oidn_device'] ==
                      device_readback((folder / 'oidn.log').read_text(errors='replace')),
                      'HOLD_DEVICE', 'CUDA command and native OIDN log')
        if files:
            expected = {f'{name}.{ext}' for name in PASSES for ext in ('exr', 'pfm')}
            if use_oidn:
                expected.update(('oidn.log', 'filtered.pfm'))
                retries = row.get('oidn_retries', 0)
                M.require(retries in (0, 1), 'HOLD_DEVICE', 'OIDN retry count')
                if retries:
                    failed = 'oidn-attempt-1.log'
                    expected.add(failed)
                    M.require(is_allocation_failure((folder / failed).read_text(errors='replace')),
                              'HOLD_DEVICE', 'OIDN retry witness')
            M.require(set(row['files']) == expected and all(M.digest(folder / name) == digest
                      for name, digest in row['files'].items()) and M.digest(folder.with_suffix('.png')) == row['png_sha256'],
                      'HOLD_PAIR', f"pass, PFM or PNG digest at {row['frame']}")


def compare(phase, receipt, shot, frames, reference, reference_dir=REFERENCE):
    import numpy as np

    with TemporaryDirectory(prefix='.metrics-', dir=RUN) as temp:
        scratch = Path(temp)
        clips = [reference_dir / 'take.mp4', phase / 'take.mp4']
        scores = metrics.ssim_rows(*clips, scratch)
        M.require(len(scores) == len(frames), 'HOLD_COVERAGE', 'SSIM frame roster')
        pixels = []
        for clip, record in zip(clips, (reference, receipt), strict=True):
            decode, hashes, raw = M.decode(clip, scratch, shot, frames, R.capture, keep_pixels=True)
            M.require(decode == record['decoded'] == reference['decoded'] and hashes == record['frame_digests'],
                      'HOLD_PAIR', 'reopened audio, cadence and decoded RGB pins')
            pixels.append(raw)
        width, height = shot['resolution']
        size = width * height * 3
        previous = None
        rows = []
        with pixels[0].open('rb') as left, pixels[1].open('rb') as right:
            for index, (frame, score) in enumerate(zip(frames, scores, strict=True)):
                delta = np.frombuffer(right.read(size), dtype=np.uint8).astype(np.int16)
                delta -= np.frombuffer(left.read(size), dtype=np.uint8)
                spatial = np.abs(delta).reshape(height, width, 3)
                temporal = None if previous is None else np.abs(delta - previous).reshape(height, width, 3)
                rows.append({'frame': frame, 'clip_timecode': M.timecode(index, shot['fps']),
                             'source_timecode': M.timecode(frame - 1, shot['fps']), 'ssim': score,
                             'rgb8_mae': float(spatial.mean()), 'regions_rgb8': metrics.hot_regions(spatial),
                             'temporal_rgb8_mae': None if temporal is None else float(temporal.mean()),
                             'regions_temporal': [] if temporal is None else metrics.hot_regions(temporal)})
                previous = delta
    summary = metrics.metric_summary(rows)
    for key, name in (('tile_rgb8_mae_max', 'regions_rgb8'), ('tile_temporal_mae_max', 'regions_temporal')):
        summary[key] = max((tile['mae'] for row in rows for tile in row[name]), default=0.0)
    return {'receipt_sha256': [M.digest(folder / 'receipt.json') for folder in (reference_dir, phase)],
            'movie_sha256': [reference['files']['take.mp4'], receipt['files']['take.mp4']],
            'frames': rows, 'summary': summary}


def aa_floor(shot, frames, reference):
    phase = RUN / 'aa' / 'prod-gpu' / 'cold'
    receipt = M.read(phase / 'receipt.json')
    M.validate_arm(receipt, shot, SHOT_SHA, 'prod-gpu', frames)
    M.require(M.digest(phase / 'take.mp4') == receipt['files']['take.mp4'], 'HOLD_PAIR', 'A/A rerun movie')
    native = M.device_log(phase / 'blender.log', 'prod-gpu', receipt['device'], frames, shot['candidate']['samples'])
    M.require(native == receipt['native_cuda_log'], 'HOLD_DEVICE', 'A/A CUDA readback')
    record = compare(phase, receipt, shot, frames, reference)
    return record | {'schema': 'vp3d.a5-aa-floor/v1', 'shot_sha256': SHOT_SHA}


def prereg_document(floor):
    return {'schema': 'vp3d.a5-prereg/v1', 'shot_sha256': SHOT_SHA,
            'reference_receipt_sha256': REFERENCE_SHA, 'floor_sha256': M.digest(FLOOR),
            'floor': floor['summary'], 'margin': MARGINS,
            'candidate_thresholds': {key: value - MARGINS[key] if key in LOWER else value + MARGINS[key]
                                     for key, value in floor['summary'].items()},
            'control_thresholds': floor['summary'], 'classification': '[TARGET]',
            'arms_samples': list(ARMS), 'phases': list(PHASES),
            'derivation': ('Use the observed 38-frame A2 cold versus fresh cold A/A. Subtract the listed '
                           'SSIM margin from the minimum and mean floors and add the listed absolute RGB8 '
                           'code-value margins to the corresponding MAE ceilings. The margins allow small '
                           'full-frame differences and bound localized and interframe differences separately. '
                           'These are prospective engineering proxies for no visible loss. The 48-sample '
                           'bypass control receives no margin.'),
            'method': ('Native decoded YUV SSIM All, RGB8 absolute differences, and absolute differences '
                       'between adjacent-frame RGB8 changes. Tile peaks cover the full 8-by-6 grid. Require '
                       'every threshold on both phases. Each cold arm starts with an empty application kernel '
                       'cache. Warm is a fresh process reusing that cache. Persistent scene data is enabled '
                       'within each run. Fixed samples, unanimated seed.'),
            'selection': 'Lowest warm wall seconds per decoded second among both-phase quality passes. '
                         'Break ties by cold cost then sample count. Otherwise HOLD_QUALITY.'}


def verify_prereg(floor, start):
    M.require(PREREG.is_file() and not PREREG.is_symlink() and PREREG.stat().st_mode & 0o222 == 0
              and floor['measured_ns'] <= FLOOR.stat().st_mtime_ns <= PREREG.stat().st_mtime_ns
              <= start['started_ns'] <= START.stat().st_mtime_ns
              and start['prereg_mtime_ns'] == PREREG.stat().st_mtime_ns
              and start['prereg_sha256'] == M.digest(PREREG)
              and start['floor_sha256'] == M.digest(FLOOR)
              and M.read(PREREG) == prereg_document(floor), 'HOLD_PREREG', 'floor, time order and sealed bytes')


def freeze(shot, frames, reference):
    floor = aa_floor(shot, frames, reference)
    atomic_once(FLOOR, floor | {'measured_ns': time.time_ns()})
    atomic_once(PREREG, prereg_document(floor), mode=0o444)
    start = {'started_ns': time.time_ns(), 'prereg_mtime_ns': PREREG.stat().st_mtime_ns,
             'prereg_sha256': M.digest(PREREG), 'floor_sha256': M.digest(FLOOR)}
    atomic_once(START, start)
    verify_prereg(M.read(FLOOR), start)


def meets(observed, target):
    return all(observed[key] >= value if key in LOWER else observed[key] <= value
               for key, value in target.items())


def arm_path(samples, iteration):
    return RUN / f'cuda-{samples}' / iteration


def run_arm(phase, shot, frames, reference, samples, use_oidn):
    if (phase / 'receipt.json').is_file():
        receipt = M.read(phase / 'receipt.json')
        verify_trial(phase, receipt, shot, frames, samples, use_oidn, files=False)
    else:
        receipt = trial(phase, frames, shot, samples, use_oidn)
    measured = compare(phase, receipt, shot, frames, reference)
    if (phase / 'metrics.json').exists():
        M.require((phase / 'receipt.json').stat().st_mtime_ns <= (phase / 'metrics.json').stat().st_mtime_ns
                  and measured == M.read(phase / 'metrics.json'), 'HOLD_COVERAGE', 'frozen metric rows and time order')
    else:
        atomic_once(phase / 'metrics.json', measured)
    return receipt, measured


def audit_publishable(extra=()):
    listed = subprocess.check_output(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard',
                                      '--', 'ab/a5'], cwd=R.REPO)
    files = set(filter(None, os.fsdecode(listed).split('\0'))) | set(extra)
    allowed = {f'ab/a5/{name}' for name in ('.gitignore', 'render_passes.py', 'denoise.py',
                                           'check.sh', 'prereg.json', 'RESULT.md')}
    ignored = subprocess.run(['git', 'check-ignore', '-q', '--', 'ab/a5/runs/reaction/blind/key.json'], cwd=R.REPO)
    M.require(files <= allowed and ignored.returncode == 0, 'HOLD_LABEL_EXPOSED', 'private material is Git-eligible')
    for path in (PREREG, HERE / 'RESULT.md'):
        if path.is_file():
            M.require(not re.search(r'\bclip[-_][ab](?:\.mp4)?\b|\bkey\.json\b', path.read_text(), re.I),
                      'HOLD_LABEL_EXPOSED', 'blind label or key in publishable report')


def seal_pair(winner):
    audit_publishable()
    operands = [REFERENCE / 'take.mp4', arm_path(winner, 'warm') / 'take.mp4']
    if secrets.randbits(1):
        operands.reverse()
    with TemporaryDirectory(prefix='.blind-', dir=RUN) as temp:
        staged = Path(temp) / 'blind'
        staged.mkdir(mode=0o700)
        mapping = {}
        for name, source in zip(('clip-a.mp4', 'clip-b.mp4'), operands, strict=True):
            target = staged / name
            shutil.copyfile(source, target)
            target.chmod(0o600)
            mapping[name] = {'source': str(source.relative_to(AB)), 'sha256': M.digest(target)}
        atomic_once(staged / 'key.json', {'prereg_sha256': M.digest(PREREG), 'pair': mapping})
        staged.rename(RUN / 'blind')


def verify_pair(winner):
    audit_publishable()
    blind = RUN / 'blind'
    key = blind / 'key.json'
    M.require(not blind.is_symlink() and not key.is_symlink() and stat.S_IMODE(key.stat().st_mode) == 0o600,
              'HOLD_LABEL_EXPOSED', 'private key custody')
    sealed = M.read(key)
    mapping = sealed['pair']
    M.require(sealed['prereg_sha256'] == M.digest(PREREG) and set(mapping) == {'clip-a.mp4', 'clip-b.mp4'},
              'HOLD_PAIR', 'sealed blind roster')
    expected = {str(path.relative_to(AB)): M.digest(path) for path in
                (REFERENCE / 'take.mp4', arm_path(winner, 'warm') / 'take.mp4')}
    for label, record in mapping.items():
        target = blind / label
        M.require(not target.is_symlink() and M.digest(target) == record['sha256'] == expected.pop(record['source']),
                  'HOLD_PAIR', 'neutral blind clip digest')
    M.require(not expected, 'HOLD_PAIR', 'both blind operands')


def cached_trial(root, frames, shot, samples, use_oidn, seed):
    root.mkdir(parents=True, mode=0o700)
    cache = seed / 'cuda-cache' / 'cycles' / 'kernels'
    kernels = sorted(cache.glob('*.cubin'))
    M.require(bool(kernels), 'HOLD_DEVICE', 'kernel cache for verification replay')
    destination = root / 'cuda-cache' / 'cycles' / 'kernels'
    destination.mkdir(parents=True)
    for kernel in kernels:
        shutil.copyfile(kernel, destination / kernel.name)
    return trial(root / 'warm', frames, shot, samples, use_oidn)


def benchmark(shot, frames):
    """Measure execution cost under a colour hold, without evaluating candidate quality."""
    verify_prereg(M.read(FLOOR), M.read(START))
    control = M.read(CONTROL / 'metrics.json')
    M.require(not meets(control['summary'], M.read(PREREG)['control_thresholds']),
              'HOLD_EVIDENCE', 'diagnostic benchmark requires the measured colour hold')
    results = {}
    for samples in ARMS:
        results[str(samples)] = {}
        for iteration in PHASES:
            phase = arm_path(samples, iteration)
            print(f'A5 timing diagnostic · {samples} samples {iteration}', flush=True)
            path = phase / 'receipt.json'
            if path.is_file():
                receipt = M.read(path)
                verify_trial(phase, receipt, shot, frames, samples, True, files=True)
            else:
                receipt = trial(phase, frames, shot, samples, True)
            results[str(samples)][iteration] = {'timing': receipt['timing'], 'receipt_sha256': M.digest(path)}
    atomic_once(RUN / 'timing-diagnostic.json', {'status': 'HOLD_COLOR', 'candidate_quality': 'AUSENTE',
                'control_sha256': M.digest(CONTROL / 'metrics.json'), 'arms': results})


def qualify(shot, frames, reference, *, recheck):
    floor, start = M.read(FLOOR), M.read(START)
    verify_prereg(floor, start)
    prereg = M.read(PREREG)
    if recheck:
        record = aa_floor(shot, frames, reference)
        M.require(record == {key: value for key, value in floor.items() if key != 'measured_ns'},
                  'HOLD_PREREG', 'reopened A/A floor')
    phase = CONTROL
    M.require(not recheck or (phase / 'receipt.json').is_file(), 'HOLD_COLOR', 'no cold 48-sample bypass receipt')
    control, observed = run_arm(phase, shot, frames, reference, 48, False)
    if recheck:
        verify_trial(phase, control, shot, frames, 48, False, files=True)
    M.require(meets(observed['summary'], prereg['control_thresholds']), 'HOLD_COLOR',
              'undenoised 48-sample pass round trip exceeds A/A floor')
    results = {}
    for samples in ARMS:
        results[samples] = {}
        for iteration in PHASES:
            phase = arm_path(samples, iteration)
            print(f'A5 {samples} samples {iteration}', flush=True)
            if recheck:
                verify_trial(phase, M.read(phase / 'receipt.json'), shot, frames, samples, True, files=True)
            receipt, observed = run_arm(phase, shot, frames, reference, samples, True)
            M.require(receipt['started_ns'] >= control['end_ns'], 'HOLD_PREREG', 'control precedes candidate launch')
            results[samples][iteration] = {'quality_pass': meets(observed['summary'], prereg['candidate_thresholds']),
                                           'quality': observed['summary'], 'cost': receipt['timing'],
                                           'receipt_sha256': M.digest(phase / 'receipt.json'),
                                           'metrics_sha256': M.digest(phase / 'metrics.json')}
    ordered = sorted(ARMS, key=lambda count: tuple(results[count][phase]['cost']['wall_s_per_decoded_s']
                                                 for phase in ('warm', 'cold')) + (count,))
    winner = next((count for count in ordered if all(results[count][phase]['quality_pass'] for phase in PHASES)), None)
    outcome = 'BLIND_STAGED_PENDING_REA' if winner is not None else 'HOLD_QUALITY'
    selection = {'status': outcome, 'winner_samples': winner, 'prereg_sha256': M.digest(PREREG),
                 'control_sha256': M.digest(CONTROL / 'metrics.json'),
                 'results': {str(key): value for key, value in results.items()},
                 'rea_visibility': 'AUSENTE', 'operator_preference': 'AUSENTE'}
    selection_path = RUN / 'selection.json'
    if recheck:
        M.require(selection == M.read(selection_path), 'HOLD_QUALITY', 'selection differs from observed evidence')
    else:
        atomic_once(selection_path, selection)
    if winner is not None:
        if not recheck:
            seal_pair(winner)
        verify_pair(winner)
    else:
        M.require(not (RUN / 'blind').exists(), 'HOLD_LABEL_EXPOSED', 'blind exists on quality hold')
    if recheck:
        # A held run has no selected arm. Smoke its cheapest measured arm as a diagnostic.
        smoke_samples = winner if winner is not None else ordered[0]
        with TemporaryDirectory(prefix='.smoke-', dir=RUN) as temp:
            smoke = cached_trial(Path(temp) / 'arm', frames[:CONTROL_LIMIT], shot, smoke_samples, True,
                                 arm_path(smoke_samples, 'warm').parent)
            M.require(smoke['decoded']['count'] == CONTROL_LIMIT, 'HOLD_COVERAGE', 'smoke frame roster')
    print(('PASS_A5_EVIDENCE ' if recheck else '') + outcome, flush=True)


def negative(case):
    try:
        if case == 'prereg-after':
            floor, start = M.read(FLOOR), M.read(START)
            verify_prereg(floor, start)
        elif case == 'label-leak':
            audit_publishable()
        else:
            path = arm_path(ARMS[0], 'warm') / 'receipt.json'
            if path.is_file():
                receipt = M.read(path)
                row, capture = receipt['post']['frames'][0], receipt['passes']['frames'][0]
            else:
                # This contrast can exercise the gate before a live arm is available.
                stages = ('linear_exr', 'linear_pfm', 'cuda_oidn', 'agx_srgb_png')
                row = {'stages': [{'stage': stage, 'ns': index} for index, stage in enumerate(stages, start=1)],
                       'oidn_device': device_readback('  Device    : NVIDIA GB10\n    Type    : CUDA\n'
                                                     '  device=CUDA, version=2.5.1, msec=1\n')}
                capture = {'exr_written_ns': 1}
            verify_pipeline(row, capture, True)
    except M.Hold as error:
        raise M.Hold('HOLD_CONTROL', f'baseline failed: {error.code}') from error

    if case == 'prereg-after':
        verify_prereg(floor, start | {'started_ns': PREREG.stat().st_mtime_ns - 1})
    elif case == 'cpu-denoise':
        control = device_readback('  Device    : CPU\n    Type    : CPU\n  device=CPU, version=2.5.1, msec=1\n')
        verify_pipeline(row | {'oidn_device': control}, capture, True)
    elif case == 'transform-before-denoise':
        stages = row['stages'].copy()
        stages[2], stages[3] = stages[3], stages[2]
        verify_pipeline(row | {'stages': stages}, capture, True)
    elif case == 'label-leak':
        audit_publishable(('ab/a5/blind/key.json',))
    raise M.Hold('HOLD_CONTROL', f'negative did not reject {case}')

def main(args):
    R.launch.studio_media_scope()
    shot, frames, reference = binding()
    if args == ['rerun']:
        rerun()
    elif args == ['freeze']:
        freeze(shot, frames, reference)
    elif args == ['benchmark']:
        benchmark(shot, frames)
    elif args == ['timing-smoke']:
        evidence = M.read(RUN / 'timing-diagnostic.json')
        M.require(evidence['status'] == 'HOLD_COLOR', 'HOLD_EVIDENCE', 'timing-only smoke receipt')
        samples = min(ARMS, key=lambda count: evidence['arms'][str(count)]['warm']['timing']['wall_s_per_decoded_s'])
        side = cached_trial(RUN / 'timing-smoke', frames[:CONTROL_LIMIT], shot, samples, True,
                            arm_path(samples, 'warm').parent)
        M.require(side['decoded']['count'] == CONTROL_LIMIT, 'HOLD_COVERAGE', 'timing smoke frame roster')
        print('PASS_A5_TIMING_SMOKE', flush=True)
    elif args == ['control-smoke']:
        cached_trial(RUN / 'control-smoke', frames[:CONTROL_LIMIT], shot, 48, False, RUN / 'aa' / 'prod-gpu')
    elif args in (['qualify'], ['positive']):
        qualify(shot, frames, reference, recheck=args == ['positive'])
    elif len(args) == 2 and args[0] == 'negative':
        negative(args[1])
    else:
        return 2
    return 0


if __name__ == '__main__':
    if '--' in sys.argv:
        mode, job_path, *_ = sys.argv[sys.argv.index('--') + 1:]
        blender_worker(Path(job_path), mode)
    else:
        try:
            sys.exit(main(sys.argv[1:]))
        except M.Hold as error:
            print(error.code if sys.argv[1:2] == ['negative'] else f'{error.code} {error}', file=sys.stderr)
            sys.exit(1)
        except (OSError, KeyError, ValueError, R.launch.DriveError, R.Refusal) as error:
            print(f'HOLD_EVIDENCE {error}', file=sys.stderr)
            sys.exit(3)
