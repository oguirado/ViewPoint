# SPDX-License-Identifier: AGPL-3.0-only
"""Emit, publish or independently reopen an owned workflow fixture specification."""

import argparse
from pathlib import Path
import sys

from ...kernel import canonical_s
from . import JournalPin, MODES, ReceiptPin, Refusal, evaluate, publish_spec, reopen_spec


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    for role in ("video", "code", "journal"):
        parser.add_argument(f"--{role}-root", type=Path)
        parser.add_argument(f"--{role}-sha256")
    parser.add_argument("--journal-fixture-receipt-sha256")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--receipt-sha256", help="reopen --out at this externally retained pin")
    args = parser.parse_args(argv)
    if args.mode == "live":
        report = evaluate("live")
    else:
        evidence = {}
        for role, selected in (("video", args.mode != "code-only"), ("code", args.mode != "video-only"),
                               ("journal", args.mode == "joined")):
            if not selected:
                continue
            root, sha256 = getattr(args, f"{role}_root"), getattr(args, f"{role}_sha256")
            if root is None and sha256 is None:
                continue
            if root is None or sha256 is None:
                parser.error(f"--{role}-root and --{role}-sha256 are required together")
            evidence[role] = (JournalPin(root, sha256, args.journal_fixture_receipt_sha256)
                              if role == "journal" else ReceiptPin(root, sha256))
        try:
            if args.receipt_sha256 is not None:
                if args.out is None:
                    parser.error("--receipt-sha256 requires --out")
                report = reopen_spec(args.out, args.receipt_sha256, args.mode, **evidence)
            elif args.out is None:
                report = evaluate(args.mode, **evidence)
            else:
                pin = publish_spec(args.out, args.mode, **evidence)
                report = reopen_spec(args.out, pin, args.mode, **evidence)
                report = {**report, "receipt_sha256": pin}
        except Refusal as error:
            parser.exit(3, f"fixture spec refused: {error.code}\n")
    sys.stdout.buffer.write(canonical_s(report))
    return report["rc"]


if __name__ == "__main__":
    raise SystemExit(main())
