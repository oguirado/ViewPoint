# SPDX-License-Identifier: AGPL-3.0-only
"""Validate complete P1B playback evidence and exercise the planted controls."""
from copy import deepcopy
from itertools import combinations
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import blind
import calibrate
from screening import registered_screen
from common import BINDINGS, HERE, P1, PILOT_HEAD, ROSTERS, RUNS, Hold
from common import digest, frames_for, pinned, read, require, verify_checkout
from takes import LIMITS, color_ok, device_ok, product, reopen_ok

NEGATIVES = {'cpu-substitution': 'HOLD_DEVICE', 'broken-reopen': 'HOLD_PAIR',
             'wrong-transform': 'HOLD_COLOR', 'size-leak': 'HOLD_LABEL_EXPOSED'}
A5_MATCHED_SHA256 = 'f5ccfaf96e3099a760c212dd5547b03b4651e6b29407ba19e9edb9eb9055c049'


def verify_floor(path):
    verify_checkout()
    require(path.is_file(), 'HOLD_FLOOR', 'frozen preregistration is missing')
    value = read(path)
    policy_path = pinned(value['policy'])
    policy = read(policy_path)
    settings, controls_sha = calibrate.temporal.read_controls()
    require(policy_path == P1 / 'prereg.json' and digest(P1 / 'shot_fast.json') == digest(BINDINGS['fast']),
            'HOLD_FLOOR', 'frozen P1 policy or Approach shot changed')
    require(value['schema'] == 'vp3d.p1b-prereg/v1' and value['status'] == 'FROZEN'
            and value['studio_head'] == PILOT_HEAD
            and value['ssim_margin'] == policy['ssim_absolute_margin']
            and value['tile_rules'] == policy['tile_rules']
            and set(value['shots']) == set(BINDINGS), 'HOLD_FLOOR', 'stale or changed preregistration')
    for name, row in value['shots'].items():
        replays = calibrate.receipts(name)
        require(pinned(row['shot']) == BINDINGS[name] and row['common_frames'] == list(ROSTERS[name])
                and row['shot']['sha256'] == policy['shots'][name]['shot_sha256']
                and row['replays'] == [entry for _, _, entry in replays]
                and pinned(row['full_reference']) == replays[0][0], 'HOLD_FLOOR', 'replay roster or shot binding')
        expected = list(combinations([entry['sha256'] for entry in row['replays']], 2))
        require([tuple(pair['receipts']) for pair in row['pairs']] == expected
                and all(len(pair['ssim']) == len(row['common_frames'])
                        and all(math.isfinite(score) and -1 <= score <= 1 for score in pair['ssim'])
                        and max(record['finished_ns'] for _, record, _ in replays) < pair['measured_ns']
                        < value['frozen_ns'] for pair in row['pairs']), 'HOLD_FLOOR', 'chronology or incomplete A/A pairs')
        minimum = min(min(pair['ssim']) for pair in row['pairs'])
        require(row['observed_ssim_min'] == minimum and row['ssim_min'] == max(0, minimum - value['ssim_margin']),
                'HOLD_FLOOR', 'floor does not follow its measured envelope')
        temporal_path = pinned(row['temporal_envelope'])
        require(max(record['finished_ns'] for _, record, _ in replays)
                < temporal_path.stat().st_mtime_ns <= value['frozen_ns'],
                'HOLD_FLOOR', 'shot-calibrated T1 envelope must precede candidate measurements')
        inputs = [calibrate.temporal_operand(movie, record, entry) for movie, record, entry in replays]
        verify_envelope(temporal_path, settings, controls_sha, inputs)
        require(read(temporal_path)['common_source_frames'] == row['common_frames'],
                'HOLD_FLOOR', 'shot-calibrated T1 frame roster')
    registered = pinned(value['registered_t1_envelope'])
    require(registered.stat().st_mtime_ns <= value['frozen_ns'], 'HOLD_FLOOR', 'registered T1 envelope is late')
    verify_envelope(registered, settings, controls_sha, settings['calibration'])
    return value


