# SPDX-License-Identifier: AGPL-3.0-only
"""Local CLI for a W1 frame export."""
import argparse
import json

from .fixture_scope import LIVE_PARKED
from .inputs import DirectoryInputs, FIXTURE_SCOPE
from .provider import LocalSink, segment
from .recording_policy import POLICY_OPTIONS, add_policy_options


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", nargs="?")
    parser.add_argument("--out")
    parser.add_argument("--tessdata-dir")
    parser.add_argument("--fixture-scope-sha256", metavar="SHA256",
                        help=f"independent pin of the private {FIXTURE_SCOPE} beside the manifest")
    parser.add_argument("--live", action="store_true", help="request the parked live route")
    add_policy_options(parser)
    args = parser.parse_args(argv)
    if args.live:
        parser.exit(1, f"segment refused: {LIVE_PARKED}\n")
    if args.manifest is None or args.out is None:
        parser.error("manifest and --out are required")
    options = {"op": "rea.segment"}
    if args.tessdata_dir is not None:
        options["tessdata_dir"] = args.tessdata_dir
    if args.fixture_scope_sha256 is not None:
        options["fixture_scope_sha256"] = args.fixture_scope_sha256
    options.update({name: getattr(args, name) for name in POLICY_OPTIONS})
    try:
        inputs = DirectoryInputs(args.manifest)
        result = segment(options, inputs, LocalSink(args.out, private=True))
    except (KeyError, RuntimeError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"segment refused: {error}\n")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
