# SPDX-License-Identifier: AGPL-3.0-only

from copy import deepcopy
from hashlib import sha256
from importlib import import_module
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from slot_host.projections.schema import digest


PACKAGE = 'slot_host.adapters.craft-anything'
adapter = import_module(f'{PACKAGE}.adapter_gate')
fixture_format = import_module(f'{PACKAGE}.fixture_format')
reference = import_module(f'{PACKAGE}.format_reference')

INVENTORY = 'container_walk'
LIST = 'game_assets_list'
EXPORT = 'game_assets_export'
SOURCE = bytes.fromhex(
    '423255460103000401000801000802000600010002'
    '53434f52453d340a53504545443d320a00ff4f500d0a'
)


class FixtureFormatTests(unittest.TestCase):
    def test_inventory_reopens_exact_tiling_and_opaque_residual(self):
        report = adapter.OfflineKit.run_format(INVENTORY)
        receipt = adapter.OfflineKit.reopen_format(INVENTORY, report)
        self.assertEqual(receipt, report['receipt'])
        self.assertEqual(receipt['operation_id'], INVENTORY)
        self.assertEqual(receipt['role'], 'binary_ingest')
        self.assertEqual(receipt['source_sha256'], sha256(SOURCE).hexdigest())
        self.assertEqual(receipt['origin'], 'fixture')
        self.assertEqual(receipt['execution_profile'], 'offline_fixture')
        self.assertIs(receipt['promotion'], False)
        self.assertEqual(receipt['live_status'], 'LIVE_EXECUTION_PARKED')
        inventory = report['result']['inventory']
        self.assertEqual(inventory['family'], 'b2uf')
        self.assertEqual(inventory['variant'], 'b2uf-v1')
        expected = [('metadata', 0, 21), ('asset', 21, 8), ('asset', 29, 8), ('opaque', 37, 6)]
        self.assertEqual([(r['kind'], r['offset'], r['length']) for r in inventory['ranges']], expected)
        for row, (_, offset, length) in zip(inventory['ranges'], expected, strict=True):
            self.assertEqual(row['sha256'], sha256(SOURCE[offset:offset + length]).hexdigest())
        self.assertEqual(inventory['coverage'], {'status': 'partial', 'total_bytes': 43,
                                                'metadata_bytes': 21, 'asset_bytes': 16, 'opaque_bytes': 6})
        self.assertEqual(inventory['residuals'], [
            {'kind': 'undecoded_range', 'ordinal': 2, 'reason': 'opaque fixture member',
             'source_sha256': sha256(SOURCE).hexdigest(), 'offset': 37, 'length': 6,
             'sha256': sha256(SOURCE[37:43]).hexdigest()},
        ])

    def test_asset_list_preserves_repeat_and_original_sequence(self):
        report = adapter.OfflineKit.run_format(LIST)
        self.assertEqual(adapter.OfflineKit.reopen_format(LIST, report)['role'], 'export')
        assets = report['result']['assets']
        self.assertEqual([(row['seq'], row['ordinal']) for row in assets], [(0, 0), (1, 1), (2, 0)])
        self.assertEqual(assets[0]['sha256'], assets[2]['sha256'])

    def test_export_reopens_materialized_assets_and_round_trips_without_spawn(self):
        output = BytesIO()
        with patch.object(adapter.sys, 'stdout') as stdout, patch(
            'subprocess.Popen', side_effect=AssertionError('offline format attempted to spawn')
        ):
            stdout.buffer = output
            self.assertEqual(adapter.main(['--fixture-operation', EXPORT]), 0)
            report = json.loads(output.getvalue())
            self.assertEqual(report, adapter.OfflineKit.run_format(EXPORT))
            self.assertEqual(adapter.OfflineKit.reopen_format(EXPORT, report), report['receipt'])
        export = report['result']['export']
        rebuilt = bytes.fromhex(export['archive_hex'])
        self.assertEqual(rebuilt, SOURCE)
        ranges, order, payloads = reference.read_archive(rebuilt)
        self.assertEqual(ranges, report['result']['inventory']['ranges'])
        self.assertEqual(order, [0, 1, 0, 2])
        self.assertEqual(payloads, [b'SCORE=4\n', b'SPEED=2\n', b'\x00\xffOP\r\n'])
        self.assertEqual([bytes.fromhex(row['data_hex']) for row in export['artifacts']], payloads)
        self.assertEqual(report['receipt']['round_trip_sha256'], sha256(SOURCE).hexdigest())
        self.assertEqual(report['receipt']['export_sha256'], digest(export))

    def test_retained_export_reopens_and_reproduces_byte_for_byte(self):
        raw = adapter.PACKAGE.joinpath('retained-format.receipt.json').read_bytes()
        report = json.loads(raw)
        self.assertEqual(adapter.OfflineKit.reopen_format(EXPORT, report), report['receipt'])
        self.assertEqual(raw, adapter.jcs_bytes(adapter.OfflineKit.run_format(EXPORT)) + b'\n')

    def test_decoy_family_or_version_does_not_admit(self):
        for raw, code in ((b'UNTF' + SOURCE[4:], 'archive_family'),
                          (SOURCE[:4] + b'\x02' + SOURCE[5:], 'archive_version')):
            with self.subTest(code=code):
                with self.assertRaisesRegex(ValueError, code):
                    fixture_format.inventory_archive(raw)
                with self.assertRaisesRegex(ValueError, 'reference family or version'):
                    reference.read_archive(raw)

    def test_swapped_equal_length_chunks_fail_range_readback(self):
        report = adapter.OfflineKit.run_format(EXPORT)
        export = report['result']['export']
        swapped = SOURCE[:21] + SOURCE[29:37] + SOURCE[21:29] + SOURCE[37:]
        export['archive_hex'] = swapped.hex()
        report['receipt']['round_trip_sha256'] = sha256(swapped).hexdigest()
        report['receipt']['export_sha256'] = digest(export)
        with self.assertRaisesRegex(ValueError, 'export_archive_ranges'):
            adapter.OfflineKit.reopen_format(EXPORT, report)

    def test_omitted_repeat_fails_with_contiguous_renumbering(self):
        report = adapter.OfflineKit.run_format(INVENTORY)
        inventory = report['result']['inventory']
        inventory['occurrences'].pop(2)
        inventory['occurrences'][2]['seq'] = 2
        report['receipt']['inventory_sha256'] = digest(inventory)
        with self.assertRaisesRegex(ValueError, 'inventory_occurrences'):
            adapter.OfflineKit.reopen_format(INVENTORY, report)

    def test_repacked_archive_without_repeat_still_fails(self):
        report = adapter.OfflineKit.run_format(EXPORT)
        archive = SOURCE[:7] + b'\x03' + SOURCE[8:19] + SOURCE[20:]
        self.assertEqual(reference.read_archive(archive)[1], [0, 1, 2])
        report['result']['export']['archive_hex'] = archive.hex()
        with self.assertRaisesRegex(ValueError, 'export_archive_occurrences'):
            adapter.OfflineKit.reopen_format(EXPORT, report)

    def test_fake_export_with_an_unchanged_archive_and_resealed_receipt_fails(self):
        report = adapter.OfflineKit.run_format(EXPORT)
        export = report['result']['export']
        original = deepcopy(export['artifacts'])
        export['artifacts'] = []
        report['receipt']['export_sha256'] = digest(export)
        with self.assertRaisesRegex(ValueError, 'export_artifact_count'):
            adapter.OfflineKit.reopen_format(EXPORT, report)

        export['artifacts'] = original
        export['artifacts'][0]['data_hex'] = b'FAKE!=4\n'.hex()
        report['receipt']['export_sha256'] = digest(export)
        with self.assertRaisesRegex(ValueError, 'export_artifact_bytes'):
            adapter.OfflineKit.reopen_format(EXPORT, report)

    def test_dropped_residual_fails_even_with_opaque_range_still_present(self):
        report = adapter.OfflineKit.run_format(EXPORT)
        inventory = report['result']['inventory']
        inventory['residuals'] = []
        claimed_sha = digest(inventory)
        report['result']['export']['inventory_sha256'] = claimed_sha
        report['receipt']['inventory_sha256'] = claimed_sha
        report['receipt']['export_sha256'] = digest(report['result']['export'])
        with self.assertRaisesRegex(ValueError, 'inventory_residuals'):
            adapter.OfflineKit.reopen_format(EXPORT, report)

    def test_total_reader_rejects_truncation_and_malformed_directory(self):
        malformed = [SOURCE[:n] for n in range(len(SOURCE))]
        malformed.extend((SOURCE + b'\0', SOURCE[:5] + b'\xff' + SOURCE[6:],
                          SOURCE[:6] + b'\x01\x01' + SOURCE[8:],
                          SOURCE[:8] + b'\xff' + SOURCE[9:],
                          SOURCE[:9] + b'\0\0' + SOURCE[11:],
                          SOURCE[:17] + b'\x03' + SOURCE[18:]))
        for raw in malformed:
            with self.subTest(raw=raw.hex()):
                with self.assertRaises(ValueError):
                    fixture_format.inventory_archive(raw)
                with self.assertRaises(ValueError):
                    reference.read_archive(raw)

    def test_report_is_operation_bound_and_reference_is_reopened(self):
        report = adapter.OfflineKit.run_format(INVENTORY)
        report['receipt']['operation_id'] = EXPORT
        with self.assertRaisesRegex(ValueError, 'fixture_receipt'):
            adapter.OfflineKit.reopen_format(INVENTORY, report)
        with patch.object(fixture_format, 'read_archive', side_effect=ValueError('reference refusal')):
            with self.assertRaisesRegex(ValueError, 'reference refusal'):
                adapter.OfflineKit.run_format(EXPORT)

    def test_fixture_witness_is_pinned(self):
        with patch.object(fixture_format, 'WITNESS_SHA256', '0' * 64):
            with self.assertRaisesRegex(ValueError, 'fixture_witness_pin'):
                adapter.OfflineKit.run_format(INVENTORY)