def verify_envelope(path, settings, controls_sha, inputs):
    envelope = read(path)
    require(envelope['schema'] == 'viewpoint.temporal-envelope/v1' and envelope['controls_sha256'] == controls_sha
            and envelope['policy'] == settings['policy'] and envelope['replays'] == inputs
            and envelope['metrics'].keys() == set(calibrate.temporal.METRICS),
            'HOLD_FLOOR', 'T1 calibration policy or replay binding')
    for metric in envelope['metrics'].values():
        peaks, spreads = metric['peak_by_replay_rgb8'], metric['peak_pairwise_spread_rgb8']
        require(len(peaks) == len(inputs) and len(spreads) == math.comb(len(inputs), 2)
                and all(math.isfinite(value) and value >= 0 for value in [*peaks, *spreads])
                and metric['limit_rgb8'] == max(peaks) + max(spreads) * settings['policy']['envelope_spread_weight']
                + settings['policy']['envelope_padding_rgb8'], 'HOLD_FLOOR', 'T1 limit does not follow A/A envelope')


def verify_take(prereg, name, mode, phase):
    path = RUNS / 'candidates' / name / mode / phase
    require((path / 'dispatch.json').is_file(), 'HOLD_PRODUCT_DISPATCH', f'missing {name}/{mode}/{phase}')
    receipt, timing = product(path, name, mode, phase)
    require((path / 'screen.json').is_file(), 'HOLD_SCREEN', f'missing {name}/{mode}/{phase} screen')
    screen_path = path / 'screen.json'
    screen = read(screen_path)
    frames = frames_for(name)
    prereg_file = HERE / 'prereg.json'
    dispatch = read(path / 'dispatch.json')
    require(prereg['frozen_ns'] <= prereg_file.stat().st_mtime_ns < dispatch['started_ns']
            < dispatch['finished_ns'] <= screen['started_ns'] < screen['finished_ns']
            <= screen_path.stat().st_mtime_ns
            and screen['prereg_sha256'] == digest(prereg_file), 'HOLD_FLOOR', 'candidate metrics precede freeze')
    require(screen['schema'] == 'vp3d.p1b-screen/v1' and pinned(screen['receipt']) == path / 'receipt.json'
            and screen['movie_sha256'] == receipt['encode']['movie_sha256'] and screen['timing'] == timing
            and screen['scan_frames'] == [entry['frame'] for entry in screen['rows']] == frames,
            'HOLD_SCREEN', 'incomplete readback or timing for the screened media')
    floor = prereg['shots'][name]['ssim_min']
    require(screen['status'] == 'PASS' and screen['flags'] == []
            and screen['ssim_floor'] == floor <= screen['ssim_min'] == min(row['ssim'] for row in screen['rows'])
            and all(floor <= row['ssim'] <= 1 and not any(row['tiles'].values()) for row in screen['rows']),
            'HOLD_SCREEN', f'{name}/{mode}/{phase}')
    for label, envelope in (('temporal', prereg['shots'][name]['temporal_envelope']),
                            ('registered_temporal', prereg['registered_t1_envelope'])):
        registered = label == 'registered_temporal'
        report_path = pinned(screen[label])
        expected = path / ('temporal-registered.json' if registered else 'temporal.json')
        report, calibration = read(report_path), read(pinned(envelope))
        require(report_path == expected and screen['started_ns'] <= report_path.stat().st_mtime_ns <= screen['finished_ns']
                and report['schema'] == 'viewpoint.temporal-screen/v1' and report['check_id'] == 'render.flicker'
                and report['purpose'] == 'gross_defect_screen'
                and report['movie_sha256'] == screen['movie_sha256'] and report['envelope_sha256'] == envelope['sha256']
                and report['controls_sha256'] == calibration['controls_sha256']
                and report['limits_rgb8'] == {key: value['limit_rgb8'] for key, value in calibration['metrics'].items()}
                and [row['frame'] for row in report['frames']] == list(range(len(frames)))
                and report['status'] in {'PASS', 'HOLD_TEMPORAL'}, 'HOLD_TEMPORAL', 'T1 report binding')
        if registered:
            require(screen['registered_temporal_rc'] == int(report['status'] == 'HOLD_TEMPORAL')
                    and expected.with_suffix('.log').read_text().strip() == report['status'],
                    'HOLD_TEMPORAL', 'registered Studio hook status or exit witness')
            with TemporaryDirectory(prefix='t1-replay-', dir=RUNS) as tmp:
                replay = Path(tmp) / 'report.json'
                result = registered_screen(path / 'take.mp4', screen['movie_sha256'], pinned(envelope), replay)
                require(result.returncode == screen['registered_temporal_rc'] and replay.is_file()
                        and read(replay) == report, 'HOLD_TEMPORAL', f'{name}/{mode}/{phase}: registered replay')
        else:
            require(screen['temporal_status'] == report['status'] == 'PASS', 'HOLD_TEMPORAL',
                    f'{name}/{mode}/{phase}: shot-calibrated result')
    return receipt['decoded']['audio_sha256'], timing


