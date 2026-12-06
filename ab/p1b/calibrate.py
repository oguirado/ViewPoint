# SPDX-License-Identifier: AGPL-3.0-only
"""Freeze reference operands and derive the preregistered gross-defect thresholds."""
import argparse
from itertools import combinations
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time

from common import BINDINGS, GIB, HERE, P1, PILOT_HEAD, ROOT, ROSTERS, RUNS
from common import digest, frames_for, pin, read, require, verify_checkout, write

sys.path[:0] = [str(ROOT / 'temporal'), str(HERE.parent / 'a5d')]
import adapter as temporal
import screen as a5d

REACTION_PINS = (
    '24902f301bce7ea34f3c5a02dbacfd3d3532909863bb8a3d2e4e0f71a4289236',
    'd6ef0f5b691e083972e793317c3b330ec8234f9d2bee66ec002febaf5111f02d',
    '669c43e94259051c43a6cda78eb5624eab3f921334b1eddd993083c0d4136595',
)
RULES = read(P1 / 'prereg.json')
SCOPE_LIMITS = {'memory.high': 6 * GIB, 'memory.max': 8 * GIB, 'memory.swap.max': 0}


def receipts(name):
    entries = []
    shot = read(BINDINGS[name])
    for i in range(1, 6):
        inherited = name == 'reaction' and i <= len(REACTION_PINS)
        parent = HERE.parent / 'a5d/runs/reference' if inherited else RUNS / 'references' / name
        path = parent / f'{i:02d}' / 'cold' / 'receipt.json'
        receipt, witness = read(path), pin(path)
        if inherited:
            require(witness['sha256'] == REACTION_PINS[i - 1], 'HOLD_FLOOR', 'historical A5D receipt changed')
        actual = receipt['frames']
        native = receipt['native_cuda']['frame_device_handles']
        argv = receipt['argv']
        worker = HERE.parent / 'a5/render_passes.py'
        decoded = receipt['decoded']
        numerator, denominator = decoded['time_base']
        captures = {name: path.with_name(name) for name in ('job.json', 'passes.json', 'blender.log', 'take.mp4')}
        require(all(digest(capture) == receipt['files'][name] for name, capture in captures.items()),
                'HOLD_FLOOR', f'changed reference capture: {path}')
        job, passes = read(captures['job.json']), read(captures['passes.json'])
        require(receipt['schema'] == 'vp3d.a5d-reference/v1' and receipt['samples'] >= 256
                and job['samples'] == passes['samples'] == receipt['samples'] and job['oidn'] is False
                and job['shot'] == shot and job['frames'] == actual == [row['frame'] for row in passes['frames']]
                and receipt['shot_sha256'] == digest(BINDINGS[name])
                and receipt['scene_sha256'] == shot['source']['scene_sha256']
                and receipt['started_ns'] < receipt['finished_ns'] <= path.stat().st_mtime_ns
                and actual and actual == list(range(actual[0], actual[-1] + 1))
                and set(ROSTERS[name]) <= set(actual) <= set(frames_for(name))
                and (i != 1 or actual == frames_for(name))
                and all(scope['cpus'] == list(range(16)) and scope['limits_bytes'] == SCOPE_LIMITS
                        and scope['mem_available_bytes'] >= 20 * GIB and scope['cgroup'].endswith('.scope')
                        for scope in (receipt['scope'], receipt['encode_scope']))
                and '-b' in argv and argv[argv.index('--cycles-device') + 1] == 'CUDA'
                and Path(argv[argv.index('--python') + 1]) == worker
                and receipt['worker_sha256'] == digest(worker)
                and decoded['frames'] == decoded['count'] == len(decoded['pts'])
                == len(receipt['frame_digests']) == len(actual)
                and all(pts * numerator * shot['fps'] == index * denominator
                        for index, pts in enumerate(decoded['pts']))
                and [row['frame'] for row in native] == actual
                and all({'/dev/nvidiactl', '/dev/nvidia0'} <= set(row['nodes']) for row in native),
                'HOLD_FLOOR', f'convergence, scope or frame roster: {path}')
        entries.append((captures['take.mp4'], receipt, witness))
    for field in ('cold_cache', 'started_ns'):
        require(len({receipt[field] for _, receipt, _ in entries}) == 5, 'HOLD_FLOOR', f'replay {field}')
    require(len({receipt['scope']['cgroup'] for _, receipt, _ in entries}) == 5,
            'HOLD_FLOOR', 'A/A replays must have distinct scopes')
    return entries


