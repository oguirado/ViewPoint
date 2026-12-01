# SPDX-License-Identifier: AGPL-3.0-only
"""Offline inventory, asset listing and retained export of an owned fixture."""

from hashlib import sha256
import json
from pathlib import Path
from struct import Struct

from slot_host.projections.schema import digest, jcs_bytes
from slot_host.runtime.live_park import LIVE_EXECUTION_PARKED

from .format_reference import describe_archive, read_archive, reassemble_export


OPERATIONS = {
    'container_walk': 'binary_ingest',
    'game_assets_list': 'export',
    'game_assets_export': 'export',
}
FAMILY = 'b2uf'
VARIANT = 'b2uf-v1'
WITNESS_PATH = Path(__file__).with_name('retained-format.fixture.json')
WITNESS_SHA256 = 'a8d85f13b6f7fbfd9a2da81c60fd9b7118de92cc6b704e06728413a5cc91e31e'
EQUAL_CONTENT_WITNESS_SHA256 = '7f4cd35875984f8c1e35a072f86e62bb654162773aca73985f6349699358d738'
FIXTURE_CASES = ('retained-format', 'equal-content')
HEADER = Struct('>4sBBH')
ENTRY = Struct('>BH')
KINDS = {1: 'asset', 2: 'opaque'}
MAX_BYTES = 65535
MAX_MEMBERS = 32
MAX_OCCURRENCES = 256


def _assert(condition, code):
    if not condition:
        raise ValueError(code)


def _exact(actual, expected, code):
    _assert(jcs_bytes(actual) == jcs_bytes(expected), code)


def _hex_bytes(value, limit, code):
    _assert(type(value) is str and len(value) <= 2 * limit, code)
    try:
        decoded = bytes.fromhex(value)
    except ValueError as error:
        raise ValueError(code) from error
    _assert(decoded.hex() == value, code)
    return decoded


def _fixture(fixture_case):
    _assert(fixture_case in FIXTURE_CASES, 'fixture_case')
    path, pin = (WITNESS_PATH, WITNESS_SHA256)
    if fixture_case == 'equal-content':
        path = WITNESS_PATH.with_name('equal-content.fixture.json')
        pin = EQUAL_CONTENT_WITNESS_SHA256
    with path.open('rb') as source:
        raw = source.read(4097)
    _assert(len(raw) <= 4096 and sha256(raw).hexdigest() == pin, 'fixture_witness_pin')
    witness = json.loads(raw)
    _assert((witness['origin'], witness['family'], witness['variant']) == ('fixture', FAMILY, VARIANT),
            'fixture_scope')
    archive = _hex_bytes(witness['source_hex'], MAX_BYTES, 'fixture_source_hex')
    _assert(sha256(archive).hexdigest() == witness['source_sha256'], 'fixture_source_pin')
    return archive, witness, pin


def _range(raw, ordinal, kind, offset, end):
    return {'kind': kind, 'ordinal': ordinal, 'offset': offset, 'length': end - offset,
            'sha256': sha256(raw[offset:end]).hexdigest()}


def inventory_archive(raw):
    """Parse only the B2UF fixture grammar and account for every source byte."""
    _assert(type(raw) is bytes and HEADER.size <= len(raw) <= MAX_BYTES, 'archive_size')
    magic, version, member_count, occurrence_count = HEADER.unpack_from(raw)
    _assert(magic == b'B2UF', 'archive_family')
    _assert(version == 1, 'archive_version')
    _assert(0 < member_count <= MAX_MEMBERS and 0 < occurrence_count <= MAX_OCCURRENCES,
            'archive_directory_count')
    occurrence_start = HEADER.size + member_count * ENTRY.size
    metadata_end = occurrence_start + occurrence_count
    _assert(metadata_end <= len(raw), 'archive_truncated_directory')
    order = list(raw[occurrence_start:metadata_end])
    _assert(all(member < member_count for member in order), 'archive_occurrence_member')

    ranges = [_range(raw, None, 'metadata', 0, metadata_end)]
    offset = metadata_end
    directory = raw[HEADER.size:occurrence_start]
    for ordinal, (tag, length) in enumerate(ENTRY.iter_unpack(directory)):
        _assert(tag in KINDS, 'archive_chunk_kind')
        end = offset + length
        _assert(0 < length and end <= len(raw), 'archive_chunk_extent')
        ranges.append(_range(raw, ordinal, KINDS[tag], offset, end))
        offset = end
    _assert(offset == len(raw), 'archive_trailing_bytes')
    return _inventory(raw, ranges, order)


def _inventory(raw, ranges, order):
    source_sha256 = sha256(raw).hexdigest()
    opaque = [row for row in ranges if row['kind'] == 'opaque']
    occurrences = [
        {'seq': seq, 'ordinal': ordinal, 'kind': ranges[ordinal + 1]['kind'],
         'sha256': ranges[ordinal + 1]['sha256']}
        for seq, ordinal in enumerate(order)
    ]
    residuals = [
        {'kind': 'undecoded_range', 'ordinal': row['ordinal'], 'reason': 'opaque fixture member',
         'source_sha256': source_sha256, 'offset': row['offset'], 'length': row['length'],
         'sha256': row['sha256']}
        for row in opaque
    ]
    return {'origin': 'fixture', 'family': FAMILY, 'variant': VARIANT,
            'source_sha256': source_sha256, 'ranges': ranges, 'occurrences': occurrences,
            'coverage': {'total_bytes': len(raw), 'asset_bytes': sum(
                row['length'] for row in ranges if row['kind'] == 'asset'),
                'metadata_bytes': ranges[0]['length'], 'opaque_bytes': sum(row['length'] for row in opaque),
                'status': 'partial' if opaque else 'complete'},
            'residuals': residuals}


