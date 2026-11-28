#!/usr/bin/env python3
"""Submit a command in a packaged ARM64 MicroVM through a Vision desktop job."""

import argparse
import csv
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import time


class SmokeRefused(RuntimeError):
    """The pixels do not establish a safe target or successful completion."""


def button_mark(frame, label, read_label=lambda mark: mark.get("ocr_text")):
    words = label.lower().split()
    matches = [
        mark["id"]
        for mark in frame["marks"]
        if mark["kind"] == "button"
        and re.findall(r"[a-z]+", (read_label(mark) or "").lower()) == words
    ]
    if len(matches) != 1:
        raise SmokeRefused(f"expected exactly one visible {label} button")
    return matches[0]


def button_labels(frame, evidence):
    # Small desktop controls can be below Vision's OCR scale. Read their
    # interiors as single lines from the same frame and keep mark identities.
    from PIL import Image, ImageOps

    labels = {}
    with Image.open(frame["frame"]) as image:
        for mark in frame["marks"]:
            if mark["kind"] != "button" or not (60 <= mark["w"] <= 220 and 24 <= mark["h"] <= 60):
                continue
            x, y, w, h = (mark[field] for field in ("x", "y", "w", "h"))
            crop = image.crop((x + 4, y + 4, x + w - 4, y + h - 4)).convert("L")
            if crop.getpixel((1, 1)) < 128:
                crop = ImageOps.invert(crop)
            crop = ImageOps.autocontrast(crop).resize((crop.width * 3, crop.height * 3))
            buffer = io.BytesIO()
            crop.save(buffer, format="PNG")
            result = subprocess.run(
                ["tesseract", "stdin", "stdout", "--psm", "7"], input=buffer.getvalue(),
                capture_output=True, timeout=10, check=True,
            )
            labels[mark["id"]] = result.stdout.decode().strip()
    evidence.write_text(json.dumps(labels))
    return labels


def completed_output(tsv, expected):
    words = [
        (int(row["left"]), int(row["top"]), row["text"])
        for row in csv.DictReader(io.StringIO(tsv), delimiter="\t")
        if row["level"] == "5" and row["text"]
    ]
    for left, top, word in words:
        if word.strip("‘’'").lower() != "standard":
            continue
        panel = [(x, y, text) for x, y, text in words if x >= left]

        def line(y, tolerance=6):
            return " ".join(text for x, _, text in sorted(
                entry for entry in panel if abs(entry[1] - y) <= tolerance
            ))

        if not re.match(r"^[‘’']?Standard output\b", line(top), re.I):
            continue
        error = next((y for x, y, text in panel
                      if x <= left + 4 and y > top
                      and text.strip("‘’'").lower() == "standard"
                      and re.match(r"^[‘’']?Standard (?:error|[^A-Za-z]?rror)\b", line(y), re.I)), None)
        if error is None or not any(
            top < y < error and text == expected for _, y, text in panel
        ):
            continue
        if any(
            re.search(r"\bExit:?\s+0\b.*\bOutput complete\b", line(y, 17), re.I)
            for x, y, text in panel if x <= left + 4 and y > error and text.rstrip(":") == "Job"
        ):
            return True
    return False


def submit(observe, click, reveal, expected, polls=12,
           select=lambda frame: button_mark(frame, "Run command")):
    before, tsv = observe()
    if completed_output(tsv, expected):
        raise SmokeRefused("expected output was already present before submission")
    click(select(before))
    reveal()
    for _ in range(polls):
        frame, tsv = observe()
        if (frame["frame_sha256"] != before["frame_sha256"]
                and completed_output(tsv, expected)):
            return frame["frame_sha256"]
    raise SmokeRefused("no fresh guest output with exit 0 and complete job output")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vision", required=True, type=Path)
    parser.add_argument("--job", required=True)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--step", required=True)
    parser.add_argument("--stdout", default="aarch64")
    args = parser.parse_args()
    args.evidence.mkdir(exist_ok=True)
    observation = 0

    def vision(verb, *flags):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(args.vision), verb, "--job", args.job, *flags],
            text=True, capture_output=True, timeout=20,
        )

    def observe():
        nonlocal observation
        if observation:
            time.sleep(.3)
        result = vision("look")
        stem = args.evidence / f"{args.step}-frame-{observation:02d}"
        stem.with_suffix(".json").write_text(result.stdout)
        result.check_returncode()
        frame = json.loads(result.stdout)
        ocr = subprocess.run(
            ["tesseract", frame["frame"], "stdout", "--psm", "11", "tsv"],
            text=True, capture_output=True, timeout=10, check=True,
        )
        stem.with_suffix(".tsv").write_text(ocr.stdout)
        observation += 1
        return frame, ocr.stdout

    def act(name, *flags, accepted=(0,)):
        result = vision("act", "--step", f"{args.step}-{name}", *flags)
        (args.evidence / f"{args.step}-{name}.json").write_text(result.stdout)
        if result.returncode not in accepted:
            result.check_returncode()

    def select(frame):
        labels = button_labels(frame, args.evidence / f"{args.step}-button-labels.json")
        return button_mark(frame, "Run command", lambda mark: labels.get(mark["id"]))

    try:
        digest = submit(
            observe,
            lambda mark: act("run", "--click", str(mark)),
            # The transcript can already fit on screen with some window sizes.
            lambda: act("reveal", "--key", "End", accepted=(0, 3)),
            args.stdout,
            select=select,
        )
    except (SmokeRefused, OSError, ValueError, KeyError, ImportError, subprocess.SubprocessError) as error:
        print(json.dumps({
            "reason": str(error), "retry_after": None,
            "next_command": f"vision look --job {args.job}",
        }), file=sys.stderr)
        return 1
    print(json.dumps({"stdout": args.stdout, "exit": 0, "frame_sha256": digest}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
