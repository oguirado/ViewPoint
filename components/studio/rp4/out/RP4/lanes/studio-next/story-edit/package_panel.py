#!/usr/bin/env python3
"""Build blind full-movie packets and a separate, PTS-bound diagnostic grid."""
import hashlib
import json
import math
import random
import re
import shutil
import sys
from pathlib import Path

from PIL import Image

from check import ARCHIVE, CLIP, CONTROL, FORK_CONTROL, HEIGHT, WIDTH, assert_receipt, media_pins, probe, raw_frames
from story import ROOT, Refusal, digest, inputs, read, refusal, write

PANEL = ROOT/'panel'
SLOTS = ('viewer-1', 'viewer-2', 'reserve')
SEATS = dict(zip(SLOTS, ('astra-read', 'glm-read', 'astra-read'), strict=True))
SEED = 1127
SCHEMA = 'rp4.story-panel/v1'
POINTER = b'Complete the task in the final SOURCE section of the shared pack.\n'
PLAYBACK_GUIDE = """## Playback and evidence

Use a private ViewPoint capsule with a local media player that can play the assigned
files continuously with audio. Start each movie at its beginning, set the speed to
normal playback, and let it reach the end before starting the next movie. Before
playback, confirm that the opened path matches the ordered assignment above. The
movie's on-screen clock or the player's elapsed-time display is the reference for
observations. The PTS and time base in the assignment identify the final decoded
picture frame. They serve as file and clock pins for the account.

Take first-view notes while the movie is playing and record what was legible at
normal speed. An account can describe an action as uncertain, say which details
were audible, or say when no change was visible. Use timestamps for observations
that support your account. If timing is approximate, make that clear in the
observation. Use only the assigned packet and the two pinned full movies during
this phase. Other viewers' accounts, isolated thumbnails, project source files,
scoring rubrics and production notes are outside the first-view packet.

If continuous playback, audio or the required isolated display route is
unavailable, report CANNOT_SEE with the specific limitation. Keep the two
observations independent and follow the assigned order. The response must be a
single JSON object so the orchestrator can bind it to the correct run and seal
the account before revealing review materials.
"""


def movie_order(dest, items):
    lines = ['# Movie order', '', 'Open each of these local files in the listed order.']
    for item in items:
        lines += ['', f'- `{dest/item["movie"]}`. Use candidate ID `{item["id"]}`, '
                  f'SHA-256 `{item["sha256"]}`, and PTS `{item["last_pts"]}` at `{item["time_base"]}`.']
    return '\n'.join(lines)+'\n\n'+PLAYBACK_GUIDE


def prune_old_cases(directory, current):
    for old in directory.iterdir():
        if old.is_dir() and re.fullmatch(r'[0-9a-f]{16}', old.name) and old.name not in current:
            shutil.rmtree(old)


def blind(opaque):
    for slot in SLOTS:
        cases = sorted(opaque)
        random.Random(f'{SEED}:{slot}').shuffle(cases)
        dest = PANEL/'blind'/slot
        dest.mkdir(parents=True, exist_ok=True)
        items = []
        for case in cases:
            name = f'{case}/movie.mp4'
            copy = dest/name
            copy.parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT/opaque[case], copy)
            items.append({'id': case, 'movie': name, 'sha256': digest(copy),
                          'frames': 720, 'fps': 24, 'last_pts': 719000, 'time_base': '1/24000'})
        write(dest/'movies.json', {'schema': SCHEMA, 'items_in_view_order': items})
        (dest/'sources.md').write_text(movie_order(dest, items))
        shutil.copyfile(PANEL/'FIRST_VIEW.md', dest/'task.md')
        prune_old_cases(dest, cases)


def sampling(edl):
    grid = set(range(0,720,6)) | {719}
    intervals = edl['marks']['stance_inclusive'] + [[294, 355], [356, 397]]
    native = set().union(*(range(a, b+1) for a,b in intervals))
    cut_edges = {119,120,407,408,527,528}
    return grid | native | cut_edges, len(grid), intervals


