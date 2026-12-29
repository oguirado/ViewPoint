#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Verify a pinned movie to EOF and tile twelve exact zero-based frame indexes."""

from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qualify import HarnessParser, pin, save  # noqa: E402


def make_sheet(args):
    movie = pin(args.movie)
    if movie['sha256'] != args.sha256:
        raise ValueError('movie_sha256_mismatch')
    if len(args.indexes) != 12 or args.indexes != sorted(set(args.indexes)) or not (
            0 <= args.indexes[0] and args.indexes[-1] < args.frame_count):
        raise ValueError('contact_index_roster_invalid')
    if args.frame_count < 12 or args.fps <= 0 or min(args.raster) <= 0:
        raise ValueError('movie_profile_invalid')
    env = {**os.environ, 'LC_ALL': 'C.UTF-8', 'LANG': 'C.UTF-8', 'TZ': 'UTC'}
    for key in ('DISPLAY', 'WAYLAND_DISPLAY', 'XAUTHORITY'):
        env.pop(key, None)
    commands = []

    def invoke(argv):
        done = subprocess.run(argv, env=env, capture_output=True, check=False, timeout=180)
        commands.append({'argv': argv, 'rc': done.returncode})
        if done.returncode or done.stderr:
            raise ValueError('movie_readback_failed:' + done.stderr.decode(errors='replace')[-250:])
        return done.stdout

    report = json.loads(invoke([
        'ffprobe', '-v', 'error', '-threads', '2', '-select_streams', 'v:0', '-show_frames', '-show_streams',
        '-show_entries', 'stream=width,height,time_base,avg_frame_rate:frame=best_effort_timestamp',
        '-of', 'json', movie['path'],
    ]))
    stream, = report['streams']
    if [stream['width'], stream['height']] != args.raster or Fraction(stream['avg_frame_rate']) != args.fps:
        raise ValueError('movie_raster_or_rate_mismatch')
    step = Fraction(stream['time_base'])
    timestamps = [int(row['best_effort_timestamp']) * step for row in report['frames']]
    if timestamps != [index / args.fps for index in range(args.frame_count)]:
        raise ValueError('movie_native_pts_mismatch')
    # FFmpeg processes the entire input, even after the last selected index.
    width, height = 384, 216
    terms = '+'.join(f'eq(n\\,{index})' for index in args.indexes)
    raw = invoke([
        'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-hwaccel', 'none', '-threads', '2', '-i', movie['path'],
        '-map', '0:v:0', '-filter_threads', '2', '-vf',
        f'select={terms},scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2',
        '-fps_mode', 'passthrough', '-pix_fmt', 'rgb24', '-threads', '1', '-f', 'rawvideo', '-',
    ])
    frame_bytes = width * height * 3
    if len(raw) != frame_bytes * len(args.indexes) or pin(args.movie) != movie:
        raise ValueError('decoded_sample_roster_or_movie_changed')
    sheet = Image.new('RGB', (4 * (width + 8) + 8, 3 * (height + 26) + 8), '#1c1d20')
    draw = ImageDraw.Draw(sheet)
    samples = []
    for slot, index in enumerate(args.indexes):
        pixels = raw[slot * frame_bytes:(slot + 1) * frame_bytes]
        x, y = 8 + slot % 4 * (width + 8), 8 + slot // 4 * (height + 26)
        sheet.paste(Image.frombytes('RGB', (width, height), pixels), (x, y))
        draw.text((x, y + height + 4), f'Frame {index}    {float(index / args.fps):.3f} s', fill='white')
        samples.append({'index': index, 'rgb_sha256': hashlib.sha256(pixels).hexdigest()})
    with tempfile.NamedTemporaryFile(dir=args.out.parent, suffix='.png') as temp:
        sheet.save(temp.name, format='PNG')
        os.link(temp.name, args.out)
    return {'schema': 'rp4.hero.contact-sheet.v1', 'measurement_tag': '[MEASURED]', 'status': 'PASS',
            'movie': movie, 'raster': args.raster, 'fps': str(args.fps), 'decode_to_eof': True,
            'frame_count': len(timestamps), 'samples': samples, 'sheet': pin(args.out), 'commands': commands}


def main():
    parser = HarnessParser(description=__doc__)
    for option in ('movie', 'out', 'receipt'):
        parser.add_argument(f'--{option}', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--raster', nargs=2, type=int, default=[1920, 1080])
    parser.add_argument('--fps', type=Fraction, default=Fraction(24))
    parser.add_argument('--frame-count', type=int, default=288)
    parser.add_argument('--indexes', nargs='+', type=int, required=True)
    args = parser.parse_args()
    try:
        if args.out.resolve() == args.receipt.resolve() or args.out.exists() or args.receipt.exists():
            raise ValueError('sheet_or_receipt_output_not_fresh')
        if not args.receipt.parent.is_dir():
            raise ValueError('sheet_receipt_parent_ausente')
        save(args.receipt, make_sheet(args))
        print(json.dumps({'status': 'PASS', 'out': str(args.out), 'receipt': str(args.receipt)}))
        return 0
    except (OSError, TypeError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        print(json.dumps({'reason': str(error), 'retry_when': 'After supplying an intact pinned movie and fresh output paths.',
                          'next_command': [sys.executable, '-IB', str(Path(__file__).resolve()), *sys.argv[1:]]}))
        return 1 if str(error) in ('movie_raster_or_rate_mismatch', 'movie_native_pts_mismatch', 'movie_sha256_mismatch') else 2


if __name__ == '__main__':
    sys.exit(main())
