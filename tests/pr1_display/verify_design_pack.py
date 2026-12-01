#!/usr/bin/env python3
"""Strict semantic, host-pin, Stage-2-grant, and mutant-non-vacuity validator for PR1-DISPLAY."""

import argparse
import ast
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import stat

from offline_contracts import ValidationError, digest, parse_strict_json_text

WAVE_DIR = Path(__file__).resolve().parent
CANDIDATE_JSON = WAVE_DIR / "managed_private_x11.candidate.json"
NEGATIVES_JSON = WAVE_DIR / "NEGATIVE_CONTROLS_MATRIX.json"
DESIGN_MD = WAVE_DIR / "vendored" / "MANAGED_PRIVATE_X11_DESIGN.md"
PROBE_PY = WAVE_DIR / "managed_window_probe.py"
SAFE_RUN_SH = WAVE_DIR / "safe_run.sh"

OBSERVED_PINS_JSON = Path("production-r2/PR1-GB10-X11-Observed-Resource-Pins.json")
TRIAL_RECEIPT_JSON = Path(
    "production-r2/support/PR1-GB10-X11-PROTECTED-TRIAL/Protected-Private-X11-Trial-Receipt.json"
)
REVIEWED_CAPS_SHA256 = '19edd3cff73e67f8173239e03e740f70c8d8c24cd508c68332f8625a0a53d556'
REVIEWED_CONTROLS_SHA256 = '32cea6fd9ea14ec65ab037c0b42391d2b2ac98511c0ff52a7b7138587283f5d0'
REVIEWED_CANDIDATE_SHA256 = '2fb950c4cfad8e0bf4143590a5a521c33dca6385b94c607a6f78f9081b615cee'


def canonical_bytes(obj) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def synthetic_grant_bindings(candidate):
    """Build expected digest bindings for the synthetic key/quote/entrypoint fixture."""
    pins = candidate["pinned_artifacts"]
    runtime_fixture = {
        "blender_executable_sha256": pins["blender_gb10_build"]["executable_sha256"],
        "host_files": pins["host_substrate_and_graphics"],
        "xvfb_sha256": digest(b"synthetic adapted Xvfb"),
        "managed_probe_sha256": digest(b"synthetic managed Blender probe"),
        "keymap_sha256": digest(b"synthetic readonly keymap"),
        "loaded_state_sources": candidate["hardware_and_driver_binding"]["loaded_state_sources"],
        "character_devices": candidate["roles"]["blender_client_physical"]["allowed_character_devices"],
    }
    return {
        **{name: runtime_fixture[name] for name in
           ("blender_executable_sha256", "xvfb_sha256", "managed_probe_sha256")},
        "vglrun_sha256": next(row["sha256"] for row in pins["host_substrate_and_graphics"]
                              if row["path"] == "/opt/VirtualGL/bin/vglrun"),
        "caps_digest": digest(canonical_bytes(candidate["resource_and_deadline_caps"])),
        "runtime_pins_digest": digest(canonical_bytes(runtime_fixture)),
        "drm_render_node": candidate["hardware_and_driver_binding"]["drm_render_node"],
        "drm_render_pci_bdf": candidate["hardware_and_driver_binding"]["drm_render_pci_bdf"],
        "planning_envelope_sha256": candidate["authority"]["planning_envelope_sha256"],
    }


