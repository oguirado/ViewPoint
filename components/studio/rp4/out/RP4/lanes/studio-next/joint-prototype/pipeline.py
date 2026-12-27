"""Build, test and render the lane sequentially under one admitted CPU scope."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parent
OUT = ROOT/"evidence"
INCUMBENT = str(Path(sys.argv[1]).resolve())
CANDIDATE = str(ROOT/"GemDroid-template.blend")


def write(name, value):
    (OUT/name).write_text(json.dumps(value, indent=2, sort_keys=True)+"\n")


def read(name):
    return json.loads((OUT/name).read_text())


def digest(path):
    with Path(path).open("rb") as handle:
        return file_digest(handle,"sha256").hexdigest()


def run(label, source, script, output, *args):
    available = next(line for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))
    if int(available.split()[1])*1024 < 20*1024**3:
        raise RuntimeError(f"RAM checkpoint holds before {label}")
    command = ["/usr/bin/blender","-b","--factory-startup","--disable-autoexec","-noaudio",
               source,"-t","4","--python-exit-code","3","--python",str(ROOT/script),"--",*args]
    script_sha, source_sha = digest(ROOT/script), digest(source)
    start = monotonic()
    with (OUT/f"{label}.log").open("w") as log:
        result = subprocess.run(command,stdout=log,stderr=log,check=False,env=os.environ.copy())
    recorded = {"argv":command,"rc":result.returncode,"script_sha256":script_sha,
                "source_sha256":source_sha,"wall_seconds":monotonic()-start,"measurement_tag":"[MEASURED]"}
    if result.returncode == 0:
        recorded.update(output=output,output_sha256=digest(ROOT/output))
        if digest(ROOT/script) != script_sha or digest(source) != source_sha:
            raise RuntimeError(f"source or executable audit script changed during {label}")
    write(f"{label}.pipeline.json", recorded)
    if result.returncode:
        raise RuntimeError(f"{label} failed rc {result.returncode}. See {OUT}/{label}.log")


def main():
    stage = sys.argv[2] if len(sys.argv) > 2 else "all"
    if stage not in ("all", "build", "measure", "exterior-fit", "repair", "media",
                     "render", "panel-articulated", "panel-incumbent"):
        raise ValueError(f"unknown pipeline stage: {stage}")
    if stage in ("all", "build", "repair"):
        run("author-c",INCUMBENT,"assembly.py","GemDroid-template.blend",CANDIDATE)
    if stage in ("all", "build", "measure", "repair"):
        write("CANDIDATE_PIN.json",{"file":Path(CANDIDATE).name,"sha256":digest(CANDIDATE),
                                   "bytes":Path(CANDIDATE).stat().st_size,"measurement_tag":"[MEASURED]"})
        run("audit-positive",CANDIDATE,"audit.py","evidence/audit-positive.json","positive")
        run("audit-negative",CANDIDATE,"audit.py","evidence/audit-negative.json","negative")
        if read("audit-positive.json")["status"] != "PASS":
            raise RuntimeError(f"positive geometry held: {read('audit-positive.json')['violations']}")
    if stage in ("all", "build", "measure", "exterior-fit", "repair"):
        run("exterior-fit",CANDIDATE,"inspect_fit.py","evidence/exterior-fit.json")
        fit = read("exterior-fit.json")
        if fit["moving_pair_intersections"] or any(not row["engaged"] for row in fit["fixed_mount_checks"]):
            raise RuntimeError("exterior fit held. See evidence/exterior-fit.json")
        for joint, row in fit["body_mounts"].items():
            control = row["detached_control"]
            if row["engaged_samples"] != fit["pose_samples"] or not control or not control["observed_rejections"]:
                raise RuntimeError(f"{joint} body mount fit or negative contrast held. See evidence/exterior-fit.json")
    if stage in ("all", "media", "render", "repair"):
        run("matched-render",CANDIDATE,"render_sweep.py","evidence/renders/RENDERS.json")
    for route in ("articulated", "incumbent"):
        if stage in ("all", "media", "repair", f"panel-{route}"):
            run(f"panel-render-{route}",CANDIDATE,"panel_render.py",f"evidence/panel-movies/{route}.json",route)
    if stage in ("media", "repair"):
        command = [sys.executable, "-IB", str(ROOT/"panel_package.py")]
        result = subprocess.run(command, check=False)
        write("hip-panel-package.pipeline.json", {"argv":command, "rc":result.returncode})
        if result.returncode:
            raise RuntimeError(f"panel package failed rc {result.returncode}")


try:
    main()
except (OSError, RuntimeError, KeyError, ValueError) as exc:
    print(json.dumps({"reason":str(exc),"retry_when":"the scoped step's preconditions pass",
                      "next_command":["/usr/bin/python3","-IB","scoped.py","pipeline",
                                     INCUMBENT,"pipeline.py",*sys.argv[2:]]}),file=sys.stderr)
    sys.exit(2)
