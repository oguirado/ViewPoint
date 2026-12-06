#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Capture independent references with the accepted A5D calibration lane."""
import argparse
import json
import sys
import time

from common import BINDINGS, HERE, ROSTERS

AB = HERE.parent
sys.path.insert(0, str(AB / 'a5d'))
import reference as a5d  # This file runs as __main__.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('shot', choices=BINDINGS)
    args = parser.parse_args()
    shot_path, common = BINDINGS[args.shot], ROSTERS[args.shot]
    inherited = 3 if args.shot == 'reaction' else 0
    shot = a5d.M.read(shot_path)
    a5d.prior.SHOT_SHA = a5d.M.digest(shot_path)
    scene, audio = a5d.R.source(shot, a5d.prior.PILOT)
    full = range(shot['excerpt_frames'][0], shot['excerpt_frames'][1] + 1)
    root = HERE / 'runs' / 'references' / args.shot
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for index in range(inherited + 1, 6):
        target = root / f'{index:02d}' / 'cold'
        if (target / 'receipt.json').is_file():
            continue
        if target.parent.exists():
            target.parent.rename(root / f'incomplete-{index:02d}-{time.time_ns()}')
        frames = list(full if index == 1 else common)
        print(f'{args.shot} reference {index}: {frames[0]}–{frames[-1]}', flush=True)
        try:
            a5d.capture(target, shot, frames, scene, audio)
        except a5d.M.Hold as exc:
            (target / 'refusal.json').write_text(json.dumps({
                'reason': exc.code, 'detail': str(exc),
            }) + '\n')
            raise
        print(f'{args.shot} reference {index} sealed', flush=True)


if __name__ == '__main__':
    main()
