# SPDX-License-Identifier: AGPL-3.0-only
"""Run, reopen or rebuild the offline owned-workflow differential."""

import argparse
from pathlib import Path
import subprocess
import sys

from . import evidence, runner, stage_replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("live")
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--input", required=True, type=Path)
    freeze.add_argument("--out", required=True, type=Path)
    run = commands.add_parser("run")
    run.add_argument("--plan", required=True, type=Path)
    run.add_argument("--plan-sha256", required=True)
    run.add_argument("--original", required=True, type=Path)
    run.add_argument("--mutant-owned", required=True, type=Path)
    for role in ("clean", "mutant"):
        run.add_argument(f"--{role}", required=True, type=Path)
        run.add_argument(f"--{role}-sha256", required=True)
    run.add_argument("--out", required=True, type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("--out", required=True, type=Path)
    verify.add_argument("--receipt-sha256", required=True)
    verify.add_argument("--plan-sha256", required=True)
    clean_build = commands.add_parser("clean-build")
    clean_build.add_argument("--bundle", required=True, type=Path)
    clean_build.add_argument("--receipt-sha256", required=True)
    clean_build.add_argument("--plan-sha256", required=True)
    clean_build.add_argument("--out", required=True, type=Path)
    replay_clean = commands.add_parser("replay-clean")
    replay_clean.add_argument("--bundle", required=True, type=Path)
    replay_clean.add_argument("--receipt-sha256", required=True)
    replay_clean.add_argument("--plan-sha256", required=True)
    replay = commands.add_parser("replay")
    replay.add_argument("--unit-result", required=True, type=Path)
    replay.add_argument("--rendered", type=Path)
    replay.add_argument("--index", type=int, default=1)
    args = parser.parse_args()
    if args.command == "live":
        print("LIVE_EXECUTION_PARKED: live admission AUSENTE", file=sys.stderr)
        return 3
    try:
        if args.command == "freeze":
            print(evidence.freeze(args.input, args.out))
            return 0
        if args.command == "clean-build":
            print(runner.clean_build(args.bundle, args.receipt_sha256, args.plan_sha256, args.out))
            return 0
        if args.command == "replay-clean":
            report = runner.replay_clean(args.bundle, args.receipt_sha256, args.plan_sha256)
            sys.stdout.buffer.write(evidence.canonical(report))
            return report["rc"]
        if args.command == "run":
            pin, receipt = runner.exercise(args.plan, args.plan_sha256, args.original, args.clean,
                                           args.clean_sha256, args.mutant, args.mutant_sha256, args.out,
                                           mutant_owned_root=args.mutant_owned)
            print(pin)
        elif args.command == "replay":
            report = stage_replay.owner_replay(args.unit_result, args.rendered, args.index)
            sys.stdout.buffer.write(evidence.canonical(report))
            return report["rc"]
        else:
            receipt = evidence.reopen(args.out, args.receipt_sha256, args.plan_sha256)
            sys.stdout.buffer.write(evidence.canonical(receipt))
        return receipt["rc"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError) as error:
        print(f"INCOMPLETE: {error}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
