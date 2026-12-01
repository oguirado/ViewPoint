# SPDX-License-Identifier: AGPL-3.0-only
"""Reference reader for the synthetic B2UF format."""

from hashlib import sha256
from io import BytesIO


def read_archive(raw):
    """Reopen the archive using the documented byte layout."""
    if not 8 <= len(raw) <= 65535:
        raise ValueError('reference archive size')
    source = BytesIO(raw)

    def read(size):
        data = source.read(size)
        if len(data) != size:
            raise ValueError('reference truncated field')
        return data

    def extent(kind, ordinal, offset, data):
        return {'kind': kind, 'ordinal': ordinal, 'offset': offset, 'length': len(data),
                'sha256': sha256(data).hexdigest()}

    if read(5) != b'B2UF\x01':
        raise ValueError('reference family or version')
    member_count = ord(read(1))
    occurrence_count = int.from_bytes(read(2), 'big')
    if not 1 <= member_count <= 32 or not 1 <= occurrence_count <= 256:
        raise ValueError('reference directory count')

    directory = []
    for _ in range(member_count):
        tag = read(1)
        size = int.from_bytes(read(2), 'big')
        if tag not in (b'\x01', b'\x02') or size == 0:
            raise ValueError('reference member descriptor')
        directory.append(('asset' if tag == b'\x01' else 'opaque', size))

    order = list(read(occurrence_count))
    if any(member >= member_count for member in order):
        raise ValueError('reference unbound occurrence')
    ranges = [extent('metadata', None, 0, raw[:source.tell()])]
    members = []
    for ordinal, (kind, size) in enumerate(directory):
        offset = source.tell()
        data = read(size)
        ranges.append(extent(kind, ordinal, offset, data))
        members.append(data)
    if source.read(1):
        raise ValueError('reference trailing bytes')
    return ranges, order, members


def describe_archive(raw, ranges, order):
    """Resolve occurrences by directory ordinal and account for opaque extents."""
    members = {row['ordinal']: row for row in ranges[1:]}
    source_digest = sha256(raw).hexdigest()
    occurrences = []
    for seq, ordinal in enumerate(order):
        member = members[ordinal]
        occurrences.append({'seq': seq, 'ordinal': member['ordinal'], 'kind': member['kind'],
                            'sha256': member['sha256']})

    residuals = []
    opaque_bytes = 0
    for member in members.values():
        if member['kind'] == 'opaque':
            residuals.append({'kind': 'undecoded_range', 'ordinal': member['ordinal'],
                              'offset': member['offset'], 'length': member['length'],
                              'sha256': member['sha256'], 'source_sha256': source_digest,
                              'reason': 'opaque fixture member'})
            opaque_bytes += member['length']

    metadata_bytes = ranges[0]['length']
    coverage = {'total_bytes': len(raw), 'metadata_bytes': metadata_bytes,
                'opaque_bytes': opaque_bytes, 'asset_bytes': len(raw) - metadata_bytes - opaque_bytes,
                'status': 'partial' if residuals else 'complete'}
    return {'source_sha256': source_digest, 'ranges': ranges,
            'occurrences': occurrences, 'residuals': residuals, 'coverage': coverage}


def reassemble_export(raw, ranges, members, artifacts):
    """Rebuild from source metadata and each separately verified export payload."""
    if type(artifacts) is not list or len(artifacts) != len(members):
        raise ValueError('export_artifact_count')
    rebuilt = bytearray(raw[:ranges[0]['length']])
    for extent, member, artifact in zip(ranges[1:], members, artifacts, strict=True):
        if type(artifact) is not dict or set(artifact) != {'ordinal', 'kind', 'sha256', 'data_hex'}:
            raise ValueError('export_artifact_fields')
        if type(artifact['ordinal']) is not int or any(
            artifact[key] != extent[key] for key in ('ordinal', 'kind', 'sha256')
        ):
            raise ValueError('export_artifact_binding')
        encoded = artifact['data_hex']
        if type(encoded) is not str or encoded != member.hex():
            raise ValueError('export_artifact_bytes')
        rebuilt.extend(bytes.fromhex(encoded))
    return bytes(rebuilt)
