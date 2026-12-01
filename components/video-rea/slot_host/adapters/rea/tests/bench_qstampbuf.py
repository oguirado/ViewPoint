# SPDX-License-Identifier: AGPL-3.0-only
"""Measure Q1 capture cost with identical short case checks in all arms."""

from contextlib import ExitStack
import json
from pathlib import Path
from statistics import median
from subprocess import check_output
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from types import ModuleType

from slot_host.adapters.rea import adapter_gate as buffered


BASE = '661c41ef1828edcbe623d95728af890913c15c86'
SOURCE = 'components/video-rea/slot_host/adapters/rea/adapter_gate.py'
BLOCKS = 64
ARMS = (('pinned', False), ('pinned', True), ('buffered', False), ('buffered', True))


def load_pinned():
    pinned = ModuleType('pinned_adapter_gate')
    pinned.__file__ = buffered.__file__
    source = check_output(['git', 'show', f'{BASE}:{SOURCE}'], cwd=buffered.PACKAGE)
    exec(compile(source, f'{BASE}:{SOURCE}', 'exec'), vars(pinned))
    return pinned


def prepare_kit(module):
    kit = module.OfflineKit()

    def check_case(test_id, polarity, nominal, _observe, _schema):
        case = kit.cases[test_id, polarity]
        return {'passed': ((case['test_id'], case['case']) == (test_id, polarity)
                           and nominal is kit.cases[test_id, 'nominal']['fixture'])}

    # Keep the real case-loop instrumentation and fixture identities. Short
    # identical checks keep the stamp cost visible above verifier noise.
    kit._run_case = check_case
    return kit


def sample(module, kit, enabled, path):
    start = perf_counter_ns()
    with ExitStack() as resources:
        kit.stamps = None
        if enabled:
            sink = path
            if module is not buffered:
                sink = resources.enter_context(path.open('a', encoding='utf-8'))
            kit.stamps = module.OuterVerifyStamps(sink)
        begin_window = perf_counter_ns()
        result = kit.gate()
        end_window = perf_counter_ns()
        if enabled and module is buffered:
            kit.stamps.flush()
    end = perf_counter_ns()
    if (not result['passed'] or path.exists() != enabled or
            (enabled and len(path.read_bytes().splitlines()) != 4 * len(module.oracle.CASE_IDS))):
        raise RuntimeError('benchmark fixture verdict or stage coverage differed')
    return end_window - begin_window, end - start


def report(blocks, variant, index):
    off = [block[variant, False][index] for block in blocks]
    on = [block[variant, True][index] for block in blocks]
    return {'stamp_off_ns': median(off), 'stamp_on_ns': median(on),
            'paired_overhead_ns': median(b - a for a, b in zip(off, on, strict=True)),
            'paired_overhead_pct': median(100 * (b - a) / a for a, b in zip(off, on, strict=True))}


def main():
    modules = {'pinned': load_pinned(), 'buffered': buffered}
    kits = {variant: prepare_kit(module) for variant, module in modules.items()}
    blocks = []
    with TemporaryDirectory(dir=buffered.PACKAGE) as directory:
        root = Path(directory)
        for block_id in range(-4, BLOCKS):
            # Rotate and reverse so each arm has equal slot and order exposure.
            offset = block_id % len(ARMS)
            order = ARMS if (block_id // len(ARMS)) % 2 == 0 else ARMS[::-1]
            block = {}
            for variant, enabled in order[offset:] + order[:offset]:
                path = root / f'{block_id}-{variant}-{enabled}.jsonl'
                block[variant, enabled] = sample(modules[variant], kits[variant], enabled, path)
            if block_id >= 0:
                blocks.append(block)
    result = {'blocks': len(blocks), 'base': BASE}
    for index, endpoint in enumerate(('gate_window', 'including_flush')):
        result[endpoint] = {variant: report(blocks, variant, index) for variant in modules}
    print(json.dumps(result, indent=2))
    window = result['gate_window']
    return int(window['buffered']['paired_overhead_ns'] >= window['pinned']['paired_overhead_ns'])


if __name__ == '__main__':
    raise SystemExit(main())