def verify_blind(prereg):
    path = RUNS / 'blind.json'
    require(path.is_file(), 'HOLD_REA_UNAVAILABLE', 'paired REA receipts or key are missing')
    record = read(path)
    mapping = blind.verify_key()
    require(record['source'] == blind.verify_rea_source() and record['source_frames'] == frames_for('fast')
            and record['bitrate_target'] == blind.BITRATE and record['key_sha256'] == digest(blind.KEY)
            and mapping['schema'] == 'vp3d.p1b-private-key/v1' and len(mapping['nonce']) == 64,
            'HOLD_PAIR', 'sealed blind or REA source binding')
    expected = blind.expected_operands(prereg)
    expected_pairs = {frozenset(pair) for pair in expected}
    require(set(record['pairs']) == set(mapping['mapping']) == {'1', '2'}
            and {entry.name for entry in blind.BLIND.iterdir()} == {'1', '2'},
            'HOLD_PAIR', 'blind pair roster')
    settings = read(pinned(record['question']))
    require(settings['schema'] == 'rea.review.pair.questions.v1' and settings['questions'] == [{
        'id': 'readability', 'kind': 'visible_difference', 'excerpt': blind.ORDINALS, 'crop': blind.CROP,
        'speed': [1, 1], 'text': 'Which clip makes the movement easier to read?',
    }], 'HOLD_LABEL_EXPOSED', 'blind question neutral wording and crop')
    observed = set()
    for name, row in record['pairs'].items():
        clips = blind.verify_files(blind.BLIND / name)
        ordered = [mapping['mapping'][name][label] for label in blind.LABELS]
        sources = [pinned(entry['source']) for entry in ordered]
        observed.add(frozenset(sources))
        require(frozenset(sources) in expected_pairs, 'HOLD_PAIR', 'unexpected blind source')
        require([entry['output_sha256'] for entry in ordered] == [clip['sha256'] for clip in clips]
                and clips == row['clips'] and row['status'] == 'PENDING_OPERATOR_BLIND', 'HOLD_PAIR', 'blind arm mapping')
        receipt = pinned(row['rea'])
        require(row['argv'] == blind.quick_argv(blind.BLIND / name, receipt, pinned(record['question'])),
                'HOLD_REA', 'REA acquired a different clip, crop or question')
        blind.quick_verify(receipt, [clip['sha256'] for clip in clips])
        require(read(receipt)['pixel_screen']['changed'] > 0, 'HOLD_PAIR', 'blind pair has identical decoded video')
        blind.verify_staging(clips, sources, expected[0][0])
    require(observed == expected_pairs, 'HOLD_PAIR', 'blind pair membership')


