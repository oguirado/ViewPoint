#!/usr/bin/python3
"""Read-only R3 install preflight: refuse to align the four installed records on stale or placeholder pins.

Checks the installed fcbootl-next service record, the livedrv-B5 owner and desk profile, the
ARM64 setup registry, the extracted VM closure and the registered source against one pins
document. Nothing is written, no key is opened, no Tools request is sent and no service is
touched. Exit 0 means every record already agrees with the pins; exit 1 lists the blockers.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b5_desk_preflight as preflight  # noqa: E402

SCHEMA = "vp.b5_r3_install_pins/v1"
PINS = ("schema", "main_revision", "tools_revision", "image_id", "closure_dir", "closure_manifest_sha256",
        "driver_sha256", "launcher_sha256", "srf_vm_entry_sha256", "runtime_sha256", "config_sha256",
        "guardian_jcs_sha256", "profile_sha256", "registry_sha256")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}\Z")
ENTRYPOINT = "/usr/local/bin/identity-entrypoint.sh"
# Operation citation spans in the pinned driver: each is one top-level function's AST node.
SPANS = {"add": (1040, 1641, "def open_desk("), "stop": (2012, 2157, "def stop_desk(")}
JCS_MODE = "jcs-sha256"
ADAPTER_MAP = preflight.ADAPTER_MAP
RELATIVE = {
    "driver": "daemon-adapter/tools/b5_desk_driver.py",
    "launcher": "daemon-adapter/internal/headless/qemu_desk_launch.py",
    "cli": "agents/metaviewer_agents/mvctl.py",
    "mcp": "hackathon/mcp/vp_mcp/vp_mcp.py",
    "opensuperficies": "components/OpenSuperficies",
}
STATE = {"service": "viewpoint-tools/fcbootl-next/service.json", "owner": "viewpoint-main/livedrv-B5/owner.json",
         "profile": "viewpoint-main/livedrv-B5/desk-notepad-vm.json"}
REGISTRY = "metaviewer/capsules/arm64/setup.json"
BUILD_TIMEOUT = 300


def placeholder(value):
    return isinstance(value, str) and HEX64.fullmatch(value) is not None and len(set(value)) == 1


def digest(path):
    with open(path, "rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def read(path):
    """Read one owner-private regular JSON file without following links; never raise."""
    try:
        with preflight.regular_file(path) as source:
            return json.load(source), None
    except (OSError, ValueError) as error:
        return None, f"Cannot read {path}: {type(error).__name__}."


def check_pins(pins):
    if not isinstance(pins, dict) or any(key not in pins for key in PINS) or pins.get("schema") != SCHEMA:
        return [("PINS_INVALID", "pins", f"The pins document must carry {SCHEMA} with {', '.join(PINS)}.")]
    found = []
    for key in PINS[1:4]:
        if not (isinstance(pins[key], str) and (IMAGE_ID if key == "image_id" else HEX40).fullmatch(pins[key])):
            found.append(("PINS_INVALID", key, "Expected a 40-hex revision or a sha256 image id."))
    for key in PINS[4:]:
        value = pins[key]
        if key == "closure_dir":
            if not (isinstance(value, str) and value.startswith("/") and ".." not in Path(value).parts):
                found.append(("PINS_INVALID", key, "Expected an absolute canonical path."))
        elif not (isinstance(value, str) and HEX64.fullmatch(value)):
            found.append(("PINS_INVALID", key, "Expected a 64-hex digest."))
        elif placeholder(value):
            found.append(("PINS_PLACEHOLDER", key, "A repeated-digit digest is a placeholder, not a pin."))
    return found


def check_image(image_id, inspect):
    """inspect(rows) returns the parsed `docker image inspect` rows for the image id."""
    try:
        rows = inspect(image_id)
        row, = rows if isinstance(rows, list) else []
        config = row.get("Config") or {}
    except (OSError, ValueError, TypeError, IndexError, subprocess.SubprocessError) as error:
        return [("IMAGE_ABSENT", image_id, f"docker image inspect did not return the image: {type(error).__name__}.")]
    if (row.get("Id") != image_id or row.get("Os") != "linux" or row.get("Architecture") != "arm64"
            or config.get("Entrypoint") != [ENTRYPOINT] or config.get("User") != "10001:10001"):
        return [("IMAGE_STALE", image_id, "The image id, platform, entrypoint or user differs from the pin.")]
    return []


def docker_inspect(docker):
    def inspect(image_id):
        result = subprocess.run([docker, "image", "inspect", image_id], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=30, check=False, env={"PATH": "/usr/bin:/bin"})
        if result.returncode:
            raise OSError("docker image inspect refused")
        return json.loads(result.stdout)
    return inspect


def check_closure(closure_dir, pins):
    found = []
    directory = Path(pins["closure_dir"])
    manifest_path = directory / "closure-manifest.json"
    manifest, problem = read(manifest_path)
    if problem or not isinstance(manifest, dict) or manifest.get("schema") != "vp.qemu_desk_vm_closure/v1":
        return [("CLOSURE_ABSENT", str(manifest_path), problem or "No vp.qemu_desk_vm_closure/v1 manifest.")]
    if manifest.get("image_id") != pins["image_id"]:
        found.append(("CLOSURE_STALE", str(manifest_path), "The closure was extracted from another image id."))
    if digest(manifest_path) != pins["closure_manifest_sha256"]:
        found.append(("CLOSURE_STALE", str(manifest_path), "The closure manifest differs from its pin."))
    for leaf, expected in sorted(manifest["files"].items()):
        path = directory / leaf
        if not path.is_file() or path.is_symlink() or digest(path) != expected:
            found.append(("CLOSURE_LEAF_MISMATCH", leaf, "The file differs from the closure manifest."))
    for leaf, key in (("bin/srf-vm-entry", "srf_vm_entry_sha256"),):
        if manifest["files"].get(leaf) != pins[key]:
            found.append(("CLOSURE_RELAY_STALE", leaf, "The relay differs from the source build in the pins."))
    return found


def source_build(source_root, go):
    """Build the three host binaries from the registered tree exactly as closure enrollment does."""
    launcher = Path(source_root) / RELATIVE["launcher"]
    program = (
        "import json, sys; import qemu_desk_launch as q; from pathlib import Path; "
        "print(json.dumps(q._build_opensuperficies_binaries(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), None)))"
    )
    scratch = tempfile.mkdtemp(prefix="b5-r3-source-build.")
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-c", program, str(Path(source_root) / RELATIVE["opensuperficies"]), go, scratch],
            cwd=scratch, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=BUILD_TIMEOUT, check=False,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join(
                [str(launcher.parent), str(Path(__file__).resolve().parent), os.environ.get("VP_PYDEPS") or ""])),
        )
        if result.returncode:
            raise OSError("source build refused")
        return json.loads(result.stdout)
    finally:
        for path in sorted(Path(scratch).rglob("*"), reverse=True):
            path.chmod(path.stat().st_mode | 0o200)
        shutil.rmtree(scratch, ignore_errors=True)


def check_source(source_root, pins, build):
    """The registered tree must carry the pinned driver, citations and entry-point registry."""
    found = []
    root = Path(source_root)
    for key, relative in (("driver", RELATIVE["driver"]), ("launcher", RELATIVE["launcher"])):
        path = root / relative
        if not path.is_file() or digest(path) != pins[f"{key}_sha256"]:
            found.append(("SOURCE_STALE", relative, f"The {key} bytes differ from the pins."))
    try:
        operations = json.loads((root / ADAPTER_MAP).read_bytes())["vp_capsule_call"]["ops"]
        lines = (root / RELATIVE["driver"]).read_bytes().splitlines()
        for op, (first, last, definition) in SPANS.items():
            source = operations[op]["binding"]["source"]
            if (operations[op]["supported"] is not True or operations[op]["binding"]["kind"] != "core_route"
                    or operations[op]["binding"]["name"] != "qemu-desk"
                    or source["sha256"] != pins["driver_sha256"] or source["path"] != RELATIVE["driver"]
                    or (source["line_start"], source["line_end"]) != (first, last)
                    or not 1 <= first <= last <= len(lines)
                    or not lines[first - 1].startswith(definition.encode())):
                found.append(("CITATION_STALE", f"vp_capsule_call.{op}", "The operation citation differs from the pins."))
    except (OSError, ValueError, TypeError, KeyError, IndexError) as error:
        found.append(("CITATION_STALE", ADAPTER_MAP, f"Cannot read the operation map: {type(error).__name__}."))
    for relative in (RELATIVE["cli"], RELATIVE["mcp"]):
        try:
            text = (root / relative).read_text(encoding="utf-8")
        except OSError:
            text = ""
        if not re.search(rf'^_?HEADLESS_REGISTRY = "{re.escape(pins["registry_sha256"])}"$', text, re.M):
            found.append(("REGISTRY_PIN_MISMATCH", relative, "The entry point is absent or does not pin the registry digest."))
    built = build()
    if built is None:
        return found + [("SOURCE_BUILD_FAILED", RELATIVE["opensuperficies"], "The registered tree did not build its host binaries.")]
    if built.get("bin/srf-vm-entry") != pins["srf_vm_entry_sha256"]:
        found.append(("CLOSURE_RELAY_STALE", "bin/srf-vm-entry", "The registered tree builds a different relay than the pins."))
    return found


def check_profile(doc, raw, pins):
    found = []
    image = doc.get("image") if isinstance(doc, dict) else None
    values = [doc.get("guardian_policy_sha256")] + [(image or {}).get(key) for key in ("image_sha256", "runtime_sha256", "config_sha256")]
    if any(placeholder(value) for value in values):
        found.append(("PROFILE_PLACEHOLDER", "desk-notepad-vm.json", "The desk profile still carries a placeholder digest."))
    if not isinstance(image, dict) or image.get("image_sha256") != pins["image_id"].removeprefix("sha256:"):
        found.append(("PROFILE_STALE_IMAGE", "image.image_sha256", "The desk profile names another image."))
    for field, actual, key in (("image.runtime_sha256", image.get("runtime_sha256") if isinstance(image, dict) else None, "runtime_sha256"),
                               ("image.config_sha256", image.get("config_sha256") if isinstance(image, dict) else None, "config_sha256"),
                               ("guardian_policy_sha256", doc.get("guardian_policy_sha256"), "guardian_jcs_sha256")):
        if actual != pins[key]:
            found.append(("PROFILE_PIN_MISMATCH", field, f"Expected {key} from the pins."))
    if raw != canonical(doc):
        found.append(("PROFILE_NOT_CANONICAL", "desk-notepad-vm.json", "The profile is not canonical JSON (JCS)."))
    if hashlib.sha256(raw).hexdigest() != pins["profile_sha256"]:
        found.append(("PROFILE_DIGEST_MISMATCH", "desk-notepad-vm.json", "The profile digest differs from its pin."))
    return found


def check_owner(doc, pins):
    found = []
    for field, key in (("profile", "profile_sha256"), ("guardian", "guardian_jcs_sha256"), ("adapter", "launcher_sha256")):
        pin = doc.get(field) if isinstance(doc, dict) else None
        if not isinstance(pin, dict) or pin.get("sha256") != pins[key]:
            found.append(("OWNER_PIN_MISMATCH", f"owner.json:{field}.sha256", f"Expected {key} from the pins."))
        elif not Path(pin.get("path", "")).is_file():
            found.append(("OWNER_PIN_MISMATCH", f"owner.json:{field}.path", "The pinned file is absent."))
    for field in ("contract_root", "journal_root", "evidence_root"):
        value = doc.get(field) if isinstance(doc, dict) else None
        if not (isinstance(value, str) and Path(value).is_dir()):
            found.append(("OWNER_ROOT_ABSENT", f"owner.json:{field}", "The directory is absent."))
    for field in ("tools_signer", "main_signer"):
        signer = doc.get(field) if isinstance(doc, dict) else None
        if (not isinstance(signer, dict) or not isinstance(signer.get("key_path"), str)
                or not Path(signer["key_path"]).is_file()):
            found.append(("OWNER_KEY_ABSENT", f"owner.json:{field}.key_path", "The signer PEM is absent (it is never read here)."))
    return found


def check_service(doc, pins):
    found = []
    profiles = doc.get("profiles") if isinstance(doc, dict) else None
    if not isinstance(profiles, dict) or not profiles:
        return [("SERVICE_PROFILE_UNREGISTERED", "service.json:profiles", "The service registers no desk profile.")]
    for name, entry in sorted(profiles.items()):
        if not isinstance(entry, dict) or entry.get("guardian_digest_mode") != JCS_MODE:
            found.append(("GUARDIAN_MODE_RAW", f"service.json:profiles.{name[:12]}", f"guardian_digest_mode must be {JCS_MODE}."))
        elif entry.get("guardian_sha256") != pins["guardian_jcs_sha256"]:
            found.append(("GUARDIAN_PIN_MISMATCH", f"service.json:profiles.{name[:12]}", "guardian_sha256 differs from the pins."))
    entry = profiles.get(pins["profile_sha256"])
    if not isinstance(entry, dict):
        found.append(("SERVICE_PROFILE_UNREGISTERED", "service.json:profiles", "The successor profile is not registered."))
    elif placeholder(entry.get("guardian_sha256", "")) or (entry.get("guardian_path") and not Path(entry["guardian_path"]).is_file()):
        found.append(("GUARDIAN_PIN_MISMATCH", "service.json:profiles", "The successor profile's guardian pin is a placeholder or its file is absent."))
    if (not isinstance(doc.get("cutover_path"), str) or not Path(doc["cutover_path"]).is_file()
            or digest(doc["cutover_path"]) != doc.get("cutover_sha256")):
        found.append(("CUTOVER_MISMATCH", "service.json:cutover_sha256", "The cutover record differs from its pin."))
    return found


def check_setup(doc, pins):
    found = []
    if doc.get("vm_image") != pins["image_id"]:
        found.append(("SETUP_STALE_IMAGE", "setup.json:vm_image", "The registry names another image."))
    if doc.get("source_commit") != pins["main_revision"]:
        found.append(("SETUP_REVISION_MISMATCH", "setup.json:source_commit", "The registry names another MAIN revision."))
    if not (isinstance(doc.get("source_root"), str) and Path(doc["source_root"]).is_dir()):
        found.append(("SETUP_ROOT_ABSENT", "setup.json:source_root", "The registered source root is absent."))
    return found


def unit_exec_start(unit):
    try:
        result = subprocess.run(["/usr/bin/systemctl", "--user", "show", "--property=ExecStart", "--value", unit],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"path=([^ ;]+)", result.stdout)
    return match.group(1) if result.returncode == 0 and match else None


def blockers(pins, *, state_dir, data_home, inspect, live_lines, endpoint, build, unit_path):
    found = check_pins(pins)
    if found:
        return found
    found += check_image(pins["image_id"], inspect)
    found += check_closure(pins["closure_dir"], pins)
    setup, problem = read(Path(data_home) / REGISTRY)
    if problem:
        return found + [("SETUP_UNREADABLE", REGISTRY, problem)]
    found += check_setup(setup, pins)
    source_root = setup.get("source_root") if isinstance(setup, dict) else None
    if isinstance(source_root, str) and Path(source_root).is_dir():
        found += check_source(source_root, pins, build)
    profile, problem = read(Path(state_dir) / STATE["profile"])
    if problem:
        found += [("PROFILE_UNREADABLE", STATE["profile"], problem)]
    else:
        try:
            raw = (Path(state_dir) / STATE["profile"]).read_bytes()
        except OSError as error:
            return found + [("PROFILE_UNREADABLE", STATE["profile"], type(error).__name__)]
        found += check_profile(profile, raw, pins)
    owner, problem = read(Path(state_dir) / STATE["owner"])
    found += [("OWNER_UNREADABLE", STATE["owner"], problem)] if problem else check_owner(owner, pins)
    service, problem = read(Path(state_dir) / STATE["service"])
    found += [("SERVICE_UNREADABLE", STATE["service"], problem)] if problem else check_service(service, pins)
    if live_lines is not None:
        found += [(code, "fcbootl-next", reason) for code, reason in
                  preflight.blockers(live_lines, registry=Path(data_home) / REGISTRY, endpoint=endpoint)]
    if unit_path is not None:
        path = unit_path(preflight.UNIT)
        if not path or not Path(path).is_file():
            found.append(("TOOLS_SOURCE_ABSENT", "vp-fcbootl-next.service:ExecStart", "The running unit's program path is absent on disk."))
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pins", required=True, type=Path, help="Pins document produced by the R3 measurement")
    parser.add_argument("--state-dir", type=Path, default=Path.home() / ".local/state")
    parser.add_argument("--data-home", type=Path, default=Path.home() / ".local/share")
    parser.add_argument("--docker", default="/usr/bin/docker")
    parser.add_argument("--go", default="/usr/local/go/bin/go", help="Go used to rebuild the relay from the registered tree")
    parser.add_argument("--live-lines", type=Path, help="Tools LIVE_LINES ledger; omit to skip the Tools publication check")
    parser.add_argument("--socket", type=Path)
    args = parser.parse_args()
    try:
        pins = json.loads(args.pins.read_bytes())
    except (OSError, ValueError):
        pins = None

    def build():
        try:
            return source_build(json.loads((args.data_home / REGISTRY).read_bytes())["source_root"], args.go)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return None

    found = blockers(
        pins, state_dir=args.state_dir, data_home=args.data_home,
        inspect=docker_inspect(args.docker), live_lines=args.live_lines,
        endpoint=(args.socket or preflight.default_socket()).absolute(), build=build,
        unit_path=unit_exec_start if args.live_lines is not None else None,
    )
    result = {"unit": "LIVEDRV-B5-R3-INSTALL", "outcome": "ready" if not found else "refused",
              "blockers": [{"code": code, "path": path, "reason": reason} for code, path, reason in found]}
    print(json.dumps(result))
    return int(bool(found))


if __name__ == "__main__":
    raise SystemExit(main())
