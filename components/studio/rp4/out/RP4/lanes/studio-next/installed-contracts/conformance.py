# SPDX-License-Identifier: AGPL-3.0-only
"""Clean-prefix conformance gate and targeted refusal controls."""

import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ENV = {"PATH": os.defpath, "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "TZ": "UTC"}
SLOTS = set("generate refine topology uv_texture parts rig motion render cad_code collision physics "
            "procedural scene_compose denoise texture layout episode conform sound captions library".split())
REFUSAL_FIELDS = {"reason", "retry_when", "next_command"}


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n").encode()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_bytes(encoded(value))
    return {"path": path.name, "sha256": digest(path)}


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def cli(entry, cwd, flags, request=None, *, reason=None):
    process = subprocess.run([str(entry), *flags], input=encoded(request) if request is not None else b"",
                             capture_output=True, cwd=cwd, env=ENV, timeout=15)
    value = json.loads(process.stdout)
    if reason is None:
        require(process.returncode == 0, f"{flags[0]} refused: {value}")
    else:
        require(process.returncode == 1 and REFUSAL_FIELDS <= value.keys() and value["reason"] == reason,
                f"{flags[0]} did not give the intended refusal {reason}: {value}")
    return value


def request_for(slot, entry, inputs=None):
    if inputs is None:
        inputs = [
            {"role": role, "text": "carry"} if role in {"text", "prompt"}
            else {"role": role, "path": role + ".json", "sha256": "b" * 64, "media_type": "application/json"}
            for role in entry["input_roles"][0]
        ]
    return {
        "schema": entry["contract"], "kind": "request", "slot": slot, "request_id": "fixture-" + slot,
        "provider_id": "viewpoint-library-fixture", "provider_revision": "fixture-v1", "inputs": inputs,
        "params": {}, "context": {"timeout_s": 10, "policy_sha256": "a" * 64, "toolchain_sha256": "c" * 64},
    }


class Fixture:
    def __init__(self, directory):
        self.cwd = directory / "empty"
        self.cwd.mkdir()
        self.prefix = directory / "prefix"
        install = subprocess.run([str(HERE / "install.sh"), str(self.prefix)], capture_output=True,
                                 cwd=self.cwd, env=ENV, timeout=15)
        require(install.returncode == 0, "offline install failed: " + install.stdout.decode())
        self.entry = self.prefix / "bin/viewpoint-studio"
        self.payload = self.prefix / "lib/viewpoint-studio"
        self.assets = directory / "artifacts"
        self.assets.mkdir()
        self.config = directory / "config"
        self.config.mkdir()
        self.profile_path = self.config / "profile.json"
        self.provider = self.config / "library_provider.py"
        shutil.copy2(HERE / "examples/library_provider.py", self.provider)
        for name in ("catalog.json", "destination-policy.json"):
            shutil.copyfile(HERE / "examples" / name, self.assets / name)
        self.profile = json.loads((HERE / "examples/provider-profile.example.json").read_bytes())
        binding = self.profile["providers"][0]
        executable = Path(shutil.which("python3", path=ENV["PATH"])).resolve(strict=True)
        binding["executable"]["sha256"] = digest(self.provider)
        binding["runtime"] = {"path": str(executable), "sha256": digest(executable)}
        self.baseline = self.call("--list-capabilities")
        require(set(self.baseline["slots"]) == SLOTS, "incorrect studio slot set")
        for name, expected in (("af.generate", False), ("af.publish", True)):
            operation = next(row for row in self.baseline["factory_operations"] if row["name"] == name)
            require(operation["operator_only"] is expected, "legacy authority changed")
        self.request = request_for("library", self.baseline["slots"]["library"], [
            {"role": "text", "text": "carry lift"},
            *({"role": role, "path": name, "sha256": digest(self.assets / name), "media_type": "application/json"}
              for role, name in (("catalog", "catalog.json"), ("destination_policy", "destination-policy.json"))),
        ])
        self.request["context"]["policy_sha256"] = digest(self.assets / "destination-policy.json")

    def call(self, *flags, request=None, reason=None):
        return cli(self.entry, self.cwd, list(flags), request, reason=reason)

    def profile_flags(self, profile=None):
        pin = write(self.profile_path, self.profile if profile is None else profile)
        return ["--profile", str(self.profile_path), "--profile-sha256", pin["sha256"],
                "--artifact-root", str(self.assets)]

    def run(self, flags):
        return self.call("--run", *flags, request=self.request)

    def review(self, run):
        result = run["result"]
        [output] = result["outputs"]
        outcome = json.loads((self.assets / output["path"]).read_bytes())
        require(outcome == {"eligible": ["demo-crate"]}, "independent fixture reader disagreed")
        [receipt] = result["receipts"]
        note = json.loads((self.assets / receipt["path"]).read_bytes())
        require(note == {"eligible_assets_sha256": output["sha256"], "request_id": self.request["request_id"]},
                "provider receipt disagrees with reopened artifact")
        return {
            "schema": "vp.studio.qualification/v1", "verdict": "ACCEPT", "slot": "library",
            "profile_id": self.profile["profile_id"], "registry_sha256": run["registry_sha256"],
            **run["provider"], "reviewer_id": "conformance-library-reader",
            "request_sha256": hashlib.sha256(encoded(self.request)).hexdigest(),
            "result_sha256": hashlib.sha256(encoded(result)).hexdigest(),
        }

    def verify_mcp(self, manifest, flags, capability, run):
        messages = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "vp_studio_capabilities"}},
            {"id": 4, "method": "tools/call",
             "params": {"name": "vp_studio_dry_run", "arguments": {"request": self.request}}},
            {"id": 5, "method": "tools/call",
             "params": {"name": "vp_studio_run", "arguments": {"request": self.request}}},
            {"id": 6, "method": "tools/call",
             "params": {"name": "vp_studio_dry_run", "arguments": {"request": {}}}},
        ]
        outcome = subprocess.run([str(self.entry), "--mcp", *flags, "--require-qualified"],
                                 input=b"".join(encoded({"jsonrpc": "2.0", **item}) for item in messages),
                                 capture_output=True, cwd=self.cwd, env=ENV, timeout=15)
        require(outcome.returncode == 0, "MCP stdio failed")
        rows = [json.loads(line) for line in outcome.stdout.splitlines()]
        require([row["id"] for row in rows] == list(range(1, 7)), "unexpected MCP response framing")
        require(rows[0]["result"]["protocolVersion"] == "2025-06-18", "MCP version negotiation failed")
        require(rows[1]["result"]["tools"] == manifest["tools"], "MCP tools differ from the manifest")
        for row, expected in zip(rows[2:5], (capability, self.call("--dry-run", request=self.request), run)):
            require(row["result"]["isError"] is False
                    and json.loads(row["result"]["content"][0]["text"]) == expected, "CLI and MCP receipts differ")
        failure = rows[5]["result"]
        require(failure["isError"] is True
                and json.loads(failure["content"][0]["text"])["reason"] == "request_invalid",
                "MCP did not preserve the request refusal")


