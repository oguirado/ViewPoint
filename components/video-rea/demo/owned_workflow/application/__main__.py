# SPDX-License-Identifier: AGPL-3.0-only
"""Render one BGRA frame at startup and after each input byte."""

import sys

from PIL import Image, ImageDraw, __version__


LABEL = "Owned workflow"
RENDERER_VERSION = "10.2.0"
SIZE = (160, 96)

# Fixture declarations for the verifier’s independent package readback.
ACTIONS = {
    ("Start", "1"): "Details",
    ("Start", "2"): "Options",
    ("Details", "b"): "Start",
    ("Options", "b"): "Start",
}

PANELS = {
    "Start": ("#173b5c", "[1] Details   [2] Options"),
    "Details": ("#235741", "Details panel   [b] Back"),
    "Options": ("#6c3551", "Options panel   [b] Back"),
}


def render(panel):
    color, hint = PANELS[panel]
    image = Image.new("RGBA", SIZE, color)
    draw = ImageDraw.Draw(image)
    draw.rectangle((7, 8, 152, 32), fill="#14242c")
    draw.text((13, 13), LABEL, fill="white")
    draw.rectangle((7, 39, 152, 85), fill="#eaf0f3")
    draw.text((13, 44), panel, fill="#14242c")
    draw.text((13, 64), hint, fill="#14242c")
    sys.stdout.buffer.write(image.tobytes("raw", "BGRA"))
    sys.stdout.buffer.flush()


def main():
    if __version__ != RENDERER_VERSION:
        raise SystemExit("Pillow renderer version mismatch")
    panel = "Start"
    render(panel)
    while key := sys.stdin.buffer.read(1):
        command = key.decode("ascii")
        if command != ".":
            if (panel, command) not in ACTIONS:
                raise SystemExit("input is undefined for this panel")
            panel = ACTIONS[panel, command]
        render(panel)


if __name__ == "__main__":
    main()
