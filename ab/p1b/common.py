# SPDX-License-Identifier: AGPL-3.0-only
"""P1B evidence paths and host scope contract."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUNS = HERE / 'runs'
STUDIO = ROOT / 'components/studio/production/bin/viewpoint-studio'
SOURCE = (Path.home() / 'Documentos/vp3d-pilot')
P1 = HERE.parent / 'p1'
BINDINGS = {'reaction': HERE.parent / 'shot.json', 'fast': HERE / 'shot_fast.json'}
ROSTERS = {'reaction': range(253, 261), 'fast': range(183, 191)}
PILOT_HEAD = '4faa2bab6defa2e2d76b3520d9694f30dfedb618'
REA_COMMIT = 'faacc4959d83f88d1e58c45f1ac8501ed88b2312'
GIB = 1 << 30


class Hold(RuntimeError):
    def __init__(self, token, detail):
        super().__init__(detail)
        self.token = token


def require(condition, token, detail):
    if not condition:
        raise Hold(token, detail)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, value, mode=0o600):
    # Exclusive publication also protects previously frozen measurements.
    raw = json.dumps(value, sort_keys=True, indent=2, allow_nan=False).encode() + b'\n'
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode), 'wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def pin(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': digest(path)}


def pinned(entry):
    path = (ROOT / entry['path']).resolve(strict=True)
    require(path.is_relative_to(ROOT) and digest(path) == entry['sha256'], 'HOLD_PAIR', f'digest: {path.name}')
    return path


def frames_for(shot):
    first, last = read(BINDINGS[shot])['excerpt_frames']
    return list(range(first, last + 1))


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True).strip()


def verify_checkout():
    # Unit-only evidence commits may follow the render commit. The Studio and
    # calibration inputs outside this unit must still match the pinned tree.
    scope = ('.', ':(exclude)ab/p1b')
    ancestor = subprocess.run(['git', 'merge-base', '--is-ancestor', PILOT_HEAD, 'HEAD'], cwd=ROOT)
    require(ancestor.returncode == 0
            and not git('diff', '--name-only', PILOT_HEAD, '--', *scope)
            and not git('diff', '--cached', '--name-only', PILOT_HEAD, '--', *scope)
            and not git('ls-files', '--others', '--exclude-standard', '--', *scope),
            'HOLD_PRODUCT_DISPATCH', 'product or reference inputs changed outside ab/p1b')


def scope_args(production=False):
    available = next(int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines()
                     if line.startswith('MemAvailable:'))
    require(available >= 20 << 20, 'HOLD_ADMISSION', 'MemAvailable below 20 GiB')
    high, maximum = (14, 16) if production else (6, 8)
    return ['systemd-run', '--user', '--scope', '--quiet', '--collect', '--expand-environment=no',
            '-p', f'MemoryHigh={high}G', '-p', f'MemoryMax={maximum}G', '-p', 'MemorySwapMax=0',
            '--', 'taskset', '-c', '0-15', 'env', '-u', 'DISPLAY', '-u', 'WAYLAND_DISPLAY',
            '-u', 'OMP_NUM_THREADS', '-u', 'VP_GPU_SAMPLES', '-u', 'VP_GPU_ENGINE',
            *(['nice', '-n', '15'] if production else [])]
