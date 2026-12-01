# SPDX-License-Identifier: AGPL-3.0-only

from copy import deepcopy
from hashlib import sha256
from importlib import import_module
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from factory.re_factory.codefacts import (
    FactAdmissionError, admit_fixture_facts, reopen_fixture_facts,
    verify_fixture_admission_receipt,
)
from factory.re_factory.kernel import canonical_s
from slot_host.projections.schema import digest


PACKAGE = 'slot_host.adapters.craft-anything'
adapter = import_module(f'{PACKAGE}.adapter_gate')
fixture_format = import_module(f'{PACKAGE}.fixture_format')
reference = import_module(f'{PACKAGE}.format_reference')
WALK = 'container_walk'
LIST = 'game_assets_list'
EXPORT = 'game_assets_export'
ROLES = {WALK: 'binary_ingest', LIST: 'export', EXPORT: 'export'}
CASE = 'equal-content'
SOURCE = bytes.fromhex(
    '423255460104000701000802000301000802000400020100020300'
    '4c4556454c3d370a00ff4c4c4556454c3d370a52fe0d0a'
)
SOURCE_PIN = sha256(SOURCE).hexdigest()
B3_RECEIPT_PIN = '5d49295cc2e737bb26533f97d53604d36fa4d2facb34f77b374cbdc2ea52a444'
ORDER = [0, 2, 1, 0, 2, 3, 0]
EXTENTS = [('metadata', None, 0, 27), ('asset', 0, 27, 8), ('opaque', 1, 35, 3),
           ('asset', 2, 38, 8), ('opaque', 3, 46, 4)]
PAYLOADS = [b'LEVEL=7\n', b'\x00\xffL', b'LEVEL=7\n', b'R\xfe\r\n']


def run(operation):
    return adapter.OfflineKit.run_format(operation, fixture_case=CASE)


def rehash_export(report):
    result, receipt = report['result'], report['receipt']
    inventory_pin = digest(result['inventory'])
    result['export']['inventory_sha256'] = inventory_pin
    receipt['inventory_sha256'] = inventory_pin
    receipt['export_sha256'] = digest(result['export'])


def merge_residuals(inventory):
    first, second = inventory['residuals']
    start = first['offset']
    end = second['offset'] + second['length']
    inventory['residuals'] = [
        {**first, 'length': end - start, 'sha256': sha256(SOURCE[start:end]).hexdigest()},
    ]


