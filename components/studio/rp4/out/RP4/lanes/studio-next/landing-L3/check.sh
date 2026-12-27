#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
lane="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
component=/home/OPERATOR/Documentos/publish/wt-studio-pipeline/components/studio/motion_scene
mode="${1:-}"
if [[ "$#" != 1 || "$mode" != positive && "$mode" != negative ]]; then
    printf '%s\n' '{"reason":"invalid_mode","retry_when":"a valid mode is selected","next_command":["./check.sh","positive"]}'
    exit 2
fi
exec nice -n 15 python3 -B - "$component" "$lane" "$mode" <<'PY'
import json
import os
from pathlib import Path
import subprocess
import sys

component, lane, mode = sys.argv[1:]
sys.path.insert(0, component)
import scope
from evidence import Rejected

cmd = ["./check.sh", mode]
try:
    quiet = ("00:10", "08:45", "Europe/Madrid")
    proof = scope.admission(quiet)
    print(json.dumps({"admission": proof}, sort_keys=True), flush=True)
    env = scope.environment() | {"PYTHONPATH": component, "TMPDIR": lane,
                                 "MOTION_SCENE_SCOPED_NICE": str(os.nice(0))}
    test = Path(component) / "tests" / "test_motion_scene.py"
    run = scope.command([sys.executable, "-B", str(test), mode])
    result = subprocess.run(run, env=env, stdout=subprocess.PIPE, check=False)
    sys.stdout.buffer.write(result.stdout)
    sys.stdout.flush()
    expected = 0 if mode == "positive" else 1
    if result.returncode == expected and result.stdout:
        scope.checkpoint(quiet)
        sys.exit(expected)
    raise RuntimeError(f"scoped_test_gate_failed:{result.returncode}")
except (OSError, Rejected, RuntimeError) as error:
    details = error.record(cmd) if isinstance(error, Rejected) else {
        "reason": str(error), "retry_when": "the test harness is available", "next_command": cmd,
    }
    print(json.dumps(details, sort_keys=True))
    sys.exit(2)
PY
