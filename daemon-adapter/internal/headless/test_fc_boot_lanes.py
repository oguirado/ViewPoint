"""Offline Tier 1 lane acceptance. Owner cases use FC_BOOT_CONTRACT_ROOT."""

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shlex
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from fc_boot import (Contract, IsolationUnverified, LaneDenied, RuntimeFailure, WITNESS_BINDING,
                     canonical, decode, digest, hash_bytes, selected, write_record)
from fc_boot_owner import (OWNER, LiveBusy, LiveRunHeld, OutcomeUnknown, lane_complete, live_markers, main,
                           released_lane_witnesses, run_jobs)
from fc_boot_tier1 import CELL_IMAGE, LANE_IMAGE_NAME, NativeTier1, arm_harness
from test_fc_boot import ToolsFixture


def fixture_custody(evidence_root, grant, claim, proof, observed):
    name = 'fc-' + digest([grant['boot_id'], grant['attempt_id'], grant['lease_id']])[:32]
    value = {
        'schema': 'vp.fc_custody/v1', 'claim': claim, 'proof': proof, 'observed_mono_ns': observed,
        'scope_path': proof['scope']['path'], 'runtime_dir': f'/fixture/runtime/{name}',
        'lane_socket_bindings': {
            'net_namespace': 'net:[10]',
            'runtime_handle': {'mount_id': '1', 'root_handle': '1' * 24,
                               'handle': '2' * 24, 'user_namespace': 'user:[20]'},
            'endpoints': {
                endpoint: {'socket_inode': str(index), 'vfs_inode': str(index), 'vfs_device': '1',
                           'handle': str(index) * 24}
                for index, endpoint in enumerate(('api.sock', 'vsock.sock'), start=3)
            },
        },
    }
    data = canonical(value)
    path = evidence_root / f'{name}.json'
    path.write_bytes(data)
    path.chmod(0o444)
    return {'id': name, 'sha256': hash_bytes(data)}


def cli_reply(argv):
    with redirect_stdout(StringIO()) as stdout, redirect_stderr(StringIO()) as stderr:
        rc = main(argv)
    output = stdout.getvalue() or stderr.getvalue()
    try:
        return rc, decode(output.encode())
    except ValueError as error:
        raise AssertionError(f'Expected a JSON reply from CLI rc {rc}: {output}') from error


