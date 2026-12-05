#!/usr/bin/env python3
"""Verify signed Debian inputs and write a deterministic, offline build context."""

import argparse
import hashlib
import io
import json
import lzma
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile


ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = 'docker/ng/guest/Dockerfile.builder'
KEYRING = 'debian-archive-keyring.gpg'
METADATA = ('InRelease', 'Release', 'Release.gpg', 'Packages.xz')
PACKAGE_FIELDS = {'Package': 'name', 'Version': 'version', 'Architecture': 'arch',
                  'Filename': 'path', 'Size': 'size', 'SHA256': 'sha256'}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_bytes(data, expected, label):
    require(hashlib.sha256(data).hexdigest() == expected, f'SHA-256 mismatch: {label}')


def read_pin(path, expected):
    require(path.is_file() and not path.is_symlink(), f'missing regular input: {path}')
    data = path.read_bytes()
    check_bytes(data, expected, path)
    return data


def verify_release(path, keyring, signers, release=None):
    command = ['gpgv', '--keyring', str(keyring), '--status-fd', '2']
    if release is None:
        command += ['--output', '-', str(path)]
    else:
        command += [str(path), str(release)]
    result = subprocess.run(command, capture_output=True, timeout=30)
    signatures = set()
    for line in result.stderr.splitlines():
        fields = line.decode(errors='replace').split()
        if fields[:2] == ['[GNUPG:]', 'VALIDSIG']:
            signatures.add((fields[2], fields[-1]))
    require(result.returncode == 0 and signatures == {tuple(pair) for pair in signers},
            f'archive signature or signer mismatch: {path}')
    return result.stdout


def snapshot_indexes(cache, snapshot, arch, suites):
    keyring = cache / KEYRING
    read_pin(keyring, snapshot['keyring_sha256'])
    indexes = {}
    for suite in sorted(suites):
        pin = snapshot['archives'][suite]
        paths = {name: cache / suite / name for name in METADATA}
        paths['Packages.xz'] = cache / suite / 'main' / f'binary-{arch}' / 'Packages.xz'
        if arch == 'arm64':
            try:
                paths['Packages.xz'].lstat()
            except FileNotFoundError:
                paths['Packages.xz'] = cache / suite / 'Packages.xz'
        data = {name: read_pin(path, pin['sha256'][name]) for name, path in paths.items()}
        clear_release = verify_release(paths['InRelease'], keyring, pin['signers'])
        require(clear_release == data['Release'], f'Release differs from InRelease: {suite}')
        verify_release(paths['Release.gpg'], keyring, pin['signers'], paths['Release'])

        release = clear_release.decode()
        require(f'Codename: {suite}' in release.splitlines(), f'wrong codename: {suite}')
        sha256 = release.split('\nSHA256:\n', 1)[1]
        entry = re.search(rf'^ ([a-f0-9]{{64}}) +([0-9]+) main/binary-{arch}/Packages\.xz$',
                          sha256, re.MULTILINE)
        require(entry is not None and int(entry[2]) == len(data['Packages.xz']),
                f'index missing from signed Release or wrong length: {suite}')
        check_bytes(data['Packages.xz'], entry[1], paths['Packages.xz'])
        indexes[suite] = data['Packages.xz']
    return indexes


def verify_package_rows(indexes, rows, arch):
    expected = {}
    names = set()
    for row in rows:
        path = PurePosixPath(row['path'])
        require(re.fullmatch(r'[a-z0-9][a-z0-9+.-]+', row['name']) is not None
                and re.fullmatch(r'[A-Za-z0-9.+:~_-]+', row['version']) is not None
                and row['arch'] in (arch, 'all') and path.parts[:1] == ('pool',)
                and '..' not in path.parts
                and re.fullmatch(r'[A-Za-z0-9.+~_-]+\.deb', path.name) is not None,
                'invalid Debian package pin')
        key = (row['suite'], row['name'], row['version'], row['arch'])
        require(row['name'] not in names, f'duplicate package pin: {row["name"]}')
        names.add(row['name'])
        expected[key] = row
    require(bool(expected), 'empty package set')
    for suite, index in indexes.items():
        with lzma.open(io.BytesIO(index), 'rt', encoding='utf-8') as source:
            fields = {}
            for line in source:
                if line == '\n':
                    key = (suite, fields.get('name'), fields.get('version'), fields.get('arch'))
                    if key in expected:
                        fields.update(suite=suite, size=int(fields['size']))
                        require(expected.pop(key) == fields, f'package differs from signed index: {key[1]}')
                    fields = {}
                elif not line.startswith((' ', '\t')):
                    name, _, value = line.partition(': ')
                    if name in PACKAGE_FIELDS:
                        fields[PACKAGE_FIELDS[name]] = value.rstrip('\n')
    require(not expected, f'packages missing from signed indexes: {list(expected)}')


