# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the pinned projection carrier and its parked readback offline."""

import contextlib
import copy
import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from contracts.ext import successor

from slot_host.projections import SlotProjector, control_envelope, jcs_bytes, json_invoke
from slot_host.projections.cli import main
from slot_host.projections.mcp_lane import _LocalRetentionParked, control_reply
from slot_host.projections.project import PublicationError
from slot_host.projections.schema import accepts, digest, standalone
from slot_host.projections.tests import test_projections as public
from slot_host.runtime import tools
from slot_host.runtime.evidence_projection import V03_SHA
from slot_host.runtime.retention import ComparisonHandoff


RECORD = 'host.behaviour.record'
DIAGNOSE = 'host.error.diagnose'
SLOT_INSPECT = 'host.slot.inspect'
PARKED = 'LIVE_EXECUTION_PARKED'
UNCERTAIN = 'UNCERTAIN_OUTCOME'
CONFLICT = 'REQUEST_ID_CONFLICT'
UNDELIVERED = 'AVAILABILITY_PARKED'
PREDICATE = 'local_open_retention_ready'
PREFIX = 'rea.slot.project refusal: '
CONTEXT = {'caller': 'agent', 'agent_instance': 'projected-refusal-fixture'}
FACES = ('cli', 'mcp')
# Control codes met here and their pinned CLI exits [CITED: contracts/manifest/PROJECTIONS.md].
EXIT = {'OK': 0, 'LIVE_EXECUTION_PARKED': 16, 'SCHEMA_INVALID': 14, 'UNCERTAIN_OUTCOME': 13,
        'REQUEST_ID_CONFLICT': 12, 'AVAILABILITY_PARKED': 16}
# Published identity of the parked fixture request 12345678-args-test: the carrier
# envelope digest observed on the owner path and the normalized digest cited for
# both paths. Both reproduce on this fixture [CITED: strategy-evidence/night-1125,
# u/PROJECTED_REFUSAL_IDENTITY_K3/BRIEF.md and replan-1126/converge2-3/GLM_slothost.md].
PARKED_ENVELOPE_DIGEST = '78b0603b041722403cffffe42a55b46169d3fe5eb8be00e376d9bcaa7574ca79'
PARKED_REQUEST_DIGEST = '2a84028b24930a76052814791c2402d354c355621b4b6d21720006fb8288857f'

_LAUNCH_EVENTS = frozenset({'subprocess.Popen', 'os.exec', 'os.posix_spawn', 'os.system',
                            'os.fork', 'os.forkpty'})
_armed = None


def _witness(event, _args):
    # The interpreter raises these before the operating system starts a process
    # or opens a socket, so the observation is independent of the projector.
    if _armed is not None and (event in _LAUNCH_EVENTS or event.startswith('socket.')):
        _armed.append(event)
        raise AssertionError(f'Offline refusal readback reached the host: {event}')


sys.addaudithook(_witness)


@contextlib.contextmanager
def zero_starts():
    """Arm the independent witness for one measured window."""
    global _armed
    armed = _armed = []
    try:
        yield armed
    finally:
        _armed = None


def differing(left, right):
    return {key for key in left if left[key] != right[key]}


class FencedClaims:
    """Test-owned claim store for one interrupted at-most-once attempt."""

    def __init__(self, request_id):
        self.request_id = request_id
        self.claim = None  # request digest, attempt, disposition, retirement
        self.reservations = {}  # attempt -> resources held until a positive reconcile
        self.writes = 0
        self.launches = 0

    def lookup(self, normalized):
        request_sha256 = digest(normalized)
        if self.claim is None:
            # The writer commits the claim and its reservation; the start
            # acknowledgement is then lost, so no launch is ever confirmed.
            attempt = 'att-' + request_sha256[:16]
            self.claim = [request_sha256, attempt, 'fenced', 'unknown']
            self.reservations[attempt] = {'request_id': normalized['request_id'], 'credits': 1}
            self.writes += 1
            return 'INTERRUPTED'
        if self.claim[0] != request_sha256:
            return CONFLICT
        return UNCERTAIN if self.claim[2:] == ['fenced', 'unknown'] else 'RECONCILED'

    def snapshot(self):
        return copy.deepcopy([self.claim, self.reservations, self.writes, self.launches])


