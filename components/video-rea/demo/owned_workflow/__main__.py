# SPDX-License-Identifier: AGPL-3.0-only
"""Run the offline owned workflow fixture."""

import argparse
from pathlib import Path

from segment.fixture_scope import LIVE_PARKED
from source.records import canonical


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="fresh evidence directory")
    parser.add_argument("--custody", type=Path, help="fresh private verifier directory")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)
    if args.live:
        parser.exit(3, f"owned workflow refused: {LIVE_PARKED}\n")
    if args.out is None or args.custody is None:
        parser.error("--out and --custody are required")

    from .verifier import exercise

    try:
        receipt = exercise(args.out, args.custody)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"owned workflow refused: {error}\n")
    print(canonical(receipt).decode("utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
