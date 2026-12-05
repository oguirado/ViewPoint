"""Measure failures in the real stage sink with controlled I/O errors."""

import errno
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

from visioncore import canon

ATTEMPTS = 10_000
FAILURES = ("enospc", "read_only")


def _probe(root, block, failure):
    from vadapt import cu_describe

    stage = root / f"{block}-{failure}.stages.jsonl"
    cu_describe._reset_diff_stages_after_fork()
    open_file = os.open

    def open_read_only(path, *args, **kwargs):
        if path == stage.name:
            raise OSError(errno.EROFS, "read-only sink")
        return open_file(path, *args, **kwargs)

    def write_full(*args):
        raise OSError(errno.ENOSPC, "full sink")

    # Freeze the backoff clock so load cannot change how many retries are taken.
    fault = (patch.object(os, "write", side_effect=write_full) if failure == "enospc"
             else patch.object(os, "open", side_effect=open_read_only))
    with fault as injected, patch.object(cu_describe.time, "monotonic", return_value=10):
        for _ in range(ATTEMPTS):
            cu_describe._stamp_diff_result_ready(stage)
        cu_describe._flush_diff_stages(stage)
        if not injected.call_count:
            raise ValueError(f"{failure}: I/O fault was never reached")
    sidecar = Path(os.environ["VE_P2_LOSS_PATH"])
    snapshot = json.loads(sidecar.read_bytes().splitlines()[-1])
    counts = tuple(snapshot[key] for key in ("attempted", "written", "dropped"))
    if (snapshot["schema"] != "vqa.lv-p2-sidecar/v1" or snapshot["kind"] != "diff_stage_sink"
            or any(type(n) is not int for n in counts) or counts != (ATTEMPTS, 0, ATTEMPTS)
            or (stage.exists() and stage.stat().st_size)):
        raise ValueError(f"{failure}: sink failure did not reconcile")
    return snapshot["dropped"], snapshot["attempted"]


def main():
    root, blocks = Path(sys.argv[1]), int(sys.argv[2])
    for block in range(blocks):
        print(canon.dumps({case: _probe(root, block, case) for case in FAILURES}), end="")


if __name__ == "__main__":
    main()