def validate_all(
    candidate: dict,
    negatives: dict,
    design_text: str,
    probe_bytes: bytes,
    safe_run_bytes: bytes,
    observed: dict,
    trial: dict,
    *,
    check_host: bool = True,
) -> dict:
    parse_strict_json_text(json.dumps(candidate), "candidate")
    parse_strict_json_text(json.dumps(negatives), "negatives")

    if candidate.get("schema") != "bvqa.managed-private-x11/v1" or candidate.get("id") != "pr1-gb10-managed-private-x11":
        raise ValidationError("candidate: schema or id mismatch")
    if negatives.get("schema") != "bvqa.managed-private-x11-negatives/v1" or negatives.get("id") != "pr1-display-negative-controls-v3":
        raise ValidationError("negatives: schema or id mismatch")

    auth = candidate["authority"]
    if (
        auth.get("self_authorizing") is not False
        or auth.get("stage_1_implementation_authorized") is not False
        or auth.get("stage_2_physical_execution_authorized") is not False
        or auth.get("live_physical_run_performed") is not False
        or auth.get("operator_stage_1_edit_grant") != "AUSENTE"
        or auth.get("operator_stage_2_physical_run_grant") != "AUSENTE"
        or auth.get("planning_envelope_sha256") != "9f9d4fbc33780d56bfb0651fb1789c6f23c91fe2c0924d78ead7d39c741214f1"
        or auth.get("writer_seat") != "sol-6.2-high"
        or auth.get("review_family") != ["carbon-high-read", "claude-api-high"]
        or auth.get("toro_mode") != "standby_disconnected"
    ):
        raise ValidationError("candidate.authority: boundary invariant violated")

    vp = candidate["vision_pool_contract"]
    if (
        vp.get("agents_outside_capsules") is not True
        or vp.get("max_concurrency") != 1
        or vp.get("acquire_timeout_s") != 60
        or vp.get("lease_ttl_s") != 300
        or vp.get("internal_oracle_perception_level") != "App state"
        or vp.get("internal_oracle_slots_used") != 0
    ):
        raise ValidationError("candidate.vision_pool_contract: invalid pool contract values")

    hw = candidate["hardware_and_driver_binding"]
    expected_hw = {
        "adapter_glob_expected": ["nvidia0"],
        "driver_version": "580.178.04",
        "drm_render_node": "/dev/dri/renderD128",
        "drm_render_pci_bdf": "000f:01:00.0",
        "gpu_minor": 0,
        "gpu_model": "NVIDIA GB10",
        "pci_device_hex": "0x2e12",
        "pci_vendor_hex": "0x10de",
        "proc_gpu_info_path": "/proc/driver/nvidia/gpus/000f:01:00.0/information",
        "runtime_egl_device_id": "AUSENTE",
        "sysfs_drm_realpath": "/sys/devices/pci000f:00/000f:00:00.0/000f:01:00.0",
    }
    for k, want in expected_hw.items():
        if hw.get(k) != want:
            raise ValidationError(f"hardware_and_driver_binding.{k}: {hw.get(k)!r} != {want!r}")
    pred = hw["runtime_egl_predicate"]
    if (
        pred.get("egl_drm_render_node_expected") != "/dev/dri/renderD128"
        or pred.get("forbid_ordinal_only_match") is not True
        or pred.get("require_current_egl_display_context") is not True
        or pred.get("gl_vendor_expected") != "NVIDIA Corporation"
        or pred.get("gl_renderer_expected") != "NVIDIA GB10/PCIe"
    ):
        raise ValidationError("runtime_egl_predicate: invalid EGL binding predicate")
    if hw.get("snapshot_freshness_max_age_ms") != 5000:
        raise ValidationError("hardware_and_driver_binding: snapshot_freshness_max_age_ms must be 5000")

    caps = candidate["resource_and_deadline_caps"]
    scope = caps["outer_systemd_scope"]
    prefix = scope["command_prefix"]
    if scope.get("delegate") is not True or not any(
        prefix[i:i + 2] == ["-p", "Delegate=yes"] for i in range(len(prefix) - 1)
    ):
        raise ValidationError("outer_systemd_scope: explicit delegation required")
    if digest(canonical_bytes(caps)) != REVIEWED_CAPS_SHA256:
        raise ValidationError("resource_and_deadline_caps: reviewed whole-map mismatch")
    if not (
        caps["admission_gate_timeout_s"] + caps["xvfb_startup_timeout_s"]
        + caps["application_client_workspace_count"] * caps["client_render_timeout_s"]
        <= caps["supervisor_soft_deadline_s"]
        and caps["client_probe_hold_timeout_s"] <= caps["client_render_timeout_s"]
        and caps["supervisor_soft_deadline_s"] + caps["supervisor_teardown_reserve_s"]
        == caps["outer_supervisor_deadline_s"]
        and caps["outer_supervisor_deadline_s"] + caps["outer_reaper_reserve_s"]
        == caps["safe_run_wall_timeout_s"]
        and caps["safe_run_wall_timeout_s"] + caps["outer_systemd_scope"]["timeout_stop_sec"]
        == caps["terminal_backstop_elapsed_s"]
    ):
        raise ValidationError("resource_and_deadline_caps: absolute budget mismatch")

    # Custody & launcher contracts
    custody = candidate["socket_and_window_custody_contract"]
    if (
        custody.get("allow_proc_fd_only_fallback") is not False
        or custody.get("listener_vfs_binding") != "netlink_sock_diag_unix_diag_vfs_in_server_netns"
        or custody.get("peer_socket_binding") != "netlink_sock_diag_bidirectional_unix_diag_peer_in_client_netns"
        or custody.get("window_to_client_binding") != "x11_xresource_client_id_base_and_bvqa_run_nonce_property"
    ):
        raise ValidationError("socket_and_window_custody_contract: authoritative peer/window requirement weakened")

    phys = candidate["roles"]["blender_client_physical"]
    env_fixed = phys["env_fixed"]
    if (
        "VGL_DEVICE" in env_fixed
        or env_fixed.get("VGL_DISPLAY") != "egl0"
        or env_fixed.get("VGL_COMPRESS") != "proxy"
        or env_fixed.get("VGL_READBACK") != "sync"
        or phys.get("vglrun_argv_prefix") != ["/opt/VirtualGL/bin/vglrun", "-d", "egl0", "-c", "proxy", "--"]
    ):
        raise ValidationError("blender_client_physical: VGL_DISPLAY / vglrun_argv contract mismatch")
    if "VGL_DISPLAY=egl0" not in design_text or "NETLINK_SOCK_DIAG" not in design_text:
        raise ValidationError("DESIGN_MD: VGL_DISPLAY=egl0 or NETLINK_SOCK_DIAG contract missing")

    # Managed probe & historical fixture checks
    probe_pin = candidate["pinned_artifacts"]["managed_probe"]
    if probe_pin.get("sha256") != sha256_bytes(probe_bytes) or probe_pin.get("bytes") != len(probe_bytes):
        raise ValidationError("managed_probe: sha256 or byte length mismatch")
    probe_tree = ast.parse(probe_bytes)
    for node in ast.walk(probe_tree):
        if isinstance(node, ast.Import) and any(
            alias.name.split(".")[0] in {"bpy", "gpu"} for alias in node.names
        ):
            raise ValidationError("offline probe must not import Blender")
        if isinstance(node, ast.ImportFrom) and node.module in {"bpy", "gpu"}:
            raise ValidationError("offline probe must not import Blender")
    contracts_pin = candidate["pinned_artifacts"]["offline_contracts"]
    contracts = (WAVE_DIR / "offline_contracts.py").read_bytes()
    if contracts_pin["bytes"] != len(contracts) or contracts_pin["sha256"] != digest(contracts):
        raise ValidationError("offline contracts digest or length mismatch")

    hist = candidate["pinned_artifacts"]["historical_trial_fixture"]
    if (
        hist.get("sha256") != observed["fixture"]["sha256"]
        or hist.get("sha256") != trial["input_fixture_sha256"]
        or hist.get("usable_for_managed_qualification") is not False
    ):
        raise ValidationError("historical_trial_fixture: must preserve trial hash and mark unusable")

    safe_pin = candidate["pinned_artifacts"]["safe_run_wrapper"]
    if safe_pin.get("sha256") != sha256_bytes(safe_run_bytes) or safe_pin.get("bytes") != len(safe_run_bytes):
        raise ValidationError("safe_run_wrapper: sha256 or byte length mismatch")
    if b"--test-teardown" not in safe_run_bytes or b"--run" in safe_run_bytes:
        raise ValidationError("safe_run.sh must expose only the offline teardown check")

    if candidate["pinned_artifacts"]["blender_gb10_build"]["executable_sha256"] != observed["blender"]["sha256"]:
        raise ValidationError("blender executable sha256 mismatch")
    if candidate["pinned_artifacts"]["blender_gb10_build"]["executable_sha256"] != trial["runtime_sha256"]:
        raise ValidationError("blender trial runtime_sha256 mismatch")

    # Verify required wrapper & loader pins are present in host_substrate_and_graphics
    pins_by_path = {e["path"]: e for e in candidate["pinned_artifacts"]["host_substrate_and_graphics"]}
    if len(pins_by_path) != len(candidate["pinned_artifacts"]["host_substrate_and_graphics"]):
        raise ValidationError("duplicate path in host_substrate_and_graphics")
    for req_path in (
        "/usr/bin/python3",
        "/lib/ld-linux-aarch64.so.1",
        "/lib/aarch64-linux-gnu/libc.so.6",
        "/bin/sh",
        "/usr/bin/dirname",
        "/usr/bin/basename",
        "/usr/bin/cut",
        "/usr/bin/hostname",
        "/usr/bin/sed",
        "/usr/bin/unshare",
        "/usr/bin/nsenter",
        "/usr/bin/bwrap",
        "/usr/bin/taskset",
        "/lib/aarch64-linux-gnu/libseccomp.so.2",
        "/usr/bin/Xvfb",
        "/usr/bin/xkbcomp",
        "/lib/aarch64-linux-gnu/libxkbfile.so.1",
        "/usr/bin/openssl",
        "/lib/aarch64-linux-gnu/libcrypto.so.3",
        "/lib/aarch64-linux-gnu/libssl.so.3",
        "/opt/VirtualGL/bin/vglrun",
        "/lib/libvglfaker.so",
        "/lib/libdlfaker.so",
        "/usr/share/glvnd/egl_vendor.d/10_nvidia.json",
        "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
        "/lib/aarch64-linux-gnu/libEGL.so.1",
        "/lib/aarch64-linux-gnu/libEGL_nvidia.so.0",
        "/lib/aarch64-linux-gnu/libGL.so.1",
        "/lib/aarch64-linux-gnu/libGLX.so.0",
        "/lib/aarch64-linux-gnu/libX11.so.6",
        "/lib/aarch64-linux-gnu/libXext.so.6",
        "/lib/aarch64-linux-gnu/libXv.so.1",
    ):
        if req_path not in pins_by_path:
            raise ValidationError(f"missing consumed runtime dependency pin: {req_path}")

    measured_count = 0
    if check_host:
        for entry in candidate["pinned_artifacts"]["host_substrate_and_graphics"]:
            if "MEASURED" not in entry["provenance"]:
                raise ValidationError(f"host pin {entry['path']} must be MEASURED on host")
            p = Path(entry["path"])
            rp = Path(entry["resolved_path"])
            if not p.exists() or p.resolve(strict=True) != rp or not rp.is_file():
                raise ValidationError(f"host pin path resolution mismatch: {entry['path']} -> {rp}")
            actual_sha = sha256_file(rp)
            if actual_sha != entry["sha256"]:
                raise ValidationError(f"sha mismatch on {rp}: {actual_sha} != {entry['sha256']}")
            measured_count += 1

    obs_devs = {d["path"]: (d["major"], d["minor"]) for d in observed["observed_character_devices"]}
    phys_devs = phys["allowed_character_devices"]
    expected_devs = [
        {"major": 226, "minor": 128, "path": "/dev/dri/renderD128"},
        {"major": 195, "minor": 0, "path": "/dev/nvidia0"},
        {"major": 195, "minor": 255, "path": "/dev/nvidiactl"},
        {"major": 195, "minor": 254, "path": "/dev/nvidia-modeset"},
        {"major": 1, "minor": 3, "path": "/dev/null"},
    ]
    if phys_devs != expected_devs:
        raise ValidationError("blender_client_physical.allowed_character_devices mismatch")
    if check_host:
        for dev in phys_devs:
            st = os.lstat(dev["path"])
            if not stat.S_ISCHR(st.st_mode):
                raise ValidationError(f"not char device: {dev['path']}")
            if (os.major(st.st_rdev), os.minor(st.st_rdev)) != (dev["major"], dev["minor"]):
                raise ValidationError(f"st_rdev mismatch on {dev['path']}")
            if dev["path"] != "/dev/null" and obs_devs[dev["path"]] != (dev["major"], dev["minor"]):
                raise ValidationError(f"observed pin mismatch on {dev['path']}")

        # Passive sysfs & /proc/driver/nvidia PCI/model check
        drm_dev = Path("/sys/class/drm/renderD128/device").resolve(strict=True)
        if str(drm_dev) != hw["sysfs_drm_realpath"] or drm_dev.name != hw["drm_render_pci_bdf"]:
            raise ValidationError(f"sysfs renderD128 realpath {drm_dev} != {hw['sysfs_drm_realpath']}")
        vendor_hex = (drm_dev / "vendor").read_text(encoding="utf-8").strip()
        device_hex = (drm_dev / "device").read_text(encoding="utf-8").strip()
        if (vendor_hex, device_hex) != (hw["pci_vendor_hex"], hw["pci_device_hex"]):
            raise ValidationError(f"PCI vendor/device {vendor_hex}:{device_hex} mismatch")
        adapters = sorted(p.name for p in Path("/dev").glob("nvidia[0-9]*"))
        if adapters != hw["adapter_glob_expected"]:
            raise ValidationError(f"adapter glob {adapters} != {hw['adapter_glob_expected']}")
        gpu_info = Path(hw["proc_gpu_info_path"]).read_text(encoding="utf-8")
        if f"Model: \t\t {hw['gpu_model']}" not in gpu_info and hw["gpu_model"] not in gpu_info:
            raise ValidationError("proc gpu Model mismatch")

    for non_gpu_role in ("xvfb_server", "blender_client_software"):
        if candidate["roles"][non_gpu_role]["allowed_character_devices"] != [{"major": 1, "minor": 3, "path": "/dev/null"}]:
            raise ValidationError(f"{non_gpu_role} must allow /dev/null only")

    live_sha = sha256_bytes(b"live\n")
    if len(hw["loaded_state_sources"]) != 4:
        raise ValidationError("loaded_state_sources count != 4")
    for item in hw["loaded_state_sources"]:
        if item["expected_sha256"] != live_sha or item["expected_ascii"] != "live\n" or item["expected_bytes_len"] != 5:
            raise ValidationError(f"loaded_state_sources invalid expectation: {item}")
        if check_host and Path(item["host_path"]).read_bytes() != b"live\n":
            raise ValidationError(f"host module state != live\\n at {item['host_path']}")

    controls = negatives["controls"]
    expected_ids = [f"nc-{index:02d}" for index in range(1, 22)]
    if negatives.get("total_controls") != len(expected_ids) or [c["id"] for c in controls] != expected_ids:
        raise ValidationError("control matrix must contain the exact ordered control IDs")
    if digest(canonical_bytes(negatives)) != REVIEWED_CONTROLS_SHA256:
        raise ValidationError("control matrix assertion, verification method or expected outcome mismatch")
    if digest(canonical_bytes(candidate)) != REVIEWED_CANDIDATE_SHA256:
        raise ValidationError("reviewed candidate policy mismatch")

    return {"measured_host_pins_verified": measured_count, "controls_verified": len(controls)}


