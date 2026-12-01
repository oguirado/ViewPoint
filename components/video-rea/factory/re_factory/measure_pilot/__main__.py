"""Publish or verify the accepted MCAP fixture seal."""

import argparse

from ..kernel import KernelError, publish
from . import SEALED, batch, verify_sealed


def _fixture_cli(argv, description, directory, build_batch, verify, *, public_video=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--mode", default="fixture")
    if public_video is not None:
        parser.add_argument("--public-video-fixture", action="store_true",
                            help="publish or verify the MCAP2 public replay fixture preregistrations")
    args = parser.parse_args(argv)
    if args.mode != "fixture":
        parser.error("LIVE_EXECUTION_PARKED: fixture mode required")
    if public_video is not None and args.public_video_fixture:
        directory, build_batch, verify = public_video
    if not directory.exists():
        files, receipt = build_batch()
        try:
            publish(directory, files, receipt)
        except KernelError as exc:
            if exc.code != "publication_conflict":
                raise
    verify(directory)
    print(directory)


def main(argv=None):
    _fixture_cli(argv, __doc__, SEALED, batch, verify_sealed)


if __name__ == "__main__":
    main()