def diagnostics(opaque, edl):
    directory = PANEL/'diagnostics'
    directory.mkdir(exist_ok=True)
    indices, grid_count, intervals = sampling(edl)
    for case, filename in opaque.items():
        path = ROOT/filename
        dest = directory/case
        dest.mkdir(exist_ok=True)
        pts, clock = probe(path)
        samples = []
        current = edl['shots'][0]
        starts = {shot['edit'][0]:shot for shot in edl['shots']}
        for i, buffer in enumerate(raw_frames(path)):
            current = starts.get(i, current)
            if i not in indices:
                continue
            name = f'f{i:04}.png'
            Image.frombytes('RGB', (WIDTH, HEIGHT), buffer).save(dest/name, compress_level=1)
            samples.append({'frame': i, 'pts': pts[i], 'camera': current['camera'], 'shot': current['id'],
                            'file': name, 'sha256': digest(dest/name)})
        write(dest/'SAMPLES.json', {'schema': SCHEMA, 'movie_sha256': digest(path),
              'time_base': clock, 'grid_fps': 4, 'grid_count': grid_count, 'native_contact_intervals': intervals,
              'sample_count': len(samples), 'samples': samples})
    prune_old_cases(directory, opaque)


def verified_render(edl):
    evidence = ROOT/'evidence'
    render = read(evidence/'render.json')
    assert_receipt(render, edl)
    results = read(evidence/'gate-rcs.json')
    if results != {'positive': 0, 'negative': 1, 'invalid': 2}:
        raise Refusal('panel_gate_exit_codes')
    cases = (('positive', 'PASS_FIXTURE_TECHNICAL', (CLIP, ARCHIVE)),
             ('negative', 'CONTROL_REJECTED', (CONTROL, FORK_CONTROL)))
    for mode, status, media in cases:
        result = read(evidence/f'check-{mode}.json')
        if result.get('status') != status or any(result.get(key) != value
                for key, value in media_pins(render, *media).items()):
            raise Refusal('panel_gate_media_binding', {'mode': mode})
    return render


def package():
    edl, _, _, _ = inputs()
    render = verified_render(edl)
    opaque = {hashlib.sha256(('story-first-view:'+digest(ROOT/name)).encode()).hexdigest()[:16]: name
              for name in (CLIP, CONTROL)}
    blind(opaque)
    diagnostics(opaque, edl)
    write(PANEL/'ORCHESTRATOR_ONLY.json', {'schema': SCHEMA, 'edit_unit': edl['unit'], 'assignment_seed': SEED,
          'movie_roles': {case: ('candidate' if name == CLIP else 'early_activation_control') for case, name in opaque.items()},
          'movie_pins': {case: {'file': name, 'sha256': render['outputs'][name]} for case, name in opaque.items()},
          'slots': SEATS,
          'reserve_condition': 'separate fresh session on a narrative or release split, or an axis spread at least 2',
          'phase_order': ['full normal-speed movies', 'independently sealed neutral accounts', 'Astra chronology review'],
          'verdict_scope': 'technical clay fixture; no picture lock or production approval'})


def verify(slot=None):
    contract = read(PANEL/'ORCHESTRATOR_ONLY.json')
    edl, _, _, _ = inputs()
    render = verified_render(edl)
    movies = contract['movie_pins'].values()
    if (len(movies) != 2 or {movie['file'] for movie in movies} != {CLIP, CONTROL} or
            any(movie['sha256'] != render['outputs'][movie['file']] for movie in movies)):
        raise Refusal('panel_render_binding')
    expected_samples, grid_count, intervals = sampling(edl)
    slots = (slot,) if slot else SLOTS
    validated = set()
    for key in slots:
        dest = PANEL/'blind'/key
        assignment = read(dest/'movies.json')['items_in_view_order']
        if digest(dest/'task.md') != digest(PANEL/'FIRST_VIEW.md') or (dest/'sources.md').read_text() != movie_order(dest, assignment):
            raise Refusal('panel_brief_drift')
        ordered = sorted(contract['movie_pins'])
        random.Random(f'{SEED}:{key}').shuffle(ordered)
        if len(assignment) != 2 or [item['id'] for item in assignment] != ordered:
            raise Refusal('panel_assignment')
        for item in assignment:
            case = item['id']
            pin = contract['movie_pins'][case]
            expected_file = dest/case/'movie.mp4'
            if (item['frames'], item['fps'], item['last_pts'], item['time_base']) != (720, 24, 719000, '1/24000') or \
                    item['movie'] != f'{case}/movie.mp4' or item['sha256'] != pin['sha256'] or \
                    digest(expected_file) != pin['sha256'] or digest(ROOT/pin['file']) != pin['sha256']:
                raise Refusal('panel_movie_digest')
            if case in validated:
                continue
            validated.add(case)
            diagnostic = PANEL/'diagnostics'/case
            samples = read(diagnostic/'SAMPLES.json')
            if samples['movie_sha256'] != pin['sha256'] or samples['grid_count'] != grid_count or \
                    samples['sample_count'] != len(expected_samples) or samples['native_contact_intervals'] != intervals or \
                    [sample['frame'] for sample in samples['samples']] != sorted(expected_samples) or samples['time_base'] != '1/24000':
                raise Refusal('panel_sample_binding')
            for sample in samples['samples']:
                idx = sample['frame']
                shot = next(shot for shot in edl['shots'] if shot['edit'][0] <= idx < shot['edit'][1])
                if (sample['pts'], sample['file'], sample['camera'], sample['shot']) != (idx*1000, f'f{idx:04}.png', shot['camera'], shot['id']) or \
                        digest(diagnostic/sample['file']) != sample['sha256']:
                    raise Refusal('panel_sample_digest')
    print(json.dumps({'status': 'PANEL_PACKETS_VERIFIED', 'slots': len(slots), 'movies_per_slot': 2,
                      **media_pins(render, CLIP, CONTROL)}, sort_keys=True))


