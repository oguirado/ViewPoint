#!/usr/bin/env python3
"""Seal or print the offline guest-agent layer using the VM approval file."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/vm'))
from print_build import APPROVAL, Refused, approved, digest, parse, read_approval, regular

LAYER = 'docker/vm-agent-layer'
RECIPE = f'{LAYER}/recipe.json'
BASE_ID = 'sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37'
BASE_TAG = 'opensuperficies-vm-arm64:0.1.0'
IMAGE = 'opensuperficies-vm-agent-layer-arm64:0.1.0'
PLATFORM = 'linux/arm64'
FILES = (
    *(f'{LAYER}/{name}' for name in (
        '.dockerignore', 'AGENT.sha256', 'BASE.sha256', 'Dockerfile', 'MANIFEST.sha256',
        'patch.sh', 'srf-guest-agent',
    )),
    'docker/vm/guest/AGENT.sha256',
    'scripts/vm-agent-layer/print_build.py',
    'scripts/vm/print_build.py',
)


def build_recipe(root):
    base = BASE_ID.removeprefix('sha256:')
    dockerfile = regular(root, f'{LAYER}/Dockerfile').read_text(encoding='ascii')
    if [line for line in dockerfile.splitlines() if line.startswith('FROM ')] != [
        f'FROM {base} AS patch', f'FROM {base}',
    ]:
        raise Refused('dockerfile_base_mismatch')
    agent = digest(root, f'{LAYER}/srf-guest-agent')
    for path in (f'{LAYER}/AGENT.sha256', 'docker/vm/guest/AGENT.sha256'):
        if regular(root, path).read_bytes() != f'{agent}  srf-guest-agent\n'.encode('ascii'):
            raise Refused('guest_agent_pin_mismatch')
    return {
        'schema': 'opensuperficies.vm-agent-layer-recipe/v1',
        'image': IMAGE,
        'platform': PLATFORM,
        'approval_path': APPROVAL,
        'base_image': BASE_ID,
        'base_tag': BASE_TAG,
        'files': {path: digest(root, path) for path in sorted(FILES)},
    }


def verify_base(runner=subprocess.run):
    for ref in (BASE_ID, BASE_TAG):
        run = runner(
            ['docker', 'image', 'inspect', '--format', '{{.Id}} {{.Os}}/{{.Architecture}}', ref],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False, text=True,
        )
        if run.returncode or run.stdout.strip() != f'{BASE_ID} {PLATFORM}':
            raise Refused('local_base_unavailable_or_wrong_identity')


def build_command(root):
    context = root / LAYER
    # The classic builder resolves a bare full hexadecimal FROM as a local image ID.
    # The registry name parser rejects that spelling if the daemon loses the image.
    return [
        'env', 'DOCKER_BUILDKIT=0', 'docker', 'build', '--pull=false', '--network=none',
        '--platform', PLATFORM, '--no-cache', '--force-rm', '-f', str(context / 'Dockerfile'),
        '-t', IMAGE, str(context),
    ]


def check_approval(value, recipe_sha):
    if not isinstance(value, dict) or value.get('image') != IMAGE:
        raise Refused('approval_does_not_match_recipe')
    # Use the VM approval contract after checking this recipe's image.
    approved(dict(value, image=BASE_TAG), recipe_sha)


def seal(root, recipe):
    path = root / RECIPE
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.recipe-')
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'w', encoding='ascii') as target:
            target.write(json.dumps(recipe, indent=2) + '\n')
            target.flush()
            os.fsync(target.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main(argv):
    if argv not in ([], ['--seal'], ['--check-inputs']):
        return 2
    try:
        if argv == ['--seal']:
            verify_base()
            seal(ROOT, build_recipe(ROOT))
            print(digest(ROOT, RECIPE))
            return 0
        raw = regular(ROOT, RECIPE).read_bytes()
        if not argv:
            check_approval(read_approval(APPROVAL), hashlib.sha256(raw).hexdigest())
        if parse(raw) != build_recipe(ROOT):
            raise Refused('recipe_file_hash_mismatch')
        verify_base()
        print('VM_AGENT_LAYER_INPUTS_OK' if argv else shlex.join(build_command(ROOT)))
        return 0
    except (Refused, OSError, ValueError, subprocess.SubprocessError) as error:
        reason = str(error) if isinstance(error, Refused) else type(error).__name__
        print(f'AUSENTE — VM agent layer refused ({reason})', file=sys.stderr)
        return 3


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
