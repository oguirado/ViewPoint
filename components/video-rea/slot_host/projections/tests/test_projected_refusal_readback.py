# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the pinned projection carrier and its parked readback offline."""

import copy
import hashlib
import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from slot_host.projections import SlotProjector, control_envelope, jcs_bytes
from slot_host.projections.mcp_lane import control_reply
from slot_host.projections.schema import accepts, digest, standalone
from slot_host.projections.tests import test_projections as public
from slot_host.runtime import tools
from slot_host.runtime.evidence_projection import V03_SHA


RECORD = 'host.behaviour.record'
DIAGNOSE = 'host.error.diagnose'
SLOT_INSPECT = 'host.slot.inspect'
PARKED = 'LIVE_EXECUTION_PARKED'
PREDICATE = 'local_open_retention_ready'
PREFIX = 'rea.slot.project refusal: '
CONTEXT = {'caller': 'agent', 'agent_instance': 'projected-refusal-fixture'}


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

    def projector(self, dispatch=None):
        if dispatch is not None:
            return SlotProjector(self.manifest, self.bundle, **self.sources(),
                                 dispatch=dispatch, context=CONTEXT, authenticated_context=CONTEXT)

        def fixture_owner(envelope, *, retention=None):
            normalized = projector.prepare(envelope, authenticated_context=CONTEXT)
            self.assertEqual(envelope['op'], 'rea.slot.project')
            self.control_calls.append(normalized['route_id'])
            if normalized['route_id'] == DIAGNOSE:
                return tools.handle_diagnostic_control(normalized)
            if normalized['route_id'] == SLOT_INSPECT:
                self.assertEqual(normalized['arguments']['slot_id'], self.manifest['slot_id'])
                slot = {key: copy.deepcopy(self.manifest[key]) for key in (
                    'schema', 'slot_id', 'status', 'upstream', 'provider_ref', 'capabilities',
                    'perception', 'record_replay', 'comparison', 'evidence', 'conformance',
                    'discovery', 'operations',
                )}
                slot['manifest_digest'] = self.bundle['manifest_digest']
                for probe in slot['capabilities']['prerequisite_probes']:
                    probe.pop('argv')
                    probe['verified_state'] = self.binding['probes'][probe['id']]
                for operation in slot['operations']:
                    row = self.route(f"ext.{slot['slot_id']}.{operation['id']}")
                    operation['binding_kind'] = operation.pop('binding')['kind']
                    operation['availability'] = row['availability']
                    operation['conformance_receipt_ref'] = row['conformance_receipt_ref']
                payload = {
                    'slot': slot,
                    'installation_refs': self.bundle['installation_refs'],
                    'selected_installation_ref': normalized['arguments'].get('installation_ref'),
                    'conformance_receipt_ref': None,
                    'unresolved_conformance_refs': self.bundle['unresolved_conformance_refs'],
                }
                return control_reply(normalized['request_id'], 'OK', ok=True,
                                     result={'kind': 'host_result', 'payload': payload, 'outside_capsule': True},
                                     effective=digest(normalized))
            return self.effect_dispatch(envelope, retention=retention)

        projector = SlotProjector(self.manifest, self.bundle, **self.sources(),
                                  dispatch=fixture_owner, context=CONTEXT, authenticated_context=CONTEXT)
        return projector

    def parked(self, projector, arguments=None):
        ready = Mock(return_value=False)
        with patch('slot_host.runtime.retention_deployment.load_local_retention',
                   return_value=SimpleNamespace(clients=SimpleNamespace(ready=ready))):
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
