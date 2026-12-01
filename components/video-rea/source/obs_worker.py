# SPDX-License-Identifier: AGPL-3.0-only
"""Decode and independently reopen the W1 evidence inside the fixture scope."""
from hashlib import file_digest
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from PIL import Image

from . import media, timeline
from .__main__ import main as source_cli
from .ingest import _rebuild_legacy_dense_manifest, compare_resume
from .obs import DEPENDENCY_FILES, RECEIPT, SCHEMA, VISION
from .proc import require_namespace, run_child
from .records import Contracts, canonical, digest


RECORDS = ("video_source.json", "clock.json", "frames.json", "frames.manifest.json",
           "keyframes.json")


def _file_sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _preflight(pins):
    require_namespace()
    # Bubblewrap creates a fresh network namespace. Verify that no host
    # interface is visible before reading the admitted file descriptor.
    interfaces = Path("/proc/net/dev").read_text().splitlines()[2:]
    if [row.split(":", 1)[0].strip() for row in interfaces] != ["lo"]:
        raise ValueError("fixture network namespace unavailable")
    dependencies = {name: _file_sha(path) for name, path in DEPENDENCY_FILES.items()}
    if dependencies != pins:
        raise ValueError("fixture dependency pin mismatch")
    contracts = Contracts()
    for validator in contracts.validators.values():
        validator.check_schema(validator.schema)
    vision_schema = DEPENDENCY_FILES["vision_schema"]
    Draft202012Validator.check_schema(json.loads(vision_schema.read_bytes()))
    sys.path.insert(0, str(VISION.parent))
    try:
        from visioncore.frame import validate_manifest
    finally:
        sys.path.pop(0)
    if Path(sys.modules[validate_manifest.__module__].__file__).resolve() != VISION / "frame.py":
        raise ValueError("vision validator outside the admitted dependency")
    with Image.new("RGB", (1, 1)) as image:
        image.save(BytesIO(), format="PNG")
    for name in ("ffmpeg", "ffprobe"):
        version = run_child([str(DEPENDENCY_FILES[name]), "-version"], max_stdout=65536)
        if not version.startswith(f"{name} version ".encode()):
            raise ValueError("decoder identity unavailable")
    Draft202012Validator.check_schema(json.loads(SCHEMA.read_bytes()))
    return {name: dependencies[name]
            for name in ("contracts", "vision_schema", "vision_frame", "ffmpeg", "ffprobe")}


def _receipt(recording, sha, size, dependencies, unavailable, *, legacy_dense=False):
    records = {name: timeline.read_regular(recording / name, 32 << 20) for name in RECORDS}
    refs = timeline.read_regular(recording / "refs.json", 65536)
    artifacts = {name: digest(data) for name, data in records.items()}
    if json.loads(refs) != {name: "af://sha256/" + value for name, value in artifacts.items()}:
        raise ValueError("W1 receipt pins differ")
    artifacts["refs.json"] = digest(refs)
    clock = json.loads(records["clock.json"])
    manifest = json.loads(records["frames.manifest.json"])
    if (clock["video_sha256"], clock["byte_size"]) != (sha, size):
        raise ValueError("W1 source identity differs")
    extent = (clock["width"], clock["height"])
    witnesses = []
    png_rgb = {}
    for index, (frame, tick) in enumerate(zip(manifest["frames"], clock["occurrences"], strict=True)):
        png_sha, rgb_sha = frame["file_sha256"], frame["sha256"]
        if ((frame["i"], tick["frame_index"], tick["artifact_ref"], tick["rgb_sha256"])
                != (index, index, "af://sha256/" + png_sha, rgb_sha)
                or (not legacy_dense and frame["render_index"] != index)):
            raise ValueError("W1 occurrence join differs")
        name = f"artifacts/{png_sha}.png"
        if not re.fullmatch(r"artifacts/[a-f0-9]{64}\.png", name) or frame["file"] != name:
            raise ValueError("invalid PNG locator")
        if name not in png_rgb:
            png = timeline.read_regular(recording / name, timeline.MAX_OWNER_PNG_BYTES)
            if digest(png) != png_sha:
                raise ValueError("PNG digest differs")
            with Image.open(BytesIO(png), formats=["PNG"]) as image:
                if image.mode != "RGB" or image.size != extent:
                    raise ValueError("PNG geometry differs")
                png_rgb[name] = digest(image.tobytes())
            artifacts[name] = png_sha
        if png_rgb[name] != rgb_sha:
            raise ValueError("PNG RGB witness differs")
        witnesses.append({"frame_index": index, "pts": tick["pts"],
                          "png_sha256": png_sha, "rgb_sha256": rgb_sha})

    if len(witnesses) != clock["frame_count"]:
        raise ValueError("incomplete W1 occurrence join")
    stream_fields = ("stream_index", "codec", "container", "decoder", "packet_clock",
                     "width", "height", "time_base", "sample_period_ms")
    receipt = {"schema": "rea.obs_clip_receipt/v1", "status": "OK", "origin": "private",
               "profile": "offline_fixture", "promotion": False, "source_sha256": sha,
               "source_bytes": size, "stream": {name: clock[name] for name in stream_fields},
               "dependencies": dependencies, "occurrences": witnesses, "artifacts": artifacts,
               "unavailable": unavailable}
    Draft202012Validator(json.loads(SCHEMA.read_bytes())).validate(receipt)
    return canonical(receipt)


