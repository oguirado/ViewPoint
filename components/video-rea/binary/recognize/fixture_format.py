# SPDX-License-Identifier: AGPL-3.0-only
"""A bounded container format for B1U's authored fixture files."""

import re
from dataclasses import dataclass

MAX_ARCHIVE_BYTES = 4096
MAX_MEMBERS = 32
MAX_OCCURRENCES = 64
ORIGIN = b"origin=fixture"
DELIMITER = b"\n--\n"
MEMBER = re.compile(rb"([TUO]):([a-z][a-z0-9_]{0,31}):([1-9][0-9]{0,3})")
UNSIGNED = re.compile(rb"0|[1-9][0-9]{0,8}")
TEXT = re.compile(rb"[ -~]+")


class InventoryError(ValueError):
    """A fixture evidence gate refused the input."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Member:
    kind: bytes
    member_id: bytes
    offset: int
    data: bytes
    value: str | int | None


@dataclass(frozen=True)
class Archive:
    family: str
    variant: str
    body_offset: int
    members: tuple[Member, ...]
    occurrences: tuple[bytes, ...]

    def encode(self):
        rows = [header(self.family, self.variant), ORIGIN]
        for member in self.members:
            rows.append(b":".join((
                member.kind, member.member_id, str(len(member.data)).encode("ascii"),
            )))
        rows.append(b"OCC:" + b",".join(self.occurrences))
        return b"\n".join(rows) + DELIMITER + b"".join(row.data for row in self.members)


def header(family, variant):
    return f"REA-FIXTURE {family} {variant}".encode("ascii")


def parse_archive(raw, family, variant):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_ARCHIVE_BYTES:
        raise InventoryError("fixture_size")
    index, delimiter, payload = raw.partition(DELIMITER)
    rows = index.split(b"\n")
    if rows[0] != header(family, variant):
        raise InventoryError("family_mismatch")
    if not delimiter or not 4 <= len(rows) <= MAX_MEMBERS + 3 or rows[1] != ORIGIN:
        raise InventoryError("malformed_index")

    prefix, _, occurrence_list = rows[-1].partition(b":")
    occurrences = tuple(occurrence_list.split(b","))
    if prefix != b"OCC" or not 1 <= len(occurrences) <= MAX_OCCURRENCES:
        raise InventoryError("malformed_occurrences")

    body_offset = len(index) + len(delimiter)
    cursor = 0
    members = []
    seen = set()
    for row in rows[2:-1]:
        fields = MEMBER.fullmatch(row)
        if fields is None:
            raise InventoryError("malformed_member")
        kind, member_id, length = fields.groups()
        if member_id in seen:
            raise InventoryError("duplicate_member")
        seen.add(member_id)
        end = cursor + int(length)
        if end > len(payload):
            raise InventoryError("member_range")
        data = payload[cursor:end]
        value = None
        if kind == b"T":
            if TEXT.fullmatch(data) is None:
                raise InventoryError("invalid_text")
            value = data.decode("ascii")
        elif kind == b"U":
            if UNSIGNED.fullmatch(data) is None:
                raise InventoryError("invalid_unsigned")
            value = int(data)
        members.append(Member(kind, member_id, body_offset + cursor, data, value))
        cursor = end

    if cursor != len(payload):
        raise InventoryError("member_range")
    if any(member_id not in seen for member_id in occurrences):
        raise InventoryError("unknown_occurrence")
    return Archive(family, variant, body_offset, tuple(members), occurrences)
