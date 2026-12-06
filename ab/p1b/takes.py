# SPDX-License-Identifier: AGPL-3.0-only
"""Run and verify the normal Studio CLI for P1B's retained production takes."""
import argparse
import json
import math
from pathlib import Path
import re
import subprocess
import time

from common import BINDINGS, GIB, HERE, ROOT, RUNS, SOURCE, STUDIO
from common import digest, frames_for, pinned, read, require, scope_args, write

TEMPORAL_ENTRY = ROOT / 'components/studio/production/adapter/episode_shot.py'
LIMITS = {'ssim_min': 0.865249, 'rgb8_mae_max': 3.3667250192901235}
MODES = {'final': 'CYCLES', 'preview': 'BLENDER_EEVEE', 'matched': 'CYCLES'}
FORMAT = re.compile(r'[a-f0-9]{64}')


def witnesses(frames):
    return [frames[0], frames[len(frames) // 2], frames[-1]]


def scope_ok(scope, cache):
    env = scope['environment']
    require(scope['profile'] == 'prod-gpu' and scope['cpu_affinity'] == list(range(16))
            and scope['limits_bytes'] == {'memory.high': 14 * GIB, 'memory.max': 16 * GIB, 'memory.swap.max': 0}
            and scope['cgroup'].endswith('.scope') and scope['launcher_rc'] == 0
            and scope['admission']['available_bytes'] >= 20 * GIB
            and scope['checkpoints_bytes'] and all(value >= 20 * GIB for value in scope['checkpoints_bytes'])
            and set(env).isdisjoint({'DISPLAY', 'WAYLAND_DISPLAY'}) and env.get('OMP_NUM_THREADS') != '1'
            and all('llvmpipe' not in value.lower() for value in env.values())
            and env['VP_RENDER_PROFILE'] == 'prod-gpu' and env['EGL_PLATFORM'] == 'surfaceless'
            and env['CUDA_CACHE_PATH'] == env['__GL_SHADER_DISK_CACHE_PATH'] == str(cache)
            and env['__EGL_VENDOR_LIBRARY_FILENAMES'].endswith('/10_nvidia.json'),
            'HOLD_DEVICE', 'production scope or child environment')


def device_ok(row, engine):
    device = row['device']
    require('/dev/nvidiactl' in device['nodes'] and '/dev/nvidia0' in device['nodes']
            and 'GB10' in device['name'].upper() and 'llvmpipe' not in device['name'].lower(),
            'HOLD_DEVICE', 'missing per-frame NVIDIA GB10 readback')
    if engine == 'CYCLES':
        oidn = row['oidn']
        require(device['backend'] == 'CUDA' and oidn['backend'] == 'CUDA' and oidn['version'] > 0
                and 'GB10' in oidn['name'].upper() and 'libOpenImageDenoise.so' in oidn['library'],
                'HOLD_DEVICE', 'Cycles CUDA and in-process OIDN CUDA required')
    else:
        require(device['backend'] == 'EGL' and 'NVIDIA' in device['vendor'].upper() and not row.get('oidn'),
                'HOLD_DEVICE', 'preview requires NVIDIA EGL with denoise off')


def reopen_ok(row, source_sha):
    comparison = row['comparison']
    require(comparison['method'] == 'decoded-pixel-ssim-mae' and comparison['limits'] == LIMITS
            and comparison['reference_sha256'] == source_sha and comparison['reopen_sha256'] == row['sha256']
            and LIMITS['ssim_min'] <= comparison['ssim'] <= 1
            and 0 <= comparison['rgb8_mae'] <= LIMITS['rgb8_mae_max'], 'HOLD_PAIR', 'reopen outside S1 tolerance')


def color_ok(observed, expected):
    require(observed == expected, 'HOLD_COLOR', 'reopened or rendered display transform changed')


def native_rows(path):
    marker = 'VP_FRAME_DEVICE '
    with path.open(errors='replace') as stream:
        return [json.loads(line[len(marker):]) for line in stream if line.startswith(marker)]


def product(path, shot_name, mode, phase):
    audit = read(path / 'dispatch.json')
    require(audit['rc'] == 0, 'HOLD_PRODUCT_DISPATCH', str(audit.get('response')))
    response = audit['response']
    receipt_path = path / 'receipt.json'
    require(response['status'] == 'PASS' and Path(response['receipt']) == receipt_path
            and digest(receipt_path) == response['receipt_sha256'], 'HOLD_PAIR', 'public receipt binding')
    record = read(receipt_path)
    shot = read(BINDINGS[shot_name])
    engine = MODES[mode]
    frames = frames_for(shot_name)
    cache = Path(audit['cache'])
    require(record['status'] == 'PASS' and record['profile'] == 'prod-gpu'
            and record['schema'] == 'viewpoint.retained-shot/v1'
            and audit['argv'] == studio_argv(shot_name, mode, path, cache)
            and record['gpu_cache']['path'] == str(cache), 'HOLD_PAIR', 'public command, profile or cache')
    initial = audit['initial_cache']
    require((phase == 'cold' and not initial)
            or (phase == 'warm' and initial), 'HOLD_PAIR', 'cold/warm cache witness')
    if phase == 'warm':
        parent = path.parent if mode != 'matched' else path.parent.parent / 'final'
        preceding = read(parent / ('warm' if mode == 'matched' else 'cold') / 'dispatch.json')
        require(initial == preceding['final_cache'] and preceding['cache'] == str(cache)
                and preceding['finished_ns'] < audit['started_ns'], 'HOLD_PAIR', 'warm cache lineage')
        if engine == 'CYCLES':
            require(record['gpu_cache']['initial_kernels']
                    and all(initial[name] == sha for name, sha in record['gpu_cache']['initial_kernels'].items()),
                    'HOLD_DEVICE', 'warm Cycles kernel readback')
    live, reopened = record['render'], read(path / 'reopen/blender.json')
    for observed in (live, reopened):
        require(observed['shot_sha256'] == digest(BINDINGS[shot_name])
                and observed['scene_sha256'] == shot['source']['scene_sha256'] and observed['engine'] == engine
                and observed['resolution'] == shot['resolution'] and observed['fps'] == shot['fps'],
                'HOLD_PAIR', 'retained scene/shot/media binding')
        if engine == 'CYCLES':
            require(observed['samples'] == (4 if mode == 'matched' else 8), 'HOLD_DEVICE', 'Cycles sample readback')
        denoiser = 'OIDN_CUDA_GUIDED' if engine == 'CYCLES' else 'OFF'
        require(observed['device']['denoiser'] == denoiser, 'HOLD_DEVICE', 'denoise policy readback')
        color_ok(observed['display'], shot['display'])
    rows = live['iterations'][0]['frames']
    rerendered = record['reopen']['frames']
    require([row['frame'] for row in rows] == frames and [row['frame'] for row in rerendered] == witnesses(frames)
            and reopened['iterations'][0]['frames'] == rerendered
            and record['reopen']['method'] == 'decoded-pixel-ssim-mae', 'HOLD_PAIR', 'frame or reopen roster')
    by_frame = {row['frame']: row for row in rows}
    for output, entries, log in ((path, rows, 'blender-render.log'),
                                 (path / 'reopen', rerendered, 'blender-reopen.log')):
        def backend(row):
            return row['frame'], row['device'], row.get('oidn')

        require([backend(row) for row in native_rows(output / log)] == [backend(row) for row in entries],
                'HOLD_DEVICE', 'native per-frame log and render receipt disagree')
        for row in entries:
            camera = next(name for first, name in reversed(shot['camera_cuts']) if first <= row['frame'])
            require(row['camera'] == camera and digest(output / 'frames' / f"{row['frame']:04d}.png") == row['sha256'],
                    'HOLD_PAIR', 'pinned camera or output PNG')
            device_ok(row, engine)
            if output != path:
                reopen_ok(row, by_frame[row['frame']]['sha256'])
    costs = {}
    groups = ((record['scope'], ('blender-render', 'encode')),
              (record['reopen_scope'], ('blender-reopen', 'decode')))
    for scope, names in groups:
        scope_ok(scope, cache)
        require([entry['name'] for entry in scope['commands']] == list(names), 'HOLD_PAIR', 'stage roster')
        for entry in scope['commands']:
            require(entry['rc'] == 0 and entry['elapsed_s'] > 0
                    and (not entry['name'].startswith('blender') or '-b' in entry['argv']),
                    'HOLD_PAIR', 'stage command, cost or exit')
            costs[entry['name']] = entry['elapsed_s']
    encoder = record['encode']
    require((encoder['encoder'] == 'h264_nvenc' and encoder.get('probe_rc') == 0)
            or (encoder['encoder'] == 'libx264' and encoder.get('fallback_reason')),
            'HOLD_PAIR', 'encoder selection or fallback evidence')
    require(digest(path / 'take.mp4') == record['encode']['movie_sha256'], 'HOLD_PAIR', 'movie bytes')
    decode = record['decoded']
    num, den = decode['time_base']
    require(len(decode['frame_digests']) == len(decode['pts']) == len(frames)
            and all(FORMAT.fullmatch(value) for value in [*decode['frame_digests'], decode['audio_sha256']])
            and all(pts * num * shot['fps'] == index * den for index, pts in enumerate(decode['pts'])),
            'HOLD_PAIR', 'decoded cadence, frame or audio evidence')
    footage = len(frames) / shot['fps']
    timing = record['timing']
    dispatch_seconds = (audit['finished_ns'] - audit['started_ns']) / 1e9
    require(math.isclose(timing['footage_s'], footage)
            and math.isclose(timing['wall_s_per_footage_s'], timing['wall_s'] / footage)
            and math.isclose(timing['render_encode_wall_s_per_footage_s'], timing['render_encode_wall_s'] / footage)
            and sum(costs[name] for name in ('blender-render', 'encode')) - 0.002
            <= timing['render_encode_wall_s'] <= timing['wall_s']
            and dispatch_seconds >= timing['wall_s'] >= sum(costs.values()) - 0.002, 'HOLD_PAIR', 'timing arithmetic')
    return record, {
        'render_s': sum(row['render_s'] for row in rows),
        'denoise_s': sum(row.get('denoise_s', 0) for row in rows),
        'render_worker_s': costs['blender-render'], 'encode_s': costs['encode'],
        'reopen_s': costs['blender-reopen'], 'decode_s': costs['decode'],
        'render_encode_wall_s_per_footage_s': timing['render_encode_wall_s_per_footage_s'],
        'wall_s_per_footage_s': timing['wall_s_per_footage_s'], 'wall_s': timing['wall_s'],
        'dispatch_wall_s_per_footage_s': dispatch_seconds / footage,
        'reopen_ssim_min': min(row['comparison']['ssim'] for row in rerendered),
        'reopen_rgb8_mae_max': max(row['comparison']['rgb8_mae'] for row in rerendered),
    }


def studio_argv(shot, mode, target, cache):
    frames = frames_for(shot)
    argv = [str(STUDIO), '--episode', '--shot', str(BINDINGS[shot]), '--binding-root', str(ROOT),
            '--source-root', str(SOURCE), '--profile', 'prod-gpu', '--frames', str(frames[0]), str(frames[-1]),
            '--cache', str(cache), '--out', str(target)]
    for frame in witnesses(frames):
        argv.extend(('--witness-frame', str(frame)))
    if mode == 'preview':
        argv.extend(('--engine', 'eevee-egl'))
    elif mode == 'matched':
        argv.extend(('--samples', '4'))
    return argv


def cache_state(path):
    return {str(file.relative_to(path)): digest(file) for file in sorted(path.rglob('*')) if file.is_file()}


def launch(name, mode, phase):
    parent = RUNS / 'candidates' / name / mode
    cache = (parent if mode != 'matched' else parent.parent / 'final') / 'cache'
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / phase
    if (target / 'dispatch.json').exists():
        return product(target, name, mode, phase)
    initial = cache_state(cache)
    require((phase == 'cold' and not initial) or (phase == 'warm' and initial),
            'HOLD_PAIR', 'missing cache history at dispatch')
    argv = studio_argv(name, mode, target, cache)
    started = time.time_ns()
    run = subprocess.run([*scope_args(production=True), *argv], cwd=ROOT, capture_output=True, check=False)
    if not target.exists():
        target.mkdir()
    (target / 'stderr.log').write_bytes(run.stderr)
    (target / 'stdout.json').write_bytes(run.stdout)
    try:
        response = json.loads(run.stdout)
    except ValueError:
        response = {'reason': 'HOLD_PRODUCT_DISPATCH', 'detail': 'public command produced no JSON receipt'}
    write(target / 'dispatch.json', {'rc': run.returncode, 'response': response, 'argv': argv, 'cache': str(cache),
                                     'initial_cache': initial, 'final_cache': cache_state(cache),
                                     'started_ns': started, 'finished_ns': time.time_ns()})
    return product(target, name, mode, phase)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('shot', choices=BINDINGS)
    parser.add_argument('mode', choices=MODES)
    parser.add_argument('phase', choices=('cold', 'warm'))
    args = parser.parse_args()
    document = read(HERE / 'prereg.json')
    require(document['status'] == 'FROZEN', 'HOLD_FLOOR', 'candidate launch before preregistration')
    pinned(document['shots'][args.shot]['shot'])
    record, costs = launch(args.shot, args.mode, args.phase)
    print(record['status'], costs, flush=True)


if __name__ == '__main__':
    main()
