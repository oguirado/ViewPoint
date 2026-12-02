"""Resolve a retained scene and verify the short-reaction-cut timing contrast."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
LANES = ROOT.parent
sys.path.insert(0,str(ROOT))


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def verify(lane):
    path = (LANES/lane).resolve()
    if path.parent != LANES or path == ROOT:
        raise ValueError("selected lane must be an existing sibling")
    receipt = read(path/"evidence/factory-receipt.json")
    scene = path/"take.blend"
    if (receipt["status"],receipt["rc"],receipt["candidate_artifacts"]["take.blend"]) != (
            "PASS_TECHNICAL",0,sha(scene)):
        raise ValueError("selected scene does not match a passing factory receipt")
    return path


def short_cut(output):
    import bpy
    from phrase import REQUIRED

    evidence = read(LANES/"view-u13/evidence/play-probe.json")
    source = Path(bpy.data.filepath).resolve()
    if evidence["scene_sha256"] != sha(source):
        raise ValueError("the earlier timing evidence is not tied to the selected scene")
    scene = bpy.context.scene
    first,last = evidence["closing_hold"]
    scene.frame_set(first)
    if last != scene.frame_end or scene.camera.name != evidence["markers"][-1][1]:
        raise ValueError("selected cut no longer matches the held Reaction window")
    row = {"source":str(source),"source_scene_sha256":sha(source),
           "stats":{"failed":["timing"],"required_intervals":REQUIRED,"available_intervals":last-first},
           "prior_projection_sha256":sha(LANES/"view-u13/evidence/play-probe.json"),
           "camera":scene.camera.name,"status":"HOLD_INSUFFICIENT_CLOSING_HOLD"}
    (output/"preflight.json").write_text(json.dumps(row,indent=2)+"\n")
    print(json.dumps(row["stats"]),flush=True)


def main():
    if "--" in sys.argv:
        short_cut(Path(sys.argv[sys.argv.index("--")+1]))
    else:
        print(verify(sys.argv[1]))


if __name__ == "__main__":
    try:
        main()
    except (OSError,ValueError,TypeError,KeyError,IndexError) as error:
        print(json.dumps({"reason":str(error),"retry_when":"after obtaining a verified retained cut",
                          "next_command":["./port.sh","view-u12r"]}),file=sys.stderr)
        sys.exit(2)
