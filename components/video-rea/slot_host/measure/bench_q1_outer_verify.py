# SPDX-License-Identifier: AGPL-3.0-only
"""Report local Q1 stamp medians for the admit-and-project nominal case."""

import argparse
from io import StringIO
import json
from pathlib import Path
from statistics import median
import sys


CASE = 'admit-and-project'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkout', type=Path, default=Path(__file__).resolve().parents[4],
                        help='Repository checkout to benchmark, including the pinned reference.')
    parser.add_argument('--samples', type=int, default=41)
    parser.add_argument('--warmups', type=int, default=5)
    args = parser.parse_args()
    if args.samples < 1 or args.warmups < 0:
        parser.error('samples must be positive and warmups must be nonnegative')

    checkout = args.checkout.resolve(strict=True)
    component = checkout / 'components' / 'video-rea'
    if not (component / 'slot_host' / 'adapters' / 'rea' / 'adapter_gate.py').is_file():
        parser.error(f'Q1 adapter gate missing under {component}')
    sys.path.insert(0, str(component))
    from slot_host.adapters.rea.adapter_gate import OfflineKit, OuterVerifyStamps

    stream = StringIO()
    kit = OfflineKit(stamps=OuterVerifyStamps(stream))
    durations = []
    for sample in range(args.warmups + args.samples):
        stream.seek(0)
        stream.truncate()
        kit.run(CASE)
        outer = [row for row in map(json.loads, stream.getvalue().splitlines())
                 if row['stage'] in ('outer_verify_begin', 'outer_verify_end')]
        begin, end, _, _ = outer
        if (begin['stage'], end['stage']) != ('outer_verify_begin', 'outer_verify_end'):
            raise ValueError('unexpected Q1 stage order')
        if begin['join_id'] != end['join_id'] or not begin['join_id'].endswith(f':{CASE}:nominal'):
            raise ValueError('Q1 nominal stamps do not pair')
        duration = end['end_ns'] - begin['start_ns']
        if duration <= 0:
            raise ValueError('Q1 monotonic clock did not advance')
        if sample >= args.warmups:
            durations.append(duration)

    print(json.dumps({'checkout': str(checkout), 'case': f'{CASE}:nominal', 'samples': args.samples,
                      'warmups': args.warmups, 'durations_ns': durations, 'median_ns': median(durations),
                      'label': 'local fixture'},
                     sort_keys=True))


if __name__ == '__main__':
    main()
