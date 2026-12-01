# SPDX-License-Identifier: AGPL-3.0-only
"""Validate admitted source-map bytes and project exact generated coordinates."""

import base64
import binascii
import re
from dataclasses import dataclass

from .asar import PackageRefusal, digest, safe_member_id, strict_json

MAX_MAP_BYTES = 512 * 1024
_INLINE = b"data:application/json;base64,"
_VLQ = {code: index for index, code in enumerate(
    b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
)}


@dataclass(frozen=True)
class SourceMapPin:
    """A caller-admitted local map bound to one generated member and reference."""

    reference: str
    generated_sha256: str
    sha256: str
    data: bytes


def _vlq(segment):
    values = []
    value = shift = 0
    for char in segment:
        digit = _VLQ.get(ord(char))
        if digit is None or shift > 30:
            raise PackageRefusal("malformed_source_map")
        value |= (digit & 31) << shift
        if digit & 32:
            shift += 5
            continue
        values.append(-(value >> 1) if value & 1 else value >> 1)
        if len(values) > 5:
            raise PackageRefusal("malformed_source_map")
        value = shift = 0
    if shift or len(values) not in (1, 4, 5):
        raise PackageRefusal("malformed_source_map")
    return values


def _mapping(raw, coordinates):
    record = strict_json(raw, "malformed_source_map")
    if type(record) is not dict or type(record.get("version")) is not int or record["version"] != 3:
        raise PackageRefusal("malformed_source_map")
    sources, names, mappings = record.get("sources"), record.get("names", []), record.get("mappings")
    if ("sections" in record or type(sources) is not list or type(names) is not list
            or type(mappings) is not str or not all(type(item) is str for item in sources + names)):
        raise PackageRefusal("malformed_source_map")
    matched = {}
    source = original_line = original_column = name = 0
    for line, segments in enumerate(mappings.split(";")):
        column = 0
        if not segments:
            continue
        for index, segment in enumerate(segments.split(",")):
            values = _vlq(segment)
            if values[0] < 0 or (index and values[0] == 0):
                raise PackageRefusal("malformed_source_map")
            column += values[0]
            if len(values) == 1:
                continue
            source += values[1]
            original_line += values[2]
            original_column += values[3]
            if not 0 <= source < len(sources) or min(original_line, original_column) < 0:
                raise PackageRefusal("malformed_source_map")
            if len(values) == 5:
                name += values[4]
                if not 0 <= name < len(names):
                    raise PackageRefusal("malformed_source_map")
            if (line, column) in coordinates:
                matched[line, column] = {
                    "source_index": source, "line": original_line, "utf16_column": original_column,
                }
    return matched


def read_map(reference, pin, generated_sha256, coordinates):
    if reference.startswith(_INLINE):
        if pin is not None:
            raise PackageRefusal("unused_source_map_pin")
        try:
            raw = base64.b64decode(reference[len(_INLINE):], validate=True)
        except binascii.Error:
            raise PackageRefusal("malformed_source_map") from None
        location = "embedded"
    else:
        try:
            relative = reference.decode("ascii").removeprefix("./")
        except UnicodeError:
            raise PackageRefusal("source_map_reference") from None
        if not safe_member_id(relative) or not relative.endswith(".map"):
            raise PackageRefusal("source_map_reference")
        if pin is None:
            raise PackageRefusal("unpinned_external_source_map")
        if pin.reference != relative or pin.generated_sha256 != generated_sha256:
            raise PackageRefusal("source_map_binding_mismatch")
        raw = pin.data
        location = "external"
    if not 0 < len(raw) <= MAX_MAP_BYTES:
        raise PackageRefusal("source_map_budget")
    map_sha256 = digest(raw)
    if pin is not None and pin.sha256 != map_sha256:
        raise PackageRefusal("source_map_pin_mismatch")
    return (
        {"location": location, "sha256": map_sha256, "length": len(raw)},
        _mapping(raw, coordinates),
    )


def generated_coordinates(raw, offsets):
    """Translate byte starts to zero-based source-map lines and UTF-16 columns."""
    positions = {}
    last_offset = line = column = 0
    for offset in sorted(set(offsets)):
        # Normalize CRLF and standalone CR along with the ECMAScript line separators.
        pieces = re.split(r"\r\n|[\r\n\u2028\u2029]", raw[last_offset:offset].decode("utf-8"))
        if len(pieces) > 1:
            line += len(pieces) - 1
            column = 0
        column += len(pieces[-1].encode("utf-16-le")) // 2
        positions[offset] = (line, column)
        last_offset = offset
    return positions
