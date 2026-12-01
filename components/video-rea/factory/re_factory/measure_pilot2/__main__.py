"""Publish or verify the accepted MCAP2 fixture seal."""

from ..measure_pilot.__main__ import _fixture_cli
from . import PUBLIC_VIDEO_SEALED, SEALED, batch, public_video_batch, verify_public_video, verify_sealed


def main(argv=None):
    _fixture_cli(argv, __doc__, SEALED, batch, verify_sealed,
                 public_video=(PUBLIC_VIDEO_SEALED, public_video_batch, verify_public_video))


if __name__ == "__main__":
    main()
