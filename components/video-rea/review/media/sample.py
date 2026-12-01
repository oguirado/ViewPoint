# SPDX-License-Identifier: AGPL-3.0-only
"""Numbered media for `rea review`: one-based ordinals to RGB bytes and a bound identity.

`rea review --media <file.mp4|frames_dir>` needs exactly two things from the
media (REA_REVIEW_CONTRACT.md:3-5, CTX_RV_reacli.md:63-83)::

    sample(media, numbers)     -> ((ordinal, HxWx3 uint8 RGB bytes), ...)
    media_info(media, numbers) -> (media_sha256, {ordinal: (film_w, film_h, crop|None)})

`ordinal` is a one-based presentation index *inside this media*: frame 1 is the
first presented frame of the container, and ``0001.png`` is frame 1 of a picture
lane.  Both surfaces are the same numbering the review contract fixes for
questions and evidence (``SHOTS.json`` "one-based inclusive",
CTX_RV_inputs3d.md:139).  `sample` returns the pairs in strictly increasing
request order and returns one pair per request, so an equal-pixel repeat is two
pairs with identical bytes -- a repeated image is an occurrence, not a duplicate
(REA_REVIEW_CONTRACT.md:30).

`media_info` reports the frame gate `review/inputs/adapter.py` consumes:
``rasters[n] == (film_width, film_height, crop)`` with a half-open crop whose
pixels are the ones `sample` returns (CTX_RV_inputs3d.md:148-154). A container
uses the consistent presentation extent verified by the probe. For a numbered
PNG fixture, an owned ``gate.json`` supplies the film extent and a half-open
``box`` or explicit ``null`` for each requested ordinal. ``media_info`` requires
this layout and checks the recorded extent against each requested PNG. A bare
PNG lane can supply pixels through ``sample``.

Identity is per media kind, never inferred from pixels:

* a container is identified by the SHA-256 of its *finalized bytes*, taken from
  the single copy the bounded decoder then reads (`source.media.snapshot`,
  source/media.py:76-92), so metadata, pixels and digest are one set of bytes.
* a picture lane is identified by the SHA-256 of the canonical JSON of its
  ordered ``[ordinal, name, byte digest]`` rows plus its gate record, so two
  equal-looking files that swap names, or a file whose bytes change under an
  unchanged name, change the identity even when the sample is unaffected.

Live refusal.  This unit is offline and fixture-only.  There is no capture, no
capsule session, no network read and no model seat: `sample` and `media_info`
admit a local regular file or a local directory of numbered PNGs and nothing
else, and `refuse_live` returns the contract's `refusals[]` row for any other
seat.  A parked request is refused by literal, never answered with a verdict.

Bounds.  The container path is the existing bounded decoder, unchanged:
``source.media`` caps the input at 1 GiB, the frame at 8 MiB, the count and the
cumulative RGB extent, and it verifies the demux/frame PTS join and the
``showinfo`` checksum of every returned frame.  The picture path reuses the same
extent caps and admits the 8/16-bit, non-interlaced, grey/RGB/RGBA PNG subset;
a palette or interlaced PNG is refused with its literal, not approximated.
"""
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import struct
import tempfile
import zlib

from source import media as bounded
from source.proc import ChildError, ResourceLimitError
from source.records import canonical, digest
from video_rea.expose.wire import loads

#: One literal a parked live path is refused with [CITED: segment/fixture_scope.py:12].
LIVE_PARKED = "LIVE_EXECUTION_PARKED"
#: The only seat this unit answers: bytes already finalized on local disk.
OFFLINE_SEAT = "finalized_media_bytes"

