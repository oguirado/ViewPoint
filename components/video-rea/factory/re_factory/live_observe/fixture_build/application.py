# SPDX-License-Identifier: AGPL-3.0-only
"""Interactive workflow reconstructed from the admitted fixture specification."""

import sys

from font import MASKS
from model import CANVAS, INITIAL, PANELS, TRANSITIONS, UNKNOWN_BEHAVIOR


def bgra(rgb):
    red, green, blue = rgb
    return bytes((blue, green, red, 255))


def rectangle(frame, stride, region):
    x, y, width, height = region["bbox"]
    row = bgra(region["fill_rgb"]) * width
    for line in range(y, y + height):
        offset = (line * stride + x) * 4
        frame[offset:offset + len(row)] = row


def text(frame, stride, item):
    mask = MASKS[item["value"]]
    x, y = item["origin"]
    left, top = mask["offset"]
    color = bgra(item["fill_rgb"])
    for line, row in enumerate(mask["rows"], y + top):
        start = (line * stride + x + left) * 4
        for column, opacity in enumerate(bytes.fromhex(row)):
            if opacity == 0:
                continue
            offset = start + column * 4
            for channel in range(3):
                under = frame[offset + channel]
                over = color[channel]
                frame[offset + channel] = (under * (255 - opacity) + over * opacity + 127) // 255


def render(state):
    panel = PANELS[state]
    width, height = CANVAS
    frame = bytearray(bgra(panel["background_rgb"]) * (width * height))
    for region in panel["regions"]:
        rectangle(frame, width, region)
        for item in region["text"]:
            text(frame, width, item)
    sys.stdout.buffer.write(frame)
    sys.stdout.buffer.flush()


def main():
    options = sys.argv[1:]
    if options == ["--live"]:
        print("LIVE_EXECUTION_PARKED: live admission AUSENTE", file=sys.stderr)
        return 3
    if options == ["--describe"]:
        print(f"Canvas: {CANVAS[0]} x {CANVAS[1]} BGRA")
        print("Initial panel:", INITIAL)
        for (source, action), target in TRANSITIONS.items():
            print(source, action.decode("ascii"), "->", target)
        for unknown in UNKNOWN_BEHAVIOR:
            print("Unresolved:", unknown)
        return 0
    if options:
        print("unsupported option", file=sys.stderr)
        return 2

    state = INITIAL
    render(state)
    while action := sys.stdin.buffer.read(1):
        if action != b".":
            destination = TRANSITIONS.get((state, action))
            if destination is None:
                print("UNRESOLVED_ACTION", file=sys.stderr)
                return 3
            state = destination
        # The observation control emits the current layout without taking a transition.
        render(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
