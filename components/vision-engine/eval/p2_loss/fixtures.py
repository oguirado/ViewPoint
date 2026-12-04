"""Generate the P2 roster and its input truth without importing the detectors."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import random
import sys

import numpy as np

from visioncore import canon

WIDTH = HEIGHT = 512
TRAINEDDATA = b"synthetic readiness marker\n"


@dataclass(frozen=True)
class OCR:
    rows: int
    words: tuple
    bands: int


@dataclass(frozen=True)
class Fixture:
    name: str
    frame: Path
    marks: tuple = ()
    previous: Path | None = None
    regions: tuple = ()
    measure_marks: bool = True
    ocr: OCR | None = None

    def raw(self, previous=False):
        path = self.previous if previous else self.frame
        return dict(path=str(path), width=WIDTH, height=HEIGHT)

    def digest(self, seed, block):
        return canon.sha256_obj({
            "seed": seed, "block": block, "fixture": self.name,
            "frame": sha256(self.frame.read_bytes()).hexdigest(),
            "previous": sha256(self.previous.read_bytes()).hexdigest() if self.previous else None,
            "marks": self.measure_marks,
            "tsv": sha256((self.frame.parent / self.name / "input.tsv").read_bytes()).hexdigest()
            if self.ocr else None,
        })


def rgb(path):
    return np.frombuffer(path.read_bytes(), dtype=np.uint8).reshape(HEIGHT, WIDTH, 3)


def _outline(frame, box):
    x, y, w, h = box
    frame[y:y+2, x:x+w] = 220
    frame[y+h-2:y+h, x:x+w] = 220
    frame[y:y+h, x:x+2] = 220
    frame[y:y+h, x+w-2:x+w] = 220


def _write_frame(root, name, frame):
    path = root / (name + ".rgb")
    path.write_bytes(frame.tobytes())
    return path


def make_roster(root, seed, block):
    rng = random.Random(f"{seed}/{block}")
    blank = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    blank_path = _write_frame(root, "blank", blank)
    roster = [Fixture("empty_marks", blank_path)]
    for name, count in (("dense_marks", 64), ("sparse_marks", 7), ("exact_marks", 24)):
        frame = blank.copy()
        slots = sorted(rng.sample(range(64), count))
        dx, dy = rng.randrange(8), rng.randrange(8)
        marks = tuple((18 + dx + 54 * (i % 8), 18 + dy + 52 * (i // 8), 28, 20)
                      for i in slots)
        for box in marks:
            _outline(frame, box)
        roster.append(Fixture(name, _write_frame(root, name, frame), marks=marks))

    rectangles = [(16 + 80 * col, 16 + 80 * row, 8, 8)
                  for row in range(5) for col in range(5)]
    # Dense then sparse share an artifact directory to measure leftovers.
    roster.append(Fixture("unchanged_diff", blank_path, previous=blank_path, measure_marks=False))
    for name, count in (("dense_regions", 25), ("sparse_regions", 2),
                        ("exact_regions", 16), ("exact_crops", 8)):
        frame = blank.copy()
        regions = tuple(sorted(rng.sample(rectangles, count)))
        for x, y, w, h in regions:
            frame[y:y+h, x:x+w] = 180 + rectangles.index((x, y, w, h))
        roster.append(Fixture(name, _write_frame(root, name, frame), previous=blank_path,
                              regions=regions, measure_marks=False))

    # A tile-aligned outline creates both a known mark and a known 2x2 tile region.
    frame = blank.copy()
    x, y = 16 * rng.randrange(3, 25), 16 * rng.randrange(3, 25)
    box = (x, y, 28, 20)
    _outline(frame, box)
    roster.append(Fixture("combined", _write_frame(root, "combined", frame), marks=(box,),
                          previous=blank_path, regions=(box,)))

    for name, rows, words, bands in (
        ("ocr_under", 3, ((3, "sample"),), 3),
        ("ocr_exact", 4096, ((4096, "x" * 64),), 8),
        ("ocr_over_utf8", 4099, ((4096, "x" * 63 + "é"), (4097, "alpha"),
                                 (4098, "beta"), (4099, "gamma")), 11),
        ("ocr_over_escape", 4097, ((4096, "x" * 63 + "|"), (4097, "delta")), 9),
        ("ocr_joined", 2, ((1, "x" * 32), (2, "y" * 32)), 3),
    ):
        frame = blank.copy()
        x, y = 40 + rng.randrange(8), 36 + rng.randrange(8)
        box = (x, y, 108, 104)
        _outline(frame, box)
        for band in range(bands):
            start = y + 8 + band * 7
            frame[start:start+3, x+12:x+91:3] = 220
        path = _write_frame(root, name, frame)
        ocr = OCR(rows, words, bands)
        roster.append(Fixture(name, path, marks=(box,), ocr=ocr))
        _write_tsv(root / name, ocr, x + 5, y + 5)
    return roster


def _write_tsv(directory, ocr, x, y):
    directory.mkdir()
    (directory / "eng.traineddata").write_bytes(TRAINEDDATA)
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    metadata = "1\t1\t0\t0\t0\t0\t0\t0\t512\t512\t-1\t\n"
    words = dict(ocr.words)
    with (directory / "input.tsv").open("w", encoding="utf-8") as stream:
        stream.write(header + "\n\n")
        for index in range(1, ocr.rows + 1):
            if index in words:
                stream.write(f"5\t1\t1\t1\t1\t{index}\t{x}\t{y}\t3\t3\t90\t{words[index]}\n")
            else:
                stream.write(metadata)


def fake_tesseract(root):
    """Provide guaranteed TSV inputs through the real OCR subprocess boundary."""
    path = root / "tesseract"
    path.write_text(f"#!{sys.executable}\n" + """import pathlib
import sys
if "--list-langs" in sys.argv:
    print("List of available languages (1):")
    print("eng")
else:
    sys.stdin.buffer.read()
    sys.stdout.buffer.write((pathlib.Path(sys.argv[sys.argv.index(
        "--tessdata-dir") + 1]) / "input.tsv").read_bytes())
""", encoding="utf-8")
    path.chmod(0o700)
    return path