#: ``NNNN.png`` is the only admitted picture-lane name; everything else is ignored.
FRAME_NAME = re.compile(r"^(?P<ordinal>[0-9]{4})\.png$")
#: Owned sidecar for the film extent and per-frame crops.
GATE_FILE = "gate.json"
GATE_SCHEMA = "rea.review.media.gate.v0"
MANIFEST_SCHEMA = "rea.review.media.frames.v0"
#: The container demuxers `source.media` admits, as a suffix allowlist.
CONTAINER_SUFFIXES = frozenset({".mp4", ".m4v", ".mov", ".mkv", ".webm"})
#: ``xxxx://`` is a remote read; no such read exists in this unit.
REMOTE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
#: Signature plus the IHDR length/type/data/CRC of a PNG, read in one pass.
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_HEADER_BYTES = len(PNG_SIGNATURE) + 8 + 13 + 4
#: Channels per PNG colour type, and the types this unit admits.
PNG_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}


class MediaRefused(ValueError):
    """The media, its ordinals or its gate record are not what they claim to be."""

    def __init__(self, code, reason):
        super().__init__(f"{code}: {reason}")
        self.code = code
        self.reason = reason


def _refuse(code, reason):
    raise MediaRefused(code, reason)


def refuse_live(seat, level="quick"):
    """Return the `refusals[]` record for a capture or model seat, or None.

    `sample` reads finalized local bytes.  No live capture, capsule session,
    network read or perception seat exists in this unit, so a request that needs
    one is refused by literal instead of answered with a fabricated verdict.
    """
    if type(seat) is not str or not seat:
        raise ValueError("seat must be a non-empty string")
    if seat == OFFLINE_SEAT and level == "quick":
        return None
    return {"seat": seat, "literal": LIVE_PARKED}


def _ordinals(numbers):
    """Return the requested ordinals as a strictly increasing one-based tuple."""
    if isinstance(numbers, (str, bytes, bytearray)):
        _refuse("ordinal_invalid", "numbers must be one-based integers, not text")
    try:
        values = list(numbers)
    except TypeError:
        _refuse("ordinal_invalid", f"{numbers!r} is not a sequence of ordinals")
    if not values:
        _refuse("ordinal_invalid", "no ordinals were requested")
    ordered = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int):
            _refuse("ordinal_invalid", f"ordinal {value!r} is not an integer")
        if value < 1:
            _refuse("ordinal_invalid", f"ordinal {value} is not one-based")
        if ordered and value <= ordered[-1]:
            _refuse("ordinal_order",
                    f"ordinals must be strictly increasing, got {value} after {ordered[-1]}")
        ordered.append(value)
    return tuple(ordered)


def _local(media):
    """Refuse anything that is not a local path, then return it expanded."""
    if isinstance(media, (bytes, bytearray)):
        _refuse("media_kind", "media must be a path, not bytes")
    try:
        text = os.fspath(media)
    except TypeError:
        _refuse("media_kind", f"{media!r} is not a path")
    if isinstance(text, bytes):
        text = text.decode("utf-8", "surrogateescape")
    if REMOTE.match(text):
        _refuse("media_not_local", f"{text} is a remote read, not finalized local bytes")
    path = Path(text).expanduser()
    if not path.exists():
        _refuse("media_missing", f"{path} does not exist")
    return path


def media_kind(media):
    """Return ``"container"`` or ``"frames_dir"`` for an admitted media path."""
    path = _local(media)
    if path.is_dir():
        return "frames_dir"
    if path.is_file():
        if path.suffix.lower() in CONTAINER_SUFFIXES:
            return "container"
        _refuse("media_kind",
                f"{path.name} is not an admitted container suffix; numbered PNGs live in a "
                f"directory, not in a file")
    _refuse("media_kind", f"{path} is neither a directory nor a regular media file")


@contextmanager
def _staged(path):
    """Snapshot once, then hand the same bytes to metadata and the decoder."""
    with tempfile.TemporaryDirectory(prefix="rea-review-media-") as name:
        staged = Path(name, "source.bin")
        media_sha256, size = bounded.snapshot(path, staged)
        try:
            track = bounded.probe(staged, media_sha256, size)
        except ResourceLimitError:
            raise
        except ChildError as exc:
            if "moov atom not found" in str(exc):
                _refuse("container_incomplete", f"{path} has no finalized MOV/MP4 metadata")
            raise
        except ValueError as exc:
            if str(exc).startswith("incomplete container"):
                _refuse("container_incomplete", f"{path}: {exc}")
            raise
        yield staged, media_sha256, track


