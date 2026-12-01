"""End-to-end offline tests and negative controls for managed Docker contract."""

from __future__ import annotations

import copy
import errno
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import docker_managed_contract as dmc
from tools.check_contracts import ValidationError, loads_strict, variant_coverage


class DockerManagedContractTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mv-docker-contract-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.root.chmod(0o700)
        for rel in ('bin', 'state', 'ram', 'traces', 'fake', 'profiles', 'profiles/alpha', 'profiles/alpha/exchange'):
            d = self.root / rel
            d.mkdir(mode=0o700, exist_ok=True)
            d.chmod(0o700)
        self.cli = dmc.install_disposable_cli(self.root / 'bin')
        self.exchange = self.root / 'profiles/alpha/exchange'
        self.traces = self.root / 'traces'
        self.image = 'sha256:' + '2' * 64

    def make_adapter(
        self,
        fault: str = '',
        post_bind_hook=None,
        trace_write_hook=None,
        pid_observer=None,
        fake_subdir: str = 'fake',
    ) -> dmc.ManagedDockerAdapter:
        fake_dir = self.root / fake_subdir
        fake_dir.mkdir(mode=0o700, exist_ok=True)
        fake_dir.chmod(0o700)
        return dmc.ManagedDockerAdapter(
            capability=dmc.default_capability('aarch64'),
            cli_path=self.cli,
            state_root=self.root / 'state',
            ram_root=self.root / 'ram',
            fake_state_dir=fake_dir,
            fault=fault,
            post_bind_hook=post_bind_hook,
            trace_write_hook=trace_write_hook,
            pid_observer=pid_observer,
        )

    def base_meta(self, **overrides) -> dict:
        base = {
            'attempt_id': 'a' * 32,
            'capsule_id': 'capsule-alpha-01',
            'surface_id': 'surface-alpha-01',
            'profile_id': 'alpha',
            'owner_id': 'actor-runner-01',
            'generation': 1,
        }
        base.update(overrides)
        return base

    def read_calls(self, fake_subdir: str = 'fake') -> list[list[str]]:
        calls_path = self.root / fake_subdir / 'calls.jsonl'
        if not calls_path.exists():
            return []
        return [json.loads(line) for line in calls_path.read_text(encoding='utf-8').splitlines() if line.strip()]

    def test_contract_schema_examples_variant_coverage_and_mutants(self):
        validator, schema = dmc.load_contract_validator()
        positives = []
        invalid_count = 0
        for path in sorted(dmc.CONTRACT_EXAMPLES_DIR.glob('docker_managed_contract.*.json')):
            doc = loads_strict(path.read_text(encoding='utf-8'))
            expect_valid = '.valid' in path.name
            try:
                validator.validate(doc, schema)
                passed = True
            except ValidationError:
                passed = False
            self.assertEqual(passed, expect_valid, f'unexpected verdict on {path.name}')
            if expect_valid:
                positives.append(doc)
            else:
                invalid_count += 1
        self.assertGreaterEqual(len(positives), 6)
        self.assertGreaterEqual(invalid_count, 4)
        self.assertEqual(variant_coverage(validator, schema, positives), [])

        valid_bundle = loads_strict(
            (dmc.CONTRACT_EXAMPLES_DIR / 'docker_managed_contract.valid.json').read_text(encoding='utf-8')
        )
        for drop_key in ('binding', 'capability', 'events', 'teardown'):
            mutant = copy.deepcopy(valid_bundle)
            del mutant[drop_key]
            with self.assertRaises(ValidationError):
                validator.validate(mutant, schema)

        bad_label_mutant = copy.deepcopy(valid_bundle)
        del bad_label_mutant['binding']['labels']['metaviewer.attempt_id']
        with self.assertRaises(ValidationError):
            validator.validate(bad_label_mutant, schema)

        self.assertEqual(dmc.main(['check-contract']), 0)

    def test_replay_managed_lifecycle_cli_order_labels_pid_recording_artifact_and_teardown(self):
        adapter = self.make_adapter()
        meta = self.base_meta()
        binding = adapter.create(
            **meta,
            image_id=self.image,
            exchange_dir=self.exchange,
            require_recording=True,
            recording_id='rec-alpha-01',
            trace_destination=self.traces,
        )
        cid = binding['cid']
        self.assertEqual(binding['container_name'], 'srf-dk-alpha')
        self.assertEqual(binding['native_pid'], {'pid': 48100, 'start_ticks': 910001})
        self.assertEqual(binding['labels']['metaviewer.capsule_id'], 'capsule-alpha-01')
        self.assertEqual(binding['labels']['metaviewer.attempt_id'], 'a' * 32)
        self.assertEqual(binding['labels']['metaviewer.owner_id'], 'actor-runner-01')

        sess = adapter.sessions['capsule-alpha-01']
        cmd_sum, art = adapter.run_command(
            'capsule-alpha-01',
            job_id='job-alpha-01',
            argv=[
                '/usr/bin/python3',
                '-c',
                "import sys; from pathlib import Path; Path('artifact.txt').write_text(sys.argv[1] + '\\n')",
                'literal;$(not-executed)',
            ],
            cwd='/profile/exchange',
            env={'MV_RUN_MODE': 'offline'},
            timeout_ms=5000,
            expected_artifact_relpath='artifact.txt',
        )
        self.assertEqual(cmd_sum['cause'], 'exit')
        self.assertEqual(cmd_sum['exit_code'], 0)
        self.assertIsNotNone(art)
        self.assertEqual((self.exchange / 'artifact.txt').read_bytes(), b'literal;$(not-executed)\n')
        self.assertEqual(art['sha256'], dmc.sha256_hex(b'literal;$(not-executed)\n'))
        self.assertEqual(art['capsule_id'], 'capsule-alpha-01')
        self.assertEqual(art['cid'], cid)
        self.assertEqual(art['device'], binding['exchange_device'])

        td = adapter.teardown('capsule-alpha-01')
        self.assertTrue(td['retired'])
        self.assertTrue(td['container_absent'])
        self.assertTrue(td['pid_absent'])
        self.assertTrue(td['state_absent'])
        self.assertTrue(td['ram_dir_absent'])
        self.assertNotIn('alpha', adapter.quarantined)

        # Assert exact CLI operational order and explicit CID binding across create -> start -> exec -> stop -> rm -> ps.
        calls = self.read_calls()
        ops = [c[0] for c in calls]
        self.assertEqual(
            ops,
            ['create', 'inspect', 'inspect', 'start', 'inspect', 'inspect', 'inspect', 'exec', 'inspect',
             'inspect', 'stop', 'inspect', 'rm', 'ps'],
        )
        self.assertEqual(calls[3], ['start', cid])
        self.assertEqual(calls[4], ['inspect', cid])
        self.assertEqual(calls[5], ['inspect', cid])
        self.assertEqual(calls[6], ['inspect', cid])
        self.assertIn(cid, calls[7])
        self.assertEqual(calls[9:13], [['inspect', cid], ['stop', cid], ['inspect', cid], ['rm', '-f', cid]])
        self.assertEqual(calls[13], ['ps', '--all', '--no-trunc', '--filter', f'id={cid}'])

        bundle = adapter.export_replay_bundle(meta=meta, status='completed', session=sess)
        self.assertEqual(bundle['recording']['state'], 'stopped')
        self.assertEqual(bundle['recording']['event_count'], 4)

    def test_start_failure_returned_cid_mismatch_and_same_cid_second_inspect_drift(self):
        # 1. Start failure after create detects and compensates the created container.
        for start_fault in ('start_fail', 'start_partial_running_fail'):
            with self.subTest(start_fault=start_fault):
                sub = f'fake-{start_fault}'
                adapter = self.make_adapter(fault=start_fault, fake_subdir=sub)
                with self.assertRaises(dmc.ManagedDockerRefused) as ctx:
                    adapter.create(
                        **self.base_meta(),
                        image_id=self.image,
                        exchange_dir=self.exchange,
                        require_recording=False,
                    )
                self.assertEqual(ctx.exception.code, 'PARTIAL_CREATION_LEAK')
                self.assertTrue(any(x['resource_kind'] == 'container' and x['remediated'] for x in ctx.exception.leaked))
                db = json.loads((self.root / sub / 'containers.json').read_text(encoding='utf-8'))
                self.assertEqual(db, {})
                self.assertNotIn('alpha', adapter.quarantined)

        # 2. Different or invalid returned CID from create is refused before start and cleaned up.
        for cid_fault in ('wrong_returned_cid', 'invalid_returned_cid', 'create_premature_start', 'wrong_start_cid'):
            with self.subTest(cid_fault=cid_fault):
                sub = f'fake-{cid_fault}'
                adapter = self.make_adapter(fault=cid_fault, fake_subdir=sub)
                with self.assertRaises(dmc.ManagedDockerRefused) as ctx:
                    adapter.create(
                        **self.base_meta(),
                        image_id=self.image,
                        exchange_dir=self.exchange,
                        require_recording=False,
                    )
                self.assertEqual(ctx.exception.code, 'MISMATCHED_CONTAINER')
                if cid_fault != 'wrong_start_cid':
                    self.assertNotIn('start', [c[0] for c in self.read_calls(sub)])
                db = json.loads((self.root / sub / 'containers.json').read_text(encoding='utf-8'))
                self.assertEqual(db, {})
                self.assertNotIn('alpha', adapter.quarantined)

        # 3. Same-CID binding drift on second post-start inspect is refused and cleaned up.
        for drift_fault in (
            'second_inspect_label_drift',
            'second_inspect_mount_drift',
            'second_inspect_security_drift',
            'second_inspect_pid_drift',
            'second_inspect_cid_drift',
        ):
            with self.subTest(drift_fault=drift_fault):
                sub = f'fake-{drift_fault}'
                adapter = self.make_adapter(fault=drift_fault, fake_subdir=sub)
                with self.assertRaises(dmc.ManagedDockerRefused) as ctx:
                    adapter.create(
                        **self.base_meta(),
                        image_id=self.image,
                        exchange_dir=self.exchange,
                        require_recording=False,
                    )
                self.assertEqual(ctx.exception.code, 'MISMATCHED_CONTAINER')
                db = json.loads((self.root / sub / 'containers.json').read_text(encoding='utf-8'))
                self.assertEqual(db, {})
                self.assertNotIn('alpha', adapter.quarantined)

    def test_refuse_missing_invalid_noclobber_and_write_failure_trace_without_orphan(self):
        adapter = self.make_adapter()
        meta = self.base_meta()

        # 1. Missing trace destination refuses in preflight with zero CLI calls.
        with self.assertRaises(dmc.ManagedDockerRefused) as ctx:
            adapter.create(
                **meta,
                image_id=self.image,
                exchange_dir=self.exchange,
                require_recording=True,
                recording_id='rec-unset-01',
                trace_destination=None,
            )
        self.assertEqual(ctx.exception.code, 'TRACE_DESTINATION_UNSET')
        self.assertEqual(self.read_calls(), [])
        self.assertNotIn('alpha', adapter.quarantined)

        # 2. World-readable trace destination refuses in preflight.
        bad_trace = self.root / 'bad-traces'
        bad_trace.mkdir(mode=0o755)
        bad_trace.chmod(0o755)
        with self.assertRaises(dmc.ManagedDockerRefused) as ctx2:
            adapter.create(
                **self.base_meta(attempt_id='b' * 32),
                image_id=self.image,
                exchange_dir=self.exchange,
                require_recording=True,
                recording_id='rec-bad-01',
                trace_destination=bad_trace,
            )
        self.assertEqual(ctx2.exception.code, 'TRACE_DESTINATION_INVALID')
        self.assertEqual(self.read_calls(), [])

        # 3. Post-bind directory permission loss retires container and verifies full absence.
        def break_trace():
            self.traces.chmod(0o755)

        adapter_post = self.make_adapter(post_bind_hook=break_trace, fake_subdir='fake-perm')
        try:
            with self.assertRaises(dmc.ManagedDockerRefused) as ctx3:
                adapter_post.create(
                    **self.base_meta(attempt_id='c' * 32),
                    image_id=self.image,
                    exchange_dir=self.exchange,
                    require_recording=True,
                    recording_id='rec-post-01',
                    trace_destination=self.traces,
                )
            self.assertEqual(ctx3.exception.code, 'TRACE_DESTINATION_UNSET')
        finally:
            self.traces.chmod(0o700)
        self.assertEqual(json.loads((self.root / 'fake-perm/containers.json').read_text(encoding='utf-8')), {})
        self.assertNotIn('alpha', adapter_post.quarantined)

        # 4. Pre-existing trace filename (no-clobber O_EXCL collision) raises typed refusal, preserves file, leaves 0 containers, releases quarantine.
        alpha_trace_dir = self.traces / 'alpha'
        alpha_trace_dir.mkdir(mode=0o700, exist_ok=True)
        alpha_trace_dir.chmod(0o700)
        existing_trace = alpha_trace_dir / 'rec-collide-01.jsonl'
        existing_trace.write_bytes(b'{"preexisting":true}\n')
        adapter_collide = self.make_adapter(fake_subdir='fake-collide')
        with self.assertRaises(dmc.ManagedDockerRefused) as ctx4:
            adapter_collide.create(
                **self.base_meta(attempt_id='d' * 32),
                image_id=self.image,
                exchange_dir=self.exchange,
                require_recording=True,
                recording_id='rec-collide-01',
                trace_destination=self.traces,
            )
        self.assertEqual(ctx4.exception.code, 'TRACE_DESTINATION_INVALID')
        self.assertEqual(existing_trace.read_bytes(), b'{"preexisting":true}\n')
        self.assertEqual(json.loads((self.root / 'fake-collide/containers.json').read_text(encoding='utf-8')), {})
        self.assertFalse((self.root / 'state/native-state/srf-dk-alpha.json').exists())
        self.assertFalse((self.root / 'ram/srf-dk-alpha').exists())
        self.assertNotIn('alpha', adapter_collide.quarantined)

        # 5. Post-bind trace write failure removes partial trace file, retires owned container, and clears quarantine.
        def fail_write(_stream):
            raise OSError(errno.ENOSPC, 'simulated disk full on trace write')

        adapter_wfail = self.make_adapter(trace_write_hook=fail_write, fake_subdir='fake-wfail')
        with self.assertRaises(dmc.ManagedDockerRefused) as ctx5:
            adapter_wfail.create(
                **self.base_meta(attempt_id='e' * 32),
                image_id=self.image,
                exchange_dir=self.exchange,
                require_recording=True,
                recording_id='rec-wfail-01',
                trace_destination=self.traces,
            )
        self.assertEqual(ctx5.exception.code, 'TRACE_DESTINATION_INVALID')
        self.assertFalse((alpha_trace_dir / 'rec-wfail-01.jsonl').exists())
        self.assertEqual(json.loads((self.root / 'fake-wfail/containers.json').read_text(encoding='utf-8')), {})
        self.assertNotIn('alpha', adapter_wfail.quarantined)

        # 6. Post-bind trace failure when container rm ALSO fails retains quarantine!
        adapter_wfail_stuck = self.make_adapter(
            fault='teardown_stop_and_rm_leak',
            trace_write_hook=fail_write,
            fake_subdir='fake-wfail-stuck',
        )
        with self.assertRaises(dmc.ManagedDockerRefused) as ctx6:
            adapter_wfail_stuck.create(
                **self.base_meta(attempt_id='f' * 32),
                image_id=self.image,
                exchange_dir=self.exchange,
                require_recording=True,
                recording_id='rec-wfail-02',
                trace_destination=self.traces,
            )
        self.assertEqual(ctx6.exception.code, 'TRACE_DESTINATION_INVALID')
        self.assertIn('alpha', adapter_wfail_stuck.quarantined)
        self.assertTrue(any(ev['stage'] == 'unknown' and ev['refusal_code'] == 'TEARDOWN_INCOMPLETE' for ev in adapter_wfail_stuck.events))

    def test_refuse_mismatched_and_foreign_containers(self):
        for fault in (
            'wrong_image',
            'mismatched_mount',
            'wrong_network',
            'writable_rootfs',
            'missing_cap_drop',
            'missing_no_new_privs',
        ):
            with self.subTest(fault=fault):
                sub = f'fake-mm-{fault}'
                adapter = self.make_adapter(fault=fault, fake_subdir=sub)
                with self.assertRaises(dmc.ManagedDockerRefused) as ctx:
                    adapter.create(
                        **self.base_meta(),
                        image_id=self.image,
                        exchange_dir=self.exchange,
                        require_recording=False,
                    )
                self.assertEqual(ctx.exception.code, 'MISMATCHED_CONTAINER')
                db = json.loads((self.root / sub / 'containers.json').read_text(encoding='utf-8'))
                self.assertEqual(db, {})
                self.assertNotIn('alpha', adapter.quarantined)

        # Foreign container must be refused BEFORE start AND preserved untouched.
        adapter_foreign = self.make_adapter(fault='foreign_container', fake_subdir='fake-foreign')
        meta_f = self.base_meta(attempt_id='d' * 32, profile_id='alpha')
        with self.assertRaises(dmc.ManagedDockerRefused) as ctx_f:
            adapter_foreign.create(
                **meta_f,
                image_id=self.image,
                exchange_dir=self.exchange,
                require_recording=False,
            )
        self.assertEqual(ctx_f.exception.code, 'FOREIGN_CONTAINER')
        self.assertNotIn('start', [c[0] for c in self.read_calls('fake-foreign')])
        db_f = json.loads((self.root / 'fake-foreign/containers.json').read_text(encoding='utf-8'))
        self.assertEqual(len(db_f), 1)
        self.assertIn('alpha', adapter_foreign.quarantined)
        bundle = adapter_foreign.export_replay_bundle(meta=meta_f, status='unknown', refusal_code='FOREIGN_CONTAINER')
        self.assertEqual(bundle['refusal_code'], 'FOREIGN_CONTAINER')

    def test_unowned_create_labels_do_not_authorize_compensation(self):
        adapter = self.make_adapter(fault='mismatched_label')
        with self.assertRaises(dmc.ManagedDockerRefused) as caught:
            adapter.create(**self.base_meta(), image_id=self.image, exchange_dir=self.exchange, require_recording=False)
        self.assertEqual(caught.exception.code, 'MISMATCHED_CONTAINER')
        self.assertTrue(json.loads((self.root / 'fake/containers.json').read_text()))
        self.assertIn('alpha', adapter.quarantined)
        self.assertFalse({'start', 'stop', 'rm'} & {call[0] for call in self.read_calls()})

    def test_missing_security_posture_fields_refuse_at_each_inspection(self):
        for phase in ('stopped', 'running-1', 'running-2'):
            for field in ('CapDropAll', 'NoNewPrivileges'):
                with self.subTest(phase=phase, field=field):
                    fault = f'omit-{phase}-{field}'
                    adapter = self.make_adapter(fault=fault, fake_subdir=fault)
                    with self.assertRaises(dmc.ManagedDockerRefused) as caught:
                        adapter.create(**self.base_meta(), image_id=self.image, exchange_dir=self.exchange,
                                       require_recording=False)
                    self.assertEqual(caught.exception.code, 'MISMATCHED_CONTAINER')
                    self.assertIn('security posture', caught.exception.detail)
                    ops = [call[0] for call in self.read_calls(fault)]
                    self.assertEqual(ops.count('start'), int(phase != 'stopped'))
                    self.assertNotIn('exec', ops)
                    self.assertEqual(adapter.sessions, {})
                    self.assertFalse(json.loads((self.root / fault / 'containers.json').read_text()))
                    self.assertNotIn('alpha', adapter.quarantined)

    def test_trace_failure_at_each_lifecycle_boundary_refuses_and_checks_retirement(self):
        cases = (
            ('command_started', 2, ''),
            ('command_finished', 3, ''),
            ('recording_stopped', 4, ''),
            ('command_finished', 3, 'teardown_stop_and_rm_leak'),
        )
        for idx, (event, fail_call, fault) in enumerate(cases):
            with self.subTest(event=event, fault=fault):
                calls = 0
                def fail_once(_stream):
                    nonlocal calls
                    calls += 1
                    if calls == fail_call:
                        raise OSError(errno.ENOSPC, f'failed {event}')

                sub = f'fake-trace-{idx}'
                adapter = self.make_adapter(fault=fault, trace_write_hook=fail_once, fake_subdir=sub)
                meta = self.base_meta()
                adapter.create(**meta, image_id=self.image, exchange_dir=self.exchange, trace_destination=self.traces,
                               recording_id=f'rec-stage-{idx}')
                sess = adapter.sessions[meta['capsule_id']]
                early = adapter.export_replay_bundle(meta=meta, status='completed', session=sess)
                self.assertEqual(early['status'], 'unknown')
                self.assertIsNone(early['recording'])
                with self.assertRaises(dmc.ManagedDockerRefused) as caught:
                    adapter.run_command(meta['capsule_id'], job_id='job-trace', argv=['/bin/true'])
                    adapter.teardown(meta['capsule_id'])
                self.assertEqual(caught.exception.code, 'TRACE_DESTINATION_INVALID')
                self.assertIn(event, caught.exception.detail)
                trace_events = [json.loads(line)['event'] for line in sess['trace_path'].read_text().splitlines()]
                self.assertNotIn(event, trace_events)
                self.assertNotIn('recording_stopped', trace_events)
                self.assertEqual(calls, fail_call)
                self.assertEqual('exec' in [call[0] for call in self.read_calls(sub)], event != 'command_started')
                self.assertEqual(bool(json.loads((self.root / sub / 'containers.json').read_text())), bool(fault))
                self.assertEqual('alpha' in adapter.quarantined, bool(fault))
                self.assertEqual(sess['state_path'].exists(), bool(fault))
                self.assertEqual(sess['ram_run_dir'].exists(), bool(fault))
                bundle = adapter.export_replay_bundle(meta=meta, status='completed', session=sess)
                self.assertEqual(bundle['status'], 'unknown' if fault else 'refused')
                self.assertEqual(bundle['refusal_code'], 'TRACE_DESTINATION_INVALID')
                self.assertFalse(any(ev['stage'] == 'recording_stopped' for ev in bundle['events']))
                self.assertIsNone(bundle['recording'])
                self.assertIsNone(bundle['artifact_ref'])
                self.assertEqual(bundle['teardown']['retired'], not fault)

    def test_teardown_preserves_container_when_cid_or_ownership_drifts(self):
        changes = (
            ('Id', 'd' * 64),
            ('metaviewer.owner_id', 'actor-foreign-other'),
            ('metaviewer.surface_id', 'surface-different'),
        )
        for idx, (field, replacement) in enumerate(changes):
            with self.subTest(field=field):
                profile = f'custody-{idx}'
                exchange = self.root / 'profiles' / profile / 'exchange'
                exchange.parent.mkdir(mode=0o700)
                exchange.mkdir(mode=0o700)
                sub = f'fake-{profile}'
                adapter = self.make_adapter(fake_subdir=sub)
                meta = self.base_meta(profile_id=profile)
                binding = adapter.create(**meta, image_id=self.image, exchange_dir=exchange, require_recording=False)
                session = adapter.sessions[meta['capsule_id']]
                path = self.root / sub / 'containers.json'
                db = json.loads(path.read_text())
                record = db[binding['cid']]
                target = record['Labels'] if field.startswith('metaviewer.') else record
                target[field] = replacement
                tampered = json.dumps(db)
                path.write_text(tampered)
                with self.assertRaises(dmc.ManagedDockerRefused) as caught:
                    adapter.teardown(meta['capsule_id'])
                self.assertEqual(caught.exception.code, 'TEARDOWN_INCOMPLETE')
                self.assertFalse({'stop', 'rm'} & {call[0] for call in self.read_calls(sub)})
                self.assertEqual(path.read_text(), tampered)
                self.assertTrue(session['state_path'].exists())
                self.assertTrue(session['ram_run_dir'].exists())
                self.assertIn(profile, adapter.quarantined)
                self.assertFalse(session['teardown_summary']['retired'])

    def test_teardown_rechecks_ownership_after_stop_before_remove(self):
        adapter = self.make_adapter(fault='owner_drift_after_stop')
        meta = self.base_meta()
        binding = adapter.create(**meta, image_id=self.image, exchange_dir=self.exchange, require_recording=False)
        sess = adapter.sessions[meta['capsule_id']]
        with self.assertRaises(dmc.ManagedDockerRefused) as caught:
            adapter.teardown(meta['capsule_id'])
        self.assertEqual(caught.exception.code, 'TEARDOWN_INCOMPLETE')
        ops = [call[0] for call in self.read_calls()]
        self.assertIn('stop', ops)
        self.assertNotIn('rm', ops)
        db = json.loads((self.root / 'fake/containers.json').read_text())
        self.assertEqual(db[binding['cid']]['Labels']['metaviewer.owner_id'], 'actor-foreign-after-stop')
        self.assertTrue(sess['state_path'].exists())
        self.assertIn('alpha', adapter.quarantined)

    def test_partial_creation_preserves_reservation_when_pid_appears_after_remove(self):
        observations = []
        def observe(pid):
            removed = 'rm' in [call[0] for call in self.read_calls()]
            observations.append(removed)
            return ({'pid': pid, 'start_ticks': 827221} if removed else None), None

        adapter = self.make_adapter(fault='partial_crash', pid_observer=observe)
        with self.assertRaises(dmc.ManagedDockerRefused) as caught:
            adapter.create(**self.base_meta(), image_id=self.image, exchange_dir=self.exchange, require_recording=False)
        self.assertEqual(caught.exception.code, 'PARTIAL_CREATION_LEAK')
        self.assertEqual(observations, [False, True])
        self.assertFalse(json.loads((self.root / 'fake/containers.json').read_text()))
        self.assertTrue(any(item['resource_kind'] == 'process' and not item['remediated']
                            and item['retained_quarantine'] for item in caught.exception.leaked))
        self.assertTrue((self.root / 'ram/srf-dk-alpha').is_dir())
        self.assertIn('alpha', adapter.quarantined)
        with self.assertRaises(dmc.ManagedDockerRefused) as retry:
            adapter.create(**self.base_meta(attempt_id='8' * 32), image_id=self.image, exchange_dir=self.exchange,
                           require_recording=False)
        self.assertEqual(retry.exception.code, 'PROFILE_QUARANTINED')

    def test_stale_rename_and_incomplete_exchange_provenance_refuse(self):
        meta = self.base_meta()
        adapter = self.make_adapter()
        adapter.create(**meta, image_id=self.image, exchange_dir=self.exchange, require_recording=False)
        stale = self.exchange / 'z-stale.txt'
        output = self.exchange / 'out.txt'
        stale.write_text('prior job')
        def rename_stale():
            adapter.run_command(meta['capsule_id'], job_id='job-rename', argv=['/bin/mv', stale.name, output.name],
                                cwd='/profile/exchange', expected_artifact_relpath=output.name)

        with self.assertRaises(dmc.ManagedDockerRefused) as small:
            rename_stale()
        self.assertEqual(small.exception.code, 'ARTIFACT_MISMATCH')
        self.assertEqual(output.read_text(), 'prior job')
        output.rename(stale)

        for i in range(256):
            (self.exchange / f'a-{i:03d}').touch()
        before = sum(call[0] == 'exec' for call in self.read_calls())
        with self.assertRaises(dmc.ManagedDockerRefused) as beyond_cap:
            rename_stale()
        self.assertEqual(beyond_cap.exception.code, 'ARTIFACT_MISMATCH')
        self.assertIn('entry limit', beyond_cap.exception.detail)
        self.assertEqual(sum(call[0] == 'exec' for call in self.read_calls()), before)
        self.assertEqual(stale.read_text(), 'prior job')
        self.assertFalse(output.exists())

        (self.exchange / 'a-000').unlink()
        _, artifact = adapter.run_command(
            meta['capsule_id'], job_id='job-at-limit', argv=['/usr/bin/touch', output.name],
            cwd='/profile/exchange', expected_artifact_relpath=output.name,
        )
        self.assertEqual(artifact['job_id'], 'job-at-limit')
        self.assertTrue(adapter.teardown(meta['capsule_id'])['retired'])

    def test_mid_session_full_binding_drift_refused_before_command(self):
        for field, bad_val in (
            ('StartTicks', 999999),
            ('Image', 'sha256:' + '9' * 64),
            ('NetworkMode', 'bridge'),
            ('ReadonlyRootfs', False),
            ('Mounts', [{'Source': '/tmp', 'Destination': '/profile', 'RW': True}]),
        ):
            with self.subTest(field=field):
                sub = f'fake-drift-{field}'
                prof = f'prof-{field.lower()}'
                ex = self.root / 'profiles' / prof / 'exchange'
                ex.mkdir(mode=0o700, parents=True, exist_ok=True)
                ex.parent.chmod(0o700)
                ex.chmod(0o700)
                adapter = self.make_adapter(fake_subdir=sub)
                binding = adapter.create(
                    **self.base_meta(profile_id=prof, capsule_id=f'capsule-{prof}'),
                    image_id=self.image,
                    exchange_dir=ex,
                    require_recording=False,
                )
                db_path = self.root / sub / 'containers.json'
                db = json.loads(db_path.read_text(encoding='utf-8'))
                db[binding['cid']][field] = bad_val
                db_path.write_text(json.dumps(db), encoding='utf-8')
                with self.assertRaises(dmc.ManagedDockerRefused) as ctx:
                    adapter.run_command(f'capsule-{prof}', job_id='job-drift-01', argv=['/bin/true'], cwd='/profile')
                self.assertEqual(ctx.exception.code, 'MISMATCHED_CONTAINER')

    def test_detect_leaked_resources_and_retain_quarantine_on_inventory_inspect_or_pid_errors(self):
        # 1. Compensatable partial creation crash: detects leaked container + PID + RAM dir and cleans them.
        adapter_clean = self.make_adapter(fault='partial_crash', fake_subdir='fake-p1')
        meta1 = self.base_meta(attempt_id='1' * 32)
        with self.assertRaises(dmc.ManagedDockerRefused) as ctx1:
            adapter_clean.create(
                **meta1,
                image_id=self.image,
                exchange_dir=self.exchange,
                require_recording=False,
            )
        self.assertEqual(ctx1.exception.code, 'PARTIAL_CREATION_LEAK')
        kinds1 = {item['resource_kind'] for item in ctx1.exception.leaked}
        self.assertIn('container', kinds1)
        self.assertIn('process', kinds1)
        self.assertIn('mount_or_dir', kinds1)
        self.assertTrue(all(item['remediated'] for item in ctx1.exception.leaked))
        self.assertNotIn('alpha', adapter_clean.quarantined)

        # 2. Unremovable partial creation: detects all 4 resource kinds, retains quarantine, blocks retry.
        adapter_stuck = self.make_adapter(fault='partial_unremovable', fake_subdir='fake-p2')
        meta2 = self.base_meta(attempt_id='2' * 32)
        with self.assertRaises(dmc.ManagedDockerRefused) as ctx2:
            adapter_stuck.create(
                **meta2,
                image_id=self.image,
                exchange_dir=self.exchange,
                require_recording=False,
            )
        self.assertEqual(ctx2.exception.code, 'PARTIAL_CREATION_LEAK')
        kinds2 = {item['resource_kind'] for item in ctx2.exception.leaked}
        self.assertEqual(kinds2, {'container', 'process', 'state_file', 'mount_or_dir'})
        self.assertTrue(any(not item['remediated'] and item['retained_quarantine'] for item in ctx2.exception.leaked))
        self.assertIn('alpha', adapter_stuck.quarantined)

        with self.assertRaises(dmc.ManagedDockerRefused) as ctx_retry:
            adapter_stuck.create(
                **self.base_meta(attempt_id='3' * 32),
                image_id=self.image,
                exchange_dir=self.exchange,
                require_recording=False,
            )
        self.assertEqual(ctx_retry.exception.code, 'PROFILE_QUARANTINED')

        # 3. Partial creation while inventory (ps) fails: fake container remains present AND quarantine is RETAINED.
        ex_inv = self.root / 'profiles/beta/exchange'
        ex_inv.mkdir(mode=0o700, parents=True)
        ex_inv.parent.chmod(0o700)
        ex_inv.chmod(0o700)
        adapter_inv = self.make_adapter(fault='partial_inventory_fail', fake_subdir='fake-inv')
        meta_inv = self.base_meta(attempt_id='4' * 32, profile_id='beta', capsule_id='capsule-beta-01')
        with self.assertRaises(dmc.ManagedDockerRefused) as ctx_inv:
            adapter_inv.create(
                **meta_inv,
                image_id=self.image,
                exchange_dir=ex_inv,
                require_recording=False,
            )
        self.assertEqual(ctx_inv.exception.code, 'PARTIAL_CREATION_LEAK')
        db_inv = json.loads((self.root / 'fake-inv/containers.json').read_text(encoding='utf-8'))
        self.assertEqual(len(db_inv), 1)
        self.assertTrue(
            any(x['resource_kind'] == 'container' and not x['remediated'] and x['retained_quarantine'] for x in ctx_inv.exception.leaked)
        )
        self.assertIn('beta', adapter_inv.quarantined)
        self.assertTrue(any(ev['stage'] == 'unknown' and ev['refusal_code'] == 'TEARDOWN_INCOMPLETE' for ev in adapter_inv.events))

        # 4. Partial creation while inspect or PID observation fails also retains quarantine.
        for obs_fault, prof in (('partial_inspect_fail', 'gamma'), ('partial_pid_observe_fail', 'delta')):
            with self.subTest(obs_fault=obs_fault):
                ex_p = self.root / 'profiles' / prof / 'exchange'
                ex_p.mkdir(mode=0o700, parents=True)
                ex_p.parent.chmod(0o700)
                ex_p.chmod(0o700)
                adapter_obs = self.make_adapter(fault=obs_fault, fake_subdir=f'fake-{prof}')
                with self.assertRaises(dmc.ManagedDockerRefused) as ctx_obs:
                    adapter_obs.create(
                        **self.base_meta(attempt_id='5' * 32, profile_id=prof, capsule_id=f'capsule-{prof}'),
                        image_id=self.image,
                        exchange_dir=ex_p,
                        require_recording=False,
                    )
                self.assertEqual(ctx_obs.exception.code, 'PARTIAL_CREATION_LEAK')
                self.assertIn(prof, adapter_obs.quarantined)
                self.assertTrue(any(ev['stage'] == 'unknown' and ev['refusal_code'] == 'TEARDOWN_INCOMPLETE' for ev in adapter_obs.events))

        # 5. Teardown with inventory failure or PID observation error refuses TEARDOWN_INCOMPLETE and retains quarantine.
        for td_mode, prof in (('ps_fail', 'eps'), ('pid_err', 'zeta')):
            with self.subTest(td_mode=td_mode):
                ex_t = self.root / 'profiles' / prof / 'exchange'
                ex_t.mkdir(mode=0o700, parents=True)
                ex_t.parent.chmod(0o700)
                ex_t.chmod(0o700)
                adapter_td = self.make_adapter(fake_subdir=f'fake-{prof}')
                adapter_td.create(
                    **self.base_meta(attempt_id='6' * 32, profile_id=prof, capsule_id=f'capsule-{prof}'),
                    image_id=self.image,
                    exchange_dir=ex_t,
                    require_recording=False,
                )
                if td_mode == 'ps_fail':
                    adapter_td.fault = 'ps_fail'
                else:
                    adapter_td.fault = 'pid_observe_fail'
                with self.assertRaises(dmc.ManagedDockerRefused) as ctx_td:
                    adapter_td.teardown(f'capsule-{prof}')
                self.assertEqual(ctx_td.exception.code, 'TEARDOWN_INCOMPLETE')
                self.assertIn(prof, adapter_td.quarantined)

    def test_bounded_argv_cwd_env_stale_artifact_and_exchange_replacement_controls(self):
        adapter = self.make_adapter()
        adapter.create(
            **self.base_meta(),
            image_id=self.image,
            exchange_dir=self.exchange,
            require_recording=False,
        )
        bad_cases = [
            ({'job_id': 'job-1', 'argv': []}, 'INVALID_ARGV'),
            ({'job_id': 'job-2', 'argv': ['relative-bin']}, 'INVALID_ARGV'),
            ({'job_id': 'job-3', 'argv': ['/bin/echo', 'nul\x00byte']}, 'INVALID_ARGV'),
            ({'job_id': 'job-4', 'argv': ['/bin/echo'] + ['x'] * 64}, 'INVALID_ARGV'),
            ({'job_id': 'job-5', 'argv': ['/bin/echo'], 'cwd': '/etc'}, 'INVALID_CWD'),
            ({'job_id': 'job-6', 'argv': ['/bin/echo'], 'cwd': '/profile/../etc'}, 'INVALID_CWD'),
            ({'job_id': 'job-7', 'argv': ['/bin/echo'], 'cwd': 'relative'}, 'INVALID_CWD'),
            ({'job_id': 'job-8', 'argv': ['/bin/echo'], 'env': {'LD_PRELOAD': '/bad.so'}}, 'INVALID_ENV'),
            ({'job_id': 'job-9', 'argv': ['/bin/echo'], 'env': {'PYTHONHOME': '/tmp'}}, 'INVALID_ENV'),
            ({'job_id': 'job-10', 'argv': ['/bin/echo'], 'env': {'DOCKER_HOST': 'tcp://127.0.0.1:2375'}}, 'INVALID_ENV'),
        ]
        for kwargs, expected_code in bad_cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(dmc.ManagedDockerRefused) as ctx:
                    adapter.run_command('capsule-alpha-01', **kwargs)
                self.assertEqual(ctx.exception.code, expected_code)

        # Symlink & hardlink artifact negative controls.
        outside = self.root / 'outside.txt'
        outside.write_bytes(b'outside')
        (self.exchange / 'symlink.txt').symlink_to(outside)
        with self.assertRaises(dmc.ManagedDockerRefused) as sym_ctx:
            adapter.run_command(
                'capsule-alpha-01',
                job_id='job-sym',
                argv=['/bin/true'],
                cwd='/profile/exchange',
                expected_artifact_relpath='symlink.txt',
            )
        self.assertEqual(sym_ctx.exception.code, 'ARTIFACT_MISMATCH')

        real_file = self.exchange / 'orig.txt'
        real_file.write_bytes(b'data')
        os.link(real_file, self.exchange / 'hardlink.txt')
        with self.assertRaises(dmc.ManagedDockerRefused) as hl_ctx:
            adapter.run_command(
                'capsule-alpha-01',
                job_id='job-hl',
                argv=['/bin/true'],
                cwd='/profile/exchange',
                expected_artifact_relpath='hardlink.txt',
            )
        self.assertEqual(hl_ctx.exception.code, 'ARTIFACT_MISMATCH')

        # Stale pre-existing file & inode on a no-op command must be refused!
        stale = self.exchange / 'stale.txt'
        stale.write_bytes(b'preexisting-stale-content\n')
        with self.assertRaises(dmc.ManagedDockerRefused) as stale_ctx:
            adapter.run_command(
                'capsule-alpha-01',
                job_id='job-review-artifact',
                argv=['/bin/true'],
                cwd='/profile/exchange',
                expected_artifact_relpath='stale.txt',
            )
        self.assertEqual(stale_ctx.exception.code, 'ARTIFACT_MISMATCH')

        # Prior job output cannot be re-attributed to a subsequent no-op job!
        _, fresh_art = adapter.run_command(
            'capsule-alpha-01',
            job_id='job-produce-01',
            argv=['/usr/bin/python3', '-c', "from pathlib import Path; Path('job1.txt').write_text('from-job-1\\n')"],
            cwd='/profile/exchange',
            expected_artifact_relpath='job1.txt',
        )
        self.assertEqual(fresh_art['job_id'], 'job-produce-01')
        with self.assertRaises(dmc.ManagedDockerRefused) as reuse_ctx:
            adapter.run_command(
                'capsule-alpha-01',
                job_id='job-noop-02',
                argv=['/bin/true'],
                cwd='/profile/exchange',
                expected_artifact_relpath='job1.txt',
            )
        self.assertEqual(reuse_ctx.exception.code, 'ARTIFACT_MISMATCH')

        # Failed command (non-zero exit) cannot claim an artifact even if it wrote bytes before failing!
        with self.assertRaises(dmc.ManagedDockerRefused) as fail_art_ctx:
            adapter.run_command(
                'capsule-alpha-01',
                job_id='job-fail-art',
                argv=['/usr/bin/python3', '-c', "from pathlib import Path, sys; Path('bad.txt').write_text('x'); raise SystemExit(2)"],
                cwd='/profile/exchange',
                expected_artifact_relpath='bad.txt',
            )
        self.assertEqual(fail_art_ctx.exception.code, 'ARTIFACT_MISMATCH')

        # Directory replacement control (swapping <profile>/exchange inode before or during read) must be refused!
        old_ex = self.root / 'profiles/alpha/exchange-old'
        self.exchange.rename(old_ex)
        self.exchange.mkdir(mode=0o700)
        self.exchange.chmod(0o700)
        try:
            with self.assertRaises(dmc.ManagedDockerRefused) as repl_pre_ctx:
                adapter.run_command(
                    'capsule-alpha-01',
                    job_id='job-dir-replaced-pre',
                    argv=['/usr/bin/python3', '-c', "from pathlib import Path; Path('out.txt').write_text('hi\\n')"],
                    cwd='/profile/exchange',
                    expected_artifact_relpath='out.txt',
                )
            self.assertEqual(repl_pre_ctx.exception.code, 'ARTIFACT_MISMATCH')
        finally:
            shutil.rmtree(self.exchange)
            old_ex.rename(self.exchange)

        # Mid-command directory replacement (swapping exchange_dir while command runs, before host read) must also refuse!
        swap_helper = self.root / 'swap_exchange.py'
        swap_helper.write_text(
            "from pathlib import Path\n"
            f"ex = Path({str(self.exchange)!r})\n"
            f"bak = Path({str(self.root / 'profiles/alpha/exchange-mid-bak')!r})\n"
            "ex.rename(bak)\n"
            "ex.mkdir(mode=0o700)\n"
            "ex.chmod(0o700)\n"
            "(ex / 'forged.txt').write_text('forged\\n')\n",
            encoding='utf-8',
        )
        with self.assertRaises(dmc.ManagedDockerRefused) as repl_mid_ctx:
            adapter.run_command(
                'capsule-alpha-01',
                job_id='job-dir-replaced-mid',
                argv=['/usr/bin/python3', str(swap_helper)],
                cwd='/profile',
                expected_artifact_relpath='forged.txt',
            )
        self.assertEqual(repl_mid_ctx.exception.code, 'ARTIFACT_MISMATCH')

        adapter.teardown('capsule-alpha-01')

    def test_recorded_exec_group_refuses_a_reused_leader(self):
        recorded = {'pid': 4242, 'start_ticks': 100}
        changed = {**recorded, 'start_ticks': 101}
        with patch.object(dmc.os, 'getpgid', return_value=recorded['pid']), \
                patch.object(dmc, 'observe_proc_pid', return_value=(changed, None)), \
                patch.object(dmc.os, 'killpg') as send:
            with self.assertRaises(PermissionError):
                dmc.ManagedDockerAdapter._signal_exec_group(recorded, signal.SIGTERM)
            send.assert_not_called()

    def test_cancellation_and_process_kill_inside_unshare_pid_namespace(self):
        script = """
import json, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from tools import docker_managed_contract as dmc

for fault_mode in ('', 'exec_wrapper_drop_payload', 'trace_cancel'):
    with tempfile.TemporaryDirectory(prefix='mv-pidns-') as tmp:
        root = Path(tmp).resolve()
        root.chmod(0o700)
        for rel in ('bin', 'state', 'ram', 'traces', 'fake', 'profiles/ns/exchange'):
            p = root / rel
            p.mkdir(mode=0o700, parents=True, exist_ok=True)
            p.chmod(0o700)
        (root / 'profiles').chmod(0o700)
        (root / 'profiles/ns').chmod(0o700)
        cli = dmc.install_disposable_cli(root / 'bin')
        adapter = dmc.ManagedDockerAdapter(
            capability=dmc.default_capability('aarch64'),
            cli_path=cli,
            state_root=root / 'state',
            ram_root=root / 'ram',
            fake_state_dir=root / 'fake',
            fault=fault_mode,
        )
        meta = {
            'attempt_id': '9' * 32,
            'capsule_id': 'capsule-ns-01',
            'surface_id': 'surface-ns-01',
            'profile_id': 'ns',
            'owner_id': 'actor-ns-01',
            'generation': 1,
        }
        adapter.create(
            **meta,
            image_id='sha256:' + '2' * 64,
            exchange_dir=root / 'profiles/ns/exchange',
            require_recording=True,
            recording_id='rec-ns-01',
            trace_destination=root / 'traces',
        )
        sess = adapter.sessions['capsule-ns-01']
        holder = {}
        payload_argv = (
            ['/usr/bin/python3', '-c', 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)']
            if fault_mode == 'exec_wrapper_drop_payload'
            else ['/bin/sleep', '30']
        )
        trace_calls = []
        if fault_mode == 'trace_cancel':
            def fail_cancel(_stream):
                trace_calls.append(True)
                if len(trace_calls) == 2:
                    raise OSError('simulated command_cancelled write failure')
            adapter.trace_write_hook = fail_cancel

        def worker():
            try:
                holder['res'] = adapter.run_command(
                    'capsule-ns-01',
                    job_id='job-sleep-ns',
                    argv=payload_argv,
                    cwd='/profile',
                    timeout_ms=15000,
                )
            except dmc.ManagedDockerRefused as exc:
                holder['error'] = exc
        t = threading.Thread(target=worker)
        t.start()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if (root / 'fake/last_exec_pid.json').exists():
                try:
                    adapter.cancel_command('capsule-ns-01', 'job-sleep-ns')
                    break
                except dmc.ManagedDockerRefused:
                    pass
            time.sleep(0.02)
        t.join(timeout=5.0)
        if fault_mode == 'trace_cancel':
            assert 'res' not in holder and holder['error'].code == 'TRACE_DESTINATION_INVALID', holder
            assert len(trace_calls) == 2
            record = json.loads((root / 'fake/last_exec_pid.json').read_text())
            payload = {'pid': record['pid'], 'start_ticks': record['start_ticks']}
            wrapper = record['wrapper_pid']
            assert payload['pid'] != wrapper['pid']
            assert dmc.read_proc_pid(payload['pid']) != payload
            assert dmc.read_proc_pid(wrapper['pid']) != wrapper
            assert sess['teardown_summary']['retired'] is True
            bundle = adapter.export_replay_bundle(meta=meta, status='cancelled', session=sess)
            assert bundle['status'] == 'refused' and bundle['recording'] is None
            trace = sess['trace_path'].read_text()
            assert 'command_cancelled' not in trace and 'recording_stopped' not in trace
            continue
        cmd_sum, art = holder['res']
        assert cmd_sum['cause'] == 'cancel', cmd_sum
        assert art is None
        exec_pid = cmd_sum['exec_pid']
        wrapper_pid = sess['last_wrapper_pid']
        assert exec_pid is not None and wrapper_pid is not None
        assert exec_pid['pid'] != wrapper_pid['pid']
        assert dmc.read_proc_pid(exec_pid['pid']) != exec_pid
        assert dmc.read_proc_pid(wrapper_pid['pid']) != wrapper_pid
        td = adapter.teardown('capsule-ns-01')
        assert td['retired'] is True
        bundle = adapter.export_replay_bundle(meta=meta, status='cancelled', session=sess)
        assert bundle['status'] == 'cancelled'
print('UNSHARE_CANCEL_OK')
"""
        proc = subprocess.run(
            ['unshare', '-Urpf', '--mount-proc', sys.executable, '-c', script, str(ROOT)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('UNSHARE_CANCEL_OK', proc.stdout)


if __name__ == '__main__':
    unittest.main()
