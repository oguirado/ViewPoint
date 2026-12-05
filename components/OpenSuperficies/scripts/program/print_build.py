#!/usr/bin/env python3
"""Fail-closed build-command printer; only reads Docker local image metadata."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys

APPROVAL = '/etc/opensuperficies/builder_approval.json'
IMAGE = 'opensuperficies-program-gtk-arm64:0.1.0'
BASE = 'opensuperficies-desktop-arm64:1.1.0'
BASE_ID = 'sha256:a15b2c19d65f01f3f2f482fa62a06e1fee41bbd6e4af741892754a34d3b68382'
PACKAGE_PINS = {'python3-gi': '3.42.2-3+b1', 'gir1.2-gtk-3.0': '3.24.38-2~deb12u3', 'libatk-bridge2.0-0': '2.46.0-5', 'at-spi2-core': '2.46.0-5', 'xdotool': '1:3.20160805.1-5', 'xpra': '3.1.3-0.1'}
APPROVAL_ARCH = {'arm64': 'aarch64', 'amd64': 'x86_64'}


class Refused(Exception):
    pass


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Refused('duplicate_json_key')
        result[key] = value
    return result


def parse(data):
    try:
        return json.loads(data, object_pairs_hook=unique)
    except (ValueError, UnicodeError):
        raise Refused('invalid_json') from None


def read_approval(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as source:
            st = os.fstat(source.fileno())
            if (not stat.S_ISREG(st.st_mode) or stat.S_IMODE(st.st_mode) != 0o644
                    or st.st_uid != 0 or st.st_gid != 0):
                raise Refused('approval_requires_root_root_regular_0644')
            data = source.read(4097)
            if len(data) > 4096:
                raise Refused('approval_too_large')
            return parse(data)
    except OSError:
        raise Refused('operator_approval_unavailable') from None


def approved(value, recipe_sha, image=IMAGE, arch='arm64'):
    if not isinstance(value, dict) or set(value) != {
            'schema', 'mode', 'image', 'arch', 'recipe_sha256', 'approval_id', 'operator_note'}:
        raise Refused('approval_shape')
    if (value['schema'] != 'os.cu.builder-approval/v1' or value['mode'] != 'per_build'
            or value['image'] != image or value['arch'] != APPROVAL_ARCH[arch]
            or value['recipe_sha256'] != recipe_sha
            or not isinstance(value['approval_id'], str)
            or not re.fullmatch(r'b2-[0-9]{4}', value['approval_id'])
            or not isinstance(value['operator_note'], str)
            or not re.fullmatch(r'[A-Za-z0-9 .,:_-]{1,200}', value['operator_note'])):
        raise Refused('approval_does_not_match_recipe')


def command(root, recipe, arch='arm64'):
    base = recipe.get('base_image')
    base_id = recipe.get('base_image_id')
    image = f'opensuperficies-program-gtk-{arch}:0.1.0'
    if not isinstance(base_id, str) or not re.fullmatch(r'sha256:[a-f0-9]{64}', base_id):
        raise Refused('base_image_id_mismatch')
    pins = recipe.get('package_pins')
    if (not isinstance(pins, dict) or set(pins) != set(PACKAGE_PINS)
            or any(not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9.+:~_-]+', value)
                   for value in pins.values())):
        raise Refused('package_version_mismatch')
    if (recipe.get('schema') != 'opensuperficies.program-image-recipe/v1'
            or recipe.get('platform') != f'linux/{arch}'
            or recipe.get('approval_path') != APPROVAL):
        raise Refused('recipe_contract_mismatch')
    if (recipe.get('image') != image or not isinstance(base, str)
            or not re.fullmatch(r'[a-z0-9][a-z0-9./_-]*:[a-zA-Z0-9_.-]+', base)):
        raise Refused('recipe_image_mismatch')
    if arch == 'arm64' and (base, base_id, pins) != (BASE, BASE_ID, PACKAGE_PINS):
        raise Refused('arm64_base_or_package_pin_mismatch')
    verify_snapshot_pin(root, recipe, pins, arch)
    files = recipe.get('files')
    expected = {'docker/program/Dockerfile', 'docker/program/entrypoint.sh',
                'docker/identity/xpra-layer.sh', 'docker/program/apps/srf-notepad.py',
                'scripts/program/print_build.py', 'scripts/program/build_program_image.sh',
                'scripts/program/test_contract.py', 'scripts/program/test_image.py',
                'docs/spec/program_image.md'}
    if not isinstance(files, dict) or set(files) != expected:
        raise Refused('recipe_files_mismatch')
    for name, sha in files.items():
        path = root / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise Refused('recipe_file_hash_mismatch')
    argv = ['docker', 'build', '--pull=false', '--platform', f'linux/{arch}', '--network=none']
    if arch != 'arm64':
        package_args = ' '.join(f'{name}={version}' for name, version in sorted(pins.items()))
        argv += ['--build-arg', f'BASE_IMAGE={base}', '--build-arg', f'DEB_ARCH={arch}',
                 '--build-arg', f'GTK_PACKAGE_PINS={package_args}']
    return argv + ['-f', str(root / 'docker/program/Dockerfile'), '-t', image, str(root)]


def verify_snapshot_pin(root, recipe, pins, arch):
    snapshot_bytes = (root / f'docker/ng/guest/recipe.{arch}.json').read_bytes()
    snapshot = parse(snapshot_bytes)['snapshot']
    if (recipe.get('guest_snapshot_recipe_sha256') != hashlib.sha256(snapshot_bytes).hexdigest()
            or recipe.get('snapshot_timestamp') != snapshot['timestamp']):
        raise Refused('snapshot_recipe_mismatch')
    archives = recipe.get('package_archives')
    if not isinstance(archives, list) or len(archives) != len(pins):
        raise Refused('package_archive_pins_mismatch')
    seen = set()
    for row in archives:
        if (not isinstance(row, dict) or row.get('version') != pins.get(row.get('name'))
                or row.get('name') not in pins or row['name'] in seen
                or row.get('arch') not in (arch, 'all') or row.get('suite') not in snapshot['archives']
                or not isinstance(row.get('sha256'), str) or not re.fullmatch(r'[a-f0-9]{64}', row['sha256'])):
            raise Refused('package_archive_pins_mismatch')
        seen.add(row['name'])


def verify_base(runner=subprocess.run, base=BASE, base_id=BASE_ID):
    try:
        result = runner(['docker', 'image', 'inspect', '--format', '{{.Id}}', base],
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL, timeout=15, check=False, text=True)
    except (OSError, subprocess.SubprocessError):
        raise Refused('local_base_unavailable') from None
    if result.returncode != 0 or result.stdout.strip() != base_id:
        raise Refused('local_base_image_id_mismatch')


def _print_build(approval_path, runner=subprocess.run, arch='arm64'):
    try:
        approval = read_approval(approval_path)
        root = Path(__file__).resolve().parents[2]
        name = 'recipe.json' if arch == 'arm64' else f'recipe.{arch}.json'
        raw = (root / 'docker/program' / name).read_bytes()
        recipe_sha = hashlib.sha256(raw).hexdigest()
        recipe = parse(raw)
        approved(approval, recipe_sha, f'opensuperficies-program-gtk-{arch}:0.1.0', arch)
        argv = command(root, recipe, arch)
        verify_base(runner, recipe['base_image'], recipe['base_image_id'])
        print(shlex.join(argv))
        return 0
    except (Refused, OSError, KeyError, TypeError, AttributeError) as exc:
        # Never print JSON contents, profile data, or arbitrary error paths.
        detail = str(exc) if isinstance(exc, Refused) else 'recipe_unavailable'
        print('REFUSED: ' + detail, file=sys.stderr)
        return 3


def main(argv=()):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arch', choices=APPROVAL_ARCH, default='arm64')
    return _print_build(APPROVAL, arch=parser.parse_args(argv).arch)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
