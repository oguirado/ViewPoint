"""Replay Astra's scoped check with fresh reviewer output paths."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from scoped import admit
EVIDENCE = ROOT/"evidence"
LIVE_REVIEW = ROOT.parent.parent/"REV-studio-next/joint-prototype"
HARNESS = ROOT.parents[4]/"tools/astra_review.sh"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    candidate = load(EVIDENCE/"CANDIDATE_PIN.json")["sha256"]
    reviewer = LIVE_REVIEW.resolve(strict=True)
    for pin in load(ROOT/"INPUT_PINS.json")["files"]:
        if (ROOT/pin["path"]).resolve().is_relative_to(reviewer):
            raise RuntimeError(f"live reviewer output is a pinned input: {pin['path']}")
    with HARNESS.open("rb") as stream:
        harness_digest = file_digest(stream, "sha256").hexdigest()
    env = {**os.environ, "LC_ALL":"C.UTF-8", "LANG":"C.UTF-8", "TZ":"UTC", "PYTHONDONTWRITEBYTECODE":"1"}
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "BASH_ENV", "SN_C_JOINT_REPLAY", "SN_B_JOINT_REPLAY"):
        env.pop(name,None)
    with TemporaryDirectory(prefix=".review-replay-",dir=EVIDENCE) as scratch:
        work = Path(scratch)
        (work/"check_rc.txt").touch()
        commands = []
        for mode, expected in (("positive",0),("negative",1)):
            admission = admit()
            argv = ["/usr/bin/systemd-run","--user","--scope","--quiet","--collect",
                    "-p","MemoryHigh=6G","-p","MemoryMax=8G","-p","MemorySwapMax=0",
                    "/usr/bin/env","-u","DISPLAY","/usr/bin/taskset","-c","0-15",
                    "/usr/bin/bwrap","--ro-bind","/","/",
                    "--dev","/dev","--unshare-net","--bind",scratch,str(reviewer),
                    "--chdir",str(ROOT),"--","/usr/bin/bash","./check.sh",mode]
            output = work/f"check_{mode}.out"
            with output.open("wb") as stream:
                result = subprocess.run(argv, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT,check=False)
            observed = load(output)
            if (result.returncode != expected or observed.get("candidate_sha256") != candidate
                or (mode == "positive" and observed.get("status") != "PASS")
                or (mode == "negative" and set(observed.get("body_mount_controls",{})) !=
                    {"R.hip","L.hip","R.shoulder","L.shoulder"})):
                raise RuntimeError(f"{mode} review check exited {result.returncode}: {observed}")
            with (work/"check_rc.txt").open("a",encoding="utf-8") as ledger:
                ledger.write(f"{mode} rc={result.returncode}\n")
            commands.append({"argv":argv,"mode":mode,"rc":result.returncode,"stdout":output.name,
                             "caller_niceness":os.getpriority(os.PRIO_PROCESS, 0),
                             "admission":admission})
        saved = EVIDENCE/"review-harness"
        saved.mkdir(exist_ok=True)
        for path in work.iterdir():
            shutil.copyfile(path,saved/path.name)
    receipt = {"commands":commands,"candidate_sha256":candidate,"harness":{"path":str(HARNESS),"sha256":harness_digest},
               "gate_sha256":file_digest_for(ROOT/"gate.py"),
               "scope":"Astra shell and fresh output ordering with a lane-local overlay and inherited niceness",
               "measurement_tag":"[MEASURED]"}
    (saved/"commands.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({row["mode"]:row["rc"] for row in commands},sort_keys=True))


def file_digest_for(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


if __name__ == "__main__":
    try:
        main()
    except (OSError,RuntimeError,ValueError,KeyError,TypeError) as error:
        print(json.dumps({"reason":str(error),"retry_when":"candidate and reviewer fixture are available",
                          "next_command":[sys.executable,"-IB",str(__file__)]}),file=sys.stderr)
        sys.exit(2)
