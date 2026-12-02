#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Replay the sealed clay movie pair and derive stance from evaluated soles."""

from itertools import groupby
import json
from math import dist, isfinite
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qualify import HarnessParser, pin, read, save, verify  # noqa: E402


FRAME_COUNT = 288
MIN_AREA_M2 = 0.015
MAX_ERROR_M = 0.010


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def support(series):
    require([row['index'] for row in series] == list(range(FRAME_COUNT)), 'sole_frame_roster_mismatch')
    for row in series:
        require(len(row['position_xy_m']) == 2
                and all(isfinite(value) for value in row['position_xy_m'])
                and all(isfinite(row[key]) and row[key] >= 0 for key in ('floor_error_m', 'contact_area_m2')),
                'sole_samples_invalid')
    intervals, count = [], 0
    floor_error, slide, minimum_area = 0.0, 0.0, float('inf')
    for planted, rows in groupby(series, key=lambda row: row['contact_area_m2'] > MIN_AREA_M2):
        frames = list(rows)
        intervals.append({'first_index': frames[0]['index'], 'last_index': frames[-1]['index'],
                          'label': 'stance' if planted else 'swing'})
        if planted:
            count += len(frames)
            floor_error = max(floor_error, *(row['floor_error_m'] for row in frames))
            slide = max(slide, *(dist(frames[0]['position_xy_m'], row['position_xy_m']) for row in frames))
            minimum_area = min(minimum_area, *(row['contact_area_m2'] for row in frames))
    require(0 < count < FRAME_COUNT, 'stance_and_swing_coverage_missing')
    require(max(floor_error, slide) <= MAX_ERROR_M, 'stance_floor_or_slide_error')
    return {'intervals': intervals, 'stance_frames': count, 'max_floor_error_m': floor_error,
            'max_slide_m': slide, 'min_support_area_m2': minimum_area}


def replay(args):
    performance = args.performance.resolve(strict=True)
    stage = performance / 'layout-replay'
    env = {**os.environ, 'LC_ALL': 'C.UTF-8', 'LANG': 'C.UTF-8', 'TZ': 'UTC',
           'PYTHONDONTWRITEBYTECODE': '1', 'PERF_STAGE': stage.name}
    for name in ('DISPLAY', 'WAYLAND_DISPLAY', 'XAUTHORITY'):
        env.pop(name, None)
    input_pins = {row['path']: row for row in read(args.pins)['inputs']}
    inputs = [pin(args.pins), pin(performance / 'check.sh')]

    def check(path):
        resolved = path.resolve(strict=True)
        require(resolved == path, f'aliased_input:{path.name}')
        inputs.append(verify(path, input_pins[str(path)]))
        return path

    technical = read(check(stage / 'technical.json'))
    review = read(check(stage / 'review/receipt.json'))
    commands, roles = [], {}
    for mode, expected_rc in (('positive', 0), ('negative', 1)):
        command = ['/usr/bin/bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--unshare-net',
                   '--chdir', str(performance), '--', str(performance / 'check.sh'), mode]
        result = subprocess.run(command, env=env, capture_output=True, text=True, check=False, timeout=90)
        commands.append({'argv': command, 'rc': result.returncode, 'stderr': result.stderr,
                         'response': json.loads(result.stdout)})
        require(result.returncode == expected_rc, f'owner_{mode}_unexpected_rc:{result.returncode}')
    positive, negative = (command['response'] for command in commands)
    require(positive['status'] == 'PASS' and positive['visual_verdict'] == 'AUSENTE'
            and negative['status'] == 'REFUSED' and 'screen_unlit_at_contact' in negative['observed'],
            'owner_pair_contrast_unverified')
    for role, scene, movie, report, detail in (
        ('hit', 'take.blend', 'take.mp4', 'final', review),
        ('miss', 'miss.blend', 'matched-miss.mp4', 'miss', review['matched_miss']['receipt']),
    ):
        check(stage / movie)
        movie_pin = inputs[-1]
        check(stage / scene)
        scene_pin = inputs[-1]
        receipt = detail['verify']
        require(receipt['status'] == 'VERIFIED' and receipt['movie_sha256'] == movie_pin['sha256']
                and receipt['sample_count'] == FRAME_COUNT and receipt['pixels_checked'] is True
                and technical['artifacts'][scene] == scene_pin['sha256'], 'unbound_movie_or_scene')
        path = stage / 'evidence' / f'scene_{report}.json'
        readback_pin = pin(path)
        require(readback_pin['sha256'] == technical['artifacts'][str(path.relative_to(stage))],
                'geometry_readback_digest_mismatch')
        inputs.append(readback_pin)
        readback = read(path)
        series = readback['evaluated_soles_by_frame']
        require(readback['mode'] == report and readback['active_camera'] == 'CAM_M'
                and readback['frame_range'] == [1, FRAME_COUNT] and set(series) == {'L', 'R'},
                'replay_geometry_registration_mismatch')
        require((readback['first_powered_frame_1_based'] == 195 if role == 'hit' else
                 readback['first_powered_frame_1_based'] is None and readback['powered_frame_count'] == 0),
                'replay_contact_states_not_distinct')
        roles[role] = {'scene': scene_pin, 'movie': movie_pin, 'readback': readback_pin,
                       'pack_id': detail['pack_id'], 'first_powered_scene_frame': readback['first_powered_frame_1_based'],
                       'feet': {side: support(rows) for side, rows in series.items()}}
    require(roles['hit']['feet'] == roles['miss']['feet'], 'matched_pair_stance_mismatch')
    for row in inputs:
        verify(Path(row['path']), row)
    return {'schema': 'rp4.hero.clay-replay.v1', 'status': 'PASS_CLAY_PAIR', 'measurement_tag': '[MEASURED]',
            'frame_count_per_movie': FRAME_COUNT, 'roles': roles, 'inputs': inputs, 'commands': commands,
            'stance_source': 'Support-area intervals derived from sealed evaluated sole geometry.',
            'annotation_status': 'AUSENTE', 'production': 'WITHHELD'}


def main():
    parser = HarnessParser(description=__doc__)
    for option in ('performance', 'pins', 'out'):
        parser.add_argument(f'--{option}', type=Path, required=True)
    args = parser.parse_args()
    try:
        require(not args.out.exists(), 'replay_receipt_already_exists')
        result = replay(args)
        save(args.out, result)
        print(json.dumps({'status': result['status'], 'out': str(args.out)}))
        return 0
    except (KeyError, OSError, TypeError, ValueError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'reason': str(error), 'retry_when': 'After restoring the pinned pair and owner verification.',
                          'next_command': [sys.executable, '-IB', str(Path(__file__).resolve()), *sys.argv[1:]]}))
        return 2


if __name__ == '__main__':
    sys.exit(main())
