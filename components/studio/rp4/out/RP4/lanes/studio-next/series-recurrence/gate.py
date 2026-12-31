# SPDX-License-Identifier: AGPL-3.0-only
"""Run standalone positive and negative series package controls."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import warnings
import zipfile
from pathlib import Path

from fixture import DRIVE, LOCAL, adapter_readback, build, put_json, sample_inventory
from series_contract import canonical, digest, file_digest, read_json
from series import rejection

HERE = Path(__file__).resolve().parent
ENV = {key: value for key, value in os.environ.items() if key == "PATH"}
ENV.update(LC_ALL="C.UTF-8", LANG="C.UTF-8", TZ="UTC", PYTHONDONTWRITEBYTECODE="1")


def expect(condition, label):
    if not condition:
        raise RuntimeError(label)


class Gate:
    def __init__(self, root):
        self.root = root
        self.fixture = build(root / "fixture")
        self.project = Path(self.fixture["project"])
        self.model = read_json(self.project)
        self.policy = Path(self.fixture["policy"])
        self.runner = root / "runner"
        self.runner.mkdir()
        for name in ("series.py", "series_contract.py", "series_rights.py"):
            shutil.copyfile(HERE / name, self.runner / name)
        self.out = root / "archives"
        self.out.mkdir()
        self.assertions = []

    def flags(self, destination=LOCAL, policy=None, evidence=None, inventory=None):
        policy = policy or self.policy
        result = ["--policy", policy, "--policy-sha256", file_digest(policy),
                  "--evidence", evidence or self.fixture["evidence"], "--destination", destination,
                  "--fixture"]
        if inventory is not None:
            result.extend(["--inventory", inventory])
        return result

    def call(self, *args, reason=None, command=None, success=None):
        proc = subprocess.run([sys.executable, "-E", "-s", "-B", str(self.runner / "series.py"),
                               *(str(arg) for arg in args)], cwd=self.runner, env=ENV,
                              capture_output=True, check=False, timeout=15)
        label = command or args[0]
        try:
            result = json.loads(proc.stdout)
        except ValueError as exc:
            raise RuntimeError(f"{label}: rc={proc.returncode}, stderr={proc.stderr!r}") from exc
        expected = 1 if reason else 0
        expect(proc.returncode == expected,
               f"{label}: rc={proc.returncode}, output={result}, stderr={proc.stderr!r}")
        if reason:
            expect(result.get("reason") == reason and result.get("retry_when")
                   and result.get("next_command"), f"{label}: {result}")
        if success is not None:
            expect(success(result), f"{label}: {result}")
        self.assertions.append({"command": label, "rc": proc.returncode, **({"reason": reason} if reason else {})})
        return result

    def exports(self, *args, reason=None, destination=LOCAL, flags=None, command=None, project=None,
                output=None):
        return self.call("export", "--project", project or self.project, "--output", output or self.out,
                         *(flags or self.flags(destination)), *args, reason=reason, command=command)

    def imports(self, package, pin, into, *args, flags=None, reason=None, command=None):
        return self.call("import", "--archive", package, "--snapshot-sha256", pin, "--into", into,
                         *(flags or self.flags()), *args, reason=reason, command=command)

    def modified_project(self, label, edit):
        project = copy.deepcopy(self.model)
        edit(project)
        path = self.project.with_name(f"{label}.json")
        put_json(path, project)
        return path

    def changed_policy(self, label, edit):
        policy = read_json(self.policy)
        edit(policy)
        path = self.policy.with_name(f"{label}.json")
        put_json(path, policy)
        return path

    def verify_restored(self, root):
        expected = {asset["path"]: asset["sha256"] for asset in self.model["assets"].values()}
        expected["project.json"] = self.fixture["project_sha256"]
        observed = {path.relative_to(root).as_posix(): file_digest(path)
                    for path in root.rglob("*") if path.is_file()}
        expect(expected == observed, "cold restore tree mismatch")
        return observed


def positive(g):
    g.call("check", "--project", g.project, success=lambda row: row["episodes"] == row["shots"] == 2)
    flags = g.flags()
    g.call("rights", "--project", g.project, "--limit", 20, *flags,
           success=lambda row: row["status"] == {"eligible": 6}
           and row["provenance"] == {"cc0-mocap": 1, "factory-cleared": 5})
    inventory = g.root / "curation.sqlite3"
    inventory_pin = sample_inventory(inventory)
    policy = g.changed_policy("indexed-policy", lambda row: row.update(inventory_sha256=inventory_pin))
    indexed = g.flags(policy=policy, inventory=inventory)
    g.call("search", "--project", g.project, "--query", "workshop", *indexed,
           success=lambda row: row["status"] == {"eligible": 1, "withheld": 2})
    g.call("search", "--project", g.project, "--query", "workshop", "--eligible-only", *indexed,
           success=lambda row: [a["id"] for a in row["assets"]] == ["walk-motion"])
    g.call("resolve", "--project", g.project, "--asset-id", "walk-motion", *indexed,
           success=lambda row: row["status"] == "eligible" and row["provenance"] == "cc0-mocap")
    exported = g.exports()
    replay_dir = g.root / "replay-export"
    replay_dir.mkdir()
    replay = g.exports(output=replay_dir, command="deterministic export to fresh directory")
    expect(exported["archive_sha256"] == replay["archive_sha256"]
           and exported["snapshot_sha256"] == replay["snapshot_sha256"], "export is nondeterministic")
    replay_same = g.exports(command="idempotent export into occupied directory")
    expect(replay_same == exported, "same-destination export changed receipt")
    drive_root = g.root / "drive-mount"
    drive_root.mkdir()
    (drive_root / "series").mkdir()
    drive_package = g.exports("--drive-root", drive_root, destination=DRIVE, output="series")
    cold_inputs = g.root / "cold-inputs"
    cold_inputs.mkdir()
    archive = cold_inputs / Path(exported["archive"]).name
    shutil.copyfile(exported["archive"], archive)
    shutil.copyfile(g.policy, cold_inputs / "policy.json")
    evidence = cold_inputs / "evidence"
    shutil.copytree(g.fixture["evidence"], evidence)
    shutil.rmtree(g.project.parent)
    shutil.rmtree(g.out)
    (g.root / "restore").mkdir()
    cold = g.root / "restore"
    g.imports(archive, exported["snapshot_sha256"], cold, flags=g.flags(
        policy=cold_inputs / "policy.json", evidence=evidence), command="cold restore")
    restored = g.verify_restored(cold)
    readback = g.root / "readback.json"
    put_json(readback, adapter_readback(cold, g.model))
    g.call("check", "--project", cold / "project.json", "--readback", readback,
           command="independent fixture readback")
    drive_cold = g.root / "drive-restore"
    g.imports(f"series/{Path(drive_package['archive']).name}", drive_package["snapshot_sha256"],
              drive_cold, "--drive-root", drive_root, flags=g.flags(DRIVE), command="mounted Drive transport")
    expect(g.verify_restored(drive_cold) == restored, "Drive restore tree mismatch")
    return {"episodes": exported["episodes"], "shots": exported["shots"],
            "assets": exported["assets"], "objects": exported["objects"], "bytes": exported["bytes"],
            "archive_sha256": exported["archive_sha256"], "snapshot_sha256": exported["snapshot_sha256"],
            "drive_snapshot_sha256": drive_package["snapshot_sha256"], "restored_files": len(restored)}


def mutate_archive(source, target, *, omit=None, replace=None, extra=None):
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, "w") as altered:
        for info in original.infolist():
            if info.filename != omit:
                data = original.read(info)
                if info.filename == replace:
                    data += b" changed"
                altered.writestr(info, data)
        if extra:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                altered.writestr(extra, b"unexpected")


def negative(g):
    def first(project):
        return project["episodes"][0]["shots"][0]

    for label, reason, edit in (
        ("stale-character", "character_version_mismatch",
         lambda project: first(project)["characters"][0].update(version="v0")),
        ("stale-set", "set_version_mismatch", lambda project: first(project)["set"].update(version="v0")),
        ("unversioned-palette-change", "character_version_mismatch",
         lambda project: project["bible"]["characters"][0]["palette"].update(coat="#FF0000")),
        ("unlisted-motion", "motion_not_allowed",
         lambda project: first(project)["characters"][0].update(motion="absent")),
        ("path-traversal", "invalid_asset_path", lambda project: project["assets"]["atlas"].update(path="../atlas")),
    ):
        g.call("check", "--project", g.modified_project(label, edit), reason=reason, command=label)
    adapter = adapter_readback(g.project.parent, g.model)
    adapter["axes"].pop("up")
    readback = g.root / "lost-axes.json"
    put_json(readback, adapter)
    g.call("check", "--project", g.project, "--readback", readback,
           reason="adapter_axes_mismatch", command="adapter loses up axis")
    no_grant = g.changed_policy("no-grant", lambda row: row["grants"].pop("atlas"))
    g.exports(flags=g.flags(policy=no_grant), reason="rights_evidence_absent", command="unknown asset rights")
    wrong_evidence = g.root / "wrong-evidence"
    shutil.copytree(g.fixture["evidence"], wrong_evidence)
    atlas_receipt = read_json(g.policy)["grants"]["atlas"]["receipt"]
    (wrong_evidence / atlas_receipt).write_bytes(b"mutated receipt")
    g.exports(flags=g.flags(evidence=wrong_evidence), reason="rights_evidence_digest_mismatch",
              command="wrong provenance evidence bytes")
    uncleared = g.root / "uncleared-evidence"
    shutil.copytree(g.fixture["evidence"], uncleared)
    generation = read_json(uncleared / atlas_receipt)
    source_pin, clearance_pin = next(iter(generation["inputs"].items()))
    clearance = read_json(uncleared / clearance_pin)
    clearance["destinations"] = [DRIVE]
    clearance_pin = digest(canonical(clearance))
    put_json(uncleared / clearance_pin, clearance)
    generation["inputs"][source_pin] = clearance_pin
    proof_pin = digest(canonical(generation))
    put_json(uncleared / proof_pin, generation)
    restricted = g.changed_policy("uncleared", lambda row: row["grants"]["atlas"].update(receipt=proof_pin))
    g.exports(flags=g.flags(policy=restricted, evidence=uncleared), reason="input_not_cleared",
              command="asset grant with uncleared factory input")
    drive_policy = g.changed_policy("local-only", lambda row: row["grants"]["atlas"].update(destinations=[LOCAL]))
    g.exports(flags=g.flags(DRIVE, policy=drive_policy), reason="grant_destination_mismatch",
              command="local grant refused on Drive")
    g.exports("--drive-root", g.root, reason="drive_not_allowed", command="Drive argument on local route")
    wrong_pin = g.flags()
    wrong_pin[3] = "0" * 64
    g.exports(flags=wrong_pin, reason="policy_digest_mismatch", command="untrusted policy pin")
    atlas = g.project.parent / g.model["assets"]["atlas"]["path"]
    original_bytes = atlas.read_bytes()
    atlas.write_bytes(original_bytes + b"tampered")
    g.exports(reason="asset_digest_mismatch", command="source asset byte mutation")
    atlas.write_bytes(original_bytes)
    expect(not list(g.out.iterdir()), "failed exports left a package")
    exported = g.exports(command="prepare immutable archive for negative import controls")
    source, pin = Path(exported["archive"]), exported["snapshot_sha256"]
    target = g.root / "empty"
    target.mkdir()
    revoked = g.changed_policy("revoked", lambda row: row["grants"]["atlas"].update(status="revoked"))
    g.imports(source, pin, target, flags=g.flags(policy=revoked), reason="grant_revoked",
              command="revoke atlas after export")
    g.imports(source, "0" * 64, target, reason="snapshot_digest_mismatch", command="wrong external snapshot pin")
    blob = "objects/" + g.model["assets"]["atlas"]["sha256"]
    for label, reason, changes in (
        ("missing-atlas", "archive_object_missing", {"omit": blob}),
        ("mutated-atlas", "archive_object_digest_mismatch", {"replace": blob}),
        ("extra-entry", "archive_unexpected_entry", {"extra": "../outside"}),
        ("duplicate-entry", "archive_duplicate_entry", {"extra": "snapshot.json"}),
    ):
        mutated = g.root / f"{label}.zip"
        mutate_archive(source, mutated, **changes)
        g.imports(mutated, pin, target, reason=reason, command=label)
    expect(not list(target.iterdir()), "failed imports dirtied empty target")
    (target / "owned").write_bytes(b"keep")
    g.imports(source, pin, target, reason="restore_root_not_empty", command="occupied restore root")
    expect((target / "owned").read_bytes() == b"keep", "restore modified occupied target")
    return {"intended_rejections": sum(row["rc"] == 1 for row in g.assertions)}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("positive", "negative"):
        rejection("invalid_gate_mode", "use ./check.sh positive or ./check.sh negative")
        return 2
    mode = sys.argv[1]
    try:
        with tempfile.TemporaryDirectory(prefix=".series-check-", dir=HERE) as work:
            gate = Gate(Path(work))
            result = positive(gate) if mode == "positive" else negative(gate)
            print(json.dumps({"gate": mode, "status": "pass", **result,
                              "commands": gate.assertions}, sort_keys=True))
    except Exception as exc:
        rejection("gate_harness_error", str(exc))
        return 2
    return 0 if mode == "positive" else 10


if __name__ == "__main__":
    sys.exit(main())
