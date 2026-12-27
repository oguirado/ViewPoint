"""Stage digest-bound, opaque clips and contact plans for the external panel."""
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
PANEL = ROOT/"panel"
RUNNER = ROOT.parent/"review-protocol/rp_review.py"
FROZEN = ROOT.parent/"incumbent/frozen/takes/run-mck55gvf"
SET = ROOT.parent.parent/"E2E-SET/SET.json"


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value,sort_keys=True,indent=2)+"\n")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream,"sha256").hexdigest()


def execute(*args):
    command = [sys.executable,"-IB",str(RUNNER),*map(str,args)]
    result = subprocess.run(command,text=True,capture_output=True,check=False)
    commands.append({"argv":command,"rc":result.returncode})
    if result.returncode:
        raise RuntimeError(result.stdout+result.stderr)
    return json.loads(result.stdout)


def stance_intervals(rows):
    spans = []
    for frame in sorted({row["frame"]-1 for row in rows}):
        if spans and spans[-1]["last_index"] == frame-1:
            spans[-1]["last_index"] = frame
        else:
            spans.append({"first_index":frame,"last_index":frame,"source":"archived one-based stance labels"})
    return spans


def main():
    producer_root = ROOT/"evidence/panel-movies"
    routes = {name:read(producer_root/f"{name}.json") for name in ("articulated","incumbent")}
    candidate = read(ROOT/"evidence/CANDIDATE_PIN.json")["sha256"]
    if any(clip["candidate_sha256"] != candidate or clip["route"] != route for route,clip in routes.items()):
        raise RuntimeError("panel movies do not share the sealed candidate")
    movies = {"candidate_sha256":candidate,"routes":routes,"measurement_tag":"[MEASURED]"}
    write(producer_root/"MOVIES.json",movies)
    registration = read(SET)
    feet = read(FROZEN/"motion/animation-polish-motion.json")["feet"]
    anchors = {key:value-1 for key,value in registration["markers"].items()}
    mapping = {}
    for route, clip in movies["routes"].items():
        movie = ROOT/clip["movie"]
        if digest(movie) != clip["sha256"] or clip["frames"] != 288 or clip["fps"] != 24:
            raise RuntimeError("continuous panel movie changed")
        identifier = execute("pack-id","--sha256",clip["sha256"])["pack_id"]
        pack = PANEL/"packs"/identifier
        producer = ROOT/"evidence/panel-movies"/identifier
        producer.mkdir(exist_ok=True)
        contacts = producer/"contacts.json"
        write(contacts,{"video_sha256":clip["sha256"], "foot_plant":stance_intervals(feet["left"])+
                        stance_intervals(feet["right"]),"hand_button":{"first_index":anchors["HAND_CONTACT"],
                        "last_index":anchors["BUTTON_BOTTOMED"]}})
        declared = producer/"declared.json"
        execute("declared","--movie-sha",clip["sha256"],"--contacts",contacts,"--out",declared)
        data = read(declared)
        data["camera"] = {key:registration["camera"][key] for key in
                          ("name","lens_mm","sensor_width_mm","location_m","rotation_euler_rad","target_m")}
        data["camera"].update(source="SET.camera",source_sha256=digest(SET))
        data["phases"] = {name:{"first_index":anchors[first],"last_index":anchors[last]-exclude,
                                 "source":"SET markers"} for name,first,last,exclude in (
             ("approach","APPROACH","PLANT_AND_JAB",1),("release","BUTTON_BOTTOMED","BUTTON_RELEASED",0),
             ("recovery","BUTTON_RELEASED","RECOVERY_AND_SCREEN",0))}
        write(declared,data)
        if not pack.exists():
            execute("build","--movie",movie,"--sha256",clip["sha256"],"--declared",declared,"--pack",pack)
        execute("verify","--pack",pack,"--movie",movie,"--sha256",clip["sha256"])
        technical = producer/"technical.json"
        write(technical,{"video_sha256":clip["sha256"],"status":"PASS",
                         "scope":"Wave B continuous diagnostic movie decode, frame order and matched SET",
                         "inputs":{"set_registration":{"sha256":digest(SET)}},"source":clip})
        mapping[identifier] = {"pack":str(pack.relative_to(ROOT)),"sha256":clip["sha256"],
                               "route":route,"technical":str(technical.relative_to(ROOT))}
    write(ROOT/"evidence/panel-movies/PACKS.json",{"packs":mapping,"candidate_sha256":movies["candidate_sha256"],
          "commands":commands,"status":"PREPARED_NO_INDEPENDENT_VERDICT","measurement_tag":"[MEASURED]"})


commands = []
try:
    main()
except (OSError, RuntimeError, KeyError, ValueError) as exc:
    print(json.dumps({"reason":str(exc),"retry_when":"both complete movies and the pinned renderer are available",
                      "next_command":[sys.executable,"-IB",str(__file__)]}),file=sys.stderr)
    sys.exit(2)