def checked_path(path, expected):
    if path != expected or path.resolve() != expected or not expected.is_file():
        raise Refusal('swarm_receipt_path_binding')
    return path


def run_path(slot, run):
    if (run.parent != PANEL/'receipts' or not re.fullmatch(re.escape(slot) + r'\.[A-Za-z0-9]{6}', run.name)
            or run.resolve() != run or not run.is_dir()):
        raise Refusal('panel_run_path')
    return run


def assignment(slot, run):
    packet = PANEL/'blind'/slot
    movies = read(packet/'movies.json')['items_in_view_order']
    for item in movies:
        path = packet/item['movie']
        if path.resolve() != path or not path.is_relative_to(packet) or digest(path) != item['sha256']:
            raise Refusal('panel_launch_movie_binding')
    return {'schema': SCHEMA, 'slot': slot, 'seat': SEATS[slot], 'wave_dir': str(run/'wave'),
            'inputs': {name: digest(packet/name) for name in ('sources.md', 'task.md', 'movies.json')}}


def begin(slot, run):
    request = assignment(slot, run_path(slot, run))
    with (run/'assignment.json').open('x') as stream:
        json.dump(request, stream, sort_keys=True)
        stream.write('\n')


def verified_result(slot, oneshot, dest):
    run = run_path(slot, oneshot.parent)
    if dest != run/'seal.json' or dest.exists() or dest.is_symlink():
        raise Refusal('panel_seal_reuse_or_path')
    request = read(checked_path(run/'assignment.json', run/'assignment.json'))
    if request != assignment(slot, run):
        raise Refusal('panel_launch_binding')
    summary = read(checked_path(oneshot, run/'oneshot.json'))
    wave = run/'wave'
    receipt_path = checked_path(Path(summary.get('receipt_path') or '.'), wave/'receipts'/'slot_001.receipt.json')
    receipt = read(receipt_path)
    state = read(checked_path(wave/'slots'/'slot_001.slot.json', wave/'slots'/'slot_001.slot.json'))
    if ((receipt.get('schema'), receipt.get('wave_dir'), receipt.get('seat'), receipt.get('slot_id'),
         receipt.get('rc'), receipt.get('worker_rc'), receipt.get('outcome'), receipt.get('verdict')) !=
            ('swarm.receipt.v1', str(wave), request['seat'], 'slot_001', 0, 0, 'done', 'pass') or
            (state.get('seat'), state.get('slot_id'), state.get('state'), state.get('receipt'), state.get('wave_id')) !=
            (request['seat'], 'slot_001', 'done', str(receipt_path), receipt.get('wave_id')) or
            not isinstance(receipt.get('wave_id'), str) or not receipt['wave_id'].strip()):
        raise Refusal('swarm_receipt_run_seat_binding')
    task = wave/'oneshot-inputs'/'task.md'
    family = receipt.get('family', '')
    if not isinstance(family, str) or not re.fullmatch(r'[a-z0-9-]+', family):
        raise Refusal('swarm_receipt_run_seat_binding')
    pack = wave/f'pkg_{family}.md'
    packed = checked_path(pack, pack).read_bytes()
    source = (PANEL/'blind'/slot/'sources.md').read_bytes()
    task_data = checked_path(task, task).read_bytes()
    accepted_tasks = {request['inputs']['task.md']}
    pointer = wave/'oneshot-inputs'/'pointer.md'
    if pointer.is_file() and checked_path(pointer, pointer).read_bytes() == POINTER and task_data in packed:
        accepted_tasks.add(hashlib.sha256(POINTER).hexdigest())
    if (hashlib.sha256(task_data).hexdigest() != request['inputs']['task.md'] or source not in packed or task_data not in packed or
            hashlib.sha256(packed).hexdigest() != receipt.get('pack_sha256') or receipt.get('task_sha256') not in accepted_tasks or
            (state.get('pack_sha256'), state.get('task_sha256')) != (receipt['pack_sha256'], receipt['task_sha256'])):
        raise Refusal('swarm_receipt_input_binding')
    result_path = checked_path(Path(summary.get('result_path') or '.'), wave/'result.md')
    result = result_path.read_text()
    if (summary.get('outcome') != 'done' or result != receipt.get('result') or result != summary.get('result') or
            hashlib.sha256(result.encode()).hexdigest() != receipt.get('result_sha256') or
            summary.get('model') != (receipt.get('model') or receipt.get('seat_model'))):
        raise Refusal('swarm_receipt_result_binding')
    return result, receipt_path, receipt


