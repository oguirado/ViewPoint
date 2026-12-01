# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded Chromium Pickle/ASAR reader for owned offline fixtures."""

import os
import re
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from struct import unpack_from

from factory.re_factory.kernel.profiles import KernelError, decode_json, is_sha256

MAX_PACKAGE_BYTES = 512 * 2**20
MAX_HEADER_BYTES = 2 * 2**20
READ_CHUNK_BYTES = 2**20
MAX_ENTRIES = 2048
MAX_DEPTH = 24
_COMPONENT = re.compile(r"[A-Za-z0-9._@+-]{1,128}")
_OFFSET = re.compile(r"0|[1-9][0-9]{0,9}")
_SESSION_NAMES = {
    "blob_storage", "cookies", "cookies-journal", "local storage", "session storage", "indexeddb",
    "leveldb", "login data", "web data", "network", "service worker", "sessions",
}
_DEVICE_NAME = re.compile(r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?")


class PackageRefusal(ValueError):
    """Privacy-safe refusal code. No caller-supplied values appear in diagnostics."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def digest(data):
    return sha256(data).hexdigest()


def strict_json(raw, code):
    try:
        return decode_json(raw, profile="S")
    except KernelError:
        raise PackageRefusal(code) from None


def safe_member_id(value):
    if type(value) is not str or not 1 <= len(value) <= 512:
        return False
    parts = value.split("/")
    return len(parts) <= MAX_DEPTH and all(
        part.casefold() not in _SESSION_NAMES
        and not part.casefold().startswith(".env")
        and _COMPONENT.fullmatch(part)
        and not part.endswith(".")
        and not _DEVICE_NAME.fullmatch(part)
        for part in parts
    )


def _open_package(path):
    try:
        parts = Path(path).absolute().parts
        if parts[0] != "/" or len(parts) < 2 or ".." in parts:
            raise PackageRefusal("unsafe_package_path")
        directory_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY | os.O_CLOEXEC
        parent = os.open("/", directory_flags)
        try:
            for component in parts[1:-1]:
                child = os.open(component, directory_flags, dir_fd=parent)
                os.close(parent)
                parent = child
            fd = os.open(
                parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                dir_fd=parent,
            )
        finally:
            os.close(parent)
        return fd
    except (OSError, TypeError, ValueError) as error:
        if isinstance(error, PackageRefusal):
            raise
        raise PackageRefusal("package_unavailable") from None


def _file_state(fd):
    try:
        info = os.fstat(fd)
    except OSError:
        raise PackageRefusal("package_unavailable") from None
    if not stat.S_ISREG(info.st_mode):
        raise PackageRefusal("unsafe_package_path")
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns


class _Package:
    def __init__(self, fd):
        self.fd = fd
        self.state = _file_state(fd)
        self.size = self.state[0]
        if not 16 <= self.size <= MAX_PACKAGE_BYTES:
            raise PackageRefusal("package_extent")

    def check_unchanged(self):
        if _file_state(self.fd) != self.state:
            raise PackageRefusal("package_changed_during_read")

    def chunks(self, offset, length):
        end = offset + length
        if not 0 <= offset <= end <= self.size:
            raise PackageRefusal("package_extent")
        while offset < end:
            try:
                data = os.pread(self.fd, min(READ_CHUNK_BYTES, end - offset), offset)
            except OSError:
                raise PackageRefusal("package_unavailable") from None
            if not data:
                raise PackageRefusal("package_changed_during_read")
            offset += len(data)
            yield data

    def read(self, offset, length):
        if length > MAX_HEADER_BYTES:
            raise PackageRefusal("package_read_budget")
        return b"".join(self.chunks(offset, length))

    def hash(self, offset, length):
        hasher = sha256()
        for chunk in self.chunks(offset, length):
            hasher.update(chunk)
        return hasher.hexdigest()

    def extent(self, offset, length):
        return {"offset": offset, "length": length, "sha256": self.hash(offset, length)}


@contextmanager
def reopen_package(path, expected_sha256):
    """Verify the package pin and retain the same descriptor through all range reads."""
    if not is_sha256(expected_sha256):
        raise PackageRefusal("package_pin_required")
    fd = _open_package(path)
    try:
        archive = _Package(fd)
        actual = archive.hash(0, archive.size)
        archive.check_unchanged()
        if actual != expected_sha256:
            raise PackageRefusal("package_pin_mismatch")
        try:
            yield archive
        finally:
            archive.check_unchanged()
    finally:
        os.close(fd)


@dataclass(frozen=True)
class Member:
    name: str
    offset: int
    length: int

    def extent(self, archive, integrity):
        if integrity is None:
            return archive.extent(self.offset, self.length)
        return {
            "offset": self.offset, "length": self.length,
            "sha256": _integrity(integrity, archive, self),
        }


def _integrity(value, archive, member):
    if (type(value) is not dict or value.keys() != {"algorithm", "hash", "blockSize", "blocks"}
            or value["algorithm"] != "SHA256" or not is_sha256(value["hash"])
            or type(value["blockSize"]) is not int or value["blockSize"] <= 0
            or type(value["blocks"]) is not list):
        raise PackageRefusal("member_integrity")
    block_size = value["blockSize"]
    # Electron's writer hashes the empty final block for an empty file.
    expected_blocks = max(1, (member.length + block_size - 1) // block_size)
    if len(value["blocks"]) != expected_blocks:
        raise PackageRefusal("member_integrity")
    member_hash = sha256()
    for index, block_digest in enumerate(value["blocks"]):
        start = index * block_size
        block_hash = sha256()
        for chunk in archive.chunks(member.offset + start, min(block_size, member.length - start)):
            block_hash.update(chunk)
            member_hash.update(chunk)
        if block_hash.hexdigest() != block_digest:
            raise PackageRefusal("member_integrity")
    result = member_hash.hexdigest()
    if result != value["hash"]:
        raise PackageRefusal("member_integrity")
    return result


def parse_archive(archive):
    framing, header_length, payload_length, json_length = unpack_from("<4I", archive.read(0, 16))
    body = 8 + header_length
    padded_length = (json_length + 3) & ~3
    if (framing != 4 or not 8 <= header_length <= MAX_HEADER_BYTES or body > archive.size
            or payload_length != header_length - 4 or payload_length != 4 + padded_length
            or json_length == 0):
        raise PackageRefusal("header_extent")
    raw_header = archive.read(16, padded_length)
    if any(raw_header[json_length:]):
        raise PackageRefusal("header_extent")
    header = strict_json(raw_header[:json_length], "malformed_header")
    if type(header) is not dict or header.keys() != {"files"}:
        raise PackageRefusal("malformed_header")

    members = []
    integrity = {}
    entries = 0

    def walk(files, prefix):
        nonlocal entries
        if type(files) is not dict:
            raise PackageRefusal("malformed_header")
        seen = set()
        for name, entry in files.items():
            entries += 1
            if entries > MAX_ENTRIES:
                raise PackageRefusal("entry_budget")
            member_id = prefix + name
            if "/" in name or not safe_member_id(member_id) or name.casefold() in seen:
                raise PackageRefusal("unsafe_member_path")
            seen.add(name.casefold())
            if type(entry) is not dict:
                raise PackageRefusal("malformed_header")
            if "link" in entry:
                raise PackageRefusal("linked_member")
            if "unpacked" in entry:
                raise PackageRefusal("unpacked_member")
            if entry.keys() == {"files"}:
                walk(entry["files"], member_id + "/")
                continue
            if not {"size", "offset"} <= entry.keys() <= {"size", "offset", "executable", "integrity"}:
                raise PackageRefusal("malformed_header")
            size, offset = entry["size"], entry["offset"]
            if (type(size) is not int or size < 0 or type(offset) is not str
                    or not _OFFSET.fullmatch(offset)
                    or ("executable" in entry and type(entry["executable"]) is not bool)):
                raise PackageRefusal("member_extent")
            position = body + int(offset)
            if position + size > archive.size:
                raise PackageRefusal("member_extent")
            member = Member(member_id, position, size)
            members.append(member)
            if "integrity" in entry:
                if entry["integrity"] is None:
                    raise PackageRefusal("member_integrity")
                integrity[member_id] = entry["integrity"]

    walk(header["files"], "")
    physical = sorted((member for member in members if member.length), key=lambda item: item.offset)
    end = body
    for member in physical:
        if member.offset < end:
            raise PackageRefusal("overlapping_members")
        end = member.offset + member.length
    return body, members, physical, integrity
