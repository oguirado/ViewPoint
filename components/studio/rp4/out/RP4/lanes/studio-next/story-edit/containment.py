#!/usr/bin/env python3
"""Read the shared scope witness against this lane's inherited niceness."""
import json
import subprocess
import sys

from story import ROOT, refusal


def main():
    retry = sys.argv[2:] or ['bash', 'build.sh']
    try:
        parent_niceness = int(sys.argv[1])
        cap_gib = 8
        if retry[0] == '--memory-max-gib':
            cap_gib = int(retry[1])
            retry = retry[2:]
        if cap_gib not in (8, 16):
            raise ValueError('unsupported scope memory cap')
        host = ROOT.parent / 'review-protocol' / 'rpr_host.py'
        result = subprocess.run([sys.executable, '-B', host, 'containment'],
                                check=True, capture_output=True)
        receipt = json.loads(result.stdout)
        receipt['target']['niceness'] = parent_niceness
        receipt['target']['memory_max'] = cap_gib << 30
        receipt['parent_niceness'] = parent_niceness
        receipt['target_provenance'] = ('RP4 lane limits and the inherited niceness required by SN-C-STORY')
        problems = [name for name, limit in receipt['target'].items() if receipt['seen'][name] != limit]
        if receipt['display_keys_set']:
            problems.append('display_set')
        receipt.update(problems=problems, contained=not problems)
        if problems:
            receipt.update(reason='containment_mismatch', retry_when='inside the inherited CPU scope',
                           next_command=retry)
        print(json.dumps(receipt, sort_keys=True))
        return 2 if problems else 0
    except (IndexError, KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
        refusal(str(exc), retry, 'when kernel containment readback is available')
        return 2


if __name__ == '__main__':
    sys.exit(main())