class LiveLaneGate(unittest.TestCase):
    def setUp(self):
        self.journal = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.runtime = object.__new__(NativeTier1)
        self.runtime.journal = self.journal
        self.runtime.nonce = 'a' * 64
        self.runtime.grant = {'attempt_id': 'attempt', 'lease_id': 'lease', 'epoch': 1,
                              'slot_id': 'slot', 'host_id': 'host', 'backend': 'firecracker',
                              'profile_sha256': 'b' * 64, 'boot_id': 'boot',
                              'expires_mono_ns': str(time.monotonic_ns() + 30_000_000_000)}
        self.runtime.lane_cell = True
        self.runtime.fenced = False
        self.runtime.harness = arm_harness()
        self.channels = []
        self.commands = []
        self.bad_denial = False
        self.deny_bound = False
        self.bad_cleanup = False
        self.bad_close = False
        self.mount_result = 'PASS'

        @contextmanager
        def guest(_deadline, *, port=19001):
            channel, remote = socket.socketpair()
            with channel, remote:
                self.channels.append(channel)
                self.remote = remote
                yield channel

        def exchange(channel, request, deadline):
            self.assertIs(channel, self.channels[-1])
            nonce = self.runtime.nonce
            self.commands.append(request)
            verb, _, *arguments = request.split(' ')
            if verb == 'SUMSQ':
                return f'SUMSQ {nonce} 10 385'
            if verb == 'RUN' and arguments:
                if not self.bad_close:
                    self.remote.shutdown(socket.SHUT_WR)
                return f'{"STARTED" if self.bad_denial else "LANE_DENIED"} {nonce} {self.lane}'
            if verb == 'RUN':
                self.remote.shutdown(socket.SHUT_WR)
                return f'{"LANE_DENIED" if self.deny_bound else "LANE_STARTED"} {nonce} {self.lane}'
            if verb == 'FINISH':
                return f'LANES {nonce} {"1" if self.bad_cleanup else "2"} {self.mount_result}'
            self.fail(request)

        @contextmanager
        def routed_guest(deadline, *, port=19001):
            self.lane = port - 19002 if port is not None else None
            with guest(deadline, port=port) as channel:
                yield channel

        self.enterContext(patch.object(self.runtime, 'guest', routed_guest))
        self.enterContext(patch.object(self.runtime.harness, 'exchange', exchange))

    def test_two_clean_lanes_per_boot(self):
        self.assertEqual(self.runtime.sumsq(10), 385)
        evidence = decode((self.journal / 'lanes.json').read_bytes())
        self.assertEqual(evidence['clean_lanes'], 2)
        self.assertEqual(evidence['attempt_id'], self.runtime.grant['attempt_id'])
        self.assertEqual(evidence['mount03'], {'status': 'PASS'})
        self.assertEqual([command.split()[0] for command in self.commands],
                         ['SUMSQ', 'RUN', 'RUN', 'RUN', 'RUN', 'FINISH'])
        self.assertTrue(all(channel.fileno() == -1 for channel in self.channels))

    def test_unavailable_mount03_records_reason_and_blocks_native_completion(self):
        attempt = ({'state': 'reaped'}, 385, {'release_basis': 'reaped'})
        result = {'single': attempt, 'pair': {'pair_state': 'closed', 'attempts': [attempt, attempt]}}
        self.assertFalse(lane_complete(result))
        for reason in ('LOOP_UNAVAILABLE', 'EXT4_UNAVAILABLE'):
            with self.subTest(reason=reason):
                self.mount_result = f'LIVE-ONLY {reason}'
                self.assertEqual(self.runtime.sumsq(10), 385)
                path = self.journal / 'lanes.json'
                witness = decode(path.read_bytes())
                path.unlink()
                self.assertEqual(witness['mount03'], {'status': 'LIVE-ONLY', 'reason': reason})
                passed = {**witness, 'mount03': {'status': 'PASS'}}
                self.assertFalse(lane_complete({**result, 'lane_witnesses': [passed, passed, witness]}))
                self.assertTrue(lane_complete({**result, 'lane_witnesses': [passed] * 3}))

    def test_bound_lane_denial_is_distinct_from_expected_cross_lane_probe(self):
        self.deny_bound = True
        with self.assertRaisesRegex(LaneDenied, '^LANE_DENIED$'):
            self.runtime.sumsq(10)
        self.assertFalse((self.journal / 'lanes.json').exists())
        self.assertEqual([command.split()[0] for command in self.commands], ['SUMSQ', 'RUN', 'RUN'])
        self.assertTrue(all(channel.fileno() == -1 for channel in self.channels))

    def test_wrong_lane_must_have_zero_dispatch(self):
        self.bad_denial = True
        with self.assertRaises(IsolationUnverified):
            self.runtime.sumsq(10)
        self.assertFalse((self.journal / 'lanes.json').exists())
        self.assertEqual(len(self.commands), 2)
        self.assertTrue(all(channel.fileno() == -1 for channel in self.channels))

    def test_missing_cleanup_cannot_count(self):
        self.bad_cleanup = True
        with self.assertRaises(IsolationUnverified):
            self.runtime.sumsq(10)
        self.assertFalse((self.journal / 'lanes.json').exists())

    def test_relay_handle_must_close(self):
        self.bad_close = True
        with patch.object(self.runtime.harness, 'remaining', return_value=0.01):
            with self.assertRaises(IsolationUnverified):
                self.runtime.sumsq(10)
        self.assertFalse((self.journal / 'lanes.json').exists())
        self.assertTrue(all(channel.fileno() == -1 for channel in self.channels))

    def test_expired_grant_stops_before_dispatch(self):
        self.runtime.grant['expires_mono_ns'] = '0'
        with self.assertRaises(IsolationUnverified):
            self.runtime.sumsq(10)
        self.assertEqual(self.commands, [])

    @contextmanager
    def owner(self, *, unavailable=None, missing_witness=False, unproved=False, custody_fault=None):
        contract_root = os.environ['FC_BOOT_CONTRACT_ROOT']
        contract = Contract(contract_root)
        tools_by_arm = {arm: ToolsFixture(contract) for arm in ('n1', 'a1', 'a2')}
        fixture = tools_by_arm['n1']
        psi = {'mode': 'shadow', 'scenario': 'fixture'}
        ttl = 30_000_000_002  # Match the signed fixture grants.
        proof = contract.schemas['reap_witness'].schema['examples'][0]['proof']
        policy, tier1, config_path, ledger = [self.journal / path for path in
                                              ('policy.json', 'tier1.json', 'owner config.json', 'live ledger.jsonl')]
        socket_path = str(self.journal / 'tools socket')
        write_record(policy, psi)
        runtime_root = self.journal / 'runtime'
        runtime_root.mkdir(mode=0o700)
        evidence_root = self.journal / 'evidence'
        evidence_root.mkdir(mode=0o700)
        native_policy = {'runtime_root': str(runtime_root), 'evidence_root': str(evidence_root)}
        write_record(tier1, native_policy)
        ledger.touch()
        jobs = []
        for arm, tools in tools_by_arm.items():
            tools.keys = fixture.keys
            tools.boot_owner = OWNER
            tools.release_id = f'fixture-release-{arm}'
            tools.expected.update(principal_id=OWNER, attempt_id=f'attempt-{arm}',
                                  admission_request_id=f'admit-{arm}')
            tools.profile['image']['name'] = LANE_IMAGE_NAME
            admission = {'schema': 'vp.admission_request/v1', 'request_id': f'admit-{arm}',
                         **selected(tools.expected, ('host_id', 'boot_id', 'principal_id')),
                         'backend': 'firecracker', 'profile': tools.profile,
                         'profile_sha256': digest(tools.profile), 'requested_ram_bytes': tools.minimum_ram}
            jobs.append({'admission': admission, 'create_request_id': f'fixture-create-{arm}',
                         'stage_identity': {'run_id': f'run-{arm}', 'cell_id': 'cell',
                                            'block_id': 'block', 'arm': 'A'}})
        now = time.monotonic_ns()
        paired = {'schema': 'vp.paired_reservation/v1', 'reservation_id': 'pair', 'cell_id': 'cell',
                  'block_id': 'block', 'design': 'A/A', 'draw_budget': 2, 'max_concurrent': 1,
                  **selected(fixture.expected, ('host_id', 'boot_id')),
                  'profile_sha256': jobs[0]['admission']['profile_sha256'], 'opens_mono_ns': str(now),
                  'closes_mono_ns': str(now + ttl), 'full_cap_bytes': fixture.minimum_ram}
        config = {'mode': 'TOOLS_SOCKET', 'journal_root': str(self.journal), 'contract_root': contract_root,
                  'socket_path': socket_path, 'tier1_policy': {'path': str(tier1), 'sha256': digest(native_policy)},
                  'host_id': fixture.expected['host_id'], 'psi_policy_path': str(policy),
                  'psi_policy_sha256': digest(psi), 'accepted_grant_ttl_ns': [ttl],
                  'single': jobs[0], 'pair': {'reservation': paired, 'jobs': jobs[1:]}}
        write_record(config_path, config)
        argv = ['fcbootl', '--inside-owner', '--config', str(config_path), '--socket', socket_path]
        signers = tuple((role, f'fixture-{role}', fixture.keys[role].public_key())
                        for role in ('tools', 'main')) + (fixture.sign_witness,)

        def exchange(_frame, request):
            op, body = request['op'], request['body']
            if op in ('grant', 'paired-draw'):
                admission = body if op == 'grant' else body['request']
                arm = admission['request_id'].removeprefix('admit-')
                return tools_by_arm[arm].create(request_id=f'fixture-create-{arm}')['grant']
            if op == 'paired-open':
                return {'outcome': 'open', 'reservation': body}
            if op == 'paired-close':
                return {'outcome': 'closed', **body}
            tools = tools_by_arm[body['attempt_id'].removeprefix('attempt-')]
            if op == 'claim':
                return tools.claim(body)
            self.assertEqual(op, 'release')
            self.release_transaction_ids.append(request['transaction_id'])
            receipt = tools.receipt if tools.receipt is not None else tools.release(body)
            if custody_fault and body['attempt_id'] == 'attempt-a2':
                path = evidence_root / (body['evidence_ref']['id'] + '.json')
                path.unlink()
                if custody_fault == 'changed':
                    path.write_bytes(canonical({'schema': 'vp.fc_custody/v1'}))
                    path.chmod(0o444)
            if self.drop_release_reply:
                raise OutcomeUnknown(request['transaction_id'])
            return receipt

        def prepare(job, grant, root):
            arm = job['admission']['request_id'].removeprefix('admit-')
            self.runtime.grant = grant
            self.runtime.journal = root / grant['attempt_id']
            self.mount_result = unavailable if arm == 'a2' and unavailable else 'PASS'
            return self.runtime, lambda claim, proof, observed: fixture_custody(
                evidence_root, grant, claim, proof, observed)

        def retire():
            if unproved:
                raise RuntimeFailure('fixture teardown unproved')
            if missing_witness and self.runtime.grant['attempt_id'] == 'attempt-a2':
                (self.runtime.journal / 'lanes.json').unlink()
            return proof, {'scope_gone': True, 'surviving_pids': []}

        self.runtime.before_boot = Mock()
        self.runtime.launch = Mock()
        self.runtime.verify_dispatch = Mock()
        self.runtime.retire = Mock(side_effect=retire)
        self.drop_release_reply = False
        self.release_transaction_ids = []
        with (patch('fc_boot_tier1.Tier1Policy.authorize'),
              patch('fc_boot_tier1.Tier1Policy.prepare', side_effect=prepare),
              patch('fc_boot_tier1.filesystem', return_value='tmpfs'),
              patch('fc_boot_tier1.Tier1Policy.capture_lane_sockets',
                    return_value={'endpoints': {'api.sock': {}, 'vsock.sock': {}}}),
              patch('fc_boot_owner.load_signers', return_value=signers),
              patch('fc_boot_owner.SocketTools._exchange', side_effect=exchange)):
            yield argv, ledger

    def test_owner_accepts_only_complete_released_lane_evidence(self):
        cases = ((None, False), ('LIVE-ONLY LOOP_UNAVAILABLE', False),
                 ('LIVE-ONLY EXT4_UNAVAILABLE', False), (None, True))
        for unavailable, missing_witness in cases:
            with (self.subTest(unavailable=unavailable, missing_witness=missing_witness),
                  tempfile.TemporaryDirectory() as directory):
                self.journal = Path(directory)
                self.channels.clear()
                self.commands.clear()
                with self.owner(unavailable=unavailable, missing_witness=missing_witness) as (argv, ledger):
                    rc, reply = cli_reply([*argv, '--live-lines', str(ledger)])
                rejected = bool(unavailable or missing_witness)
                self.assertEqual(rc, int(rejected))
                start, end = [decode(row) for row in ledger.read_bytes().splitlines()]
                self.assertEqual((start['event'], end['event'], end['status']),
                                 ('START', 'END', 'failed' if rejected else 'completed'))
                self.assertEqual(start['run'], end['run'])
                attempts = [reply['single'], *reply['pair']['attempts']]
                witnesses = reply['lane_witnesses']
                self.assertEqual([attempt[2]['release_basis'] for attempt in attempts], ['reaped'] * 3)
                count = 2 if missing_witness else 3
                self.assertEqual([row['attempt_id'] for row in witnesses], ['attempt-n1', 'attempt-a1', 'attempt-a2'][:count])
                self.assertEqual([row['clean_lanes'] for row in witnesses], [2] * count)
                self.assertEqual([row['release_receipt_id'] for row in witnesses],
                                 [attempt[2]['receipt_id'] for attempt in attempts[:count]])
                self.assertEqual([row['cross_lane_refusals'] for row in witnesses], [[0, 1]] * count)
                if rejected:
                    self.assertNotIn('lane_evidence', end)
                else:
                    self.assertEqual(start['attempts'], {arm: f'run-{arm}' for arm in ('n1', 'a1', 'a2')})
                    for arm, lane, (_, _, receipt) in zip(('n1', 'a1', 'a2'), witnesses, attempts, strict=True):
                        journal = self.journal / f'attempt-{arm}'
                        reap = decode((journal / 'witness.json').read_bytes())
                        reference = reap['evidence_ref']
                        self.assertEqual(end['lane_evidence'][arm], {
                            'attempt_id': lane['attempt_id'],
                            'lanes_sha256': digest(decode((journal / 'lanes.json').read_bytes())),
                            'release_receipt_id': receipt['receipt_id'], 'release_sha256': digest(receipt),
                            'proof_ref': receipt['proof_ref'], 'evidence_ref': reference,
                        })
                        custody = self.journal / 'evidence' / (reference['id'] + '.json')
                        self.assertEqual(reference['sha256'], hash_bytes(custody.read_bytes()))
                mount = {'status': 'LIVE-ONLY', 'reason': unavailable.split()[-1]} if unavailable else {'status': 'PASS'}
                self.assertEqual([row['mount03'] for row in witnesses],
                                 [{'status': 'PASS'}, {'status': 'PASS'}, mount][:count])
                self.assertEqual([command.split()[0] for command in self.commands],
                                 ['SUMSQ', 'RUN', 'RUN', 'RUN', 'RUN', 'FINISH'] * 3)
                self.assertTrue(all(channel.fileno() == -1 for channel in self.channels))

    def test_native_duplicate_admission_ids_include_recovery(self):
        with self.owner() as (argv, ledger):
            path = self.journal / 'owner config.json'
            check_argv = ['fcbootl', '--check-config', str(path)]
            rc, reply = cli_reply(check_argv)
            self.assertEqual((rc, reply['code']), (0, 'LOCAL_POLICY_READY'))
            config = decode(path.read_bytes())
            config['pair']['jobs'][1]['admission']['request_id'] = config['single']['admission']['request_id']
            write_record(path, config, replace=True)
            for command in (check_argv, [*argv, '--live-lines', str(ledger)]):
                with self.subTest(command=command):
                    rc, reply = cli_reply(command)
                    self.assertEqual((rc, reply['outcome'], reply['code']), (1, 'refused', 'INVALID_REQUEST'))
                    for field in ('reason', 'retry_after', 'next_command'):
                        self.assertTrue(reply.get(field), field)
                    self.assertIn('distinct', reply['reason'])
                    self.assertEqual(shlex.split(reply['next_command'])[3:], check_argv)
            self.assertEqual(ledger.read_bytes(), b'')
            self.assertFalse((self.journal / 'pending-tools.json').exists())

    def test_signed_release_with_missing_or_changed_custody_cannot_complete_run(self):
        for fault in ('missing', 'changed'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as directory:
                self.journal = Path(directory)
                with self.owner(custody_fault=fault) as (argv, ledger):
                    rc, reply = cli_reply([*argv, '--live-lines', str(ledger)])
                self.assertEqual((rc, reply.get('code')), (1, 'ISOLATION_UNVERIFIED'))
                self.assertIn('custody evidence', reply['reason'])
                self.assertTrue(reply['retry_after'])
                start, end = [decode(row) for row in ledger.read_bytes().splitlines()]
                self.assertEqual((start['event'], end['event'], end['status']), ('START', 'END', 'failed'))
                self.assertEqual(start['run'], end['run'])
                self.assertNotIn('lane_evidence', end)
                witness = self.journal / 'attempt-a2' / 'witness.json'
                release = decode(witness.with_name('release.json').read_bytes())
                self.assertEqual(release['proof_ref']['sha256'], digest(decode(witness.read_bytes())))
                self.assertEqual(shlex.split(reply['next_command']), ['cat', '--', str(witness)])
                self.assertFalse((self.journal / 'pending-tools.json').exists())

    def test_lane_handle_capture_refusal_precedes_grant_and_live_start(self):
        path = self.journal / 'owner config.json'
        runtime_root = self.journal / 'runtime'

        def deny_capture(workspace):
            self.assertEqual(workspace.parent, runtime_root)
            for endpoint in ('api.sock', 'vsock.sock'):
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
                    peer.connect(str(workspace / endpoint))
            raise IsolationUnverified('Tools could not capture both live lane handles in the owner namespace')

        with self.owner() as (argv, ledger):
            self.assertEqual(cli_reply(['fcbootl', '--check-config', str(path)])[1]['code'], 'LOCAL_POLICY_READY')
            with (patch('fc_boot_tier1.Tier1Policy.capture_lane_sockets', side_effect=deny_capture) as capture,
                  patch('fc_boot_owner.run_jobs', wraps=run_jobs) as dispatch):
                rc, reply = cli_reply([*argv, '--live-lines', str(ledger)])
                self.assertEqual((rc, reply.get('outcome'), reply.get('code')), (1, 'refused', 'ISOLATION_UNVERIFIED'))
                self.assertIn('lane handles', reply['reason'])
                self.assertTrue(reply['retry_after'])
                command = shlex.split(reply['next_command'])[3:]
                self.assertEqual(command, ['fcbootl', '--check-lane-custody', str(path)])
                with patch('fc_boot_owner.launch_owner', side_effect=lambda child: main(child[3:])):
                    self.assertEqual(cli_reply(command), (rc, reply))
                self.assertEqual(capture.call_count, 2)
                dispatch.assert_not_called()
            with patch('fc_boot_owner.launch_owner', side_effect=lambda child: main(child[3:])):
                rc, reply = cli_reply(command)
            self.assertEqual((rc, reply['outcome'], reply['code']), (0, 'ready', 'LANE_CUSTODY_READY'))
            self.assertEqual(ledger.read_bytes(), b'')
            self.assertFalse((self.journal / 'pending-tools.json').exists())
            self.assertFalse((self.journal / 'attempt-n1').exists())
            self.assertEqual(list(runtime_root.iterdir()), [])

    def test_bound_denial_with_signed_retirement_returns_release_readback(self):
        self.deny_bound = True
        with self.owner() as (argv, ledger):
            rc, reply = cli_reply([*argv, '--live-lines', str(ledger)])
        self.assertEqual((rc, reply['code']), (1, 'LANE_DENIED'))
        self.assertIn('bound Atalaya lane', reply['reason'])
        self.assertIn('fresh authorized attempt', reply['retry_after'])
        release = self.journal / 'attempt-n1' / 'release.json'
        command = shlex.split(reply['next_command'])
        self.assertEqual(command, ['cat', '--', str(release)])
        readback = subprocess.run(command, capture_output=True, check=True)
        self.assertEqual(readback.stdout, release.read_bytes())
        self.assertEqual(decode(readback.stdout)['release_basis'], 'reaped')
        self.assertFalse((self.journal / 'pending-tools.json').exists())
        self.runtime.retire.assert_called_once_with()

    def assert_pending_denial(self, argv, rc, reply, op):
        self.assertEqual((rc, reply['code'], reply.get('cause')), (4, 'OUTCOME_UNKNOWN', 'LANE_DENIED'))
        self.assertEqual(reply['retirement'], 'TEARDOWN_UNVERIFIED')
        self.assertTrue(reply['recovery_required'])
        self.assertIn('retirement is unverified', reply['reason'])
        self.assertEqual(reply['retry_after'], 'after Tools verifies retirement')
        command = shlex.split(reply['next_command'])
        self.assertEqual(command[-6:], [argv[0], *argv[2:], '--replay-pending'])
        pending = decode((self.journal / 'pending-tools.json').read_bytes())['request']
        self.assertEqual((pending['op'], pending['transaction_id']), (op, reply['transaction_id']))
        attempt = self.journal / 'attempt-n1'
        self.assertEqual(decode((attempt / 'recovery-required.json').read_bytes())['cause'], 'LANE_DENIED')
        self.assertFalse((attempt / 'release.json').exists())

    def test_bound_denial_with_unproved_retirement_replays_original_claim(self):
        self.deny_bound = True
        with self.owner(unproved=True) as (argv, ledger):
            rc, reply = cli_reply([*argv, '--live-lines', str(ledger)])
            self.assert_pending_denial(argv, rc, reply, 'claim')
            replay_rc, replay = cli_reply([*argv, '--replay-pending'])
        self.assert_pending_denial(argv, replay_rc, replay, 'claim')
        self.assertEqual(reply['transaction_id'], replay['transaction_id'])
        self.runtime.retire.assert_called_once_with()

    def test_bound_denial_with_lost_release_reply_replays_original_release(self):
        self.deny_bound = True
        with self.owner() as (argv, ledger):
            self.drop_release_reply = True
            rc, reply = cli_reply([*argv, '--live-lines', str(ledger)])
            self.assert_pending_denial(argv, rc, reply, 'release')
            self.assertEqual(set(self.release_transaction_ids), {reply['transaction_id']})
            exchanges_before_replay = len(self.release_transaction_ids)
            self.drop_release_reply = False
            replay_rc, receipt = cli_reply([*argv, '--replay-pending'])
        self.assertEqual((replay_rc, receipt['release_basis']), (0, 'reaped'))
        self.assertEqual(self.release_transaction_ids[exchanges_before_replay:], [reply['transaction_id']])
        self.assertEqual(decode((self.journal / 'attempt-n1' / 'release.json').read_bytes()), receipt)
        self.assertFalse((self.journal / 'pending-tools.json').exists())
        self.runtime.retire.assert_called_once_with()


class LaneCustody(unittest.TestCase):
    def test_invalid_live_ledger_refuses_without_dispatch_or_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / 'live ledger.jsonl'
            valid = canonical({'event': 'END', 'front': 'other', 'what': 'closed'}) + b'\n'
            invalid = valid + b'{"event":"START"\n'
            ledger.write_bytes(invalid)
            rc, reply = cli_reply(['fcbootl', '--check-live-lines', str(ledger)])
            self.assertEqual((rc, reply['outcome'], reply['code']), (1, 'refused', 'LIVE_LINES_INVALID'))
            self.assertIn('record 2', reply['reason'])
            self.assertTrue(reply['retry_after'])
            command = shlex.split(reply['next_command'])
            check = subprocess.run(command, capture_output=True, check=False)
            self.assertEqual((check.returncode, decode(check.stdout)), (1, reply))
            with self.assertRaisesRegex(ValueError, '^LIVE_LINES_INVALID$'), live_markers(ledger, [], lanes=True):
                self.fail('a live writer entered with an invalid ledger')
            self.assertEqual(ledger.read_bytes(), invalid)
            ledger.write_bytes(valid)
            check = subprocess.run(command, capture_output=True, check=False)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertEqual(decode(check.stdout)['code'], 'LIVE_LINES_READY')
            self.assertEqual(ledger.read_bytes(), valid)

    def test_busy_next_command_checks_lock_and_stale_start_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / 'live ledger.jsonl'
            ledger.touch()
            jobs = [{'stage_identity': {'run_id': arm}} for arm in ('n1', 'a1', 'a2')]
            with live_markers(ledger, jobs):
                opened = ledger.read_bytes()
                with self.assertRaises(LiveBusy) as blocked, live_markers(ledger, jobs, lanes=True):
                    self.fail('a second writer entered while the first held START')
                self.assertEqual(blocked.exception.action['retry_after'], 1)
                self.assertIn('lock', blocked.exception.action['reason'])
                command = shlex.split(blocked.exception.action['next_command'])
                check = subprocess.run(command, capture_output=True, check=False)
                self.assertEqual(check.returncode, 1, check.stderr)
                self.assertEqual(decode(check.stdout)['code'], 'LIVE_LINES_BUSY')
                self.assertEqual(ledger.read_bytes(), opened)
            closed = ledger.read_bytes()
            ledger.write_bytes(opened)
            check = subprocess.run(command, capture_output=True, check=False)
            self.assertEqual(check.returncode, 1, check.stderr)
            self.assertIn('still open', decode(check.stdout)['reason'])
            self.assertEqual(ledger.read_bytes(), opened)
            ledger.write_bytes(closed)
            check = subprocess.run(command, capture_output=True, check=False)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertEqual(decode(check.stdout)['code'], 'LIVE_LINES_READY')
            self.assertEqual(ledger.read_bytes(), closed)

    def test_live_writers_exclude_each_other_in_both_orders(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / 'ledger.jsonl'
            jobs = [{'stage_identity': {'run_id': arm}} for arm in ('n1', 'a1', 'a2')]
            for active_is_lanes in (True, False):
                with self.subTest(active_is_lanes=active_is_lanes):
                    ledger.write_bytes(b'')
                    with live_markers(ledger, jobs, lanes=active_is_lanes) as marker:
                        opened = ledger.read_bytes()
                        with self.assertRaises(LiveRunHeld if active_is_lanes else LiveBusy), live_markers(
                                ledger, jobs, lanes=not active_is_lanes):
                            self.fail('a second writer entered while the first held START')
                        self.assertEqual(ledger.read_bytes(), opened)
                        marker['status'] = 'completed'
                    with live_markers(ledger, jobs, lanes=not active_is_lanes) as marker:
                        marker['status'] = 'completed'
                    entries = [decode(row) for row in ledger.read_bytes().splitlines()]
                    self.assertEqual([row['event'] for row in entries],
                                     ['START', 'END', 'LIVE_START', 'LIVE_END'] if active_is_lanes else
                                     ['LIVE_START', 'LIVE_END', 'START', 'END'])
                    self.assertEqual(entries[0]['run'], entries[1]['run'])
                    self.assertEqual(entries[2]['run'], entries[3]['run'])

    def test_mixed_profiles_refused_before_any_marker_or_dispatch(self):
        def job(arm, image):
            profile = {'image': image}
            return {'create_request_id': arm, 'admission': {'request_id': arm, 'profile': profile, 'profile_sha256': digest(profile)},
                    'stage_identity': {'run_id': arm}}

        lane = {**CELL_IMAGE, 'name': LANE_IMAGE_NAME}
        attempt = ({'state': 'reaped'}, 385, {'release_basis': 'reaped'})
        result = {'single': attempt, 'pair': {'pair_state': 'closed', 'attempts': [attempt, attempt]}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            policy = root / 'policy.json'
            policy.write_bytes(canonical({}))
            policy.chmod(0o600)
            ledger = root / 'ledger.jsonl'
            ledger.touch()
            endpoint = str(root / 'tools socket')
            config = {'mode': 'TOOLS_SOCKET', 'journal_root': directory, 'contract_root': directory,
                      'socket_path': endpoint, 'tier1_policy': {'path': str(policy), 'sha256': digest({})}}
            for first, paired in ((CELL_IMAGE, lane), (lane, CELL_IMAGE)):
                with self.subTest(first=first['name']), patch('fc_boot_owner.Contract'), patch(
                        'fc_boot_tier1.Tier1Policy.authorize'), patch(
                        'fc_boot_owner.run_jobs', new=Mock(return_value=result)) as dispatch:
                    ledger.write_bytes(b'')
                    config['single'] = job('n1', first)
                    config['pair'] = {'reservation': {}, 'jobs': [job('a1', paired), job('a2', paired)]}
                    path = root / 'owner config.json'
                    write_record(path, config, replace=True)
                    rc, reply = cli_reply(['fcbootl', '--inside-owner', '--config', str(path), '--socket', endpoint,
                                           '--live-lines', str(ledger)])
                    dispatch.assert_not_called()
                    self.assertEqual(ledger.read_bytes(), b'')
                    self.assertEqual((rc, reply['code']), (1, 'PROFILE_UNSUPPORTED'))
                    self.assertIn('same pinned profile', reply['reason'])
                    self.assertEqual(reply['retry_after'], 'after all live attempts use the same approved profile')
                    help_result = subprocess.run(shlex.split(reply['next_command']), capture_output=True, check=True)
                    self.assertIn(b'usage: fcbootl ', help_result.stdout)

    def test_open_entry_refuses_and_closed_entry_permits_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / 'ledger.jsonl'
            old = {'front': 'Tools', 'what': 'other', 'run': 'prior', 'event': 'LIVE_START'}
            record = canonical(old) + b'\n'
            ledger.write_bytes(record)
            jobs = [{'stage_identity': {'run_id': arm}} for arm in ('n1', 'a1', 'a2')]
            with self.assertRaises(LiveBusy), live_markers(ledger, jobs, lanes=True):
                self.fail('admitted an overlapping live run')
            self.assertEqual(ledger.read_bytes(), record)

            ledger.write_bytes(record + canonical({**old, 'event': 'LIVE_END'}) + b'\n')
            with live_markers(ledger, jobs, lanes=True) as marker:
                marker['status'] = 'completed'
            start, end = [decode(row) for row in ledger.read_bytes().splitlines()[-2:]]
            self.assertEqual((start['event'], end['event']), ('START', 'END'))
            self.assertEqual(start['run'], end['run'])
            self.assertEqual(end['status'], 'completed')

    def test_only_matching_reaped_attempt_counts(self):
        binding = dict(slot_id='slot', attempt_id='attempt', lease_id='lease', epoch=1)
        release = {**binding, 'host_id': 'host', 'boot_id': 'boot', 'backend': 'firecracker',
                   'profile_sha256': 'b' * 64, 'release_basis': 'reaped', 'receipt_id': 'receipt'}
        result = {'single': ({'binding': binding, 'state': 'reaped'}, 385, release)}
        witness = {**selected(release, WITNESS_BINDING), 'clean_lanes': 2,
                   'cross_lane_refusals': [0, 1], 'mount03': {'status': 'PASS'}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            attempt = root / 'attempt'
            attempt.mkdir()
            proof = {'kind': 'reaped', 'scope': {'path': '/fixture/scope'}}
            claim = selected(release, ('host_id', 'boot_id', *binding))
            reference = fixture_custody(root, release, claim, proof, '10')
            reap = {**selected(release, WITNESS_BINDING), 'evidence_ref': reference, 'proof': proof,
                    'observed_mono_ns': '10', 'witness_id': 'witness-attempt'}
            release['proof_ref'] = {'id': reap['witness_id'], 'sha256': digest(reap)}
            write_record(attempt / 'witness.json', reap)
            write_record(attempt / 'release.json', release)
            path = attempt / 'lanes.json'
            write_record(path, witness)
            self.assertEqual(released_lane_witnesses(root, result, evidence_root=root), [
                {**witness, 'lanes_sha256': digest(witness), 'release_receipt_id': 'receipt',
                 'release_sha256': digest(release), 'proof_ref': release['proof_ref'], 'evidence_ref': reference},
            ])
            self.assertEqual(released_lane_witnesses(root, {'single': (result['single'][0], 385, None)},
                                                     evidence_root=root), [])
            for invalid in ({'boot_id': 'foreign'}, {'cross_lane_refusals': [0]}):
                with self.subTest(invalid=invalid):
                    write_record(path, {**witness, **invalid}, replace=True)
                    with self.assertRaises(RuntimeFailure):
                        released_lane_witnesses(root, result, evidence_root=root)
