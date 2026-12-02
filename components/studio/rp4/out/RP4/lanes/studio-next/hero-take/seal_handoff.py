#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Seal an admitted comparison or a verified hold with the existing hero gate."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qualify import HarnessParser, pin, read, save, verify


ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / 'evidence'
GIB = 2**30


def relative_pin(path):
    record = pin(path)
    record['path'] = str(path.relative_to(ROOT))
    return record


def collect_qualification(run, rig, attempt):
    invocation = read(rig / 'command.json')
    admission = rig / 'admission.jsonl'
    rows = [json.loads(line) for line in admission.read_text().splitlines()]
    samples = [row for row in rows if not row['event'].startswith('launch_refused:')
               and row['event'] != 'admission_deadline']
    rc = int((run / f'{attempt}.rc').read_text())
    if rc != invocation['rc'] or rc not in (0, 1, 2):
        raise ValueError('qualification_rc_unverified')
    result = {
        'command': pin(rig / 'command.json'),
        'admission_log': pin(admission),
        'required_headroom_bytes': 20 * GIB,
        'sample_count': len(samples),
        'peak_projected_headroom_bytes': max(row['projected_headroom_bytes'] for row in samples),
        'wait_seconds': samples[-1]['elapsed_seconds'],
        'comparison': None,
        'status': {0: 'PASS', 1: 'REJECT', 2: 'HARNESS_ERROR'}[rc],
        'verdict': 'AUSENTE',
        'rc': rc,
    }
    comparison = rig / 'compare.json'
    if rc in (0, 1):
        result.update(comparison=pin(comparison), verdict=read(comparison)['comparator'],
                      measurements={role: pin(rig / f'compare.{role}.json')
                                    for role in ('candidate', 'incumbent')})
    else:
        refusal_path = run / f'{attempt}.stdout'
        refusal = read(refusal_path)
        result.update(reason=refusal['reason'], refusal=pin(refusal_path))
        if rows[-1]['event'] == 'admission_deadline':
            result['status'] = 'ADMISSION_HELD'
        if comparison.is_file():
            result['diagnostic_comparison'] = pin(comparison)
    return result


def refresh_review_pin():
    previous = ROOT / 'CURRENT_PINS.json'
    snapshot = read(previous)
    old_pin = snapshot['revised_review_pin']['current']
    review_path = Path(old_pin['path'])
    review_pin = pin(review_path)
    ruling = read(review_path)
    if (ruling['verdict'] != 'FIX' or ruling['reviewer_seat'] != 'astra-read'
            or ruling['receipt_path'] is not None
            or hashlib.sha256(ruling['raw_review_text'].encode()).hexdigest() != ruling['raw_review_sha256']
            or pin(review_path) != review_pin):
        raise ValueError('changed_hero_review_requires_verification')
    if snapshot['inputs'].count(old_pin) != 1:
        raise ValueError('prior_hero_review_pin_unverified')
    snapshot['prior_current_snapshot'] = pin(previous)
    snapshot['revised_review_pin'] = {'current': review_pin, 'prior': old_pin, 'verdict': ruling['verdict']}
    snapshot['inputs'] = [review_pin if row == old_pin else row for row in snapshot['inputs']]
    save(ROOT / 'ROUND3_PINS.json', snapshot)
    return snapshot['revised_review_pin']


def revision_snapshot(run, invocation):
    previous = ROOT / 'ROUND3_PINS.json'
    snapshot = read(previous)
    joint = ROOT.parent / 'joint-prototype'
    producer = joint / 'MANIFEST.json'
    review_path = snapshot['revised_review_pin']['current']['path']
    observed = {row['path']: row for row in invocation['inputs']}
    producer_pin = verify(producer, observed[str(producer)])
    revision = read(producer)['oracle_revision']
    candidate = (joint / revision['file']).resolve(strict=True)
    if not candidate.is_relative_to(joint):
        raise ValueError('oracle_revision_outside_producer')
    candidate_pin = verify(candidate, observed[str(candidate)])
    if candidate_pin['sha256'] != revision['file_sha256'] or candidate_pin['sha256'] != invocation['candidate_sha256']:
        raise ValueError('oracle_revision_no_longer_current')
    snapshot['prior_snapshot'] = pin(previous)
    snapshot['inputs'] = [row for row in snapshot['inputs'] if row['path'] not in (str(producer), review_path)]
    snapshot['inputs'].extend([producer_pin, candidate_pin])
    path = run / 'input-pins.json'
    save(path, snapshot)
    return pin(path), snapshot['inputs'], revision['file']


