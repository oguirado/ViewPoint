# SPDX-License-Identifier: AGPL-3.0-only
"""Run the focused RF-V unittest suite with a strict configured-evidence gate."""

import os
import sys
import unittest


def main():
    evidence = os.environ.get("RF_V_PUBLIC_EVIDENCE")
    if evidence is None:
        print("HOLD: RF_V_PUBLIC_EVIDENCE is unset.", file=sys.stderr)
        return 3
    if not evidence:
        print("RF_V_PUBLIC_EVIDENCE is empty.", file=sys.stderr)
        return 2
    result = unittest.main(module=None, exit=False).result
    if result.skipped:
        print(
            "RF_V_PUBLIC_EVIDENCE is configured. The fixture suite requires zero skips.",
            file=sys.stderr,
        )
        return 1
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