def observation_text(value):
    return isinstance(value, str) and bool(value.strip())


def valid_observation(observed, expected):
    if not isinstance(observed, dict) or any(
            observed.get(key) != expected[key] for key in ('id', 'sha256', 'last_pts', 'time_base')):
        return False
    if type(observed['last_pts']) is not int or not all(
            observation_text(observed.get(key)) for key in ('attention', 'change', 'ending')):
        return False
    values = observed.get('evidence_times')
    if not isinstance(values, list) or not values:
        return False
    duration = expected['frames'] / expected['fps']
    previous = -1
    for item in values:
        if not isinstance(item, dict) or not observation_text(item.get('observation')):
            return False
        seconds = item.get('seconds')
        if type(seconds) not in (int, float) or not (0 <= seconds <= duration) or not math.isfinite(seconds):
            return False
        if seconds <= previous:
            return False
        previous = seconds
    return True


def seal(slot, oneshot, dest):
    result, receipt_path, receipt = verified_result(slot, oneshot, dest)
    response = json.loads(result)
    if not isinstance(response, dict):
        raise Refusal('blind_account_shape')
    if response.get('status') == 'CANNOT_SEE':
        raise Refusal('CANNOT_SEE')
    if response.get('status') != 'VIEWED_NORMAL_SPEED' or not isinstance(response.get('movies'), list):
        raise Refusal('normal_speed_unproven')
    expected = read(PANEL/'blind'/slot/'movies.json')['items_in_view_order']
    actual = response['movies']
    if len(actual) != len(expected) or not all(valid_observation(observed, item)
            for observed, item in zip(actual, expected, strict=True)):
        raise Refusal('blind_account_binding')
    account = {'schema': SCHEMA, 'status': 'SEALED_ACCOUNT', 'slot': slot, 'seat': receipt['seat'],
               'wave_id': receipt['wave_id'], 'account': response,
               'assignment_sha256': digest(dest.parent/'assignment.json'), 'oneshot_sha256': digest(oneshot),
               'swarm_receipt_path': str(receipt_path), 'swarm_receipt_sha256': digest(receipt_path),
               'result_sha256': receipt['result_sha256']}
    with dest.open('x') as stream:
        json.dump(account, stream, indent=2, sort_keys=True)
        stream.write('\n')


if __name__ == '__main__':
    try:
        args = sys.argv[1:]
        if args == ['build']:
            package()
        elif args in (['verify'], *(['verify', slot] for slot in SLOTS)):
            verify(args[1] if len(args) == 2 else None)
        elif len(args) == 3 and args[0] == 'begin' and args[1] in SLOTS:
            begin(args[1], Path(args[2]))
        elif len(args) == 4 and args[0] == 'seal' and args[1] in SLOTS:
            seal(args[1], Path(args[2]), Path(args[3]))
        else:
            raise Refusal('panel_mode')
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, Refusal) as exc:
        refusal(str(exc), ['bash', 'panel/RUN_AT_DEPTH0.sh', '--check-only'])
        sys.exit(2)