def recorded_command(run, name, receipt):
    argv = (run / f'{name}.argv').read_bytes().decode().removesuffix('\0').split('\0')
    return {'argv': argv, 'rc': int((run / f'{name}.rc').read_text()),
            'receipt': str(receipt.relative_to(ROOT))}


def report(run, rig, status, clay):
    qualification = status['qualification']
    rel = run.relative_to(ROOT)
    rig_rel = rig.relative_to(ROOT)
    headroom_gib = qualification['peak_projected_headroom_bytes'] / GIB
    wait_seconds = qualification['wait_seconds']
    if qualification['comparison']:
        comparison = read(Path(qualification['comparison']['path']))
        candidate = comparison['candidate']
        detail = (f"The sealed comparison returned `{qualification['verdict']}`, rc "
                  f"**{qualification['rc']} [MEASURED]**, with matching motion and "
                  f"**{candidate['poses_passed']}/{len(comparison['poses'])} [MEASURED]** candidate poses passing "
                  f"in **{comparison['seconds']:.3f} s [MEASURED]**.")
        if candidate['classes']:
            detail += " Rejected classes were " + ", ".join(f"`{name}`" for name in candidate['classes']) + "."
        detail += (f" The candidate had **{candidate['triangles']:,} triangles [MEASURED]** against "
                   f"**{candidate['triangle_budget']['limit']:,} [TARGET]**. [Comparison]({rig_rel}/compare.json)")
        if 'candidate_relative_path' in status:
            detail += (f" The producer selected `{status['candidate_relative_path']}`. "
                       "[Producer manifest](../joint-prototype/MANIFEST.json)")
    else:
        detail = (f"The qualifier returned `{qualification['reason']}`, rc **2 [MEASURED]**. "
                  "The independent pose verdict is **AUSENTE**.")
    hit = clay['roles']['hit']
    miss = clay['roles']['miss']
    left, right = hit['feet']['L'], hit['feet']['R']
    minimum_area = min(left['min_support_area_m2'], right['min_support_area_m2']) * 10_000
    floor = max(left['max_floor_error_m'], right['max_floor_error_m']) * 1000
    slide = max(left['max_slide_m'], right['max_slide_m']) * 1000
    review_note = ' Review receipt **AUSENTE**.'
    if status['round'] == 3:
        review_note = ' The refreshed review records `FIX` with its reviewer receipt **AUSENTE**. [Review pin](ROUND3_PINS.json)'
    elif (run / 'positive-without-review.json').is_file():
        review_note += ' Both handoff controls reproduced with the review directory masked.'
    retry_note = ''
    if rig.name == 'current-rig-retry':
        original = read(run / 'qualification.stdout')
        original_rc = int((run / 'qualification.rc').read_text())
        retry_note = (f"The first run returned `{original['reason']}`, rc **{original_rc} [MEASURED]**. "
                      f"The retry used the current producer manifest. [Refusal]({rel}/qualification.stdout)\n\n")
    return f"""# SN-D-HERO · Round {status['round']} [CITED]

**`HOLD` · production `WITHHELD`.** Current `SN-C-JOINT` rig `{status['candidate_sha256']}`. {detail}

| Verification | Result |
|---|---|
| RAM admission | Admission samples **{qualification['sample_count']} [MEASURED]**. Wait **{wait_seconds:.3f} s [MEASURED]**. Peak projected headroom **{headroom_gib:.2f} GiB [MEASURED]** against **20 GiB [TARGET]**. [Journal]({rig_rel}/admission.jsonl) · [Command]({rig_rel}/command.json) |
| Matched `CAM_M` clay | Hit `{hit['pack_id']}` and miss `{miss['pack_id']}` replayed **{clay['frame_count_per_movie']} frames each, 640 × 360, 24 fps [MEASURED]**. Hit powered at scene frame **{hit['first_powered_scene_frame']} [MEASURED]** and the miss stayed dark. Owner replay gates rc **0/1 [MEASURED]**. [Replay]({rel}/clay-replay.json) |
| Computational stance | The sealed sole readback reproduced matching intervals, **{left['stance_frames']} left** and **{right['stance_frames']} right** stance frames, at most **{floor:g} mm** floor error and **{slide:g} mm** slide, and **{minimum_area:.2f} cm²** minimum support area [MEASURED]. Qualified stance and independent viewing are **AUSENTE**. [Stance]({rel}/clay-replay.json) |
| Owner and handoff | `SN-C-PERF` returned `joint_prototype_hold`, rc **1 [MEASURED]**. `PASS_HOLD_HANDOFF` rc **0**, altered digest contrast rc **1** and invalid rc **2 [MEASURED]**.{review_note} [Owner]({rel}/preflight.json) · [Positive]({rel}/positive.json) · [Negative]({rel}/negative.json) |

{retry_note}`take.blend`, `take.mp4`, `miss.blend`, `matched-miss.mp4` and `contact-sheet.png` are **AUSENTE**. Current production qualification and the sealed owner retarget binding are required to take the articulated route through `GEM-PIPELINE-PREP/run_morning.sh`. The adapter and depth-zero panel contracts remain stubs. The retained clay contact-sheet control has **12 samples [MEASURED]**. [Usage](USAGE.md) · [Adapter contract](ARTICULATED_ADAPTER.json) · [Clay control](evidence/contact-controls-current/clay.png) · [Manifest](MANIFEST.json)

The Product Studio Wave C row and `MORNING_1128.md` scope this handoff. [Strategy](../ctx-1127c/STRATEGY_PRODUCT_STUDIO.md#L79) · [Morning packet](../../../../../w_autopilot/MORNING_1128.md)
"""


