#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Run a sealed pose oracle from a write-isolated copy of its executable."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time


def read(path):
    return json.loads(path.read_bytes())


def pin(path):
    path = path.resolve(strict=True)
    with path.open('rb') as stream:
        sha256 = hashlib.file_digest(stream, 'sha256').hexdigest()
    return {'path': str(path), 'sha256': sha256, 'bytes': path.stat().st_size}


def save(path, document):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(json.dumps(document, sort_keys=True, indent=2) + '\n')
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def verify(path, expected):
    observed = pin(path)
    if any(observed[key] != expected[key] for key in ('bytes', 'sha256')):
        raise ValueError(f'input_digest_mismatch:{path.name}')
    return observed


class OracleRefusal(ValueError):
    def __init__(self, reason, retry_when):
        super().__init__(reason)
        self.retry_when = retry_when


class HarnessParser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps({'reason': f'invalid_arguments:{message}',
                          'retry_when': 'After supplying the required arguments.',
                          'next_command': [sys.executable, '-IB', str(Path(sys.argv[0]).resolve()), '--help']}))
        raise SystemExit(2)


def qualify(args):
    out = args.out.resolve()
    out.mkdir(parents=True)
    oracle = args.oracle.resolve(strict=True)
    joint = args.joint.resolve(strict=True)
    oracle_manifest = oracle / 'MANIFEST.json'
    joint_manifest = joint / 'MANIFEST.json'
    oracle_data = read(oracle_manifest)
    joint_data = read(joint_manifest)
    if (oracle_data['unit'] != 'SN-C-ORACLE' or joint_data['unit'] != 'SN-C-JOINT'
            or joint_data['verdicts']['geometry'] != 'PASS'
            or type(joint_data['provisional']) is not bool):
        raise ValueError('producer_or_oracle_manifest_invalid')
    oracle_files = {row['path']: row for row in oracle_data['files']}
    joint_files = {row['path']: row for row in joint_data['files']}
    inputs = [pin(oracle_manifest), pin(joint_manifest)]
    if args.candidate is None:
        if joint_data['provisional']:
            raise ValueError('provisional_producer_requires_selected_revision')
        candidate_pin_name = 'evidence/CANDIDATE_PIN.json'
        inputs.append(verify(joint / candidate_pin_name, joint_files[candidate_pin_name]))
        candidate_pin = read(joint / candidate_pin_name)
        candidate_name = candidate_pin['file']
        if candidate_name != 'GemDroid-template.blend':
            raise ValueError('candidate_pin_name_invalid')
    else:
        candidate = (joint / args.candidate).resolve(strict=True)
        if not candidate.is_relative_to(joint) or candidate.suffix != '.blend':
            raise ValueError('candidate_outside_joint_or_not_native')
        candidate_name = candidate.relative_to(joint).as_posix()
        revision = joint_data['oracle_revision']
        if revision['file'] == candidate_name:
            candidate_pin = joint_files[candidate_name]
            if candidate_pin['sha256'] != revision['file_sha256']:
                raise ValueError('selected_revision_digest_mismatch')
        else:
            if joint_data['provisional']:
                raise ValueError('provisional_producer_requires_selected_revision')
            revisions = [row for row in revision['candidates'] if row['path'] == candidate_name]
            if len(revisions) != 1:
                raise ValueError('candidate_revision_not_sealed')
            candidate_pin = revisions[0]
    candidate = (joint / candidate_name).resolve(strict=True)
    if not candidate.is_relative_to(joint):
        raise ValueError('candidate_outside_joint_or_not_native')
    inputs.append(verify(candidate, candidate_pin))
    verify(candidate, joint_files[candidate_name])
    incumbent = args.incumbent.resolve(strict=True)
    incumbent_pin = pin(incumbent)
    inputs.append(incumbent_pin)

    def source(relative):
        path = oracle / relative
        if not path.resolve(strict=True).is_relative_to(oracle):
            raise ValueError(f'oracle_input_outside_provider:{relative}')
        inputs.append(verify(path, oracle_files[relative]))
        return path

    incumbent_map = source('fixtures/joints.incumbent.json')
    if read(incumbent_map)['asset']['file_sha256'] != incumbent_pin['sha256']:
        raise ValueError('incumbent_pin_mismatch')
    candidate_map = read(source('fixtures/joints.candidate.json'))
    if candidate_map['asset'].keys() != {'file_sha256'}:
        raise ValueError('unsupported_candidate_map_pins')
    candidate_map['asset']['file_sha256'] = candidate_pin['sha256']
    map_path = out / 'candidate-map.json'
    save(map_path, candidate_map)
    selection = read(source('fixtures/selection.json'))
    poses = []
    for row in selection['poses']:
        pose = source(row['path'])
        if (inputs[-1]['sha256'] != row['sha256'] or read(pose)['pose_id'] != row['pose_id']):
            raise ValueError('registered_pose_changed')
        poses.append(str(pose))
    if not poses or len(set(poses)) != len(poses):
        raise ValueError('registered_pose_roster_invalid')
    contract = source('fixtures/contract.json')
    cameras = source('fixtures/cameras.sampled.json')
    reference = source('fixtures/registration.incumbent.json')
    modules = [name for name in oracle_files
               if name.endswith('.py') and Path(name).parent.as_posix() in ('blender', 'pose_oracle')]
    if args.pipeline is not None:
        pipeline_common = args.pipeline.resolve(strict=True) / 'common.py'
        inputs.append(pin(pipeline_common))
        pipeline = runpy.run_path(str(pipeline_common))
    else:
        pipeline = None
    env = {**os.environ, 'LC_ALL': 'C.UTF-8', 'LANG': 'C.UTF-8', 'TZ': 'UTC',
           'PYTHONDONTWRITEBYTECODE': '1', 'CUDA_VISIBLE_DEVICES': '', 'NVIDIA_VISIBLE_DEVICES': 'none',
           'TMPDIR': str(out)}
    for key in ('DISPLAY', 'WAYLAND_DISPLAY', 'XAUTHORITY', 'POSE_ORACLE_ADMISSION'):
        env.pop(key, None)
    with tempfile.TemporaryDirectory(prefix='.oracle-', dir=out) as scratch:
        work = Path(scratch)
        for name in ['oracle', *sorted(modules)]:
            destination = work / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source(name), destination)
            verify(destination, oracle_files[name])
        command = [sys.executable, '-IB', str(work / 'oracle'), 'compare',
                   '--candidate', str(candidate), '--candidate-map', str(map_path),
                   '--incumbent', str(incumbent), '--incumbent-map', str(incumbent_map),
                   '--contract', str(contract), '--cameras', str(cameras), '--poses', ','.join(poses),
                   '--reference', str(reference), '--jobs', str(args.jobs), '--out', str(out / 'compare.json')]
        oracle_runtime = runpy.run_path(str(work / 'pose_oracle/common.py'))
        result, admission_sample = compare_with_admission(command, env, work, out, pipeline, oracle_runtime)
    for row in inputs:
        verify(Path(row['path']), row)
    save(out / 'command.json', {'measurement_tag': '[MEASURED]', 'argv': command,
                                'replay_argv': [sys.executable, '-IB', str(Path(__file__).resolve()),
                                                *sys.argv[1:]],
                                'rc': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr,
                                'inputs': inputs, 'candidate_sha256': candidate_pin['sha256'],
                                'admission_sample_before_launch': admission_sample})
    if result.returncode in (0, 1):
        comparison = read(out / 'compare.json')
        expected = {0: 'PASS', 1: 'REJECT'}[result.returncode]
        if (comparison['candidate']['file_sha256'] != candidate_pin['sha256']
                or comparison['incumbent']['file_sha256'] != incumbent_pin['sha256']
                or comparison['candidate']['verdict'] != expected
                or comparison['matched'] is not True or comparison['matched_motion'] is not True
                or [row['pose_id'] for row in comparison['poses']] != [row['pose_id'] for row in selection['poses']]):
            raise ValueError('oracle_comparison_binding_unverified')
        for role in ('incumbent', 'candidate'):
            if pin(out / f'compare.{role}.json')['sha256'] != comparison['measurement_sha256'][role]:
                raise ValueError(f'oracle_measurement_digest_mismatch:{role}')
        print(result.stdout, end='')
        return result.returncode
    refusal = json.loads(result.stdout)
    raise OracleRefusal(refusal['reason'], refusal['retry_when'])