def positive(fixture):
    slots = fixture.baseline["slots"]
    for name, entry in slots.items():
        require([entry[key] for key in ("declared", "dry_run", "runnable", "qualified")]
                == [True, True, False, False], "an unconfigured slot claimed live proof")
        receipt = fixture.call("--dry-run", request=request_for(name, entry))
        require(receipt["status"] == "VALIDATED" and receipt["slot"] == name, "typed dry run failed")
    manifest = fixture.call("--mcp-manifest")
    require(manifest["registry_sha256"] == fixture.baseline["registry_sha256"]
            and manifest["slots"] == sorted(slots), "MCP manifest differs from CLI inventory")
    flags = fixture.profile_flags()
    live = fixture.call("--list-capabilities", *flags)["slots"]["library"]
    require(live["runnable"] is True and live["qualified"] is False, "runnable and qualified collapsed")
    result = fixture.run(flags)
    qualification = fixture.review(result)
    fixture.profile["qualifications"]["library"] = write(fixture.config / "review.json", qualification)
    flags = fixture.profile_flags()
    approved = fixture.call("--list-capabilities", *flags)
    require(approved["slots"]["library"]["qualified"] is True, "fixture approval was not exposed")
    require(sum(row["qualified"] for row in approved["slots"].values()) == 1, "fixture scope escaped its slot")
    qualified_run = fixture.call("--run", *flags, "--require-qualified", request=fixture.request)
    require(result["result"] == qualified_run["result"] and qualified_run["qualification"]["scope"] == "library-fixture",
            "fixture result or qualification scope drifted")
    fixture.verify_mcp(manifest, flags, approved, qualified_run)
    return {"status": "PASS_INSTALLED_CONTRACTS", "registry_sha256": manifest["registry_sha256"],
            "declared_slots": len(slots), "typed_dry_runs": len(slots),
            "legacy_operations": len(fixture.baseline["factory_operations"]),
            "unconfigured_runnable": 0, "unconfigured_qualified": 0,
            "fixture_runnable": 1, "fixture_qualified": 1, "mcp_tools": len(manifest["tools"]),
            "fixture_request_sha256": qualification["request_sha256"],
            "fixture_result_sha256": qualification["result_sha256"],
            "fixture_review_sha256": fixture.profile["qualifications"]["library"]["sha256"]}


