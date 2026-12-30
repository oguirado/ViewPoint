"""Admit a digest-bound Wave B winner and replay the frozen clay timing on E2E-SET."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from perf_paths import ROOT, digest, layout_config, read

JOINT = ROOT.parent / "joint-prototype"
ASTRA = ROOT.parent / "astra-verdicts"
CLAY = ROOT / "layout-replay"
OUT = ROOT / "qualified-replay"
INPUTS = OUT / "binding.json"
COMMAND = "./replay-qualified.sh"
JOINT_ASSEMBLY = "GemDroid-template.blend"
JOINT_METADATA = "ASSEMBLY.json"
JOINT_CANDIDATE_PIN = "evidence/CANDIDATE_PIN.json"
CLAY_SCENES = {"final": "take.blend", "miss": "miss.blend"}
# The nominal reasons and detached mount roster are emitted by the Wave B gate.
JOINT_CONTROLS = {
    "eccentric": "R.elbow:eccentric_pivot",
    "severed": "R.wrist:disengaged_seat",
    "tipped": "R.boot:inadequate_sole_contact",
    "hollow": "R.wrist | ball:exterior_topology",
    "damaged_fork": "right:damaged_fork_tip",
    "moved_stop": "R.elbow:hard_stop_surface_bracket",
}
BODY_MOUNT_CONTROLS = {joint: f"{joint}:detached_body_mount"
                       for joint in ("L.shoulder", "L.hip", "R.shoulder", "R.hip")}


class Hold(Exception):
    pass


def insist(ok, reason):
    if not ok:
        raise Hold(reason)


def pinned(spec, directory):
    path = Path(spec["path"]).resolve(strict=True)
    insist(path.is_relative_to(directory.resolve()) and path.is_file(), "replay_source_outside_owner_surface")
    insist(digest(path) == spec["sha256"], f"replay_input_digest_mismatch: {path.name}")
    return path


def producer_eligibility():
    path = JOINT / "MANIFEST.json"
    if not path.is_file():
        raise Hold("joint_prototype_manifest_ausente")
    data = path.read_bytes()
    manifest = json.loads(data)
    verdicts = manifest.get("verdicts", {})
    insist(manifest.get("schema") == "sn-c-joint.manifest.v1" and manifest.get("unit") == "SN-C-JOINT"
           and manifest.get("provisional") is False and verdicts.get("geometry") == "PASS"
           and verdicts.get("full_template_qualification") == "PASS" and verdicts.get("production") == "PASS",
           "joint_prototype_hold")
    return manifest, hashlib.sha256(data).hexdigest()


def producer_artifact(manifest, path, sha, expected_path=None):
    relative = path.relative_to(JOINT.resolve()).as_posix()
    matches = [row for row in manifest["files"] if row["path"] == relative]
    insist((expected_path is None or relative == expected_path)
           and len(matches) == 1 and matches[0]["sha256"] == sha,
           "wave_b_producer_artifact_mismatch")
    return relative


def verified_json(path, sha):
    data = path.read_bytes()
    insist(hashlib.sha256(data).hexdigest() == sha, f"replay_input_digest_mismatch: {path.name}")
    return json.loads(data)


def producer_candidate(manifest, assembly, sha):
    producer_artifact(manifest, assembly, sha, JOINT_ASSEMBLY)
    path = (JOINT / JOINT_CANDIDATE_PIN).resolve(strict=True)
    data = path.read_bytes()
    producer_artifact(manifest, path, hashlib.sha256(data).hexdigest(), JOINT_CANDIDATE_PIN)
    pin = json.loads(data)
    insist(pin.get("file") == JOINT_ASSEMBLY and pin.get("sha256") == sha
           and pin.get("bytes") == assembly.stat().st_size, "wave_b_producer_candidate_mismatch")


def joint_receipt(binding, manifest, key, mode, rc):
    pin = binding[key]
    path = pinned(pin, JOINT)
    relative = producer_artifact(manifest, path, pin["sha256"])
    insist(any(row.get("argv") == ["./check.sh", mode] and row.get("receipt") == relative
               and type(row.get("rc")) is int and row["rc"] == rc for row in manifest["commands"]),
           "wave_b_producer_gate_unverified")
    return verified_json(path, pin["sha256"])


def verify_negative(negative, sha):
    insist(negative.get("candidate_sha256") == sha, "wave_b_negative_candidate_mismatch")
    for key, expected in (("controls", JOINT_CONTROLS), ("body_mount_controls", BODY_MOUNT_CONTROLS)):
        observed = negative.get(key)
        insist(isinstance(observed, dict) and set(observed) == set(expected), "wave_b_negative_roster_mismatch")
        insist(all(isinstance(observed[name], dict) and observed[name].get("expected_reason") == reason
                   and isinstance(observed[name].get("observed_rejections"), list)
                   and reason in observed[name]["observed_rejections"] for name, reason in expected.items()),
               "wave_b_negative_unverified")
    insist(isinstance(negative.get("reason"), str) and negative["reason"], "wave_b_negative_unverified")


def admit(binding_path, expected_sha):
    producer, producer_sha = producer_eligibility()
    binding_path = binding_path.resolve(strict=True)
    data = binding_path.read_bytes()
    insist(hashlib.sha256(data).hexdigest() == expected_sha, "replay_binding_digest_mismatch")
    binding = json.loads(data)
    layout, _ = layout_config()
    clay = read(CLAY / "technical.json")
    insist(clay["status"] == "PASS" and clay["video_sha256"] == digest(CLAY / "take.mp4"),
           "frozen_clay_candidate_unverified")
    insist(binding["schema"] == "sn-c-perf.qualified-replay/v1", "replay_binding_schema")
    insist(binding["clay_movie_sha256"] == clay["video_sha256"], "replay_clay_digest_mismatch")
    scene_pins = binding.get("clay_scene_sha256")
    insist(isinstance(scene_pins, dict) and set(scene_pins) == set(CLAY_SCENES.values())
           and all(isinstance(sha, str) and len(sha) == 64 and set(sha) <= set("0123456789abcdef")
                   for sha in scene_pins.values()), "replay_clay_scene_pins_unverified")
    for name, sha in scene_pins.items():
        insist(clay["artifacts"][name] == sha and digest(CLAY / name) == sha,
               f"replay_frozen_clay_drift: {name}")
    insist(clay["artifacts"]["miss-control.mp4"] == digest(CLAY / "miss-control.mp4"),
           "replay_frozen_clay_drift: miss-control.mp4")
    assembly = pinned(binding["assembly"], JOINT)
    metadata = pinned(binding["assembly_metadata"], JOINT)
    sha = binding["assembly"]["sha256"]
    producer_candidate(producer, assembly, sha)
    producer_artifact(producer, metadata, binding["assembly_metadata"]["sha256"], JOINT_METADATA)
    positive = joint_receipt(binding, producer, "joint_positive", "positive", 0)
    negative = joint_receipt(binding, producer, "joint_negative", "negative", 1)
    insist(positive.get("status") == "PASS" and positive.get("candidate_sha256") == sha,
           "wave_b_positive_unverified")
    verify_negative(negative, sha)
    astra_pin = binding["astra_qualification"]
    verdict = verified_json(pinned(astra_pin, ASTRA), astra_pin["sha256"])
    rcs = verdict.get("gate_rcs")
    insist(verdict.get("unit") == producer["unit"] and verdict.get("verdict") == "PASS"
           and verdict.get("candidate_sha256") == sha and type(verdict.get("triangles")) is int
           and 0 < verdict["triangles"] <= 32000 and rcs == {"positive": 0, "negative": 1}
           and all(type(rc) is int for rc in rcs.values())
           and verdict.get("negative_sha256") == binding["joint_negative"]["sha256"],
           "astra_wave_b_qualification_unverified")
    retarget = pinned(binding["retarget"], JOINT)
    calibration = verified_json(retarget, binding["retarget"]["sha256"])
    insist(calibration.get("schema") == "sn-c-perf.retarget/v1" and calibration.get("assembly_sha256") == sha
           and calibration.get("clay_movie_sha256") == clay["video_sha256"], "assembly_retarget_unbound")
    prod = layout["production_set"]
    stage_script = (ROOT.parent / "layout" / prod["source_script"]).resolve(strict=True)
    stage_metadata = (ROOT.parent / "layout" / prod["source_metadata"]).resolve(strict=True)
    insist(stage_script.is_relative_to(ROOT.parent / "layout") and
           stage_metadata.is_relative_to(ROOT.parent / "layout") and
           digest(stage_script) == prod["source_script_sha256"] and
           digest(stage_metadata) == prod["source_metadata_sha256"], "production_set_pin_mismatch")
    insist(producer_eligibility()[1] == producer_sha, "wave_b_producer_manifest_changed")
    return {"status": "ADMITTED_FOR_REPLAY", "binding_source": str(binding_path), "binding_sha256": expected_sha,
            "joint_manifest_sha256": producer_sha,
            "assembly": str(assembly), "assembly_sha256": sha, "assembly_metadata": str(metadata),
            "assembly_metadata_sha256": binding["assembly_metadata"]["sha256"],
            "retarget": str(retarget), "retarget_sha256": binding["retarget"]["sha256"],
            "triangles": verdict["triangles"],
            "qualification_pins": {key: binding[key] for key in ("joint_positive", "joint_negative", "astra_qualification")},
            "clay_movie_sha256": clay["video_sha256"],
            "clay_scene_sha256": scene_pins,
            "stage_script": str(stage_script), "stage_script_sha256": digest(stage_script),
            "stage_metadata": str(stage_metadata), "stage_metadata_sha256": digest(stage_metadata)}


def verify_proof(proof):
    insist(isinstance(proof, dict) and proof.get("status") == "ADMITTED_FOR_REPLAY"
           and isinstance(proof.get("binding_source"), str) and isinstance(proof.get("binding_sha256"), str),
           "qualified_replay_provenance_unverified")
    live = admit(Path(proof["binding_source"]), proof["binding_sha256"])
    insist(live == proof, "qualified_replay_provenance_unverified")


def run(proof):
    if OUT.is_symlink():
        raise Hold("qualified_replay_output_alias")
    OUT.mkdir(exist_ok=True)
    with (OUT / ".replay.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Hold("qualified_replay_in_progress") from error
        return run_locked(proof)


def run_locked(proof):
    verify_proof(proof)
    if INPUTS.exists():
        insist(read(INPUTS) == proof, "qualified_replay_output_is_bound_to_other_inputs")
    else:
        temporary = INPUTS.with_suffix(".tmp")
        temporary.write_text(json.dumps(proof, sort_keys=True, indent=2) + "\n")
        temporary.replace(INPUTS)
    steps = []
    env = {**os.environ, "PERF_STAGE": OUT.name}
    pipeline = (
        (["/usr/bin/python3", "-IB", str(ROOT / "scope.py"), "qualified"], 0, None),
        (["/usr/bin/python3", "-IB", str(ROOT / "scope.py"), "render"], 0, None),
        ([str(ROOT / "check.sh"), "encode"], 0, None),
        (["/usr/bin/python3", "-IB", str(ROOT / "qualified_delivery.py")], 0, None),
        ([str(ROOT / "check.sh"), "positive"], 0, "evidence/check_positive.json"),
        ([str(ROOT / "check.sh"), "negative"], 1, "evidence/check_negative.json"),
    )
    for args, expected, receipt in pipeline:
        if receipt is None:
            done = subprocess.run(args, cwd=ROOT, env=env)
        else:
            with (OUT / receipt).open("w") as output:
                done = subprocess.run(args, cwd=ROOT, env=env, stdout=output)
        steps.append({"argv": args, "rc": done.returncode, "expected_rc": expected, "receipt": receipt})
        (OUT / "commands.json").write_text(json.dumps(steps, sort_keys=True, indent=2) + "\n")
        if done.returncode != expected:
            if receipt:
                print((OUT / receipt).read_text(), end="")
            if done.returncode == 0:
                raise RuntimeError("qualified_rejection_contrast_accepted")
            return done.returncode
    return 0


def main(argv):
    if not argv or argv[0] not in ("preflight", "run") or len(argv) not in (1, 3):
        raise ValueError("expected preflight or run, followed by binding.json and its SHA-256")
    if len(argv) == 1:
        producer_eligibility()
        raise Hold("wave_b_binding_ausente")
    proof = admit(Path(argv[1]), argv[2])
    if argv[0] == "run":
        return run(proof)
    print(json.dumps(proof, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (Hold, OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        retry = [COMMAND, "preflight", *sys.argv[2:]] if len(sys.argv) == 4 else [COMMAND, "preflight"]
        print(json.dumps({"reason": str(error),
                          "retry_when": "Wave B passes and the orchestrator supplies pinned qualification and retarget binding",
                          "next_command": retry}, sort_keys=True))
        sys.exit(1 if isinstance(error, Hold) else 2)