def _container_frames(staged, track, numbers):
    """Decode the requested one-based ordinals through the bounded decoder."""
    count = len(track.pts)
    for ordinal in numbers:
        if ordinal > count:
            _refuse("ordinal_absent",
                    f"frame {ordinal} was requested but the container presents {count}")
    frames = []

    def accept(index, pixels):
        frames.append((numbers[index], pixels))

    bounded.decode(staged, track, accept, ordinals=[n - 1 for n in numbers],
                   selection_script=staged.parent / "select.txt")
    if len(frames) != len(numbers):
        _refuse("decode_incomplete",
                f"{len(frames)} of {len(numbers)} requested frames were decoded")
    expected = track.width * track.height * 3
    for ordinal, pixels in frames:
        if type(pixels) is not bytes or len(pixels) != expected:
            _refuse("decode_extent",
                    f"frame {ordinal} is not {track.height}x{track.width}x3 RGB bytes")
    return tuple(frames)


def sample(media, numbers):
    """Return ``((ordinal, HxWx3 uint8 RGB bytes), ...)`` for `numbers`, in order.

    Every requested ordinal appears exactly once, so an equal-pixel repeat in the
    media is two pairs with identical bytes.
    """
    ordered = _ordinals(numbers)
    path = _local(media)
    if media_kind(path) == "container":
        with _staged(path) as (staged, _media_sha256, track):
            return _container_frames(staged, track, ordered)
    return _lane_frames(path, ordered)


def media_info(media, numbers):
    """Return ``(media_sha256, {ordinal: (film_w, film_h, crop|None)})``."""
    ordered = _ordinals(numbers)
    path = _local(media)
    if media_kind(path) == "container":
        with _staged(path) as (_staged_path, media_sha256, track):
            count = len(track.pts)
            for ordinal in ordered:
                if ordinal > count:
                    _refuse("ordinal_absent",
                            f"frame {ordinal} was requested but the container presents {count}")
            raster = (track.width, track.height, None)
            return media_sha256, {ordinal: raster for ordinal in ordered}
    identity, entries, gate = _lane_manifest(path)
    present = _present(ordered, entries)
    return identity, {ordinal: _lane_raster(entries[ordinal], gate) for ordinal in present}


def rasters_from_json(rasters):
    """Restore the integer keys and tuple values of a serialized ``media_info`` raster map."""
    if not isinstance(rasters, dict) or not rasters:
        _refuse("raster_invalid", "serialized rasters must be a nonempty object")
    restored = {}
    for key, raster in rasters.items():
        if type(key) is not str or re.fullmatch(r"[1-9][0-9]*", key) is None:
            _refuse("raster_invalid", f"{key!r} is not a canonical one-based raster key")
        try:
            ordinal = int(key)
        except ValueError:
            _refuse("raster_invalid", f"{key!r} is outside the raster key range")
        if not isinstance(raster, list) or len(raster) != 3:
            _refuse("raster_invalid", f"serialized raster {key} must have width, height and crop")
        width, height, crop = raster
        if any(type(size) is not int or size <= 0 for size in (width, height)):
            _refuse("raster_invalid", f"serialized raster {key} has invalid film dimensions")
        restored[ordinal] = (width, height, _crop_box(crop, width, height, "raster_invalid", key))
    return restored


def _present(ordered, entries):
    """Return `ordered` once every requested ordinal exists in the lane."""
    for ordinal in ordered:
        if ordinal not in entries:
            _refuse("ordinal_absent",
                    f"frame {ordinal} was requested but the lane holds "
                    f"{len(entries)} numbered PNGs")
    return ordered


