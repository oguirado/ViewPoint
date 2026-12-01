#!/usr/bin/env python3
"""Exercise the panel seal gate with local synthetic receipts and no observer launch."""
import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import package_panel as panel
from check import expect_rejection
from story import ROOT, digest, read, write


def dry_pack(packet):
    swarm = Path('/home/OPERATOR/Documentos/swarm-skill')
    sys.path.insert(0, str(swarm))
    try:
        import swarm_pack
    finally:
        sys.path.pop(0)
    block = (swarm/'skill'/'references'/'worker_block.md').read_bytes()
    spec, base = swarm_pack.spec_from_sources([packet/'sources.md', packet/'task.md'], 'pkg_test', False)
    compiled, _ = swarm_pack.compile_twice(spec, base, block)
    if len(compiled) < 4508:
        raise RuntimeError(f'Swarm pack below the non-Gemini floor: {len(compiled)}')
    return compiled


def materialize(slot, run, packed, result, seat):
    wave = run/'wave'
    panel.begin(slot, run)
    for folder in ('receipts', 'slots', 'oneshot-inputs'):
        (wave/folder).mkdir(parents=True)
    task = wave/'oneshot-inputs'/'task.md'
    shutil.copyfile(panel.PANEL/'blind'/slot/'task.md', task)
    (wave/'oneshot-inputs'/'pointer.md').write_bytes(panel.POINTER)
    pack = wave/'pkg_test.md'
    pack.write_bytes(packed)
    path = wave/'receipts'/'slot_001.receipt.json'
    outcome = 'done'
    state = {'seat': seat, 'slot_id': 'slot_001', 'wave_id': f'synthetic-{run.name}',
             'pack_sha256': digest(pack), 'task_sha256': digest(task)}
    receipt = dict(state, schema='swarm.receipt.v1', wave_dir=str(wave), rc=0, worker_rc=0,
                   outcome=outcome, verdict='pass', family='test', model='synthetic-test')
    write(wave/'slots'/'slot_001.slot.json', dict(state, state=outcome, receipt=str(path)))
    encoded = json.dumps(result)
    result_path = wave/'result.md'
    result_path.write_text(encoded)
    write(path, dict(receipt, result=encoded, result_sha256=digest(result_path)))
    write(run/'oneshot.json', dict(outcome=outcome, model=receipt['model'], result=encoded,
                                   result_path=str(result_path), receipt_path=str(path)))
    return path


def exercise():
    slot = 'viewer-1'
    packet = panel.PANEL/'blind'/slot
    packed = dry_pack(packet)
    movies = [{key: item[key] for key in ('id', 'sha256', 'last_pts', 'time_base')} for item in
              read(packet/'movies.json')['items_in_view_order']]
    for movie in movies:
        movie.update(attention='synthetic attention', change='synthetic change', ending='synthetic ending',
                     evidence_times=[{'seconds': 2.5, 'observation': 'synthetic observation'}])
    account = {'status': 'VIEWED_NORMAL_SPEED', 'movies': movies}
    with tempfile.TemporaryDirectory(prefix='.seal-control-', dir=ROOT) as scratch, patch.object(panel, 'PANEL', Path(scratch)):
        copied = panel.PANEL/'blind'/slot
        shutil.copytree(packet, copied)
        receipts = panel.PANEL/'receipts'
        receipts.mkdir()

        def setup(response, seat=panel.SEATS[slot]):
            run = receipts/f'{slot}.{len(list(receipts.iterdir())):06}'
            run.mkdir()
            return run, materialize(slot, run, packed, response, seat)

        def seal(run):
            panel.seal(slot, run/'oneshot.json', run/'seal.json')

        good, genuine = setup(account)
        seal(good)
        if read(good/'seal.json')['status'] != 'SEALED_ACCOUNT':
            raise RuntimeError('synthetic positive seal missing')
        controls = [expect_rejection('seal_twice', lambda: seal(good), 'panel_seal_reuse_or_path')]
        other, _ = setup(account)
        summary = read(other/'oneshot.json')
        write(other/'oneshot.json', dict(summary, receipt_path=str(genuine)))
        controls.append(expect_rejection('reused_other_run_receipt', lambda: seal(other), 'swarm_receipt_path_binding'))
        fake, _ = setup(account)
        summary = read(fake/'oneshot.json')
        write(fake/'oneshot.json', dict(summary, receipt_path=str(copied/'sources.md')))
        controls.append(expect_rejection('arbitrary_existing_receipt', lambda: seal(fake), 'swarm_receipt_path_binding'))
        wrong, _ = setup(account, panel.SEATS['viewer-2'])
        controls.append(expect_rejection('wrong_viewer_seat', lambda: seal(wrong), 'swarm_receipt_run_seat_binding'))
        changed_wave, raw = setup(account)
        write(raw, dict(read(raw), wave_id='another-wave'))
        controls.append(expect_rejection('wrong_wave_id', lambda: seal(changed_wave), 'swarm_receipt_run_seat_binding'))
        changed_result, _ = setup(account)
        (changed_result/'wave'/'result.md').write_text('{}')
        controls.append(expect_rejection('substituted_result', lambda: seal(changed_result), 'swarm_receipt_result_binding'))
        malformed, _ = setup(dict(account, movies=[dict(movies[0], evidence_times='2.5'), movies[1]]))
        controls.append(expect_rejection('string_evidence_times', lambda: seal(malformed), 'blind_account_binding'))
        beyond, _ = setup(dict(account, movies=[dict(movies[0], evidence_times=[
            {'seconds': 35, 'observation': 'out of range'}]), movies[1]]))
        controls.append(expect_rejection('timestamp_past_end', lambda: seal(beyond), 'blind_account_binding'))
        print(json.dumps({'status': 'PASS_SYNTHETIC_SEAL_CONTROLS', 'synthetic_positive_sealed': True,
                          'noncatalogue_pack_bytes': len(packed), 'controls': controls}, sort_keys=True))


if __name__ == '__main__':
    exercise()
