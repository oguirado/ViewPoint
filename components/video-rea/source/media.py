# SPDX-License-Identifier: AGPL-3.0-only
"""Presentation-order container evidence from two independent FFmpeg outputs."""
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
import os
import re
import stat
import zlib

from .proc import ResourceLimitError, run_child

MAX_INPUT = 1 << 30
MAX_FRAMES = 20000
MAX_FRAME = 8 << 20
MAX_DECODED = 4 << 30
# These cap the complete metadata witnesses, including discarded packets.
MAX_PROBE_ROWS = 250_000
MAX_PROBE_ROW_BYTES = 256
INPUT_OPTIONS = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm",
                 "-threads", "1", "-max_pixels", str(MAX_FRAME // 3)]


@dataclass(frozen=True)
class Track:
    kind: str
    media_type: str
    index: int
    base: Fraction
    width: int
    height: int
    pts: list
    codec: str
    container: str
    clock: str
    duration_ms: float | None
    decoder: str
    source_sha: str
    byte_size: int
    packet_clock: str


def _frame_size(w, h):
    if w <= 0 or h <= 0:
        raise ValueError("missing frame geometry or presentation frames")
    frame_bytes = w * h * 3
    if max(w, h) > 8192 or frame_bytes > MAX_FRAME:
        raise ResourceLimitError("FRAME_BYTES_LIMIT: RGB frame extent exceeds admission limit")
    return frame_bytes


def check_extent(w, h, count, limits=None):
    if count <= 0:
        raise ValueError("missing frame geometry or presentation frames")
    max_frames, max_decoded = limits if limits is not None else (MAX_FRAMES, MAX_DECODED)
    if count > max_frames:
        raise ResourceLimitError("FRAME_COUNT_LIMIT: frame count exceeds admission limit")
    if _frame_size(w, h) * count > max_decoded:
        raise ResourceLimitError("DECODED_BYTES_LIMIT: cumulative RGB extent exceeds admission limit")


def periodic_ordinals(pts, base, period_ms):
    """Yield periodic presentation positions using integer cross multiplication."""
    anchor = None
    ticks_to_ms = base.numerator * 1000
    period = period_ms * base.denominator
    for i, tick in enumerate(pts):
        if anchor is None or (tick - anchor) * ticks_to_ms >= period:
            yield i
            anchor = tick


def snapshot(path, target):
    """Copy once so metadata, decoder and identity refer to identical source bytes."""
    h = sha256()
    size = 0
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
            raise ValueError("source must be a nonempty regular file")
        if info.st_size > MAX_INPUT:
            raise ResourceLimitError("INPUT_BYTES_LIMIT: source file exceeds admission limit")
        with target.open("xb") as out:
            while chunk := source.read(1 << 20):
                size += len(chunk)
                if size > info.st_size:
                    raise ValueError("source changed during admission")
                h.update(chunk)
                out.write(chunk)
        if size != info.st_size or info.st_mtime_ns != os.fstat(source.fileno()).st_mtime_ns:
            raise ValueError("source changed during admission")
    return h.hexdigest(), size


def _probe(path, options, *, output="json", on_stdout=None):
    errors = bytearray()
    output_limit = {} if on_stdout is None else {
        "max_stdout": MAX_PROBE_ROWS * (MAX_PROBE_ROW_BYTES + 1)}
    raw = run_child(["/usr/bin/ffprobe", "-v", "error", *INPUT_OPTIONS, *options,
                     "-of", output, str(path)], on_stdout=on_stdout, on_stderr=errors.extend,
                    **output_limit)
    if errors:
        raise ValueError("decode probe reported damaged or unsupported media")
    if on_stdout is None:
        return json.loads(raw)


def _discarded(packet):
    return "D" in packet.get("flags", "")


def _probe_rows(path, index, extent, entries, *, packets=False, limits=None):
    """Bound every row, charging dense presentation budgets during demux."""
    rows, count, pending = [], 0, b""
    selected = ["-select_streams", str(index), "-show_entries", entries]
    numeric_fields = {"stream_index", "pts"} | ({"dts"} if packets else {"width", "height"})
    if packets:
        selected = ["-fflags", "+nofillin", *selected]

    def consume(chunk):
        nonlocal pending, count
        *lines, pending = (pending + chunk).split(b"\n")
        for line in lines:
            if len(rows) >= MAX_PROBE_ROWS:
                raise ResourceLimitError("PROBE_ROW_LIMIT: too many metadata rows")
            if not line or len(line) > MAX_PROBE_ROW_BYTES:
                raise ValueError("invalid metadata row extent")
            row = {}
            # The compact writer can leave a separator for hidden side data.
            for field in line.removesuffix(b"|").decode("ascii").split("|"):
                name, separator, value = field.partition("=")
                if not separator or name in row:
                    raise ValueError("malformed decoder metadata row")
                if packets and name == "flags":
                    if not re.fullmatch(r"[A-Z_]{1,16}", value) or "C" in value:
                        raise ValueError("invalid or corrupt packet flags")
                    row[name] = value
                elif name in numeric_fields:
                    row[name] = None if value == "N/A" else int(value)
                else:
                    raise ValueError("unexpected decoder metadata field")
            if row.get("stream_index") != index or (packets and "flags" not in row):
                raise ValueError("missing decoder metadata stream identity or packet flags")
            if extent is not None and (not packets or not _discarded(row)):
                count += 1
                check_extent(*extent, count, limits)
            rows.append(row)
        if len(pending) > MAX_PROBE_ROW_BYTES:
            raise ValueError("invalid metadata row extent")

    _probe(path, selected, output="compact=p=0:nk=0", on_stdout=consume)
    if pending:
        raise ValueError("truncated metadata row from decoder probe")
    return rows


def check_packet_pts(packets, index, frame_pts, *, ffv1_block_time=False):
    """Require a complete multiset join with unsynthesized demuxer packet PTS."""
    packet_pts = []
    basis = "packet_pts"
    for packet in packets:
        if packet.get("stream_index") != index:
            raise ValueError("missing container packet stream identity")
        discarded = _discarded(packet)
        tick = packet.get("pts")
        # Matroska's VFW FFV1 demuxer exposes the block timestamp as DTS
        # with nofillin. FFV1 has no frame reordering. Require the complete
        # block sequence itself to equal the decoded presentation sequence.
        if tick is None and ffv1_block_time:
            tick = packet.get("dts")
            if not discarded:
                basis = "matroska_ffv1_block_timestamp_as_dts"
        if type(tick) is not int:
            if discarded:
                raise ValueError("missing discarded packet PTS")
            raise ValueError("missing container packet PTS or stream identity")
        if not discarded:  # Decoder preroll is outside the presentation join.
            packet_pts.append(tick)
    joined = packet_pts if basis != "packet_pts" else sorted(packet_pts)
    if joined != frame_pts:
        raise ValueError("incomplete container packet/frame PTS join")
    return basis


def probe(path, source_sha, byte_size, *, dense=True, limits=None):
    info = _probe(path, ["-select_streams", "v", "-show_entries",
                         "stream=index,width,height,time_base,codec_name,codec_tag_string,nb_frames:"
                         "stream_disposition=attached_pic:format=format_name,duration:format_tags=major_brand"])
    streams = info["streams"]
    if len(streams) != 1 or streams[0]["disposition"]["attached_pic"]:
        raise ValueError("ambiguous or absent video stream")
    stream = streams[0]
    w, h, index = stream["width"], stream["height"], stream["index"]
    _frame_size(w, h)
    base = Fraction(stream["time_base"])
    if base <= 0:
        raise ValueError("missing positive stream time base")
    container = info["format"]["format_name"]
    mov = "mov" in container.split(",")
    declared = stream.get("nb_frames")
    declared = None if declared in (None, "N/A") else int(declared)
    extent = (w, h) if dense else None
    if dense and declared is not None and not mov:
        check_extent(w, h, declared, limits)

    # Demux before requesting frame metadata, which requires a decoder.
    # An edit list may retain discarded samples in the MOV sample-table count.
    packets = _probe_rows(path, index, extent, "packet=stream_index,pts,dts,flags",
                          packets=True, limits=limits)
    presented = sum(not _discarded(packet) for packet in packets)
    if not presented:
        raise ValueError("missing presentation packets")
    if declared is not None and declared != (len(packets) if mov else presented):
        raise ValueError("incomplete container frame count")
    frames = _probe_rows(path, index, extent, "frame=pts,width,height,stream_index", limits=limits)
    pts = []
    for f in frames:
        if (f.get("stream_index"), f.get("width"), f.get("height")) != (index, w, h):
            raise ValueError("stream or geometry epoch changed")
        tick = f.get("pts")
        if type(tick) is not int or (pts and tick < pts[-1]):
            raise ValueError("missing or decreasing presentation timestamp")
        pts.append(tick)
    ffv1 = ("matroska" in container.split(",") and stream["codec_name"] == "ffv1"
            and stream.get("codec_tag_string") == "FFV1")
    packet_clock = check_packet_pts(packets, index, pts, ffv1_block_time=ffv1)
    if mov:
        brand = info["format"].get("tags", {}).get("major_brand", "").strip()
        mime = "video/quicktime" if brand == "qt" else "video/mp4"
    else:
        # Both document types use the same FFmpeg demuxer. Read the EBML
        # DocType element from the bounded header before choosing a subtype.
        with path.open("rb") as handle:
            header = handle.read(4096)
        mime = "video/webm" if b"\x42\x82\x84webm" in header else "video/x-matroska"
    duration = info["format"].get("duration")
    duration_ms = None if duration in (None, "N/A") else float(Fraction(duration) * 1000)
    version = run_child(["/usr/bin/ffmpeg", "-version"], max_stdout=65536)
    return Track("file", mime, index, base, w, h, pts, stream["codec_name"], container,
                 "pts", duration_ms, version.splitlines()[0].decode(), source_sha, byte_size, packet_clock)


_CLOCK = re.compile(rb"config in time_base:\s*(\d+/\d+)")
_FRAME = re.compile(rb"\bn:\s*(\d+)\s+pts:\s*(-?\d+)\s+.*?fmt:rgb24\s+.*?\bs:(\d+)x(\d+)\s+.*?\bchecksum:([0-9A-Fa-f]{8})\b")


def _select_filter(ordinals):
    """Join contiguous selections, then split the ordinal tests into a balanced tree."""
    runs = []
    for i in ordinals:
        if runs and i == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], i)
        else:
            runs.append((i, i))

    def expression(lo, hi):
        if hi - lo == 1:
            first, last = runs[lo]
            return f"eq(n,{first})" if first == last else f"between(n,{first},{last})"
        mid = (lo + hi) // 2
        return f"if(lt(n,{runs[mid][0]}),{expression(lo, mid)},{expression(mid, hi)})"

    return f"select='{expression(0, len(runs))}'"


