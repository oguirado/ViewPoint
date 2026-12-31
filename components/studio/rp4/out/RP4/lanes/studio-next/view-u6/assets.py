"""Verify the licensed archive and pin the selected UAL sampler payload."""
import hashlib
import json
from pathlib import PurePosixPath
import struct
from zipfile import ZipFile

from common import ARCHIVE, EVIDENCE, GLB, RUNTIME, SOURCE_ACTION, sha, write


def read_glb():
    with GLB.open("rb") as stream:
        magic, version, _ = struct.unpack("<4sII", stream.read(12))
        size, kind = struct.unpack("<II", stream.read(8))
        if (magic, version, kind) != (b"glTF", 2, 0x4E4F534A):
            raise ValueError("invalid pinned UAL GLB")
        document = json.loads(stream.read(size))
        size, kind = struct.unpack("<II", stream.read(8))
        binary = stream.read(size)
        if kind != 0x004E4942 or len(binary) != size:
            raise ValueError("invalid UAL binary payload")
    return document, binary


def action_digest():
    document, binary = read_glb()
    action, = [a for a in document["animations"] if a["name"] == SOURCE_ACTION]
    encode = lambda obj: json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(encode(action))
    indices = sorted({sampler[key] for sampler in action["samplers"] for key in ("input", "output")})
    for index in indices:
        accessor = document["accessors"][index]
        view = document["bufferViews"][accessor["bufferView"]]
        start = view.get("byteOffset", 0)
        digest.update(encode(accessor))
        digest.update(binary[start:start + view["byteLength"]])
    return digest.hexdigest()


def prepare():
    destination = RUNTIME / "assets"
    with ZipFile(ARCHIVE) as archive:
        for info in archive.infolist():
            member = PurePosixPath(info.filename)
            if member.is_absolute() or ".." in member.parts:
                raise ValueError(f"unsafe archive entry: {member}")
            output = destination / str(member)
            if info.is_dir():
                output.mkdir(parents=True, exist_ok=True)
                continue
            data = archive.read(info)
            if output.is_file() and sha(output) == hashlib.sha256(data).hexdigest():
                continue
            output.parent.mkdir(parents=True, exist_ok=True)
            pending = output.with_suffix(output.suffix + ".pending")
            pending.write_bytes(data)
            pending.replace(output)
    write(EVIDENCE / "ual-action.json", {
        "rc": 0, "archive": str(ARCHIVE), "archive_sha256": sha(ARCHIVE),
        "member": str(GLB.relative_to(destination)), "member_sha256": sha(GLB),
        "action_name": SOURCE_ACTION, "action_sha256": action_digest(),
        "hash_basis": "canonical GLB action and referenced sampler accessor data",
        "license": "CC0 1.0 [CITED]",
    })


if __name__ == "__main__":
    prepare()