def temporal_operand(movie, record, receipt):
    return {'file': str(movie.relative_to(HERE.parent)), 'sha256': record['files']['take.mp4'],
            'source_first': record['frames'][0], 'count': len(record['frames']),
            'render_receipt_sha256': receipt['sha256']}


def freeze_shot(name, settings, controls_sha):
    operands = receipts(name)
    common = list(ROSTERS[name])
    pairs = []
    for (left, left_receipt, left_pin), (right, right_receipt, right_pin) in combinations(operands, 2):
        with TemporaryDirectory(prefix='aa-', dir=RUNS) as tmp:
            scores = a5d.ssim_rows((left, None, left_receipt['frames']), (right, None, right_receipt['frames']),
                                   common, Path(tmp))
        require(all(math.isfinite(score) and -1 <= score <= 1 for score in scores),
                'HOLD_FLOOR', 'invalid reference SSIM')
        pairs.append({'receipts': [left_pin['sha256'], right_pin['sha256']], 'ssim': scores,
                      'measured_ns': time.time_ns()})
    shots_temporal = settings | {'calibration': [temporal_operand(*entry) for entry in operands]}
    target = RUNS / f'temporal-{name}-envelope.json'
    envelope = temporal.calibration(shots_temporal, controls_sha)
    if target.is_file():
        require(read(target) == envelope, 'HOLD_FLOOR', 'earlier temporal calibration disagrees')
    else:
        write(target, envelope)
    observed = min(min(row['ssim']) for row in pairs)
    return {'shot': pin(BINDINGS[name]), 'common_frames': common, 'replays': [entry for _, _, entry in operands],
            'full_reference': pin(operands[0][0]), 'pairs': pairs, 'observed_ssim_min': observed,
            'ssim_min': max(0, observed - RULES['ssim_absolute_margin']), 'temporal_envelope': pin(target)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--registered-only', action='store_true')
    args = parser.parse_args()
    prereg = HERE / 'prereg.json'
    require(not prereg.exists() and not (RUNS / 'candidates').exists(), 'HOLD_FLOOR', 'preregistration must precede candidates')
    verify_checkout()
    require(digest(P1 / 'shot_fast.json') == digest(BINDINGS['fast']), 'HOLD_PAIR', 'fast shot changed')
    settings, controls_sha = temporal.read_controls()
    require(all(digest(path) == RULES['shots'][name]['shot_sha256'] for name, path in BINDINGS.items()),
            'HOLD_PAIR', 'frozen shot binding changed')
    official = RUNS / 'temporal-t1-envelope.json'
    if not official.is_file():
        write(official, temporal.calibration(settings, controls_sha))
    if args.registered_only:
        return
    shots = {name: freeze_shot(name, settings, controls_sha) for name in BINDINGS}
    write(prereg, {'schema': 'vp3d.p1b-prereg/v1', 'status': 'FROZEN', 'frozen_ns': time.time_ns(),
                   'studio_head': PILOT_HEAD, 'policy': pin(P1 / 'prereg.json'), 'ssim_margin': RULES['ssim_absolute_margin'],
                   'tile_rules': RULES['tile_rules'], 'shots': shots, 'registered_t1_envelope': pin(official),
                   'use': 'Gross defects only. PENDING_OPERATOR_BLIND.'}, 0o444)


if __name__ == '__main__':
    main()