def decode(path, track, accept, *, ordinals=None, selection_script=None):
    """Pair showinfo after RGB conversion with byte-exact rawvideo on stdout.

    Verify both pipes before the private staging directory can be published.
    No labels, source-adjacent sidecars or inferred timestamps participate.
    """
    filters = "sws_flags=bicubic;format=rgb24,showinfo"
    filter_args = ["-vf", filters]
    if ordinals is None:
        pts = track.pts
    else:
        pts = [track.pts[i] for i in ordinals]
        if len(pts) != len(track.pts):
            selection_script.write_text(
                f"sws_flags=bicubic;{_select_filter(ordinals)},format=rgb24,showinfo", encoding="ascii")
            filter_args = ["-filter_script:v", str(selection_script)]
    size = track.width * track.height * 3
    stdout_limit = size * len(pts)
    if ordinals is None:
        stdout_limit += size  # Report an unexpected dense frame in the join.
    pixels, checks = bytearray(), []
    log = bytearray()

    def consume(data):
        pixels.extend(data)
        while len(pixels) >= size:
            i = len(checks)
            if i >= len(pts):
                raise ValueError("extra decoded pixels")
            frame = bytes(memoryview(pixels)[:size])
            del pixels[:size]
            checks.append(zlib.adler32(frame, 0))
            accept(i, frame)

    run_child(["/usr/bin/ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-v", "info",
               "-xerror", "-err_detect", "explode", "-copyts", "-noautorotate", *INPUT_OPTIONS,
               "-i", str(path), "-map", f"0:{track.index}", "-filter_threads", "1",
               *filter_args, "-threads", "1", "-fps_mode", "passthrough",
               "-c:v", "rawvideo", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
              max_stdout=stdout_limit, max_stderr=16 << 20, timeout=180,
              on_stdout=consume, on_stderr=log.extend)
    if pixels or len(checks) != len(pts):
        raise ValueError("incomplete decoded RGB frame join")
    seen, clock_seen = 0, False
    for line in log.splitlines():
        if b"File ended prematurely" in line:
            raise ValueError("incomplete container")
        if not line.startswith(b"[Parsed_showinfo_"):
            continue
        if match := _CLOCK.search(line):
            if Fraction(match[1].decode()) != track.base:
                raise ValueError("decoder time base differs from stream")
            clock_seen = True
        elif match := _FRAME.search(line):
            n, tick, w, h = map(int, match.groups()[:4])
            if (seen >= len(checks) or (n, tick, w, h, int(match[5], 16)) !=
                    (seen, pts[seen], track.width, track.height, checks[seen])):
                raise ValueError("decoder pixel/PTS witness mismatch")
            seen += 1
    if not clock_seen or seen != len(checks):
        raise ValueError("incomplete decoder timestamp witnesses")
