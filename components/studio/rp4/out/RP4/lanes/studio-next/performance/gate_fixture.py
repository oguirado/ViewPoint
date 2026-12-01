"""Exercise the qualified receipt gate while the real binding is on hold."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from delivery import (FULL_MISS, MISS, QUALIFIED_ARTIFACTS, ROOT, TAKE, clock, digest,
                      layout_receipt_inputs, observe_refusal, read, require, validate_artifacts, write)
import qualified


def proof_fixture(root, clay, proof):
    root.mkdir(parents=True)
    for name in QUALIFIED_ARTIFACTS:
        path = root / name
        if name in (TAKE.name, MISS.name, FULL_MISS.name):
            shutil.copyfile(clay / name, path)
        else:
            write(path, proof if name == "binding.json" else {"fixture_only": True, "path": name})
    sha = digest(root / TAKE.name)
    tech = {"status": "PASS", "inputs": {**proof, **layout_receipt_inputs()}, "video_sha256": sha,
            "outputs": {"movie": {"path": TAKE.name, "sha256": sha}},
            "artifacts": {name: digest(root / name) for name in QUALIFIED_ARTIFACTS}}
    write(root / "technical.json", tech)
    return tech


def command(argv, *, env=None, cwd=ROOT, expected, reason):
    process = subprocess.run(argv, cwd=cwd, env={**os.environ, **(env or {})},
                             text=True, capture_output=True, check=False)
    if process.returncode != expected:
        raise RuntimeError(f"expected {expected}, got {process.returncode} from {argv}: "
                           f"{process.stdout} {process.stderr}")
    output = json.loads(process.stdout)
    require(output.get("reason") == reason and output.get("retry_when") and output.get("next_command"),
            f"wrong refusal for {argv}: {output}")
    return {"argv": argv, "rc": process.returncode, "response": output}


def held(action, reason):
    try:
        action()
    except qualified.Hold as error:
        if str(error) == reason:
            return reason
        raise
    raise RuntimeError(f"qualified control accepted: {reason}")


def producer_controls(root, clay_source):
    joint, astra = root / "joint-prototype", root / "astra-verdicts"
    clay = root / "frozen-clay"
    clay.mkdir()
    for name in (TAKE.name, MISS.name, "technical.json", *qualified.CLAY_SCENES.values()):
        shutil.copyfile(clay_source / name, clay / name)
    scene_pins = {name: digest(clay / name) for name in qualified.CLAY_SCENES.values()}
    paths = {"assembly": joint / qualified.JOINT_ASSEMBLY, "assembly_metadata": joint / qualified.JOINT_METADATA,
             "joint_positive": joint / "evidence/check-positive.json",
             "joint_negative": joint / "evidence/check-negative.json", "retarget": joint / "retarget.json",
             "astra_qualification": astra / "qualification.json"}
    write(paths["assembly"], {"fixture_only": True})
    write(paths["assembly_metadata"], {"fixture_only": True})
    sha = digest(paths["assembly"])
    candidate_pin = joint / qualified.JOINT_CANDIDATE_PIN
    movie_sha = digest(clay / TAKE.name)
    write(paths["joint_positive"], {"status": "PASS", "candidate_sha256": sha})
    write(paths["retarget"], {"schema": "sn-c-perf.retarget/v1", "assembly_sha256": sha,
                              "clay_movie_sha256": movie_sha})
    controls = {key: {name: {"expected_reason": code, "observed_rejections": [code]}
                      for name, code in roster.items()}
                for key, roster in (("controls", qualified.JOINT_CONTROLS),
                                    ("body_mount_controls", qualified.BODY_MOUNT_CONTROLS))}
    negative = {"candidate_sha256": sha, "reason": "test fixture", **controls}
    producer = {"schema": "sn-c-joint.manifest.v1", "unit": "SN-C-JOINT", "provisional": False,
                "verdicts": {"geometry": "PASS", "production": "PASS", "full_template_qualification": "PASS"},
                "commands": [{"argv": ["./check.sh", mode], "rc": rc,
                              "receipt": paths[f"joint_{mode}"].relative_to(joint).as_posix()}
                             for mode, rc in (("positive", 0), ("negative", 1))]}
    binding = root / "request.json"

    def prepare(negative_receipt, *, inventory_sha=sha, candidate_sha=sha):
        write(paths["joint_negative"], negative_receipt)
        write(candidate_pin, {"file": qualified.JOINT_ASSEMBLY, "sha256": candidate_sha,
                              "bytes": paths["assembly"].stat().st_size})
        write(paths["astra_qualification"], {"unit": producer["unit"], "verdict": "PASS",
                                              "candidate_sha256": sha, "triangles": 31262,
                                              "gate_rcs": {"positive": 0, "negative": 1},
                                              "negative_sha256": digest(paths["joint_negative"])})
        pins = {key: {"path": str(path), "sha256": digest(path)} for key, path in paths.items()}
        producer["files"] = [{"path": path.relative_to(joint).as_posix(),
                              "sha256": inventory_sha if key == "assembly" else pins[key]["sha256"]}
                             for key, path in paths.items() if path.is_relative_to(joint)]
        producer["files"].append({"path": qualified.JOINT_CANDIDATE_PIN, "sha256": digest(candidate_pin)})
        write(joint / "MANIFEST.json", producer)
        write(binding, {"schema": "sn-c-perf.qualified-replay/v1", "clay_movie_sha256": movie_sha,
                        "clay_scene_sha256": scene_pins, **pins})

    def admit():
        return qualified.admit(binding, digest(binding))

    with patch.multiple(qualified, JOINT=joint, ASTRA=astra, CLAY=clay):
        prepare(negative)
        proof = admit()
        qualified.verify_proof(proof)
        producer["verdicts"]["production"] = "WITHHELD"
        write(joint / "MANIFEST.json", producer)
        observed = {"bound_withheld": held(admit, "joint_prototype_hold"),
                    "previously_admitted_now_withheld": held(lambda: qualified.verify_proof(proof),
                                                             "joint_prototype_hold")}
        producer["verdicts"]["production"] = "PASS"
        prepare(negative)
        legacy = read(binding)
        del legacy["clay_scene_sha256"]
        write(binding, legacy)
        observed["legacy_unpinned_scenes"] = held(admit, "replay_clay_scene_pins_unverified")
        prepare(negative)
        for name in scene_pins:
            changed = clay / name
            changed.write_bytes(changed.read_bytes() + b"fixture drift")
            local_receipt = read(clay / "technical.json")
            local_receipt["artifacts"][name] = digest(changed)
            write(clay / "technical.json", local_receipt)
            require(digest(clay / TAKE.name) == movie_sha, "fixture_movie_changed")
            observed[f"repinned_local_{name}"] = held(admit, f"replay_frozen_clay_drift: {name}")
            shutil.copyfile(clay_source / name, changed)
            shutil.copyfile(clay_source / "technical.json", clay / "technical.json")
        prepare(negative, inventory_sha="0" * 64)
        observed["different_producer_candidate"] = held(admit, "wave_b_producer_artifact_mismatch")
        prepare(negative, candidate_sha="0" * 64)
        observed["different_producer_candidate_pin"] = held(admit, "wave_b_producer_candidate_mismatch")
        for name, candidate, reason in (
            ("legacy_unbound_negative", {key: value for key, value in negative.items() if key != "candidate_sha256"},
             "wave_b_negative_candidate_mismatch"),
            ("negative_for_other_candidate", {**negative, "candidate_sha256": "0" * 64},
             "wave_b_negative_candidate_mismatch"),
            ("incomplete_geometry_roster", {**negative, "controls": {
                key: row for key, row in controls["controls"].items() if key != "tipped"}},
             "wave_b_negative_roster_mismatch"),
            ("incomplete_body_mount_roster", {**negative, "body_mount_controls": {
                key: row for key, row in controls["body_mount_controls"].items() if key != "R.hip"}},
             "wave_b_negative_roster_mismatch"),
            ("self_declared_wrong_reason", {**negative, "controls": {
                **controls["controls"], "tipped": {"expected_reason": "wrong", "observed_rejections": ["wrong"]}}},
             "wave_b_negative_unverified"),
        ):
            prepare(candidate)
            observed[name] = held(admit, reason)
    return {"positive": proof["status"], "observed_rejections": observed}


def entrypoint_controls(root, clay, proof, tech):
    with tempfile.TemporaryDirectory(prefix=".missing-miss-", dir=ROOT) as scratch:
        stage = Path(scratch)
        shutil.copyfile(clay / TAKE.name, stage / TAKE.name)
        write(stage / "review/receipt.json", read(clay / "review/receipt.json"))
        missing = command(["./check.sh", "package"], env={"PERF_STAGE": stage.name}, expected=1,
                          reason="matched_miss_ausente")
        missing["retained_hit_sha256"] = digest(stage / TAKE.name)
        blocked = read(stage / "review/receipt.json")
        missing["status_after_refusal"] = blocked["status"]
        require(missing["retained_hit_sha256"] == tech["video_sha256"]
                and missing["status_after_refusal"] == "HOLD" and "blind_pair" not in blocked,
                "interrupted_package_published_readiness")
    lane = root / "standalone"
    stage = lane / "qualified-replay"
    fixture = proof_fixture(stage, clay, proof)
    validate_artifacts(fixture, stage, proof)
    shutil.copytree(clay / "review", stage / "review")
    receipt = read(stage / "review/receipt.json")
    receipt["matched_miss"]["path"] = str(stage / FULL_MISS.name)
    receipt["matched_miss"]["technical_crop"]["path"] = str(stage / MISS.name)
    write(stage / "review/receipt.json", receipt)
    for name in ("check.sh", "delivery.py", "qualified.py", "perf_paths.py", "stance.py", "contact_plan.json"):
        shutil.copy2(ROOT / name, lane / name)
    provenance = command(["./check.sh", "positive"], cwd=lane, env={"PERF_STAGE": stage.name},
                         expected=1, reason="qualified_replay_provenance_unverified")
    return {"missing_matched_miss_package": missing, "standalone_fixture_only_proof": provenance}


def main():
    clay = ROOT / "layout-replay"
    proof = {"status": "ADMITTED_FOR_REPLAY", "fixture_only": True}
    with tempfile.TemporaryDirectory(dir=clay / ".runtime") as temp:
        scratch = Path(temp)
        root = scratch / "artifact-roster"
        tech = proof_fixture(root, clay, proof)
        sha = digest(root / TAKE.name)
        require(clock(root / TAKE.name, 288)["decoded_frames"] == 288, "fixture_hit_is_invalid")
        validate_artifacts(tech, root, proof)
        observed = {}
        for name in (FULL_MISS.name, MISS.name, "miss.blend", "evidence/qualified_miss.json"):
            reduced = {key: value for key, value in tech["artifacts"].items() if key != name}
            observed[name] = observe_refusal(
                lambda: validate_artifacts({**tech, "artifacts": reduced}, root, proof), "artifact_roster_mismatch")
        observed["wrong_binding"] = observe_refusal(
            lambda: validate_artifacts(tech, root, {**proof, "fixture_only": False}), "qualified_receipt_binding_mismatch")
        (root / FULL_MISS.name).unlink()
        observed["missing_matched_miss_file"] = observe_refusal(
            lambda: validate_artifacts(tech, root, proof), f"artifact_digest_mismatch: {FULL_MISS.name}")
        require(digest(root / TAKE.name) == sha, "fixture_hit_changed")
        admission = producer_controls(scratch, clay)
        entrypoints = entrypoint_controls(scratch, clay, proof, tech)
    print(json.dumps({"status": "PASS", "scope": "receipt and admission fixtures", "valid_hit_sha256": sha,
                      "observed_rejections": observed, "producer": admission, "entrypoints": entrypoints},
                     sort_keys=True))


if __name__ == "__main__":
    main()