def verify_packages(cache, rows):
    names = set()
    for row in rows:
        path = cache / row['suite'] / row['path']
        require(path.name not in names, f'duplicate archive basename: {path.name}')
        names.add(path.name)
        data = read_pin(path, row['sha256'])
        require(len(data) == row['size'], f'package size mismatch: {path.name}')
        yield path.name, data


def put(archive, name, data):
    entry = tarfile.TarInfo(name)
    entry.size = len(data)
    entry.mode = 0o644
    archive.addfile(entry, io.BytesIO(data))


def write_context(output, dockerfile, recipe, cache):
    # The caller redirects to a private cache file and uses it only on success.
    with tarfile.open(fileobj=output, mode='w|', format=tarfile.USTAR_FORMAT) as archive:
        put(archive, 'Dockerfile', dockerfile)
        rows = recipe['packages']
        sums = ''.join(f"{row['sha256']}  {PurePosixPath(row['path']).name}\n" for row in rows)
        versions = ''.join(f"{row['name']} {row['version']}\n" for row in rows)
        status = f"{recipe['base']['dpkg_status_sha256']}  /var/lib/dpkg/status\n"
        put(archive, 'packages/SHA256SUMS', sums.encode())
        put(archive, 'packages/versions', versions.encode())
        put(archive, 'packages/base-status.sha256', status.encode())
        for name, data in verify_packages(cache, rows):
            put(archive, 'packages/' + name, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arch', required=True, choices=('arm64', 'amd64'))
    parser.add_argument('--cache', required=True, type=Path)
    parser.add_argument('operation', choices=('check', 'context', 'check-program'))
    args = parser.parse_args()
    arch = args.arch
    cache = args.cache.resolve()
    try:
        recipe_path = ROOT / f'docker/ng/guest/recipe.{arch}.json'
        recipe_bytes = recipe_path.read_bytes()
        recipe = json.loads(recipe_bytes)
        require(recipe['schema'] == 'opensuperficies.guest-builder-recipe/v1'
                and recipe['image'] == 'srf-guest-builder:latest'
                and recipe['platform'] == f'linux/{arch}', 'wrong guest builder recipe')
        require(set(recipe['files']) == {DOCKERFILE, 'scripts/vm/guest_builder.py'},
                'wrong guest builder input set')
        dockerfile = read_pin(ROOT / DOCKERFILE, recipe['files'][DOCKERFILE])
        for path, digest in recipe['files'].items():
            if path != DOCKERFILE:
                read_pin(ROOT / path, digest)
        if args.operation == 'check-program':
            name = 'recipe.json' if arch == 'arm64' else f'recipe.{arch}.json'
            program = json.loads((ROOT / 'docker/program' / name).read_bytes())
            require(program['guest_snapshot_recipe_sha256'] == hashlib.sha256(recipe_bytes).hexdigest()
                    and program['snapshot_timestamp'] == recipe['snapshot']['timestamp'],
                    'GTK snapshot recipe mismatch')
            rows = program['package_archives']
            require({row['name']: row['version'] for row in rows} == program['package_pins'],
                    'GTK package versions and archives differ')
            suites = {row['suite'] for row in rows}
        else:
            rows = recipe['packages']
            suites = recipe['snapshot']['archives']
        indexes = snapshot_indexes(cache, recipe['snapshot'], arch, suites)
        verify_package_rows(indexes, rows, arch)
        if args.operation == 'context':
            write_context(sys.stdout.buffer, dockerfile, recipe, cache)
        elif args.operation == 'check-program':
            print(f'GTK_SNAPSHOT_OK {arch} {len(rows)} signed package digests')
        else:
            for _ in verify_packages(cache, rows):
                pass
            print(f'GUEST_BUILDER_INPUTS_OK {arch} {len(rows)} packages '
                  f'{sum(row["size"] for row in rows)} bytes')
    except (OSError, ValueError, IndexError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f'REFUSED: {error}', file=sys.stderr)
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