def compare_with_admission(command, env, work, out, pipeline, oracle):
    def launch():
        return subprocess.run(command, env=env, cwd=work, capture_output=True, text=True, check=False)

    if pipeline is None:
        sample = oracle['ram_admission']()
        return launch(), sample

    started = time.monotonic()
    deadline = started + 3 * 60 * 60
    interval = 2 * 60
    retry_when = 'Outside the Toro lease with at least 20 GiB projected headroom for an 8 GiB scope.'
    with (out / 'admission.jsonl').open('x', encoding='utf-8') as journal:
        while True:
            sample = oracle['ram_admission']()
            elapsed = time.monotonic() - started
            try:
                pipeline_sample = pipeline['ram'](8)
                reason = None
            except pipeline['Hold'] as error:
                if str(error) != 'ram_admission_hold':
                    raise
                pipeline_sample = None
                reason = str(error)
            if oracle['toro_window']():
                reason = 'toro_lease_window'
            elif sample['projected_headroom_bytes'] < oracle['MIN_HEADROOM']:
                reason = 'ram_admission_hold'

            def record(event):
                journal.write(json.dumps({**sample, 'pipeline': pipeline_sample, 'event': event,
                                          'elapsed_seconds': round(elapsed, 3),
                                          'observed_utc': datetime.now(timezone.utc).isoformat()},
                                         sort_keys=True) + '\n')
                journal.flush()

            record(reason or 'admitted')
            if reason is None:
                result = launch()
                refusal = json.loads(result.stdout) if result.returncode == 2 and result.stdout else {}
                reason = refusal.get('reason')
                if reason not in ('ram_admission_hold', 'ram_checkpoint_hold', 'toro_lease_window'):
                    return result, sample
                record(f'launch_refused:{reason}')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                result = subprocess.CompletedProcess(command, 2, json.dumps({
                    'reason': reason, 'retry_when': retry_when, 'next_command': command,
                }) + '\n', '')
                record('admission_deadline')
                return result, sample
            time.sleep(min(interval, remaining))