def positive():
    prereg = verify_floor(HERE / 'prereg.json')
    for name in BINDINGS:
        audio = {verify_take(prereg, name, mode, phase)[0]
                 for mode in ('final', 'preview') for phase in ('cold', 'warm')}
        require(len(audio) == 1, 'HOLD_PAIR', 'cold/warm and final/preview audio identify different performances')
    _, matched = verify_take(prereg, 'reaction', 'matched', 'warm')
    baseline_path = pinned({'path': 'ab/a5/runs/reaction/cuda-4/warm/receipt.json', 'sha256': A5_MATCHED_SHA256})
    baseline = read(baseline_path)
    a5 = baseline['timing']
    require(baseline['samples'] == 4 and baseline['oidn'] is True
            and baseline['shot_sha256'] == digest(BINDINGS['reaction'])
            and math.isclose(a5['decoded_seconds'], len(frames_for('reaction')) / read(BINDINGS['reaction'])['fps'])
            and math.isclose(a5['wall_s_per_decoded_s'], a5['wall_s'] / a5['decoded_seconds'])
            and matched['render_encode_wall_s_per_footage_s'] < a5['wall_s_per_decoded_s'],
            'HOLD_PAIR', 'matched Reaction comparison against pinned A5 warm CLI OIDN')
    verify_blind(prereg)


def negative(case):
    frame_sha = 'a' * 64
    fixture = {'device': {'backend': 'CUDA', 'name': 'NVIDIA GB10', 'nodes': ['/dev/nvidiactl', '/dev/nvidia0']},
               'oidn': {'backend': 'CUDA', 'name': 'NVIDIA GB10', 'version': 20501,
                        'library': '/library/libOpenImageDenoise.so'}, 'sha256': 'b' * 64,
               'comparison': {'method': 'decoded-pixel-ssim-mae', 'limits': LIMITS, 'reference_sha256': frame_sha,
                              'reopen_sha256': 'b' * 64, 'ssim': 0.99, 'rgb8_mae': 0.1}}
    mutated = deepcopy(fixture)
    display = read(BINDINGS['reaction'])['display']
    if case == 'cpu-substitution':
        device_ok(fixture, 'CYCLES')
        mutated['oidn']['backend'] = 'CPU'
        device_ok(mutated, 'CYCLES')
    elif case == 'broken-reopen':
        reopen_ok(fixture, frame_sha)
        mutated['comparison']['ssim'] = 0.2
        reopen_ok(mutated, frame_sha)
    elif case == 'wrong-transform':
        color_ok(display, display)
        color_ok(display | {'view': 'Standard'}, display)
    else:
        with TemporaryDirectory(prefix='bitrate-control-', dir=RUNS) as tmp:
            folder = Path(tmp)
            blind.build_fixture(folder, blind.BITRATE)
            operands = [folder / label for label in blind.LABELS]
            blind.equal_bitrate([blind.probe_clip(path, count=blind.ORDINALS[-1]) for path in operands])
            blind.stage_clip(folder / 'gray.mp4', folder / 'gray.mp4', folder / 'C.mp4', 16_000_000)
            blind.equal_bitrate([blind.probe_clip(path, count=blind.ORDINALS[-1])
                                for path in (operands[0], folder / 'C.mp4')])


def main(argv):
    if argv == ['positive']:
        try:
            positive()
        except Hold as exc:
            print(exc.token)
            print(str(exc), file=sys.stderr)
            return 1
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError, TypeError, IndexError) as exc:
            print('HOLD_PAIR')
            print(str(exc), file=sys.stderr)
            return 1
        print('PASS_P1B')
        return 0
    case, = argv
    try:
        negative(case)
    except Hold as exc:
        if exc.token == NEGATIVES[case]:
            print(exc.token)
            return 1
        print(str(exc), file=sys.stderr)
    print('CONTROL_DID_NOT_DISCRIMINATE', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
