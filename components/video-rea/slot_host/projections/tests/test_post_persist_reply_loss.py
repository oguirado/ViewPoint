# SPDX-License-Identifier: AGPL-3.0-only
"""Drop the CLI reply after commit and recover it through a fresh MCP client."""

from contextlib import closing, redirect_stderr, redirect_stdout
from errno import EPIPE
from hashlib import sha256
from io import BytesIO, StringIO
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import sqlite3

from slot_host.projections import cli, jcs_bytes
from slot_host.projections.schema import accepts, standalone
from slot_host.projections.tests import test_projections as public
from slot_host.projections.tests.post_persist_fixture import (
    CONFLICT, PARKED, SELECTOR, UNCERTAIN, FixtureClient, FixtureInspector, FixturePort,
)
from slot_host.runtime.evidence_projection import record_bytes
from video_rea.expose import mcp, wire

REQUEST = 'd3-post-persist-fixture'
CARRIER_SHA256 = '0103224c282d54572cd18eb6c9d54209c026c47b780f1b5f0be49c3994aeaba7'
CLAIM_SHA256 = '27f40a2b969a8e9f72e361bd51a6d18d387daf734acfd479fec0d2ca666120db'


def fixture_json(value):
    # The pinned vectors have ASCII keys and no floating-point values.
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode('utf-8')


def carrier_digest(arguments):
    envelope = {
        'schema': 'vp.control.req/v1',
        'op': 'vp_rea_call',
        'request_id': REQUEST,
        'context': {'caller': 'agent', 'agent_instance': 'video-rea-local'},
        'args': arguments,
        'dry_run': True,
    }
    return sha256(fixture_json(envelope) + b'\n').hexdigest()