def _assets(inventory):
    return [row for row in inventory['occurrences'] if row['kind'] == 'asset']


def _export(raw, inventory):
    artifacts = []
    directory = bytearray()
    payloads = bytearray()
    tags = {kind: tag for tag, kind in KINDS.items()}
    for row in inventory['ranges'][1:]:
        data = raw[row['offset']:row['offset'] + row['length']]
        artifacts.append({'ordinal': row['ordinal'], 'kind': row['kind'], 'sha256': row['sha256'],
                          'data_hex': data.hex()})
        directory.extend(ENTRY.pack(tags[row['kind']], len(data)))
        payloads.extend(data)
    order = bytes(row['ordinal'] for row in inventory['occurrences'])
    rebuilt = HEADER.pack(b'B2UF', 1, len(artifacts), len(order)) + directory + order + payloads
    return {'inventory_sha256': digest(inventory), 'artifacts': artifacts, 'archive_hex': rebuilt.hex()}


def _reopen_export(export, inventory, raw, ranges, order, members):
    _assert(type(export) is dict and set(export) == {'inventory_sha256', 'artifacts', 'archive_hex'},
            'export_fields')
    _assert(export['inventory_sha256'] == digest(inventory), 'export_inventory_binding')
    rebuilt = _hex_bytes(export['archive_hex'], MAX_BYTES, 'export_archive_bytes')
    rebuilt_ranges, rebuilt_order, _ = read_archive(rebuilt)
    _exact(rebuilt_order, order, 'export_archive_occurrences')
    _exact(rebuilt_ranges, ranges, 'export_archive_ranges')
    reassembled = reassemble_export(raw, ranges, members, export['artifacts'])
    _assert(reassembled == raw == rebuilt, 'export_archive_round_trip')
    return sha256(reassembled).hexdigest()


def _reopen(operation, result, raw, witness, witness_pin):
    role = OPERATIONS.get(operation)
    _assert(role is not None, 'fixture_operation')
    output_key = {'game_assets_list': 'assets', 'game_assets_export': 'export'}.get(operation)
    keys = {'inventory'} if output_key is None else {'inventory', output_key}
    _assert(type(result) is dict and set(result) == keys, 'fixture_result_fields')

    ranges, order, members = read_archive(raw)
    _exact(ranges, witness['ranges'], 'witness_ranges')
    _exact(order, witness['ordered_members'], 'witness_occurrences')
    reference = {'origin': 'fixture', 'family': FAMILY, 'variant': VARIANT,
                 **describe_archive(raw, ranges, order)}
    inventory = result['inventory']
    _assert(type(inventory) is dict and set(inventory) == set(reference), 'inventory_fields')
    _exact(inventory['ranges'], ranges, 'inventory_ranges')
    _exact(inventory['occurrences'], reference['occurrences'], 'inventory_occurrences')
    _exact(inventory['residuals'], reference['residuals'], 'inventory_residuals')
    _exact(inventory, reference, 'inventory_binding')

    receipt = {'origin': 'fixture', 'execution_profile': 'offline_fixture', 'promotion': False,
               'live_status': LIVE_EXECUTION_PARKED, 'role': role, 'operation_id': operation,
               'family': FAMILY, 'variant': VARIANT, 'source_sha256': witness['source_sha256'],
               'fixture_witness_sha256': witness_pin, 'inventory_sha256': digest(reference)}
    if operation == 'game_assets_list':
        reference_assets = [row for row in reference['occurrences'] if row['kind'] == 'asset']
        _exact(result['assets'], reference_assets, 'asset_list_occurrences')
        receipt['asset_list_sha256'] = digest(result['assets'])
    if operation == 'game_assets_export':
        receipt['round_trip_sha256'] = _reopen_export(
            result['export'], inventory, raw, ranges, order, members)
        receipt['export_sha256'] = digest(result['export'])
    return receipt


def run_format(operation, *, fixture_case='retained-format'):
    """Run a fixture-only operation and publish a receipt after reference readback."""
    _assert(operation in OPERATIONS, 'fixture_operation')
    raw, witness, witness_pin = _fixture(fixture_case)
    inventory = inventory_archive(raw)
    result = {'inventory': inventory}
    if operation == 'game_assets_list':
        result['assets'] = _assets(inventory)
    if operation == 'game_assets_export':
        result['export'] = _export(raw, inventory)
    receipt = _reopen(operation, result, raw, witness, witness_pin)
    return {'result': result, 'receipt': receipt}


def reopen_format(operation, report):
    """Reopen a retained report against the pinned fixture and check its receipt."""
    _assert(type(report) is dict and set(report) == {'result', 'receipt'}, 'fixture_report_fields')
    retained = report['receipt']
    _assert(type(retained) is dict, 'fixture_receipt')
    case_by_pin = {WITNESS_SHA256: 'retained-format', EQUAL_CONTENT_WITNESS_SHA256: 'equal-content'}
    pin = retained.get('fixture_witness_sha256')
    _assert(type(pin) is str and pin in case_by_pin, 'fixture_receipt_witness')
    raw, witness, witness_pin = _fixture(case_by_pin[pin])
    receipt = _reopen(operation, report['result'], raw, witness, witness_pin)
    _exact(retained, receipt, 'fixture_receipt')
    return receipt