def negative(fixture):
    observed = {}

    def reject(label, *flags, reason, request=None):
        observed[label] = fixture.call(*flags, request=request, reason=reason)["reason"]

    for name, relative in (("stale_registry", "registry.json"), ("stale_mcp_manifest", "mcp-manifest.json"),
                           ("stale_handler", "viewpoint/handlers.py")):
        path = fixture.payload / relative
        original = path.read_bytes()
        try:
            path.write_bytes(original + b"\n")
            reject(name, "--list-capabilities", reason="registry_stale")
        finally:
            path.write_bytes(original)
    reject("wrong_harness_pin", "--list-capabilities", "--expect-registry", "a" * 64, reason="registry_stale")
    flags = fixture.profile_flags()
    original = fixture.provider.read_bytes()
    try:
        fixture.provider.write_bytes(b"raise SystemExit(89)\n")
        reject("substituted_provider", "--list-capabilities", *flags, reason="executable_mismatch")
        reject("substituted_provider_dispatch", "--run", *flags, request=fixture.request, reason="executable_mismatch")
    finally:
        fixture.provider.write_bytes(original)
    profile = copy.deepcopy(fixture.profile)
    profile["providers"][0]["runtime"]["path"] = "missing-python"
    reject("missing_runtime", "--list-capabilities", *fixture.profile_flags(profile), reason="runtime_missing")
    profile["providers"][0]["runtime"]["path"] = shutil.which("sh", path=ENV["PATH"])
    reject("substituted_runtime", "--list-capabilities", *fixture.profile_flags(profile), reason="runtime_mismatch")
    flags = fixture.profile_flags()
    reject("without_profile", "--run", request=fixture.request, reason="provider_unbound")
    reject("without_review", "--run", *flags, "--require-qualified", request=fixture.request, reason="qualification_absent")
    wrong_request = copy.deepcopy(fixture.request)
    wrong_request["provider_revision"] = "other-v1"
    reject("wrong_provider_revision", "--run", *flags, request=wrong_request, reason="provider_revision_mismatch")
    malformed = copy.deepcopy(fixture.request)
    malformed["inputs"].pop()
    reject("wrong_input_roles", "--dry-run", request=malformed, reason="request_invalid")
    changed = copy.deepcopy(fixture.request)
    changed["inputs"][1]["sha256"] = "a" * 64
    reject("changed_input_digest", "--run", *flags, request=changed, reason="input_artifact_mismatch")
    receipt = fixture.review(fixture.run(flags))
    receipt["registry_sha256"] = "a" * 64
    fixture.profile["qualifications"]["library"] = write(fixture.config / "wrong-review.json", receipt)
    reject("wrong_qualification_binding", "--list-capabilities", *fixture.profile_flags(),
           reason="qualification_binding_mismatch")
    return {"reason": "negative_controls_rejected", "retry_when": "a clean installation is requested",
            "next_command": ["./check.sh", "positive"], "observed_count": len(observed), "observed": observed}


def main():
    try:
        require(len(sys.argv) == 2 and sys.argv[1] in {"positive", "negative"}, "choose positive or negative")
        mode = sys.argv[1]
        with tempfile.TemporaryDirectory(prefix=".check-", dir=HERE) as scratch:
            fixture = Fixture(Path(scratch))
            result = positive(fixture) if mode == "positive" else negative(fixture)
        print(encoded(result).decode().strip())
        return 0 if mode == "positive" else 1
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, StopIteration, subprocess.SubprocessError) as exc:
        print(encoded({"reason": "conformance_harness_error", "retry_when": str(exc),
                       "next_command": ["./check.sh", "positive"]}).decode().strip())
        return 2


if __name__ == "__main__":
    sys.exit(main())
