"""Run the final scoped control, packaging and gate receipts in order."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
E = ROOT / "evidence"
ENV = dict(os.environ, LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC", PYTHONDONTWRITEBYTECODE="1")


def await_delivery(path):
    while not path.is_file():
        state = subprocess.run(["systemctl", "--user", "show", "rp4-cine2-delivery.service",
                                "-p", "ActiveState", "--value"], env=ENV, capture_output=True, text=True)
        if state.stdout.strip() not in {"active", "activating", "deactivating"} and not path.is_file():
            raise RuntimeError("Delivery service stopped without recording a scope receipt")
        time.sleep(25)


def main():
    path = E / "delivery-scope.json"
    if sys.argv[1:] == ["--wait"]:
        await_delivery(path)
    scope = json.loads(path.read_text())
    if scope["rc"] != 0:
        raise RuntimeError("Delivery did not complete within its scope")
    history = []
    log_path = E / "finish-commands.json"

    def step(command, expected=0, receipt=None):
        proc = subprocess.run(command, cwd=ROOT, env=ENV, capture_output=True, text=True)
        record = {"command": command, "rc": proc.returncode}
        if receipt:
            (E / receipt).write_text(proc.stdout)
            record["receipt"] = f"evidence/{receipt}"
        elif proc.stdout:
            record["stdout"] = proc.stdout
        if proc.stderr:
            record["stderr"] = proc.stderr
        history.append(record)
        log_path.write_text(json.dumps(history, indent=2) + "\n")
        if proc.returncode != expected:
            raise RuntimeError(f"{command!r} returned {proc.returncode}, expected {expected}")

    step(["python3", "scope.py", "noise-final", "take.blend", "--python", "render_cine.py", "--", "noise-control"])
    shutil.copyfile(ROOT / ".runtime/noise-control/0251.png", E / "single-sample-frame0251.png")
    step(["python3", "scope.py", "package"])
    step(["./check.sh", "positive"], receipt="check-positive.json")
    step(["./check.sh", "negative"], expected=1, receipt="check-negative.json")
    step(["./check.sh", "invalid"], expected=2, receipt="check-invalid.json")
    step(["python3", "pins.py", "verify"])
    finalized = subprocess.run(["python3", "finalize_cine.py"], cwd=ROOT, env=ENV, check=False)
    if finalized.returncode:
        raise RuntimeError(f"Manifest sealing returned {finalized.returncode}")


if __name__ == "__main__":
    sys.exit(main())
