# SPDX-License-Identifier: AGPL-3.0-only
"""Execute the public Toro refusal continuations."""

import argparse
import json
from pathlib import Path
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("read_disposition", "replay_fixture"))
    args = parser.parse_args()

    if args.action == "read_disposition":
        disposition = Path(__file__).with_name("DISPOSITION.json").read_bytes()
        sys.stdout.buffer.write(disposition)
        return

    from .fallback_lease_accounting import replay_fixture_accounting

    print(json.dumps(replay_fixture_accounting(), indent=2))


if __name__ == "__main__":
    main()
