# SPDX-License-Identifier: AGPL-3.0-only
import argparse
import sys

from . import media
from .ingest import _ingest_file, ingest_timeline_files


def _positive(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import a recorded capsule.")
    parser.add_argument("file")
    parser.add_argument("--out", required=True, help="fresh directory or exact resume target")
    periods = parser.add_mutually_exclusive_group()
    periods.add_argument("--sample", type=_positive, metavar="PERIOD_MS",
                         help="retain periodic occurrences and endpoints for a media file")
    periods.add_argument("--keyframe-period", type=_positive, metavar="PERIOD_MS",
                         help="set the keyframe period while retaining every occurrence")
    parser.add_argument("--max-frames", type=_positive, help="tighten the media file occurrence limit")
    parser.add_argument("--max-decoded-bytes", type=_positive,
                        help="tighten the media file cumulative RGB byte limit")
    parser.add_argument("--resume", action="store_true", help="replay and verify existing artifacts")
    parser.add_argument("--timeline-sha256", help="independent owner digest of a sealed timeline")
    parser.add_argument("--frame-files", nargs="+", metavar="PNG", help="ordered owner PNG exports")
    args = parser.parse_args(argv)
    if bool(args.timeline_sha256) != bool(args.frame_files):
        parser.error("timeline input requires both --timeline-sha256 and --frame-files")
    if args.frame_files and (args.max_frames is not None or args.max_decoded_bytes is not None):
        parser.error("media file limits do not apply to owner timelines")
    if args.max_frames is not None and args.max_frames > media.MAX_FRAMES:
        parser.error("--max-frames cannot raise the media file limit")
    if args.max_decoded_bytes is not None and args.max_decoded_bytes > media.MAX_DECODED:
        parser.error("--max-decoded-bytes cannot raise the media file limit")
    limits = (args.max_frames or media.MAX_FRAMES, args.max_decoded_bytes or media.MAX_DECODED)
    options = dict(sample_ms=args.sample or args.keyframe_period or 200, resume=args.resume)
    try:
        if args.frame_files:
            ingest_timeline_files(args.file, args.out, expected_sha256=args.timeline_sha256,
                                  files=args.frame_files, **options)
        else:
            _ingest_file(args.file, args.out, decimate=args.sample is not None, limits=limits, **options)
    except (OSError, ValueError) as exc:
        print(f"import refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
