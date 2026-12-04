#!/usr/bin/env python3
"""Verify the sealed B5 guest payload and the offline direct-QEMU profile pin."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
OS_ROOT = ROOT / 'components/OpenSuperficies'
LAYER = OS_ROOT / 'docker/vm-agent-layer'
sys.path.insert(0, str(OS_ROOT / 'scripts/vm'))
from test_guest import check_root_disk

INIT_SHA = 'f6008974a0a8572a5df37a8c79ca8f3fce57d10480c74e28c91125e50701482e'


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def checked(args, **kwargs):
    return subprocess.run(args, check=True, timeout=120, **kwargs)


def verify_guest(guest):
    disk = guest / 'root.raw'
    manifest = guest / 'MANIFEST.sha256'
    for path in (disk, manifest, guest / 'Image'):
        if not path.is_file() or path.is_symlink():
            raise ValueError(f'guest leaf unavailable: {path.name}')
    if manifest.read_bytes() != (LAYER / 'MANIFEST.sha256').read_bytes():
        raise ValueError('guest manifest differs from the sealed layer')
    checked(['sha256sum', '--strict', '-c', manifest.name], cwd=guest)
    size = check_root_disk(disk)
    if size != 3 * 1024**3:
        raise ValueError('unexpected root partition size')
    checked(['sfdisk', '--verify', str(disk)])
    with tempfile.TemporaryDirectory(prefix='b5-agent-layer-check.') as directory:
        work = Path(directory)
        checked(['dd', f'if={disk}', 'of=root.ext4', 'iflag=skip_bytes,count_bytes',
                 'skip=1048576', f'count={size}', 'conv=sparse', 'status=none'], cwd=work)
        checked(['e2fsck', '-fn', 'root.ext4'], cwd=work)
        agent = '/usr/local/bin/srf-guest-agent'
        info = checked(['debugfs', '-R', f'stat {agent}', 'root.ext4'], cwd=work,
                       capture_output=True, text=True, env={'PATH': '/usr/sbin:/usr/bin', 'LC_ALL': 'C'})
        if ('Type: regular    Mode:  0755' not in info.stdout
                or not re.search(r'User:\s+0\s+Group:\s+0\b', info.stdout)):
            raise ValueError('guest agent is not a root-owned executable')
        checked(['debugfs', '-R', f'dump {agent} srf-guest-agent', 'root.ext4'], cwd=work)
        checked(['sha256sum', '--strict', '-c', str(LAYER / 'AGENT.sha256')], cwd=work)
        for source in ('/init', '/sbin/srf-guest-init'):
            checked(['debugfs', '-R', f'dump {source} init', 'root.ext4'], cwd=work)
            if digest(work / 'init') != INIT_SHA:
                raise ValueError(f'changed guest init: {source}')
    return {path.name: digest(path) for path in (disk, manifest, guest / 'Image')}


def check_profile_pin(measured, image_id, closure_sha, profile_sha):
    if (measured['image_id'], measured['closure_manifest_sha256']) != (image_id, closure_sha):
        raise ValueError('profile measurement uses a different image or closure')
    if (measured['baseline_profile_jcs_sha256'], measured['candidate_profile_jcs_sha256']) != (
        profile_sha, profile_sha,
    ):
        raise ValueError('profile does not match the measured and approved JCS pin')


def verify_closure(args):
    sys.path.insert(0, str(ROOT / 'daemon-adapter/internal/headless'))
    import qemu_desk_launch as launch

    setup = launch.decode(args.setup.read_bytes())
    pin = setup['vm_closure']['manifest_sha256']
    if (setup['vm_image'] != args.image_id
            or Path(setup['vm_closure']['path']).resolve() != args.closure):
        raise ValueError('private setup pins a different image or closure')
    launch.verify_vm_closure(args.closure, expected_image_id=args.image_id, expected_manifest_sha256=pin)
    guest = verify_guest(args.closure / 'guest')
    measured = launch.measure_notepad_vm_profile(
        profile_path=args.profile, guardian_path=args.guardian, setup_path=args.setup,
    )
    check_profile_pin(measured, args.image_id, pin, args.profile_sha256)
    return {
        'image_id': args.image_id, 'closure_manifest_sha256': pin, 'guest': guest,
        'profile_jcs_sha256': args.profile_sha256, 'runtime_sha256': measured['runtime_sha256'],
        'config_sha256': measured['config_sha256'],
    }


class LayerPins(unittest.TestCase):
    def test_profile_pin_rejects_stale_profile_and_foreign_closure(self):
        image_id = 'sha256:' + 'a' * 64
        closure_sha = 'b' * 64
        profile_sha = 'c' * 64
        measured = {
            'image_id': image_id, 'closure_manifest_sha256': closure_sha,
            'baseline_profile_jcs_sha256': profile_sha, 'candidate_profile_jcs_sha256': profile_sha,
        }
        check_profile_pin(measured, image_id, closure_sha, profile_sha)
        with self.assertRaisesRegex(ValueError, 'JCS pin'):
            check_profile_pin(dict(measured, baseline_profile_jcs_sha256='d' * 64),
                              image_id, closure_sha, profile_sha)
        with self.assertRaisesRegex(ValueError, 'different image or closure'):
            check_profile_pin(measured, image_id, 'e' * 64, profile_sha)

    def test_guest_rejects_old_manifest(self):
        with tempfile.TemporaryDirectory(prefix='b5-agent-layer-negative.') as directory:
            guest = Path(directory)
            (guest / 'Image').touch()
            (guest / 'root.raw').touch()
            base_manifest = (LAYER / 'BASE.sha256').read_bytes().splitlines(keepends=True)
            (guest / 'MANIFEST.sha256').write_bytes(b''.join(base_manifest[:2]))
            with self.assertRaisesRegex(ValueError, 'manifest differs'):
                verify_guest(guest)

    def test_seal_pins_build_files_and_manifest(self):
        recipe = json.loads((LAYER / 'recipe.json').read_text())
        self.assertEqual(recipe['platform'], 'linux/arm64')
        for name, sha in recipe['files'].items():
            if name == 'docker/vm-agent-layer/srf-guest-agent':
                self.assertEqual(sha, (LAYER / 'AGENT.sha256').read_text().split()[0])
            else:
                self.assertEqual(digest(OS_ROOT / name), sha, name)
        dockerfile = (LAYER / 'Dockerfile').read_text()
        image = recipe['base_image'].removeprefix('sha256:')
        self.assertEqual([line for line in dockerfile.splitlines() if line.startswith('FROM ')],
                         [f'FROM {image} AS patch', f'FROM {image}'])
        self.assertTrue(dockerfile.rstrip().endswith(
            'COPY --from=patch /out/root.raw /out/MANIFEST.sha256 /usr/local/share/srf-vm/'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--guest-dir', type=Path)
    mode.add_argument('--closure', type=Path)
    parser.add_argument('--image-id')
    parser.add_argument('--setup', type=Path)
    parser.add_argument('--profile', type=Path)
    parser.add_argument('--guardian', type=Path)
    parser.add_argument('--profile-sha256')
    args = parser.parse_args()
    if args.closure:
        if (not all((args.setup, args.profile, args.guardian))
                or not re.fullmatch(r'sha256:[0-9a-f]{64}', args.image_id or '')
                or not re.fullmatch(r'[0-9a-f]{64}', args.profile_sha256 or '')):
            parser.error('closure verification requires image ID, setup, profile, guardian and profile SHA-256')
        args.closure = args.closure.resolve(strict=True)
        result = verify_closure(args)
    else:
        result = verify_guest(args.guest_dir.resolve(strict=True))
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    if '--closure' in sys.argv or '--guest-dir' in sys.argv:
        main()
    else:
        unittest.main()