def _lane_frames(root, numbers):
    """Decode requested numbered PNGs, refusing bytes that moved under a name."""
    _identity, entries, gate = _lane_manifest(root)
    frames = []
    for ordinal in _present(numbers, entries):
        entry = entries[ordinal]
        if gate is not None:
            _lane_raster(entry, gate)
        width, height = entry.extent
        data = _read(entry.path)
        if sha256(data).hexdigest() != entry.sha256:
            _refuse("frames_changed", f"{entry.path} changed while it was being sampled")
        pixels = _decode_png(data, entry.path)
        if len(pixels) != width * height * 3:
            _refuse("raster_extent",
                    f"{entry.path} is not the declared {width}x{height} frame gate")
        frames.append((ordinal, pixels))
    if len(frames) != len(numbers):
        _refuse("decode_incomplete",
                f"{len(frames)} of {len(numbers)} requested frames were decoded")
    return tuple(frames)


class _Entry:
    """One numbered PNG: its path, byte digest and stored extent."""

    __slots__ = ("path", "name", "ordinal", "sha256", "extent")

    def __init__(self, path, ordinal, sha256_hex, extent):
        self.path = path
        self.name = path.name
        self.ordinal = ordinal
        self.sha256 = sha256_hex
        self.extent = extent


def _scan(root):
    """Return the one-based ordinals of a picture lane, refusing a zero-based one."""
    entries = {}
    for entry in sorted(root.iterdir(), key=lambda item: item.name):
        match = FRAME_NAME.fullmatch(entry.name)
        if match is None or not entry.is_file():
            continue
        entries[int(match["ordinal"])] = entry
    if not entries:
        _refuse("frames_empty", f"{root} holds no NNNN.png")
    if min(entries) == 0:
        _refuse("frames_zero_based",
                f"{root} starts at 0000.png; review media is one-based")
    if len(entries) > bounded.MAX_FRAMES:
        _refuse("frames_limit", f"{root} holds {len(entries)} frames, over {bounded.MAX_FRAMES}")
    return dict(sorted(entries.items()))


def _hash_file(path):
    """Return (hex digest, leading header bytes) for one file, read once."""
    handle = sha256()
    header = b""
    size = 0
    with path.open("rb") as source:
        while chunk := source.read(1 << 20):
            size += len(chunk)
            if size > bounded.MAX_INPUT:
                _refuse("media_too_large", f"{path} exceeds the {bounded.MAX_INPUT} byte input cap")
            if len(header) < PNG_HEADER_BYTES:
                header += chunk[:PNG_HEADER_BYTES - len(header)]
            handle.update(chunk)
    if size == 0:
        _refuse("png_invalid", f"{path} is empty")
    return handle.hexdigest(), header


def _read(path):
    """Read one admitted file, bounded by the component input cap."""
    try:
        size = path.stat().st_size
    except OSError as exc:
        _refuse("media_missing", f"{path}: {exc}")
    if size <= 0:
        _refuse("png_invalid", f"{path} is empty")
    if size > bounded.MAX_INPUT:
        _refuse("media_too_large", f"{path} exceeds the {bounded.MAX_INPUT} byte input cap")
    return path.read_bytes()


def _lane_manifest(root):
    """Hash the lane: ordered names, ordinals, byte digests and the gate record."""
    entries = {}
    rows = []
    for ordinal, path in _scan(root).items():
        digest_hex, header = _hash_file(path)
        extent = _header_extent(header, path)
        entries[ordinal] = _Entry(path, ordinal, digest_hex, extent)
        rows.append([ordinal, path.name, digest_hex])
    gate_record, gate = _gate(root)
    document = {"schema": MANIFEST_SCHEMA, "kind": "frames_dir",
                "frames": rows, "gate": gate_record}
    return digest(canonical(document)), entries, gate