def main():
    parser = HarnessParser(description=__doc__)
    for option in ('oracle', 'joint', 'incumbent', 'out'):
        parser.add_argument(f'--{option}', type=Path, required=True)
    parser.add_argument('--jobs', type=int, choices=range(1, 5), default=4)
    parser.add_argument('--candidate', type=Path,
                        help='native revision listed in the producer manifest, relative to --joint')
    parser.add_argument('--pipeline', type=Path,
                        help='pipeline lane whose common.ram must admit the 8 GiB run; wait up to three hours')
    args = parser.parse_args()
    try:
        return qualify(args)
    except (OSError, ValueError, KeyError) as error:
        retry = args.out.resolve()
        while retry.exists():
            retry = retry.with_name(retry.name + '-retry')
        command = [sys.executable, '-IB', str(Path(__file__).resolve()),
                   '--oracle', str(args.oracle.resolve()), '--joint', str(args.joint.resolve()),
                   '--incumbent', str(args.incumbent.resolve()), '--out', str(retry), '--jobs', str(args.jobs)]
        if args.pipeline is not None:
            command += ['--pipeline', str(args.pipeline.resolve())]
        if args.candidate is not None:
            command += ['--candidate', str(args.candidate)]
        print(json.dumps({
            'reason': str(error),
            'retry_when': getattr(error, 'retry_when', 'After restoring the reported oracle inputs and admission.'),
            'next_command': command,
        }))
        return 2


if __name__ == '__main__':
    sys.exit(main())
