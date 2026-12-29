"""Run the scoped Blender stages from a persistent local service."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC", PYTHONDONTWRITEBYTECODE="1")
stages = {
    "proof": [
        ["python3", "scope.py", "repair-final", "../cine/take.blend", "--python", "repair_cine.py", "--", "24", "0.86"],
        ["python3", "scope.py", "surface-proof", "take.blend", "--python", "render_cine.py", "--", "surface-proof"],
        ["python3", "scope.py", "noise-control", "take.blend", "--python", "render_cine.py", "--", "noise-control"],
    ],
    "delivery": [
        ["python3", "scope.py", "repair-locked", "../cine/take.blend", "--python", "repair_cine.py", "--", "24", "0.86"],
        ["python3", "scope.py", "delivery", "take.blend", "--python", "render_cine.py", "--", "delivery"],
    ],
}
mode = sys.argv[1]
rows = []
for command in stages[mode]:
    done = subprocess.run(command, cwd=ROOT, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    rows.append({"command": command, "rc": done.returncode, "output": done.stdout})
    receipt = ROOT / "evidence" / f"{mode}-phase.json"
    pending = receipt.with_suffix(".pending")
    pending.write_text(json.dumps(rows, indent=2) + "\n")
    pending.replace(receipt)
    if done.returncode:
        sys.exit(done.returncode)