def _retained_mount_is_read_only():
    try:
        rows = Path("/proc/self/mountinfo").read_bytes().splitlines()
    except OSError:
        return False

    matches = []
    for row in rows:
        mount, separator, filesystem = row.partition(b" - ")
        fields = mount.split()
        if len(fields) > 4 and fields[4] == b"/retained":
            if not separator or len(fields) < 6 or len(filesystem.split()) != 3:
                return False
            matches.append(fields[5].split(b","))
    # The mount's own options govern a read-only bind of a writable filesystem.
    return len(matches) == 1 and b"ro" in matches[0] and b"rw" not in matches[0]


def _worker(sha, sample_ms, unavailable, verify, pins):
    try:
        dependencies = _preflight(pins)
    except (OSError, ValueError, KeyError, ImportError, SchemaError):
        return 11
    os.umask(0o077)
    scratch = Path("/scratch")
    clip = scratch / "admitted"
    try:
        actual_sha, size = media.snapshot(Path("/input/clip"), clip)
    except (OSError, ValueError):
        return 10
    if actual_sha != sha:
        return 12

    bundle = scratch / "bundle"
    bundle.mkdir(mode=0o700)
    recording = bundle / "recording"
    source_args = [str(clip), "--out", str(recording), "--keyframe-period", str(sample_ms)]
    try:
        streams = media._probe(clip, ["-show_entries", "stream=codec_type"])["streams"]
        if streams != [{"codec_type": "video"}]:
            return 13
        if source_cli(source_args):
            return 13
    except (OSError, ValueError, KeyError):
        return 13
    try:
        retained = Path("/retained")
        retained_recording = retained / "recording"
        if verify:
            if not retained.is_dir() or {entry.name for entry in retained.iterdir()} != {RECEIPT, "recording"}:
                return 14
            if retained_recording.is_symlink() or not retained_recording.is_dir():
                return 14
        elif source_cli([*source_args, "--resume"]):
            return 14
        # The enclosing receiver regenerates the bundle for its own comparison.
        legacy_dense = ((verify or _retained_mount_is_read_only())
                        and _rebuild_legacy_dense_manifest(recording, retained_recording))
        receipt = _receipt(recording, sha, size, dependencies, unavailable, legacy_dense=legacy_dense)
        if verify:
            compare_resume(recording, retained_recording)
            if timeline.read_regular(retained / RECEIPT, len(receipt)) != receipt:
                return 14
        else:
            (bundle / RECEIPT).write_bytes(receipt)
    except (OSError, ValueError, KeyError, TypeError, ValidationError):
        return 14
    return 0


if __name__ == "__main__":
    sha, period, unavailable, action, pins = sys.argv[1:]
    sys.exit(_worker(sha, int(period), json.loads(unavailable), action == "verify", json.loads(pins)))