class EqualContentTests(unittest.TestCase):
    def test_operations_bind_occurrences_to_ordinals_and_reassemble_every_payload(self):
        reports = {}
        with patch('subprocess.Popen', side_effect=AssertionError('fixture attempted to spawn')):
            for operation, role in ROLES.items():
                output = BytesIO()
                with patch.object(adapter.sys, 'stdout') as stdout:
                    stdout.buffer = output
                    self.assertEqual(adapter.main([
                        '--fixture-operation', operation, '--fixture-case', CASE,
                    ]), 0)
                report = json.loads(output.getvalue())
                reports[operation] = report
                receipt = adapter.OfflineKit.reopen_format(operation, report)
                self.assertEqual(receipt, report['receipt'])
                self.assertEqual((receipt['operation_id'], receipt['role']), (operation, role))
                self.assertEqual(receipt['source_sha256'], SOURCE_PIN)
                self.assertEqual(receipt['origin'], 'fixture')
                self.assertEqual(receipt['execution_profile'], 'offline_fixture')
                self.assertIs(receipt['promotion'], False)
                self.assertEqual(receipt['live_status'], 'LIVE_EXECUTION_PARKED')

        inventory = reports[WALK]['result']['inventory']
        for report in reports.values():
            self.assertEqual(report['result']['inventory'], inventory)
        self.assertEqual([(r['kind'], r['ordinal'], r['offset'], r['length'])
                          for r in inventory['ranges']], EXTENTS)
        for row, (_, _, offset, length) in zip(inventory['ranges'], EXTENTS, strict=True):
            self.assertEqual(row['sha256'], sha256(SOURCE[offset:offset + length]).hexdigest())
        self.assertEqual([(r['seq'], r['ordinal']) for r in inventory['occurrences']],
                         list(enumerate(ORDER)))
        assets = reports[LIST]['result']['assets']
        self.assertEqual([(r['seq'], r['ordinal']) for r in assets],
                         [(0, 0), (1, 2), (3, 0), (4, 2), (6, 0)])
        self.assertEqual({r['sha256'] for r in assets}, {sha256(PAYLOADS[0]).hexdigest()})
        self.assertEqual(inventory['coverage'], {
            'total_bytes': 50, 'metadata_bytes': 27, 'asset_bytes': 16, 'opaque_bytes': 7,
            'status': 'partial',
        })
        self.assertEqual([(r['kind'], r['ordinal'], r['offset'], r['length'], r['sha256'])
                          for r in inventory['residuals']], [
            ('undecoded_range', 1, 35, 3, sha256(PAYLOADS[1]).hexdigest()),
            ('undecoded_range', 3, 46, 4, sha256(PAYLOADS[3]).hexdigest()),
        ])

        export_report = reports[EXPORT]
        export = export_report['result']['export']
        archive = bytes.fromhex(export['archive_hex'])
        ranges, order, members = reference.read_archive(archive)
        self.assertEqual((ranges, order, members), (inventory['ranges'], ORDER, PAYLOADS))
        self.assertEqual([(a['ordinal'], bytes.fromhex(a['data_hex'])) for a in export['artifacts']],
                         list(enumerate(PAYLOADS)))
        self.assertEqual(reference.reassemble_export(SOURCE, ranges, members, export['artifacts']),
                         SOURCE)
        self.assertEqual(archive, SOURCE)
        self.assertEqual(export_report['receipt']['round_trip_sha256'], SOURCE_PIN)

    def test_retained_export_replays_through_frozen_b3_consumer(self):
        retained = adapter.PACKAGE.joinpath('equal-content.receipt.json').read_bytes()
        self.assertEqual(retained, adapter.jcs_bytes(run(EXPORT)) + b'\n')
        reports = {WALK: run(WALK), LIST: run(LIST), EXPORT: json.loads(retained)}
        projection = reopen_fixture_facts('b2uf', reports)
        self.assertEqual([(r['member'], r['range']['offset']) for r in projection['occurrences']],
                         [(0, 27), (2, 38), (1, 35), (0, 27), (2, 38), (3, 46), (0, 27)])
        self.assertEqual([(r['member'], r['range']['offset'], r['value'])
                          for r in projection['typed_facts']],
                         [(0, 27, sha256(PAYLOADS[0]).hexdigest()),
                          (2, 38, sha256(PAYLOADS[2]).hexdigest())])
        self.assertEqual([(r['range']['offset'], r['range']['length'])
                          for r in projection['codefacts']['residuals']], [(35, 3), (46, 4)])
        receipt = admit_fixture_facts('b2uf', reports, projection)
        raw_receipt = canonical_s(receipt)
        self.assertEqual(verify_fixture_admission_receipt(
            'b2uf', reports, projection, receipt_bytes=raw_receipt,
            receipt_sha256=B3_RECEIPT_PIN,
        ), receipt)
        self.assertEqual((receipt['status'], receipt['rc']), ('OK', 0))
        self.assertEqual(receipt['round_trip_sha256'], SOURCE_PIN)

        reports[WALK] = adapter.OfflineKit.run_format(WALK)
        with self.assertRaisesRegex(FactAdmissionError, 'b2_source_job_mismatch'):
            reopen_fixture_facts('b2uf', reports)

    def test_rehashed_occurrence_points_to_byte_identical_sibling(self):
        original = run(EXPORT)
        original_inventory = original['result']['inventory']
        for changes in ({3: 2}, {3: 2, 4: 0}):
            with self.subTest(changes=changes):
                report = deepcopy(original)
                inventory = report['result']['inventory']
                for seq, sibling in changes.items():
                    inventory['occurrences'][seq]['ordinal'] = sibling
                rehash_export(report)
                self.assertEqual(
                    [{k: v for k, v in r.items() if k != 'ordinal'}
                     for r in inventory['occurrences']],
                    [{k: v for k, v in r.items() if k != 'ordinal'}
                     for r in original_inventory['occurrences']],
                )
                self.assertEqual(inventory['ranges'], original_inventory['ranges'])
                self.assertEqual(inventory['coverage'], original_inventory['coverage'])
                for field in ('archive_hex', 'artifacts'):
                    self.assertEqual(report['result']['export'][field],
                                     original['result']['export'][field])
                if len(changes) > 1:
                    self.assertEqual(sorted(r['ordinal'] for r in inventory['occurrences']),
                                     sorted(ORDER))
                with self.assertRaisesRegex(ValueError, 'inventory_occurrences'):
                    adapter.OfflineKit.reopen_format(EXPORT, report)

        listing = json.loads(adapter.jcs_bytes(run(LIST)))
        listing['result']['assets'][2]['ordinal'] = 2
        listing['receipt']['asset_list_sha256'] = digest(listing['result']['assets'])
        with self.assertRaisesRegex(ValueError, 'asset_list_occurrences'):
            adapter.OfflineKit.reopen_format(LIST, listing)

    def test_rehashed_residual_cannot_span_intervening_asset(self):
        report = run(EXPORT)
        export = report['result']['export']
        original_export = deepcopy(export)
        inventory = report['result']['inventory']
        merge_residuals(inventory)
        rehash_export(report)
        self.assertEqual(export['archive_hex'], original_export['archive_hex'])
        self.assertEqual(export['artifacts'], original_export['artifacts'])
        with self.assertRaisesRegex(ValueError, 'inventory_residuals'):
            adapter.OfflineKit.reopen_format(EXPORT, report)

    def test_reference_refuses_producer_errors_before_receipt_publication(self):
        clean_inventory = run(WALK)['result']['inventory']
        swapped = deepcopy(clean_inventory)
        swapped['occurrences'][3]['ordinal'] = 2
        merged = deepcopy(clean_inventory)
        merge_residuals(merged)
        for defective, code in ((swapped, 'inventory_occurrences'), (merged, 'inventory_residuals')):
            with self.subTest(code=code), patch.object(
                fixture_format, '_inventory', return_value=defective,
            ):
                with self.assertRaisesRegex(ValueError, code):
                    run(WALK)

    def test_export_rejects_substituted_ordinal_and_opaque_payload(self):
        for member, field, value, code in (
            (0, 'ordinal', 2, 'export_artifact_binding'),
            (1, 'data_hex', b'\x00\xffX'.hex(), 'export_artifact_bytes'),
        ):
            with self.subTest(member=member):
                report = run(EXPORT)
                report['result']['export']['artifacts'][member][field] = value
                rehash_export(report)
                with self.assertRaisesRegex(ValueError, code):
                    adapter.OfflineKit.reopen_format(EXPORT, report)

    def test_witness_selection_refuses_unknown_and_substituted_pins(self):
        with self.assertRaisesRegex(ValueError, 'fixture_case'):
            adapter.OfflineKit.run_format(EXPORT, fixture_case='../equal-content')
        report = run(EXPORT)
        original_pin = report['receipt']['fixture_witness_sha256']
        report['receipt']['fixture_witness_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'fixture_receipt_witness'):
            adapter.OfflineKit.reopen_format(EXPORT, report)
        legacy = adapter.OfflineKit.run_format(EXPORT)
        report['receipt']['fixture_witness_sha256'] = legacy['receipt']['fixture_witness_sha256']
        self.assertNotEqual(original_pin, report['receipt']['fixture_witness_sha256'])
        with self.assertRaisesRegex(ValueError, 'inventory_ranges'):
            adapter.OfflineKit.reopen_format(EXPORT, report)

    def test_fixture_receipts_cannot_open_live_operations(self):
        with patch('subprocess.Popen', side_effect=AssertionError('live gate attempted to spawn')):
            for operation, role in ROLES.items():
                with self.subTest(operation=operation):
                    receipt = adapter.OfflineKit.reopen_format(operation, run(operation))
                    live_args = {'profile': 'external_process', 'origin': 'private'}
                    absent = adapter.check_live_admission(role, operation, **live_args)
                    self.assertEqual(absent['reason'], 'LIVE_EVIDENCE_REQUIRED')
                    self.assertEqual(set(absent['gates'].values()), {'AUSENTE'})
                    refs = dict.fromkeys(absent['gates'], receipt['fixture_witness_sha256'])
                    unverified = adapter.check_live_admission(role, operation, refs=refs, **live_args)
                    self.assertEqual(set(unverified['gates'].values()), {'UNVERIFIED'})
                    fixture = adapter.check_live_admission(
                        role, operation, profile=receipt['execution_profile'], origin=receipt['origin'],
                    )
                    self.assertEqual(fixture['reason'], 'LIVE_ROUTE_MISMATCH')
                    for refusal in (absent, unverified, fixture):
                        self.assertIs(refusal['passed'], False)
                        self.assertEqual(refusal['installation'], 'not_installed')
                        self.assertEqual(refusal['status'], 'LIVE_EXECUTION_PARKED')