def _gate(root):
    """Return the manifest record and (film_w, film_h, crops by ordinal)."""
    path = root / GATE_FILE
    if not path.is_file():
        if path.exists() or path.is_symlink():
            _refuse("gate_invalid", f"{path} must be a regular file")
        return None, None
    data = _read(path)
    try:
        document = loads(data)
    except ValueError as exc:
        _refuse("gate_invalid", f"{path} is not strict JSON: {exc}")
    if not isinstance(document, dict):
        _refuse("gate_invalid", f"{path} is not a JSON object")
    if set(document) != {"schema", "film", "frames"}:
        _refuse("gate_invalid",
                f"{path} must carry exactly schema, film and frames")
    if document["schema"] != GATE_SCHEMA:
        _refuse("gate_invalid", f"{path} declares {document['schema']!r}, not {GATE_SCHEMA!r}")
    film = document["film"]
    if (not isinstance(film, list) or len(film) != 2
            or any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in film)):
        _refuse("gate_invalid", f"{path} film is not two positive integers")
    width, height = film
    rows = document["frames"]
    if not isinstance(rows, list):
        _refuse("gate_invalid", f"{path} frames must be a list")
    crops = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != {"frame", "box"}:
            _refuse("gate_invalid", f"{path} frames[{index}] must carry exactly frame and box")
        ordinal = row["frame"]
        if isinstance(ordinal, bool) or not isinstance(ordinal, int) or ordinal < 1:
            _refuse("gate_invalid", f"{path} frames[{index}].frame must be a positive integer")
        if ordinal in crops:
            _refuse("crop_duplicate", f"{path} names frame {ordinal} twice")
        crops[ordinal] = _crop_box(row["box"], width, height, "gate_invalid", f"{path} frame {ordinal}")
    record = {"film": film, "frames": rows, "sha256": sha256(data).hexdigest()}
    return record, (width, height, crops)


def _crop_box(crop, width, height, code, where):
    if crop is None:
        return None
    if not isinstance(crop, list) or len(crop) != 4 or any(type(value) is not int for value in crop):
        _refuse(code, f"{where} box must be null or four integers")
    x0, y0, x1, y1 = crop
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        _refuse(code, f"{where} box {crop} leaves the {width}x{height} film gate")
    return (x0, y0, x1, y1)


def _lane_raster(entry, gate):
    """The frame gate for one numbered PNG, refusing a gate the pixels contradict."""
    if gate is None:
        _refuse("crop_unverified", f"{entry.path} has no verified fixture layout")
    width, height, crops = gate
    if entry.ordinal not in crops:
        _refuse("crop_absent", f"{entry.path} has no gate row for frame {entry.ordinal}")
    crop = crops[entry.ordinal]
    expected = (crop[2] - crop[0], crop[3] - crop[1]) if crop else (width, height)
    if entry.extent != expected:
        _refuse("gate_mismatch",
                f"frame {entry.ordinal} ({entry.path}) is {entry.extent[0]}x{entry.extent[1]} "
                f"but the recorded gate expects {expected[0]}x{expected[1]}")
    return (width, height, crop)


def _header_extent(header, where):
    """Return (width, height) from a PNG header, admitting only the owned subset."""
    return _ihdr(header, where)[:2]


def _ihdr(data, where):
    """Return (width, height, depth, colour) from a PNG header region."""
    if not data.startswith(PNG_SIGNATURE):
        _refuse("png_invalid", f"{where} is not a PNG")
    if len(data) < PNG_HEADER_BYTES:
        _refuse("png_invalid", f"{where} ends inside its IHDR")
    length, kind = struct.unpack(">I4s", data[len(PNG_SIGNATURE):len(PNG_SIGNATURE) + 8])
    if kind != b"IHDR" or length != 13:
        _refuse("png_invalid", f"{where} does not start with an IHDR")
    width, height, depth, colour, compression, filtering, interlace = struct.unpack(
        ">IIBBBBB", data[len(PNG_SIGNATURE) + 8:len(PNG_SIGNATURE) + 21])
    if width <= 0 or height <= 0:
        _refuse("png_invalid", f"{where} has no positive extent")
    if colour not in PNG_CHANNELS:
        _refuse("png_unsupported",
                f"{where} uses colour type {colour}; palette PNGs are not admitted")
    if depth not in (8, 16) or compression != 0 or filtering != 0 or interlace != 0:
        _refuse("png_unsupported",
                f"{where} is not a non-interlaced 8/16-bit PNG")
    bounded.check_extent(width, height, 1)
    return width, height, depth, colour


