"""Synthetic backend/transport only. Never starts a VMM or calls KVM."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from tools import rewind_runner
from . import controller
from .controller import Controller

CONFIG={'owner_id':'actor-test'}
BIND={'owner_id':'actor-test','workload_id':'workload-test','reservation_id':'reservation-one','generation':1,'authority_epoch':1,'session_id':'session-one'}
def following():return {**BIND,'generation':2,'authority_epoch':2,'reservation_id':'reservation-two','session_id':'session-two'}
def req(op,**params):return {'schema':'rewind_request/v0.2','request_id':'request-'+op,'op':op,'params':{k:BIND[k] for k in ('workload_id','generation','authority_epoch')}|params}
def runreq():return {'schema':'guest_command_request/v0.2','request_id':'request-run','op':'run','params':{'workload_id':'workload-test','generation':1,'job_id':'job-test','command_utf8':'printf hi','cwd':'','stdin_b64':'','timeout_ms':100}}

class Fake:
    def __init__(self):self.points={};self.stream=None;self.process=None;self.calls=[]
    def record(self,*args):self.calls.append(args)
    def allocate(self):self.calls.append('allocate')
    def reset(self,binding):self.calls.append('reset');return 1
    def pause(self):self.calls.append('pause')
    def snapshot(self,p):self.points[p]={'point_id':p};return self.points[p]
    def finalize_mark(self,p):pass
    def rollback_mark(self,p):pass
    def verify_point(self,p):
        if p not in self.points:raise RuntimeError('unknown point')
    prepare_restore = verify_point
    def quiesce(self):self.calls.append('quiesce')
    def restore(self,p):self.calls.append('restore')
    def resume_native(self):self.calls.append('resume')
    def stop(self):self.calls.append('stop');return {'closed':True}

class Tests(unittest.TestCase):
    def owner(self):
        native=Fake();owner=Controller(CONFIG,native);owner.create(BIND);return owner,native
    def test_pause_mark_resume(self):
        owner,native=self.owner();owner.request(req('pause'))
        owner.request(req('mark',label='first'),point_id='point-one')
        self.assertEqual(owner.phase,'paused');owner.request(req('resume'),next_binding=following())
        self.assertEqual(owner.current['authority_epoch'],2);self.assertEqual(owner.phase,'ready')
    def test_foreign_and_malformed_binding_before_allocation(self):
        for bad in ({**BIND,'owner_id':'actor-foreign'},{**BIND,'generation':True}):
            native=Fake();owner=Controller(CONFIG,native)
            with self.assertRaises(RuntimeError):owner.create(bad)
            self.assertNotIn('allocate',native.calls)
    def test_stale_resume_before_effect(self):
        owner,native=self.owner();owner.request(req('pause'))
        with self.assertRaises(RuntimeError):owner.request(req('resume'),next_binding=BIND)
        self.assertNotIn('resume',native.calls);self.assertEqual(owner.phase,'paused')
    def test_missing_point_before_old_close(self):
        owner,native=self.owner()
        with self.assertRaises(RuntimeError):owner.request(req('restore',point_id='point-missing'),next_binding=following())
        self.assertNotIn('restore',native.calls);self.assertNotIn('quiesce',native.calls)
    def test_failed_pause_unknown_and_stop(self):
        owner,native=self.owner();native.pause=Mock(side_effect=OSError('synthetic'))
        with self.assertRaises(OSError):owner.request(req('pause'))
        self.assertEqual(owner.phase,'uncertain')
        with self.assertRaises(RuntimeError):owner.request(req('mark',label='x'),point_id='point-one')
        self.assertEqual(owner.stop()['ownership'],'released')
    def test_request_replay(self):
        owner,native=self.owner();owner.request(req('pause'))
        repeated=req('mark',label='x');repeated['request_id']='request-pause'
        with self.assertRaises(RuntimeError):owner.request(repeated,point_id='point-one')
        self.assertFalse(native.points)
    def test_bounded_command_output(self):
        owner,native=self.owner();binding={k:BIND[k] for k in ('workload_id','generation','reservation_id')}
        rows=[(5,{'kind':'accepted',**binding,'request_id':'request-run','op':'exec'},b''),
            (5,{'kind':'output',**binding,'request_id':'request-run','job_id':'job-test','stream':'stderr','chunk_index':0},b'err'),
            (5,{'kind':'job_finished',**binding,'request_id':'request-run','job_id':'job-test','job_empty':True,'stdout_sent_bytes':0,'stderr_sent_bytes':3,'exit_code':7},b'')]
        wire=Mock();wire.receive.side_effect=rows;native.stream=wire
        value=owner.run(runreq());self.assertEqual(value['stderr'],b'err');self.assertEqual(value['terminal']['exit_code'],7)
        self.assertEqual(owner.phase,'ready')
    def test_stop_unblocks_single_reader_and_cannot_publish_ready(self):
        owner,native=self.owner();entered=threading.Event();closed=threading.Event();errors=[]
        class Wire:
            def send(self,*args,**kwargs):pass
            def receive(self,**kwargs):entered.set();closed.wait(1);raise OSError('closed synthetic transport')
        native.stream=Wire()
        native.stop=lambda:(closed.set() or {'closed':True})
        def execute():
            try:owner.run(runreq())
            except BaseException as error:errors.append(error)
        thread=threading.Thread(target=execute);thread.start();self.assertTrue(entered.wait(1))
        with self.assertRaises(RuntimeError):owner.request(req('pause'))
        owner.stop();thread.join(1);self.assertFalse(thread.is_alive());self.assertEqual(owner.phase,'stopped');self.assertEqual(len(errors),1)
    def test_stop_fence_returns_status_action_without_native_dispatch(self):
        owner, native = self.owner()
        owner.stop_requested.set()
        owner.phase = 'stopping'
        with self.assertRaisesRegex(RuntimeError, 'owner stopping') as refusal:
            owner.request(req('pause'))
        self.assertEqual(refusal.exception.action, {
            'reason': 'owner stopping', 'retry_after': None, 'next_command': 'status',
        })
        self.assertEqual(owner.status()['ownership'], 'held')
        self.assertFalse(owner.ids)
        self.assertFalse(owner.lock.locked())
        self.assertEqual(native.calls, ['allocate', 'reset'])

    def runner(self):
        native = Fake()
        native.compatibility = 'a' * 64
        native.mapped = None
        owner = Controller(CONFIG, native)
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        events = []
        adapter = rewind_runner.Adapter(owner, BIND['session_id'], state.name, owner.contracts, events.append)
        self.addCleanup(os.close, adapter.journal)
        packet = {'binding': BIND, 'point_id': '', 'public_reservation': BIND['reservation_id']}
        adapter.submit({**packet, 'request': {
            'schema': 'guest_command_request/v0.2', 'request_id': 'request-create',
            'op': 'create', 'params': {'profile_id': 'guest-command-arm64-v1'},
        }})
        self.assertEqual(events[-1]['event'], 'ready')
        return adapter, packet, events

    def test_runner_reports_stop_fence_to_rewind_caller(self):
        adapter, packet, events = self.runner()
        owner = adapter.backend
        owner.stop_requested.set()
        owner.phase = 'stopping'
        adapter.stopping = True
        request = req('pause')
        adapter.submit({**packet, 'request': request})
        rewind_events = [event for event in events if event['request_id'] == request['request_id']]
        self.assertEqual([event['event'] for event in rewind_events], ['accepted', 'outcome_unknown'])
        result = rewind_events[-1]
        self.assertEqual(result['data'], {'op': 'pause', 'code': 'CLOSURE'})
        self.assertEqual(result['session']['ownership'], 'held')
        self.assertEqual(owner.native.calls, ['allocate', 'reset'])

    def test_runner_settles_queued_rewind_before_stop_release(self):
        native = Fake()
        native.compatibility = 'a' * 64
        native.mapped = None
        ready = threading.Event()
        stop_progress = threading.Event()
        stop_terminal = threading.Event()
        events = []
        threads = []
        next_binding = following()
        packet = {'binding': BIND, 'point_id': '', 'public_reservation': BIND['reservation_id']}
        create = {**packet, 'request': {
            'schema': 'guest_command_request/v0.2', 'request_id': 'request-create',
            'op': 'create', 'params': {'profile_id': 'guest-command-arm64-v1'},
        }}
        rewind = {**packet, 'binding': next_binding, 'point_id': 'point-one',
                  'request': req('restore', point_id='point-one')}
        stop = {**packet, 'binding': next_binding, 'request': {
            'schema': 'guest_command_request/v0.2', 'request_id': 'request-stop',
            'op': 'stop', 'params': {'workload_id': BIND['workload_id'], 'generation': next_binding['generation']},
        }}

        class ObservedSettlement(threading.Event):
            def wait(self, timeout=None):
                stop_progress.set()
                return super().wait(timeout)

        def make_event():
            if threading.current_thread().name == 'rewind-input':
                return ObservedSettlement()
            return threading.Event()

        def make_thread(**kwargs):
            thread = threading.Thread(**kwargs)
            threads.append(thread)
            return thread

        def input_lines():
            yield (json.dumps(create) + '\n').encode()
            self.assertTrue(ready.wait(4), 'create never reached ready')
            for request_packet in (rewind, stop):
                yield (json.dumps(request_packet) + '\n').encode()
            self.assertTrue(stop_terminal.wait(8), 'Stop emitted no terminal event')
            yield b''

        def emit(line, *, flush):
            event = json.loads(line)
            if 'event' not in event:
                return
            events.append(event)
            if event['request_id'] == 'request-create' and event['event'] == 'ready':
                ready.set()
            if event['request_id'] == 'request-stop' and event['event'] != 'accepted':
                stop_terminal.set()
                stop_progress.set()

        submit = rewind_runner.Adapter.submit

        def hold_restore(adapter, request_packet, **kwargs):
            if request_packet['request']['op'] == 'restore':
                # Stop must reach the settlement wait or publish its terminal before
                # the consumer may submit restore. Both paths unblock the test.
                self.assertTrue(stop_progress.wait(4), 'Stop did not reach the release boundary')
            return submit(adapter, request_packet, **kwargs)

        group = next(line[3:] for line in Path('/proc/self/cgroup').read_text().splitlines()
                     if line.startswith('0::'))
        incoming = input_lines()
        stdin = SimpleNamespace(buffer=SimpleNamespace(readline=lambda _: next(incoming)))
        thread_api = SimpleNamespace(Event=make_event, Thread=make_thread, RLock=threading.RLock)
        with tempfile.TemporaryDirectory() as state:
            root = Path(state).resolve()
            (root / 'launch.json').write_text(json.dumps({
                'files': [], 'config': CONFIG, 'state_dir': str(root), 'runtime_root': str(root),
                'unit': group.rsplit('/', 1)[-1], 'session_id': BIND['session_id'],
            }), encoding='utf-8')
            with (patch.object(rewind_runner, 'load_modules'), patch.object(controller, 'Native', return_value=native),
                  patch.object(rewind_runner, 'sys', SimpleNamespace(stdin=stdin, modules=sys.modules)),
                  patch.object(rewind_runner, 'threading', thread_api),
                  patch.object(rewind_runner, 'signal', Mock(wraps=rewind_runner.signal, signal=Mock())),
                  patch.object(rewind_runner, 'print', side_effect=emit, create=True),
                  patch.object(rewind_runner.Adapter, 'submit', hold_restore)):
                try:
                    rewind_runner.run(str(root))
                finally:
                    for thread in threads:
                        thread.join(9)
            journal = [json.loads(json.loads(row)['payload'])
                       for row in (root / 'rewind-events.jsonl').read_text(encoding='utf-8').splitlines()]

        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(
            [(event['request_id'], event['event']) for event in events],
            [('request-create', 'accepted'), ('request-create', 'ready'),
             ('request-stop', 'accepted'), ('request-restore', 'accepted'),
             ('request-restore', 'outcome_unknown'), ('request-stop', 'stopped')],
        )
        self.assertEqual([row['event'] for row in journal if 'event' in row], events)
        self.assertEqual(events[-2]['data']['code'], 'CLOSURE')
        self.assertEqual(events[-2]['session']['ownership'], 'held')
        self.assertEqual(events[-1]['session']['generation'], next_binding['generation'])
        self.assertEqual(events[-1]['session']['ownership'], 'released')
        self.assertEqual(native.calls[:3], ['allocate', 'reset', 'stop'])
        self.assertTrue(all(call == 'stop' for call in native.calls[3:]))
    def test_output_accounting_failure_retains_unknown(self):
        owner,native=self.owner();wire=Mock();native.stream=wire
        target={k:BIND[k] for k in ('workload_id','generation','reservation_id')}
        wire.receive.side_effect=[(5,{'kind':'accepted',**target,'request_id':'request-run','op':'exec'},b''),
            (5,{'kind':'job_finished',**target,'request_id':'request-run','job_id':'job-test','job_empty':True,'stdout_sent_bytes':5,'stderr_sent_bytes':0},b'')]
        with self.assertRaises(RuntimeError):owner.run(runreq())
        self.assertEqual(owner.phase,'uncertain');self.assertIn('request-run',owner.ids)
        with self.assertRaises(RuntimeError):owner.run(runreq())
    def test_bad_command_before_send(self):
        owner,native=self.owner();native.stream=Mock();request=runreq();request['params']['stdin_b64']='~~~'
        with self.assertRaises(ValueError):owner.run(request)
        native.stream.send.assert_not_called();self.assertEqual(owner.phase,'ready')
    def test_manual_restore_after_failed_load_requires_closed_native(self):
        owner,native=self.owner();native.points['point-one']={};native.process=None;native.poisoned=False
        native.close_process=Mock();native.restore=Mock(side_effect=[OSError('failed load'),None])
        with self.assertRaises(OSError):owner.request(req('restore',point_id='point-one'),next_binding=following())
        self.assertEqual(native.restore.call_count,1);self.assertTrue(owner.recoverable);self.assertEqual(owner.phase,'uncertain')
        request=req('restore',point_id='point-one');request['request_id']='request-manual';request['params'].update(generation=2,authority_epoch=2)
        third={**following(),'generation':3,'authority_epoch':3,'session_id':'session-third','reservation_id':'reservation-third'}
        native.process = Mock()
        native.process.poll.return_value = None
        with self.assertRaisesRegex(RuntimeError, 'native recovery unproved') as refusal:
            owner.request(request, next_binding=third)
        self.assertEqual(refusal.exception.action, {
            'reason': 'native recovery unproved', 'retry_after': None, 'next_command': 'status',
        })
        self.assertEqual(getattr(owner, refusal.exception.action['next_command'])()['ownership'], 'held')
        self.assertEqual(native.restore.call_count, 1)
        native.process.poll.return_value = 0
        owner.request(request,next_binding=third);self.assertEqual(native.restore.call_count,2);self.assertEqual(owner.phase,'ready')
    def test_unknown_native_close_blocks_restore(self):
        owner,native=self.owner();native.points['point-one']={};native.close_process=Mock(side_effect=OSError('closure unknown'))

        def failed_replacement(_):
            native.process = Mock()
            native.process.poll.return_value = None
            raise OSError('load failure')

        native.restore = Mock(side_effect=failed_replacement)
        with self.assertRaises(OSError):owner.request(req('restore',point_id='point-one'),next_binding=following())
        native.close_process.assert_called_once_with()
        self.assertFalse(owner.recoverable)
        with self.assertRaises(RuntimeError):owner.request(req('restore',point_id='point-one'),next_binding=following())
        self.assertEqual(native.restore.call_count,1)
    def test_cancel_is_explicitly_unavailable(self):
        owner,_=self.owner()
        with self.assertRaises(NotImplementedError):owner.cancel()
