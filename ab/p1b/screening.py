# SPDX-License-Identifier: AGPL-3.0-only
"""Screen the decoded product outcome after the P1B preregistration is frozen."""
import argparse
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from common import BINDINGS, HERE, ROOT, RUNS
from common import digest, frames_for, pin, pinned, read, require, write
from takes import MODES, TEMPORAL_ENTRY, product

sys.path[:0] = [str(ROOT / 'temporal'), str(HERE.parent / 'a5d')]
import adapter as temporal
import screen as a5d


def pixels(movie, target):
    subprocess.run(['/usr/bin/ffmpeg', '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-threads', '2',
                    '-i', str(movie), '-map', '0:v:0', '-fps_mode', 'passthrough', '-threads:v', '1',
                    '-f', 'rawvideo', '-pix_fmt', 'rgb24', str(target)], check=True)


def verify_raw(path, frames, shot, digests):
    import hashlib
    size = 3 * math.prod(shot['resolution'])
    require(path.stat().st_size == size * len(frames), 'HOLD_PAIR', 'full RGB decode')
    with path.open('rb') as stream:
        require([hashlib.sha256(stream.read(size)).hexdigest() for frame in frames] == digests,
                'HOLD_PAIR', 'fresh decode disagrees with bound receipt')


def registered_screen(movie, movie_sha, envelope, target):
    return subprocess.run(['/usr/bin/python3', '-B', str(TEMPORAL_ENTRY), '--temporal-screen', str(movie),
                           '--movie-sha256', movie_sha, '--envelope', str(envelope),
                           '--envelope-sha256', digest(envelope), '--out', str(target)],
                          cwd=ROOT, capture_output=True, check=False)


def scan(name, mode, phase):
    prereg = read(HERE / 'prereg.json')
    setup = prereg['shots'][name]
    path = RUNS / 'candidates' / name / mode / phase
    started = time.time_ns()
    require(prereg['frozen_ns'] < read(path / 'dispatch.json')['started_ns'] <= started,
            'HOLD_FLOOR', 'candidate metric before threshold freeze')
    record, costs = product(path, name, mode, phase)
    frames, shot = frames_for(name), read(BINDINGS[name])
    ref = pinned(setup['full_reference'])
    movie = path / 'take.mp4'
    with TemporaryDirectory(prefix='screen-', dir=RUNS) as tmp:
        tmp = Path(tmp)
        left, right = tmp / 'reference.rgb', tmp / 'product.rgb'
        pixels(ref, left)
        pixels(movie, right)
        verify_raw(left, frames, shot, read(ref.with_name('receipt.json'))['frame_digests'])
        verify_raw(right, frames, shot, record['decoded']['frame_digests'])
        rows = a5d.compare((ref, left, frames), (movie, right, frames), frames, shot, tmp,
                           rules=prereg['tile_rules'])
    flags = [{'frame': row['frame'], 'ssim': row['ssim'], 'tiles': row['tiles']} for row in rows
             if row['ssim'] < setup['ssim_min'] or any(row['tiles'].values())]
    derived = pinned(setup['temporal_envelope'])
    temporal_result = temporal.screen_file(movie, digest(movie), read(derived))
    temporal_result['envelope_sha256'] = digest(derived)
    local = path / 'temporal.json'
    write(local, temporal_result)
    official = pinned(prereg['registered_t1_envelope'])
    registered = path / 'temporal-registered.json'
    receipt = registered_screen(movie, record['encode']['movie_sha256'], official, registered)
    (path / 'temporal-registered.log').write_bytes(receipt.stdout + receipt.stderr)
    registered_ok = receipt.returncode in (0, 1) and registered.is_file()
    output = {'schema': 'vp3d.p1b-screen/v1', 'status': 'PASS' if not flags and registered_ok else 'HOLD_SCREEN',
              'started_ns': started, 'finished_ns': time.time_ns(), 'prereg_sha256': digest(HERE / 'prereg.json'),
              'receipt': pin(path / 'receipt.json'), 'movie_sha256': digest(movie), 'scan_frames': frames,
              'ssim_min': min(row['ssim'] for row in rows), 'ssim_floor': setup['ssim_min'],
              'nonfinite': ('product checks all linear pass inputs and filtered OIDN output'
                            if mode != 'preview' else 'integer RGB8 output, no exposed linear OIDN pass'),
              'flags': flags, 'timing': costs, 'rows': rows, 'temporal': pin(local),
              'temporal_status': temporal_result['status'], 'registered_temporal_rc': receipt.returncode,
              'registered_temporal': pin(registered) if registered_ok else None}
    write(path / 'screen.json', output)
    print(name, mode, phase, output['status'], 'temporal', temporal_result['status'],
          'registered', receipt.returncode, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('shot', choices=BINDINGS)
    parser.add_argument('mode', choices=MODES)
    parser.add_argument('phase', choices=('cold', 'warm'))
    args = parser.parse_args()
    scan(args.shot, args.mode, args.phase)


if __name__ == '__main__':
    main()