class ProjectedRefusalReadbackTests(public.Fixture):
    def setUp(self):
        super().setUp()
        # Use the existing public registry with the checked-in MAIN fixture bytes.
        pins = Path(__file__).with_name('MAIN_CONTROL_SHA256SUMS')
        for line in pins.read_text(encoding='utf-8').splitlines():
            if line.startswith('#'):
                continue
            sha256, name = line.split()
            raw = (public.ROOT.parent / 'vp-direct' / 'schemas' / name).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), sha256)
            schema = json.loads(raw)
            self.registry[schema['$id']] = schema
        for tool in ('behaviour.record', 'error.diagnose'):
            descriptor = copy.deepcopy(tools.MINI_TOOLS[tool])
            for variant, schemas in (('argument', tools.ARGUMENT_SCHEMAS), ('result', tools.RESULT_SCHEMAS)):
                ref = descriptor[f'{variant}_schema_ref']
                self.registry[ref] = copy.deepcopy(schemas[ref])
            self.minis[tool] = descriptor
        self.binding.update(installations=['local-1', 'local-2'], selected_ref='local-1')
        self.bundle = self.generate()
        self.reply_schema = standalone(self.registry[public.CONTROL_REPLY], self.registry,
                                       control_op='rea.slot.project')
        self.record_args = self.args(payload={'slot_id': self.manifest['slot_id'],
                                              'installation_ref': 'local-2', 'operation_id': 'record'})
        self.envelope = control_envelope(self.manifest, RECORD, self.record_args, context=CONTEXT)
        self.control_calls = []
        self.effect_dispatch = Mock(side_effect=AssertionError('Unexpected effect dispatch'))

    def normalize(self, envelope, manifest=None, bundle=None):
        return json_invoke(self.manifest if manifest is None else manifest,
                           self.bundle if bundle is None else bundle, envelope,
                           binding=self.binding, policy=self.policy, registry=self.registry,
                           context=CONTEXT)

    def inspect_payload(self, normalized, manifest, bundle):
        arguments = normalized['arguments']
        slot = {key: copy.deepcopy(manifest[key]) for key in (
            'schema', 'slot_id', 'status', 'upstream', 'provider_ref', 'capabilities',
            'perception', 'record_replay', 'comparison', 'evidence', 'conformance',
            'discovery', 'operations',
        )}
        slot['manifest_digest'] = bundle['manifest_digest']
        for probe in slot['capabilities']['prerequisite_probes']:
            probe.pop('argv')
            probe['verified_state'] = self.binding['probes'][probe['id']]
        for operation in slot['operations']:
            row = self.route(f"ext.{slot['slot_id']}.{operation['id']}", bundle)
            operation['binding_kind'] = operation.pop('binding')['kind']
            operation['availability'] = row['availability']
            operation['conformance_receipt_ref'] = row['conformance_receipt_ref']
        return {'slot': slot, 'installation_refs': bundle['installation_refs'],
                'selected_installation_ref': arguments.get('installation_ref'),
                'conformance_receipt_ref': None,
                'unresolved_conformance_refs': bundle['unresolved_conformance_refs']}

    def projector(self, dispatch=None, publication=None, **extra):
        """Project one publication, or another generation of the same slot."""
        manifest, bundle = publication if publication is not None else (self.manifest, self.bundle)
        sources = {**self.sources(), **extra}
        if dispatch is not None:
            return SlotProjector(manifest, bundle, **sources, dispatch=dispatch,
                                 context=CONTEXT, authenticated_context=CONTEXT)

        def fixture_owner(envelope, *, retention=None):
            normalized = self.normalize(envelope, manifest, bundle)
            self.assertEqual(envelope['op'], 'rea.slot.project')
            self.control_calls.append(normalized['route_id'])
            if normalized['route_id'] == DIAGNOSE:
                return tools.handle_diagnostic_control(normalized)
            if normalized['route_id'] == SLOT_INSPECT:
                self.assertEqual(normalized['arguments']['slot_id'], manifest['slot_id'])
                return control_reply(normalized['request_id'], 'OK', ok=True,
                                     result={'kind': 'host_result', 'outside_capsule': True,
                                             'payload': self.inspect_payload(normalized, manifest, bundle)},
                                     effective=digest(normalized))
            return self.effect_dispatch(envelope, retention=retention)

        return SlotProjector(manifest, bundle, **sources, dispatch=fixture_owner,
                             context=CONTEXT, authenticated_context=CONTEXT)

    @contextlib.contextmanager
    def retention_not_ready(self):
        ready = Mock(return_value=False)
        with patch('slot_host.runtime.retention_deployment.load_local_retention',
                   return_value=SimpleNamespace(clients=SimpleNamespace(ready=ready))):
            yield ready

    def parked(self, projector, arguments=None):
        with self.retention_not_ready() as ready:
            answer = projector.call_tool(self.route(RECORD)['mcp_name'],
                                         self.record_args if arguments is None else arguments)
        ready.assert_called_once_with(record_pin=V03_SHA, operation_id='record')
        self.effect_dispatch.assert_not_called()
        self.assertTrue(answer['isError'])
        reply = answer['structuredContent']
        self.assertEqual(json.loads(answer['content'][0]['text']), reply)
        self.assertTrue(accepts(reply, self.reply_schema), reply)
        self.assertEqual((reply['request_id'], reply['code'], reply['result']),
                         (public.REQUEST_ID, PARKED, {}))
        return reply

    def witness_is_live(self):
        """Prove the witness sees a real launch attempt before the host is asked."""
        with zero_starts() as started:
            with self.assertRaisesRegex(AssertionError, 'reached the host: os.exec'):
                os.execv('/dev/null/projected-refusal-witness-control', ['projected-refusal-witness-control'])
        self.assertEqual(started, ['os.exec'])

    def cli_command(self, route, arguments):
        document = jcs_bytes(arguments).decode('utf-8')
        if route == SLOT_INSPECT:
            words = ['slot', 'inspect', arguments['slot_id']]
            if 'installation_ref' in arguments:
                words += ['--installation', arguments['installation_ref']]
            return [*words, '--request-id', arguments['request_id']]
        if route.startswith('host.'):
            return ['slot', 'mini', route[len('host.'):], '--args', document]
        slot, operation = route[len('ext.'):].split('.', 1)
        return ['slot', 'call', slot, operation, '--args', document]

    def send(self, face, projector, route, arguments):
        """Deliver one request on a face and return its reply and delivery."""
        if face == 'cli':
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(self.cli_command(route, arguments), projector=projector)
            reply = json.loads(stdout.getvalue())
            self.assertEqual(stdout.getvalue(), jcs_bytes(reply).decode('utf-8') + '\n')
            return reply, {'exit': code, 'stderr': stderr.getvalue()}
        if face == 'mcp':
            answer = projector.call_tool(self.route(route)['mcp_name'], arguments)
            reply = answer['structuredContent']
            self.assertEqual(answer['content'], [{'type': 'text', 'text': jcs_bytes(reply).decode('utf-8')}])
            return reply, {'isError': answer['isError']}
        return projector.handle_envelope(control_envelope(self.manifest, route, arguments, context=CONTEXT)), {}

    def both_faces(self, build, route, arguments):
        """Send one request through a fresh CLI and a fresh MCP projector."""
        delivered = {}
        for face in FACES:
            with self.subTest(face=face), zero_starts() as started:
                delivered[face] = self.send(face, build(), route, arguments)
            self.assertEqual(started, [])
        self.assertEqual(jcs_bytes(delivered['cli'][0]), jcs_bytes(delivered['mcp'][0]))
        return delivered

    def assert_delivered(self, face, reply, delivery, code):
        """One reply reaches each face as the same bytes with its pinned exit."""
        self.assertTrue(accepts(reply, self.reply_schema), reply)
        self.assertEqual(reply['code'], code)
        if face == 'json':
            return
        if face == 'cli':
            self.assertEqual(delivery['exit'], EXIT[code])
            self.assertEqual(delivery['stderr'], ''.join(f'{detail}\n' for detail in reply['not_verified']))
        else:
            self.assertIs(delivery['isError'], reply['ok'] is not True)

    def assert_refusal(self, face, reply, delivery, code, envelope):
        self.assert_delivered(face, reply, delivery, code)
        self.assertEqual((reply['ok'], reply['result'], reply['not_verified']), (False, {}, []))
        # A refusal raised after normalization names the normalized request.
        self.assertEqual((reply['request_id'], reply['effective_request_sha256']),
                         (envelope['request_id'], digest(self.normalize(envelope))))

    def record(self, reply):
        records = [item for item in reply['not_verified'] if item.startswith(PREFIX)]
        self.assertEqual(len(records), 1)
        return json.loads(records[0][len(PREFIX):])

    def with_record(self, reply, diagnostic):
        return {**reply, 'not_verified': [PREFIX + jcs_bytes(diagnostic).decode('utf-8')]}

    def through_owner(self, reply, *, stale_pin=False):
        self.assertTrue(accepts(reply, self.reply_schema), reply)
        captured = []

        def dispatch(envelope):
            captured.append(envelope)
            if stale_pin:
                self.registry[public.CONTROL_REPLY]['description'] = 'Unpinned revision'
            return reply

        projector = self.projector(dispatch)
        delivered = projector.handle_envelope(copy.deepcopy(self.envelope))
        self.assertEqual(captured, [self.envelope])
        return delivered

    def assert_rejected(self, reply, **options):
        rejected = self.through_owner(reply, **options)
        self.assertEqual((rejected['request_id'], rejected['ok'], rejected['code'], rejected['result']),
                         (public.REQUEST_ID, False, 'SCHEMA_INVALID', {}))
        self.assertEqual(rejected['not_verified'], [])

    def test_typed_refusal_and_registered_readback_roundtrip(self):
        projector = self.projector()
        first = self.parked(projector)
        normal = projector.prepare(self.envelope, authenticated_context=CONTEXT)
        diagnostic = self.record(first)
        self.assertEqual(diagnostic['failed_predicate'], PREDICATE)
        self.assertEqual(diagnostic['code'], PARKED)
        self.assertEqual(diagnostic['request_id'], self.envelope['request_id'])
        self.assertEqual(diagnostic['route_id'], RECORD)
        self.assertEqual(first['effective_request_sha256'], digest(normal))
        self.assertEqual(diagnostic['request_sha256'], digest(normal))
        self.assertEqual(diagnostic['reply_schema_sha256'], self.bundle['control_schema_digests'][public.CONTROL_REPLY])
        self.assertEqual(self.through_owner(first), first)

        action = diagnostic['next_action']
        retry = diagnostic['retry_condition']
        self.assertEqual(action['route_id'], SLOT_INSPECT)
        self.assertNotEqual(action['arguments']['request_id'], public.REQUEST_ID)
        inspect_envelope = control_envelope(self.manifest, action['route_id'], action['arguments'], context=CONTEXT)
        prepared = projector.prepare(inspect_envelope, authenticated_context=CONTEXT)
        self.assertEqual(prepared['arguments'], {'slot_id': normal['arguments']['payload']['slot_id'],
                                                 'installation_ref': 'local-2'})
        self.assertEqual(self.route(SLOT_INSPECT)['required_effects'], [])
        self.assertEqual(retry, {'predicate': PREDICATE, 'automatic_retry': False,
                                 'max_readbacks': 1, 'readback_timeout_ms': 5000})
        start = time.monotonic()
        inspection = projector.call_tool(self.route(action['route_id'])['mcp_name'], action['arguments'])
        self.assertLess((time.monotonic() - start) * 1000, retry['readback_timeout_ms'])
        self.assertFalse(inspection['isError'], inspection)
        reply = inspection['structuredContent']
        self.assertEqual(reply['request_id'], action['arguments']['request_id'])
        self.assertEqual(json.loads(inspection['content'][0]['text']), reply)
        self.assertTrue(accepts(reply, self.reply_schema), reply)
        self.assertEqual(reply['result']['payload']['selected_installation_ref'], 'local-2')
        slot = reply['result']['payload']['slot']
        self.assertEqual(slot['slot_id'], self.manifest['slot_id'])
        self.assertEqual(slot['manifest_digest'], self.bundle['manifest_digest'])
        self.assertIn('record', {operation['id'] for operation in slot['operations']})
        self.assertEqual(self.control_calls, [SLOT_INSPECT])

        # Probe the original admission again through a fresh projector and the JSON face.
        ready = Mock(return_value=False)
        with patch('slot_host.runtime.retention_deployment.load_local_retention',
                   return_value=SimpleNamespace(clients=SimpleNamespace(ready=ready))):
            reopened = self.projector().handle_envelope(copy.deepcopy(self.envelope))
        self.assertEqual(reopened, first)
        self.assertEqual(ready.call_args_list, [call(record_pin=V03_SHA, operation_id='record')])
        self.assertEqual(self.control_calls, [SLOT_INSPECT])
        self.effect_dispatch.assert_not_called()

    def test_rejects_readback_omitting_the_failed_installation(self):
        projector = self.projector()
        first = self.parked(projector)
        diagnostic = self.record(first)
        action = diagnostic['next_action']
        action['arguments'].pop('installation_ref', None)
        attempted = control_envelope(self.manifest, action['route_id'], action['arguments'], context=CONTEXT)
        prepared = projector.prepare(attempted, authenticated_context=CONTEXT)
        self.assertEqual(prepared['arguments']['installation_ref'], 'local-1')
        self.assert_rejected(self.with_record(first, diagnostic))
        self.assertEqual(self.control_calls, [])
        self.effect_dispatch.assert_not_called()

    def test_parked_readback_reports_an_uninspectable_target(self):
        projector = self.projector()
        payload = self.record_args['payload']
        for target in (
            {'installation_ref': 'local-2'},
            {'slot_id': self.manifest['slot_id'], 'installation_ref': 'unknown-installation'},
            {'slot_id': 'unenrolled-slot', 'installation_ref': 'local-2'},
        ):
            with self.subTest(target=target):
                arguments = self.args(payload={'operation_id': payload['operation_id'], **target})
                refusal = self.parked(projector, arguments)
                self.assertIn('Parked refusal readback is unavailable for the failed target.', refusal['not_verified'])
                self.assertFalse(any(note.startswith(PREFIX) for note in refusal['not_verified']))
        self.assertEqual(self.control_calls, [])
        self.effect_dispatch.assert_not_called()

    def test_rejects_coherently_substituted_failure_predicate(self):
        first = self.parked(self.projector())
        self.assertEqual(self.through_owner(first), first)
        diagnostic = self.record(first)
        diagnostic['failed_predicate'] = 'installation_ready'
        diagnostic['retry_condition']['predicate'] = 'installation_ready'
        self.assert_rejected(self.with_record(first, diagnostic))

    def test_error_diagnose_still_classifies_the_observed_refusal(self):
        projector = self.projector()
        refusal = self.parked(projector)
        diagnostic = self.record(refusal)
        evidence_ref = f"evidence:{diagnostic['request_sha256']}"
        diagnosed = projector.call_tool(self.route(DIAGNOSE)['mcp_name'], {
            'request_id': 'diagnose-parked',
            'payload': {
                'operation': 'record',
                'attempt_ref': diagnostic['request_id'],
                'provider_error': {'source': 'control', 'code': refusal['code'],
                                   'cause': diagnostic['failed_predicate'], 'evidence_ref': evidence_ref},
            },
        })
        self.assertFalse(diagnosed['isError'])
        payload = diagnosed['structuredContent']['result']['payload']
        self.assertEqual((payload['category'], payload['code'], payload['retryable']),
                         ('control_refusal', PARKED, False))
        self.assertEqual(payload['evidence_refs'], [evidence_ref])
        self.assertEqual(self.control_calls, [DIAGNOSE])
        self.effect_dispatch.assert_not_called()

    def test_accepts_valid_result_and_rejects_malformed_inner_payload(self):
        projector = self.projector()
        first = self.parked(projector)
        self.record(first)
        normal = projector.prepare(self.envelope, authenticated_context=CONTEXT)
        valid = control_reply(public.REQUEST_ID, 'OK', ok=True, effective=digest(normal),
                              result={'kind': 'host_result', 'payload': {'ok': True},
                                      'outside_capsule': True})
        self.assertEqual(self.through_owner(valid), valid)
        invalid = copy.deepcopy(valid)
        invalid['result']['payload']['ok'] = 'true'
        self.assert_rejected(invalid)

    def test_rejects_foreign_request_id(self):
        first = self.parked(self.projector())
        self.assertEqual(self.through_owner(first), first)
        self.assert_rejected({**first, 'request_id': 'foreign-request'})
        diagnostic = {**self.record(first), 'request_id': 'foreign-request'}
        self.assert_rejected(self.with_record(first, diagnostic))

    def test_rejects_stale_reply_schema_pin(self):
        first = self.parked(self.projector())
        self.assertEqual(self.through_owner(first), first)
        self.assert_rejected(first, stale_pin=True)
        self.record(first)

    def test_rejects_unavailable_and_effectful_remedies(self):
        # The effectful provider row is admitted in the public fixture catalog.
        self.assertEqual(self.route('host.visual.compare')['availability'], 'parked')
        effectful = self.route('ext.rea.record')
        self.assertEqual(effectful['availability'], 'admitted')
        self.assertTrue(effectful['required_effects'])
        first = self.parked(self.projector())
        self.assertEqual(self.through_owner(first), first)
        for route_id in ('host.visual.compare', effectful['id']):
            with self.subTest(route_id=route_id):
                diagnostic = self.record(first)
                diagnostic['next_action']['route_id'] = route_id
                self.assert_rejected(self.with_record(first, diagnostic))
        self.effect_dispatch.assert_not_called()

    def test_rejects_substituted_diagnostic_binding_and_retry_policy(self):
        first = self.parked(self.projector())
        self.assertEqual(self.through_owner(first), first)
        for field, value in (
            ('exchange_generation', 'f' * 64),
            ('request_sha256', 'f' * 64),
            ('reply_schema_sha256', 'f' * 64),
            ('retry_condition', {'predicate': PREDICATE, 'automatic_retry': True}),
        ):
            with self.subTest(field=field):
                diagnostic = {**self.record(first), field: value}
                self.assert_rejected(self.with_record(first, diagnostic))

    def test_cli_and_mcp_reproduce_one_parked_refusal_its_reason_and_zero_starts(self):
        self.witness_is_live()
        normal = self.normalize(self.envelope)
        self.assertEqual((digest(self.envelope), digest(normal)), (PARKED_ENVELOPE_DIGEST, PARKED_REQUEST_DIGEST))
        self.assertEqual(normal, self.projector().prepare(self.envelope, authenticated_context=CONTEXT))
        reason = str(_LocalRetentionParked())

        def refusing_owner(envelope):
            # An offline owner can raise the same refusal only after normalization.
            self.normalize(envelope)
            raise _LocalRetentionParked()

        observed = {}
        for origin, build in (('local', self.projector), ('owner', lambda: self.projector(refusing_owner))):
            for face in ('cli', 'mcp', 'json'):
                with self.subTest(origin=origin, face=face), zero_starts() as started:
                    if origin == 'local':
                        with self.retention_not_ready() as ready:
                            reply, delivery = self.send(face, build(), RECORD, self.record_args)
                        ready.assert_called_once_with(record_pin=V03_SHA, operation_id='record')
                    else:
                        reply, delivery = self.send(face, build(), RECORD, self.record_args)
                self.assertEqual(started, [])
                observed[origin, face] = reply
                self.assertEqual((reply['request_id'], reply['code'], reply['result'],
                                  reply['effective_request_sha256']),
                                 (public.REQUEST_ID, PARKED, {}, digest(normal)))
                self.assertEqual(reply['not_verified'][0], reason)
                self.assert_delivered(face, reply, delivery, PARKED)
        for origin in ('local', 'owner'):
            for face in ('mcp', 'json'):
                self.assertEqual(jcs_bytes(observed[origin, face]), jcs_bytes(observed[origin, 'cli']))
        self.assertEqual(observed['owner', 'cli']['not_verified'], [reason])
        self.assertEqual(len(observed['local', 'cli']['not_verified']), 2)
        diagnostic = self.record(observed['local', 'cli'])
        self.assertEqual((diagnostic['failed_predicate'], diagnostic['request_sha256'], diagnostic['request_id'],
                          diagnostic['exchange_generation'], diagnostic['reply_schema_sha256']),
                         (PREDICATE, digest(normal), public.REQUEST_ID, None,
                          self.bundle['control_schema_digests'][public.CONTROL_REPLY]))
        self.assertEqual(normal['arguments']['payload']['installation_ref'], 'local-2')
        self.assertEqual(diagnostic['next_action']['arguments'],
                         {'request_id': f'readback:{digest(normal)}', 'slot_id': self.manifest['slot_id'],
                          'installation_ref': 'local-2'})

        # The published readback is passive on both faces and names the same target.
        action = diagnostic['next_action']
        expected = digest(self.normalize(control_envelope(self.manifest, SLOT_INSPECT, action['arguments'],
                                                          context=CONTEXT)))
        start = time.monotonic()
        readback = self.both_faces(self.projector, SLOT_INSPECT, action['arguments'])
        self.assertLess((time.monotonic() - start) * 1000, diagnostic['retry_condition']['readback_timeout_ms'])
        for face in FACES:
            reply, delivery = readback[face]
            self.assert_delivered(face, reply, delivery, 'OK')
            payload = reply['result']['payload']
            self.assertEqual((reply['request_id'], reply['effective_request_sha256']),
                             (action['arguments']['request_id'], expected))
            self.assertEqual((payload['slot']['slot_id'], payload['slot']['manifest_digest'],
                              payload['selected_installation_ref']),
                             (self.manifest['slot_id'], self.bundle['manifest_digest'], 'local-2'))
        self.assertEqual(self.control_calls, [SLOT_INSPECT, SLOT_INSPECT])
        self.effect_dispatch.assert_not_called()

    def test_readback_response_for_another_target_or_attempt_is_rejected_on_both_faces(self):
        first = self.parked(self.projector())
        action = self.record(first)['next_action']
        request_id = action['arguments']['request_id']
        envelope = control_envelope(self.manifest, SLOT_INSPECT, action['arguments'], context=CONTEXT)
        inspect = self.route(SLOT_INSPECT)['mcp_name']
        nominal = self.both_faces(self.projector, SLOT_INSPECT, action['arguments'])['mcp'][0]
        genuine = self.projector()

        # Authentic responses: the genuine owner answers other targets under the same request id.
        other_installation = genuine.call_tool(inspect, {'request_id': request_id,
                                                         'slot_id': self.manifest['slot_id'],
                                                         'installation_ref': 'local-1'})['structuredContent']
        republished = dict(self.manifest, **{'$comment': 'SPDX-License-Identifier: MIT'})
        other_generation = self.projector(publication=(republished, self.generate(republished))) \
            .call_tool(inspect, action['arguments'])['structuredContent']
        other_attempt = genuine.call_tool(inspect, {**action['arguments'], 'request_id': 'readback:' + 'f' * 64}) \
            ['structuredContent']
        self.assertTrue(other_installation['ok'] and other_generation['ok'] and other_attempt['ok'])
        self.assertEqual(other_installation['result']['payload']['selected_installation_ref'], 'local-1')
        rebound_installation = {**copy.deepcopy(other_installation),
                                'effective_request_sha256': digest(self.normalize(envelope))}
        rebound_generation = {**copy.deepcopy(other_generation),
                              'effective_request_sha256': digest(self.normalize(envelope))}
        # Output bytes stay fixed: each re-bound response differs from the accepted
        # one in exactly one bound field.
        payload, other = nominal['result']['payload'], rebound_installation['result']['payload']
        self.assertEqual(differing(nominal, rebound_installation), {'result'})
        self.assertEqual(differing(other, payload), {'selected_installation_ref'})
        other = rebound_generation['result']['payload']
        self.assertEqual(differing(nominal, rebound_generation), {'result'})
        self.assertEqual(differing(other, payload), {'slot'})
        self.assertEqual(differing(other['slot'], payload['slot']), {'manifest_digest'})
        self.assertNotEqual(other['slot']['manifest_digest'], payload['slot']['manifest_digest'])
        self.assertEqual(differing(nominal, other_attempt), {'request_id', 'effective_request_sha256'})
        self.assertEqual(differing(other_installation, rebound_installation), {'effective_request_sha256'})
        rebound_slot = copy.deepcopy(nominal)
        rebound_slot['result']['payload']['slot']['slot_id'] = 'beta'
        self.assertEqual(differing(rebound_slot['result']['payload']['slot'], payload['slot']), {'slot_id'})

        for label, response in (('authentic_bytes', other_installation),
                                ('rebound_installation', rebound_installation),
                                ('rebound_slot', rebound_slot),
                                ('rebound_generation', rebound_generation),
                                ('other_original_attempt', other_attempt)):
            with self.subTest(substitution=label):
                forwarded = []

                def inspector(envelope, response=response, forwarded=forwarded):
                    forwarded.append(envelope)
                    return copy.deepcopy(response)

                rejected = self.both_faces(lambda: self.projector(inspector), SLOT_INSPECT, action['arguments'])
                for face in FACES:
                    self.assert_refusal(face, *rejected[face], 'SCHEMA_INVALID', envelope)
                self.assertEqual(forwarded, [envelope, envelope])
        self.effect_dispatch.assert_not_called()

    def test_readback_response_with_only_the_effective_digest_changed_is_rejected_on_both_faces(self):
        first = self.parked(self.projector())
        action = self.record(first)['next_action']
        envelope = control_envelope(self.manifest, SLOT_INSPECT, action['arguments'], context=CONTEXT)
        nominal = self.both_faces(self.projector, SLOT_INSPECT, action['arguments'])['mcp'][0]
        for label, effective in (('envelope_digest', digest(envelope)),
                                 ('parked_request_digest', first['effective_request_sha256']),
                                 ('absent', None), ('unrelated', 'f' * 64)):
            with self.subTest(substitution=label):
                changed = {**copy.deepcopy(nominal), 'effective_request_sha256': effective}
                self.assertEqual(differing(nominal, changed), {'effective_request_sha256'})

                def inspector(envelope, changed=changed):
                    return copy.deepcopy(changed)

                rejected = self.both_faces(lambda: self.projector(inspector), SLOT_INSPECT, action['arguments'])
                for face in FACES:
                    self.assert_refusal(face, *rejected[face], 'SCHEMA_INVALID', envelope)
        self.effect_dispatch.assert_not_called()

    def test_each_substituted_retained_terminal_is_rejected_on_cli_and_mcp(self):
        first = self.parked(self.projector())
        self.assertEqual(self.through_owner(first), first)

        def retained(change):
            def substitute(reply):
                record = self.record(reply)
                change(record)
                return self.with_record(reply, record)
            return substitute

        def installation(record):
            record['next_action']['arguments']['installation_ref'] = 'local-1'

        def generation(record):
            record['exchange_generation'] = successor.CANONICAL_CODEFACTS_FIXTURE_GENERATION

        def attempt(record):
            record['request_id'] = 'another-attempt'

        def attempt_digest(record):
            record['request_sha256'] = 'f' * 64

        def readback_attempt(record):
            record['next_action']['arguments']['request_id'] = 'readback:' + 'f' * 64

        def terminal(record):
            record['failed_predicate'] = record['retry_condition']['predicate'] = 'installation_ready'

        def automatic_retry(record):
            record['retry_condition']['automatic_retry'] = True

        def effective_digest(reply):
            # The carrier hash the owner path reported before the readback was bound.
            return {**reply, 'effective_request_sha256': PARKED_ENVELOPE_DIGEST}

        for label, substitute in (('selected_installation', retained(installation)),
                                  ('generation', retained(generation)),
                                  ('original_attempt', retained(attempt)),
                                  ('original_attempt_digest', retained(attempt_digest)),
                                  ('readback_attempt', retained(readback_attempt)),
                                  ('retained_terminal', retained(terminal)),
                                  ('automatic_retry', retained(automatic_retry)),
                                  ('effective_request_digest', effective_digest)):
            with self.subTest(substitution=label):
                substituted = substitute(copy.deepcopy(first))

                forwarded = []

                def owner(envelope, substituted=substituted, forwarded=forwarded):
                    forwarded.append(envelope)
                    return copy.deepcopy(substituted)

                rejected = self.both_faces(lambda: self.projector(owner), RECORD, self.record_args)
                for face in FACES:
                    self.assert_refusal(face, *rejected[face], 'SCHEMA_INVALID', self.envelope)
                self.assertEqual(forwarded, [self.envelope, self.envelope])
        self.effect_dispatch.assert_not_called()

    def test_uncertain_outcome_keeps_its_fence_and_reservation_across_cli_and_mcp_retries(self):
        # The same request is first refused by the unready retention probe, before any claim.
        parked = self.parked(self.projector())
        record = self.record(parked)
        handoff = ComparisonHandoff(runner='runner', inspector='inspector',
                                    admit_comparison=None, read_source=None)
        claims = FencedClaims(public.REQUEST_ID)

        def claiming_owner(envelope, *, retention=None):
            self.assertIs(retention, handoff)
            self.control_calls.append(UNCERTAIN)
            outcome = claims.lookup(self.normalize(envelope))
            if outcome in (UNCERTAIN, 'INTERRUPTED'):
                raise PublicationError(UNCERTAIN, 'The original attempt must be reconciled before any retry.')
            raise PublicationError(outcome, 'The retry changed the normalized request.')

        def claimer():
            return self.projector(claiming_owner, retention=handoff)

        replies = []
        for index, face in enumerate(('cli', 'mcp', 'json', 'cli', 'mcp')):
            with self.subTest(call=index, face=face), zero_starts() as started:
                reply, delivery = self.send(face, claimer(), RECORD, self.record_args)
            self.assertEqual(started, [])
            self.assert_delivered(face, reply, delivery, UNCERTAIN)
            replies.append(reply)
            if index == 0:
                fenced = claims.snapshot()
        normal = self.normalize(self.envelope)
        self.assertTrue(all(jcs_bytes(reply) == jcs_bytes(replies[0]) for reply in replies))
        # Every retry names the fenced claim itself and publishes no readback.
        self.assertEqual((replies[0]['ok'], replies[0]['result'], replies[0]['not_verified'],
                          replies[0]['request_id'], replies[0]['effective_request_sha256']),
                         (False, {}, [], public.REQUEST_ID, digest(normal)))
        self.assertEqual((claims.claim[0], record['request_sha256']), (digest(normal), digest(normal)))
        self.assertEqual(claims.snapshot(), fenced)
        self.assertEqual((claims.claim[2:], claims.writes, claims.launches), (['fenced', 'unknown'], 1, 0))
        self.assertEqual(claims.reservations, {claims.claim[1]: {'request_id': public.REQUEST_ID, 'credits': 1}})

        # A changed retry conflicts with the same claim and releases nothing.
        changed = copy.deepcopy(self.record_args)
        changed['payload']['operation_id'] = 'replay'
        refused = self.both_faces(claimer, RECORD, changed)
        for face in FACES:
            reply, delivery = refused[face]
            self.assert_delivered(face, reply, delivery, CONFLICT)
            self.assertEqual((reply['ok'], reply['result'], reply['not_verified']), (False, {}, []))
        self.assertEqual(claims.snapshot(), fenced)

        # The earlier parked readback cannot ride on the uncertain terminal.
        smuggled = {**replies[0], 'not_verified': [PREFIX + jcs_bytes(record).decode('utf-8')]}

        def returning_owner(envelope, *, retention=None):
            self.assertIs(retention, handoff)
            self.control_calls.append(UNCERTAIN)
            return copy.deepcopy(smuggled)

        rejected = self.both_faces(lambda: self.projector(returning_owner, retention=handoff),
                                   RECORD, self.record_args)
        for face in FACES:
            self.assert_refusal(face, *rejected[face], 'SCHEMA_INVALID', self.envelope)
        self.assertEqual(claims.snapshot(), fenced)
        self.assertEqual(len(self.control_calls), 9)
        self.effect_dispatch.assert_not_called()

    def test_only_refusals_before_normalization_keep_the_envelope_digest_on_both_faces(self):
        undeclared = copy.deepcopy(self.record_args)
        undeclared['payload']['undeclared'] = True
        envelope = control_envelope(self.manifest, RECORD, undeclared, context=CONTEXT)
        self.assert_code('SCHEMA_INVALID', self.normalize, envelope)
        refused = self.both_faces(self.projector, RECORD, undeclared)
        for face in FACES:
            reply, delivery = refused[face]
            self.assert_delivered(face, reply, delivery, 'SCHEMA_INVALID')
            self.assertEqual((reply['ok'], reply['result'], reply['not_verified'], reply['effective_request_sha256']),
                             (False, {}, [], digest(envelope)))

        def conflicting_owner(envelope):
            raise PublicationError(CONFLICT, 'Request id reuses a claim with different intent.')

        undelivered = SlotProjector(self.manifest, self.bundle, **self.sources(),
                                    context=CONTEXT, authenticated_context=CONTEXT)
        for build, code in ((lambda: self.projector(conflicting_owner), CONFLICT),
                            (lambda: undelivered, UNDELIVERED)):
            with self.subTest(code=code):
                refused = self.both_faces(build, RECORD, self.record_args)
                for face in FACES:
                    self.assert_refusal(face, *refused[face], code, self.envelope)
        self.effect_dispatch.assert_not_called()
