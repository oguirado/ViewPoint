# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen the retained parent clock and verify its W1 pixel witnesses."""

from dataclasses import dataclass
from fractions import Fraction

from source.records import digest
from source.timeline import read_regular

from .inputs import HEX, MAX_BYTES, require
from .recording_policy import CLOCK_FILES


def pinned(path, sha256):
    require(isinstance(sha256, str) and HEX.fullmatch(sha256), f"missing digest pin for {path.name}")
    data = read_regular(path, MAX_BYTES)
    require(digest(data) == sha256, f"digest mismatch for {path.name}")
    return data


def coordinate(pts, base):
    return pts * Fraction(base["numerator"], base["denominator"])


def clock_rows(data):
    rows = []
    for line in data.decode("ascii").splitlines():
        number, parent, pts, base = line.split()
        number, parent, pts = int(number), int(parent), int(pts)
        numerator, denominator = map(int, base.split("/"))
        require(number == len(rows) and parent >= 0 and min(numerator, denominator) > 0,
                "invalid retained clock row")
        rows.append((parent, pts, {"numerator": numerator, "denominator": denominator}))
    require(rows, "empty retained clock")
    return rows


@dataclass(frozen=True)
class ParentClock:
    kept: list
    parents: list
    pixels: list
    size: tuple

    @classmethod
    def reopen(cls, root, pins):
        require(isinstance(pins, dict) and pins.keys() == set(CLOCK_FILES), "missing parent clock pins")
        return cls.from_bytes(*(pinned(root / name, pins[name]) for name in CLOCK_FILES))

    @classmethod
    def from_bytes(cls, parent_bytes, kept_bytes, pixel_bytes):
        parent, kept = clock_rows(parent_bytes), clock_rows(kept_bytes)
        require(
            all(row[0] == i for i, row in enumerate(parent)) and
            all(coordinate(*a[1:]) <= coordinate(*b[1:]) for a, b in zip(parent, parent[1:])),
            "invalid parent presentation order",
        )
        parents = [row[0] for row in kept]
        require(
            all(a < b for a, b in zip(parents, parents[1:])) and parents[-1] < len(parent)
            and all(parent[row[0]] == row for row in kept),
            "kept clock disagrees with original PTS",
        )
        lines = pixel_bytes.decode("ascii").splitlines()
        require(lines.count("#hash: SHA256") == 1 and lines.count("#codec_id 0: rawvideo") == 1,
                "invalid retained framehash header")
        sizes = [line.removeprefix("#dimensions 0: ") for line in lines if line.startswith("#dimensions ")]
        bases = [line.removeprefix("#tb 0: ") for line in lines if line.startswith("#tb ")]
        require(len(sizes) == len(bases) == 1, "missing retained pixel geometry or time base")
        width, height = map(int, sizes[0].split("x"))
        base = Fraction(bases[0])
        require(min(width, height) > 0 and base > 0, "invalid retained pixel geometry or time base")
        data_rows = [line for line in lines if line and not line.startswith("#")]
        require(len(data_rows) == len(kept), "retained pixel and clock counts disagree")
        pixels = []
        origin = coordinate(*kept[0][1:])
        for row, line in zip(kept, data_rows, strict=True):
            stream, dts, pts, _, size, sha256 = (field.strip() for field in line.split(","))
            require(stream == "0" and int(dts) == int(pts) and int(size) == width * height * 4
                    and HEX.fullmatch(sha256), "invalid retained BGRA witness")
            require(int(pts) * base == coordinate(*row[1:]) - origin,
                    "retained pixel clock disagrees with original PTS")
            pixels.append(sha256)
        return cls(kept, parents, pixels, (width, height))

    def cut_pixels(self, recording, first, stop):
        """Yield verified W1 frames and BGRA digests in retained clock order."""
        require((recording.width, recording.height) == self.size, "W1 source identity mismatch")
        require(0 <= first < stop <= len(self.kept) and len(recording.occurrences) == stop - first,
                "cut exceeds retained clock")
        original_start = coordinate(*self.kept[first][1:])
        local_start = coordinate(recording.clock["start_pts"], recording.time_base)
        for position, (rgb, frame) in enumerate(recording, first):
            require(coordinate(frame["pts_ticks"], recording.time_base) - local_start ==
                    coordinate(*self.kept[position][1:]) - original_start,
                    "W1 PTS disagrees with retained clock")
            pixels = pixel_digest(rgb)
            require(pixels == self.pixels[position], "retained pixel witness mismatch")
            yield rgb, frame, pixels


def pixel_digest(rgb):
    raw = rgb.tobytes()
    bgra = bytearray(b"\xff" * (len(raw) // 3 * 4))
    bgra[0::4] = raw[2::3]
    bgra[1::4] = raw[1::3]
    bgra[2::4] = raw[0::3]
    return digest(bgra)