def _decode_png(data, where):
    """Decode an admitted PNG to packed HxWx3 RGB bytes, top-down, no padding."""
    width, height, depth, colour = _ihdr(data, where)
    body = _chunks(data, where)
    sample_bytes = depth // 8
    channels = PNG_CHANNELS[colour]
    stride = width * channels * sample_bytes
    try:
        raw = zlib.decompress(b"".join(body))
    except zlib.error as exc:
        _refuse("png_invalid", f"{where} does not inflate: {exc}")
    expected = height * (stride + 1)
    if len(raw) != expected:
        _refuse("png_invalid", f"{where} inflates to {len(raw)} bytes, not {expected}")
    rows = _unfilter(raw, height, stride, channels * sample_bytes, where)
    return _pack_rgb(rows, width, height, colour, sample_bytes)


def _chunks(data, where):
    """Return the IDAT payloads after checking the chunk walk reaches IEND."""
    position = len(PNG_SIGNATURE)
    body = []
    header = ended = False
    while position + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        position += 8
        payload = data[position:position + length]
        position += length + 4
        if len(payload) != length:
            name = kind.decode("ascii", "replace")
            _refuse("png_invalid", f"{where} ends inside a {name} chunk")
        if kind == b"IHDR":
            header = True
        elif kind == b"IDAT":
            body.append(payload)
        elif kind == b"IEND":
            ended = True
            break
    if not header or not body:
        _refuse("png_invalid", f"{where} has no IHDR/IDAT pair")
    if not ended:
        _refuse("png_invalid", f"{where} has no IEND")
    return body


def _unfilter(raw, height, stride, bpp, where):
    """Undo the per-row PNG filter, returning one bytearray per row."""
    rows = []
    previous = bytearray(stride)
    position = 0
    for _ in range(height):
        kind = raw[position]
        start = position + 1
        line = raw[start:start + stride]
        position = start + stride
        current = bytearray(line)
        if kind == 0:
            pass
        elif kind == 1:
            for index in range(bpp, stride):
                current[index] = (current[index] + current[index - bpp]) & 0xFF
        elif kind == 2:
            for index in range(stride):
                current[index] = (current[index] + previous[index]) & 0xFF
        elif kind == 3:
            for index in range(stride):
                left = current[index - bpp] if index >= bpp else 0
                current[index] = (current[index] + ((left + previous[index]) >> 1)) & 0xFF
        elif kind == 4:
            for index in range(stride):
                left = current[index - bpp] if index >= bpp else 0
                above = previous[index]
                corner = previous[index - bpp] if index >= bpp else 0
                estimate = left + above - corner
                pa, pb, pc = (abs(estimate - left), abs(estimate - above),
                              abs(estimate - corner))
                predictor = left if (pa <= pb and pa <= pc) else (above if pb <= pc else corner)
                current[index] = (current[index] + predictor) & 0xFF
        else:
            _refuse("png_unsupported", f"{where} uses PNG filter {kind}")
        rows.append(current)
        previous = current
    return rows


def _pack_rgb(rows, width, height, colour, sample_bytes):
    """Pack grey/RGB/RGBA rows to three bytes per pixel, taking 16-bit high bytes."""
    channels = PNG_CHANNELS[colour]
    if colour == 2 and sample_bytes == 1:
        return b"".join(bytes(row) for row in rows)
    packed = bytearray(width * height * 3)
    written = 0
    for row in rows:
        for pixel in range(width):
            base = pixel * channels * sample_bytes
            if channels in (1, 2):
                grey = row[base]
                packed[written] = grey
                packed[written + 1] = grey
                packed[written + 2] = grey
            else:
                packed[written] = row[base]
                packed[written + 1] = row[base + sample_bytes]
                packed[written + 2] = row[base + 2 * sample_bytes]
            written += 3
    return bytes(packed)
