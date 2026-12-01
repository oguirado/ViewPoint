"""Print the fixture replay or a refusal as JSON."""

import argparse
import json
from pathlib import Path

from . import refusal, replay


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    request = parser.add_mutually_exclusive_group()
    request.add_argument("--live", action="store_true")
    request.add_argument("--scale", action="store_true")
    parser.add_argument("--evidence-root", type=Path)
    parser.add_argument("--medicion-results", type=Path)
    args = parser.parse_args(argv)
    if args.live or args.scale:
        print(json.dumps(refusal("live" if args.live else "scale"), sort_keys=True, ensure_ascii=False))
        return 3
    roots = {key: value for key, value in vars(args).items()
             if key in {"evidence_root", "medicion_results"} and value is not None}
    try:
        report = replay(**roots)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"fixture replay failed: {exc}\n")
    print(json.dumps(report, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
