# SPDX-License-Identifier: AGPL-3.0-only
"""Run the optional temporal screen after Studio's final encode or mux."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys


def require_scope():
    groups = Path("/proc/self/cgroup").read_text().splitlines()
    group, = (row[3:] for row in groups if row.startswith("0::"))
    cgroup = Path("/sys/fs/cgroup") / group.lstrip("/")
    expected = {"memory.high": 6 << 30, "memory.max": 8 << 30, "memory.swap.max": 0}
    scoped = any(path.name.endswith(".scope") and all(
        (path / key).is_file() and (path / key).read_text().strip() == str(value)
        for key, value in expected.items()) for path in (cgroup, *cgroup.parents))
    available, = (int(row.split()[1]) for row in Path("/proc/meminfo").read_text().splitlines()
                  if row.startswith("MemAvailable:"))
    if (not scoped or os.sched_getaffinity(0) != set(range(16)) or available < 20 << 20
            or "DISPLAY" in os.environ or "WAYLAND_DISPLAY" in os.environ):
        raise ValueError("the temporal screen requires the scoped headless CPU profile")


def load_envelope(path, expected, screen):
    raw = screen.nonblind_path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("calibration envelope digest mismatch")
    envelope = json.loads(raw)
    config, controls_sha = screen.read_controls()
    if (envelope["schema"] != "viewpoint.temporal-envelope/v1" or envelope["controls_sha256"] != controls_sha
            or envelope["policy"] != config["policy"] or envelope["replays"] != config["calibration"]
            or envelope["toolchain"] != screen.toolchain() or set(envelope["metrics"]) != set(screen.METRICS)):
        raise ValueError("stale calibration envelope")
    for row in envelope["metrics"].values():
        peaks, spreads = row["peak_by_replay_rgb8"], row["peak_pairwise_spread_rgb8"]
        n = len(envelope["replays"])
        if (n < 3 or len(peaks) != n or len(spreads) != math.comb(n, 2)
                or not all(math.isfinite(value) and value >= 0 for value in [*peaks, *spreads])
                or row["limit_rgb8"] != max(peaks) + max(spreads) * config["policy"]["envelope_spread_weight"]
                + config["policy"]["envelope_padding_rgb8"]):
            raise ValueError("calibration limit does not resolve to the A/A envelope")
    return envelope


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("--movie-sha256", required=True)
    parser.add_argument("--envelope", type=Path, required=True)
    parser.add_argument("--envelope-sha256", required=True)
    parser.add_argument("--out", type=Path, required=True, help="new JSON report")
    parser.add_argument("--cut-frame", type=int, action="append", default=[], help="known cut, zero-based decode index")
    parser.add_argument("--contact", type=int, nargs=5, action="append", default=[],
                        metavar=("FRAME", "X0", "Y0", "X1", "Y1"), help="protected contact in decoded pixels")
    args = parser.parse_args(argv)
    try:
        require_scope()
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "temporal"))
        import adapter as screen

        if args.out.suffix != ".json" or args.out.exists() or args.out.is_symlink():
            raise ValueError("expected a new JSON report path")
        contacts = {row[0]: row[1:] for row in args.contact}
        if len(contacts) != len(args.contact):
            raise ValueError("duplicate contact frame")
        envelope = load_envelope(args.envelope, args.envelope_sha256, screen)
        report = screen.screen_file(args.movie, args.movie_sha256, envelope, args.cut_frame, contacts)
        report["envelope_sha256"] = args.envelope_sha256
        screen.write_json(args.out, report, exclusive=True)
    except (OSError, ImportError, ValueError, TypeError, RuntimeError, EOFError, KeyError) as exc:
        print(f"Temporal screen failed: {exc}", file=sys.stderr)
        return 2
    print(report["status"])
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