def run_self_test(candidate: dict, negatives: dict, design_text: str, probe_bytes: bytes, safe_run_bytes: bytes, observed: dict, trial: dict) -> list[str]:
    killed = []
    mutants = []

    def add_json_text_mutant(name: str, raw: str):
        def fn():
            parse_strict_json_text(raw, name)
        mutants.append((name, fn))

    add_json_text_mutant("float_forbidden", '{"schema":"bvqa.test/v1","id":"ok","x":1.5}')
    add_json_text_mutant("duplicate_key", '{"schema":"bvqa.test/v1","id":"ok","a":1,"a":2}')
    add_json_text_mutant("schema_non_string_int", '{"schema":123,"id":"ok"}')
    add_json_text_mutant("schema_missing", '{"id":"ok"}')
    add_json_text_mutant("bad_data_id_upper", '{"schema":"bvqa.test/v1","id":"BAD_UPPER"}')

    def add_semantic_mutant(name: str, mutator):
        def fn():
            c = deepcopy(candidate)
            n = deepcopy(negatives)
            d = design_text
            res = mutator(c, n, d)
            if isinstance(res, str):
                d = res
            validate_all(c, n, d, probe_bytes, safe_run_bytes, observed, trial, check_host=False)
        mutants.append((name, fn))

    add_semantic_mutant("pci_bdf_mutated", lambda c, n, d: c["hardware_and_driver_binding"].__setitem__("drm_render_pci_bdf", "0000:01:00.0"))
    add_semantic_mutant("memory_max_mutated", lambda c, n, d: c["resource_and_deadline_caps"]["outer_systemd_scope"].__setitem__("memory_max_bytes", 17179869184))
    add_semantic_mutant("deadline_conservation_broken", lambda c, n, d: c["resource_and_deadline_caps"].__setitem__("supervisor_soft_deadline_s", 85))
    add_semantic_mutant("st_rdev_minor_mutated", lambda c, n, d: c["roles"]["blender_client_physical"]["allowed_character_devices"][0].__setitem__("minor", 1))
    add_semantic_mutant("proc_fd_fallback_enabled", lambda c, n, d: c["socket_and_window_custody_contract"].__setitem__("allow_proc_fd_only_fallback", True))
    add_semantic_mutant("vgl_device_reintroduced", lambda c, n, d: c["roles"]["blender_client_physical"]["env_fixed"].__setitem__("VGL_DEVICE", "/dev/dri/renderD128"))
    add_semantic_mutant("missing_sh_wrapper_pin", lambda c, n, d: c["pinned_artifacts"].__setitem__("host_substrate_and_graphics", [x for x in c["pinned_artifacts"]["host_substrate_and_graphics"] if x["path"] != "/bin/sh"]))
    add_semantic_mutant("nc06_code_mutated", lambda c, n, d: n["controls"][5].__setitem__("expected_code", "OK"))
    add_semantic_mutant("nc14_rc_mutated", lambda c, n, d: n["controls"][13].__setitem__("expected_rc", 0))
    add_semantic_mutant("nc19_assertion_hollowed", lambda c, n, d: n["controls"][18].__setitem__("assertion", "placeholder assertion"))

    def cap(c, name, value):
        c["resource_and_deadline_caps"][name] = value

    add_semantic_mutant("nc-11 staging quota doubled",
                        lambda c, n, d: cap(c, "ro_stage_ram_quota_bytes", 2097152))
    add_semantic_mutant("nc-19 control inode quota changed",
                        lambda c, n, d: cap(c, "ctrl_dir_ram_inodes", 65))
    add_semantic_mutant("nc-19 undeclared cap",
                        lambda c, n, d: cap(c, "undeclared_quota", 128))
    add_semantic_mutant("nc-20 placeholder teardown method",
                        lambda c, n, d: n["controls"][19].__setitem__("verification_method", "placeholder teardown method"))
    add_semantic_mutant("nc-20 hollow outcome with valid keywords",
                        lambda c, n, d: n["controls"][19].__setitem__("assertion", "Check cgroup empty and mounts removed."))
    add_semantic_mutant("nc-05 server write policy weakened",
                        lambda c, n, d: c["roles"]["xvfb_server"]["writable_filesystems"].append("/tmp"))
    add_semantic_mutant("nc-11 writable staging aliases accepted",
                        lambda c, n, d: c["storage_and_write_authority_contract"].__setitem__(
                            "reject_unaccounted_aliases_fds_and_mappings", False))
    for index in range(len(negatives["controls"])):
        ctrl = negatives["controls"][index]
        add_semantic_mutant(f"{ctrl['id']} assertion cannot be hollowed",
                            lambda c, n, d, i=index: n["controls"][i].__setitem__("assertion", "fixture placeholder"))

    def add_cap_mutants(value, path=()):
        if isinstance(value, dict):
            for key, child in value.items():
                add_cap_mutants(child, (*path, key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                add_cap_mutants(child, (*path, index))
        else:
            def mutate(candidate_copy, _matrix, _design):
                node = candidate_copy["resource_and_deadline_caps"]
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = "mutated" if type(value) is not str else value + " mutated"
            add_semantic_mutant("cap changed: " + ".".join(map(str, path)), mutate)

    add_cap_mutants(candidate["resource_and_deadline_caps"])
    for index, control in enumerate(negatives["controls"]):
        add_semantic_mutant(f"{control['id']} verification method changed",
                            lambda c, n, d, i=index: n["controls"][i].__setitem__(
                                "verification_method", "fixture placeholder"))

    for name, fn in mutants:
        try:
            fn()
        except ValidationError:
            killed.append(name)
        else:
            raise AssertionError(f"mutant survived: {name}")

    return killed


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--campaign-root", type=Path, required=True,
                   help="Read historical pin and trial evidence from this campaign root")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--self-test", action="store_true", help="Run the full offline synthetic test suite")
    mode.add_argument("--test-teardown", action="store_true", help="Run synthetic teardown cases only")
    args = p.parse_args(argv)

    for env_key in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
        if env_key in os.environ:
            raise RuntimeError(f"ambient display variable set during check: {env_key}")

    candidate = parse_strict_json_text(CANDIDATE_JSON.read_text(encoding="utf-8"), CANDIDATE_JSON.name)
    negatives = parse_strict_json_text(NEGATIVES_JSON.read_text(encoding="utf-8"), NEGATIVES_JSON.name)
    observed_bytes = (args.campaign_root / OBSERVED_PINS_JSON).read_bytes()
    trial_bytes = (args.campaign_root / TRIAL_RECEIPT_JSON).read_bytes()
    if sha256_bytes(observed_bytes) != "c3d489126f707fba5ccf730fbaf28ef84cfd5b893c9ed721332a993f6d6bbb19":
        raise ValidationError("historical observed pins digest mismatch")
    if sha256_bytes(trial_bytes) != "f6750e4ed968fa12c92e0aee2443ecc7c78ce51c839cd7f7f31d0165ff460636":
        raise ValidationError("historical trial receipt digest mismatch")
    observed = json.loads(observed_bytes)
    trial = json.loads(trial_bytes)
    design_text = DESIGN_MD.read_text(encoding="utf-8")
    probe_bytes = PROBE_PY.read_bytes()
    safe_run_bytes = SAFE_RUN_SH.read_bytes()

    res = validate_all(candidate, negatives, design_text, probe_bytes, safe_run_bytes, observed, trial, check_host=True)
    manifest_sha = sha256_file(CANDIDATE_JSON)
    mutants_killed, cases = [], []
    if args.self_test or args.test_teardown:
        from test_design_pack import environment_cases, grant_cases, graphics_cases, storage_cases, teardown_cases

        cases.extend(teardown_cases())
        if args.self_test:
            mutants_killed = run_self_test(candidate, negatives, design_text, probe_bytes,
                                           safe_run_bytes, observed, trial)
            cases.extend(environment_cases())
            cases.extend(graphics_cases())
            cases.extend(storage_cases())
            cases.extend(grant_cases(synthetic_grant_bindings(candidate)))

    summary = {
        "code": "OK",
        "controls_verified": res["controls_verified"],
        "design_md_sha256": sha256_file(DESIGN_MD),
        "managed_probe_sha256": sha256_bytes(probe_bytes),
        "manifest_sha256": manifest_sha,
        "measured_host_pins_verified": res["measured_host_pins_verified"],
        "mutants_killed": len(mutants_killed),
        "mutant_names": mutants_killed,
        "synthetic_cases_passed": len(cases),
        "synthetic_case_names": cases,
        "negatives_sha256": sha256_file(NEGATIVES_JSON),
        "rc": 0,
        "safe_run_sha256": sha256_bytes(safe_run_bytes),
        "self_test": bool(args.self_test or args.test_teardown),
        "validator_scope": "semantic_manifest_host_pin_grant_and_control_gate_not_live_gpu",
        "validator_sha256": sha256_file(Path(__file__).resolve()),
    }
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