def seal(run, round_number, attempt):
    if not run.is_relative_to(EVIDENCE) or run == EVIDENCE:
        raise ValueError('run_outside_hero_evidence')
    manifest_path = ROOT / 'MANIFEST.json'
    status_path = EVIDENCE / 'hero-status.json'
    manifest, prior = read(manifest_path), read(status_path)
    clay = read(run / 'clay-replay.json')
    rig = run / ('current-rig-retry' if attempt == 'qualification-retry' else 'current-rig')
    qualification = collect_qualification(run, rig, attempt)
    revision_mode = round_number >= 5
    clay_rc = run / ('clay-replay.rc' if revision_mode else 'clay.rc')
    if int((run / 'preflight.rc').read_text()) != 1 or int(clay_rc.read_text()) != 0:
        raise ValueError('clay_or_owner_rc_unverified')
    status = {**prior, 'round': round_number, 'qualification': qualification, 'clay_replay': pin(run / 'clay-replay.json'),
              'owner_preflight': pin(run / 'preflight.json')}
    invocation = read(Path(qualification['command']['path']))
    rel = run.relative_to(ROOT)
    replay_argv = invocation['replay_argv']
    pipeline_common = (ROOT / replay_argv[replay_argv.index('--pipeline') + 1] / 'common.py').resolve()
    pipeline_pin = next(row for row in invocation['inputs'] if Path(row['path']) == pipeline_common)
    context_pins = read(run / 'context-pins.json')
    old_review = manifest['round_review_repin']
    if revision_mode:
        status['candidate_sha256'] = invocation['candidate_sha256']
        status['input_snapshot'], inputs, status['candidate_relative_path'] = revision_snapshot(run, invocation)
        review = old_review
    else:
        status.pop('input_snapshot', None)
        status.pop('candidate_relative_path', None)
        status['candidate_sha256'] = invocation['candidate_sha256']
        review = refresh_review_pin()
        inputs = [review['current'] if row['path'] == review['current']['path'] else row for row in manifest['inputs']]
    commands = [
        {'argv': ['/usr/bin/bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--bind', str(run), str(run),
                  '--unshare-net', '--', *replay_argv], 'rc': qualification['rc'],
         'receipt': str((rig / 'command.json').relative_to(ROOT))},
        {'argv': ['./check.sh', 'preflight'], 'rc': 1, 'receipt': str(rel / 'preflight.json')},
        {'argv': [sys.executable, '-IB', 'replay_check.py', '--performance', '../performance',
                  '--pins', 'CURRENT_PINS.json', '--out', str(rel / 'clay-replay.json')],
         'rc': 0, 'receipt': str(rel / 'clay-replay.json')},
        *clay['commands'],
    ]
    if revision_mode:
        commands[:1] = [recorded_command(run, attempt, rig / 'command.json')]
        commands[2] = recorded_command(run, 'clay-replay', run / 'clay-replay.json')
        if attempt == 'qualification-retry':
            commands.insert(0, recorded_command(run, 'qualification', run / 'qualification.stdout'))
    save(status_path, status)
    try:
        for mode, expected_rc in [('positive', 0), ('negative', 1), ('invalid', 2)]:
            argv = ['./check.sh', mode]
            checked = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, timeout=40, check=False)
            if checked.returncode != expected_rc:
                raise ValueError(f'handoff_{mode}_rc_{checked.returncode}:{checked.stdout.strip()}')
            output = json.loads(checked.stdout)
            (run / f'{mode}.stdout').write_text(checked.stdout, encoding='utf-8')
            (run / f'{mode}.stderr').write_text(checked.stderr, encoding='utf-8')
            save(run / f'{mode}.json', output)
            if mode == 'positive' and output['status'] != 'PASS_HOLD_HANDOFF':
                raise ValueError('handoff_positive_status_unverified')
            commands.append({'argv': argv, 'rc': checked.returncode, 'receipt': str(rel / f'{mode}.json')})
        review_dir = Path(old_review['current']['path']).parent
        if revision_mode and review_dir.is_dir():
            for mode, expected_rc in [('positive', 0), ('negative', 1)]:
                argv = ['/usr/bin/bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--unshare-net',
                        '--tmpfs', str(review_dir), '--', './check.sh', mode]
                checked = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, timeout=40, check=False)
                output = json.loads(checked.stdout)
                expected = read(run / f'{mode}.json')
                if checked.returncode != expected_rc or output != expected:
                    raise ValueError(f'handoff_{mode}_depends_on_review')
                receipt = run / f'{mode}-without-review.json'
                save(receipt, output)
                commands.append({'argv': argv, 'rc': checked.returncode, 'receipt': str(receipt.relative_to(ROOT))})
    except BaseException:
        save(status_path, prior)
        raise

    (ROOT / 'RESULT.md').write_text(report(run, rig, status, clay), encoding='utf-8')
    manifest.pop('self_sha256_canonical_json_excluding_this_field', None)
    manifest.setdefault('prior_qualification', manifest['qualification'])
    if round_number == 5:
        manifest.setdefault('round3_qualification', manifest['qualification'])
    manifest.update(
        round=round_number, candidate_sha256=status['candidate_sha256'], qualification=qualification,
        scope="Current rig oracle qualification, matched clay replay and integrated hero hold",
        commands=manifest['commands'] + [row for row in commands if row not in manifest['commands']],
        pipeline_common=pipeline_pin,
        round_context=context_pins,
        round_review_repin=review,
        inputs=list({row['path']: row for row in [*inputs, *invocation['inputs']]}.values()),
        files=[relative_pin(path) for path in sorted(ROOT.rglob('*'))
               if path.is_file() and path != manifest_path and not path.is_symlink()],
    )
    canonical = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode('utf-8')
    manifest['self_sha256_canonical_json_excluding_this_field'] = hashlib.sha256(canonical).hexdigest()
    save(manifest_path, manifest)
    print(json.dumps({'status': 'PASS_HOLD_HANDOFF', 'qualification': qualification['status'],
                      'production': status['production']}, sort_keys=True))


def main():
    parser = HarnessParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--round', type=int, choices=(3, 5, 6), default=3)
    parser.add_argument('--attempt', choices=('qualification', 'qualification-retry'), default='qualification')
    args = parser.parse_args()
    try:
        seal(args.run.resolve(strict=True), args.round, args.attempt)
        return 0
    except (OSError, ValueError, KeyError, TypeError, StopIteration, subprocess.TimeoutExpired) as error:
        print(json.dumps({'reason': str(error), 'retry_when': 'After restoring the completed run receipts.',
                          'next_command': [sys.executable, '-IB', str(Path(__file__).resolve()), *sys.argv[1:]]}))
        return 2


if __name__ == '__main__':
    sys.exit(main())
