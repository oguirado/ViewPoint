# SPDX-License-Identifier: AGPL-3.0-only
"""Supply declared Linux scope readings at both motion-scene test entry points."""
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve()
COMPONENT = HERE.parent.parent
sys.path.insert(0, str(COMPONENT))

import scope

READBACK = (Path("/fixture/motion-scene.scope"),
            {"memory.high": "6442450944", "memory.max": "8589934592", "memory.swap.max": "0"},
            tuple(range(16)))
AVAILABLE_BYTES = 24 << 30

if __name__ == "__main__":
    with (patch.object(scope, "_readback", return_value=READBACK),
          patch.object(scope, "available", return_value=AVAILABLE_BYTES)):
        if sys.argv[1:2] == ["--fixture-cli"]:
            import motion_scene

            with patch.object(motion_scene, "BLENDER_WORKER", HERE):
                sys.exit(motion_scene.main(sys.argv[2:]))
        runpy.run_path(str(COMPONENT / "blender_worker.py"), run_name="__main__")