class LiveAdmissionTests(unittest.TestCase):
    def test_joint_model_names_absent_receipts_and_parks_without_spawn(self):
        output = BytesIO()
        with patch.object(adapter.sys, 'stdout') as stdout, patch(
            'subprocess.Popen', side_effect=AssertionError('readiness check attempted to spawn')
        ):
            stdout.buffer = output
            self.assertEqual(adapter.main(['--check-live', 'binary_model', 'model']), 1)
        report = json.loads(output.getvalue())
        self.assertFalse(report['passed'])
        self.assertEqual(report['status'], 'LIVE_EXECUTION_PARKED')
        self.assertEqual(report['installation'], 'not_installed')
        for gate in ('RF-Q', 'U0 offline closure', 'U0 image', 'U1a manifest', 'U1a vectors',
                     'U6', 'U7', 'U8', 'U10', 'U15', 'production re.codefacts/v1 pins',
                     'sealed re.lift.job/v1 and verified origin'):
            self.assertEqual(report['gates'][gate], 'AUSENTE')

    def test_craft_and_joint_readiness_are_operation_scoped(self):
        craft = adapter.check_live_admission('export', EXPORT, profile='external_process', origin='private')
        self.assertEqual(craft['gates']['ConformanceReceipt'], 'AUSENTE')
        self.assertNotIn('U15', craft['gates'])
        load = adapter.check_live_admission('binary_ingest', 'load', profile='external_process',
                                            origin='private', holds=('H-15',), trace=True)
        self.assertEqual(load['gates']['H-15'], 'AUSENTE')
        self.assertEqual(load['gates']['C7 owner-approved physical path'], 'AUSENTE')
        self.assertEqual(load['gates']['U6'], 'AUSENTE')
        self.assertNotIn('U10', load['gates'])

    def test_submitted_pins_and_wrong_route_cannot_authorize_live(self):
        args = {'profile': 'external_process', 'origin': 'private'}
        report = adapter.check_live_admission('binary_model', 'model', **args)
        lookalikes = dict.fromkeys(report['gates'], 'a' * 64)
        lookalikes['U0 image'] = '0'
        report = adapter.check_live_admission('binary_model', 'model', **args, refs=lookalikes)
        self.assertFalse(report['passed'])
        self.assertEqual(report['gates']['U15'], 'UNVERIFIED')
        self.assertEqual(report['gates']['U0 image'], 'INVALID_SHA256')
        for role, operation, profile, origin in (
            ('binary_ingest', 'model', 'external_process', 'private'),
            ('binary_ingest', 'load', 'offline_fixture', 'fixture'),
            ('binary_ingest', 'load', 'external_process', 'fixture'),
            ('binary_ingest', 'record', 'external_process', 'private'),
        ):
            with self.subTest(operation=operation, profile=profile, origin=origin):
                report = adapter.check_live_admission(role, operation, profile=profile, origin=origin)
                self.assertFalse(report['passed'])
                self.assertEqual(report['reason'], 'LIVE_ROUTE_MISMATCH')
