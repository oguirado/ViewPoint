# SPDX-License-Identifier: AGPL-3.0-only
import os
from pathlib import Path
from unittest import SkipTest


def require_public_evidence_root():
    root = os.environ.get("RF_V_PUBLIC_EVIDENCE")
    if root is None:
        raise SkipTest("RF_V_PUBLIC_EVIDENCE is unset or empty. Set it to the sealed RF-V public evidence root.")
    if not root:
        raise ValueError("RF_V_PUBLIC_EVIDENCE is empty")
    return Path(root)
