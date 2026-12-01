# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen the frozen timeline annotation against the committed Phase 0 bank.

``fixtures/lointake/timeline.json`` is the independent expected timeline of
the retained ``lointake-synthetic`` bank. It was authored from the committed
sources alone: the three ``vp.live_observe.segment/v1`` manifests, their sealed
``gui/segmentation.json`` reports, the W1 PNG artifacts and the shared
``parent.tsv``, ``kept.tsv`` and ``pixels.framehash`` clock files. It is input
for the later readback, so nothing here loads ``workflow_graph.json`` or
imports ``workflow_graph``: the graph producer is never an oracle for its own
annotation.

Positional rows in the annotation:

- ``occurrences``: ``[id, segment ordinal, frame in segment, parent ordinal,
  integer pts, index into ``pixels``, screen id]`` in retained clock order.
- ``transitions``: ``[before occurrence, after occurrence, JSON pointer into
  the after occurrence's sealed report, or null]``.
- ``pixels``: one record per distinct frame: PNG digest, FFmpeg BGRA framehash
  digest, visual state digest and the visible ``[kind, bbox]`` elements in
  report order.

``reopen`` checks every ``sources`` digest against the bank bytes and every
annotated coordinate against the value found there. A bank that moves an
occurrence while leaving its pixels identical is refused by coordinate name,
even when every carrier was re-pinned consistently. A sealed frame's
``pts_ticks`` and rational ``pts`` are read against the cut-local timestamp
derived from the annotation: the occurrence PTS less the first PTS of its
segment, in the rational time base.

Each native boundary record is bound to its two annotated occurrences: an
endpoint must be the complete source record of the occurrence it names, so
a boundary that names an equal-pixel neighbour is refused by occurrence,
``frame_index``, ``pts_ms``, provenance or PNG. Every provenance of a frame
(its source, screen and elements) names the annotated cut-local frame, the
clock-derived ``pts_ms`` and the PNG. Every integer coordinate (ordinal,
epoch, occurrence, ``frame_index``, ``pts_ms``, ``duplicate_of`` and
``changed_pixels``) must be a JSON integer before it is compared, because
Python equality lets ``true`` stand for ``1``; the nulls the sources permit
stay null.
"""

from collections import Counter
from copy import deepcopy
from fractions import Fraction
import hashlib
import importlib.abc
import json
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zlib


SURFACE = Path(__file__).resolve().parents[1]
BANK = SURFACE / "tests/fixtures/lointake"
ANNOTATION = BANK / "timeline.json"
BUDGET_BYTES = 4096
MANIFEST = "segment.json"
REPORT = "gui/segmentation.json"
ARTIFACTS = "w1/artifacts"
CLOCK = ("parent.tsv", "kept.tsv", "pixels.framehash")
CUTS = ("cut-0", "cut-1", "cut-2")
FRAMES_PER_CUT = 4
FIRST, REPEAT = 0, 1  # cut-local frames of each equal-pixel repeat
BOUNDARY = (5, 6, "/boundaries/0")  # the annotated visible transition
GRAPH = "workflow_graph.json"
PRODUCER = "workflow_graph"
PARKED = "LIVE_EXECUTION_PARKED"
PRIVATE_FIXTURE = ("fixture", "private", False)
SEGMENT_SCHEMA = "vp.live_observe.segment/v1"
REPORT_SCHEMA = "rea.segmentation/v1"
ANNOTATION_SCHEMA = "rea.timeline_annotation/v1"
ANNOTATION_FIELDS = [
    "action", "epoch", "gap", "mask", "occurrence_columns", "occurrences", "ocr", "origin", "pixels",
    "promotion", "repeat", "schema", "session", "size", "sources", "starts", "time_base",
    "transition_columns", "transitions", "visibility",
]
UNKNOWN = "unknown"
TESSDATA_ABSENT = "tessdata_absent"
MASK_REASON = "privacy_mask"
HEX64 = re.compile(r"[0-9a-f]{64}")
DECODED = {}  # verified PNG digest -> decoded raster, shared by every reopen of the same frame


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    """The W1 canonical JSON encoding, repeated so the annotation has no producer dependency."""
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n").encode()


def read_json(path):
    return json.loads(path.read_bytes())


class Refused(Exception):
    """The bank disagrees with the frozen annotation at a named coordinate."""


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def require_member(record, member, coordinate):
    require(isinstance(record, dict) and member in record, f"{coordinate}: required member absent")


def expect(condition, coordinate, annotated, found):
    """Refuse unless the source value at ``coordinate`` equals the annotated one."""
    require(condition, f"{coordinate}: annotation {annotated!r}, source {found!r}")


def matches(found, annotated):
    """The same type and value: a JSON ``true`` or ``false`` never stands for ``1`` or ``0``; only null is null."""
    return type(found) is type(annotated) and found == annotated


def rational(value):
    require(isinstance(value, dict) and set(value) == {"numerator", "denominator"}
            and all(type(number) is int for number in value.values()) and min(value.values()) > 0,
            f"time base: {value!r} is not a positive rational")
    return Fraction(value["numerator"], value["denominator"])


def spelled(base):
    return f"{base.numerator}/{base.denominator}"


def stamped(value):
    """A rational timestamp ``{numerator, denominator}`` with a positive denominator."""
    require(isinstance(value, dict) and set(value) == {"numerator", "denominator"}
            and all(type(number) is int for number in value.values()) and value["denominator"] > 0,
            f"pts: {value!r} is not a rational timestamp")
    return Fraction(value["numerator"], value["denominator"])


def at(document, pointer, coordinate):
    """Resolve a JSON pointer inside a sealed report; a missing coordinate refuses."""
    for token in pointer.split("/")[1:]:
        token = token.replace("~1", "/").replace("~0", "~")
        try:
            document = document[int(token)] if isinstance(document, list) else document[token]
        except (KeyError, IndexError, ValueError) as error:
            raise Refused(f"{coordinate}: missing coordinate ({error})") from None
    return document


def provenance(record, coordinate, expected):
    """A frame provenance names the annotated ``frame_index``, ``pts_ms`` and ``frame_sha256``, each of its own type."""
    for field, annotated in expected.items():
        found = record.get(field) if isinstance(record, dict) else None
        expect(matches(found, annotated), f"{coordinate}/{field}", annotated, found)


def same(found, annotated, coordinate):
    """Refuse at the first member where ``found`` departs from ``annotated`` in JSON type or value.

    A missing member never stands for null and an integer never for a boolean or a float, so no
    equal aggregate carries one past its field; a rational ``pts`` counts by value.
    """
    expect(type(found) is type(annotated), coordinate, annotated, found)
    if coordinate.endswith("/pts") and isinstance(annotated, dict):
        require(isinstance(found, dict) and set(found) == {"numerator", "denominator"}
                and all(type(number) is int for number in found.values()) and found["denominator"] > 0,
                f"{coordinate}: {found!r} is not a rational timestamp")
        expect(stamped(found) == stamped(annotated), coordinate, annotated, found)
    elif isinstance(annotated, dict):
        for member in sorted(annotated.keys() | found.keys()):
            expect(member in annotated and member in found, f"{coordinate}/{member}",
                   annotated.get(member, "absent member"), found.get(member, "absent member"))
            same(found[member], annotated[member], f"{coordinate}/{member}")
    elif isinstance(annotated, list):
        expect(len(found) == len(annotated), coordinate, len(annotated), len(found))
        for position, (member, model) in enumerate(zip(found, annotated)):
            same(member, model, f"{coordinate}/{position}")
    else:
        expect(found == annotated, coordinate, annotated, found)


def private(record, coordinate):
    """A carrier declares all three private fixture facts; ``promotion`` is the boolean ``False``.

    JSON ``0`` equals ``False`` in Python, so the declaration is checked by identity.
    """
    require((record.get("origin"), record.get("visibility")) == PRIVATE_FIXTURE[:2]
            and record.get("promotion") is False,
            f"{coordinate}: {PARKED}")


def png_rgb(data, coordinate):
    """Decode a non-interlaced 8-bit RGB PNG into ``(width, height, RGB raster)``."""
    require(data[:8] == b"\x89PNG\r\n\x1a\n", f"{coordinate}: not a PNG")
    chunks, position = [], 8
    while position < len(data):
        require(len(data) - position >= 12, f"{coordinate}: truncated chunk header")
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        require(position + length + 12 <= len(data), f"{coordinate}: truncated {kind!r} chunk")
        chunks.append((kind, data[position + 8:position + 8 + length]))
        position += length + 12
    require(chunks[0][0] == b"IHDR" and len(chunks[0][1]) == 13
            and sum(kind == b"IHDR" for kind, _ in chunks) == 1,
            f"{coordinate}: malformed PNG chunks")
    width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", chunks[0][1])
    expect((depth, color, interlace) == (8, 2, 0), f"{coordinate}#IHDR", "8-bit RGB, not interlaced",
           (depth, color, interlace))
    try:
        raw = zlib.decompress(b"".join(body for kind, body in chunks if kind == b"IDAT"))
    except zlib.error:
        raise Refused(f"{coordinate}#IDAT: not a zlib stream") from None
    stride = width * 3
    require(len(raw) == height * (stride + 1), f"{coordinate}#IDAT: raster disagrees with IHDR")
    rows, previous, position = [], bytes(stride), 0
    for _ in range(height):
        filter_type = raw[position]
        line, position = bytearray(raw[position + 1:position + 1 + stride]), position + 1 + stride
        require(filter_type <= 4, f"{coordinate}#IDAT: unknown scanline filter {filter_type}")
        for x in range(stride):
            left = line[x - 3] if x >= 3 else 0
            above, corner = previous[x], previous[x - 3] if x >= 3 else 0
            if filter_type == 1:
                predictor = left
            elif filter_type == 2:
                predictor = above
            elif filter_type == 3:
                predictor = (left + above) >> 1
            elif filter_type == 4:
                p, q, r = abs(above - corner), abs(left - corner), abs(left + above - 2 * corner)
                predictor = left if p <= q and p <= r else above if q <= r else corner
            else:
                predictor = 0
            line[x] = (line[x] + predictor) & 255
        rows.append(bytes(line))
        previous = rows[-1]
    return width, height, b"".join(rows)


def bgra_digest(width, height, rgb, masks=()):
    """FFmpeg rawvideo BGRA digest of an RGB raster whose privacy boxes read as black."""
    bgra = bytearray(b"\xff" * (width * height * 4))
    bgra[0::4], bgra[1::4], bgra[2::4] = rgb[2::3], rgb[1::3], rgb[0::3]
    for x, y, box_width, box_height in masks:
        for row in range(y, y + box_height):
            offset = row * width * 4
            for column in range(x, x + box_width):
                bgra[offset + column * 4:offset + column * 4 + 3] = b"\0\0\0"
    return digest(bytes(bgra))


def clock_rows(data, name):
    """``{n} {ni} {ptsi} {tbi}`` rows as ``(ordinal, parent ordinal, pts, time base)``."""
    rows = []
    for ordinal, line in enumerate(data.decode("ascii").splitlines()):
        try:
            number, parent, pts, base = line.split()
            numerator, denominator = (int(part) for part in base.split("/"))
            row = (int(number), int(parent), int(pts), Fraction(numerator, denominator))
            require(number == str(ordinal) and min(numerator, denominator) > 0,
                    f"{name} line {ordinal + 1}: invalid clock row")
        except ValueError:
            raise Refused(f"{name} line {ordinal + 1}: malformed clock row") from None
        rows.append(row)
    return rows


def framehash(data):
    """Time base, geometry and ``(pts, byte size, digest)`` rows of a rawvideo framehash."""
    lines = data.decode("ascii").splitlines()

    def header(prefix):
        values = [line[len(prefix):] for line in lines if line.startswith(prefix)]
        require(len(values) == 1, f"pixels.framehash: expected one {prefix.strip()} header")
        return values[0]

    require(header("#hash: ") == "SHA256" and header("#codec_id 0: ") == "rawvideo",
            "pixels.framehash: not a rawvideo SHA-256 framehash")
    width, height = map(int, header("#dimensions 0: ").split("x"))
    rows = []
    for line in lines:
        if line and not line.startswith("#"):
            stream, dts, pts, _, size, sha256 = (field.strip() for field in line.split(","))
            require(stream == "0" and dts == pts,
                    f"pixels.framehash row {len(rows)}: expected one presentation-timestamped stream")
            rows.append((int(pts), int(size), sha256))
    return Fraction(header("#tb 0: ")), (width, height), rows


def reopen(bank, annotation, vouched=None):
    """Verify every annotated coordinate against ``bank``; return the resolved timeline.

    ``vouched`` maps bank paths to digests that stand in for the annotation's own
    ``sources`` pins. It is a test seam: it shows that a forgery whose carriers
    were all re-pinned consistently is still refused by the annotated
    coordinates. A reader verifies the annotation's pins and nothing else.

    A transition that cites a native boundary also returns the ``endpoints``
    it bound: per side the occurrence, its cut-local ``frame_index``, the
    clock-derived ``pts_ms`` and the PNG.
    """
    pins = {**annotation["sources"], **(vouched or {})}
    files = {}

    def read(relative, pin):
        if relative not in files:
            try:
                files[relative] = (bank / relative).read_bytes()
            except OSError as error:
                raise Refused(f"{relative}: cannot read ({error.strerror})") from None
            expect(digest(files[relative]) == pin, relative, pin, digest(files[relative]))
        return files[relative]

    def load(relative):
        try:
            return json.loads(read(relative, pins[relative]))
        except ValueError:
            raise Refused(f"{relative}: not JSON") from None

    private(annotation, "annotation")
    require(annotation.get("schema") == ANNOTATION_SCHEMA, "annotation: unexpected schema")
    expect(annotation.get("action") == UNKNOWN, "action", annotation.get("action"), UNKNOWN)
    tick = rational(annotation["time_base"])
    rows, starts = annotation["occurrences"], set(annotation["starts"])
    require(all(isinstance(row, list) and len(row) == 7 for row in rows),
            "occurrences: each row needs the seven annotated columns")
    require(all(type(row[1]) is int and type(row[2]) is int for row in rows),
            "occurrences: segment ordinals and frames must be integers")
    require(all(type(row[3]) is int and type(row[4]) is int for row in rows),
            "occurrences: parent ordinals and pts must be integers")
    require(all(type(row[5]) is int and 0 <= row[5] < len(annotation["pixels"]) for row in rows),
            "occurrences: each row must name an annotated frame")
    require(type(annotation["epoch"]) is int, "epoch: must be an integer")
    cuts = sorted({row[1] for row in rows})
    require(set(annotation["sources"]) == set(CLOCK) | {f"cut-{cut}/{name}" for cut in cuts
                                                        for name in (MANIFEST, REPORT)},
            "sources: pinned sources disagree with the annotated segments")

    manifests, reports = {}, {}
    for cut in cuts:
        relative, report_relative = f"cut-{cut}/{MANIFEST}", f"cut-{cut}/{REPORT}"
        manifest, report = load(relative), load(report_relative)
        private(manifest, relative)
        private(report, report_relative)
        # An ordinal or an epoch is a JSON integer: ``true`` and ``false`` never stand for ``1`` and ``0``.
        for field, annotated in (("ordinal", cut), ("epoch", annotation["epoch"])):
            expect(type(manifest.get(field)) is int, f"{relative}#/{field}", annotated, manifest.get(field))
        identity = (SEGMENT_SCHEMA, f"cut-{cut}", cut, annotation["session"], annotation["epoch"])
        found = (manifest.get("schema"), manifest.get("id"), manifest.get("ordinal"),
                 manifest.get("session"), manifest.get("epoch"))
        expect(found == identity, f"{relative}#identity", identity, found)
        for name in CLOCK:
            expect(manifest.get("clock", {}).get(name) == digest(read(name, pins[name])),
                   f"{relative}#/clock/{name}", digest(files[name]), manifest.get("clock", {}).get(name))
        report_sha = digest(files[report_relative])
        expect(manifest.get("inventory") == f"af://sha256/{report_sha}", f"{relative}#/inventory",
               f"af://sha256/{report_sha}", manifest.get("inventory"))
        expect(report.get("schema") == REPORT_SCHEMA, f"{report_relative}#/schema", REPORT_SCHEMA,
               report.get("schema"))
        expect(rational(report.get("time_base")) == tick, f"{report_relative}#/time_base", spelled(tick),
               report.get("time_base"))
        expect(report.get("reference_size") == annotation["size"], f"{report_relative}#/reference_size",
               annotation["size"], report.get("reference_size"))
        regions = [{"bbox": box, "reason": MASK_REASON} for box in annotation["mask"]]
        expect(report.get("unavailable_regions") == regions, f"{report_relative}#/unavailable_regions",
               regions, report.get("unavailable_regions"))
        ocr, expected_ocr = report.get("ocr", {}), (annotation["ocr"]["engine"], annotation["ocr"]["reason"])
        expect((ocr.get("engine"), ocr.get("reason")) == expected_ocr, f"{report_relative}#/ocr",
               expected_ocr, (ocr.get("engine"), ocr.get("reason")))
        for position, item in enumerate(ocr["observations"]):
            expect((item.get("text"), item.get("reason")) == (None, expected_ocr[1]),
                   f"{report_relative}#/ocr/observations/{position}", (None, expected_ocr[1]),
                   (item.get("text"), item.get("reason")))
            expect(type(item.get("occurrence")) is int, f"{report_relative}#/ocr/observations/{position}/occurrence",
                   "an integer", item.get("occurrence"))
        annotated = [row for row in rows if row[1] == cut]
        found = ([row[2] for row in annotated], len(manifest["samples"]), len(report["frames"]))
        expect(found == (list(range(len(annotated))), len(annotated), len(annotated)),
               f"{relative}#/samples", f"{len(annotated)} occurrences in frame order", found)
        manifests[cut], reports[cut] = manifest, report

    kept = clock_rows(files["kept.tsv"], "kept.tsv")
    parent = clock_rows(files["parent.tsv"], "parent.tsv")
    pixel_base, geometry, pixels = framehash(files["pixels.framehash"])
    expect((len(kept), len(pixels)) == (len(rows), len(rows)), "clock rows", (len(rows), len(rows)),
           (len(kept), len(pixels)))
    expect(geometry == tuple(annotation["size"]), "pixels.framehash#/dimensions", annotation["size"], geometry)
    width, height = geometry
    classes = [row[5] for row in rows]
    for position, (before, after, _) in enumerate(annotation["transitions"]):
        name = f"transition {position}"
        require(type(before) is int and type(after) is int and 0 <= before < after < len(rows),
                f"{name}: occurrences {before} and {after} are out of order")
        before_row, after_row = rows[before], rows[after]
        require(after == before + 1, f"{name}: occurrences {before} and {after} are not consecutive")
        require(after_row[0] not in starts, f"{name}: occurrence {after_row[0]} starts a chain across the gap")
        require(classes[after] != classes[before],
                f"{name}: occurrences {before_row[0]} and {after_row[0]} repeat the same pixels")
        if before_row[1] != after_row[1]:
            require(after_row[1] == before_row[1] + 1 and after_row[2] == FIRST,
                    f"{name}: occurrences {before} and {after} do not join consecutive segments")
    # Every sealed frame is stamped with its offset from the first PTS of its segment.
    first_pts = {cut: next(row[4] for row in rows if (row[1], row[2]) == (cut, FIRST)) for cut in cuts}
    first_seen, sealed = {}, []
    for index, (identifier, cut, frame, parent_ordinal, pts, pixels_index, screen_id) in enumerate(rows):
        coordinate = f"cut-{cut}/{MANIFEST}#/samples/{frame}"
        frame_coordinate = f"cut-{cut}/{REPORT}#/frames/{frame}"
        sample, record = manifests[cut]["samples"][frame], reports[cut]["frames"][frame]
        source_record, screen, elements = record["source"], record["screen"], record["elements"]
        pixel = annotation["pixels"][pixels_index]
        artifact = f"cut-{cut}/{ARTIFACTS}/{pixel['png']}.png"

        expect(sample.get("id") == identifier, f"{coordinate}/id", identifier, sample.get("id"))
        expect(type(sample.get("pts")) is int and sample["pts"] == pts, f"{coordinate}/pts", pts,
               sample.get("pts"))
        expect(type(sample.get("parent_ordinal")) is int and sample["parent_ordinal"] == parent_ordinal,
               f"{coordinate}/parent_ordinal", parent_ordinal, sample.get("parent_ordinal"))
        expect(rational(sample.get("time_base")) == tick, f"{coordinate}/time_base", spelled(tick),
               sample.get("time_base"))
        witness = {"segment": f"cut-{cut}", "frame": frame}
        found = sample.get("witness")
        found = found.get("frame") if isinstance(found, dict) else found
        expect(type(found) is int, f"{coordinate}/witness/frame", frame, found)
        expect(sample.get("witness") == witness, f"{coordinate}/witness", witness, sample.get("witness"))
        chain_start = identifier in starts
        require(chain_start or index > 0, "occurrences: the first occurrence must start a chain")
        predecessor = None if chain_start else rows[index - 1][0]
        require("prev" in sample, f"{coordinate}/prev: member absent (annotation {predecessor!r})")
        expect(sample.get("prev") == predecessor, f"{coordinate}/prev", predecessor, sample.get("prev"))

        data = read(artifact, pixel["png"])
        if pixel["png"] not in DECODED:
            DECODED[pixel["png"]] = png_rgb(data, artifact)
        raster_width, raster_height, rgb = DECODED[pixel["png"]]
        expect((raster_width, raster_height) == geometry, f"{artifact}#IHDR", annotation["size"],
               (raster_width, raster_height))
        expect(digest(rgb) == source_record.get("rgb_sha256"), f"{frame_coordinate}/source/rgb_sha256",
               digest(rgb), source_record.get("rgb_sha256"))
        bgra = bgra_digest(width, height, rgb)
        expect(bgra == pixel["bgra"], artifact, pixel["bgra"], bgra)
        masked = bgra_digest(width, height, rgb, annotation["mask"])
        state = digest(canonical([annotation["session"], annotation["epoch"], annotation["mask"],
                                  list(annotation["size"]), masked]))
        expect(state == pixel["state"], f"{artifact}#state", pixel["state"], state)
        expect(sample.get("state") == pixel["state"], f"{coordinate}/state", pixel["state"],
               sample.get("state"))

        expect(type(source_record.get("occurrence")) is int, f"{frame_coordinate}/source/occurrence", frame,
               source_record.get("occurrence"))
        found = (source_record.get("png_sha256"), source_record.get("artifact_ref"), source_record.get("occurrence"))
        expect(found == (pixel["png"], f"af://sha256/{pixel['png']}", frame), f"{frame_coordinate}/source",
               (pixel["png"], f"af://sha256/{pixel['png']}", frame), found)
        local = pts - first_pts[cut]
        # The provenance clock is the annotated time base in milliseconds; a timestamp that is not a
        # whole number of them matches no integer, so the comparison itself refuses it.
        milliseconds = local * tick * 1000
        milliseconds = int(milliseconds) if milliseconds.denominator == 1 else milliseconds
        expected = {"frame_index": frame, "pts_ms": milliseconds, "frame_sha256": pixel["png"]}
        # Every provenance field is refused at its own coordinate and type before any record is
        # compared whole: an integer never passes as a boolean or a float inside an equal aggregate.
        source_provenance = source_record["provenance"]
        provenance(source_provenance, f"{frame_coordinate}/source/provenance", expected)
        # An occurrence with the pixels of an earlier one in its segment names the first of them.
        earlier = first_seen.get((cut, pixels_index))
        first_seen.setdefault((cut, pixels_index), frame)
        duplicate_coordinate = f"{frame_coordinate}/source/duplicate_of"
        require_member(source_record, "duplicate_of", duplicate_coordinate)
        found = source_record["duplicate_of"]
        expect(matches(found, earlier), duplicate_coordinate, earlier, found)
        found = source_record.get("pts_ticks")
        expect(type(found) is int and found == local, f"{frame_coordinate}/source/pts_ticks", local, found)
        expect(stamped(source_record.get("pts")) == local * tick, f"{frame_coordinate}/source/pts",
               spelled(local * tick), source_record.get("pts"))
        expect(matches(screen.get("screen_id"), screen_id), f"{frame_coordinate}/screen/screen_id", screen_id,
               screen.get("screen_id"))
        screen_coordinate = f"{frame_coordinate}/screen/provenance"
        require_member(screen, "provenance", screen_coordinate)
        screen_provenance = screen["provenance"]
        provenance(screen_provenance, screen_coordinate, expected)
        same(screen_provenance, source_provenance, screen_coordinate)
        if index > 0 and rows[index - 1][1] == cut:
            # The change record of an occurrence that follows another one in its own segment.
            change, change_coordinate = record["change"], f"{frame_coordinate}/change"
            expect(isinstance(change, dict), change_coordinate, "a change record", change)
            repeated, found = classes[index] == classes[index - 1], change.get("changed_pixels")
            expect(matches(found, 0) if repeated else type(found) is int and found > 0,
                   f"{change_coordinate}/changed_pixels", 0 if repeated else "a positive integer", found)
            expect(change.get("exact_adjacent_recurrence") is repeated,
                   f"{change_coordinate}/exact_adjacent_recurrence", repeated, change.get("exact_adjacent_recurrence"))
            found = change.get("exact_prior_occurrence")
            expect(matches(found, earlier), f"{change_coordinate}/exact_prior_occurrence", earlier, found)
        reasons = sorted({expected_ocr[1], MASK_REASON})
        expect(sorted(screen["degraded_reasons"]) == reasons, f"{frame_coordinate}/screen/degraded_reasons",
               reasons, sorted(screen["degraded_reasons"]))
        visible = [[item["record"]["kind"], item["record"]["bbox"]] for item in elements]
        expect(visible == pixel["elements"], f"{frame_coordinate}/elements", pixel["elements"], visible)
        listed = screen.get("element_sha256")
        expect(isinstance(listed, list) and len(listed) == len(elements),
               f"{frame_coordinate}/screen/element_sha256", len(elements),
               len(listed) if isinstance(listed, list) else listed)
        for position, item in enumerate(elements):
            element_record = item["record"]
            record_digest = digest(canonical(element_record))
            item_coordinate = f"{frame_coordinate}/elements/{position}"
            found = (listed[position], item.get("sha256"))
            expect(found == (record_digest, record_digest), f"{item_coordinate}/sha256", record_digest, found)
            found = (item.get("ocr_reason"), element_record.get("text"))
            expect(found == (expected_ocr[1], None), f"{item_coordinate}/ocr", (expected_ocr[1], None), found)
            element_coordinate = f"{item_coordinate}/record/provenance"
            require_member(element_record, "provenance", element_coordinate)
            element_provenance = element_record["provenance"]
            provenance(element_provenance, element_coordinate, expected)
            same(element_provenance, source_provenance, element_coordinate)

        found = kept[index][:3] + (spelled(kept[index][3]),)
        expect(found == (index, parent_ordinal, pts, spelled(tick)), f"kept.tsv line {index + 1}",
               (index, parent_ordinal, pts, spelled(tick)), found)
        found = parent[parent_ordinal] if 0 <= parent_ordinal < len(parent) else None
        found = found[:3] + (spelled(found[3]),) if found else None
        expect(found == (parent_ordinal, parent_ordinal, pts, spelled(tick)),
               f"parent.tsv line {parent_ordinal + 1}", (parent_ordinal, parent_ordinal, pts, spelled(tick)), found)
        presentation, size, sha = pixels[index]
        expect((sha, size) == (pixel["bgra"], width * height * 4), f"pixels.framehash row {index}",
               (pixel["bgra"], width * height * 4), (sha, size))
        offset = (pts - kept[0][2]) * tick
        expect(presentation * pixel_base == offset, f"pixels.framehash row {index}",
               f"{offset / pixel_base} ticks", presentation)
        sealed.append((source_record, expected))

    resolved, annotated_boundaries = [], set()
    for position, (before, after, boundary) in enumerate(annotation["transitions"]):
        name = f"transition {position}"
        before_row, after_row = rows[before], rows[after]
        report_relative = f"cut-{after_row[1]}/{REPORT}"
        change = reports[after_row[1]]["frames"][after_row[2]]["change"]
        if before_row[1] == after_row[1]:
            found = (change.get("boundary"), change.get("changed_pixels", 0) > 0)
            expect(found == (boundary is not None, True), f"{report_relative}#/frames/{after_row[2]}/change",
                   (boundary is not None, True), found)
        else:
            expect(change is None, f"{report_relative}#/frames/0/change", None, change)
            require(boundary is None, f"{name}: a native boundary cannot join two segments")
        record, endpoints = None, None
        if boundary is not None:
            annotated_boundaries.add((after_row[1], boundary))
            native = f"{report_relative}#{boundary}"
            record = at(reports[after_row[1]], boundary, native)
            require(isinstance(record, dict) and isinstance(record.get("transition"), dict)
                    and isinstance(record.get("evidence"), dict), f"{native}: not a boundary record")
            transition = record["transition"]
            for side, index in (("before", before), ("after", after)):
                provenance(transition[side], f"{native}/transition/{side}", sealed[index][1])
            found = (transition["from_screen"], transition["to_screen"])
            expect(found == (before_row[6], after_row[6]), f"{native}/transition",
                   (before_row[6], after_row[6]), found)
            expect(transition["trigger"] is None, f"{native}/transition/trigger", None, transition["trigger"])
            expect(transition["action_refs"] == [], f"{native}/transition/action_refs", [], transition["action_refs"])
            expect(record["evidence"].get("boundary") is True, f"{native}/evidence/boundary", True,
                   record["evidence"].get("boundary"))
            endpoints = {}
            for side, index in (("before", before), ("after", after)):
                # Each endpoint is the complete sealed source record of the occurrence it names, never
                # the record of a neighbour with the same pixels. The rational timestamp counts by value.
                source_record, expected = sealed[index]
                item, endpoint = record[side], f"{native}/{side}"
                require(isinstance(item, dict), f"{endpoint}: not a frame source record")
                require_member(item, "duplicate_of", f"{endpoint}/duplicate_of")
                expect(type(item.get("occurrence")) is int and item["occurrence"] == expected["frame_index"],
                       f"{endpoint}/occurrence", expected["frame_index"], item.get("occurrence"))
                provenance(item.get("provenance"), f"{endpoint}/provenance", expected)
                expect(item.get("png_sha256") == expected["frame_sha256"], f"{endpoint}/png_sha256",
                       expected["frame_sha256"], item.get("png_sha256"))
                same(item, source_record, endpoint)
                expect(transition[side] == source_record["provenance"], f"{native}/transition/{side}",
                       source_record["provenance"], transition[side])
                endpoints[side] = {"occurrence": rows[index][0], **expected}
            # The transition is recorded at its after occurrence and carries that frame's change record.
            after_source = sealed[after][0]
            provenance(transition["provenance"], f"{native}/transition/provenance", sealed[after][1])
            expect(transition["provenance"] == after_source["provenance"], f"{native}/transition/provenance",
                   after_source["provenance"], transition["provenance"])
            expect(type(record["evidence"].get("changed_pixels")) is int, f"{native}/evidence/changed_pixels",
                   "an integer", record["evidence"].get("changed_pixels"))
            expect(record["evidence"] == change, f"{native}/evidence", change, record["evidence"])
        resolved.append({
            "before": before_row[0], "after": after_row[0],
            "scope": "within_cut" if before_row[1] == after_row[1] else "between_cuts",
            "boundary": None if record is None else digest(canonical(record)),
            "endpoints": endpoints,
        })
    changes = [index for index in range(1, len(rows))
               if rows[index][0] not in starts and classes[index] != classes[index - 1]]
    visible = [[index - 1, index] for index in changes]
    found = [row[:2] for row in annotation["transitions"]]
    expect(found == visible, "transitions: visible changes", found, visible)
    for cut in cuts:
        for position in range(len(reports[cut]["boundaries"])):
            require((cut, f"/boundaries/{position}") in annotated_boundaries,
                    f"cut-{cut}/{REPORT}#/boundaries/{position}: native boundary is not annotated")

    # The annotated repeat is one of the equal-pixel pairs whose sealed facts the loop above verified.
    first, second = annotation["repeat"]
    require(type(first) is int and type(second) is int and 0 <= first < second < len(rows)
            and rows[second][1] == rows[first][1] and classes[second] == classes[first],
            f"repeat: occurrences {first} and {second} are not an equal-pixel repeat within one segment")

    gap = annotation["gap"]
    before, after = gap["before"], gap["after"]
    require(type(before) is int and type(after) is int and 0 <= before < after < len(rows),
            "gap: the annotated gap is out of order")
    require(after == before + 1, f"gap: occurrences {before} and {after} are not consecutive")
    require(rows[after][0] in starts, f"gap: occurrence {rows[after][0]} must start a chain")
    intervals = [later[2] - earlier[2] for earlier, later in zip(kept, kept[1:])]
    expect(intervals[before] == gap["kept_ticks"], f"gap: kept.tsv rows {before} and {after}",
           gap["kept_ticks"], intervals[before])
    regular = sorted({interval for position, interval in enumerate(intervals) if position != before})
    expect(regular == [gap["sample_ticks"]] and gap["kept_ticks"] > gap["sample_ticks"],
           "gap: regular kept presentation interval", [gap["sample_ticks"]], regular)
    found = [pixels[before][0], pixels[after][0]]
    expect(found == gap["framehash_pts"], f"gap: pixels.framehash rows {before} and {after}",
           gap["framehash_pts"], found)
    parent_intervals = [later[2] - earlier[2] for earlier, later in zip(parent, parent[1:])]
    common = Counter(parent_intervals).most_common(1)[0][0]
    irregular = [position for position, interval in enumerate(parent_intervals) if interval != common]
    expect(len(irregular) == 1 and rows[before][3] <= irregular[0] < rows[after][3],
           f"gap: parent clock discontinuity between parent ordinals {rows[before][3]} and {rows[after][3]}",
           "exactly one inside the gap", irregular)
    found = [parent[irregular[0]][2], parent[irregular[0] + 1][2]]
    expect(found == gap["parent_pts"], f"parent.tsv lines {irregular[0] + 1} and {irregular[0] + 2}",
           gap["parent_pts"], found)
    return {"occurrences": len(rows), "transitions": resolved,
            "starts": [row[0] for row in rows if row[0] in starts]}


def pixel_witnesses(root):
    """PNG digests and BGRA framehash digests of a bank: what identical pixels must preserve."""
    artifacts = {path.relative_to(root).as_posix(): digest(path.read_bytes())
                 for path in sorted(root.glob(f"cut-*/{ARTIFACTS}/*.png"))}
    rows = [line.rsplit(",", 1)[-1].strip()
            for line in (root / "pixels.framehash").read_text().splitlines() if not line.startswith("#")]
    return artifacts, rows


def reseat(root, relative, change):
    """Rewrite one copied JSON carrier through ``change``; return the digest of its new bytes."""
    path = root / relative
    record = read_json(path)
    change(record)
    path.write_bytes(canonical(record))
    return digest(path.read_bytes())


def rewrite_clock(path, change):
    """Rewrite each ``{n} {ni} {ptsi} {tbi}`` row of a copied clock file through ``change``."""
    lines = []
    for line in path.read_text().splitlines():
        number, parent, pts, base = line.split()
        lines.append(f"{number} {parent} {change(int(number), int(parent), int(pts))} {base}\n")
    path.write_text("".join(lines))


def rewrite_framehash(path, change):
    """Rewrite each ``stream, dts, pts, duration, size, hash`` row of a copied framehash through ``change``."""
    lines, row = path.read_text().splitlines(keepends=True), 0
    for index, line in enumerate(lines):
        if line.startswith("#") or not line:
            continue
        fields = change(row, [field.strip() for field in line.split(",")])
        lines[index], row = ", ".join(fields) + "\n", row + 1
    path.write_text("".join(lines))


def substitute(path, old, new):
    """Replace ``old`` with ``new`` inside a copied text carrier; ``old`` must occur exactly once."""
    data = path.read_bytes()
    if data.count(old) != 1:
        raise AssertionError(f"{path.name}: {old!r} occurs {data.count(old)} times, expected once")
    path.write_bytes(data.replace(old, new))


def relink(root):
    """Re-pin every copied manifest to the current clock files and reports, as a forger would."""
    for cut in CUTS:
        def repin(manifest):
            manifest["clock"] = {name: digest((root / name).read_bytes()) for name in CLOCK}
            manifest["inventory"] = f"af://sha256/{digest((root / cut / REPORT).read_bytes())}"
        reseat(root, f"{cut}/{MANIFEST}", repin)


def retime(root, ticks):
    """Present every retained occurrence ``ticks`` later in both clock files and the manifests.

    ``pixels.framehash`` legitimately stays: its timestamps are relative to the
    first retained frame, which moves with the rest of the timeline.
    """
    for name in ("kept.tsv", "parent.tsv"):
        rewrite_clock(root / name, lambda number, parent, pts: pts + ticks)
    for cut in CUTS:
        def later(manifest):
            for sample in manifest["samples"]:
                sample["pts"] += ticks
        reseat(root, f"{cut}/{MANIFEST}", later)
    relink(root)


def png_chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png_bytes(width, height, header=(8, 2, 0), rows=None, filter_type=0, idat=None):
    """A minimal PNG with the given IHDR fields and ``filter_type`` on every scanline."""
    depth, color, interlace = header
    stride = width * {0: 1, 2: 3}[color] * depth // 8
    raw = (bytes([filter_type]) + bytes(stride)) * (height if rows is None else rows)
    return (b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, color, 0, 0, interlace))
            + png_chunk(b"IDAT", zlib.compress(raw) if idat is None else idat) + png_chunk(b"IEND", b""))


def shift_pts(manifest):
    """Claim the repeated occurrence one tick later, on identical pixels."""
    manifest["samples"][REPEAT]["pts"] += 1


def swap_repeat(manifest):
    """Exchange the identities of an equal-pixel repeat; pixels, clocks and reports stay.

    The predecessor chain is relinked, so the forged cut is internally consistent.
    """
    first, second = manifest["samples"][FIRST], manifest["samples"][REPEAT]
    first["id"], second["id"] = second["id"], first["id"]
    second["prev"] = first["id"]
    if len(manifest["samples"]) > REPEAT + 1:
        manifest["samples"][REPEAT + 1]["prev"] = second["id"]


def drop_repeat(manifest):
    del manifest["samples"][REPEAT]


def cross_gap(manifest):
    manifest["samples"][0]["prev"] = "sample-3"


def restamp(frame, fields):
    """Copy timestamp ``fields`` of the first frame onto ``frame``: an occurrence moved onto equal pixels."""
    def change(report):
        for field in fields:
            report["frames"][frame]["source"][field] = report["frames"][FIRST]["source"][field]
    return change


def stamp(frame, **fields):
    """Rewrite timestamp ``fields`` of one sealed frame."""
    def change(report):
        report["frames"][frame]["source"].update(fields)
    return change


def slot(annotation, path):
    for key in path:
        annotation = annotation[key]
    return annotation


def replace(path, value):
    """Return a change that rewrites the value at ``path`` of an annotation copy."""
    def change(annotation):
        slot(annotation, path[:-1])[path[-1]] = value
    return change


def delete(path):
    def change(annotation):
        del slot(annotation, path[:-1])[path[-1]]
    return change


def insert(path, value):
    def change(annotation):
        slot(annotation, path[:-1]).insert(path[-1], value)
    return change


def exchange(first, second):
    """Return a change that swaps the values at two annotation paths."""
    def change(annotation):
        left, right = slot(annotation, first), slot(annotation, second)
        replace(first, right)(annotation)
        replace(second, left)(annotation)
    return change


class NoProducer(importlib.abc.MetaPathFinder):
    """Fail the test the moment anything imports the graph producer."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname == PRODUCER or fullname.startswith(PRODUCER + "."):
            raise AssertionError(f"the annotation verifier imported {fullname}")
        return None


class TimelineAnnotationTests(unittest.TestCase):
    def setUp(self):
        # Every test reopens the frozen annotation itself: none can pass without it.
        self.annotation_bytes = ANNOTATION.read_bytes()
        self.annotation = json.loads(self.annotation_bytes)
        self.timeline = reopen(BANK, self.annotation)

    def copy_bank(self):
        """Copy the committed bank into a fresh TemporaryDirectory inside the surface."""
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=SURFACE))) / "bank"
        return shutil.copytree(BANK, root)

    def vouched(self, root, *relative_paths):
        """The digests of the listed copied carriers, as a forger would publish them."""
        return {relative: digest((root / relative).read_bytes()) for relative in relative_paths}

    def refused(self, bank, message, vouched=None, annotation=None):
        """Require the exact refusal from the frozen annotation or the one supplied."""
        with self.assertRaises(Refused) as caught:
            reopen(bank, self.annotation if annotation is None else annotation, vouched)
        self.assertEqual(str(caught.exception), message)

    def manifest(self, cut):
        return read_json(BANK / cut / MANIFEST)

    def report(self, cut):
        return read_json(BANK / cut / REPORT)

    def framehash_rows(self, root=BANK):
        return [line.split(",") for line in (root / "pixels.framehash").read_text().splitlines()
                if not line.startswith("#")]

    def test_annotation_is_canonical_and_within_budget(self):
        annotation = self.annotation
        self.assertEqual(self.annotation_bytes, canonical(annotation))
        self.assertLessEqual(len(self.annotation_bytes), BUDGET_BYTES)
        self.assertEqual(annotation["schema"], ANNOTATION_SCHEMA)
        self.assertEqual((annotation["origin"], annotation["visibility"], annotation["promotion"]),
                         PRIVATE_FIXTURE)
        self.assertEqual(sorted(annotation), ANNOTATION_FIELDS)
        self.assertEqual(annotation["occurrence_columns"],
                         ["id", "segment", "frame", "parent_ordinal", "pts", "pixels", "screen"])
        self.assertEqual(annotation["transition_columns"], ["before", "after", "boundary"])

    def test_sources_are_the_committed_bank(self):
        sources = self.annotation["sources"]
        self.assertEqual(set(sources), set(CLOCK) | {f"{cut}/{name}" for cut in CUTS
                                                     for name in (MANIFEST, REPORT)})
        for relative, pin in sources.items():
            with self.subTest(source=relative):
                self.assertRegex(pin, HEX64)
                self.assertEqual(pin, digest((BANK / relative).read_bytes()))
        for cut in CUTS:
            manifest = self.manifest(cut)
            self.assertEqual(manifest["inventory"], f"af://sha256/{sources[f'{cut}/{REPORT}']}")
            self.assertEqual(manifest["clock"], {name: sources[name] for name in CLOCK})

    def test_occurrence_coordinates_match_manifests_reports_and_clocks(self):
        self.assertEqual(self.annotation["occurrences"], [
            ["sample-0", 0, 0, 0, 1000, 0, "segment-0"], ["sample-1", 0, 1, 2, 1200, 0, "segment-0"],
            ["sample-2", 0, 2, 4, 1400, 1, "segment-0"], ["sample-3", 0, 3, 6, 1600, 1, "segment-0"],
            ["sample-4", 1, 0, 8, 1900, 2, "segment-0"], ["sample-5", 1, 1, 10, 2100, 2, "segment-0"],
            ["sample-6", 1, 2, 12, 2300, 0, "segment-1"], ["sample-7", 1, 3, 14, 2500, 0, "segment-1"],
            ["sample-8", 2, 0, 16, 2700, 1, "segment-0"], ["sample-9", 2, 1, 18, 2900, 1, "segment-0"],
            ["sample-10", 2, 2, 20, 3100, 0, "segment-0"], ["sample-11", 2, 3, 22, 3300, 0, "segment-0"],
        ])
        kept = [line.split() for line in (BANK / "kept.tsv").read_text().splitlines()]
        parent = [line.split() for line in (BANK / "parent.tsv").read_text().splitlines()]
        tick = Fraction(1, 1000)
        for index, row in enumerate(self.annotation["occurrences"]):
            identifier, cut, frame, parent_ordinal, pts, pixels, screen = row
            with self.subTest(occurrence=identifier):
                manifest, report = self.manifest(f"cut-{cut}"), self.report(f"cut-{cut}")
                self.assertEqual((manifest["ordinal"], manifest["id"], manifest["epoch"]),
                                 (cut, f"cut-{cut}", 0))
                sample = manifest["samples"][frame]
                self.assertEqual((sample["id"], sample["parent_ordinal"], sample["pts"]),
                                 (identifier, parent_ordinal, pts))
                base = sample["time_base"]
                self.assertEqual((Fraction(base["numerator"], base["denominator"]), sample["witness"]),
                                 (tick, {"segment": f"cut-{cut}", "frame": frame}))
                record = report["frames"][frame]
                self.assertEqual((record["source"]["png_sha256"], record["screen"]["screen_id"]),
                                 (self.annotation["pixels"][pixels]["png"], screen))
                first = next(row[4] for row in self.annotation["occurrences"] if row[1:3] == [cut, FIRST])
                moment = record["source"]["pts"]
                self.assertEqual((record["source"]["pts_ticks"], Fraction(moment["numerator"],
                                                                         moment["denominator"])),
                                 (pts - first, (pts - first) * tick))
                self.assertEqual(kept[index], [str(index), str(parent_ordinal), str(pts), "1/1000"])
                self.assertEqual(parent[parent_ordinal], [str(parent_ordinal)] * 2 + [str(pts), "1/1000"])

    def test_pixels_bind_pngs_to_framehash_and_states(self):
        lines = (BANK / "pixels.framehash").read_text().splitlines()
        self.assertIn("#tb 0: 1/10", lines)
        self.assertIn("#dimensions 0: 96x64", lines)
        rows = self.framehash_rows()
        self.assertEqual([int(row[2]) for row in rows], [0, 2, 4, 6, 9, 11, 13, 15, 17, 19, 21, 23])
        annotation = self.annotation
        for index, (identifier, cut, frame, _, _, pixels, _) in enumerate(annotation["occurrences"]):
            with self.subTest(occurrence=identifier):
                pixel = annotation["pixels"][pixels]
                artifact = BANK / f"cut-{cut}" / ARTIFACTS / f"{pixel['png']}.png"
                width, height, rgb = png_rgb(artifact.read_bytes(), artifact.name)
                bgra = bgra_digest(width, height, rgb)
                state = digest(canonical([annotation["session"], annotation["epoch"], annotation["mask"],
                                          [width, height], bgra_digest(width, height, rgb, annotation["mask"])]))
                self.assertEqual((width, height, digest(artifact.read_bytes())), (96, 64, pixel["png"]))
                self.assertEqual((rows[index][4].strip(), bgra), (str(96 * 64 * 4), pixel["bgra"]))
                self.assertEqual((state, self.manifest(f"cut-{cut}")["samples"][frame]["state"]),
                                 (pixel["state"],) * 2)
                record = self.report(f"cut-{cut}")["frames"][frame]
                elements = record["elements"]
                self.assertEqual(digest(rgb), record["source"]["rgb_sha256"])
                self.assertEqual([[item["record"]["kind"], item["record"]["bbox"]] for item in elements],
                                 pixel["elements"])
                self.assertEqual(record["screen"]["element_sha256"],
                                 [digest(canonical(item["record"])) for item in elements])
                self.assertEqual([item["sha256"] for item in elements], record["screen"]["element_sha256"])

    def test_visible_transition_endpoints_match_screens_and_elements(self):
        annotation = self.annotation
        self.assertEqual(annotation["transitions"], [[1, 2, None], list(BOUNDARY), [7, 8, None], [9, 10, None]])
        before, after = (annotation["occurrences"][index] for index in BOUNDARY[:2])
        self.assertEqual(before, ["sample-5", 1, 1, 10, 2100, 2, "segment-0"])
        self.assertEqual(after, ["sample-6", 1, 2, 12, 2300, 0, "segment-1"])
        report = self.report("cut-1")
        boundary = at(report, BOUNDARY[2], f"cut-1/{REPORT}")
        transition = boundary["transition"]
        self.assertEqual((transition["from_screen"], transition["to_screen"]), ("segment-0", "segment-1"))
        self.assertEqual((transition["before"]["frame_index"], transition["after"]["frame_index"]),
                         (before[2], after[2]))
        self.assertEqual((transition["trigger"], transition["action_refs"]), (None, []))
        self.assertEqual(boundary["evidence"]["changed_pixels"], 1774)
        for frame, pixels in ((before[2], before[5]), (after[2], after[5])):
            self.assertEqual([[item["record"]["kind"], item["record"]["bbox"]]
                              for item in report["frames"][frame]["elements"]],
                             annotation["pixels"][pixels]["elements"])
        resolved = self.timeline["transitions"]
        self.assertEqual([(item["before"], item["after"]) for item in resolved],
                         [("sample-1", "sample-2"), ("sample-5", "sample-6"),
                          ("sample-7", "sample-8"), ("sample-9", "sample-10")])
        self.assertEqual([item["scope"] for item in resolved],
                         ["within_cut", "within_cut", "between_cuts", "within_cut"])
        self.assertEqual([item["boundary"] for item in resolved],
                         [None, digest(canonical(boundary)), None, None])

    def test_equal_pixel_repeat_is_in_sources(self):
        annotation = self.annotation
        self.assertEqual(annotation["repeat"], [FIRST, REPEAT])
        first, second = (annotation["occurrences"][index] for index in (FIRST, REPEAT))
        self.assertEqual((first[0], second[0], first[5], second[5]), ("sample-0", "sample-1", 0, 0))
        self.assertEqual((first[3], first[4], second[3], second[4]), (0, 1000, 2, 1200))
        pixel = annotation["pixels"][0]
        self.assertEqual(pixel["bgra"], "ba9b1976b6426ce363caa59187235c48b80043ac4ef60e5da6a4e04248c273d0")
        kept = (BANK / "kept.tsv").read_text().splitlines()
        self.assertEqual(kept[:2], ["0 0 1000 1/1000", "1 2 1200 1/1000"])
        self.assertEqual([row[5].strip() for row in self.framehash_rows()[:2]], [pixel["bgra"]] * 2)
        report = self.report("cut-0")
        self.assertEqual([frame["source"]["png_sha256"] for frame in report["frames"][:2]], [pixel["png"]] * 2)
        self.assertEqual([frame["source"]["duplicate_of"] for frame in report["frames"][:2]], [None, FIRST])
        change = report["frames"][REPEAT]["change"]
        self.assertEqual((change["exact_adjacent_recurrence"], change["exact_prior_occurrence"],
                          change["changed_pixels"]), (True, FIRST, 0))
        self.assertIsNone(report["frames"][FIRST]["change"])

    def test_gap_is_explicit_in_each_clock(self):
        annotation = self.annotation
        self.assertEqual(annotation["gap"], {"after": 4, "before": 3, "kept_ticks": 300, "sample_ticks": 200,
                                             "framehash_pts": [6, 9], "parent_pts": [1700, 1900]})
        before, after = (annotation["occurrences"][index] for index in (3, 4))
        self.assertEqual((before[0], before[1], before[4]), ("sample-3", 0, 1600))
        self.assertEqual((after[0], after[1], after[4]), ("sample-4", 1, 1900))
        kept = (BANK / "kept.tsv").read_text().splitlines()
        self.assertEqual(kept[3:5], ["3 6 1600 1/1000", "4 8 1900 1/1000"])
        self.assertEqual([int(later.split()[2]) - int(earlier.split()[2]) for earlier, later in zip(kept, kept[1:])],
                         [200, 200, 200, 300] + [200] * 7)
        parent = (BANK / "parent.tsv").read_text().splitlines()
        self.assertEqual(parent[7:9], ["7 7 1700 1/1000", "8 8 1900 1/1000"])
        self.assertEqual([int(row[2]) for row in self.framehash_rows()],
                         [0, 2, 4, 6, 9, 11, 13, 15, 17, 19, 21, 23])
        self.assertIsNone(self.manifest("cut-1")["samples"][0]["prev"])
        self.assertEqual(self.manifest("cut-0")["samples"][-1]["id"], "sample-3")
        self.assertEqual(self.timeline["starts"], ["sample-0", "sample-4"])
        self.assertEqual([(item["before"], item["after"]) for item in self.timeline["transitions"]],
                         [("sample-1", "sample-2"), ("sample-5", "sample-6"),
                          ("sample-7", "sample-8"), ("sample-9", "sample-10")])
        self.assertEqual([self.report(cut)["clock_gaps"] for cut in CUTS], [[]] * 3)

    def test_unknown_actions_tessdata_absent_and_privacy_survive(self):
        annotation = self.annotation
        self.assertEqual(annotation["action"], UNKNOWN)
        self.assertEqual(annotation["ocr"], {"engine": None, "reason": TESSDATA_ABSENT})
        self.assertEqual(annotation["mask"], [[16, 12, 8, 8]])
        for cut in CUTS:
            with self.subTest(cut=cut):
                manifest, report = self.manifest(cut), self.report(cut)
                for record in (manifest, report):
                    self.assertEqual((record["origin"], record["visibility"], record["promotion"]),
                                     PRIVATE_FIXTURE)
                self.assertEqual((report["ocr"]["engine"], report["ocr"]["reason"]), (None, TESSDATA_ABSENT))
                self.assertEqual(report["unavailable_regions"],
                                 [{"bbox": [16, 12, 8, 8], "reason": MASK_REASON}])
                for frame in report["frames"]:
                    self.assertEqual((frame["screen"]["status"], frame["screen"]["degraded_reasons"]),
                                     ("degraded", [TESSDATA_ABSENT, MASK_REASON]))
                    for item in frame["elements"]:
                        self.assertEqual((item["ocr_reason"], item["record"]["text"]), (TESSDATA_ABSENT, None))
                for boundary in report["boundaries"]:
                    self.assertEqual((boundary["transition"]["trigger"], boundary["transition"]["action_refs"]),
                                     (None, []))

    def test_verification_reads_only_the_annotated_sources_and_no_producer(self):
        opened, read_bytes = [], Path.read_bytes

        def traced(path):
            opened.append(path.relative_to(BANK).as_posix())
            return read_bytes(path)

        with mock.patch.object(Path, "read_bytes", traced), \
                mock.patch.object(sys, "meta_path", [NoProducer(), *sys.meta_path]):
            reopen(BANK, self.annotation)
        artifacts = {f"cut-{row[1]}/{ARTIFACTS}/{self.annotation['pixels'][row[5]]['png']}.png"
                     for row in self.annotation["occurrences"]}
        self.assertEqual(sorted(opened), sorted(set(self.annotation["sources"]) | artifacts))
        self.assertNotIn(GRAPH, opened)

    def altered(self, change):
        """A copy of the frozen annotation with ``change`` applied."""
        copy = deepcopy(self.annotation)
        change(copy)
        return copy

    def assert_each_refused(self, cases):
        """Each ``(fact, change, message)`` must refuse the committed bank by the exact coordinate."""
        for fact, change, message in cases:
            with self.subTest(fact=fact):
                self.refused(BANK, message, annotation=self.altered(change))

    def test_shifted_pts_on_identical_pixels_is_refused(self):
        """A repeat claimed one tick later keeps every pixel; the annotated pts still refuses it.

        On the stale carrier the refusal is the manifest digest. With the forged digest
        vouched for, the refusal names the occurrence coordinate instead.
        """
        for ordinal, cut in enumerate(CUTS):
            with self.subTest(cut=cut):
                root = self.copy_bank()
                relative = f"{cut}/{MANIFEST}"
                pts = self.annotation["occurrences"][FRAMES_PER_CUT * ordinal + REPEAT][4]
                forged = reseat(root, relative, shift_pts)
                self.assertEqual(pixel_witnesses(root), pixel_witnesses(BANK))
                stale = f"{relative}: annotation {self.annotation['sources'][relative]!r}, source {forged!r}"
                self.refused(root, stale)
                self.refused(root, f"{relative}#/samples/{REPEAT}/pts: annotation {pts}, source {pts + 1}",
                             {relative: forged})

    def test_consistently_retimed_bank_is_refused(self):
        """Both clock files and every manifest agree on a timeline 100 ticks later.

        Every occurrence changes while every pixel, framehash digest and sealed
        report stays. The frozen coordinates still refuse it, and an equally
        shifted annotation reopens the forged bank: the refusal is specific.
        """
        root = self.copy_bank()
        retime(root, 100)
        carriers = ["kept.tsv", "parent.tsv", *(f"{cut}/{MANIFEST}" for cut in CUTS)]
        vouched = self.vouched(root, *carriers)
        self.assertEqual(sorted(vouched), sorted(carriers))
        self.assertTrue(all(vouched[carrier] != self.annotation["sources"][carrier] for carrier in carriers))
        self.assertEqual(pixel_witnesses(root), pixel_witnesses(BANK))
        self.refused(root, f"cut-0/{MANIFEST}#/samples/{FIRST}/pts: annotation 1000, source 1100", vouched)

        def shifted(annotation):
            for row in annotation["occurrences"]:
                row[4] += 100
            annotation["gap"]["parent_pts"] = [1800, 2000]
        self.assertEqual(reopen(root, self.altered(shifted), vouched), self.timeline)

    def test_equal_pixel_occurrence_swap_is_refused(self):
        """Exchanging a repeat's identities leaves every pixel, clock and report intact."""
        for ordinal, cut in enumerate(CUTS):
            with self.subTest(cut=cut):
                root = self.copy_bank()
                relative, first = f"{cut}/{MANIFEST}", FRAMES_PER_CUT * ordinal
                forged = reseat(root, relative, swap_repeat)
                self.assertEqual(pixel_witnesses(root), pixel_witnesses(BANK))
                self.refused(root, f"{relative}#/samples/{FIRST}/id: annotation 'sample-{first}', "
                                   f"source 'sample-{first + 1}'", {relative: forged})
                swapped = deepcopy(self.annotation)
                exchange(("occurrences", first, 0), ("occurrences", first + 1, 0))(swapped)
                swapped["starts"] = [f"sample-{first + 1}" if start == f"sample-{first}" else start
                                     for start in swapped["starts"]]
                self.assertEqual(reopen(root, swapped, {relative: forged})["starts"], swapped["starts"])

    def test_lost_repeat_is_refused(self):
        for cut in CUTS:
            with self.subTest(cut=cut):
                root = self.copy_bank()
                relative = f"{cut}/{MANIFEST}"
                forged = reseat(root, relative, drop_repeat)
                self.assertEqual(pixel_witnesses(root), pixel_witnesses(BANK))
                self.refused(root, f"{relative}#/samples: annotation '4 occurrences in frame order', "
                                   "source ([0, 1, 2, 3], 3, 4)", {relative: forged})

    def test_predecessor_across_gap_is_refused(self):
        """No annotation can vouch for a chain that crosses the explicit clock gap."""
        root = self.copy_bank()
        relative = f"cut-1/{MANIFEST}"
        vouched = {relative: reseat(root, relative, cross_gap)}
        self.refused(root, f"{relative}#/samples/{FIRST}/prev: annotation None, source 'sample-3'", vouched)
        joined = deepcopy(self.annotation)
        joined["starts"] = ["sample-0"]
        self.refused(root, "transitions: visible changes: annotation [[1, 2], [5, 6], [7, 8], [9, 10]], "
                            "source [[1, 2], [3, 4], [5, 6], [7, 8], [9, 10]]", vouched, joined)
        joined["transitions"].insert(1, [3, 4, None])
        self.refused(root, "gap: occurrence sample-4 must start a chain", vouched, joined)

    def test_resealed_manifest_without_predecessor_member_is_refused(self):
        """A chain start is an explicit ``prev: null``, never a missing ``prev`` member.

        The clocks establish the sampling gap on their own, so a resealed manifest
        that deletes the member still satisfies them. Only the member's presence
        carries the explicit null the annotation names.
        """
        starts = [row for row in self.annotation["occurrences"] if row[0] in self.annotation["starts"]]
        for identifier, cut, frame, *_ in starts:
            with self.subTest(start=identifier):
                relative = f"cut-{cut}/{MANIFEST}"
                coordinate, sample = f"{relative}#/samples/{frame}/prev", self.manifest(f"cut-{cut}")["samples"][frame]
                self.assertIn("prev", sample)  # the genuine explicit null is the positive control
                self.assertIsNone(sample["prev"])
                root = self.copy_bank()
                forged = reseat(root, relative, delete(("samples", frame, "prev")))
                self.assertNotIn("prev", read_json(root / relative)["samples"][frame])
                self.refused(root, f"{coordinate}: member absent (annotation None)", {relative: forged})
                restored = reseat(root, relative, lambda record: record["samples"][frame].update(prev=None))
                self.assertEqual(restored, self.annotation["sources"][relative])
                self.assertEqual(reopen(root, self.annotation), self.timeline)

    def test_changed_or_missing_png_is_refused(self):
        """The equal-pixel refusals above rest on a pixel channel that itself refuses a change."""
        png = self.annotation["pixels"][0]["png"]
        artifact = Path(f"cut-0/{ARTIFACTS}/{png}.png")
        root = self.copy_bank()
        (root / artifact).write_bytes((root / artifact).read_bytes() + b"\0")
        self.refused(root, f"{artifact}: annotation {png!r}, source {digest((root / artifact).read_bytes())!r}")
        (root / artifact).unlink()
        self.refused(root, f"{artifact}: cannot read (No such file or directory)")

    def test_live_or_promoted_evidence_is_refused(self):
        """The live path stays parked: no carrier may claim live origin or promotion."""
        manifest_path, report_path = f"cut-0/{MANIFEST}", f"cut-0/{REPORT}"
        root = self.copy_bank()
        forged = reseat(root, manifest_path, lambda record: record.update(origin="live"))
        self.refused(root, f"{manifest_path}: {PARKED}", {manifest_path: forged})
        # JSON ``0`` equals ``False`` in Python: the declaration must be the boolean itself.
        for value in (True, 0):
            with self.subTest(promotion=value):
                root = self.copy_bank()
                forged = reseat(root, manifest_path, lambda record: record.update(promotion=value))
                self.refused(root, f"{manifest_path}: {PARKED}", {manifest_path: forged})
                root = self.copy_bank()
                forged = reseat(root, report_path, lambda record: record.update(promotion=value))
                locator = reseat(root, manifest_path,
                                 lambda record: record.update(inventory=f"af://sha256/{forged}"))
                self.refused(root, f"{report_path}: {PARKED}", {report_path: forged, manifest_path: locator})
        for field, value in (("origin", "live"), ("visibility", "public"), ("promotion", True),
                             ("promotion", 0)):
            with self.subTest(field=field, value=value):
                self.refused(BANK, f"annotation: {PARKED}", annotation=self.altered(replace((field,), value)))

    def test_source_and_identity_facts_refuse_a_contradicting_bank(self):
        sources, zero = self.annotation["sources"], "0" * 64
        identity = "('vp.live_observe.segment/v1', 'cut-0', 0, "
        equivalent = self.altered(replace(("time_base",), {"numerator": 2, "denominator": 2000}))
        self.assertEqual(reopen(BANK, equivalent), self.timeline)  # a rational, not a spelling
        self.assert_each_refused([
            ("manifest pin", replace(("sources", "cut-1/segment.json"), zero),
             f"cut-1/segment.json: annotation {zero!r}, source {sources['cut-1/segment.json']!r}"),
            ("report pin", replace(("sources", "cut-1/gui/segmentation.json"), zero),
             f"cut-1/gui/segmentation.json: annotation {zero!r}, source {sources['cut-1/gui/segmentation.json']!r}"),
            ("clock pin", replace(("sources", "kept.tsv"), zero),
             f"kept.tsv: annotation {zero!r}, source {sources['kept.tsv']!r}"),
            ("extra source", replace(("sources", "cut-9/segment.json"), zero),
             "sources: pinned sources disagree with the annotated segments"),
            ("missing source", delete(("sources", "cut-2/gui/segmentation.json")),
             "sources: pinned sources disagree with the annotated segments"),
            ("session", replace(("session",), "other"),
             f"cut-0/segment.json#identity: annotation {identity}'other', 0), "
             f"source {identity}'lointake-synthetic', 0)"),
            ("epoch", replace(("epoch",), 1),
             f"cut-0/segment.json#identity: annotation {identity}'lointake-synthetic', 1), "
             f"source {identity}'lointake-synthetic', 0)"),
            ("schema", replace(("schema",), "rea.timeline_annotation/v2"), "annotation: unexpected schema"),
            ("time base shape", replace(("time_base",), {"numerator": 1}),
             "time base: {'numerator': 1} is not a positive rational"),
            ("time base", replace(("time_base",), {"numerator": 1, "denominator": 500}),
             "cut-0/gui/segmentation.json#/time_base: annotation '1/500', "
             "source {'denominator': 1000, 'numerator': 1}"),
            ("size", replace(("size",), [96, 65]),
             "cut-0/gui/segmentation.json#/reference_size: annotation [96, 65], source [96, 64]"),
            ("mask", replace(("mask", 0, 3), 9),
             "cut-0/gui/segmentation.json#/unavailable_regions: annotation "
             "[{'bbox': [16, 12, 8, 9], 'reason': 'privacy_mask'}], "
             "source [{'bbox': [16, 12, 8, 8], 'reason': 'privacy_mask'}]"),
            ("ocr reason", replace(("ocr", "reason"), "ok"),
             "cut-0/gui/segmentation.json#/ocr: annotation (None, 'ok'), source (None, 'tessdata_absent')"),
            ("ocr engine", replace(("ocr", "engine"), "tesseract"),
             "cut-0/gui/segmentation.json#/ocr: annotation ('tesseract', 'tessdata_absent'), "
             "source (None, 'tessdata_absent')"),
            ("action", replace(("action",), "click"), "action: annotation 'click', source 'unknown'"),
        ])

    def test_occurrence_facts_refuse_a_contradicting_bank(self):
        sample, report = "cut-1/segment.json#/samples/1", "cut-1/gui/segmentation.json#/frames/1"
        manifest, in_order = "cut-1/segment.json#/samples", "occurrences in frame order"
        self.assert_each_refused([
            ("row columns", replace(("occurrences", 5), ["sample-5", 1, REPEAT, 10, 2100, 2]),
             "occurrences: each row needs the seven annotated columns"),
            ("id", replace(("occurrences", 5, 0), "sample-9"),
             f"{sample}/id: annotation 'sample-9', source 'sample-5'"),
            ("segment ordinal", replace(("occurrences", 5, 1), 2),
             f"{manifest}: annotation '3 {in_order}', source ([0, 2, 3], 4, 4)"),
            ("frame", replace(("occurrences", 5, 2), 0),
             f"{manifest}: annotation '4 {in_order}', source ([0, 0, 2, 3], 4, 4)"),
            ("parent ordinal", replace(("occurrences", 5, 3), 12),
             f"{sample}/parent_ordinal: annotation 12, source 10"),
            ("pts", replace(("occurrences", 5, 4), 2101), f"{sample}/pts: annotation 2101, source 2100"),
            ("non-integer pts", replace(("occurrences", 5, 4), 2100.0),
             "occurrences: parent ordinals and pts must be integers"),
            ("pixels class", replace(("occurrences", 7, 5), 2),
             f"cut-1/{REPORT}#/frames/3/source/rgb_sha256: annotation "
             "'f021220b9c5c918b68b6639145a2c39fa99638605d16bd3e4594a29f7830129f', source "
             "'930739948d295788c7be7b7ba1c2cbb43ec0e27611739564117acf0915f25588'"),
            ("pixels out of range", replace(("occurrences", 5, 5), 9),
             "occurrences: each row must name an annotated frame"),
            ("screen", replace(("occurrences", 5, 6), "segment-1"),
             f"{report}/screen/screen_id: annotation 'segment-1', source 'segment-0'"),
            ("occurrence order", exchange(("occurrences", 0), ("occurrences", 1)),
             f"cut-0/segment.json#/samples: annotation '4 {in_order}', source ([1, 0, 2, 3], 4, 4)"),
            ("lost occurrence", delete(("occurrences", 11)),
             f"cut-2/segment.json#/samples: annotation '3 {in_order}', source ([0, 1, 2], 4, 4)"),
            ("chain start dropped", replace(("starts",), ["sample-0"]),
             "cut-1/segment.json#/samples/0/prev: annotation 'sample-3', source None"),
            ("chain start added", replace(("starts",), ["sample-0", "sample-4", "sample-5"]),
             "cut-1/segment.json#/samples/1/prev: annotation None, source 'sample-4'"),
            ("first occurrence chained", replace(("starts",), ["sample-4"]),
             "occurrences: the first occurrence must start a chain"),
        ])

    def test_pixel_facts_refuse_a_contradicting_bank(self):
        pixel, elements = self.annotation["pixels"][2], self.annotation["pixels"][2]["elements"]
        artifact, frame = f"cut-1/{ARTIFACTS}/{pixel['png']}.png", "cut-1/gui/segmentation.json#/frames/0/elements"
        zero = "0" * 64
        moved, relabelled = deepcopy(elements), deepcopy(elements)
        moved[0][1][0], relabelled[0][0] = 24, "text"
        self.assert_each_refused([
            ("png digest", replace(("pixels", 2, "png"), zero),
             f"cut-1/{ARTIFACTS}/{zero}.png: cannot read (No such file or directory)"),
            ("framehash digest", replace(("pixels", 2, "bgra"), zero),
             f"{artifact}: annotation {zero!r}, source {pixel['bgra']!r}"),
            ("visual state", replace(("pixels", 2, "state"), zero),
             f"{artifact}#state: annotation {zero!r}, source {pixel['state']!r}"),
            ("element bbox", replace(("pixels", 2, "elements", 0, 1, 0), 24),
             f"{frame}: annotation {moved!r}, source {elements!r}"),
            ("element kind", replace(("pixels", 2, "elements", 0, 0), "text"),
             f"{frame}: annotation {relabelled!r}, source {elements!r}"),
            ("element lost", delete(("pixels", 2, "elements", 6)),
             f"{frame}: annotation {elements[:6]!r}, source {elements!r}"),
        ])

    def test_transition_repeat_and_gap_facts_refuse_a_contradicting_bank(self):
        visible, change = "transitions: visible changes: annotation", "cut-1/gui/segmentation.json#/frames/2/change"
        self.assert_each_refused([
            ("transition endpoints", replace(("transitions", 1, 1), 7),
             "transition 1: occurrences 5 and 7 are not consecutive"),
            ("equal-pixel endpoint swap", replace(("transitions", 1, 0), 4),
             "transition 1: occurrences 4 and 6 are not consecutive"),
            ("transition reversed", replace(("transitions", 1, 0), 6),
             "transition 1: occurrences 6 and 6 are out of order"),
            ("transition across equal pixels", insert(("transitions", 1), [2, 3, None]),
             "transition 1: occurrences sample-2 and sample-3 repeat the same pixels"),
            ("transition across the gap", insert(("transitions", 1), [3, 4, None]),
             "transition 1: occurrence sample-4 starts a chain across the gap"),
            ("segments interleaved", exchange(("occurrences", 7), ("occurrences", 8)),
             "transition 2: occurrences 7 and 8 do not join consecutive segments"),
            ("transition lost", delete(("transitions", 3)),
             f"{visible} [[1, 2], [5, 6], [7, 8]], source [[1, 2], [5, 6], [7, 8], [9, 10]]"),
            ("boundary dropped", replace(("transitions", 1, 2), None),
             f"{change}: annotation (False, True), source (True, True)"),
            ("boundary invented", replace(("transitions", 0, 2), "/boundaries/0"),
             "cut-0/gui/segmentation.json#/frames/2/change: annotation (True, True), source (False, True)"),
            ("boundary pointer moved", replace(("transitions", 1, 2), "/boundaries/1"),
             "cut-1/gui/segmentation.json#/boundaries/1: missing coordinate (list index out of range)"),
            ("boundary between segments", replace(("transitions", 2, 2), "/boundaries/0"),
             "transition 2: a native boundary cannot join two segments"),
            ("repeat of changed pixels", replace(("repeat",), [1, 2]),
             "repeat: occurrences 1 and 2 are not an equal-pixel repeat within one segment"),
            ("repeat across the gap", replace(("repeat",), [0, 4]),
             "repeat: occurrences 0 and 4 are not an equal-pixel repeat within one segment"),
            ("gap interval", replace(("gap", "kept_ticks"), 200),
             "gap: kept.tsv rows 3 and 4: annotation 200, source 300"),
            ("gap interval inflated", replace(("gap", "kept_ticks"), 400),
             "gap: kept.tsv rows 3 and 4: annotation 400, source 300"),
            ("sampling interval", replace(("gap", "sample_ticks"), 100),
             "gap: regular kept presentation interval: annotation [100], source [200]"),
            ("sampling interval equal to the gap", replace(("gap", "sample_ticks"), 300),
             "gap: regular kept presentation interval: annotation [300], source [200]"),
            ("framehash gap", replace(("gap", "framehash_pts"), [6, 8]),
             "gap: pixels.framehash rows 3 and 4: annotation [6, 8], source [6, 9]"),
            ("parent gap", replace(("gap", "parent_pts"), [1700, 1800]),
             "parent.tsv lines 8 and 9: annotation [1700, 1800], source [1700, 1900]"),
            ("gap start moved", replace(("gap", "before"), 2),
             "gap: occurrences 2 and 4 are not consecutive"),
            ("gap end moved", replace(("gap", "after"), 3), "gap: the annotated gap is out of order"),
            ("gap widened", replace(("gap", "after"), 5),
             "gap: occurrences 3 and 5 are not consecutive"),
        ])

    def forged(self, change):
        """Copy the bank, apply ``change`` and vouch for every carrier, as a consistent forger would."""
        root = self.copy_bank()
        change(root)
        return root, self.vouched(root, *self.annotation["sources"])

    def test_resealed_source_coordinates_are_refused(self):
        """Every carrier coordinate the annotation names refuses a resealed change.

        Each forgery copies the bank, rewrites carriers and re-pins every manifest,
        so no digest is left stale: the refusal comes from the annotated coordinate.
        """
        report, boundary_report, manifest = f"cut-0/{REPORT}", f"cut-1/{REPORT}", f"cut-0/{MANIFEST}"
        sources, zero = self.annotation["sources"], "0" * 64
        frame, native = f"{report}#/frames/0", f"cut-1/{REPORT}#/boundaries/0"
        pixel = self.annotation["pixels"][0]
        source, element = self.report("cut-0")["frames"][0]["source"], self.report("cut-0")["frames"][0]["elements"][0]
        sealed = digest(canonical(element["record"]))
        provenance = {**source["provenance"], "pts_ms": 1}

        def resealed(relative, change):
            def forge(root):
                reseat(root, relative, change)
                relink(root)
            return forge

        def rewrite(relative, old, new):
            def forge(root):
                substitute(root / relative, old, new)
                relink(root)
            return forge

        def row(fields):
            def forge(root):
                rewrite_framehash(root / "pixels.framehash", lambda index, current: fields if index == REPEAT
                                  else current)
                relink(root)
            return forge

        def kept_row_added(root):
            clock = root / "kept.tsv"
            clock.write_bytes(clock.read_bytes() + b"12 24 3500 1/1000\n")
            relink(root)

        def element_record(field, value):
            """Change one element record field and recompute its digest, as a careful forger would."""
            def change(record):
                item = record["frames"][0]["elements"][0]
                item["record"][field] = value
                item["sha256"] = record["frames"][0]["screen"]["element_sha256"][0] = digest(canonical(item["record"]))
            return change

        def foreign_boundary(record):
            record["boundaries"] = self.report("cut-1")["boundaries"]

        cases = [
            ("kept parent ordinal", rewrite("kept.tsv", b"1 2 1200 1/1000", b"1 4 1200 1/1000"),
             "kept.tsv line 2: annotation (1, 2, 1200, '1/1000'), source (1, 4, 1200, '1/1000')"),
            ("kept row numbering", rewrite("kept.tsv", b"3 6 1600 1/1000", b"9 6 1600 1/1000"),
             "kept.tsv line 4: invalid clock row"),
            ("kept row malformed", rewrite("kept.tsv", b"3 6 1600 1/1000", b"3 6 1600"),
             "kept.tsv line 4: malformed clock row"),
            ("kept row added", kept_row_added, "clock rows: annotation (12, 12), source (13, 12)"),
            ("parent pts", rewrite("parent.tsv", b"2 2 1200 1/1000", b"2 2 1201 1/1000"),
             "parent.tsv line 3: annotation (2, 2, 1200, '1/1000'), source (2, 2, 1201, '1/1000')"),
            ("second parent discontinuity", rewrite("parent.tsv", b"11 11 2200 1/1000", b"11 11 2300 1/1000"),
             "gap: parent clock discontinuity between parent ordinals 6 and 8: "
             "annotation 'exactly one inside the gap', source [7, 10, 11]"),
            ("framehash digest", row(["0", "2", "2", "1", "24576", zero]),
             f"pixels.framehash row {REPEAT}: annotation ({pixel['bgra']!r}, 24576), source ({zero!r}, 24576)"),
            ("framehash presentation", row(["0", "3", "3", "1", "24576", pixel["bgra"]]),
             f"pixels.framehash row {REPEAT}: annotation '2 ticks', source 3"),
            ("framehash stream", row(["1", "2", "2", "1", "24576", pixel["bgra"]]),
             f"pixels.framehash row {REPEAT}: expected one presentation-timestamped stream"),
            ("framehash geometry", rewrite("pixels.framehash", b"#dimensions 0: 96x64", b"#dimensions 0: 96x65"),
             "pixels.framehash#/dimensions: annotation [96, 64], source (96, 65)"),
            ("framehash hash", rewrite("pixels.framehash", b"#hash: SHA256", b"#hash: MD5"),
             "pixels.framehash: not a rawvideo SHA-256 framehash"),
            ("framehash header repeated", rewrite("pixels.framehash", b"#tb 0: 1/10\n", b"#tb 0: 1/10\n#tb 0: 1/10\n"),
             "pixels.framehash: expected one #tb 0: header"),
            ("manifest clock pin", lambda root: reseat(root, manifest, replace(("clock", "kept.tsv"), zero)),
             f"cut-0/{MANIFEST}#/clock/kept.tsv: annotation {sources['kept.tsv']!r}, source {zero!r}"),
            ("manifest inventory", lambda root: reseat(root, manifest, replace(("inventory",), f"af://sha256/{zero}")),
             f"cut-0/{MANIFEST}#/inventory: annotation 'af://sha256/{sources[report]}', "
             f"source 'af://sha256/{zero}'"),
            ("manifest schema", lambda root: reseat(root, manifest, replace(("schema",), "x")),
             f"cut-0/{MANIFEST}#identity: annotation ('vp.live_observe.segment/v1', 'cut-0', 0, "
             "'lointake-synthetic', 0), source ('x', 'cut-0', 0, 'lointake-synthetic', 0)"),
            ("manifest state", lambda root: reseat(root, manifest, replace(("samples", 0, "state"), zero)),
             f"cut-0/{MANIFEST}#/samples/0/state: annotation {pixel['state']!r}, source {zero!r}"),
            ("manifest time base", lambda root: reseat(root, manifest, replace(
                ("samples", 0, "time_base"), {"numerator": 1, "denominator": 500})),
             f"cut-0/{MANIFEST}#/samples/0/time_base: annotation '1/1000', "
             "source {'denominator': 500, 'numerator': 1}"),
            ("manifest witness", lambda root: reseat(root, manifest, replace(("samples", 0, "witness", "frame"), 1)),
             f"cut-0/{MANIFEST}#/samples/0/witness: annotation {{'segment': 'cut-0', 'frame': 0}}, "
             "source {'frame': 1, 'segment': 'cut-0'}"),
            ("report schema", resealed(report, replace(("schema",), "rea.segmentation/v2")),
             f"{report}#/schema: annotation 'rea.segmentation/v1', source 'rea.segmentation/v2'"),
            ("ocr observation text", resealed(report, replace(("ocr", "observations", 0, "text"), "x")),
             f"{report}#/ocr/observations/0: annotation (None, 'tessdata_absent'), source ('x', 'tessdata_absent')"),
            ("screen id", resealed(report, replace(("frames", 0, "screen", "screen_id"), "segment-9")),
             f"{frame}/screen/screen_id: annotation 'segment-0', source 'segment-9'"),
            ("screen provenance", resealed(report, replace(("frames", 0, "screen", "provenance", "frame_index"), 1)),
             f"{frame}/screen/provenance/frame_index: annotation 0, source 1"),
            ("degraded reasons", resealed(report, replace(("frames", 0, "screen", "degraded_reasons"),
                                                          [TESSDATA_ABSENT])),
             f"{frame}/screen/degraded_reasons: annotation ['privacy_mask', 'tessdata_absent'], "
             "source ['tessdata_absent']"),
            ("screen element list", resealed(report, delete(("frames", 0, "screen", "element_sha256", 7))),
             f"{frame}/screen/element_sha256: annotation 8, source 7"),
            ("screen element digest", resealed(report, replace(("frames", 0, "screen", "element_sha256", 0), zero)),
             f"{frame}/elements/0/sha256: annotation {sealed!r}, source ({zero!r}, {sealed!r})"),
            ("element digest", resealed(report, replace(("frames", 0, "elements", 0, "sha256"), zero)),
             f"{frame}/elements/0/sha256: annotation {sealed!r}, source ({sealed!r}, {zero!r})"),
            ("element text", resealed(report, element_record("text", "x")),
             f"{frame}/elements/0/ocr: annotation ('tessdata_absent', None), source ('tessdata_absent', 'x')"),
            ("element provenance", resealed(report, element_record("provenance", provenance)),
             f"{frame}/elements/0/record/provenance/pts_ms: annotation {source['provenance']['pts_ms']!r}, source 1"),
            ("source occurrence", resealed(report, replace(("frames", 0, "source", "occurrence"), 1)),
             f"{frame}/source: annotation ({pixel['png']!r}, 'af://sha256/{pixel['png']}', 0), "
             f"source ({pixel['png']!r}, 'af://sha256/{pixel['png']}', 1)"),
            ("source provenance", resealed(report, replace(("frames", 0, "source", "provenance", "frame_index"), 1)),
             f"{frame}/source/provenance/frame_index: annotation 0, source 1"),
            ("endpoint null for an integer", resealed(boundary_report, replace(("boundaries", 0, "before", "duplicate_of"), None)),
             f"{native}/before/duplicate_of: annotation 0, source None"),
            ("endpoint integer for a null", resealed(boundary_report, replace(("boundaries", 0, "after", "duplicate_of"), 0)),
             f"{native}/after/duplicate_of: annotation None, source 0"),
            ("endpoint integer for a boolean", resealed(boundary_report, replace(("boundaries", 0, "before", "keyframe"), 1)),
             f"{native}/before/keyframe: annotation True, source 1"),
            ("endpoint member absent", resealed(boundary_report, delete(("boundaries", 0, "before", "pts_ticks"))),
             f"{native}/before/pts_ticks: annotation 200, source 'absent member'"),
            ("endpoint member unexpected", resealed(boundary_report, replace(("boundaries", 0, "before", "spare"), 1)),
             f"{native}/before/spare: annotation 'absent member', source 1"),
            ("source rgb digest", resealed(report, replace(("frames", 0, "source", "rgb_sha256"), zero)),
             f"{frame}/source/rgb_sha256: annotation {source['rgb_sha256']!r}, source {zero!r}"),
            ("repeat claim", resealed(report, replace(("frames", REPEAT, "source", "duplicate_of"), None)),
             f"{report}#/frames/{REPEAT}/source/duplicate_of: annotation 0, source None"),
            ("repeat adjacency", resealed(report, replace(("frames", REPEAT, "change", "exact_adjacent_recurrence"),
                                                          False)),
             f"{report}#/frames/{REPEAT}/change/exact_adjacent_recurrence: annotation True, source False"),
            ("repeat predecessor", resealed(report, replace(("frames", REPEAT, "change", "exact_prior_occurrence"), 2)),
             f"{report}#/frames/{REPEAT}/change/exact_prior_occurrence: annotation 0, source 2"),
            ("repeat changed pixels", resealed(report, replace(("frames", REPEAT, "change", "changed_pixels"), 5)),
             f"{report}#/frames/{REPEAT}/change/changed_pixels: annotation 0, source 5"),
            ("native trigger", resealed(boundary_report, replace(("boundaries", 0, "transition", "trigger"), "click")),
             f"{native}/transition/trigger: annotation None, source 'click'"),
            ("native action refs", resealed(boundary_report, replace(("boundaries", 0, "transition", "action_refs"),
                                                                     ["act-1"])),
             f"{native}/transition/action_refs: annotation [], source ['act-1']"),
            ("boundary screens", resealed(boundary_report, replace(("boundaries", 0, "transition", "to_screen"),
                                                                   "segment-0")),
             f"{native}/transition: annotation ('segment-0', 'segment-1'), source ('segment-0', 'segment-0')"),
            ("boundary frame", resealed(boundary_report, replace(
                ("boundaries", 0, "transition", "before", "frame_index"), 0)),
             f"{native}/transition/before/frame_index: annotation 1, source 0"),
            ("boundary evidence", resealed(boundary_report, replace(("boundaries", 0, "evidence", "boundary"), False)),
             f"{native}/evidence/boundary: annotation True, source False"),
            ("boundary pixels", resealed(boundary_report, replace(("boundaries", 0, "before", "png_sha256"), zero)),
             f"{native}/before/png_sha256: annotation {self.annotation['pixels'][2]['png']!r}, source {zero!r}"),
            ("boundary not a record", resealed(boundary_report, replace(("boundaries",), ["not a record"])),
             f"{native}: not a boundary record"),
            ("unannotated boundary", resealed(report, foreign_boundary),
             f"{report}#/boundaries/0: native boundary is not annotated"),
            ("segment start change", resealed(f"cut-2/{REPORT}", replace(("frames", 0, "change"),
                                                                         {"boundary": False})),
             f"cut-2/{REPORT}#/frames/0/change: annotation None, source {{'boundary': False}}"),
        ]
        for name, change, message in cases:
            with self.subTest(forgery=name):
                bank, vouched = self.forged(change)
                self.refused(bank, message, vouched)

    def test_resealed_report_timestamp_is_refused(self):
        """A sealed report that moves an equal-pixel occurrence keeps every PNG and every pixel digest.

        The report is repinned and every manifest rebound, so no digest is stale.
        Only the annotated occurrence PTS less the first PTS of its segment, in the
        rational time base, refuses: the sealed frame's ``pts_ticks`` and rational
        ``pts`` must both name that cut-local timestamp.
        """
        base = self.annotation["time_base"]
        tick = Fraction(base["numerator"], base["denominator"])
        for ordinal, cut in enumerate(CUTS):
            first, repeated = self.annotation["occurrences"][FRAMES_PER_CUT * ordinal:FRAMES_PER_CUT * ordinal + 2]
            earlier = self.report(cut)["frames"][FIRST]["source"]
            first_coordinate = f"{cut}/{REPORT}#/frames/{FIRST}/source"
            coordinate, local = f"{cut}/{REPORT}#/frames/{REPEAT}/source", repeated[4] - first[4]
            moved = f"{coordinate}/pts_ticks: annotation {local}, source {earlier['pts_ticks']}"
            cases = [
                ("report ticks and rational", restamp(REPEAT, ("pts_ticks", "pts")), moved),
                ("report ticks", restamp(REPEAT, ("pts_ticks",)), moved),
                ("report rational", restamp(REPEAT, ("pts",)),
                 f"{coordinate}/pts: annotation {spelled(local * tick)!r}, source {earlier['pts']!r}"),
                ("report ticks not an integer", stamp(REPEAT, pts_ticks=float(local)),
                 f"{coordinate}/pts_ticks: annotation {local}, source {local}.0"),
                ("report first ticks boolean", stamp(FIRST, pts_ticks=False),
                 f"{first_coordinate}/pts_ticks: annotation 0, source False"),
                ("report rational without denominator", stamp(REPEAT, pts={"numerator": 1}),
                 "pts: {'numerator': 1} is not a rational timestamp"),
                ("report rational zero denominator", stamp(REPEAT, pts={"numerator": 1, "denominator": 0}),
                 "pts: {'denominator': 0, 'numerator': 1} is not a rational timestamp"),
                ("report rational not integer", stamp(REPEAT, pts={"numerator": 200, "denominator": 1000.0}),
                 "pts: {'denominator': 1000.0, 'numerator': 200} is not a rational timestamp"),
            ]
            for name, change, message in cases:
                with self.subTest(cut=cut, forgery=name):
                    def forge(root):
                        reseat(root, f"{cut}/{REPORT}", change)
                        relink(root)
                    bank, vouched = self.forged(forge)
                    self.assertEqual(pixel_witnesses(bank), pixel_witnesses(BANK))
                    self.refused(bank, message, vouched)
            with self.subTest(cut=cut, forgery="equal rational, other spelling"):
                def forge(root):
                    reseat(root, f"{cut}/{REPORT}", stamp(REPEAT, pts={
                        "numerator": 2 * local * tick.numerator, "denominator": 2 * tick.denominator}))
                    relink(root)
                bank, vouched = self.forged(forge)
                self.assertEqual(reopen(bank, self.annotation, vouched), self.timeline)

    def test_malformed_artifacts_are_refused(self):
        """The decoder refuses before any pixel can stand in for an annotated frame."""
        signature = b"\x89PNG\r\n\x1a\n"
        cases = [
            ("not a PNG", b"not a png", "not a PNG"),
            ("no IHDR", signature + png_chunk(b"IEND", b""), "malformed PNG chunks"),
            ("truncated header", signature + b"\x00\x00\x00", "truncated chunk header"),
            ("truncated body", signature + struct.pack(">I", 100) + b"IHDR" + b"\0\0\0\0",
             "truncated b'IHDR' chunk"),
            ("grayscale", png_bytes(96, 64, header=(8, 0, 0)),
             "#IHDR: annotation '8-bit RGB, not interlaced', source (8, 0, 0)"),
            ("interlaced", png_bytes(96, 64, header=(8, 2, 1)),
             "#IHDR: annotation '8-bit RGB, not interlaced', source (8, 2, 1)"),
            ("short raster", png_bytes(96, 64, rows=3), "#IDAT: raster disagrees with IHDR"),
            ("unknown filter", png_bytes(96, 64, filter_type=5), "#IDAT: unknown scanline filter 5"),
            ("not zlib", png_bytes(96, 64, idat=b"not zlib"), "#IDAT: not a zlib stream"),
            ("other geometry", png_bytes(2, 2), "#IHDR: annotation [96, 64], source (2, 2)"),
        ]
        for name, data, reason in cases:
            with self.subTest(artifact=name):
                png = digest(data)
                bank = self.copy_bank()
                (bank / "cut-0" / ARTIFACTS / f"{png}.png").write_bytes(data)
                annotation = self.altered(replace(("pixels", 0, "png"), png))
                artifact = f"cut-0/{ARTIFACTS}/{png}.png"
                self.refused(bank, artifact + (reason if reason.startswith("#") else f": {reason}"),
                             annotation=annotation)
