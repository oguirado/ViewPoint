"""G11: exercise the native owner with synthetic VMM and guest transport."""

import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from .controller import Controller
from .native import Native, pin
from .recovery import ledger_records, validate_history
from .test_controller import BIND, following, req, runreq
from .test_native import CONFIG


class ScalerC7(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir='/dev/shm')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runtime = self.root / 'native'
        self.runtime.mkdir(mode=0o700)
        cgroup = self.root / 'newton-ia.slice'
        cgroup.mkdir()
        self.native = Native({**CONFIG, 'external_cgroup': str(cgroup)})
        self.native.root = self.runtime
        stat = self.runtime.stat()
        self.native.directory_identity = (stat.st_dev, stat.st_ino)
        self.native.ledger = os.open(self.runtime / 'ledger.jsonl', os.O_WRONLY | os.O_CREAT, 0o600)
        self.addCleanup(os.close, self.native.ledger)
        for name, mode in (('fc', 0o500), ('Image', 0o400), ('initrd.gz', 0o400)):
            path = self.runtime / name
            path.write_bytes(name.encode())
            path.chmod(mode)
        self.native.record('allocate', 'sealed', {'sha256': self.native._seal_allocation()})
        files = {}
        for field, suffix in (('state', '.state'), ('memory', '.mem')):
            path = self.runtime / ('point-one' + suffix)
            path.write_bytes(field.encode())
            path.chmod(0o600)
            files[field] = pin(path)
        self.native.points['point-one'] = {
            **files, 'point_id': 'point-one', 'created_order': 1, 'created_mono_ns': 1,
            'compatibility_hash': self.native.compatibility, 'counter': 1,
        }
        self.native.record('mark', 'intent', {'point_id': 'point-one', 'victim': None})
        self.native.record('mark', 'published',
                           {'point': self.native.points['point-one'], 'victim': None})
        self.parent = Mock(stdout=None)
        self.parent.poll.return_value = None
        self.native.process = self.parent
        self.native.fences = 1
        self.native.paused = True
        self.native._api = Mock()
        self.native._spawn = Mock(side_effect=self.spawn)
        self.owner = Controller(CONFIG, self.native)
        self.owner.current = BIND.copy()
        self.owner.phase = 'paused'

    def spawn(self):
        self.native.process = Mock(stdout=None)
        self.native.process.poll.return_value = None
        self.native.fences = 0
        self.native.close_forced = None

    def restore(self):
        return self.owner.request(req('restore', point_id='point-one'), next_binding=following())

    def test_g11_disk_and_version_tamper_preserve_running_parent(self):
        for name in ('point-one.mem', 'point-one.state', 'initrd.gz', 'Image', 'fc'):
            with self.subTest(artifact=name):
                path = self.runtime / name
                data = path.read_bytes()
                mode = path.stat().st_mode & 0o777
                path.chmod(0o600)
                path.write_bytes(bytes(value ^ 1 for value in data))
                path.chmod(mode)
                try:
                    with patch('rewind_runtime.native.checks.cleanup_process') as cleanup:
                        with self.assertRaises(RuntimeError):
                            self.restore()
                        cleanup.assert_not_called()
                finally:
                    path.chmod(0o600)
                    path.write_bytes(data)
                    path.chmod(mode)
                self.assertEqual(self.owner.current, BIND)
                self.assertEqual(self.owner.phase, 'paused')
                self.assertIsNone(self.parent.poll())
                self.native._spawn.assert_not_called()
                self.native._api.assert_not_called()

    def test_g11_live_parent_cannot_be_replaced(self):
        with patch('rewind_runtime.native.checks.cleanup_process', return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'closure unproved'):
                self.restore()
        self.native._spawn.assert_not_called()
        self.native._api.assert_not_called()
        self.assertEqual(self.owner.status()['ownership'], 'held')
        self.assertFalse(self.owner.recoverable)
        self.assertIsNone(self.parent.poll())

    def test_g11_late_integrity_failure_preserves_parent(self):
        quiesce = self.native.quiesce

        def tamper_after_preflight():
            quiesce()
            (self.runtime / 'point-one.mem').write_bytes(b'changed')

        def reap(process, *_):
            process.poll.return_value = 0
            return True

        with patch.object(self.native, 'quiesce', side_effect=tamper_after_preflight), \
             patch('rewind_runtime.native.checks.cleanup_process', side_effect=reap) as cleanup:
            with self.assertRaisesRegex(RuntimeError, 'point changed'):
                self.restore()
            self.assertIsNone(self.parent.poll(), 'late verification failure stopped the original VM')
            cleanup.assert_not_called()

        self.assertIs(self.native.process, self.parent)
        self.assertEqual(self.owner.status()['ownership'], 'held')
        self.assertEqual(self.owner.phase, 'uncertain')
        self.assertFalse(self.owner.recoverable)
        self.native._spawn.assert_not_called()
        self.native._api.assert_not_called()

    def test_g11_publication_with_lost_completion_stays_fenced(self):
        effect = self.root / 'external-effect'
        original = runreq()
        wire_binding = {key: BIND[key] for key in ('workload_id', 'generation', 'reservation_id')}
        wire = Mock()
        wire.receive.side_effect = [
            (5, {**wire_binding, 'kind': 'accepted', 'request_id': original['request_id'], 'op': 'exec'}, b''),
            (5, {**wire_binding, 'kind': 'job_finished', 'request_id': original['request_id'],
                 'job_id': original['params']['job_id'], 'job_empty': True,
                 'stdout_sent_bytes': 0, 'stderr_sent_bytes': 0}, b''),
        ]

        def publish(*args, **kwargs):
            history = ledger_records((self.runtime / 'ledger.jsonl').read_bytes())
            self.assertEqual((history[-1]['op'], history[-1]['stage']), ('run', 'intent'))
            with effect.open('ab') as output:
                output.write(b'publication\n')
                output.flush()
                os.fsync(output.fileno())

        record = self.native.record

        def lose_completion(op, stage, data=None):
            if (op, stage) == ('run', 'complete'):
                with patch('rewind_runtime.native.os.write', side_effect=OSError('lost completion write')):
                    return record(op, stage, data)
            return record(op, stage, data)

        self.owner.phase = 'ready'
        self.native.stream = wire
        wire.send.side_effect = publish
        with patch.object(self.native, 'record', side_effect=lose_completion):
            with self.assertRaisesRegex(OSError, 'lost completion write'):
                self.owner.run(original)

        with self.assertRaises(RuntimeError):
            self.restore()
        for replay in (original, {**original, 'request_id': 'request-reminted',
                                 'params': {**original['params'], 'job_id': 'job-reminted'}}):
            with self.assertRaises(RuntimeError):
                self.owner.run(replay)
        self.assertEqual(self.owner.status()['phase'], 'uncertain')
        self.assertEqual(self.owner.status()['ownership'], 'held')
        self.native._spawn.assert_not_called()
        wire.send.assert_called_once()
        self.assertEqual(effect.read_bytes().splitlines(), [b'publication'])
        history = ledger_records((self.runtime / 'ledger.jsonl').read_bytes())
        self.assertEqual([row['stage'] for row in history if row['op'] == 'run'], ['intent'])
        with self.assertRaisesRegex(RuntimeError, 'operation incomplete'):
            validate_history(history, CONFIG['owner_id'])
        self.assertIsNone(self.owner.status()['last_job'], 'uncommitted completion was visible to callers')

    def test_g11_interrupted_restore_and_stale_channel_preserve_one_effect(self):
        effect = self.root / 'external-effect'
        original = runreq()
        old_wire = Mock()
        old_binding = {key: BIND[key] for key in ('workload_id', 'generation', 'reservation_id')}
        old_wire.receive.side_effect = [
            (5, {**old_binding, 'kind': 'accepted', 'request_id': original['request_id'], 'op': 'exec'}, b''),
            (5, {**old_binding, 'kind': 'job_finished', 'request_id': original['request_id'],
                 'job_id': original['params']['job_id'], 'job_empty': True,
                 'stdout_sent_bytes': 0, 'stderr_sent_bytes': 0}, b''),
        ]

        def publish(*args, **kwargs):
            with effect.open('ab') as output:
                output.write(b'publication\n')
                output.flush()
                os.fsync(output.fileno())

        def reap(process, *_):
            process.poll.return_value = 0
            return True

        self.owner.phase = 'ready'
        self.native.stream = old_wire
        old_wire.send.side_effect = publish
        self.owner.run(original)
        with patch.object(self.native, 'wait_fence') as pause_fence:
            self.owner.request(req('pause'))
            pause_fence.assert_called_once()
        old_wire.close.assert_called_once()
        self.native._api.side_effect = OSError('interrupted snapshot load')
        with patch('rewind_runtime.native.checks.cleanup_process', side_effect=reap), \
             patch.object(self.native, 'wait_fence') as fence:
            with self.assertRaisesRegex(OSError, 'interrupted snapshot load'):
                self.restore()
            self.assertEqual(self.owner.phase, 'uncertain')
            self.assertTrue(self.owner.recoverable)
            self.assertIsNone(self.native.stream)
            self.assertEqual(self.native.process.poll(), 0)
            with self.assertRaises(RuntimeError):
                self.owner.run(original)

            self.native._api.side_effect = None
            new_wire = Mock()
            newest = {**following(), 'generation': 3, 'authority_epoch': 3,
                      'session_id': 'session-third', 'reservation_id': 'reservation-third'}

            def ready(_):
                self.native.stream = new_wire
                return 1

            recovery = req('restore', point_id='point-one', generation=2, authority_epoch=2)
            recovery['request_id'] = 'request-recover'
            with patch.object(self.native, 'reset', side_effect=ready):
                self.owner.request(recovery, next_binding=newest)
            fence.assert_not_called()

        self.assertEqual(self.owner.phase, 'ready')
        recovery_replay = {**recovery, 'params': {**recovery['params'], 'generation': 3, 'authority_epoch': 3}}
        fourth = {**newest, 'generation': 4, 'authority_epoch': 4,
                  'session_id': 'session-fourth', 'reservation_id': 'reservation-fourth'}
        with self.assertRaisesRegex(RuntimeError, 'replay') as refusal:
            self.owner.request(recovery_replay, next_binding=fourth)
        self.assertEqual(refusal.exception.action, {
            'reason': 'request replay/capacity', 'retry_after': None, 'next_command': 'status',
        })
        self.assertEqual(self.native._spawn.call_count, 2)
        with self.assertRaises((RuntimeError, ValueError)):
            self.owner.run(original)
        replay = {**original, 'params': {**original['params'], 'generation': 3}}
        with self.assertRaisesRegex(RuntimeError, 'replay'):
            self.owner.run(replay)
        new_wire.send.assert_not_called()
        old_wire.send.assert_called_once()
        self.assertEqual(effect.read_bytes().splitlines(), [b'publication'])
        history = ledger_records((self.runtime / 'ledger.jsonl').read_bytes())
        self.assertEqual(sum((row['op'], row['stage']) == ('run', 'complete') for row in history), 1)
        self.assertEqual(sum((row['op'], row['stage']) == ('restore', 'owner_complete') for row in history), 1)

    def test_g11_failed_reset_commit_does_not_expose_guest_stream(self):
        self.native.paused = False
        transport = Mock()
        wire = Mock()
        binding = following()
        reply = bytearray()

        def send_reset(raw):
            request = json.loads(raw[8:])
            body = json.dumps({
                **{key: request[key] for key in ('session_id', 'authority_epoch',
                                                'command_generation', 'challenge')},
                'schema': 'rewind_guest_reset/v0.2', 'op': 'reseeded',
                'guest_nonce': 'a' * 64, 'counter': 1, 'commands_fenced': True,
            }).encode()
            reply.extend(b'RWR1' + struct.pack('>I', len(body)) + body)

        def receive(size):
            result = bytes(reply[:size])
            del reply[:size]
            return result

        transport.sendall.side_effect = send_reset
        transport.recv.side_effect = receive
        wire.receive.return_value = (5, {'kind': 'ready', **{
            key: binding[key] for key in ('workload_id', 'generation', 'reservation_id')
        }}, b'')
        with patch('rewind_runtime.native.checks.connect_guest', return_value=transport), \
             patch('rewind_runtime.native.FramedSocket', return_value=wire), \
             patch.object(self.native, 'record', side_effect=[None, OSError('settlement write failed')]):
            with self.assertRaisesRegex(OSError, 'settlement write failed'):
                self.native.reset(binding)
        transport.close.assert_called_once()
        self.assertIsNone(self.native.stream)
