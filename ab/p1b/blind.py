# SPDX-License-Identifier: AGPL-3.0-only
"""Stage neutral, fixed-bitrate excerpts and run the pinned offline REA quick CLI."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import site
import stat
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from common import Hold, REA_COMMIT, ROOT, RUNS
from common import digest, frames_for, pin, pinned, read, require, write

BLIND = RUNS / 'delivery'
LEGACY_KEY = RUNS / 'private' / 'mapping.json'
STATE = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state')
KEY = STATE / 'vp3d-prodgpu-p1b' / 'mapping.json'
SOURCE = (Path.home() / 'Documentos/publish/rf-night-1125')
CHECKOUT = RUNS / 'rea-source'
TREES = ('components/video-rea/review', 'components/video-rea/source', 'components/video-rea/video_rea',
         'components/video-rea/contracts', 'components/vision-engine', 'components/vision-sdk')
REA = CHECKOUT / 'components/video-rea/review/kinds/rea'
LABELS = ('A.mp4', 'B.mp4')
BITRATE = 24_000_000
CROP = [0, 0, 1920, 1080]
MEDIA = ['/usr/bin/ffmpeg', '-hide_banner', '-nostdin', '-v', 'error', '-xerror']
ORDINALS = [1, len(frames_for('fast'))]


def run(argv, **kwargs):
    return subprocess.run(argv, check=True, capture_output=True, **kwargs).stdout


def verify_rea_source(checkout=CHECKOUT):
    manifest = run(['git', 'ls-tree', '-rz', REA_COMMIT, '--', *TREES], cwd=SOURCE)
    files = set()
    for row in manifest.split(b'\0'):
        if not row:
            continue
        descriptor, name = row.decode().split('\t', 1)
        mode, kind, expected = descriptor.split()
        entry = checkout / name
        require(mode in ('100644', '100755') and kind == 'blob' and not entry.is_symlink(),
                'HOLD_REA_UNAVAILABLE', 'unsupported pinned REA entry')
        data = entry.read_bytes()
        got = hashlib.sha1(f'blob {len(data)}\0'.encode() + data, usedforsecurity=False).hexdigest()
        require(got == expected, 'HOLD_REA_UNAVAILABLE', f'changed REA source {name}')
        files.add(entry)
    launcher = checkout / REA.relative_to(CHECKOUT)
    require(launcher in files and {entry for entry in checkout.rglob('*') if entry.is_file()} == files,
            'HOLD_REA_UNAVAILABLE', 'REA source file roster')
    return {'commit': REA_COMMIT, 'launcher': pin(launcher), 'manifest_sha256': hashlib.sha256(manifest).hexdigest()}


def prepare_rea_source():
    if not CHECKOUT.exists():
        with TemporaryDirectory(prefix='rea-release-', dir=RUNS) as tmp:
            staging = Path(tmp) / 'source'
            staging.mkdir()
            archive = run(['git', 'archive', REA_COMMIT, *TREES], cwd=SOURCE)
            with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
                bundle.extractall(staging, filter='data')
            verify_rea_source(staging)
            staging.rename(CHECKOUT)
    return verify_rea_source()


def probe_clip(path, *, count):
    output = run(['/usr/bin/ffprobe', '-v', 'error', '-show_format', '-show_streams',
                  '-show_chapters', '-of', 'json', str(path)])
    record = json.loads(output)
    require(len(record['streams']) == 2 and not record['chapters']
            and record['format'].get('tags', {}).keys() <= {'major_brand', 'minor_version', 'compatible_brands'},
            'HOLD_LABEL_EXPOSED', 'extra stream, chapter or container metadata')
    video, audio = record['streams']
    require(video['codec_type'] == 'video' and audio['codec_type'] == 'audio'
            and video['codec_name'] == 'h264' and audio['codec_name'] == 'aac'
            and [video['width'], video['height']] == CROP[2:] and video['avg_frame_rate'] == '24/1'
            and int(video['nb_frames']) == count and video['pix_fmt'] == 'yuv420p'
            and all(video[field] == 'bt709' for field in ('color_space', 'color_transfer', 'color_primaries'))
            and video['color_range'] == 'tv', 'HOLD_PAIR', 'blind clip media or cadence')
    for stream, handler in ((video, 'VideoHandler'), (audio, 'SoundHandler')):
        allowed = {'language': 'und', 'handler_name': handler, 'vendor_id': '[0][0][0][0]'}
        if stream is video:
            allowed['encoder'] = 'Lavc libx264'
        require(all(allowed.get(key) == value for key, value in stream.get('tags', {}).items()),
                'HOLD_LABEL_EXPOSED', 'stream metadata differs from neutral format')
    audio_digest = run([*MEDIA, '-i', str(path), '-map', '0:a:0', '-c:a', 'pcm_s16le', '-f', 'hash', '-hash',
                        'sha256', '-']).decode().strip()
    return {'sha256': digest(path), 'bitrate': int(video['bit_rate']), 'bytes': path.stat().st_size,
            'audio_digest': audio_digest}


def equal_bitrate(rows):
    for key in ('bitrate', 'bytes'):
        first, second = sorted(row[key] for row in rows)
        require(first > 0 and second / first - 1 <= 0.02, 'HOLD_LABEL_EXPOSED', f'{key} differs by more than 2%')


def stage_clip(source, audio, target, bitrate=BITRATE):
    run([*MEDIA, '-threads', '2', '-i', str(source), '-threads', '2', '-i', str(audio), '-map', '0:v:0',
         '-map', '1:a:0', '-map_metadata', '-1', '-map_chapters', '-1', '-bitexact', '-metadata', 'encoder=',
         '-metadata:s:v:0', 'encoder=', '-c:v', 'libx264', '-threads:v', '1', '-preset', 'fast', '-tune', 'zerolatency',
         '-b:v', str(bitrate), '-minrate', str(bitrate), '-maxrate', str(bitrate), '-bufsize', str(bitrate // 24),
         '-x264-params', 'nal-hrd=cbr:filler=1:force-cfr=1:vbv-init=1', '-pix_fmt', 'yuv420p',
         '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv',
         '-c:a', 'copy', '-movflags', '+faststart', str(target)])
    target.chmod(0o600)


def verify_files(pair):
    require(pair.is_dir() and not pair.is_symlink() and {path.name for path in pair.iterdir()} == set(LABELS),
            'HOLD_LABEL_EXPOSED', 'neutral pair layout')
    paths = [pair / label for label in LABELS]
    require(all(path.is_file() and not path.is_symlink() for path in paths),
            'HOLD_LABEL_EXPOSED', 'nonregular blind file')
    rows = [probe_clip(path, count=ORDINALS[-1]) for path in paths]
    equal_bitrate(rows)
    require(rows[0]['audio_digest'] == rows[1]['audio_digest'], 'HOLD_LABEL_EXPOSED', 'different audio')
    require(rows[0]['sha256'] != rows[1]['sha256'], 'HOLD_PAIR', 'duplicate blind clips')
    return rows


def question(path):
    if not path.exists():
        write(path, {'schema': 'rea.review.pair.questions.v1', 'questions': [{
            'id': 'readability', 'kind': 'visible_difference', 'excerpt': ORDINALS, 'crop': CROP,
            'speed': [1, 1], 'text': 'Which clip makes the movement easier to read?',
        }]})


def quick_verify(output, hashes):
    record = read(output)
    req, pixel = record['receipt']['request'], record['pixel_screen']
    require(req['input_sha256'] == hashes == [row['sha256'] for row in record['inputs']]
            and req['frames'] == ORDINALS and req['crop'] == CROP and req['speed'] == [1, 1] and req['audio'] == 'on'
            and pixel['frame_count'] == ORDINALS[-1] and pixel['crop'] == CROP
            and [frame['ordinal'] for frame in pixel['frames']] == list(range(1, ORDINALS[-1] + 1))
            and record['rc'] == 3 and record['verdict'] == 'incomplete' and len(record['results']) == 1
            and record['results'][0]['verdict'] == 'unknown' and record['results'][0]['reason'] == 'full_required',
            'HOLD_REA', 'REA quick request, pixel evidence, or disposition')


def quick_argv(pair, output, questions):
    script = ('exec unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child -- '
              'env AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 "$@" 9</proc')
    return ['/bin/bash', '-c', script, 'rea-quick', str(REA), 'review', '--media', str(pair / LABELS[0]),
            '--compare-to', str(pair / LABELS[1]), '--frames', f'{ORDINALS[0]}-{ORDINALS[1]}',
            '--crop', ','.join(map(str, CROP)), '--speed', '1/1', '--audio', 'on', '--questions', str(questions),
            '--level', 'quick', '--out', str(output)]


def quick(pair, output, questions):
    argv = quick_argv(pair, output, questions)
    with TemporaryDirectory(prefix='rea-home-', dir=RUNS) as tmp:
        env = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C.UTF-8', 'HOME': tmp, 'TMPDIR': tmp,
               'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1', 'PYTHONPATH': site.getusersitepackages(),
               'REA_VISDIFF_LIVE': '0', 'OPENBLAS_NUM_THREADS': '1'}
        result = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=300, check=False)
    output.with_suffix('.log').write_bytes(result.stdout + result.stderr)
    require(result.returncode == 3 and output.is_file(), 'HOLD_REA_UNAVAILABLE', f'offline quick rc {result.returncode}')
    return argv


def key_directory(create=False):
    require(KEY.is_absolute() and not KEY.resolve().is_relative_to(ROOT),
            'HOLD_LABEL_EXPOSED', 'blind key must be outside the worktree')
    if create:
        KEY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(KEY.parent.is_dir() and not KEY.parent.is_symlink()
            and KEY.parent.stat().st_uid == os.getuid() and stat.S_IMODE(KEY.parent.stat().st_mode) == 0o700,
            'HOLD_LABEL_EXPOSED', 'blind key directory must be owner-only')


def private_key(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
            and stat.S_IMODE(path.stat().st_mode) == 0o600,
            'HOLD_LABEL_EXPOSED', 'blind key must be a regular owner-only file')


def verify_key():
    key_directory()
    private_key(KEY)
    require(not LEGACY_KEY.exists() and not LEGACY_KEY.is_symlink(),
            'HOLD_LABEL_EXPOSED', 'legacy in-worktree blind key still exists')
    return read(KEY)


def migrate_key():
    expected = read(RUNS / 'blind.json')['key_sha256']
    if LEGACY_KEY.exists() or LEGACY_KEY.is_symlink():
        private_key(LEGACY_KEY)
        require(digest(LEGACY_KEY) == expected, 'HOLD_PAIR', 'legacy key digest mismatch')
        key_directory(create=True)
        if not KEY.exists() and not KEY.is_symlink():
            with TemporaryDirectory(prefix='key-transfer-', dir=KEY.parent) as temp:
                candidate = Path(temp) / KEY.name
                with os.fdopen(os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as output:
                    output.write(LEGACY_KEY.read_bytes())
                    output.flush()
                    os.fsync(output.fileno())
                os.link(candidate, KEY)
        private_key(KEY)
        require(digest(KEY) == expected, 'HOLD_PAIR', 'external key digest mismatch')
        LEGACY_KEY.unlink()
    verify_key()
    require(digest(KEY) == expected, 'HOLD_PAIR', 'external key digest mismatch')


def expected_operands(prereg):
    directory = RUNS / 'candidates' / 'fast'
    final = directory / 'final/warm/take.mp4'
    return [[final, pinned(prereg['shots']['fast']['full_reference'])], [final, directory / 'preview/warm/take.mp4']]


def verify_staging(clips, sources, audio):
    # Reproduce the checked encode from each sealed source without displaying media
    # or reporting which arm it supplies. Byte equality binds the color and cadence.
    with TemporaryDirectory(prefix='staging-replay-', dir=RUNS) as temp:
        for label, clip, source in zip(LABELS, clips, sources, strict=True):
            target = Path(temp) / label
            try:
                stage_clip(source, audio, target)
            except subprocess.CalledProcessError:
                raise Hold('HOLD_PAIR', 'blind staging replay failed') from None
            require(digest(target) == clip['sha256'], 'HOLD_PAIR', 'blind clip differs from its source replay')


def stage_pairs(inputs):
    pairs = list(inputs)
    secrets.SystemRandom().shuffle(pairs)
    key_directory(create=True)
    BLIND.mkdir(mode=0o700)
    mapping = {}
    for index, operands in enumerate(pairs, start=1):
        pair = BLIND / str(index)
        pair.mkdir(mode=0o700)
        shuffled = list(operands)
        secrets.SystemRandom().shuffle(shuffled)
        for label, media in zip(LABELS, shuffled, strict=True):
            stage_clip(media, operands[0], pair / label)
        rows = verify_files(pair)
        mapping[pair.name] = {label: {'source': pin(media), 'output_sha256': row['sha256']}
                              for label, media, row in zip(LABELS, shuffled, rows, strict=True)}
    write(KEY, {'schema': 'vp3d.p1b-private-key/v1', 'nonce': secrets.token_hex(32), 'mapping': mapping})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--preflight', action='store_true')
    action.add_argument('--migrate-key', action='store_true')
    args = parser.parse_args()
    if args.migrate_key:
        migrate_key()
        return
    source = prepare_rea_source()
    if args.preflight:
        with TemporaryDirectory(prefix='quick-fixture-', dir=RUNS) as tmp:
            folder = Path(tmp)
            build_fixture(folder, BITRATE)
            setup = folder / 'questions.json'
            question(setup)
            result = folder / 'receipt.json'
            quick(folder, result, setup)
            quick_verify(result, [digest(folder / name) for name in LABELS])
            write(RUNS / 'rea-preflight.json', {'source': source, 'rc': 3, 'result': read(result)})
        return
    prereg = read(ROOT / 'ab/p1b/prereg.json')
    inputs = expected_operands(prereg)
    for sequence in inputs:
        for movie in sequence:
            require(movie.is_file(), 'HOLD_PAIR', 'blind source missing')
    if not KEY.is_file():
        require(not LEGACY_KEY.exists() and not LEGACY_KEY.is_symlink(),
                'HOLD_LABEL_EXPOSED', 'migrate the existing key before restaging')
        stage_pairs(inputs)
    mapping = verify_key()['mapping']
    output = RUNS / 'rea'
    output.mkdir(mode=0o700, exist_ok=True)
    setup = output / 'questions.json'
    question(setup)
    pairs = {}
    failures = []
    for identifier in sorted(mapping):
        pair = BLIND / identifier
        rows = verify_files(pair)
        result = output / f'{identifier}.json'
        try:
            argv = quick_argv(pair, result, setup) if result.is_file() else quick(pair, result, setup)
            quick_verify(result, [row['sha256'] for row in rows])
        except Hold as exc:
            failures.append(f'{identifier}: {exc}')
            continue
        pairs[identifier] = {'clips': rows, 'rea': pin(result), 'argv': argv, 'status': 'PENDING_OPERATOR_BLIND'}
    require(not failures, 'HOLD_REA_UNAVAILABLE', '; '.join(failures))
    write(RUNS / 'blind.json', {'source': source, 'pairs': pairs, 'question': pin(setup), 'bitrate_target': BITRATE,
                              'source_frames': frames_for('fast'), 'key_sha256': digest(KEY)})


def build_fixture(folder, bitrate):
    for color, name, rate in (('white', 'A.mp4', BITRATE), ('gray', 'B.mp4', bitrate)):
        raw = folder / f'{color}.mp4'
        run([*MEDIA, '-f', 'lavfi', '-i', f'color={color}:s=1920x1080:r=24', '-f', 'lavfi', '-i',
             'anullsrc=r=48000:cl=stereo', '-t', f'{ORDINALS[-1] / 24:.10f}', '-c:v', 'libx264',
             '-threads:v', '4', '-c:a', 'aac', str(raw)])
        stage_clip(raw, raw, folder / name, rate)


if __name__ == '__main__':
    main()