class ReplyLossTests(public.Fixture):
    def setUp(self):
        super().setUp()
        pins = Path(__file__).with_name('MAIN_CONTROL_SHA256SUMS')
        for line in pins.read_text(encoding='utf-8').splitlines():
            if line.startswith('#'):
                continue
            pin, name = line.split()
            raw = (public.ROOT.parent / 'vp-direct' / 'schemas' / name).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), pin)
            schema = wire.loads(raw)
            self.registry[schema['$id']] = schema
        self.manifest['status'] = 'not_installed'
        self.binding = {}
        self.bundle = self.generate()
        self.vp_reply = standalone(self.registry[public.CONTROL_REPLY], self.registry,
                                   control_op='vp_rea_call')
        vector = public.ROOT / 'contracts/tests/examples/vp_rea_call.rea.ingest.args.json'
        self.arguments = wire.loads(vector.read_bytes())['valid']
        self.raw = jcs_bytes(self.arguments)
        scratch = self.enterContext(TemporaryDirectory())
        self.database = Path(scratch) / 'retention.sqlite3'
        self.enterContext(patch('slot_host.runtime.retention_deployment.load_local_retention',
                                side_effect=AssertionError('Offline fixture opened live retention.')))
        self.enterContext(patch('subprocess.Popen',
                                side_effect=AssertionError('Offline fixture started a provider.')))

    def client(self):
        return FixtureClient(self.manifest, self.bundle, self.sources(), self.database)

    def cli_command(self, arguments, *, dry_run=True):
        document = {'request_id': REQUEST, 'dry_run': dry_run,
                    'payload': {'tape': jcs_bytes(arguments).decode('utf-8')}}
        return ['slot', 'mini', 'behaviour.record', '--args', jcs_bytes(document).decode('utf-8')]

    def snapshot(self):
        with closing(sqlite3.connect(self.database.as_uri() + '?mode=ro', uri=True)) as reader:
            claims = reader.execute('SELECT * FROM claims').fetchall()
            retained = reader.execute('SELECT * FROM retained ORDER BY attempt_id').fetchall()
        return claims, retained

    def start_with_lost_reply(self):
        """Run the first CLI client to exit and return the independently visible commit."""
        process = get_context('fork').Process(target=self.run_dropped_cli)
        process.start()
        try:
            process.join(10)
            self.assertEqual(process.exitcode, 0, 'The initial CLI client did not prove post-commit loss.')
        finally:
            if process.is_alive():
                process.kill()
                process.join()
            process.close()
        claims, effects = self.snapshot()
        claim, = claims
        effect, = effects
        self.assertEqual((claim[0], claim[3:]), (REQUEST, ('fenced', 'unknown')))
        normalized = {
            'route_id': 'host.behaviour.record',
            'request_id': REQUEST,
            'dry_run': True,
            'policy_sha256': sha256(fixture_json(self.policy)).hexdigest(),
            'manifest_digest': None,
            'arguments': {'payload': {'tape': fixture_json(self.arguments).decode('utf-8')}},
        }
        claim_digest = sha256(fixture_json(normalized)).hexdigest()
        self.assertEqual(claim_digest, CLAIM_SHA256)
        self.assertEqual(claim[1], claim_digest)
        self.assertEqual((effect[0], effect[3]), (claim[2], self.raw))
        return claim, effect

    def run_dropped_cli(self):
        client = self.client()
        read_fd, write_fd = os.pipe()
        with (os.fdopen(read_fd, 'rb', buffering=0) as delivery,
              os.fdopen(write_fd, 'wb', buffering=0) as transport,
              patch.object(client.port, 'persist', wraps=client.port.persist) as persist):
            def disconnect_after_commit(chunk):
                persist.assert_called_once()
                claims, effects = self.snapshot()
                claim, = claims
                effect, = effects
                reply = wire.loads(chunk)
                self.assertTrue(reply['ok'], reply)
                self.assertEqual(reply['result']['kind'], 'dry_run')
                self.assertEqual((reply['request_id'], reply['effective_request_sha256']), claim[:2])
                self.assertEqual((effect[0], effect[3]), (claim[2], self.raw))
                delivery.close()
                transport.write(chunk.encode('utf-8'))

            with StringIO() as output, patch.object(output, 'write', side_effect=disconnect_after_commit):
                with redirect_stdout(output), self.assertRaises(BrokenPipeError) as lost:
                    cli.main(self.cli_command(self.arguments), projector=client.projector)
                self.assertEqual(lost.exception.errno, EPIPE)

    def retry(self, arguments=None, *, request_id=REQUEST, dry_run=True):
        message = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                   'params': {'name': 'vp_rea_call', 'arguments': {
                       **(self.arguments if arguments is None else arguments),
                       'request_id': request_id, 'dry_run': dry_run,
                   }}}
        with BytesIO(wire.encode(message)) as reader, BytesIO() as writer:
            with (
                patch.object(FixtureClient, 'record',
                             side_effect=AssertionError('Retry redispatched record.')) as dispatch,
                patch.object(FixturePort, 'persist',
                             side_effect=AssertionError('Retry called writer.')) as persist,
            ):
                mcp.serve(reader, writer, self.client())
                dispatch.assert_not_called()
                persist.assert_not_called()
            response = wire.loads(writer.getvalue())
        self.assertEqual(response['id'], message['id'])
        result = response['result']
        reply = wire.loads(result['content'][0]['text'])
        self.assertEqual(result['isError'], not reply['ok'])
        self.assertEqual((reply['op'], reply['request_id']), ('vp_rea_call', request_id))
        self.assertTrue(accepts(reply, self.vp_reply), reply)
        return reply

    def assert_uncertain(self, reply, claim):
        self.assertEqual(reply['effective_request_sha256'], CARRIER_SHA256)
        self.assertEqual((reply['ok'], reply['code'], reply['not_verified'], reply['result']),
                         (False, 'ROUTE_ABSTAIN', [UNCERTAIN], {}))
        self.assertEqual(self.snapshot()[0], [claim])

    def test_fresh_vp_rea_call_reopens_original_attempt_and_exact_bytes(self):
        claim, effect = self.start_with_lost_reply()
        attempt = claim[2]
        inspector = FixtureInspector.inspect
        with patch.object(FixtureInspector, 'inspect', autospec=True, side_effect=inspector) as read:
            reply = self.retry()
        read.assert_called_once()
        self.assertEqual(read.call_args.args[1], attempt)
        expected_carrier = carrier_digest(self.arguments)
        self.assertEqual(expected_carrier, CARRIER_SHA256)
        body_sha = sha256(effect[3]).hexdigest()
        self.assertEqual((reply['ok'], reply['code'], reply['effective_request_sha256']),
                         (True, 'OK', expected_carrier))
        self.assertEqual(reply['result']['receipt'],
                         {'path': f'fixture/records/{attempt}.json', 'sha256': body_sha})
        artifact, = reply['result']['artifact_refs']
        self.assertEqual((artifact['sha256'], artifact['bytes'], artifact['stage']),
                         (body_sha, len(self.raw), 'fixture'))
        self.assertEqual(self.snapshot(), ([claim], [effect]))

    def test_changed_retry_digest_conflicts_before_readback(self):
        claim, effect = self.start_with_lost_reply()
        arguments = self.arguments | {'goal_id': 'different-fixture-goal'}
        with patch.object(FixtureInspector, 'inspect', side_effect=AssertionError('Conflicting retry read attempt.')):
            reply = self.retry(arguments)
        self.assertEqual(reply['effective_request_sha256'], carrier_digest(arguments))
        self.assertNotEqual(reply['effective_request_sha256'], CARRIER_SHA256)
        self.assertEqual((reply['ok'], reply['code'], reply['not_verified'], reply['result']),
                         (False, 'ROUTE_ABSTAIN', [CONFLICT], {}))
        self.assertEqual(self.snapshot(), ([claim], [effect]))

    def test_unavailable_storage_is_uncertain_and_keeps_claim(self):
        claim, effect = self.start_with_lost_reply()
        unavailable = self.database.with_suffix('.offline')
        self.database.rename(unavailable)
        try:
            reply = self.retry()
            self.assertFalse(self.database.exists(), 'Retry recreated unavailable storage.')
        finally:
            unavailable.rename(self.database)
        self.assert_uncertain(reply, claim)
        self.assertEqual(self.snapshot()[1], [effect])

    def test_equal_bytes_from_a_different_attempt_are_uncertain(self):
        claim, effect = self.start_with_lost_reply()
        other = '0' * 32
        self.assertNotEqual(other, claim[2])
        foreign_start = record_bytes(wire.loads(effect[1]) | {'attempt_id': other})
        foreign = (other, foreign_start, sha256(foreign_start).hexdigest(), effect[3])
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('INSERT INTO retained VALUES (?, ?, ?, ?)', foreign)
        inspect = FixtureInspector.inspect
        with patch.object(FixtureInspector, 'inspect', autospec=True,
                          side_effect=lambda reader, attempt: inspect(reader, other)) as substituted:
            self.assert_uncertain(self.retry(), claim)
        substituted.assert_called_once()
        self.assertEqual(substituted.call_args.args[1], claim[2])
        self.assertCountEqual(self.snapshot()[1], [effect, foreign])

    def test_missing_retained_record_is_uncertain_and_keeps_claim(self):
        claim, _ = self.start_with_lost_reply()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('DELETE FROM retained WHERE attempt_id = ?', (claim[2],))
        self.assert_uncertain(self.retry(), claim)
        self.assertEqual(self.snapshot()[1], [])

    def test_corrupted_retained_bytes_are_uncertain_and_keep_claim(self):
        claim, effect = self.start_with_lost_reply()
        damaged = effect[3].replace(b'recover-session', b'damaged-session')
        self.assertNotEqual(damaged, self.raw)
        self.assertEqual(len(damaged), len(self.raw))
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('UPDATE retained SET body = ? WHERE attempt_id = ?', (damaged, claim[2]))
        self.assert_uncertain(self.retry(), claim)
        self.assertEqual(self.snapshot()[1], [(*effect[:3], damaged)])

    def test_live_and_installed_inputs_refuse_before_opening_endpoints(self):
        with patch.object(sqlite3, 'connect', side_effect=AssertionError('Refusal opened fixture storage.')) as connect:
            for changes, dry_run in (({}, False), ({'permit_ref': 'fixture-live-permit'}, True),
                                     ({'installation_ref': 'fixture-installed'}, True)):
                with self.subTest(changes=changes, dry_run=dry_run):
                    arguments = self.arguments | changes
                    reply = self.retry(arguments, dry_run=dry_run)
                    self.assertEqual((reply['ok'], reply['code'], reply['not_verified'], reply['result']),
                                     (False, 'HOLD', [PARKED], {}))
                    with StringIO() as output, redirect_stdout(output), redirect_stderr(StringIO()):
                        code = cli.main(self.cli_command(arguments, dry_run=dry_run),
                                        projector=self.client().projector)
                        self.assertEqual(code, 16)
                        self.assertEqual(wire.loads(output.getvalue())['code'], PARKED)
            with StringIO() as output, redirect_stdout(output):
                command = ['slot', 'call', 'rea', 'record', '--args',
                           jcs_bytes({'request_id': REQUEST, 'installation_ref': 'fixture-installed'}).decode()]
                self.assertEqual(cli.main(command, projector=self.client().projector), 16)
                self.assertEqual(wire.loads(output.getvalue())['code'], 'AVAILABILITY_NOT_INSTALLED')
            connect.assert_not_called()
        self.assertFalse(self.database.exists())
