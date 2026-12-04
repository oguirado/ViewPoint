"""Offline B5 driver lifecycle against the pinned Tools server and desk fixtures."""

import ast
import atexit
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import fcntl
import hashlib
import importlib
import importlib.machinery
import inspect
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import types
import unittest
from unittest.mock import patch

PINNED_TOOLS_COMMIT = "8a00cea74ce8bdd4032d0bc30b86c0c076221208"
PINNED_TOOLS_ARCHIVE_SHA256 = "fc60edc043cdbbd8ef72f32b4083dc4eaf457df68a71559b6290edcdfefdd10f"
REQUIRED_TOOLS_MODULES = {
    "tools.vp_fc_wire": "tools/vp_fc_wire.py",
    "tools.vp_fc_transport": "tools/vp_fc_transport.py",
    "tools.vp_fc_admission": "tools/vp_fc_admission.py",
    "tools.vp_fc_custody": "tools/vp_fc_custody.py",
    "tools.vp_fc_store": "tools/vp_fc_store.py",
    "tools.vp_scale_capacity": "tools/vp_scale_capacity.py",
    "test_vp_fcbootl": "tests/test_vp_fcbootl.py",
    "test_vp_qemu_desk": "tests/test_vp_qemu_desk.py",
    "tests.vp_fixture_process": "tests/vp_fixture_process.py",
}
EXPECTED_TOOLS_SIGNERS = {
    "main": ["main", "local-main"],
    "tools": ["tools", "local-tools"],
}


def _tools_extra_deps():
    return [
        p for p in (
            os.environ.get("VP_PYDEPS"),
        )
        if p and Path(p).is_dir()
    ]


def _has_preloaded_tools_modules():
    return any(
        m == "tools"
        or m.startswith("tools.")
        or m.startswith("test_vp_")
        or m in ("vp_fixture_process", "tests.vp_fixture_process")
        for m in list(sys.modules)
    )


def load_pinned_tools_archive_index(tools_repo=None):
    from b5_tools_fixture import read_pinned_tools_archive

    archive_bytes = read_pinned_tools_archive(tools_repo)
    archive_sha256 = hashlib.sha256(archive_bytes).hexdigest()
    if archive_sha256 != PINNED_TOOLS_ARCHIVE_SHA256:
        raise AssertionError(f"Tools archive sha256 {archive_sha256} != {PINNED_TOOLS_ARCHIVE_SHA256}")
    file_digests = {}
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as tar:
        for member in tar.getmembers():
            if member.isfile():
                extracted = tar.extractfile(member)
                if extracted is not None:
                    file_digests[member.name] = hashlib.sha256(extracted.read()).hexdigest()
    return archive_bytes, archive_sha256, file_digests


def extract_pinned_tools_archive(dest_dir, tools_repo=None):
    archive_bytes, archive_sha256, file_digests = load_pinned_tools_archive_index(tools_repo=tools_repo)
    dest = Path(dest_dir)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, mode=0o700)
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as tar:
        tar.extractall(dest, filter="data")
    importlib.invalidate_caches()
    return dest.resolve(), archive_sha256, file_digests


def verify_loaded_tools_pin(*, allowed_root, file_digests=None):
    if allowed_root is None:
        raise AssertionError("allowed_root is required for Tools pin verification")
    root = Path(allowed_root).resolve()
    if not root.is_dir():
        raise AssertionError(f"allowed_root does not exist: {root}")
    if file_digests is None:
        _, _, file_digests = load_pinned_tools_archive_index()

    tools_pkg = sys.modules.get("tools")
    if tools_pkg is None or not hasattr(tools_pkg, "__path__"):
        raise AssertionError("tools package missing __path__")
    pkg_init = getattr(tools_pkg, "__file__", None)
    if pkg_init is not None and Path(pkg_init).resolve() != (root / "tools" / "__init__.py").resolve():
        raise AssertionError(f"unverified tools.__file__: {pkg_init}")
    pkg_paths = [Path(p).resolve() for p in tools_pkg.__path__]
    expected_tools_dir = (root / "tools").resolve()
    if not pkg_paths or pkg_paths[0] != expected_tools_dir:
        raise AssertionError(f"tools.__path__ head {pkg_paths} != {expected_tools_dir}")
    archive_tool_names = {
        Path(rel).name for rel in file_digests if rel.startswith("tools/") and rel.endswith(".py")
    }
    for extra_path in pkg_paths[1:]:
        if extra_path == expected_tools_dir:
            continue
        for tool_leaf in archive_tool_names:
            if (extra_path / tool_leaf).exists():
                raise AssertionError(f"conflicting Tools namespace path {extra_path} shadows {tool_leaf}")

    for req_mod in REQUIRED_TOOLS_MODULES:
        if req_mod not in sys.modules:
            raise AssertionError(f"required Tools module {req_mod} is not imported")

    candidate_names = sorted({
        *REQUIRED_TOOLS_MODULES,
        *(
            name for name, mod in list(sys.modules.items())
            if name.startswith("tools.")
            or name.startswith("test_vp_")
            or name in ("vp_fixture_process", "tests.vp_fixture_process")
            or (
                isinstance(getattr(mod, "__file__", None), str)
                and getattr(mod, "__file__", "")
                and Path(mod.__file__).resolve().is_relative_to(root)
            )
        ),
    })

    resolved_modules = {}
    for mod_name in candidate_names:
        mod = sys.modules.get(mod_name)
        if not isinstance(mod, types.ModuleType):
            raise AssertionError(f"imported Tools module {mod_name} is not a ModuleType")
        mod_file = getattr(mod, "__file__", None)
        if not isinstance(mod_file, str) or not mod_file:
            raise AssertionError(f"imported Tools module {mod_name} lacks __file__")
        mod_path = Path(mod_file).resolve()
        if not mod_path.is_file() or not mod_path.is_relative_to(root):
            raise AssertionError(f"imported Tools module {mod_name} outside {root}: {mod_path}")
        spec = getattr(mod, "__spec__", None)
        if not isinstance(spec, importlib.machinery.ModuleSpec) or spec.name != mod_name:
            raise AssertionError(f"imported Tools module {mod_name} lacks verified ModuleSpec")
        if not isinstance(spec.loader, importlib.machinery.SourceFileLoader):
            raise AssertionError(f"imported Tools module {mod_name} has non-file loader {spec.loader!r}")
        if not spec.origin or Path(spec.origin).resolve() != mod_path or Path(spec.loader.path).resolve() != mod_path:
            raise AssertionError(f"imported Tools module {mod_name} spec path mismatch")
        rel_path = mod_path.relative_to(root).as_posix()
        expected_rel = REQUIRED_TOOLS_MODULES.get(mod_name)
        if expected_rel is not None and rel_path != expected_rel:
            raise AssertionError(f"{mod_name} resolved to {rel_path}, expected {expected_rel}")
        if rel_path not in file_digests:
            raise AssertionError(f"{mod_name} ({rel_path}) absent from pinned commit {PINNED_TOOLS_COMMIT}")
        raw_bytes = mod_path.read_bytes()
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha != file_digests[rel_path]:
            raise AssertionError(f"{mod_name} ({rel_path}) sha256 {actual_sha} != pinned {file_digests[rel_path]}")

        tree = ast.parse(raw_bytes, filename=str(mod_path))
        compiled = compile(raw_bytes, str(mod_path), "exec")
        code_consts = {
            const.co_name: const
            for const in compiled.co_consts
            if isinstance(const, types.CodeType) and not const.co_name.startswith("<")
        }
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                raw_fn = mod.__dict__.get(node.name)
                unwrapped = inspect.unwrap(raw_fn) if raw_fn is not None else None
                if not inspect.isfunction(unwrapped):
                    raise AssertionError(f"{mod_name}.{node.name} missing or not a function")
                if Path(unwrapped.__code__.co_filename).resolve() != mod_path:
                    raise AssertionError(f"{mod_name}.{node.name} co_filename mismatch")
                if unwrapped.__code__.co_code != code_consts[node.name].co_code:
                    raise AssertionError(f"{mod_name}.{node.name} bytecode diverged from pinned file")
        for attr_val in mod.__dict__.values():
            unwrapped = inspect.unwrap(attr_val) if callable(attr_val) else None
            if inspect.isfunction(unwrapped) and unwrapped.__module__ == mod_name:
                if Path(unwrapped.__code__.co_filename).resolve() != mod_path:
                    raise AssertionError(f"{mod_name} carries foreign function {unwrapped!r}")

        resolved_modules[rel_path] = actual_sha

    fcbootl_mod = sys.modules["test_vp_fcbootl"]
    signers = {
        "main": list(getattr(fcbootl_mod, "MAIN_SIGNER", ())),
        "tools": list(getattr(fcbootl_mod, "TOOLS_SIGNER", ())),
    }
    if signers != EXPECTED_TOOLS_SIGNERS:
        raise AssertionError(f"test_vp_fcbootl signers {signers} != {EXPECTED_TOOLS_SIGNERS}")

    wire_mod = sys.modules["tools.vp_fc_wire"]
    schema_root = Path(getattr(wire_mod, "SCHEMA_ROOT", "")).resolve()
    if schema_root != (root / "tools" / "vp_tools_schemas").resolve():
        raise AssertionError(f"unverified wire.SCHEMA_ROOT: {schema_root}")
    verified_schemas = {}
    for rel_schema in sorted(file_digests):
        if rel_schema.startswith("tools/vp_tools_schemas/") and rel_schema.endswith(".json"):
            schema_file = root / rel_schema
            if not schema_file.is_file():
                raise AssertionError(f"missing pinned schema {rel_schema}")
            actual_schema_sha = hashlib.sha256(schema_file.read_bytes()).hexdigest()
            if actual_schema_sha != file_digests[rel_schema]:
                raise AssertionError(f"schema {rel_schema} diverged from pinned commit")
            verified_schemas[rel_schema] = actual_schema_sha
    if not verified_schemas:
        raise AssertionError("no Tools schemas verified")

    return {
        "verified_root": str(root),
        "modules": {rel: resolved_modules[rel] for rel in sorted(REQUIRED_TOOLS_MODULES.values())},
        "resolved_modules": dict(sorted(resolved_modules.items())),
        "schemas": verified_schemas,
        "signers": signers,
    }


CHILD_SITECUSTOMIZE_TEMPLATE = '''import ast, hashlib, importlib, importlib.machinery, inspect, json, os, sys, time, types
from pathlib import Path

def _verify_and_record_child_pin():
    fresh_before = not any(
        m == "tools"
        or m.startswith("tools.")
        or m.startswith("test_vp_")
        or m in ("vp_fixture_process", "tests.vp_fixture_process")
        for m in list(sys.modules)
    )
    if not fresh_before:
        sys.stderr.write("TOOLS_PIN_ERROR: preloaded Tools modules in child interpreter\\n")
        sys.stderr.flush()
        os._exit(97)
    spec_doc = json.loads(Path({digests_json!r}).read_text(encoding="utf-8"))
    root = Path(spec_doc["verified_root"]).resolve()
    file_digests = spec_doc["file_digests"]
    req_mods = spec_doc["required_modules"]
    exp_signers = spec_doc["expected_signers"]
    try:
        for req_name in req_mods:
            importlib.import_module(req_name)
        tools_pkg = sys.modules.get("tools")
        if tools_pkg is None or not hasattr(tools_pkg, "__path__"):
            raise AssertionError("tools package missing __path__")
        pkg_paths = [Path(p).resolve() for p in tools_pkg.__path__]
        exp_tools_dir = (root / "tools").resolve()
        if not pkg_paths or pkg_paths[0] != exp_tools_dir:
            raise AssertionError(f"tools.__path__ head {{pkg_paths}} != {{exp_tools_dir}}")
        archive_tool_names = {{
            Path(rel).name for rel in file_digests if rel.startswith("tools/") and rel.endswith(".py")
        }}
        for extra_p in pkg_paths[1:]:
            if extra_p == exp_tools_dir:
                continue
            for leaf in archive_tool_names:
                if (extra_p / leaf).exists():
                    raise AssertionError(f"conflicting child Tools namespace path {{extra_p}} shadows {{leaf}}")
        cands = sorted({{
            *req_mods,
            *(
                n for n, m in list(sys.modules.items())
                if n.startswith("tools.")
                or n.startswith("test_vp_")
                or n in ("vp_fixture_process", "tests.vp_fixture_process")
                or (
                    isinstance(getattr(m, "__file__", None), str)
                    and getattr(m, "__file__", "")
                    and Path(m.__file__).resolve().is_relative_to(root)
                )
            ),
        }})
        resolved = {{}}
        for mod_name in cands:
            mod = sys.modules.get(mod_name)
            if not isinstance(mod, types.ModuleType):
                raise AssertionError(f"{{mod_name}} not ModuleType")
            mod_file = getattr(mod, "__file__", None)
            if not isinstance(mod_file, str) or not mod_file:
                raise AssertionError(f"{{mod_name}} lacks __file__")
            mod_path = Path(mod_file).resolve()
            if not mod_path.is_file() or not mod_path.is_relative_to(root):
                raise AssertionError(f"{{mod_name}} outside {{root}}: {{mod_path}}")
            mspec = getattr(mod, "__spec__", None)
            if not isinstance(mspec, importlib.machinery.ModuleSpec) or mspec.name != mod_name:
                raise AssertionError(f"{{mod_name}} invalid ModuleSpec")
            if not isinstance(mspec.loader, importlib.machinery.SourceFileLoader):
                raise AssertionError(f"{{mod_name}} invalid loader")
            if Path(mspec.origin).resolve() != mod_path or Path(mspec.loader.path).resolve() != mod_path:
                raise AssertionError(f"{{mod_name}} spec path mismatch")
            rel_path = mod_path.relative_to(root).as_posix()
            if mod_name in req_mods and rel_path != req_mods[mod_name]:
                raise AssertionError(f"{{mod_name}} rel {{rel_path}} != {{req_mods[mod_name]}}")
            raw_bytes = mod_path.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            if file_digests.get(rel_path) != sha:
                raise AssertionError(f"{{mod_name}} sha256 mismatch")
            tree = ast.parse(raw_bytes, filename=str(mod_path))
            compiled = compile(raw_bytes, str(mod_path), "exec")
            code_consts = {{
                c.co_name: c for c in compiled.co_consts
                if isinstance(c, types.CodeType) and not c.co_name.startswith("<")
            }}
            for node in tree.body:
                if isinstance(node, ast.FunctionDef):
                    fn = inspect.unwrap(mod.__dict__.get(node.name)) if mod.__dict__.get(node.name) is not None else None
                    if not inspect.isfunction(fn):
                        raise AssertionError(f"{{mod_name}}.{{node.name}} missing")
                    if Path(fn.__code__.co_filename).resolve() != mod_path:
                        raise AssertionError(f"{{mod_name}}.{{node.name}} co_filename mismatch")
                    if fn.__code__.co_code != code_consts[node.name].co_code:
                        raise AssertionError(f"{{mod_name}}.{{node.name}} bytecode mismatch")
            resolved[rel_path] = sha
        fcb = sys.modules["test_vp_fcbootl"]
        signers = {{"main": list(getattr(fcb, "MAIN_SIGNER", ())), "tools": list(getattr(fcb, "TOOLS_SIGNER", ()))}}
        if signers != exp_signers:
            raise AssertionError(f"signers {{signers}} != {{exp_signers}}")
        wire_mod = sys.modules["tools.vp_fc_wire"]
        if Path(getattr(wire_mod, "SCHEMA_ROOT", "")).resolve() != (root / "tools" / "vp_tools_schemas").resolve():
            raise AssertionError("SCHEMA_ROOT mismatch")
        schemas = {{}}
        for rel_s in sorted(file_digests):
            if rel_s.startswith("tools/vp_tools_schemas/") and rel_s.endswith(".json"):
                sf = root / rel_s
                if not sf.is_file() or hashlib.sha256(sf.read_bytes()).hexdigest() != file_digests[rel_s]:
                    raise AssertionError(f"schema {{rel_s}} mismatch")
                schemas[rel_s] = file_digests[rel_s]
        rec = {{
            "pid": os.getpid(),
            "fresh_before_import": True,
            "verified_root": str(root),
            "modules": {{rel: resolved[rel] for rel in sorted(req_mods.values())}},
            "resolved_modules": dict(sorted(resolved.items())),
            "schemas": schemas,
            "signers": signers,
        }}
        with open({pin_log!r}, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(rec, sort_keys=True) + "\\n")
    except BaseException as exc:
        sys.stderr.write(f"TOOLS_PIN_ERROR: {{exc}}\\n")
        sys.stderr.flush()
        os._exit(97)

_verify_and_record_child_pin()
import b5_desk_preflight as preflight
preflight.DESK_PROFILE_SHA256 = {desk_profile_sha256!r}
preflight.TOOLS_REVISION = {tools_revision!r}
preflight.REL3_REVISION = {rel3_revision!r}
preflight.LAUNCH_FENCE_REVISIONS = {{preflight.TOOLS_REVISION}}
preflight.active_invocation = lambda: ({active_invocation_id!r}, 1)
time.monotonic_ns = lambda: {monotonic_ns}
'''


def _scrub_conflicting_tools_sys_path(allowed_root, file_digests=None):
    root = Path(allowed_root).resolve()
    allowed = {root, (root / "tests").resolve()}
    archive_tool_names = (
        {Path(rel).name for rel in file_digests if rel.startswith("tools/") and rel.endswith(".py")}
        if file_digests
        else {"vp_fc_wire.py", "mv_identity.py", "xpra_tile_r3_contracts.py", "ownership.py"}
    )
    cleaned = []
    for entry in sys.path:
        resolved = Path(entry or ".").resolve()
        if resolved in allowed:
            cleaned.append(entry)
            continue
        if (resolved / "test_vp_fcbootl.py").exists() or any(
            (resolved / "tools" / leaf).exists() for leaf in archive_tool_names
        ):
            continue
        cleaned.append(entry)
    sys.path[:] = [str(root), str(root / "tests"), *_tools_extra_deps(), *cleaned]


_TOOLS_PRELOADED_AT_IMPORT = _has_preloaded_tools_modules()
_MODULE_PINNED_TOOLS_DIR = None
_MODULE_ARCHIVE_SHA256 = None
_MODULE_FILE_DIGESTS = None
_MODULE_VERIFIED_PIN = None

if os.environ.get("VP_B5_VERIFIED_TOOLS_DIR"):
    if _TOOLS_PRELOADED_AT_IMPORT:
        raise AssertionError("Tools modules were preloaded before fresh interpreter bootstrap")
    _, _MODULE_ARCHIVE_SHA256, _MODULE_FILE_DIGESTS = load_pinned_tools_archive_index()
    _MODULE_PINNED_TOOLS_DIR = Path(os.environ["VP_B5_VERIFIED_TOOLS_DIR"]).resolve()
    _scrub_conflicting_tools_sys_path(_MODULE_PINNED_TOOLS_DIR, _MODULE_FILE_DIGESTS)
    for _req_mod in REQUIRED_TOOLS_MODULES:
        importlib.import_module(_req_mod)
    _MODULE_VERIFIED_PIN = verify_loaded_tools_pin(
        allowed_root=_MODULE_PINNED_TOOLS_DIR, file_digests=_MODULE_FILE_DIGESTS,
    )
elif not _TOOLS_PRELOADED_AT_IMPORT and os.environ.get("VP_B5_USE_AMBIENT_TOOLS_IMPORT") != "1":
    _auto_dir = Path(tempfile.mkdtemp(prefix="b5-driver-pinned-8a00cea74-"))
    atexit.register(shutil.rmtree, _auto_dir, True)
    _MODULE_PINNED_TOOLS_DIR, _MODULE_ARCHIVE_SHA256, _MODULE_FILE_DIGESTS = extract_pinned_tools_archive(_auto_dir)
    _scrub_conflicting_tools_sys_path(_MODULE_PINNED_TOOLS_DIR, _MODULE_FILE_DIGESTS)
    for _req_mod in REQUIRED_TOOLS_MODULES:
        importlib.import_module(_req_mod)
    _MODULE_VERIFIED_PIN = verify_loaded_tools_pin(
        allowed_root=_MODULE_PINNED_TOOLS_DIR, file_digests=_MODULE_FILE_DIGESTS,
    )

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
os.environ.setdefault(
    "PYTHONPATH",
    os.pathsep.join([str(Path(__file__).resolve().parents[2] / "tools"), *_tools_extra_deps()]),
)

import test_vp_qemu_desk as tools_desk
from test_vp_fcbootl import MAIN_SIGNER, TOOLS_SIGNER
from tools import vp_fc_wire as wire

import b5_desk_driver as driver
import b5_desk_gate as gate
import b5_desk_preflight as preflight
from fc_boot import write_record
from fc_boot_owner import read_record

ADAPTER = '''
"""Fixture QEMU/xpra desk for the B5 driver. It signals no host process."""
from contextlib import closing
import os
from pathlib import Path
import socket

CGROUPS, PROC, RUNTIME = %r, %r, %r
GIB = 1024 ** 3
LIMITS = {"memory.high": GIB, "memory.max": 2 * GIB, "memory.swap.max": 0, "pids.max": 64}
MEMBERS = ((4210, "runtime"), (4211, "supervisor"), (4212, "helper"))
NAMES = {"control": "control.sock", "guest_ready": "ready.sock", "xpra": "xpra.sock", "helpers": ["helper.sock"]}


def launch(grant, claim, root):
    """Start the paused desk; None attests that nothing was spawned."""
    if os.path.lexists(root / "fixture-no-spawn"):
        return None
    runtime, scope = Path(RUNTIME) / claim["attempt_id"], Path(CGROUPS) / (claim["attempt_id"] + ".scope")
    runtime.mkdir(mode=0o700)
    scope.mkdir()
    info = scope.stat()
    loose = os.path.lexists(root / "fixture-loose-guardian")
    for name, value in {**LIMITS, "memory.max": 4 * GIB if loose else LIMITS["memory.max"]}.items():
        (scope / name).write_text(f"{value}\\n")
    (scope / "cpu.max").write_text("100000 100000\\n")
    (scope / "cgroup.procs").write_text("".join(f"{pid}\\n" for pid, _ in MEMBERS))
    for pid, _ in MEMBERS:
        (Path(PROC) / str(pid)).mkdir()
        (Path(PROC) / str(pid) / "stat").write_text(f"{pid} (fake) S " + "0 " * 18 + "20\\n")
        (Path(PROC) / str(pid) / "environ").write_bytes(b"PATH=/usr/bin\\x00")
    (runtime / "private.qcow2").touch()
    for name in ("control.sock", "ready.sock", "xpra.sock", "helper.sock"):
        with closing(socket.socket(socket.AF_UNIX)) as endpoint:
            endpoint.bind(str(runtime / name))
    return {"schema": "vp.qemu_desk_launch/v1", "claim": claim, "incarnation": "fixture-desk-1",
            "scope": {"path": str(scope), "device": str(info.st_dev), "inode": str(info.st_ino),
                      "invocation_id": "fixture-invocation"},
            "members": [{"pid": pid, "role": role, "start_ticks": "20"} for pid, role in MEMBERS],
            "sockets": NAMES, "overlay_path": "private.qcow2"}


def stop(inventory, root):
    """Remove only the registered leaves of this attempt."""
    if os.path.lexists(root / "fixture-keep-live"):
        return
    attempt_id = inventory["claim"]["attempt_id"]
    for directory in (Path(inventory["scope"]["path"]), Path(RUNTIME) / attempt_id,
                      *(Path(PROC) / str(member["pid"]) for member in inventory["members"])):
        if directory.exists():
            for leaf in directory.iterdir():
                leaf.unlink()
            directory.rmdir()


def observe(inventory, root):
    """Report the closure only while every registered member is absent."""
    if any(os.path.lexists(Path(PROC) / str(member["pid"])) for member in inventory["members"]):
        return None
    return {"members": [{"pid": member["pid"], "role": member["role"], "start_ticks": member["start_ticks"],
                         "absence": "pid_absent", "exit": {"kind": "exit", "code": 0}}
                        for member in inventory["members"]],
            "backstop": "none", "peak_bytes": GIB, "overlay_removed": True, "open_overlay_users": 0}
'''


KILLED_AFTER_BIRTH_ADAPTER = '''

_FIXTURE_BIRTH_LAUNCH = launch


def launch(grant, claim, root, *, intent_receipt=None):
    """Birth the desk, seal what the spawn gate and custodian record, then die like a SIGKILLed owner."""
    import signal
    import qemu_desk_launch as qdl
    from fc_boot import digest, write_record

    inventory = _FIXTURE_BIRTH_LAUNCH(grant, claim, root)
    attempt_id = claim["attempt_id"]
    extra = Path(RUNTIME).parent / ("fixture-born-" + attempt_id)
    shm, capsule = extra / "shm", extra / "capsule"
    for directory in (shm, capsule):
        directory.mkdir(parents=True, mode=0o700)

    def identity(path):
        info = path.stat()
        return {"path": str(path), "device": str(info.st_dev), "inode": str(info.st_ino)}

    secret, gate_key = "ab" * 32, "cd" * 32
    birthing = {
        "schema": "vp.qemu_desk_custody/v2", "phase": "birthing", "run_id": root.name[len("desk-"):],
        "boot_id": claim["boot_id"], "attempt_id": attempt_id, "claim": claim,
        "incarnation": inventory["incarnation"], "intent_transaction_id": intent_receipt["transaction_id"],
        "intent_receipt_sha256": digest(intent_receipt), "launch_token": intent_receipt["launch_token"],
        "gate_hmac_key": gate_key, "control_secret": secret, "cgroup_root": CGROUPS,
        "cgroup_mount_root": CGROUPS, "runtime_root": RUNTIME, "proc_root": PROC, "real_cgroupfs": False,
        "scope": inventory["scope"], "runtime": identity(Path(RUNTIME) / attempt_id),
        "shm": identity(shm), "capsule_dir": identity(capsule),
        "custodian": {"pid": 4211, "start_ticks": "20", "ctl_socket": str(capsule / "ctl.sock")},
    }
    birthing["custody_hmac"] = qdl._custody_seal(secret, birthing)
    outcome = {
        "schema": "vp.spawn_gate_outcome/v1", "attempt_id": attempt_id, "boot_id": claim["boot_id"],
        "incarnation": inventory["incarnation"], "scope_invocation_id": inventory["scope"]["invocation_id"],
        "intent_transaction_id": intent_receipt["transaction_id"],
        "intent_receipt_sha256": digest(intent_receipt), "launch_token": intent_receipt["launch_token"],
        "decided_mono_ns": "1", "gate_closed": False, "spawn_in_progress": False, "spawned": True,
        "reason": "spawned", "entry_pid": 4212, "entry_start_ticks": "20",
        "qemu_pid": 4210, "qemu_start_ticks": "20",
    }
    outcome["gate_hmac"] = qdl._seal_gate_outcome_python(gate_key, outcome)
    ready = {key: value for key, value in birthing.items() if key != "custody_hmac"}
    ready.update(phase="ready", inventory=inventory)
    ready["custody_hmac"] = qdl._custody_seal(secret, ready)
    write_record(root / "spawn-gate-outcome.json", outcome)
    write_record(root / "desk-custody.json", birthing)
    # What the surviving custodian publishes once the desk is ready.
    write_record(root / "fixture-custodian-ready.json", ready)
    write_record(root / "fixture-killed-after-birth.json", {"pid": os.getpid()})
    os.kill(os.getpid(), signal.SIGKILL)


def recover_custody_inventory(grant, claim, root):
    import qemu_desk_launch as qdl

    env = qdl.LaunchEnv(cgroup_root=CGROUPS, cgroup_mount_root=CGROUPS, runtime_root=RUNTIME,
                        proc_root=PROC, allow_synthetic_cgroup_for_tests=True)
    return qdl.recover_custody_inventory(grant, claim, root, env=env)
'''


class DriverDeskLifecycle(unittest.TestCase):
    def setUp(self):
        if (
            self._testMethodName == "test_cli_and_mcp_provenance_refusal_recovery_and_overlapping_desk_ops"
            and os.environ.get("VP_B5_FRESH_DRIVER_PARENT") != "1"
        ):
            self._delegated_fresh_parent = True
            return
        self._delegated_fresh_parent = False
        if _MODULE_PINNED_TOOLS_DIR is not None and _MODULE_FILE_DIGESTS is not None:
            self.verified_parent_pin = verify_loaded_tools_pin(
                allowed_root=_MODULE_PINNED_TOOLS_DIR, file_digests=_MODULE_FILE_DIGESTS,
            )
        else:
            self.verified_parent_pin = None
        self.tools = tools_desk.QemuDesk()
        self.addCleanup(self.tools.doCleanups)
        self.tools.setUp()
        self.fx = self.tools.fx
        self.fx.boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        self.tools.headroom = replace(self.tools.headroom, boot_id=self.fx.boot)
        self.run_id = "7" * 32
        self.ledger = self.tools.root / "LIVE_LINES.jsonl"
        self.ledger.touch()
        if _MODULE_PINNED_TOOLS_DIR is not None and _MODULE_VERIFIED_PIN is not None:
            self.pinned_tools_dir = _MODULE_PINNED_TOOLS_DIR
            self.pinned_tools_archive_sha256 = _MODULE_ARCHIVE_SHA256
            self.pinned_tools_file_digests = _MODULE_FILE_DIGESTS
            self.pinned_tools_expected = _MODULE_VERIFIED_PIN
        else:
            self.pinned_tools_dir, self.pinned_tools_archive_sha256, self.pinned_tools_file_digests = (
                extract_pinned_tools_archive(self.tools.root / "pinned-tools-8a00cea74")
            )
            self.pinned_tools_expected = {
                "verified_root": str(self.pinned_tools_dir),
                "modules": {
                    rel: self.pinned_tools_file_digests[rel]
                    for rel in sorted(REQUIRED_TOOLS_MODULES.values())
                },
                "schemas": {
                    rel: sha for rel, sha in sorted(self.pinned_tools_file_digests.items())
                    if rel.startswith("tools/vp_tools_schemas/") and rel.endswith(".json")
                },
                "signers": EXPECTED_TOOLS_SIGNERS,
            }
        self.child_pin_log = self.tools.root / "child-tools-pins.jsonl"
        self.child_pin_digests_json = self.tools.root / "expected-tools-archive-digests.json"
        self.child_pin_digests_json.write_text(
            json.dumps({
                "verified_root": str(self.pinned_tools_dir),
                "file_digests": self.pinned_tools_file_digests,
                "required_modules": REQUIRED_TOOLS_MODULES,
                "expected_signers": EXPECTED_TOOLS_SIGNERS,
            }, sort_keys=True),
            encoding="utf-8",
        )
        self.check_tools = preflight.check_tools
        self.enterContext(patch.object(preflight, "check_tools", return_value=None))
        self.enterContext(patch.object(preflight, "DESK_PROFILE_SHA256", self.tools.pin))
        self.enterContext(patch.object(preflight, "TOOLS_REVISION", "d" * 40))
        self.enterContext(patch.object(preflight, "REL3_REVISION", "d" * 40))
        self.enterContext(patch.object(preflight, "LAUNCH_FENCE_REVISIONS", {"d" * 40}))

    def adapter(self):
        path = self.tools.root / "fixture_desk_adapter.py"
        path.write_text(ADAPTER % (str(self.fx.cgroups), str(self.fx.proc), str(self.fx.runtime)), encoding="utf-8")
        return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def write_config(self, adapter=None, *, legacy=False):
        self.journal = self.tools.root / "driver-journal"
        self.journal.mkdir(mode=0o700, exist_ok=True)
        profile, guardian = self.tools.root / "desk-profile.json", self.tools.root / "guardian.json"
        write_record(profile, self.tools.profile)
        write_record(guardian, self.tools.policy)
        config = {
            "mode": "TOOLS_SOCKET", "host_id": self.fx.config["host_id"], "socket_path": self.fx.endpoint,
            "contract_root": str(wire.SCHEMA_ROOT), "journal_root": str(self.journal),
            "live_lines": str(self.ledger),
            "cgroup_root": str(self.fx.cgroups), "runtime_root": str(self.fx.runtime),
            "evidence_root": str(self.fx.evidence),
            "tools_signer": {"iss": TOOLS_SIGNER[0], "kid": TOOLS_SIGNER[1],
                             "key_path": str(self.fx.private_keys["tools"][1])},
            "main_signer": {"iss": MAIN_SIGNER[0], "kid": MAIN_SIGNER[1],
                            "key_path": str(self.fx.private_keys["main"][0])},
            "profile": {"path": str(profile), "sha256": self.tools.pin},
            "guardian": {"path": str(guardian), "sha256": wire.digest(self.tools.policy)},
        }
        if adapter:
            config["adapter"] = adapter
        if legacy:
            config["legacy_live_lines"] = {self.run_id: str(self.ledger)}
        path = self.tools.root / "driver.json"
        write_record(path, config)
        return path

    @property
    def attempt(self):
        return self.journal / f"desk-{self.run_id}"

    def rows(self):
        return [json.loads(line) for line in self.ledger.read_text(encoding="utf-8").splitlines()]

    def publish_tools(self, event, **fields):
        with self.ledger.open("a", encoding="utf-8") as ledger:
            ledger.write(json.dumps({
                "front": "Tools", "what": "fcbootl-next", "event": event,
                "socket": str(self.fx.endpoint), "unit": preflight.UNIT.removesuffix(".service"),
                "revision": preflight.TOOLS_REVISION, "invocation_id": "a" * 32,
                "desk": event == "READY", "profiles": [self.tools.pin], **fields,
            }) + "\n")

    def invoke(self, argv, rc=0):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), redirect_stdout(out), redirect_stderr(err):
            status = driver.main(argv)
        self.assertEqual(status, rc, err.getvalue() or out.getvalue())
        return json.loads(out.getvalue())

    def subprocess_env(self):
        fixture = self.tools.root / "sitecustomize.py"
        fixture.write_text(
            CHILD_SITECUSTOMIZE_TEMPLATE.format(
                digests_json=str(self.child_pin_digests_json),
                pin_log=str(self.child_pin_log),
                desk_profile_sha256=self.tools.pin,
                tools_revision=preflight.TOOLS_REVISION,
                rel3_revision=preflight.REL3_REVISION,
                active_invocation_id="a" * 32,
                monotonic_ns=self.fx.now,
            ),
            encoding="utf-8",
        )
        env = dict(os.environ)
        env.pop("VP_B5_VERIFIED_TOOLS_DIR", None)
        env.pop("VP_B5_FRESH_DRIVER_PARENT", None)
        paths = [
            str(fixture.parent),
            str(self.pinned_tools_dir),
            str(self.pinned_tools_dir / "tests"),
            str(Path(driver.__file__).resolve().parent),
            str(Path(__file__).resolve().parent),
            *_tools_extra_deps(),
        ]
        env["PYTHONPATH"] = os.pathsep.join(paths)
        return env

    def _read_child_pin_records(self):
        if not self.child_pin_log.exists():
            return []
        return [
            json.loads(line)
            for line in self.child_pin_log.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def _assert_child_pin_record(self, rec):
        self.assertTrue(rec["fresh_before_import"])
        self.assertEqual(rec["verified_root"], str(self.pinned_tools_dir))
        self.assertEqual(rec["modules"], self.pinned_tools_expected["modules"])
        self.assertEqual(rec["schemas"], self.pinned_tools_expected["schemas"])
        self.assertEqual(rec["signers"], EXPECTED_TOOLS_SIGNERS)
        self.assertGreaterEqual(len(rec["resolved_modules"]), len(REQUIRED_TOOLS_MODULES))
        for rel_path, sha in rec["resolved_modules"].items():
            self.assertEqual(sha, self.pinned_tools_file_digests[rel_path])

    def run_emitted_argv(self, argv, *, rc=0):
        self.assertNotIn("--inside-owner", argv)
        before_count = len(self._read_child_pin_records())
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, env=self.subprocess_env(),
                              text=True, capture_output=True, check=False, timeout=30)
        self.assertEqual(done.returncode, rc, done.stderr or done.stdout)
        after_records = self._read_child_pin_records()
        new_records = after_records[before_count:]
        self.assertGreaterEqual(len(new_records), 1, "child interpreter did not record verified Tools pin")
        for rec in new_records:
            self._assert_child_pin_record(rec)
        lines = [json.loads(line) for line in done.stdout.splitlines() if line.strip()]
        return lines[0] if len(lines) == 1 else lines

    def drive(self, mode, rc=0):
        argv = ["--inside-owner", "--config", str(self.config), "--run-id", self.run_id, mode]
        if mode != "--replay":
            argv += ["--live-lines", str(self.ledger)]
        return self.invoke(argv, rc)

    def open_registered_desk(self):
        opened = self.drive("--open")
        # Driver itself obtained durable begin_desk_launch and registered register_desk_launch over the Tools wire.
        claim = read_record(self.attempt / "claim.json")
        intent_doc = read_record(self.attempt / "launch-intent.json")
        launch_doc = read_record(self.attempt / "launch.json")
        self.assertEqual(intent_doc["intent_receipt"]["schema"], "vp.desk_launch_intent_receipt/v1")
        self.assertEqual(launch_doc["launch_receipt"]["schema"], "vp.desk_launch_receipt/v1")
        self.assertFalse(self.fx.service.begin_desk_launch(claim, self.tools.peer))
        return opened

    def test_open_without_desk_ready_never_enters_custody(self):
        self.config = self.write_config(self.adapter())
        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            result = self.drive("--open", rc=1)
            self.assertEqual((result["outcome"], result["code"]),
                             ("refused", "TOOLS_NEXT_READY_RECORD_ABSENT"))
            self.assertTrue(result["reason"])
            self.assertIsNotNone(result["retry_after"])
            self.assertIn("--check", result["next_command"]["argv"])
            self.assertFalse(self.attempt.exists())
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertEqual(self.rows(), [])

            # T02: wrong peer revision and missing launch fence each refuse before reservation or spawn.
            self.publish_tools("READY", revision="e" * 40)
            wrong_rev = self.drive("--open", rc=1)
            self.assertEqual((wrong_rev["outcome"], wrong_rev["code"]),
                             ("refused", "TOOLS_NEXT_PIN_MISMATCH"))
            self.assertIsNone(wrong_rev["retry_after"])
            self.assertEqual(wrong_rev["next_command"]["scope"], "after_required_evidence")
            self.assertFalse(self.attempt.exists())

            self.publish_tools("READY")
            with patch.object(preflight, "LAUNCH_FENCE_REVISIONS", frozenset()):
                no_fence = self.drive("--open", rc=1)
            self.assertEqual((no_fence["outcome"], no_fence["code"]),
                             ("refused", "TOOLS_DESK_AUTHORITY_UNAVAILABLE"))
            self.assertIsNone(no_fence["retry_after"])
            self.assertEqual(no_fence["next_command"]["scope"], "after_required_evidence")
            self.assertFalse(self.attempt.exists())
            self.assertEqual(self.fx.total_charge(), 0)
            with self.fx.service.store.transaction() as (db, _):
                self.assertEqual(db.execute("SELECT count(*) FROM attempts").fetchone()[0], 0)

    def test_open_rejects_a_configured_profile_outside_the_ready_pin(self):
        self.config = self.write_config(self.adapter())
        with (self.tools.server(),
              patch.object(preflight, "DESK_PROFILE_SHA256", "0" * 64)):
            result = self.drive("--open", rc=1)
        self.assertEqual((result["outcome"], result["code"]), ("refused", "DESK_PROFILE_UNQUALIFIED"))
        self.assertTrue(result["reason"])
        self.assertIsNone(result["retry_after"])
        self.assertEqual(result["next_command"]["scope"], "after_required_evidence")
        self.assertIn("--open", result["next_command"]["argv"])
        self.assertFalse((self.attempt / "grant.json").exists())
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual(self.rows(), [])

    def test_open_replays_committed_terminal_after_tools_hold(self):
        self.config = self.write_config(self.adapter())
        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY")
            opened = self.open_registered_desk()
            charge = self.fx.total_charge()
            self.assertGreater(charge, 0)
            self.publish_tools("HOLD")
            ledger = self.ledger.read_bytes()
            self.assertEqual(self.check_tools(self.ledger, Path(self.fx.endpoint))[0],
                             "TOOLS_DESK_AUTHORITY_UNAVAILABLE")

            self.assertEqual(self.drive("--open"), opened)
            self.assertEqual(self.fx.total_charge(), charge)
            self.assertEqual(self.ledger.read_bytes(), ledger)
            self.drive("--stop")
        self.assertEqual(self.fx.total_charge(), 0)

    def test_open_refuses_hold_published_between_preflight_and_reserve(self):
        self.config = self.write_config(self.adapter())
        load_profile = driver.load_profile

        def withdraw_authority(pin):
            self.publish_tools("HOLD")
            return load_profile(pin)

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1)),
              patch.object(driver, "load_profile", side_effect=withdraw_authority)):
            self.publish_tools("READY")
            self.assertIsNone(self.check_tools(self.ledger, Path(self.fx.endpoint)))
            result = self.drive("--open", rc=1)

        self.assertEqual((result["outcome"], result["code"]),
                         ("refused", "TOOLS_DESK_AUTHORITY_UNAVAILABLE"))
        self.assertTrue(result["reason"])
        self.assertIsNone(result["retry_after"])
        self.assertEqual(result["next_command"]["scope"], "after_required_evidence")
        self.assertIn("--check", result["next_command"]["argv"])
        self.assertFalse((self.journal / "desk-tools.json").exists())
        self.assertFalse((self.attempt / "grant.json").exists())
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([row["event"] for row in self.rows()], ["READY", "HOLD"])

    def test_hold_during_grant_issuance_retires_without_claim_or_launch(self):
        self.config = self.write_config(self.adapter())
        issue = self.fx.service._issue

        def withdraw_before_issue(*args, **kwargs):
            self.publish_tools("HOLD")
            return issue(*args, **kwargs)

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1)),
              patch.object(driver.DeskCustody, "claim", autospec=True,
                           side_effect=driver.DeskCustody.claim) as claim):
            self.publish_tools("READY")
            with patch.object(self.fx.service, "_issue", side_effect=withdraw_before_issue) as issuance:
                refused = self.drive("--open", rc=1)
            issuance.assert_called_once()
            claim.assert_not_called()
            self.assertEqual(refused["code"], "DESK_UNCLAIMED_RELEASE_PENDING")
            self.assertGreater(refused["retry_after"], 0)
            self.assertEqual(refused["next_command"]["scope"], "current_lane")
            self.assertIn("--stop", refused["next_command"]["argv"])
            for name in ("claim.json", "launch-intent.json", "terminal-open.json", "release.json"):
                self.assertFalse((self.attempt / name).exists(), name)
            grant = read_record(self.attempt / "grant.json")
            held = read_record(self.attempt / "unclaimed-release-held.json")
            self.assertEqual(held["disposition"], "held_until_expiry")
            self.assertEqual(held["expires_mono_ns"], grant["expires_mono_ns"])
            self.assertEqual(refused["retry_after"],
                             (int(grant["expires_mono_ns"]) - self.fx.now + 999_999_999) // 1_000_000_000)
            self.assertFalse((self.fx.runtime / grant["attempt_id"]).exists())
            self.assertEqual(self.fx.total_charge() * 1024, grant["ram_reservation_bytes"])

            self.publish_tools("READY")
            self.assertEqual(self.drive("--open", rc=1), refused)
            self.fx.now = int(grant["expires_mono_ns"])
            stopped = self.run_emitted_argv(refused["next_command"]["argv"])
            receipt = read_record(self.attempt / "release.json")
            self.assertEqual(stopped["release_basis"], "unclaimed_fenced")
            self.assertEqual(stopped["receipt_sha256"], wire.digest(receipt))
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertEqual(self.drive("--stop"), stopped)
            self.assertEqual(self.drive("--open", rc=1)["code"], "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
            claim.assert_not_called()
        self.assertEqual([row["event"] for row in self.rows()], ["READY", "START", "HOLD", "READY", "END"])

    def test_advertised_early_fence_retires_a_withdrawn_grant_before_expiry(self):
        self.config = self.write_config(self.adapter())
        service = self.fx.service
        issue = service._issue

        def withdraw_before_issue(*args, **kwargs):
            self.publish_tools("HOLD", desk_unclaimed_early_release=True)
            return issue(*args, **kwargs)

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1)),
              patch.object(service, "_issue", side_effect=withdraw_before_issue),
              patch.object(driver.DeskCustody, "claim", autospec=True) as claim):
            self.publish_tools("READY")
            refused = self.drive("--open", rc=1)
            self.assertEqual(refused["code"], "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
            claim.assert_not_called()
            self.assertFalse((self.attempt / "launch-intent.json").exists())
            self.assertFalse((self.attempt / "unclaimed-release-held.json").exists())
            grant = read_record(self.attempt / "grant.json")
            receipt = read_record(self.attempt / "release.json")
            self.assertEqual(receipt["transaction_id"], grant["admission_request_id"])
            self.assertLess(int(receipt["released_mono_ns"]), int(grant["expires_mono_ns"]))
            self.assertEqual(self.fx.total_charge(), 0)
            stopped = self.drive("--stop")
            self.assertEqual(stopped["release_basis"], "unclaimed_withdrawn")
            self.assertEqual(stopped["receipt_sha256"], wire.digest(receipt))
            self.assertEqual(self.drive("--stop"), stopped)
        self.assertEqual([row["event"] for row in self.rows()], ["READY", "START", "HOLD", "END"])

    def test_stop_replays_committed_early_fence_after_capability_withdrawal(self):
        self.config = self.write_config(self.adapter())
        service = self.fx.service
        issue = service._issue

        def withdraw_before_issue(*args, **kwargs):
            self.publish_tools("HOLD", desk_unclaimed_early_release=True)
            return issue(*args, **kwargs)

        with (self.tools.server() as server,
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1)),
              patch.object(service, "_issue", side_effect=withdraw_before_issue),
              patch.object(service, "_release", wraps=service._release) as fence,
              patch.object(driver.DeskCustody, "claim", autospec=True) as claim):
            # Drop the wire reply for the desk-release using the original grant transaction, once Tools has debited it.
            send_reply = server.send_reply

            def lose_withdrawal_reply(channel, frame, op, transaction_id):
                if op == "desk-release":
                    raise BrokenPipeError("lost committed early fence reply")
                return send_reply(channel, frame, op, transaction_id)

            self.publish_tools("READY")
            with patch.object(server, "send_reply", side_effect=lose_withdrawal_reply):
                unknown = self.drive("--open", rc=4)
            tx = read_record(self.attempt / "early-release.json")["transaction_id"]
            self.assertIn(tx, unknown["next_command"]["argv"])
            self.assertEqual(unknown["code"], "OUTCOME_UNKNOWN")
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertFalse((self.attempt / "release.json").exists())

            self.publish_tools("HOLD")
            self.assertFalse(preflight.early_release_advertised(self.ledger, Path(self.fx.endpoint)))
            request = driver.DeskCustody._request
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=request) as send:
                stopped = self.drive("--stop")
                self.assertEqual([call.args[3] for call in send.call_args_list], [tx])
            claim.assert_not_called()
            fence.assert_called_once()
            self.assertFalse((self.attempt / "launch-intent.json").exists())
            self.assertFalse((self.attempt / "unclaimed-release-held.json").exists())
            receipt = read_record(self.attempt / "release.json")
            self.assertEqual(stopped["release_basis"], "unclaimed_withdrawn")
            self.assertEqual(stopped["receipt_sha256"], wire.digest(receipt))
            self.assertEqual(self.drive("--stop"), stopped)
        self.assertEqual([row["event"] for row in self.rows()], ["READY", "START", "HOLD", "HOLD", "END"])

    def test_tools_rejection_of_advertised_early_fence_holds_until_expiry(self):
        self.config = self.write_config(self.adapter())
        issue = self.fx.service._issue

        def withdraw_before_issue(*args, **kwargs):
            self.publish_tools("HOLD", desk_unclaimed_early_release=True)
            return issue(*args, **kwargs)

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1)),
              patch.object(self.fx.service, "_issue", side_effect=withdraw_before_issue),
              patch.object(self.fx.service, "_withdraw_desk", return_value={"outcome": "refused", "code": "NOT_WITHDRAWABLE"}) as fence):
            self.publish_tools("READY")
            held = self.drive("--open", rc=1)
            self.assertEqual(held["disposition"], "held_until_expiry")
            fence.assert_called_once()
            grant = read_record(self.attempt / "grant.json")
            self.assertEqual(self.fx.total_charge() * 1024, grant["ram_reservation_bytes"])
            self.assertFalse((self.attempt / "release.json").exists())
            self.assertEqual(self.drive("--stop", rc=1), held)
            fence.assert_called_once()
            self.fx.now = int(grant["expires_mono_ns"])
            stopped = self.run_emitted_argv(held["next_command"]["argv"])
            self.assertEqual(stopped["release_basis"], "unclaimed_fenced")
            self.assertEqual(self.fx.total_charge(), 0)

    def test_claim_intent_replay_requires_ready_before_first_claim(self):
        self.config = self.write_config(self.adapter())
        driver_record_once = driver.record_once

        def interrupt_after_intent(path, record):
            driver_record_once(path, record)
            if path.name == "claim-intent.json":
                raise RuntimeError("interrupted before claim")

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY")
            with patch.object(driver, "record_once", side_effect=interrupt_after_intent):
                with self.assertRaisesRegex(RuntimeError, "interrupted before claim"):
                    self.drive("--open")
            self.assertTrue((self.attempt / "claim-intent.json").is_file())
            self.publish_tools("HOLD")
            with patch.object(driver.DeskCustody, "claim", autospec=True,
                              side_effect=driver.DeskCustody.claim) as claim:
                refused = self.drive("--open", rc=1)
                claim.assert_not_called()
            self.assertEqual(refused["code"], "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
            self.assertTrue(refused["reason"])
            self.assertGreater(refused["retry_after"], 0)
            self.assertEqual(refused["next_command"]["scope"], "current_lane")
            self.assertFalse((self.attempt / "create.json").exists())
            self.assertFalse((self.attempt / "launch-intent.json").exists())

            self.publish_tools("READY")
            opened = self.run_emitted_argv(refused["next_command"]["argv"])
            self.assertIsNotNone(opened["launch"])
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")
            self.assertEqual(self.fx.total_charge(), 0)

    def test_wire_replay_requires_ready_before_pending_claim(self):
        self.config = self.write_config(self.adapter())
        request = driver.DeskCustody._request

        def interrupt_before_claim(custody, op, body, transaction_id):
            if op == "claim":
                raise RuntimeError("interrupted before claim send")
            return request(custody, op, body, transaction_id)

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY")
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=interrupt_before_claim):
                with self.assertRaisesRegex(RuntimeError, "interrupted before claim send"):
                    self.drive("--open")
            self.publish_tools("HOLD")
            replay = ["--inside-owner", "--config", str(self.config), "--run-id", self.run_id, "--replay",
                      "--desk-transaction", driver.transactions(self.run_id)["claim"]]
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=request) as send:
                refused = self.invoke(replay, rc=1)
                alternate = self.ledger.with_name("different-LIVE_LINES.jsonl")
                alternate.write_bytes(self.ledger.read_bytes().splitlines(keepends=True)[0])
                mismatched = self.invoke([*replay, "--live-lines", str(alternate)], rc=1)
                self.assertEqual(mismatched["code"], "LIVE_LINES_MISMATCH")
                self.assertIn(str(self.ledger), mismatched["next_command"]["argv"])
                wrong_run = [value if value != self.run_id else "8" * 32 for value in replay]
                foreign = self.invoke([*wrong_run, "--live-lines", str(self.ledger)], rc=1)
                self.assertEqual(foreign["code"], "DESK_TRANSACTION_MISMATCH")
                send.assert_not_called()
            self.assertEqual(refused["code"], "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
            self.assertEqual(refused["next_command"]["scope"], "current_lane")
            self.assertNotIn("--live-lines", refused["next_command"]["argv"])

            self.publish_tools("READY")
            corrected = foreign["next_command"]
            self.assertEqual(corrected["scope"], "current_lane")
            argv = corrected["argv"]
            self.assertEqual(argv[argv.index("--run-id") + 1], self.run_id)
            fixture = self.tools.root / "sitecustomize.py"
            fixture.write_text(
                "import b5_desk_preflight as preflight\n"
                "import time\n"
                f"preflight.DESK_PROFILE_SHA256 = {self.tools.pin!r}\n"
                f"preflight.TOOLS_REVISION = {preflight.TOOLS_REVISION!r}\n"
                "preflight.LAUNCH_FENCE_REVISIONS = {preflight.TOOLS_REVISION}\n"
                f"preflight.active_invocation = lambda: ({'a' * 32!r}, 1)\n"
                f"time.monotonic_ns = lambda: {self.fx.now}\n", encoding="utf-8")
            env = dict(os.environ)
            paths = [str(fixture.parent), str(Path(driver.__file__).resolve().parent)]
            if env.get("PYTHONPATH"):
                paths.append(env["PYTHONPATH"])
            env["PYTHONPATH"] = os.pathsep.join(paths)
            for command in (argv, refused["next_command"]["argv"]):
                self.assertNotIn("--inside-owner", command)
                recovered = subprocess.run(command, env=env, text=True, capture_output=True, check=False, timeout=30)
                self.assertEqual(recovered.returncode, 0, recovered.stderr or recovered.stdout)
                self.assertEqual(json.loads(recovered.stdout)[1]["outcome"], "claimed")
            self.assertIsNotNone(self.drive("--open")["launch"])
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")
            self.assertEqual(self.fx.total_charge(), 0)

    def test_first_legacy_replay_cannot_pin_a_different_valid_ledger(self):
        self.config = self.write_config(self.adapter())
        request = driver.DeskCustody._request

        def interrupt_before_claim(custody, op, body, transaction_id):
            if op == "claim":
                (self.attempt / "live-lines.json").unlink(missing_ok=True)
                (self.attempt / "attempt.json").unlink(missing_ok=True)
                raise RuntimeError("interrupted legacy claim")
            return request(custody, op, body, transaction_id)

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY")
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=interrupt_before_claim):
                with self.assertRaisesRegex(RuntimeError, "interrupted legacy claim"):
                    self.drive("--open")
            alternate = self.ledger.with_name("different-LIVE_LINES.jsonl")
            alternate.write_bytes(self.ledger.read_bytes())
            self.assertIsNone(preflight.check_tools(alternate, Path(self.fx.endpoint)))
            pending = (self.journal / "desk-tools.json").read_bytes()
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=request) as send:
                refused = self.invoke(["--inside-owner", "--config", str(self.config), "--run-id", self.run_id,
                                       "--replay", "--live-lines", str(alternate)], rc=1)
                send.assert_not_called()
            self.assertEqual(refused["code"], "LIVE_LINES_REQUIRED")
            self.assertFalse((self.attempt / "live-lines.json").exists())
            self.assertEqual((self.journal / "desk-tools.json").read_bytes(), pending)
            self.assertGreater(self.fx.total_charge(), 0)

    def test_legacy_replay_discovers_the_signed_admission_and_original_start(self):
        self.config = self.write_config(self.adapter())
        config = read_record(self.config)
        tools_key, main_key, _ = driver.load_signers(config)
        custody = driver.DeskCustody(
            driver.DeskContract(config["contract_root"]), config["socket_path"], host_id=config["host_id"],
            tools_key=tools_key, main_key=main_key, journal_root=self.journal, clock=lambda: self.fx.now,
        )
        with self.tools.server():
            tx = driver.transactions(self.run_id)["grant"]
            grant = custody.reserve(self.tools.profile, self.tools.pin, tx)
            driver.prepare_attempt(self.journal, self.run_id)
            write_record(self.attempt / "grant.json", grant)
            self.assertEqual(driver.record_start(driver.Ledger(self.ledger, self.run_id), grant),
                             f"vm-desk:{grant['attempt_id']}")
            alternate = self.ledger.with_name("different-LIVE_LINES.jsonl")
            alternate.write_bytes(self.ledger.read_bytes())
            argv = ["--inside-owner", "--config", str(self.config), "--run-id", self.run_id, "--replay"]
            with patch.object(driver.DeskCustody, "_request", autospec=True) as send:
                refused = self.invoke([*argv, "--live-lines", str(alternate)], rc=1)
                self.assertEqual(refused["code"], "LIVE_LINES_MISMATCH")
                send.assert_not_called()
            self.assertFalse((self.attempt / "live-lines.json").exists())
            self.assertEqual(self.drive("--replay"), grant)
            pin = read_record(self.attempt / "live-lines.json")
            self.assertEqual(pin["path"], str(self.ledger))
            self.assertEqual(pin["identity"], driver.Ledger.checked(self.ledger.stat()))

    def test_legacy_admission_replays_with_the_original_owner_ledger(self):
        self.config = self.write_config(self.adapter(), legacy=True)
        script = str(Path(driver.__file__).resolve())
        request = driver.DeskCustody._request

        def interrupt_before_claim(custody, op, body, transaction_id):
            if op == "claim":
                (self.attempt / "live-lines.json").unlink(missing_ok=True)
                (self.attempt / "attempt.json").unlink(missing_ok=True)
                raise RuntimeError("interrupted legacy claim")
            return request(custody, op, body, transaction_id)

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY")
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=interrupt_before_claim):
                with self.assertRaisesRegex(RuntimeError, "interrupted legacy claim"):
                    self.drive("--open")
            self.assertFalse((self.attempt / "live-lines.json").exists())
            alternate = self.ledger.with_name("different-LIVE_LINES.jsonl")
            alternate.write_bytes(self.ledger.read_bytes())
            self.assertIsNone(preflight.check_tools(alternate, Path(self.fx.endpoint)))
            self.publish_tools("HOLD")
            # T15: Supplying a different valid ledger on the FIRST replay produces no pin or send.
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=request) as send:
                argv = ["--inside-owner", "--config", str(self.config), "--run-id", self.run_id, "--replay"]
                invalid = self.invoke([*argv, "--live-lines", str(alternate)], rc=1)
                self.assertEqual(invalid["code"], "LIVE_LINES_MISMATCH")
                self.assertFalse((self.attempt / "live-lines.json").exists())
                held = self.invoke(argv, rc=1)
                self.assertEqual(held["code"], "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
                self.assertFalse((self.attempt / "live-lines.json").exists())
                send.assert_not_called()
            self.assertEqual(self.run_emitted_argv(invalid["next_command"]["argv"], rc=1)["code"],
                             "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
            self.assertFalse((self.attempt / "live-lines.json").exists())
            self.publish_tools("READY")
            replayed = self.run_emitted_argv(held["next_command"]["argv"], rc=0)
            self.assertEqual(replayed[1]["outcome"], "claimed")
            self.assertEqual(read_record(self.attempt / "live-lines.json")["path"], str(self.ledger))
            self.assertEqual(self.drive("--stop")["release_basis"], "never_started")
            self.assertEqual(self.fx.total_charge(), 0)

            # T15/T16: Initially unmapped run rejects different valid ledger on first replay, retains charge
            # while provenance is withheld, and recovers through complete emitted next_command.argv once
            # authentic START evidence is restored by its producer.
            unmapped_run = "3" * 32
            unmapped_tx = driver.transactions(unmapped_run)
            cfg = read_record(self.config)
            tools_key, main_key, _ = driver.load_signers(cfg)
            custody = driver.DeskCustody(
                driver.DeskContract(cfg["contract_root"]), cfg["socket_path"], host_id=cfg["host_id"],
                tools_key=tools_key, main_key=main_key, journal_root=self.journal, clock=lambda: self.fx.now,
            )
            unmapped_grant = custody.reserve(self.tools.profile, self.tools.pin, unmapped_tx["grant"])
            unmapped_attempt = driver.prepare_attempt(self.journal, unmapped_run)
            write_record(unmapped_attempt / "grant.json", unmapped_grant)
            write_record(self.config, {k: v for k, v in cfg.items()
                                       if k not in ("live_lines", "legacy_live_lines")}, replace=True)
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=request) as send:
                first_wrong = self.invoke(
                    ["--inside-owner", "--config", str(self.config), "--run-id", unmapped_run,
                     "--replay", "--live-lines", str(alternate)], rc=1,
                )
                send.assert_not_called()
            self.assertEqual(first_wrong["code"], "LIVE_LINES_REQUIRED")
            self.assertFalse((unmapped_attempt / "live-lines.json").exists())
            self.assertGreater(self.fx.total_charge(), 0)
            still_missing = self.run_emitted_argv(first_wrong["next_command"]["argv"], rc=1)
            self.assertEqual(still_missing["code"], "LIVE_LINES_REQUIRED")
            self.assertGreater(self.fx.total_charge(), 0)

            # Authentic producer records the original START in self.ledger and restores owner live_lines.
            driver.record_start(driver.Ledger(self.ledger, unmapped_run), unmapped_grant)
            write_record(self.config, {k: v for k, v in cfg.items() if k != "legacy_live_lines"}, replace=True)
            recovered_grant = self.run_emitted_argv(still_missing["next_command"]["argv"], rc=0)
            self.assertEqual(recovered_grant["admission_request_id"], unmapped_tx["grant"])
            self.assertEqual(read_record(unmapped_attempt / "live-lines.json")["path"], str(self.ledger))
            opened_unmapped = self.run_emitted_argv(
                [sys.executable, "-B", script, "--config", str(self.config),
                 "--run-id", unmapped_run, "--open", "--live-lines", str(self.ledger)], rc=0,
            )
            self.assertEqual(opened_unmapped["outcome"], "opened")
            stopped_unmapped = self.run_emitted_argv(
                [sys.executable, "-B", script, "--config", str(self.config),
                 "--run-id", unmapped_run, "--stop", "--live-lines", str(self.ledger)], rc=0,
            )
            self.assertEqual(stopped_unmapped["release_basis"], "reaped")
            self.assertEqual(self.fx.total_charge(), 0)

    def test_stop_recovers_a_committed_claim_interrupted_before_launch(self):
        self.config = self.write_config(self.adapter())
        driver_record_once = driver.record_once

        def interrupt_after_claim(path, record):
            driver_record_once(path, record)
            if path.name == "claim.json":
                raise RuntimeError("interrupted before launch")

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY")
            with patch.object(driver, "record_once", side_effect=interrupt_after_claim):
                with self.assertRaisesRegex(RuntimeError, "interrupted before launch"):
                    self.drive("--open")
            self.publish_tools("HOLD")
            self.assertFalse((self.attempt / "launch-intent.json").exists())
            stopped = self.drive("--stop")
            self.assertEqual(stopped["release_basis"], "never_started")
            self.assertEqual(stopped["receipt_sha256"], wire.digest(read_record(self.attempt / "release.json")))
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertEqual(self.drive("--stop"), stopped)
        self.assertEqual([row["event"] for row in self.rows()], ["READY", "START", "HOLD", "END"])

    def test_owner_retires_stop_after_claim_intent_before_wire_journaling(self):
        self.config = self.write_config(self.adapter())
        tx = driver.transactions(self.run_id)
        record_once = driver.record_once
        request = driver.DeskCustody._request

        def interrupt_record(path, value):
            record_once(path, value)
            if path.name in {"claim-intent.json", "stop-request.json"}:
                raise RuntimeError(f"interrupted after {path.name}")

        class EndWatch(Exception):
            pass

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY")
            with patch.object(driver, "record_once", side_effect=interrupt_record):
                with self.assertRaisesRegex(RuntimeError, "after claim-intent"):
                    self.drive("--open")
                self.assertTrue((self.attempt / "grant.json").exists())
                self.assertTrue((self.attempt / "claim-intent.json").exists())
                self.assertFalse((self.attempt / "claim.json").exists())
                self.assertEqual(read_record(self.journal / "desk-tools.json")["request"]["transaction_id"],
                                 tx["grant"])
                self.assertGreater(self.fx.total_charge(), 0)
                self.publish_tools("HOLD", desk_unclaimed_early_release=True)
                with self.assertRaisesRegex(RuntimeError, "after stop-request"):
                    self.drive("--stop")
            self.assertTrue((self.attempt / "stop-request.json").exists())
            with (patch.object(driver.time, "monotonic_ns", return_value=self.fx.now),
                  patch.object(driver.time, "sleep", side_effect=EndWatch),
                  patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=request) as send,
                  redirect_stdout(io.StringIO()), self.assertRaises(EndWatch)):
                driver.main(["--inside-owner", "--config", str(self.config), "--watch"])
            self.assertEqual([call.args[1] for call in send.call_args_list], ["desk-release"])
            stopped = self.drive("--stop")
        receipt = read_record(self.attempt / "release.json")
        self.assertTrue(wire.verifies(receipt, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
        self.assertEqual((stopped["release_basis"], stopped["receipt_sha256"]),
                         ("unclaimed_withdrawn", wire.digest(receipt)))
        self.assertFalse((self.attempt / "launch-intent.json").exists())
        self.assertEqual(self.fx.total_charge(), 0)
        rows = self.rows()
        self.assertEqual([row["event"] for row in rows], ["READY", "START", "HOLD", "END"])
        self.assertEqual(rows[-1]["release_receipt"], receipt["receipt_id"])

    def test_missing_claim_wire_record_cannot_settle_a_committed_claim_as_unclaimed(self):
        self.config = self.write_config(self.adapter())
        request = driver.DeskCustody._request
        journal = self.journal / "desk-tools.json"
        grant_record = None

        def lose_claim_reply(custody, op, body, tx):
            nonlocal grant_record
            reply = request(custody, op, body, tx)
            if op == "grant":
                grant_record = {**read_record(journal), "settled": True}
            if op == "claim":
                raise RuntimeError("lost committed claim reply")
            return reply

        with (self.tools.server(),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY", desk_unclaimed_early_release=True)
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=lose_claim_reply):
                with self.assertRaisesRegex(RuntimeError, "lost committed claim reply"):
                    self.drive("--open")
            claim_record = read_record(journal)
            write_record(journal, grant_record, replace=True)
            charge = self.fx.total_charge()
            self.assertGreater(charge, 0)
            refusal = self.drive("--stop", rc=1)
            self.assertEqual(refusal["code"], "GRANT_ALREADY_CLAIMED")
            self.assertEqual(self.fx.total_charge(), charge)
            self.assertFalse((self.attempt / "release.json").exists())
            self.assertFalse((self.attempt / "launch-intent.json").exists())
            self.assertEqual([row["event"] for row in self.rows()], ["READY", "START"])

            write_record(journal, claim_record, replace=True)
            self.assertEqual(self.drive("--replay")[1]["outcome"], "claimed")
            self.assertEqual(self.drive("--stop")["release_basis"], "never_started")
        self.assertEqual(self.fx.total_charge(), 0)

    def test_g02_driver_opens_stops_and_retires_one_desk(self):
        self.config = self.write_config(self.adapter())
        with self.tools.server():
            opened = self.open_registered_desk()
            desk = opened["desk"]
            self.assertEqual(opened["outcome"], "opened")
            self.assertGreater(opened["ram_reservation_bytes"], 0)
            self.assertEqual(self.fx.total_charge() * 1024, opened["ram_reservation_bytes"])
            self.assertEqual([row["event"] for row in self.rows()], ["START"])
            self.assertEqual(self.rows()[0]["resource"], desk)
            stopped = self.drive("--stop")
            self.assertEqual((stopped["outcome"], stopped["desk"], stopped["release_basis"]),
                             ("stopped", desk, "reaped"))
            self.assertEqual(stopped["ram_released_bytes"], opened["ram_reservation_bytes"])
            self.assertEqual(self.fx.total_charge(), 0)
            # Replays return the settled terminals without a second charge or ledger row.
            self.assertEqual(opened, self.drive("--open"))
            self.assertEqual(stopped, self.drive("--stop"))
        events = self.rows()
        self.assertEqual([row["event"] for row in events], ["START", "END"])
        self.assertEqual({row["resource"] for row in events}, {desk})
        self.assertEqual((events[1]["rc"], events[1]["status"]), (0, "retired"))
        self.assertEqual(events[1]["release_receipt"], stopped["release_receipt"])
        with self.fx.service.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM attempts").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM witnesses").fetchone()[0], 1)
        receipt, witness = (read_record(self.attempt / name) for name in ("release.json", "witness.json"))
        self.assertTrue(wire.verifies(receipt, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
        self.assertTrue(wire.verifies(witness, self.fx.keys["main"].public_key(), MAIN_SIGNER))
        self.assertEqual(wire.digest(receipt), stopped["receipt_sha256"])
        self.assertEqual(receipt["proof_ref"], {"id": witness["witness_id"], "sha256": wire.digest(witness)})
        evidence = self.fx.service.custody._artifact(witness["evidence_ref"])
        self.assertEqual((evidence["proof"]["kind"], evidence["desk"]["overlay_removed"],
                          evidence["desk"]["open_overlay_users"]), ("reaped", True, 0))
        self.assertEqual(evidence["desk"]["launch_sha256"], opened["launch"]["sha256"])
        self.assertEqual({row["state"] for row in evidence["proof"]["sockets"]}, {"removed"})

    def test_registered_startup_failure_retires_the_original_grant_once(self):
        self.assert_startup_failure_settles("""
def activate_desk_incarnation(inventory, root, *, launch_receipt):
    raise OSError("fixture activation failure")
""", "DESK_LAUNCH_FAILED")

    def test_unregistered_live_startup_failure_retires_the_original_grant_once(self):
        self.assert_startup_failure_settles("""
def observe_live(inventory, root):
    return {"ok": False, "reason": "fixture guest not ready"}
""", "DESK_LAUNCH_UNHEALTHY")

    def assert_startup_failure_settles(self, adapter_hook, code):
        adapter = self.adapter()
        path = Path(adapter["path"])
        with path.open("a", encoding="utf-8") as source:
            source.write(adapter_hook)
        adapter["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.config = self.write_config(adapter)
        argv = driver.command(self.config, self.run_id, "--open", "--live-lines", str(self.ledger))
        with self.tools.server():
            self.publish_tools("READY")
            refused = self.run_emitted_argv(argv, rc=1)
            self.assertEqual((refused["run"], refused["code"]), (self.run_id, code))
            self.assertIn("reason", refused)
            self.assertIn("retry_after", refused)
            self.assertFalse((self.attempt / "terminal-open.json").exists())
            self.assertTrue((self.attempt / "release.json").is_file())
            self.assertEqual(self.fx.total_charge(), 0)
            stopped = self.run_emitted_argv(refused["next_command"]["argv"])
            self.assertEqual((stopped["run"], stopped["release_basis"]), (self.run_id, "reaped"))
            self.assertEqual(self.run_emitted_argv(refused["next_command"]["argv"]), stopped)
        grant, receipt, witness = (read_record(self.attempt / name) for name in (
            "grant.json", "release.json", "witness.json",
        ))
        self.assertTrue(wire.verifies(receipt, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
        self.assertTrue(wire.verifies(witness, self.fx.keys["main"].public_key(), MAIN_SIGNER))
        self.assertEqual(receipt["prior_admission_receipt_ref"], grant["receipt_ref"])
        self.assertEqual(receipt["ram_released_bytes"], grant["ram_reservation_bytes"])
        start, end = [row for row in self.rows() if row.get("run") == self.run_id]
        self.assertEqual((start["event"], end["event"], end["rc"]), ("START", "END", 0))
        self.assertEqual(end["release_receipt"], receipt["receipt_id"])
        with self.fx.service.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM witnesses").fetchone()[0], 1)

    def test_unknown_registration_outcome_reconciles_the_original_run_without_stopping(self):
        self.config = self.write_config(self.adapter())
        register_tx = driver.launch_transactions(self.run_id)["register_desk_launch"]
        with self.tools.server() as server:
            self.publish_tools("READY")
            with self.tools.drop_reply(server, "register_desk_launch", register_tx, "vp.desk_launch_receipt/v1"):
                unknown = self.drive("--open", rc=4)
            self.assertEqual((unknown["outcome"], unknown["code"], unknown["run"]),
                             ("refused", "OUTCOME_UNKNOWN", self.run_id))
            argv = unknown["next_command"]["argv"]
            self.assertIn("--replay", argv)
            self.assertNotIn("--stop", argv)
            self.assertEqual(argv[-2:], ["--desk-transaction", register_tx])
            self.assertNotIn("settlement_code", unknown)
            # The uncertain outcome leaves the live desk and its charge in custody.
            for name in ("terminal-open.json", "terminal-stop.json", "release.json", "stop-request.json",
                         "desk-stop-fenced.json", "witness.json"):
                self.assertFalse(os.path.lexists(self.attempt / name), name)
            staged = read_record(self.attempt / "launch.json")
            self.assertIsNone(staged.get("launch_receipt"))
            self.assertTrue(Path(staged["inventory"]["scope"]["path"]).is_dir())
            self.assertGreater(self.fx.total_charge(), 0)
            self.assertEqual([row["event"] for row in self.rows() if row.get("run") == self.run_id], ["START"])

            # The emitted command reconciles the original registration, and the same run then opens.
            recovered = self.run_emitted_argv(argv)
            self.assertEqual(recovered["schema"], "vp.desk_launch_receipt/v1")
            self.assertEqual(read_record(self.attempt / "launch.json")["launch_receipt"], recovered)
            opened = self.run_emitted_argv(
                driver.command(self.config, self.run_id, "--open", "--live-lines", str(self.ledger)))
            self.assertEqual((opened["outcome"], opened["run"]), ("opened", self.run_id))
            self.assertEqual(opened["launch"], staged["evidence_ref"])
            stopped = self.run_emitted_argv(
                driver.command(self.config, self.run_id, "--stop", "--live-lines", str(self.ledger)))
            self.assertEqual((stopped["run"], stopped["release_basis"]), (self.run_id, "reaped"))
        self.assertEqual(self.fx.total_charge(), 0)
        start, end = [row for row in self.rows() if row.get("run") == self.run_id]
        self.assertEqual((start["event"], end["event"], end["rc"]), ("START", "END", 0))
        with self.fx.service.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM witnesses").fetchone()[0], 1)

    def test_failed_startup_settlement_emits_a_stop_that_settles_the_original_run(self):
        adapter = self.adapter()
        path = Path(adapter["path"])
        with path.open("a", encoding="utf-8") as source:
            source.write("""
def observe_live(inventory, root):
    return {"ok": False, "reason": "fixture guest not ready"}
""")
        adapter["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.config = self.write_config(adapter)
        # The fixture stop leaves the registered members live, so same-run
        # settlement inside --open cannot prove closure.
        self.attempt.mkdir(mode=0o700)
        (self.attempt / "fixture-keep-live").touch()
        argv = driver.command(self.config, self.run_id, "--open", "--live-lines", str(self.ledger))
        with self.tools.server():
            self.publish_tools("READY")
            refused = self.run_emitted_argv(argv, rc=1)
            self.assertEqual((refused["run"], refused["code"]), (self.run_id, "DESK_LAUNCH_UNHEALTHY"))
            self.assertIsInstance(refused.get("settlement_code"), str)
            stop_argv = refused["next_command"]["argv"]
            self.assertEqual(stop_argv, driver.command(self.config, self.run_id, "--stop", "--live-lines",
                                                       str(self.ledger)))
            for name in ("terminal-open.json", "terminal-stop.json", "release.json"):
                self.assertFalse(os.path.lexists(self.attempt / name), name)
            self.assertGreater(self.fx.total_charge(), 0)
            self.assertEqual([row["event"] for row in self.rows() if row.get("run") == self.run_id], ["START"])

            # The emitted stop performs the real settlement once the desk can close.
            (self.attempt / "fixture-keep-live").unlink()
            stopped = self.run_emitted_argv(stop_argv)
            self.assertEqual((stopped["run"], stopped["release_basis"]), (self.run_id, "reaped"))
            self.assertEqual(self.run_emitted_argv(stop_argv), stopped)
        self.assertEqual(self.fx.total_charge(), 0)
        receipt = read_record(self.attempt / "release.json")
        start, end = [row for row in self.rows() if row.get("run") == self.run_id]
        self.assertEqual((start["event"], end["event"], end["rc"]), ("START", "END", 0))
        self.assertEqual(end["release_receipt"], receipt["receipt_id"])

    def test_open_recheck_waits_for_exact_membership_and_refuses_persistent_extras(self):
        self.config = self.write_config(self.adapter())
        with self.tools.server():
            opened = self.open_registered_desk()
            scope = Path(read_record(self.attempt / "launch.json")["inventory"]["scope"]["path"])
            procs = scope / "cgroup.procs"
            registered = procs.read_text(encoding="ascii")
            with_extra = registered + "999999\n"
            procs.write_text(with_extra, encoding="ascii")

            def finish_helper(_delay):
                procs.write_text(registered, encoding="ascii")

            with patch.object(driver.time, "sleep", side_effect=finish_helper) as settle:
                self.assertEqual(opened, self.drive("--open"))
                settle.assert_called_once()

            procs.write_text(with_extra, encoding="ascii")
            refused = self.drive("--open", rc=1)
            self.assertEqual(refused["code"], "DESK_STALE_OPEN")
            self.assertEqual(self.fx.total_charge() * 1024, opened["ram_reservation_bytes"])

            procs.write_text("", encoding="ascii")
            with patch.object(driver.time, "sleep") as settle:
                self.assertEqual(self.drive("--open", rc=1)["code"], "DESK_STALE_OPEN")
                settle.assert_not_called()

            procs.write_text(registered, encoding="ascii")
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")
        self.assertEqual([row["event"] for row in self.rows()], ["START", "END"])

    def test_driver_keeps_the_debit_while_the_desk_is_live(self):
        self.config = self.write_config(self.adapter())
        with self.tools.server():
            opened = self.open_registered_desk()
            (self.attempt / "fixture-keep-live").touch()
            refused = self.drive("--stop", rc=1)
            self.assertEqual((refused["outcome"], refused["code"]), ("refused", "DESK_STILL_LIVE"))
            self.assertTrue(refused["reason"])
            self.assertEqual(refused["retry_after"], 5)
            self.assertEqual(refused["next_command"]["scope"], "current_lane")
            self.assertIn("--stop", refused["next_command"]["argv"])
            self.assertEqual(self.fx.total_charge() * 1024, opened["ram_reservation_bytes"])
            self.assertFalse(os.path.lexists(self.attempt / "witness.json"))
            (self.attempt / "fixture-keep-live").unlink()
            self.assertEqual(self.drive("--stop")["outcome"], "stopped")
            self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([row["event"] for row in self.rows()], ["START", "END"])

    def test_driver_refuses_a_loose_guardian_and_settles_the_original_run_once(self):
        # ORPHAN-FIX HIGH 1. A desk born with a loose guardian never serves, and
        # its run settles exactly once: the stop restores the pinned limits on the
        # owned scope, Tools registers the launch, and only then is it reaped.
        self.config = self.write_config(self.adapter())
        self.attempt.mkdir(mode=0o700)
        (self.attempt / "fixture-loose-guardian").touch()
        with self.tools.server():
            refused = self.drive("--open", rc=1)
            self.assertEqual((refused["outcome"], refused["code"]), ("refused", "DESK_GUARDIAN_MISMATCH"))
            self.assertIsNone(refused["retry_after"])
            self.assertEqual(refused["next_command"]["scope"], "current_lane")
            self.assertIn("--stop", refused["next_command"]["argv"])
            self.assertNotIn("settlement_code", refused)
            self.assertFalse(os.path.lexists(self.attempt / "terminal-open.json"))
            restored = read_record(self.attempt / "guardian-restored.json")
            self.assertEqual(restored["before"]["memory.max"], str(4 * 1024 ** 3))
            self.assertEqual(restored["after"], restored["policy"])
            launch = read_record(self.attempt / "launch.json")
            self.assertEqual(launch["launch_receipt"]["schema"], "vp.desk_launch_receipt/v1")
            self.assertEqual(self.fx.total_charge(), 0)
            stopped = self.drive("--stop")
            self.assertEqual((stopped["outcome"], stopped["release_basis"]), ("stopped", "reaped"))
            self.assertEqual(self.drive("--stop"), stopped)
        receipt = read_record(self.attempt / "release.json")
        self.assertTrue(wire.verifies(receipt, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
        start, end = self.rows()
        self.assertEqual((start["event"], end["event"], end["rc"]), ("START", "END", 0))
        self.assertEqual(end["release_receipt"], receipt["receipt_id"])
        with self.fx.service.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM witnesses").fetchone()[0], 1)

    def test_unrestorable_guardian_keeps_the_desk_until_the_emitted_stop_settles_it(self):
        # ORPHAN-FIX HIGH 1. When the pinned guardian cannot be restored, the stop
        # refuses before any teardown: the scope, the staged inventory and the
        # charge stay, and the emitted same-run stop settles once it is restored.
        adapter = self.adapter()
        path = Path(adapter["path"])
        with path.open("a", encoding="utf-8") as source:
            source.write("""
_FIXTURE_GUARDED_LAUNCH = launch


def launch(grant, claim, root):
    inventory = _FIXTURE_GUARDED_LAUNCH(grant, claim, root)
    control = Path(inventory["scope"]["path"]) / "memory.max"
    control.write_text(f"{4 * GIB}\\n")
    control.chmod(0o444)
    return inventory
""")
        adapter["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.config = self.write_config(adapter)
        argv = driver.command(self.config, self.run_id, "--open", "--live-lines", str(self.ledger))
        stop_argv = driver.command(self.config, self.run_id, "--stop", "--live-lines", str(self.ledger))
        with self.tools.server():
            self.publish_tools("READY")
            refused = self.run_emitted_argv(argv, rc=1)
            self.assertEqual((refused["run"], refused["code"]), (self.run_id, "DESK_GUARDIAN_MISMATCH"))
            self.assertEqual(refused.get("settlement_code"), "DESK_GUARDIAN_MISMATCH")
            self.assertEqual(refused["next_command"]["argv"], stop_argv)
            launch = read_record(self.attempt / "launch.json")
            scope = Path(launch["inventory"]["scope"]["path"])
            held = self.run_emitted_argv(stop_argv, rc=1)
            self.assertEqual((held["run"], held["code"]), (self.run_id, "DESK_GUARDIAN_MISMATCH"))
            self.assertEqual(held["next_command"]["argv"], stop_argv)
            self.assertIsNone(held["retry_after"])
            # Nothing was torn down: the evidence Tools needs to register the birth survives.
            self.assertTrue(scope.is_dir())
            self.assertIsNone(read_record(self.attempt / "launch.json").get("launch_receipt"))
            for name in ("closure.json", "witness.json", "release.json", "terminal-stop.json"):
                self.assertFalse(os.path.lexists(self.attempt / name), name)
            self.assertGreater(self.fx.total_charge(), 0)
            self.assertEqual([row["event"] for row in self.rows() if row.get("run") == self.run_id], ["START"])

            # The operator restores the pinned guardian; the emitted stop settles the original run once.
            control = scope / "memory.max"
            control.chmod(0o644)
            control.write_text(f"{2 * 1024 ** 3}\n")
            stopped = self.run_emitted_argv(held["next_command"]["argv"])
            self.assertEqual((stopped["run"], stopped["release_basis"]), (self.run_id, "reaped"))
            self.assertEqual(self.run_emitted_argv(stop_argv), stopped)
        self.assertEqual(self.fx.total_charge(), 0)
        receipt = read_record(self.attempt / "release.json")
        self.assertTrue(wire.verifies(receipt, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
        start, end = [row for row in self.rows() if row.get("run") == self.run_id]
        self.assertEqual((start["event"], end["event"], end["rc"]), ("START", "END", 0))
        self.assertEqual(end["release_receipt"], receipt["receipt_id"])
        with self.fx.service.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM witnesses").fetchone()[0], 1)

    def test_kill_between_birth_and_launch_registration_settles_the_original_run(self):
        # ORPHAN-FIX HIGH 2. The driver is hard-killed after the spawn gate
        # recorded the VM birth and before launch.json exists. The stop keeps the
        # born desk while its custodian still publishes it, then adopts, registers
        # and settles the original run exactly once.
        adapter = self.adapter()
        path = Path(adapter["path"])
        with path.open("a", encoding="utf-8") as source:
            source.write(KILLED_AFTER_BIRTH_ADAPTER)
        adapter["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.config = self.write_config(adapter)
        open_argv = driver.command(self.config, self.run_id, "--open", "--live-lines", str(self.ledger))
        stop_argv = driver.command(self.config, self.run_id, "--stop", "--live-lines", str(self.ledger))
        with self.tools.server():
            self.publish_tools("READY")
            killed = subprocess.run(open_argv, stdin=subprocess.DEVNULL, env=self.subprocess_env(),
                                    text=True, capture_output=True, check=False, timeout=60)
            self.assertNotEqual(killed.returncode, 0, killed.stdout)
            self.assertTrue((self.attempt / "fixture-killed-after-birth.json").is_file())
            self.assertFalse(os.path.lexists(self.attempt / "launch.json"))
            self.assertEqual(read_record(self.attempt / "desk-custody.json")["phase"], "birthing")
            self.assertIs(read_record(self.attempt / "spawn-gate-outcome.json")["spawned"], True)
            attempt_id = read_record(self.attempt / "grant.json")["attempt_id"]
            scope = self.fx.cgroups / f"{attempt_id}.scope"
            self.assertTrue(scope.is_dir())

            pending = self.run_emitted_argv(stop_argv, rc=1)
            self.assertEqual((pending["run"], pending["code"]), (self.run_id, "DESK_STARTUP_IN_PROGRESS"))
            self.assertEqual(pending["next_command"]["argv"], stop_argv)
            self.assertIsInstance(pending["retry_after"], int)
            self.assertTrue(scope.is_dir())
            self.assertEqual(read_record(self.attempt / "desk-custody.json")["phase"], "birthing")
            for name in ("launch.json", "closure.json", "release.json", "terminal-stop.json"):
                self.assertFalse(os.path.lexists(self.attempt / name), name)
            self.assertGreater(self.fx.total_charge(), 0)

            # The surviving custodian publishes the sealed ready inventory.
            os.replace(self.attempt / "fixture-custodian-ready.json", self.attempt / "desk-custody.json")
            stopped = self.run_emitted_argv(pending["next_command"]["argv"])
            self.assertEqual((stopped["run"], stopped["release_basis"]), (self.run_id, "reaped"))
            self.assertEqual(self.run_emitted_argv(stop_argv), stopped)
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertFalse(scope.exists())
        launch = read_record(self.attempt / "launch.json")
        self.assertEqual(launch["launch_receipt"]["schema"], "vp.desk_launch_receipt/v1")
        receipt = read_record(self.attempt / "release.json")
        self.assertTrue(wire.verifies(receipt, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
        start, end = [row for row in self.rows() if row.get("run") == self.run_id]
        self.assertEqual((start["event"], end["event"], end["rc"]), ("START", "END", 0))
        self.assertEqual(end["release_receipt"], receipt["receipt_id"])
        with self.fx.service.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM witnesses").fetchone()[0], 1)

    def test_saved_stop_terminal_replays_only_with_its_signed_release(self):
        # ORPHAN-FIX MEDIUM. A saved terminal is returned only while the signed
        # release journal it names still verifies against the run's grant.
        self.config = self.write_config(self.adapter())
        with self.tools.server():
            self.open_registered_desk()
            stopped = self.drive("--stop")
            terminal_path, release_path = self.attempt / "terminal-stop.json", self.attempt / "release.json"
            original = terminal_path.read_bytes()
            for name, tamper in (
                ("unbacked digest", lambda: write_record(terminal_path, {**stopped, "receipt_sha256": "0" * 64},
                                                         replace=True)),
                ("missing release", lambda: release_path.rename(self.attempt / "release.moved")),
            ):
                with self.subTest(name):
                    tamper()
                    refused = self.drive("--stop", rc=1)
                    self.assertEqual((refused["run"], refused["code"]), (self.run_id, "DESK_CUSTODY_UNPROVED"))
                    self.assertIn("--stop", refused["next_command"]["argv"])
                    if os.path.lexists(self.attempt / "release.moved"):
                        (self.attempt / "release.moved").rename(release_path)
                    terminal_path.unlink()
                    terminal_path.write_bytes(original)
                    terminal_path.chmod(0o600)
                    self.assertEqual(self.drive("--stop"), stopped)
        self.assertEqual([row["event"] for row in self.rows()], ["START", "END"])

    def test_driver_retires_a_desk_that_never_started_and_refuses_an_unopened_run(self):
        self.config = self.write_config(self.adapter())
        self.attempt.mkdir(mode=0o700)
        unopened = self.invoke(["--inside-owner", "--config", str(self.config), "--run-id", "9" * 32,
                                "--stop", "--live-lines", str(self.ledger)], rc=1)
        self.assertEqual(unopened["code"], "DESK_NOT_OPEN")
        self.assertIn("--stop", unopened["next_command"]["argv"])
        with self.tools.server():
            # 1. Authenticated gate no-birth refuses --open (and same-run replay) and retires as never_started.
            orig_launch = driver.load_desk_adapter

            def gate_no_birth_adapter(pin):
                mod = orig_launch(pin)
                cfg = read_record(self.config)
                _, _, sign = driver.load_signers(cfg)

                def attested_no_birth(grant, claim, root, *, intent_receipt=None):
                    driver._seal_driver_never_started(
                        root, self.run_id, grant, sign, custody_stage="pre_custodian",
                        reason="stop_fenced_before_launch", invocation_id="a" * 32,
                        scope_invocation_id=None, tools_invocation_id="a" * 32,
                        intent_receipt=intent_receipt,
                    )
                    return None

                mod.launch = attested_no_birth
                return mod

            with patch.object(driver, "load_desk_adapter", side_effect=gate_no_birth_adapter):
                refused = self.drive("--open", rc=1)
                self.assertEqual(refused["code"], "DESK_NEVER_STARTED")
                self.assertFalse((self.attempt / "terminal-open.json").exists())
                # Strip readiness_refusal to exercise the saved_launch['inventory'] is None replay branch directly.
                saved_l = read_record(self.attempt / "launch.json")
                write_record(
                    self.attempt / "launch.json",
                    {k: v for k, v in saved_l.items() if k != "readiness_refusal"},
                    replace=True,
                )
                replayed = self.drive("--open", rc=1)
                self.assertEqual(replayed["code"], "DESK_NEVER_STARTED")
                self.assertFalse((self.attempt / "terminal-open.json").exists())
                self.assertEqual(self.drive("--stop")["release_basis"], "never_started")
                post_stop = self.drive("--open", rc=1)
                self.assertIn(post_stop["code"], ("DESK_NEVER_STARTED", "DESK_STOP_REQUESTED"))
                self.assertFalse((self.attempt / "terminal-open.json").exists())
            self.assertEqual(self.fx.total_charge(), 0)

            # 2. Adapter returning None without authenticated closure retains the charge as DESK_CUSTODY_UNPROVED.
            unproved_run = "6" * 32
            unproved_attempt = self.journal / f"desk-{unproved_run}"
            unproved_attempt.mkdir(mode=0o700)
            (unproved_attempt / "fixture-no-spawn").touch()
            unproved = self.invoke(["--inside-owner", "--config", str(self.config), "--run-id", unproved_run,
                                    "--open", "--live-lines", str(self.ledger)], rc=1)
            self.assertEqual(unproved["code"], "DESK_CUSTODY_UNPROVED")
            self.assertFalse((unproved_attempt / "terminal-open.json").exists())
            self.assertGreater(self.fx.total_charge(), 0)
        self.assertEqual([row["event"] for row in self.rows() if row.get("run") == self.run_id], ["START", "END"])

    def test_lost_release_reply_recovers_through_the_emitted_replay_command(self):
        self.config = self.write_config(self.adapter())
        release_tx = driver.transactions(self.run_id)["release"]
        with self.tools.server() as server:
            opened = self.open_registered_desk()
            with self.tools.drop_reply(server, "release", release_tx, "vp.slot_release_receipt/v1"):
                unknown = self.drive("--stop", rc=4)
            self.assertEqual((unknown["outcome"], unknown["code"]), ("refused", "OUTCOME_UNKNOWN"))
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertEqual([row["event"] for row in self.rows()], ["START"])
            self.publish_tools("HOLD")
            recovered = self.run_emitted_argv(unknown["next_command"]["argv"])
            self.assertEqual(recovered["schema"], "vp.slot_release_receipt/v1")
            stopped = self.drive("--stop")
            self.assertEqual(stopped["receipt_sha256"], wire.digest(recovered))
            self.assertEqual([row["event"] for row in self.rows()], ["START", "HOLD", "END"])
        self.assertEqual(opened["desk"], stopped["desk"])
        with self.fx.service.store.transaction() as (db, _):
            self.assertEqual(db.execute("SELECT count(*) FROM witnesses").fetchone()[0], 1)

    def test_stock_tools_authority_refuses_the_driver_without_a_charge(self):
        self.config = self.write_config(self.adapter())
        service = self.fx.service
        with self.tools.server(), patch.object(service, "desk_capacity", None), \
                patch.object(service.custody, "desk_fence", None):
            refused = self.drive("--open", rc=1)
        self.assertEqual((refused["outcome"], refused["code"]), ("refused", "OWNERSHIP_REFUSED"))
        self.assertTrue(refused["reason"])
        self.assertIsNone(refused["retry_after"])
        self.assertEqual(refused["next_command"]["scope"], "current_lane")
        self.assertEqual(refused["next_command"]["argv"][-2:],
                         ["--desk-transaction", driver.transactions(self.run_id)["grant"]])
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([row["event"] for row in self.rows()], ["START", "END"])

    def test_entry_runs_one_scoped_owner_and_never_reenters(self):
        self.config = self.write_config(self.adapter())
        script = str(Path(driver.__file__).resolve())
        config = str(Path(self.config).resolve())
        cases = ((["--replay", "--desk-transaction", "d" * 32],
                  ["--inside-owner", "--replay", "--desk-transaction", "d" * 32]),
                 (["--open", "--live-lines", str(self.ledger)],
                  ["--inside-owner", "--open", "--live-lines", str(self.ledger.resolve())]))
        for arguments, owned_arguments in cases:
            with self.subTest(mode=arguments[0]):
                launches = []

                def scoped(command):
                    # systemd-run hands the scope exactly what follows the interpreter and the script.
                    launches.append(command)
                    self.assertLess(len(launches), 8, "the scoped command re-entered the launch path")
                    return driver.main(command[3:])

                with patch.object(driver, "launch_owner", scoped), self.tools.server(), \
                        redirect_stdout(io.StringIO()) as out:
                    status = driver.main(["--config", config, "--run-id", self.run_id, *arguments])
                self.assertEqual(launches, [[sys.executable, "-B", script, "--config", config,
                                             "--run-id", self.run_id, *owned_arguments]])
                self.assertEqual(json.loads(out.getvalue())["run"], self.run_id)
                self.assertIn(status, (0, 1))

    def test_open_without_an_adapter_refuses_before_any_charge(self):
        # A desk is opened by launching it: custody that nothing can launch or observe could never be retired.
        self.config = self.write_config()
        with self.tools.server():
            refused = self.drive("--open", rc=1)
            self.assertEqual((refused["outcome"], refused["code"]), ("refused", "DESK_ADAPTER_UNAVAILABLE"))
            self.assertTrue(refused["reason"])
            self.assertIsNone(refused["retry_after"])
            self.assertEqual(refused["next_command"]["scope"], "after_required_evidence")
            self.assertIn("--open", refused["next_command"]["argv"])
            self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual(self.rows(), [])
        self.assertEqual(sorted(os.listdir(self.attempt)), ["owner.lock"])

    def test_stop_holds_a_launch_that_left_no_record(self):
        self.config = self.write_config(self.adapter())
        with self.tools.server():
            opened = self.open_registered_desk()
            # A launch interrupted before its outcome was recorded may still be running.
            (self.attempt / "launch.json").unlink()
            held = self.drive("--stop", rc=1)
            self.assertEqual(held["code"], "DESK_LAUNCH_UNKNOWN")
            self.assertEqual(held["next_command"]["scope"], "after_required_evidence")
            self.assertEqual(self.fx.total_charge() * 1024, opened["ram_reservation_bytes"])
            self.assertFalse(os.path.lexists(self.attempt / "witness.json"))
        self.assertEqual([row["event"] for row in self.rows()], ["START"])

    def test_missing_runtime_dependency_is_a_typed_refusal(self):
        self.config = self.write_config()
        # Halt the pinned canonicalizer the way an interpreter without it does.
        boot = ("import runpy, sys\n"
                "sys.modules['rfc8785'] = None\n"
                "sys.argv = sys.argv[1:]\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        done = subprocess.run(
            [sys.executable, "-B", "-c", boot, str(Path(driver.__file__).resolve()), "--config", str(self.config),
             "--run-id", self.run_id, "--open", "--live-lines", str(self.ledger)],
            text=True, capture_output=True, check=False, timeout=60)
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(done.stderr, "")
        refusal = json.loads(done.stdout)
        self.assertEqual((refusal["outcome"], refusal["code"], refusal["run"]),
                         ("refused", "DRIVER_RUNTIME_UNAVAILABLE", self.run_id))
        self.assertIn("rfc8785", refusal["reason"])
        self.assertIsNone(refusal["retry_after"])
        self.assertEqual(refusal["next_command"]["scope"], "after_required_evidence")
        self.assertIn("--open", refusal["next_command"]["argv"])
        self.assertEqual(os.listdir(self.journal), [])

    def test_receiver_hold_after_ready_closes_the_first_grant_without_charge(self):
        self.config = self.write_config(self.adapter())
        reserve = driver.DeskCustody.reserve

        def hold_before_grant(custody, *args, **kwargs):
            reply = tools_desk.transport.call(self.fx.endpoint, None, "desk-hold",
                                              {"reason": "offline fixture"}, transaction_id="f" * 32)
            self.assertEqual(reply, {"outcome": "hold", "changed": True})
            return reserve(custody, *args, **kwargs)

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1)),
              patch.object(driver.DeskCustody, "reserve", autospec=True, side_effect=hold_before_grant),
              patch.object(driver.DeskCustody, "claim", autospec=True) as claim):
            self.publish_tools("READY")
            refused = self.drive("--open", rc=1)
            self.assertEqual(refused["code"], "DESK_ADMISSION_HELD")
            self.assertEqual(refused["reason"], "desk_admission_held")
            self.assertIsNone(refused["retry_after"])
            self.assertEqual(refused["next_command"]["scope"], "current_lane")
            closed_replay = self.run_emitted_argv(refused["next_command"]["argv"], rc=1)
            self.assertEqual(closed_replay["code"], "DESK_ADMISSION_CLOSED")
            claim.assert_not_called()
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertFalse((self.attempt / "grant.json").exists())
            self.assertFalse((self.attempt / "launch-intent.json").exists())
            self.assertEqual([row["event"] for row in self.rows()], ["READY", "START", "END"])

    def test_changed_owner_payload_does_not_reuse_committed_open(self):
        self.config = self.write_config(self.adapter())
        with self.tools.server():
            opened = self.open_registered_desk()
            self.assertEqual(self.drive("--open"), opened)
            original = read_record(self.config)
            changed = {**original, "guardian": {**original["guardian"], "sha256": "0" * 64}}
            write_record(self.config, changed, replace=True)
            with patch.object(driver.DeskCustody, "_request", autospec=True) as send:
                self.assertEqual(self.drive("--open", rc=1)["code"], "DESK_TRANSACTION_MISMATCH")
                send.assert_not_called()
            write_record(self.config, original, replace=True)
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")

    def test_first_legacy_open_cannot_select_a_new_ledger_for_a_lost_grant(self):
        self.config = self.write_config(self.adapter())
        request = driver.DeskCustody._request

        def lose_grant(custody, op, body, transaction_id):
            request(custody, op, body, transaction_id)
            raise RuntimeError("lost grant reply")

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY")
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=lose_grant):
                with self.assertRaisesRegex(RuntimeError, "lost grant reply"):
                    self.drive("--open")
            wire_journal = self.journal / "desk-tools.json"
            pending = wire_journal.read_bytes()
            self.assertFalse((self.attempt / "grant.json").exists())
            for name in ("attempt.json", "grant-intent.json", "grant-dispatch.json", "live-lines.json"):
                (self.attempt / name).unlink(missing_ok=True)
            original = self.ledger.read_bytes()
            wrong = self.ledger.with_name("different-LIVE_LINES.jsonl")
            ready = original.splitlines(keepends=True)[0]
            wrong.write_bytes(ready)
            self.assertIsNone(preflight.check_tools(wrong, Path(self.fx.endpoint)))
            write_record(self.config, {**read_record(self.config), "live_lines": str(wrong)}, replace=True)
            with patch.object(driver.DeskCustody, "_request", autospec=True) as send:
                refused = self.invoke(["--inside-owner", "--config", str(self.config), "--run-id", self.run_id,
                                       "--open", "--live-lines", str(wrong)], rc=1)
                send.assert_not_called()
            self.assertEqual(refused["code"], "LIVE_LINES_REQUIRED")
            self.assertFalse((self.attempt / "attempt.json").exists())
            self.assertFalse((self.attempt / "live-lines.json").exists())
            self.assertEqual(wrong.read_bytes(), ready)
            self.assertEqual(self.ledger.read_bytes(), original)
            self.assertEqual(wire_journal.read_bytes(), pending)
            self.assertGreater(self.fx.total_charge(), 0)

    def test_torn_tail_cannot_hide_start_from_the_receiver(self):
        self.config = self.write_config(self.adapter())
        fragment = b'{"event":"START","front":"foreign","resource":'
        self.ledger.write_bytes(fragment)
        issue = self.fx.service._issue

        def observe_start(*args, **kwargs):
            lines = self.ledger.read_bytes().splitlines()
            self.assertEqual(lines[0], fragment)
            start = json.loads(lines[1])
            self.assertEqual((start["event"], start["run"]), ("START", self.run_id))
            return issue(*args, **kwargs)

        with self.tools.server(), patch.object(self.fx.service, "_issue", side_effect=observe_start):
            driver.prepare_attempt(self.journal, self.run_id)
            self.assertIsNotNone(self.drive("--open")["launch"])
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")
        self.assertEqual(driver.Ledger(self.ledger, self.run_id).events(), {"START", "END"})

    def test_ledger_reserves_end_before_start_can_admit(self):
        self.config = self.write_config(self.adapter())
        self.ledger.write_text(json.dumps({"padding": "x" * 1500}) + "\n")
        original = self.ledger.read_bytes()
        request = driver.DeskCustody._request
        with self.tools.server(), patch.object(driver.DeskCustody, "_request", autospec=True,
                                               side_effect=request) as send:
            with patch.object(driver, "LEDGER_LIMIT", len(original) + 450):
                refused = self.drive("--open", rc=1)
                self.assertEqual(refused["code"], "LIVE_LINES_FULL")
                self.assertTrue(refused["reason"])
                self.assertIsNone(refused["retry_after"])
                self.assertIn("--open", refused["next_command"]["argv"])
                self.assertEqual(self.ledger.read_bytes(), original)
                self.assertEqual(self.fx.total_charge(), 0)
                send.assert_not_called()

            with patch.object(driver, "LEDGER_LIMIT", len(original) + 800):
                self.assertIsNotNone(self.drive("--open")["launch"])
                stopped = self.drive("--stop")
                self.assertLessEqual(self.ledger.stat().st_size, driver.LEDGER_LIMIT)
                self.assertEqual(self.drive("--stop"), stopped)
        self.assertEqual([row["event"] for row in self.rows()[1:]], ["START", "END"])
        self.assertEqual(self.rows()[-1]["release_receipt"], stopped["release_receipt"])
        self.assertEqual(self.fx.total_charge(), 0)

    def test_shared_publisher_cannot_strand_signed_retirement_at_ledger_limit(self):
        self.check_retirement_after_shared_append(oversized=False)

    def test_oversized_foreign_record_cannot_strand_signed_retirement(self):
        self.check_retirement_after_shared_append(oversized=True)

    def check_retirement_after_shared_append(self, *, oversized):
        self.config = self.write_config(self.adapter())
        self.publish_tools("READY")
        limit = self.ledger.stat().st_size + (128 * 1024 if oversized else 1000)
        with (self.tools.server(), patch.object(driver, "LEDGER_LIMIT", limit),
              patch.object(preflight, "LEDGER_LIMIT", limit)):
            opened = self.open_registered_desk()
            grant = read_record(self.attempt / "grant.json")
            self.assertGreater(self.fx.total_charge(), 0)
            if oversized:
                with patch.object(driver.Ledger, "emit", side_effect=RuntimeError("before scheduling END")):
                    with self.assertRaisesRegex(RuntimeError, "before scheduling END"):
                        self.drive("--stop")
                signed_before_append = read_record(self.attempt / "release.json")
                self.assertEqual(self.fx.total_charge(), 0)

            foreign = {"front": "Other", "what": "measurement", "run": "8" * 32, "event": "START",
                       "at": driver.datetime.now(driver.timezone.utc).isoformat(), "resource": "gpu", "note": ""}
            foreign_size = limit + 1 if oversized else limit - self.ledger.stat().st_size
            padding = foreign_size - len(wire.canonical(foreign)) - 1
            self.assertGreater(padding, 0)
            foreign["note"] = "x" * padding
            with self.ledger.open("ab") as publisher:
                fcntl.flock(publisher, fcntl.LOCK_EX)
                publisher.write(wire.canonical(foreign) + b"\n")
                publisher.flush()
                os.fsync(publisher.fileno())
            prefix = self.ledger.read_bytes()
            if oversized:
                self.assertGreater(len(wire.canonical(foreign) + b"\n"), limit)
            else:
                self.assertEqual(len(prefix), limit)

            stopped = self.drive("--stop")
            receipt = read_record(self.attempt / "release.json")
            if oversized:
                self.assertEqual(receipt, signed_before_append)
            self.assertTrue(wire.verifies(receipt, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
            self.assertEqual(stopped["receipt_sha256"], wire.digest(receipt))
            self.assertEqual(receipt["ram_released_bytes"], grant["ram_reservation_bytes"])
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertEqual(self.drive("--stop"), stopped)

            self.publish_tools("HOLD")
            publication, error = preflight.ledger_publication(self.ledger, Path(self.fx.endpoint))
            if oversized:
                self.assertEqual(error[0], "LIVE_LINES_INVALID")
                self.assertIsNone(publication)
            else:
                self.assertIsNone(error)
                self.assertEqual(publication["event"], "HOLD")
            self.assertTrue(self.ledger.read_bytes().startswith(prefix))
            if oversized:
                with self.assertRaisesRegex(ValueError, "exceeds the read bound"):
                    list(gate.ledger_rows(self.ledger))
            else:
                rows = list(gate.ledger_rows(self.ledger))
                self.assertIn(foreign, rows)
                self.assertEqual(rows[-1]["event"], "HOLD")
            bracket = list(driver.Ledger(self.ledger, self.run_id).attempt_rows())
            self.assertEqual([(row["event"], row["resource"]) for row in bracket],
                             [("START", opened["desk"]), ("END", opened["desk"])])
            self.assertEqual(bracket[1]["release_receipt"], receipt["receipt_id"])

    def test_resumed_grant_intent_closes_bracket_on_definite_receiver_hold(self):
        self.config = self.write_config(self.adapter())
        with self.tools.server():
            with patch.object(driver.DeskCustody, "reserve", side_effect=RuntimeError("before grant dispatch")):
                with self.assertRaisesRegex(RuntimeError, "before grant dispatch"):
                    self.drive("--open")
            self.assertTrue((self.attempt / "grant-intent.json").exists())
            self.assertFalse((self.journal / "desk-tools.json").exists())
            self.assertEqual([row["event"] for row in self.rows()], ["START"])
            reply = tools_desk.transport.call(self.fx.endpoint, None, "desk-hold",
                                              {"reason": "offline fixture"}, transaction_id="f" * 32)
            self.assertEqual(reply, {"outcome": "hold", "changed": True})
            self.assertEqual(self.drive("--open", rc=1)["code"], "DESK_ADMISSION_HELD")
            self.assertEqual([row["event"] for row in self.rows()], ["START", "END"])
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertFalse((self.attempt / "launch-intent.json").exists())

    def test_receiver_hold_does_not_close_a_previously_committed_grant(self):
        self.config = self.write_config(self.adapter())
        request = driver.DeskCustody._request

        def lose_grant(custody, op, body, transaction_id):
            request(custody, op, body, transaction_id)
            raise RuntimeError("lost grant reply")

        with self.tools.server():
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=lose_grant):
                with self.assertRaisesRegex(RuntimeError, "lost grant reply"):
                    self.drive("--open")
            charge = self.fx.total_charge()
            self.assertGreater(charge, 0)
            for state, tx in (("hold", "f" * 32), ("open", "e" * 32)):
                if state == "open":
                    held = self.drive("--open", rc=1)
                    self.assertEqual(held["code"], "DESK_ADMISSION_HELD")
                    self.assertEqual(held["reason"], "desk_admission_held")
                    self.assertIsNone(held["retry_after"])
                    self.assertEqual(held["next_command"]["scope"], "current_lane")
                    self.assertEqual(self.fx.total_charge(), charge)
                    self.assertEqual([row["event"] for row in self.rows()], ["START"])
                    self.assertFalse(read_record(self.journal / "desk-tools.json")["settled"])
                reply = tools_desk.transport.call(self.fx.endpoint, None, f"desk-{state}",
                                                  {"reason": "offline fixture"}, transaction_id=tx)
                self.assertEqual(reply, {"outcome": state, "changed": True})
            self.publish_tools("READY")
            recovered_grant = self.run_emitted_argv(held["next_command"]["argv"], rc=0)
            self.assertEqual(recovered_grant["admission_request_id"], driver.transactions(self.run_id)["grant"])
            self.assertIsNotNone(self.drive("--open")["launch"])
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertEqual([row["event"] for row in self.rows()], ["START", "READY", "END"])

    def test_owner_startup_retries_pending_claim_when_tools_publishes_ready(self):
        self.config = self.write_config(self.adapter())
        request = driver.DeskCustody._request

        def interrupt_claim(custody, op, body, tx):
            if op == "claim":
                raise RuntimeError("before claim send")
            return request(custody, op, body, tx)

        def publication():
            # The producer follows its own schedule. No client retries the request.
            self.assertFalse((self.attempt / "claim.json").exists())
            self.publish_tools("READY")
            yield
            self.assertTrue((self.attempt / "terminal-open.json").exists())

        class EndWatch(Exception):
            pass

        events = publication()

        def wait(_):
            try:
                next(events)
            except StopIteration:
                raise EndWatch from None

        with (self.tools.server(),
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY")
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=interrupt_claim):
                with self.assertRaisesRegex(RuntimeError, "before claim send"):
                    self.drive("--open")
            self.publish_tools("HOLD")
            refused = self.drive("--open", rc=1)
            self.assertEqual(refused["code"], "TOOLS_DESK_AUTHORITY_UNAVAILABLE")
            with (patch.object(driver.time, "monotonic_ns", return_value=self.fx.now),
                  patch.object(driver.time, "sleep", side_effect=wait),
                  patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=request) as send,
                  redirect_stdout(io.StringIO()) as out, self.assertRaises(EndWatch)):
                driver.main(["--inside-owner", "--config", str(self.config), "--watch"])
            self.assertEqual([call.args[1] for call in send.call_args_list],
                             ["claim", "begin_desk_launch", "register_desk_launch"])
            self.assertEqual(json.loads(out.getvalue())["outcome"], "opened")
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")
            self.assertEqual(self.fx.total_charge(), 0)

    def test_stop_persists_after_start_before_grant_intent(self):
        self.config = self.write_config(self.adapter())
        original = driver.record_once

        def interrupt_intent(path, value):
            if path.name == "grant-intent.json":
                raise RuntimeError("after START, before grant intent")
            return original(path, value)

        with self.tools.server():
            with patch.object(driver, "record_once", side_effect=interrupt_intent):
                with self.assertRaisesRegex(RuntimeError, "after START, before grant intent"):
                    self.drive("--open")
            self.assertEqual([row["event"] for row in self.rows()], ["START"])
            self.assertFalse((self.attempt / "grant-intent.json").exists())
            with patch.object(driver.DeskCustody, "_request", autospec=True) as send:
                self.assertEqual(self.drive("--stop", rc=1)["code"], "DESK_STOP_REQUESTED")
                self.assertTrue((self.attempt / "stop-request.json").exists())
                self.assertEqual(self.drive("--open", rc=1)["code"], "DESK_STOP_REQUESTED")
                send.assert_not_called()
            self.assertEqual([row["event"] for row in self.rows()], ["START", "END"])
            self.assertEqual(self.fx.total_charge(), 0)

    def test_unproved_transaction_emits_an_executable_owner_recovery(self):
        self.config = self.write_config(self.adapter())
        tx = driver.transactions(self.run_id)["claim"]
        request = ["--inside-owner", "--config", str(self.config), "--run-id", "8" * 32,
                   "--replay", "--desk-transaction", tx]
        refused = self.invoke(request, rc=1)
        self.assertEqual(refused["code"], "DESK_TRANSACTION_MISMATCH")
        self.assertIsNone(refused["retry_after"])
        self.assertTrue(refused["retry_on"])
        argv = refused["next_command"]["argv"]
        self.assertNotIn("--inside-owner", argv)
        repeated = subprocess.run(argv, text=True, capture_output=True, check=False, timeout=30)
        self.assertEqual(repeated.returncode, 1, repeated.stderr)
        self.assertEqual(json.loads(repeated.stdout), refused)
        self.assertEqual(list(self.journal.iterdir()), [])

    def test_capacity_refusal_stop_closes_the_original_run_without_reserving(self):
        self.config = self.write_config(self.adapter())
        self.tools.headroom = replace(self.tools.headroom, available=dict.fromkeys(self.tools.headroom.available, 0))
        with self.tools.server():
            refusal = self.drive("--open", rc=1)
            self.assertEqual(refusal["code"], "CAPACITY_BELOW_FLOOR")
            self.assertEqual(refusal["run"], self.run_id)
            self.assertIn("--stop", refusal["next_command"]["argv"])

            # Give Tools enough headroom to grant if the recovery wrongly resends admission.
            self.tools.headroom = replace(self.tools.headroom,
                                          available=dict.fromkeys(self.tools.headroom.available, 64 << 30))
            settled = self.run_emitted_argv(refusal["next_command"]["argv"], rc=1)
            self.assertEqual(settled["run"], self.run_id)
            self.assertEqual(settled["code"], "CAPACITY_BELOW_FLOOR")
            self.assertEqual(self.fx.total_charge(), 0)
        start, end = [row for row in self.rows() if row.get("run") == self.run_id]
        self.assertEqual((start["event"], end["event"], end["status"], end["code"]),
                         ("START", "END", "refused", "CAPACITY_BELOW_FLOOR"))
        self.assertFalse((self.attempt / "grant.json").exists())

    def enforce_pressure(self, ok):
        self.fx.config["psi_policy"]["mode"] = "enforce"
        self.tools.reopen()
        self.tools.headroom = replace(self.tools.headroom, pressure_ok=ok)

    def test_psi_refusal_closes_its_own_run_before_the_authority_stops(self):
        self.config = self.write_config(self.adapter())
        self.enforce_pressure(False)
        with self.tools.server():
            refusal = self.drive("--open", rc=1)
            self.assertEqual((refusal["code"], refusal["run"]), ("PSI_PRESSURE_EXCEEDED", self.run_id))
            self.assertIn("--stop", refusal["next_command"]["argv"])
            # The bracket is already closed while Tools is still serving.
            start, end = [row for row in self.rows() if row.get("run") == self.run_id]
            self.assertEqual((start["event"], end["event"], end["status"], end["code"]),
                             ("START", "END", "refused", "PSI_PRESSURE_EXCEEDED"))
            self.tools.headroom = replace(self.tools.headroom, pressure_ok=True)
            settled = self.run_emitted_argv(refusal["next_command"]["argv"], rc=1)
            self.assertEqual((settled["run"], settled["code"]), (self.run_id, "PSI_PRESSURE_EXCEEDED"))
            self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([row["event"] for row in self.rows() if row.get("run") == self.run_id], ["START", "END"])
        self.assertFalse((self.attempt / "grant.json").exists())

    def leave_a_dispatched_psi_refusal_open(self):
        """Reproduce g02-zwko6cci: Tools stored the refusal, the authority stopped first."""
        self.config = self.write_config(self.adapter())
        self.enforce_pressure(False)
        request = driver.DeskCustody._request

        def stop_after_tools_decided(custody, op, body, transaction_id):
            try:
                return request(custody, op, body, transaction_id)
            finally:
                if op == "grant":
                    raise RuntimeError("the owner stopped after Tools decided the grant")

        with self.tools.server(), patch.object(driver.DeskCustody, "_request", autospec=True,
                                               side_effect=stop_after_tools_decided):
            with self.assertRaisesRegex(RuntimeError, "Tools decided"):
                self.drive("--open")
        self.assertTrue((self.attempt / "grant-dispatch.json").exists())
        self.assertFalse((self.attempt / "pregrant-refusal.json").exists())
        self.assertEqual([row["event"] for row in self.rows() if row.get("run") == self.run_id], ["START"])
        self.assertEqual(self.fx.total_charge(), 0)

    def settle_by_emitted_commands(self, argv):
        """Follow only the same-run driver commands the refusals emit, as the recovery mode does."""
        seen, replies = [], []
        while argv is not None and len(seen) < 4:
            self.assertIn(self.run_id, argv)
            seen.append(argv)
            done = subprocess.run(argv, stdin=subprocess.DEVNULL, env=self.subprocess_env(), text=True,
                                  capture_output=True, check=False, timeout=30)
            document = json.loads((done.stdout or done.stderr).splitlines()[0])
            replies.append((done.returncode, document.get("code")))
            self.assertEqual(document["run"], self.run_id)
            if [row["event"] for row in self.rows() if row.get("run") == self.run_id] == ["START", "END"]:
                return document, done.returncode, seen
            argv = document.get("next_command", {}).get("argv")
            if argv in seen:
                break
        self.fail(f"the emitted commands did not settle the run: {replies} {seen}")

    def test_a_restarted_authority_settles_a_stopped_never_born_run_once(self):
        self.leave_a_dispatched_psi_refusal_open()
        # The adopted authority serves the same durable store; pressure has cleared,
        # so a resent admission would now be granted and must not happen.
        self.tools.reopen()
        self.tools.headroom = replace(self.tools.headroom, pressure_ok=True)
        self.publish_tools("READY")
        stop = [sys.executable, "-B", str(Path(driver.__file__).resolve()), "--config", str(self.config),
                "--run-id", self.run_id, "--stop", "--live-lines", str(self.ledger)]
        with self.tools.server():
            document, rc, seen = self.settle_by_emitted_commands(stop)
            self.assertEqual((rc, document["code"]), (1, "PSI_PRESSURE_EXCEEDED"))
            self.assertEqual([argv[argv.index("--run-id") + 2] for argv in seen], ["--stop", "--replay"])
            self.assertEqual(self.fx.total_charge(), 0)
        start, end = [row for row in self.rows() if row.get("run") == self.run_id]
        self.assertEqual((end["status"], end["code"], end["rc"]), ("refused", "PSI_PRESSURE_EXCEEDED", 1))
        self.assertFalse((self.attempt / "grant.json").exists())

    def test_re_recovering_a_settled_never_born_run_changes_nothing(self):
        self.leave_a_dispatched_psi_refusal_open()
        self.tools.reopen()
        self.publish_tools("READY")
        stop = [sys.executable, "-B", str(Path(driver.__file__).resolve()), "--config", str(self.config),
                "--run-id", self.run_id, "--stop", "--live-lines", str(self.ledger)]
        with self.tools.server():
            self.settle_by_emitted_commands(stop)
            settled = self.ledger.read_bytes()
            refusal = (self.attempt / "pregrant-refusal.json").read_bytes()
            self.tools.headroom = replace(self.tools.headroom, pressure_ok=True)
            for _ in range(2):
                again = self.run_emitted_argv(stop, rc=1)
                self.assertEqual((again["run"], again["code"]), (self.run_id, "PSI_PRESSURE_EXCEEDED"))
            self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual(self.ledger.read_bytes(), settled)
        self.assertEqual((self.attempt / "pregrant-refusal.json").read_bytes(), refusal)
        self.assertFalse((self.attempt / "grant.json").exists())

    def test_start_is_durable_before_grant_and_refuses_an_overlapping_desk(self):
        self.config = self.write_config(self.adapter())
        resource = "vm-desk:" + self.tools.profile["profile_id"]
        foreign = {"event": "START", "front": "Tools", "what": "fixture", "resource": resource, "run": "foreign"}
        self.ledger.write_text(json.dumps(foreign) + "\n")
        issue = self.fx.service._issue

        def observe_start(*args, **kwargs):
            starts = [row for row in self.rows() if row.get("run") == self.run_id and row["event"] == "START"]
            self.assertEqual(len(starts), 1)
            self.assertEqual(starts[0]["resource"], resource)
            self.assertTrue((self.attempt / "attempt.json").is_file())
            return issue(*args, **kwargs)

        with self.tools.server(), patch.object(self.fx.service, "_issue", side_effect=observe_start) as admission:
            refused = self.drive("--open", rc=1)
            self.assertEqual(refused["code"], "LIVE_LINES_CONFLICT")
            admission.assert_not_called()
            self.assertEqual(self.fx.total_charge(), 0)
            with self.ledger.open("a") as stream:
                stream.write(json.dumps({**foreign, "event": "END"}) + "\n")
            self.assertIsNotNone(self.drive("--open")["launch"])
            admission.assert_called_once()
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")
        self.assertEqual([row["event"] for row in self.rows() if row.get("run") == self.run_id], ["START", "END"])

    def test_signed_release_repairs_end_without_another_send(self):
        self.config = self.write_config(self.adapter())
        original = driver.Ledger.emit

        def interrupt_end(ledger, event, **fields):
            if event == "END":
                raise RuntimeError("interrupted after saving the signed release")
            return original(ledger, event, **fields)

        with self.tools.server():
            self.open_registered_desk()
            with patch.object(driver.Ledger, "emit", autospec=True, side_effect=interrupt_end):
                with self.assertRaisesRegex(RuntimeError, "after saving"):
                    self.drive("--stop")
            receipt = read_record(self.attempt / "release.json")
            self.assertFalse((self.attempt / "terminal-stop.json").exists())
            with patch.object(driver.DeskCustody, "_request", autospec=True,
                              side_effect=driver.DeskCustody._request) as send:
                stopped = self.drive("--stop")
                send.assert_not_called()
            self.assertEqual(stopped["receipt_sha256"], wire.digest(receipt))
            self.assertEqual(self.drive("--stop"), stopped)
        self.assertEqual([row["event"] for row in self.rows()], ["START", "END"])
        self.assertEqual(self.fx.total_charge(), 0)

    def test_ledger_keeps_this_run_once_across_malformed_foreign_rows(self):
        # Rows of another front are not JSON; they never hide or duplicate the rows of this run.
        self.ledger.write_bytes(
            b'{"at":"2026-11-27T04:42:16+01:00","front":"LegacyVision","event":"END","note":"\x00\x01\n'
            b'{"front":"MAIN","event":"START","what":"SCALER-B5","run":"' + b"8" * 32 + b'"}\n')
        ledger = driver.Ledger(self.ledger, self.run_id)
        self.assertEqual(ledger.events(), set())
        self.assertTrue(ledger.emit("START", resource="vm-desk:fixture"))
        self.assertFalse(ledger.emit("START", resource="vm-desk:fixture"))
        self.assertTrue(ledger.emit("END", resource="vm-desk:fixture", rc=0, status="retired"))
        self.assertFalse(ledger.emit("END", resource="vm-desk:fixture", rc=0, status="retired"))
        self.assertEqual(ledger.events(), {"START", "END"})
        rows = [json.loads(line) for line in self.ledger.read_text(encoding="utf-8").splitlines()[-2:]]
        self.assertEqual([(row["event"], row["run"]) for row in rows],
                         [("START", self.run_id), ("END", self.run_id)])

    def test_concurrent_shared_append_during_admission_scan_enforces_headroom_and_occupancy(self):
        self.config = self.write_config(self.adapter())
        resource = "vm-desk:" + self.tools.profile["profile_id"]
        records = preflight._ledger_records
        self.ledger.write_text(json.dumps({"padding": "x" * 600}) + "\n", encoding="utf-8")
        baseline = self.ledger.read_bytes()

        # Measure exact START and closing byte requirements for this attempt.
        probe_ledger = driver.Ledger(self.ledger, self.run_id)
        sample_at = "2026-11-28T14:00:00+00:00"
        start_row = probe_ledger.line("START", probe_ledger.owner, sample_at, resource=resource,
                                      admission_request_id=driver.transactions(self.run_id)["grant"],
                                      admission_sha256="0" * 64, profile_sha256=self.tools.pin)
        closing = probe_ledger.closing_bytes({(probe_ledger.owner, resource)}, sample_at)
        limit = len(baseline) + len(start_row) + closing + 40

        injected_headroom = False

        def append_consuming_headroom(source, end, **kwargs):
            nonlocal injected_headroom
            yield from records(source, end, **kwargs)
            if not injected_headroom and "+" in getattr(source, "mode", ""):
                injected_headroom = True
                foreign = {"front": "Other", "what": "probe", "event": "NOTE", "pad": "y" * 80}
                with self.ledger.open("ab") as publisher:
                    publisher.write(wire.canonical(foreign) + b"\n")
                    publisher.flush()
                    os.fsync(publisher.fileno())

        with (self.tools.server(),
              patch.object(driver, "LEDGER_LIMIT", limit),
              patch.object(preflight, "LEDGER_LIMIT", limit),
              patch.object(preflight, "_ledger_records", side_effect=append_consuming_headroom),
              patch.object(driver.DeskCustody, "_request", autospec=True,
                           side_effect=driver.DeskCustody._request) as send):
            refused = self.drive("--open", rc=1)
            send.assert_not_called()

        self.assertTrue(injected_headroom)
        self.assertEqual((refused["outcome"], refused["code"]), ("refused", "LIVE_LINES_FULL"))
        self.assertTrue(refused["reason"])
        self.assertIsNone(refused["retry_after"])
        self.assertEqual(refused["retry_on"], "owner_or_tools_evidence_changed")
        self.assertEqual(refused["next_command"]["scope"], "after_required_evidence")
        self.assertIn("--open", refused["next_command"]["argv"])
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([row for row in self.rows() if row.get("run") == self.run_id], [])

        # Reset for concurrent resource START appended during the admission scan.
        for child in self.attempt.iterdir() if self.attempt.exists() else ():
            if child.name != "owner.lock":
                child.unlink()
        self.ledger.write_bytes(baseline)
        injected_holder = False

        def append_conflicting_holder(source, end, **kwargs):
            nonlocal injected_holder
            yield from records(source, end, **kwargs)
            if not injected_holder and "+" in getattr(source, "mode", ""):
                injected_holder = True
                holder = {"event": "START", "front": "Other", "what": "foreign-desk",
                          "run": "f" * 32, "resource": resource, "at": sample_at}
                with self.ledger.open("ab") as publisher:
                    publisher.write(wire.canonical(holder) + b"\n")
                    publisher.flush()
                    os.fsync(publisher.fileno())

        with (self.tools.server(),
              patch.object(preflight, "_ledger_records", side_effect=append_conflicting_holder),
              patch.object(driver.DeskCustody, "_request", autospec=True,
                           side_effect=driver.DeskCustody._request) as send):
            conflict = self.drive("--open", rc=1)
            send.assert_not_called()

        self.assertTrue(injected_holder)
        self.assertEqual((conflict["outcome"], conflict["code"]), ("refused", "LIVE_LINES_CONFLICT"))
        self.assertTrue(conflict["reason"])
        self.assertEqual(conflict["retry_after"], preflight.RETRY_AFTER)
        self.assertEqual(conflict["next_command"]["scope"], "current_lane")
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([row for row in self.rows() if row.get("run") == self.run_id], [])

    def test_concurrent_replay_with_lost_grant_and_claim_spawns_once_and_checks_r34(self):
        spawn_log = self.tools.root / "independent-spawns.jsonl"
        counting_adapter = ADAPTER + f'''

_BASE_LAUNCH = launch
def launch(grant, claim, root):
    import json, os
    from pathlib import Path
    status = Path("/proc/self/status").read_text(encoding="utf-8")
    cpus = next((line.split(":", 1)[1].strip() for line in status.splitlines()
                 if line.startswith("Cpus_allowed_list:")), "")
    cgroup_rel = Path("/proc/self/cgroup").read_text(encoding="utf-8").split(":", 2)[-1].strip()
    cgroup_dir = Path("/sys/fs/cgroup") / cgroup_rel.lstrip("/")
    mem_avail_kib = int(next(line.split()[1] for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines()
                             if line.startswith("MemAvailable:")))
    row = {{"attempt_id": claim["attempt_id"], "pid": os.getpid(), "cpus": cpus,
            "display": os.environ.get("DISPLAY"),
            "memory_high": (cgroup_dir / "memory.high").read_text(encoding="ascii").strip()
                           if (cgroup_dir / "memory.high").exists() else None,
            "memory_max": (cgroup_dir / "memory.max").read_text(encoding="ascii").strip()
                          if (cgroup_dir / "memory.max").exists() else None,
            "mem_available_bytes": mem_avail_kib * 1024}}
    with open({str(spawn_log)!r}, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\\n")
    return _BASE_LAUNCH(grant, claim, root)
'''
        adapter_path = self.tools.root / "counting_desk_adapter.py"
        adapter_path.write_text(counting_adapter % (str(self.fx.cgroups), str(self.fx.proc), str(self.fx.runtime)),
                                encoding="utf-8")
        self.config = self.write_config({"path": str(adapter_path),
                                         "sha256": hashlib.sha256(adapter_path.read_bytes()).hexdigest()})
        tx = driver.transactions(self.run_id)
        script = str(Path(driver.__file__).resolve())
        open_argv = [sys.executable, "-B", script, "--config", str(self.config),
                     "--run-id", self.run_id, "--open", "--live-lines", str(self.ledger)]
        replay_grant = [sys.executable, "-B", script, "--config", str(self.config),
                        "--run-id", self.run_id, "--replay", "--desk-transaction", tx["grant"]]
        replay_claim = [sys.executable, "-B", script, "--config", str(self.config),
                        "--run-id", self.run_id, "--replay", "--desk-transaction", tx["claim"]]

        with (self.tools.server() as server,
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            self.publish_tools("READY", desk_unclaimed_early_release=True)

            # Wrong-backend grant authentically signed by TOOLS_SIGNER is submitted through --open
            # BEFORE any spawn occurs, proving zero-spawn rejection independent of signature failure.
            wrong_run = "5" * 32
            wrong_tx = driver.transactions(wrong_run)
            unsigned_wrong = {
                "schema": "vp.admission_grant/v1",
                "host_id": self.fx.config["host_id"],
                "boot_id": self.fx.boot,
                "principal_id": driver.OWNER,
                "slot_id": "slot-wrong-backend",
                "lease_id": "lease-wrong-backend",
                "epoch": 1,
                "attempt_id": "attempt-wrong-backend",
                "profile_sha256": self.tools.pin,
                "backend": "firecracker",
                "admission_request_id": wrong_tx["grant"],
                "ram_reservation_bytes": self.tools.profile["resources"]["memory_max_bytes"],
                "issued_mono_ns": str(self.fx.now),
                "expires_mono_ns": str(self.fx.now + 60_000_000_000),
                "receipt_ref": {"id": "same_user:wrong-backend", "sha256": "a" * 64},
                "psi": {"mode": "enforce", "decision": "pass", "policy_sha256": "b" * 64,
                        "sampled_mono_ns": str(self.fx.now),
                        "metrics": {"memory_full_avg10_bps": 0, "cpu_some_avg10_bps": 0, "io_full_avg10_bps": 0}},
                "priority_class": self.tools.profile["priority_class"],
            }
            signed_wrong = wire.sign(unsigned_wrong, self.fx.keys["tools"], TOOLS_SIGNER)
            contract = driver.DeskContract(str(wire.SCHEMA_ROOT))
            contract.validate("admission_grant", signed_wrong)
            self.assertTrue(wire.verifies(signed_wrong, self.fx.keys["tools"].public_key(), TOOLS_SIGNER))
            self.assertFalse(spawn_log.exists())

            real_request = driver.DeskCustody._request

            def return_wrong_backend_grant(custody_self, op, body, transaction_id):
                if transaction_id == wrong_tx["grant"]:
                    return signed_wrong
                return real_request(custody_self, op, body, transaction_id)

            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=return_wrong_backend_grant):
                bad_open = self.invoke(["--inside-owner", "--config", str(self.config),
                                        "--run-id", wrong_run, "--open", "--live-lines", str(self.ledger)], rc=1)
            self.assertEqual((bad_open["outcome"], bad_open["code"]), ("refused", "GRANT_INVALID"))
            self.assertEqual(bad_open["reason"], "grant_invalid")
            self.assertIsNone(bad_open["retry_after"])
            self.assertEqual(bad_open["next_command"]["scope"], "current_lane")
            self.assertFalse(spawn_log.exists())
            self.assertFalse((self.journal / f"desk-{wrong_run}" / "grant.json").exists())

            write_record(self.journal / f"desk-{wrong_run}" / "grant.json", signed_wrong)
            bad_subproc = self.run_emitted_argv(
                [sys.executable, "-B", script, "--config", str(self.config),
                 "--run-id", wrong_run, "--open", "--live-lines", str(self.ledger)], rc=1)
            self.assertEqual((bad_subproc["outcome"], bad_subproc["code"]), ("refused", "GRANT_INVALID"))
            self.assertEqual(bad_subproc["reason"], "grant_invalid")
            self.assertIsNone(bad_subproc["retry_after"])
            self.assertEqual(bad_subproc["next_command"]["scope"], "current_lane")
            self.assertEqual(bad_open["next_command"]["argv"], bad_subproc["next_command"]["argv"])
            replayed_bad = self.run_emitted_argv(bad_open["next_command"]["argv"], rc=1)
            self.assertEqual((replayed_bad["outcome"], replayed_bad["code"]), ("refused", "GRANT_INVALID"))
            self.assertEqual(replayed_bad["reason"], "grant_invalid")
            self.assertIsNone(replayed_bad["retry_after"])
            self.assertEqual(replayed_bad["next_command"]["scope"], "current_lane")
            self.assertFalse((self.journal / f"desk-{wrong_run}" / "claim-intent.json").exists())
            self.assertFalse(spawn_log.exists())
            with self.fx.service.store.transaction() as (db, _):
                self.assertEqual(db.execute("SELECT count(*) FROM attempts").fetchone()[0], 0)

            (self.journal / "desk-tools.json").unlink(missing_ok=True)
            for child in (self.journal / f"desk-{wrong_run}").iterdir():
                if child.name != "owner.lock":
                    child.unlink()
            (self.journal / f"desk-{wrong_run}" / "owner.lock").unlink(missing_ok=True)
            (self.journal / f"desk-{wrong_run}").rmdir()
            self.ledger.write_text(
                "".join(line + "\n" for line in self.ledger.read_text(encoding="utf-8").splitlines()
                        if wrong_run not in line), encoding="utf-8")

            send_reply = server.send_reply
            dropped = set()

            def drop_once(channel, frame, op, transaction_id):
                if op in {"grant", "claim"} and op not in dropped:
                    dropped.add(op)
                    raise BrokenPipeError(f"dropped {op} reply once")
                return send_reply(channel, frame, op, transaction_id)

            with patch.object(server, "send_reply", side_effect=drop_once):
                unknown_grant = self.run_emitted_argv(open_argv, rc=4)
                self.assertEqual(unknown_grant["code"], "OUTCOME_UNKNOWN")

                # Concurrent replay of lost grant + open; then drop the claim reply once.
                with ThreadPoolExecutor(max_workers=2) as pool:
                    futures = [pool.submit(subprocess.run, cmd, stdin=subprocess.DEVNULL,
                                           env=self.subprocess_env(), text=True, capture_output=True,
                                           check=False, timeout=30)
                               for cmd in (replay_grant, open_argv)]
                    first_wave = [future.result() for future in futures]
                self.assertTrue(any(item.returncode in (0, 1, 4) for item in first_wave))
                if "claim" not in dropped:
                    self.assertEqual(self.run_emitted_argv(open_argv, rc=4)["code"], "OUTCOME_UNKNOWN")
            self.assertEqual(dropped, {"grant", "claim"})

            # Verify GRANT_ALREADY_CLAIMED end-to-end r34 contract when wire claim record is absent.
            claim_wire = read_record(self.journal / "desk-tools.json")
            grant_wire = {"socket": str(self.fx.endpoint),
                          "request": {"op": "grant", "body": claim_wire["args"][0], "transaction_id": tx["grant"]},
                          "args": [], "settled": True}
            # Preserve exact settled grant entry shape before testing missing claim wire record.
            write_record(self.journal / "desk-tools.json",
                         {**claim_wire, "request": {"op": "grant", "body": driver.DeskCustody(
                             driver.DeskContract(str(wire.SCHEMA_ROOT)), self.fx.endpoint,
                             host_id=self.fx.config["host_id"],
                             tools_key=driver.load_signers(read_record(self.config))[0],
                             main_key=driver.load_signers(read_record(self.config))[1],
                             journal_root=self.journal).admission_body(self.tools.profile, self.tools.pin, tx["grant"]),
                             "transaction_id": tx["grant"]},
                          "args": [self.tools.profile, self.tools.pin], "settled": True}, replace=True)
            already = self.drive("--stop", rc=1)
            self.assertEqual((already["outcome"], already["code"]), ("refused", "GRANT_ALREADY_CLAIMED"))
            self.assertNotEqual(already["reason"], "grant_already_claimed")
            self.assertIn("already claimed", already["reason"].lower())
            self.assertIsNone(already["retry_after"])
            self.assertEqual(already["retry_on"], "owner_or_tools_evidence_changed")
            self.assertEqual(already["next_command"]["scope"], "after_required_evidence")
            repeated_already = self.run_emitted_argv(already["next_command"]["argv"], rc=1)
            self.assertEqual(repeated_already, already)
            (self.attempt / "stop-request.json").unlink(missing_ok=True)
            write_record(self.journal / "desk-tools.json", claim_wire, replace=True)

            # Concurrent claim replay and open converge to a single reservation and single spawn.
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(subprocess.run, cmd, stdin=subprocess.DEVNULL,
                                       env=self.subprocess_env(), text=True, capture_output=True,
                                       check=False, timeout=30)
                           for cmd in (replay_claim, open_argv)]
                second_wave = [future.result() for future in futures]
            self.assertTrue(all(item.returncode in (0, 1) for item in second_wave))
            opened = self.run_emitted_argv(open_argv, rc=0)
            self.assertEqual(opened["outcome"], "opened")

            spawns = [json.loads(line) for line in spawn_log.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(spawns), 1)
            self.assertIsNone(spawns[0]["display"])
            self.assertEqual(spawns[0]["memory_high"], str(6 * 1024 ** 3))
            self.assertEqual(spawns[0]["memory_max"], str(8 * 1024 ** 3))
            self.assertGreaterEqual(spawns[0]["mem_available_bytes"], 20 * 1024 ** 3)
            with self.fx.service.store.transaction() as (db, _):
                self.assertEqual(db.execute("SELECT count(*) FROM attempts").fetchone()[0], 1)

            claim = read_record(self.attempt / "claim.json")
            self.assertFalse(self.fx.service.begin_desk_launch(claim, self.tools.peer))
            self.assertEqual(read_record(self.attempt / "launch.json")["launch_receipt"]["schema"],
                             "vp.desk_launch_receipt/v1")
            stopped = self.drive("--stop")
            self.assertEqual(stopped["release_basis"], "reaped")
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertEqual(len(spawn_log.read_text(encoding="utf-8").splitlines()), 1)

    def test_unattended_scoped_watcher_recovers_client_exit_and_ambiguous_or_expired_attempts(self):
        self.config = self.write_config(self.adapter())
        script = str(Path(driver.__file__).resolve())
        tx = driver.transactions(self.run_id)
        other_run = "6" * 32
        other_tx = driver.transactions(other_run)

        def run_exiting_open_client(run_id, exit_on_op):
            env = self.subprocess_env()
            crash_site = self.tools.root / f"crash-{run_id}"
            crash_site.mkdir(mode=0o700, exist_ok=True)
            base_site = (self.tools.root / "sitecustomize.py").read_text(encoding="utf-8")
            (crash_site / "sitecustomize.py").write_text(
                base_site +
                "import os, sys\n"
                f"sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})\n"
                "import qemu_desk\n"
                "_orig_req = qemu_desk.DeskCustody._request\n"
                "def _exit_on(self, op, body, transaction_id):\n"
                f"    if op == {exit_on_op!r}:\n"
                "        os._exit(9)\n"
                "    return _orig_req(self, op, body, transaction_id)\n"
                "qemu_desk.DeskCustody._request = _exit_on\n",
                encoding="utf-8",
            )
            env["PYTHONPATH"] = str(crash_site) + os.pathsep + env["PYTHONPATH"]
            exited = subprocess.run(
                [sys.executable, "-B", script, "--config", str(self.config),
                 "--run-id", run_id, "--open", "--live-lines", str(self.ledger)],
                stdin=subprocess.DEVNULL, env=env, text=True, capture_output=True, check=False, timeout=30,
            )
            self.assertEqual(exited.returncode, 9, f"{exited.stdout}\n{exited.stderr}")

        with self.tools.server():
            self.publish_tools("READY")
            run_exiting_open_client(self.run_id, "claim")

            # T16: wrong run_id WITHOUT --desk-transaction resolves unique proved owner in current_lane.
            wrong_no_tx = self.invoke(["--inside-owner", "--config", str(self.config),
                                       "--run-id", "8" * 32, "--replay"], rc=1)
            self.assertEqual(wrong_no_tx["code"], "DESK_TRANSACTION_MISMATCH")
            self.assertEqual(wrong_no_tx["next_command"]["scope"], "current_lane")
            self.assertEqual(wrong_no_tx["next_command"]["argv"][
                wrong_no_tx["next_command"]["argv"].index("--run-id") + 1], self.run_id)

            # T16: inaccessible owner (0o755) refuses in after_required_evidence.
            self.attempt.chmod(0o755)
            try:
                inaccessible = self.invoke(["--inside-owner", "--config", str(self.config),
                                            "--run-id", "8" * 32, "--replay",
                                            "--desk-transaction", tx["claim"]], rc=1)
                self.assertEqual(inaccessible["code"], "DESK_TRANSACTION_MISMATCH")
                self.assertIsNone(inaccessible["retry_after"])
                self.assertEqual(inaccessible["retry_on"], "owner_or_tools_evidence_changed")
                self.assertEqual(inaccessible["next_command"]["scope"], "after_required_evidence")
                self.assertEqual(self.run_emitted_argv(inaccessible["next_command"]["argv"], rc=1), inaccessible)
            finally:
                self.attempt.chmod(0o700)

            # T16: ambiguous owner (two unsettled transactions across primary and cleanup journals).
            other_attempt = driver.prepare_attempt(self.journal, other_run)
            write_record(other_attempt / "attempt.json", {
                "run": other_run, "transactions": other_tx, "admission_sha256": "0" * 64,
                "owner_sha256": driver.owner_identity(read_record(self.config)),
                "tools_revision": preflight.TOOLS_REVISION,
                "ledger": {"path": str(self.ledger), **driver.Ledger.checked(self.ledger.stat())},
                "resource": "vm-desk:fixture-desk",
            })
            other_grant = {**read_record(self.attempt / "grant.json"), "admission_request_id": other_tx["grant"]}
            write_record(self.journal / "desk-tools-cleanup.json", {
                "socket": str(self.fx.endpoint),
                "request": {"op": "desk-release", "body": {}, "transaction_id": other_tx["grant"]},
                "args": [other_grant], "settled": False,
            }, replace=True)
            ambiguous = self.invoke(["--inside-owner", "--config", str(self.config),
                                     "--run-id", "8" * 32, "--replay"], rc=1)
            self.assertEqual(ambiguous["code"], "DESK_TRANSACTION_MISMATCH")
            self.assertIsNone(ambiguous["retry_after"])
            self.assertEqual(ambiguous["retry_on"], "owner_or_tools_evidence_changed")
            self.assertEqual(ambiguous["next_command"]["scope"], "after_required_evidence")
            self.assertEqual(self.run_emitted_argv(ambiguous["next_command"]["argv"], rc=1), ambiguous)

            # Remove synthetic cleanup and legacy pins on run_id so run_id initially lacks ledger provenance.
            (self.journal / "desk-tools-cleanup.json").unlink()
            for child in other_attempt.iterdir():
                child.unlink()
            other_attempt.rmdir()

            (self.attempt / "attempt.json").unlink()
            (self.attempt / "live-lines.json").unlink()
            cfg = read_record(self.config)
            write_record(self.config, {k: v for k, v in cfg.items() if k != "live_lines"}, replace=True)
            # Never fabricate stop-request.json: --watch must recover the actual exited --open client itself.
            self.assertFalse((self.attempt / "stop-request.json").exists())
            self.publish_tools("HOLD")

            # Real scoped --watch --once subprocess holds charge while provenance and READY are absent.
            watch_once = [sys.executable, "-B", script, "--config", str(self.config), "--watch", "--once"]
            self.assertEqual(self.run_emitted_argv(watch_once, rc=0), [])
            self.assertGreater(self.fx.total_charge(), 0)

            # Authentic producer restores legacy_live_lines and Tools publishes READY after grant expiry:
            # continuous real scoped --watch daemon recovers and retires the expired unclaimed grant unattended
            # without stop-request.json ever being written.
            grant = read_record(self.attempt / "grant.json")
            orig_now = self.fx.now
            self.fx.now = int(grant["expires_mono_ns"])
            write_record(self.config, {**cfg, "legacy_live_lines": {self.run_id: str(self.ledger)}}, replace=True)
            self.publish_tools("READY")
            daemon = subprocess.Popen(
                [sys.executable, "-B", script, "--config", str(self.config), "--watch"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=self.subprocess_env(), text=True,
            )
            try:
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline and not (self.attempt / "terminal-stop.json").exists():
                    time.sleep(0.1)
            finally:
                daemon.terminate()
                daemon.communicate(timeout=10)
            self.assertFalse((self.attempt / "stop-request.json").exists())
            self.assertTrue((self.attempt / "terminal-stop.json").exists())
            stopped = read_record(self.attempt / "terminal-stop.json")
            self.assertEqual(stopped["release_basis"], "unclaimed_fenced")
            self.assertEqual(read_record(self.attempt / "live-lines.json")["path"], str(self.ledger))
            self.assertEqual(self.fx.total_charge(), 0)
            self.assertEqual([(r["event"], r.get("status")) for r in self.rows() if r.get("run") == self.run_id],
                             [("START", None), ("END", "retired")])

            # Also verify unexpired --open client exit (with no stop-request.json) completes open via --watch.
            self.fx.now = orig_now
            write_record(self.config, cfg, replace=True)
            live_run = "4" * 32
            run_exiting_open_client(live_run, "claim")
            live_attempt = self.journal / f"desk-{live_run}"
            self.assertFalse((live_attempt / "stop-request.json").exists())
            recovered_open = self.run_emitted_argv(watch_once, rc=0)
            self.assertEqual(recovered_open["outcome"], "opened")
            self.assertEqual(recovered_open["run"], live_run)
            self.assertEqual(self.invoke(["--inside-owner", "--config", str(self.config),
                                          "--run-id", live_run, "--stop", "--live-lines", str(self.ledger)])["release_basis"],
                             "reaped")
            self.assertEqual(self.fx.total_charge(), 0)

    def test_interrupted_start_replay_enforces_conflict_and_headroom(self):
        self.config = self.write_config(self.adapter())
        resource = "vm-desk:" + self.tools.profile["profile_id"]
        sample_at = "2026-11-28T14:00:00+00:00"
        self.ledger.write_text(json.dumps({"padding": "x" * 600}) + "\n", encoding="utf-8")
        self.publish_tools("READY")
        baseline = self.ledger.read_bytes()

        # Case 1 (HIGH-1 occupancy): foreign publisher takes the desk between scan and append;
        # driver syncs its own START and exits before writing compensating END. Retry must refuse.
        real_write = os.write
        real_fsync = os.fsync
        injected_conflict = False
        synced_our_start = False

        def write_after_foreign_conflict(fd, data):
            nonlocal injected_conflict, synced_our_start
            if not injected_conflict and b'"what":"SCALER-B5"' in data and b'"event":"START"' in data:
                injected_conflict = True
                holder = {"event": "START", "front": "Other", "what": "foreign-desk",
                          "run": "f" * 32, "resource": resource, "at": sample_at}
                with self.ledger.open("ab") as publisher:
                    publisher.write(wire.canonical(holder) + b"\n")
                    publisher.flush()
                    real_fsync(publisher.fileno())
                written = real_write(fd, data)
                synced_our_start = True
                return written
            return real_write(fd, data)

        def crash_after_start_fsync(fd):
            real_fsync(fd)
            if synced_our_start:
                raise RuntimeError("interrupted after syncing START before compensating END")

        with (self.tools.server(),
              patch.object(driver.os, "write", side_effect=write_after_foreign_conflict),
              patch.object(driver.os, "fsync", side_effect=crash_after_start_fsync)):
            with self.assertRaisesRegex(RuntimeError, "interrupted after syncing START"):
                self.drive("--open")

        synced_our_start = False
        self.assertEqual([r["event"] for r in self.rows() if r.get("run") == self.run_id], ["START"])
        with (self.tools.server(),
              patch.object(driver.DeskCustody, "_request", autospec=True,
                           side_effect=driver.DeskCustody._request) as send):
            conflict = self.drive("--open", rc=1)
            send.assert_not_called()
            still_conflicted = self.run_emitted_argv(conflict["next_command"]["argv"], rc=1)
        self.assertEqual((conflict["outcome"], conflict["code"]), ("refused", "LIVE_LINES_CONFLICT"))
        self.assertTrue(conflict["reason"])
        self.assertEqual(conflict["retry_after"], preflight.RETRY_AFTER)
        self.assertEqual(conflict["next_command"]["scope"], "current_lane")
        self.assertEqual((still_conflicted["outcome"], still_conflicted["code"]), ("refused", "LIVE_LINES_CONFLICT"))
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([(r["event"], r.get("status"), r.get("code"))
                          for r in self.rows() if r.get("run") == self.run_id],
                         [("START", None, None), ("END", "refused", "LIVE_LINES_CONFLICT")])

        # T17 (Defect 1): Foreign holder closes. Interrupt the uncontested retry both before grant dispatch
        # (committed=False) and after grant dispatch (committed=True, grant sent to Tools before grant.json).
        # Replay must preserve the fresh START bracket instead of carrying stale conflict_at_start from the
        # earlier closed START.
        with self.ledger.open("ab") as publisher:
            publisher.write(wire.canonical({"event": "END", "front": "Other", "what": "foreign-desk",
                                            "run": "f" * 32, "resource": resource, "at": sample_at}) + b"\n")
        orig_reserve = driver.DeskCustody.reserve
        orig_request = driver.DeskCustody._request

        def interrupt_before_grant_send(custody_self, *args, **kwargs):
            raise RuntimeError("interrupted uncontested retry before grant send")

        def interrupt_after_grant_send(custody_self, op, body, transaction_id):
            reply = orig_request(custody_self, op, body, transaction_id)
            if op == "grant":
                raise RuntimeError("interrupted uncontested retry after grant send")
            return reply

        with self.tools.server():
            with patch.object(driver.DeskCustody, "reserve", autospec=True, side_effect=interrupt_before_grant_send):
                with self.assertRaisesRegex(RuntimeError, "before grant send"):
                    self.drive("--open")
            self.assertEqual([(r["event"], r.get("status"), r.get("code"))
                              for r in self.rows() if r.get("run") == self.run_id],
                             [("START", None, None), ("END", "refused", "LIVE_LINES_CONFLICT"),
                              ("START", None, None)])

            # Replay with committed=False advances to sending grant, then interrupts before saving grant.json.
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=interrupt_after_grant_send):
                with self.assertRaisesRegex(RuntimeError, "after grant send"):
                    self.drive("--open")
            self.assertGreater(self.fx.total_charge(), 0)
            self.assertFalse((self.attempt / "grant.json").exists())
            self.assertEqual([(r["event"], r.get("status"), r.get("code"))
                              for r in self.rows() if r.get("run") == self.run_id],
                             [("START", None, None), ("END", "refused", "LIVE_LINES_CONFLICT"),
                              ("START", None, None)])

            # Replay with committed=True (grant already sent) recovers the grant and preserves the open START.
            tx_grant = driver.transactions(self.run_id)["grant"]
            replayed_grant = self.run_emitted_argv(
                [sys.executable, "-B", str(Path(driver.__file__).resolve()), "--config", str(self.config),
                 "--run-id", self.run_id, "--replay", "--desk-transaction", tx_grant], rc=0)
            self.assertEqual(replayed_grant["admission_request_id"], tx_grant)
            opened_retry = self.run_emitted_argv(conflict["next_command"]["argv"], rc=0)
            self.assertEqual(opened_retry["outcome"], "opened")
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([(r["event"], r.get("status"), r.get("code"))
                          for r in self.rows() if r.get("run") == self.run_id],
                         [("START", None, None), ("END", "refused", "LIVE_LINES_CONFLICT"),
                          ("START", None, None), ("END", "retired", None)])

        # Case 2 (HIGH-1 headroom): foreign publisher consumes closure headroom between scan and append;
        # driver syncs its own START and exits before writing compensating END. Retry must refuse.
        other_run = "9" * 32
        self.run_id = other_run
        self.ledger.write_bytes(baseline)
        probe_ledger = driver.Ledger(self.ledger, other_run)
        start_row = probe_ledger.line("START", probe_ledger.owner, sample_at, resource=resource,
                                      admission_request_id=driver.transactions(other_run)["grant"],
                                      admission_sha256="0" * 64, profile_sha256=self.tools.pin)
        closing = probe_ledger.closing_bytes({(probe_ledger.owner, resource)}, sample_at)
        limit = len(baseline) + len(start_row) + closing + 40
        injected_headroom = False

        def write_after_headroom_exhausted(fd, data):
            nonlocal injected_headroom, synced_our_start
            if not injected_headroom and b'"what":"SCALER-B5"' in data and b'"event":"START"' in data:
                injected_headroom = True
                foreign = {"front": "Other", "what": "probe", "event": "NOTE", "pad": "y" * 80}
                with self.ledger.open("ab") as publisher:
                    publisher.write(wire.canonical(foreign) + b"\n")
                    publisher.flush()
                    real_fsync(publisher.fileno())
                written = real_write(fd, data)
                synced_our_start = True
                return written
            return real_write(fd, data)

        with (self.tools.server(),
              patch.object(driver, "LEDGER_LIMIT", limit),
              patch.object(preflight, "LEDGER_LIMIT", limit),
              patch.object(driver.os, "write", side_effect=write_after_headroom_exhausted),
              patch.object(driver.os, "fsync", side_effect=crash_after_start_fsync)):
            with self.assertRaisesRegex(RuntimeError, "interrupted after syncing START"):
                self.drive("--open")

        synced_our_start = False
        self.assertEqual([r["event"] for r in self.rows() if r.get("run") == other_run], ["START"])
        with (self.tools.server(),
              patch.object(driver, "LEDGER_LIMIT", limit),
              patch.object(preflight, "LEDGER_LIMIT", limit),
              patch.object(driver.DeskCustody, "_request", autospec=True,
                           side_effect=driver.DeskCustody._request) as send):
            full = self.drive("--open", rc=1)
            send.assert_not_called()
        self.assertEqual((full["outcome"], full["code"]), ("refused", "LIVE_LINES_FULL"))
        self.assertTrue(full["reason"])
        self.assertIsNone(full["retry_after"])
        self.assertEqual(full["retry_on"], "owner_or_tools_evidence_changed")
        self.assertEqual(full["next_command"]["scope"], "after_required_evidence")
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([(r["event"], r.get("status"), r.get("code"))
                          for r in self.rows() if r.get("run") == other_run],
                         [("START", None, None), ("END", "refused", "LIVE_LINES_FULL")])
        with self.tools.server():
            opened_after_full = self.run_emitted_argv(full["next_command"]["argv"], rc=0)
            self.assertEqual(opened_after_full["outcome"], "opened")
            self.assertEqual(self.drive("--stop")["release_basis"], "reaped")
        self.assertEqual(self.fx.total_charge(), 0)

    def test_post_write_unlocked_append_at_zero_offset_stays_bounded_and_enforces_headroom(self):
        self.config = self.write_config(self.adapter())
        resource = "vm-desk:" + self.tools.profile["profile_id"]
        sample_at = "2026-11-28T14:00:00+00:00"
        # Empty ledger: driver's own START lands at offset 0 (idx == 0).
        self.ledger.write_bytes(b"")
        chunk_cap = 4096
        probe_ledger = driver.Ledger(self.ledger, self.run_id)
        start_row = probe_ledger.line("START", probe_ledger.owner, sample_at, resource=resource,
                                      admission_request_id=driver.transactions(self.run_id)["grant"],
                                      admission_sha256="0" * 64, profile_sha256=self.tools.pin)
        closing = probe_ledger.closing_bytes({(probe_ledger.owner, resource)}, sample_at)
        # Allow enough room for START + closing, then exhaust reserve with a multi-chunk unlocked append.
        limit = len(start_row) + closing + 3 * chunk_cap
        real_fsync = os.fsync
        real_fdopen = os.fdopen
        appended_after_start = False
        ledger_ino = self.ledger.stat().st_ino
        read_sizes = []

        class ReadSpy:
            def __init__(self, wrapped):
                self._wrapped = wrapped

            def read(self, size=-1):
                read_sizes.append(size)
                return self._wrapped.read(size)

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

            def __enter__(self):
                self._wrapped.__enter__()
                return self

            def __exit__(self, *exc):
                return self._wrapped.__exit__(*exc)

        def spy_fdopen(fd, *args, **kwargs):
            stream = real_fdopen(fd, *args, **kwargs)
            if os.fstat(fd).st_ino == ledger_ino:
                return ReadSpy(stream)
            return stream

        def append_after_our_start_sync(fd):
            nonlocal appended_after_start
            real_fsync(fd)
            if (not appended_after_start and os.fstat(fd).st_ino == ledger_ino
                    and os.fstat(fd).st_size == len(start_row)):
                appended_after_start = True
                large_foreign = {"front": "Other", "what": "burst", "event": "NOTE",
                                 "pad": "z" * (3 * chunk_cap)}
                with self.ledger.open("ab") as publisher:
                    publisher.write(wire.canonical(large_foreign) + b"\n")
                    publisher.flush()
                    real_fsync(publisher.fileno())

        with (self.tools.server(),
              patch.object(driver, "LEDGER_LIMIT", limit),
              patch.object(preflight, "LEDGER_LIMIT", limit),
              patch.object(preflight, "LEDGER_CHUNK", chunk_cap),
              patch.object(driver.os, "fdopen", side_effect=spy_fdopen),
              patch.object(driver.os, "fsync", side_effect=append_after_our_start_sync),
              patch.object(driver.DeskCustody, "_request", autospec=True,
                           side_effect=driver.DeskCustody._request) as send):
            refused = self.drive("--open", rc=1)
            send.assert_not_called()

        self.assertTrue(appended_after_start)
        self.assertTrue(read_sizes)
        self.assertTrue(all(0 <= size <= chunk_cap for size in read_sizes),
                        f"unbounded post-write read sizes observed: {read_sizes}")
        self.assertEqual((refused["outcome"], refused["code"]), ("refused", "LIVE_LINES_FULL"))
        self.assertTrue(refused["reason"])
        self.assertIsNone(refused["retry_after"])
        self.assertEqual(refused["retry_on"], "owner_or_tools_evidence_changed")
        self.assertEqual(refused["next_command"]["scope"], "after_required_evidence")
        self.assertEqual(self.fx.total_charge(), 0)
        self.assertEqual([(r["event"], r.get("status"), r.get("code"))
                          for r in self.rows() if r.get("run") == self.run_id],
                         [("START", None, None), ("END", "refused", "LIVE_LINES_FULL")])

    def test_tools_archive_pin_rejects_mismatched_fcbootl_synthetic_preload_and_child_conflict(self):
        with tempfile.TemporaryDirectory(prefix="b5-driver-pin-ctrl-") as tmp_dir:
            tmp_path = Path(tmp_dir)
            poisoned_dir, _, digests = extract_pinned_tools_archive(tmp_path / "poisoned-fcbootl")
            fcbootl_file = poisoned_dir / "tests" / "test_vp_fcbootl.py"
            fcbootl_file.write_bytes(fcbootl_file.read_bytes() + b"\n# tampered-fcbootl\n")

            # 1. Mismatched test_vp_fcbootl fails parent verification before any pin is reported.
            mismatch_env = dict(os.environ)
            mismatch_env["VP_B5_USE_AMBIENT_TOOLS_IMPORT"] = "1"
            mismatch_env["PYTHONPATH"] = os.pathsep.join([
                str(poisoned_dir),
                str(poisoned_dir / "tests"),
                str(Path(__file__).resolve().parent),
                str(Path(driver.__file__).resolve().parent),
                *_tools_extra_deps(),
            ])
            mismatch_proc = subprocess.run(
                [
                    sys.executable, "-B", "-c",
                    "from pathlib import Path; import b5_desk_driver_integration as b5d; "
                    f"b5d.verify_loaded_tools_pin(allowed_root=Path({str(poisoned_dir)!r}))",
                ],
                cwd=str(tmp_path), env=mismatch_env, capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(mismatch_proc.returncode, 0)
            self.assertIn("test_vp_fcbootl", mismatch_proc.stderr)

            # 2. Synthetic preloaded modules whose __file__ points at genuine pinned files fail verification.
            genuine_dir, _, _ = extract_pinned_tools_archive(tmp_path / "genuine-preload")
            synth_proc = subprocess.run(
                [
                    sys.executable, "-B", "-c",
                    "import sys, types; from pathlib import Path\n"
                    f"g = Path({str(genuine_dir)!r}).resolve()\n"
                    f"sys.path[:0] = [str(g), str(g / 'tests'), {str(Path(__file__).resolve().parent)!r}, {str(Path(driver.__file__).resolve().parent)!r}, *{_tools_extra_deps()!r}]\n"
                    "import os; os.environ['VP_B5_USE_AMBIENT_TOOLS_IMPORT'] = '1'\n"
                    "ft = types.ModuleType('tools'); ft.__path__ = [str(g / 'tools')]; sys.modules['tools'] = ft\n"
                    f"for name, rel in {REQUIRED_TOOLS_MODULES!r}.items():\n"
                    "    m = types.ModuleType(name); m.__file__ = str(g / rel)\n"
                    "    if name == 'tools.vp_fc_wire': m.SCHEMA_ROOT = g / 'tools' / 'vp_tools_schemas'; ft.vp_fc_wire = m\n"
                    "    if name == 'test_vp_fcbootl': m.MAIN_SIGNER = ('main', 'local-main'); m.TOOLS_SIGNER = ('tools', 'local-tools')\n"
                    "    sys.modules[name] = m\n"
                    "import b5_desk_driver_integration as b5d\n"
                    "b5d.verify_loaded_tools_pin(allowed_root=g)\n",
                ],
                cwd=str(tmp_path),
                env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"},
                capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(synth_proc.returncode, 0)
            self.assertIn("ModuleSpec", synth_proc.stderr)

            # 3. Inherited PYTHONPATH cannot hijack run_emitted_argv, while a forced conflicting child import path fails closed.
            conflict_dir, _, _ = extract_pinned_tools_archive(tmp_path / "conflict-child")
            (conflict_dir / "tools" / "vp_fc_wire.py").write_bytes(
                (conflict_dir / "tools" / "vp_fc_wire.py").read_bytes() + b"\nCONFLICT_WIRE = True\n"
            )
            with patch.dict(os.environ, {"PYTHONPATH": os.pathsep.join([str(conflict_dir), str(conflict_dir / "tests")])}):
                child_probe = self.run_emitted_argv([
                    sys.executable, "-B", "-c",
                    "import json, pathlib, test_vp_fcbootl; from tools import vp_fc_wire; "
                    "print(json.dumps({'wire': str(pathlib.Path(vp_fc_wire.__file__).resolve()), "
                    "'fcbootl': str(pathlib.Path(test_vp_fcbootl.__file__).resolve()), "
                    "'conflict': hasattr(vp_fc_wire, 'CONFLICT_WIRE')}))",
                ], rc=0)
            self.assertFalse(child_probe["conflict"])
            self.assertEqual(Path(child_probe["wire"]).parents[1], self.pinned_tools_dir)
            self.assertEqual(Path(child_probe["fcbootl"]).parents[1], self.pinned_tools_dir)

            base_child_env = self.subprocess_env()
            env_parts = base_child_env["PYTHONPATH"].split(os.pathsep)
            forced_env = dict(
                base_child_env,
                PYTHONPATH=os.pathsep.join([env_parts[0], str(conflict_dir), str(conflict_dir / "tests"), *env_parts[1:]]),
            )
            before_pins = len(self._read_child_pin_records())
            forced_child = subprocess.run(
                [sys.executable, "-B", "-c", "from tools import vp_fc_wire; print('UNEXPECTED_OK')"],
                env=forced_env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(forced_child.returncode, 97, forced_child.stderr or forced_child.stdout)
            self.assertEqual(forced_child.stdout, "")
            self.assertIn("TOOLS_PIN_ERROR", forced_child.stderr)
            self.assertEqual(len(self._read_child_pin_records()), before_pins)

    def test_cli_and_mcp_provenance_refusal_recovery_and_overlapping_desk_ops(self):
        if getattr(self, "_delegated_fresh_parent", False):
            with tempfile.TemporaryDirectory(prefix="b5-driver-fresh-parent-") as outer_tmp:
                outer_path = Path(outer_tmp)
                fresh_tools_dir, exp_archive_sha, _ = extract_pinned_tools_archive(outer_path / "tools-8a00cea74")
                receipt_out = outer_path / "verified-tools-pin-out.json"
                fresh_env = {
                    k: v for k, v in os.environ.items()
                    if k not in ("PYTHONPATH", "VP_B5_USE_AMBIENT_TOOLS_IMPORT")
                }
                fresh_env["VP_B5_FRESH_DRIVER_PARENT"] = "1"
                fresh_env["VP_B5_VERIFIED_TOOLS_DIR"] = str(fresh_tools_dir)
                fresh_env["VP_B5_DRIVER_PIN_RECEIPT_OUT"] = str(receipt_out)
                fresh_env["PYTHONPATH"] = os.pathsep.join([
                    str(fresh_tools_dir),
                    str(fresh_tools_dir / "tests"),
                    str(Path(__file__).resolve().parent),
                    str(Path(__file__).resolve().parents[2] / "tools"),
                    *_tools_extra_deps(),
                ])
                proc = subprocess.run(
                    [
                        sys.executable, "-B", str(Path(__file__).resolve()),
                        "DriverDeskLifecycle.test_cli_and_mcp_provenance_refusal_recovery_and_overlapping_desk_ops",
                    ],
                    env=fresh_env, capture_output=True, text=True, timeout=180,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
                self.assertTrue(receipt_out.is_file(), "fresh composed parent did not emit verified-tools-pin receipt")
                receipt = json.loads(receipt_out.read_text(encoding="utf-8"))
                self.assertEqual(receipt["commit"], PINNED_TOOLS_COMMIT)
                self.assertEqual(receipt["archive_sha256"], exp_archive_sha)
                self.assertEqual(receipt["verified_root"], str(fresh_tools_dir))
                self.assertEqual(set(receipt["modules"]), set(REQUIRED_TOOLS_MODULES.values()))
                self.assertEqual(len(receipt["schemas"]), 21)
                self.assertEqual(receipt["signers"], EXPECTED_TOOLS_SIGNERS)
                self.assertNotEqual(receipt["parent_interpreter"]["pid"], os.getpid())
                self.assertTrue(receipt["parent_interpreter"]["fresh_before_import"])
                self.assertTrue(receipt["child_interpreter"]["fresh_before_import"])
                self.assertGreater(receipt["child_interpreter"]["emitted_command_count"], 0)
                self.assertEqual(receipt["parent_interpreter"]["modules"], receipt["modules"])
                self.assertEqual(receipt["child_interpreter"]["modules"], receipt["modules"])
                self.assertEqual(receipt["parent_interpreter"]["schemas"], receipt["schemas"])
                self.assertEqual(receipt["child_interpreter"]["schemas"], receipt["schemas"])
                return

        import threading
        self.assertFalse(_TOOLS_PRELOADED_AT_IMPORT, "composed parent must start in a fresh interpreter")
        vp_direct = str(Path(__file__).resolve().parents[3] / "components" / "vp-direct")
        agents_root = str(Path(__file__).resolve().parents[3] / "agents")
        with patch.object(sys, "path", [*sys.path, vp_direct, agents_root]):
            from control import adapters_core
            from control.core import control
            from expose import cli, mcp

        spawn_log = self.tools.root / "real-adapter-spawns.log"
        counting_adapter_path = self.tools.root / "counting_desk_adapter.py"
        counting_adapter_src = (ADAPTER % (str(self.fx.cgroups), str(self.fx.proc), str(self.fx.runtime))).replace(
            '    if os.path.lexists(root / "fixture-no-spawn"):\n        return None\n',
            '    if os.path.lexists(root / "fixture-no-spawn"):\n        return None\n'
            f'    with open({str(spawn_log)!r}, "a", encoding="utf-8") as _sp:\n'
            '        _sp.write(claim["attempt_id"] + "\\n")\n',
        )
        counting_adapter_path.write_text(counting_adapter_src, encoding="utf-8")
        counting_adapter = {
            "path": str(counting_adapter_path),
            "sha256": hashlib.sha256(counting_adapter_path.read_bytes()).hexdigest(),
        }

        self.config = self.write_config(counting_adapter)
        cfg = read_record(self.config)
        refusals_dir = self.tools.root / "driver-refusals"
        refusals_dir.mkdir(mode=0o700)
        alternate = self.tools.root / "alternate-LIVE_LINES.jsonl"
        alternate.touch()
        wrong_backend_ledger = self.tools.root / "wrong-backend-LIVE_LINES.jsonl"
        wrong_backend_ledger.touch()
        store_path = self.tools.root / "shared-t18.sqlite"
        identity = control.LaneIdentity("agent", "agent-1")
        binding = cli.TransportBinding(
            str(self.fx.endpoint), "sess-1", "core-1", identity, 2000, 65536, 65536,
        )
        add_fields = {"op": "add", "kind": "vm", "mode": "agent", "profile_id": "notepad-vm"}
        driver_counts = {"add": 0, "stop": 0}
        fenced_runs = set()
        fenced_lock = threading.Lock()
        driver_state = {"run_override": None, "live_lines_arg": None}
        hold_gates = {
            "t18-real-conc-add": (threading.Event(), threading.Event()),
            "t18-real-conc-stop": (threading.Event(), threading.Event()),
        }

        def persist_refusal_outcome(req_id, body):
            refusal_path = refusals_dir / f"{req_id}.json"
            write_record(refusal_path, body, replace=True)
            return control.Outcome(
                False,
                body["code"],
                evidence=({"path": str(refusal_path),
                           "sha256": hashlib.sha256(refusal_path.read_bytes()).hexdigest()},),
            )

        class RealQemuDeskTransport:
            def __init__(_self, *, component="agent"):
                _self.component = component

            def preview(_self, _route, request):
                return control._reply(request, control.digest(request), control.Outcome(False, "HOLD"))

            def execute(_self, route, request):
                self.assertEqual(route, "qemu-desk")
                req_id = request["request_id"]
                selector = request["args"]["op"]
                if req_id in hold_gates:
                    entered, release = hold_gates[req_id]
                    entered.set()
                    self.assertTrue(release.wait(timeout=10), f"timed out releasing {req_id}")
                if selector == "add":
                    driver_counts["add"] += 1
                    run_id = driver_state["run_override"] or hashlib.sha256(
                        f"qemu-desk-add:{req_id}".encode("utf-8")
                    ).hexdigest()[:32]
                    argv = ["--inside-owner", "--config", str(self.config), "--run-id", run_id, "--open"]
                    if driver_state["live_lines_arg"] is not None:
                        argv += ["--live-lines", str(driver_state["live_lines_arg"])]
                    out, err = io.StringIO(), io.StringIO()
                    with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                            redirect_stdout(out), redirect_stderr(err):
                        rc = driver.main(argv)
                    body = json.loads(out.getvalue())
                    if rc != 0:
                        return control._reply(request, control.digest(request),
                                              persist_refusal_outcome(req_id, body))
                    attempt = self.journal / f"desk-{run_id}"
                    with fenced_lock:
                        if run_id not in fenced_runs and body.get("launch") is not None:
                            claim = read_record(attempt / "claim.json")
                            self.assertFalse(self.fx.service.begin_desk_launch(claim, self.tools.peer))
                            self.assertEqual(read_record(attempt / "launch.json")["launch_receipt"]["schema"],
                                             "vp.desk_launch_receipt/v1")
                            fenced_runs.add(run_id)
                    grant_path = attempt / "grant.json"
                    grant = read_record(grant_path)
                    incarnation = f"inc-{grant['attempt_id']}"
                    surface_id = f"surf-{grant['slot_id']}"
                    if (attempt / "launch.json").exists():
                        launch_doc = read_record(attempt / "launch.json")
                        if isinstance(launch_doc.get("inventory"), dict) and isinstance(body.get("launch"), dict):
                            incarnation = launch_doc["inventory"]["incarnation"]
                            surface_id = body["launch"]["id"]
                    return control._reply(
                        request, control.digest(request),
                        control.Outcome(
                            True, "OK",
                            {"capsule_id": f"desk-{run_id}", "surface_id": surface_id, "incarnation": incarnation},
                            evidence=({"path": str(grant_path),
                                       "sha256": hashlib.sha256(grant_path.read_bytes()).hexdigest()},),
                        ),
                    )

                self.assertEqual(selector, "stop")
                driver_counts["stop"] += 1
                run_id = request["args"]["capsule_id"].removeprefix("desk-")
                argv = ["--inside-owner", "--config", str(self.config), "--run-id", run_id, "--stop"]
                if driver_state["live_lines_arg"] is not None:
                    argv += ["--live-lines", str(driver_state["live_lines_arg"])]
                out, err = io.StringIO(), io.StringIO()
                with patch.object(driver.time, "monotonic_ns", lambda: self.fx.now), \
                        redirect_stdout(out), redirect_stderr(err):
                    rc = driver.main(argv)
                body = json.loads(out.getvalue())
                if rc != 0:
                    return control._reply(request, control.digest(request),
                                          persist_refusal_outcome(req_id, body))
                rel_path = self.journal / f"desk-{run_id}" / "release.json"
                return control._reply(
                    request, control.digest(request),
                    control.Outcome(
                        True, "OK", {"removed_verified": True},
                        evidence=({"path": str(rel_path),
                                   "sha256": hashlib.sha256(rel_path.read_bytes()).hexdigest()},),
                    ),
                )

        def make_dispatcher(*, peer_component="agent"):
            reg = control.CapabilityRegistry()
            st = control.RequestStore(store_path)
            b = adapters_core.build_bindings(reg, RealQemuDeskTransport(component=peer_component))
            return control.Dispatcher(reg, st, pace_risk=lambda *_: True, lease_epoch=lambda *_: True, bindings=b)

        def call_cli(req_id, fields, *, peer_component="agent"):
            req = {"schema": control.REQUEST, "request_id": req_id, "op": "vp_capsule_call",
                   "context": {"caller": "agent", "agent_instance": "agent-1", "session_id": "sess-1"},
                   "args": fields, "dry_run": False}
            req_file = self.tools.root / f"{req_id}.json"
            req_file.write_bytes(control.canonical_bytes(req))
            argv = [
                "capsule", "--socket", binding.socket, "--session-id", binding.session_id,
                "--agent-instance", identity.agent_instance, "--core-instance", binding.core_instance,
                "--timeout-ms", str(binding.timeout_ms), "--max-line-bytes", str(binding.max_line_bytes),
                "--max-reply-bytes", str(binding.max_reply_bytes), "--json-arg", str(req_file),
            ]
            out, err = io.StringIO(), io.StringIO()
            rc = cli.run(argv, make_dispatcher(peer_component=peer_component), binding, stdout=out, stderr=err)
            return rc, json.loads(out.getvalue()), err.getvalue()

        def call_mcp(req_id, fields, *, peer_component="agent"):
            server = mcp.MCPServer(
                make_dispatcher(peer_component=peer_component), identity, transport_binding=binding,
            )
            rpc = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                "name": "vp_capsule_call", "arguments": dict(fields, request_id=req_id, dry_run=False),
            }}
            out = io.BytesIO()
            mcp.serve(server, io.BytesIO(control.canonical_bytes(rpc)), out)
            res = json.loads(out.getvalue())["result"]
            return res["isError"], json.loads(res["content"][0]["text"]), res

        def extract_refusal(reply):
            self.assertFalse(reply["ok"])
            self.assertEqual(len(reply["evidence"]), 1, f"refusal reply omitted evidence: {reply}")
            ev = reply["evidence"][0]
            raw = Path(ev["path"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), ev["sha256"])
            doc = read_record(Path(ev["path"]))
            self.assertEqual(doc["code"], reply["code"])
            self.assertIsInstance(doc["next_command"]["argv"], list)
            self.assertTrue(doc["next_command"]["argv"])
            return doc

        def extract_grant_tx(reply):
            grant_doc = read_record(Path(reply["evidence"][0]["path"]))
            return grant_doc["admission_request_id"]

        def extract_release_prior_ref(reply):
            rel_doc = read_record(Path(reply["evidence"][0]["path"]))
            return rel_doc["prior_admission_receipt_ref"]

        def receiver_counts():
            with self.fx.service.store.transaction() as (db, _):
                rows = [wire.decode(raw) for (raw,) in db.execute("SELECT record FROM attempts").fetchall()]
            res_count = len(rows)
            launch_count = sum(
                1 for item in rows if item.get("desk_launch") is not None or item.get("desk_dispatching")
            )
            spawns = len(spawn_log.read_text(encoding="utf-8").splitlines()) if spawn_log.exists() else 0
            return res_count, launch_count, spawns

        # In-memory negative control on RealQemuDeskTransport.execute: replies without refusal evidence fail
        # extract_refusal, while both add and stop preserve the driver refusal's next_command in Core reply evidence.
        with self.assertRaisesRegex(AssertionError, "omitted evidence"):
            extract_refusal({"ok": False, "code": "LIVE_LINES_MISMATCH", "evidence": []})
        for mem_op, mem_args in (("add", add_fields), ("stop", {"op": "stop", "capsule_id": "desk-" + ("c" * 32)})):
            mem_req = {
                "schema": control.REQUEST, "request_id": f"inmem-{mem_op}-refusal", "op": "vp_capsule_call",
                "context": {"caller": "agent", "agent_instance": "agent-1", "session_id": "sess-1"},
                "args": mem_args, "dry_run": False,
            }
            fake_driver_refusal = {
                "outcome": "refused", "run": "c" * 32, "code": "LIVE_LINES_MISMATCH",
                "reason": "Use the original LIVE_LINES ledger for this attempt.", "retry_after": None,
                "next_command": {
                    "argv": [sys.executable, "-B", str(Path(driver.__file__).resolve()),
                             "--config", str(self.config), "--run-id", "c" * 32,
                             "--open" if mem_op == "add" else "--stop", "--live-lines", str(self.ledger)],
                    "scope": "current_lane",
                },
            }
            with patch.object(driver, "main", side_effect=lambda _argv, _b=fake_driver_refusal: (
                sys.stdout.write(json.dumps(_b) + "\n"), 1,
            )[1]):
                mem_reply = RealQemuDeskTransport().execute("qemu-desk", mem_req)
            self.assertEqual(extract_refusal(mem_reply)["next_command"], fake_driver_refusal["next_command"])

        parent_pin = self.verified_parent_pin
        self.assertIsNotNone(parent_pin)
        self.assertEqual(parent_pin["verified_root"], str(self.pinned_tools_dir))
        pin_receipt_path = self.tools.root / "verified-tools-pin.json"
        self.assertFalse(pin_receipt_path.exists())

        # Negative controls before reporting verified-tools-pin.json:
        # (1) mismatched test_vp_fcbootl and (2) conflicting child import path must both fail closed.
        with tempfile.TemporaryDirectory(prefix="b5-prepin-ctrl-") as ctrl_tmp:
            ctrl_dir = Path(ctrl_tmp)
            bad_fcbootl_dir, _, _ = extract_pinned_tools_archive(ctrl_dir / "bad-fcbootl")
            (bad_fcbootl_dir / "tests" / "test_vp_fcbootl.py").write_bytes(
                (bad_fcbootl_dir / "tests" / "test_vp_fcbootl.py").read_bytes() + b"\n# mismatched-fcbootl\n"
            )
            bad_fcbootl_env = {
                k: v for k, v in os.environ.items()
                if k not in ("VP_B5_VERIFIED_TOOLS_DIR", "VP_B5_FRESH_DRIVER_PARENT")
            }
            bad_fcbootl_env["VP_B5_USE_AMBIENT_TOOLS_IMPORT"] = "1"
            bad_fcbootl_env["PYTHONPATH"] = os.pathsep.join([
                str(bad_fcbootl_dir),
                str(bad_fcbootl_dir / "tests"),
                str(Path(__file__).resolve().parent),
                str(Path(driver.__file__).resolve().parent),
                *_tools_extra_deps(),
            ])
            bad_fcbootl_res = subprocess.run(
                [
                    sys.executable, "-B", "-c",
                    "from pathlib import Path; import b5_desk_driver_integration as b5d; "
                    f"b5d.verify_loaded_tools_pin(allowed_root=Path({str(bad_fcbootl_dir)!r}))",
                ],
                cwd=str(ctrl_dir), env=bad_fcbootl_env, capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(bad_fcbootl_res.returncode, 0)
            self.assertIn("test_vp_fcbootl", bad_fcbootl_res.stderr)
            self.assertFalse(pin_receipt_path.exists())

            conflict_child_dir, _, _ = extract_pinned_tools_archive(ctrl_dir / "conflict-child")
            (conflict_child_dir / "tools" / "vp_fc_wire.py").write_bytes(
                (conflict_child_dir / "tools" / "vp_fc_wire.py").read_bytes() + b"\n# conflicting-child\n"
            )
            child_base_env = self.subprocess_env()
            c_parts = child_base_env["PYTHONPATH"].split(os.pathsep)
            conflict_child_env = dict(
                child_base_env,
                PYTHONPATH=os.pathsep.join([
                    c_parts[0], str(conflict_child_dir), str(conflict_child_dir / "tests"), *c_parts[1:],
                ]),
            )
            conflict_child_res = subprocess.run(
                [sys.executable, "-B", "-c", "from tools import vp_fc_wire; print('UNEXPECTED')"],
                env=conflict_child_env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(conflict_child_res.returncode, 97, conflict_child_res.stderr)
            self.assertFalse(pin_receipt_path.exists())

        child_probe_out = self.run_emitted_argv(
            [sys.executable, "-B", "-c", "import json; print(json.dumps({'child_pin_probe': 'verified'}))"],
            rc=0,
        )
        self.assertEqual(child_probe_out, {"child_pin_probe": "verified"})
        initial_child_rec = self._read_child_pin_records()[-1]
        self.assertEqual(initial_child_rec["modules"], parent_pin["modules"])
        self.assertEqual(initial_child_rec["resolved_modules"], parent_pin["resolved_modules"])
        self.assertEqual(initial_child_rec["schemas"], parent_pin["schemas"])
        self.assertEqual(initial_child_rec["signers"], parent_pin["signers"])

        def build_verified_tools_pin_doc():
            child_recs = self._read_child_pin_records()
            self.assertTrue(child_recs)
            for c_rec in child_recs:
                self._assert_child_pin_record(c_rec)
                self.assertEqual(c_rec["resolved_modules"], parent_pin["resolved_modules"])
            return {
                "commit": PINNED_TOOLS_COMMIT,
                "archive_sha256": self.pinned_tools_archive_sha256,
                "source": "pinned_archive_fresh_interpreters",
                "verified_root": str(self.pinned_tools_dir),
                "modules": parent_pin["modules"],
                "resolved_modules": parent_pin["resolved_modules"],
                "schemas": parent_pin["schemas"],
                "signers": parent_pin["signers"],
                "parent_interpreter": {
                    "pid": os.getpid(),
                    "fresh_before_import": not _TOOLS_PRELOADED_AT_IMPORT,
                    "verified_root": parent_pin["verified_root"],
                    "modules": parent_pin["modules"],
                    "resolved_modules": parent_pin["resolved_modules"],
                    "schemas": parent_pin["schemas"],
                    "signers": parent_pin["signers"],
                },
                "child_interpreter": {
                    "probe_pid": initial_child_rec["pid"],
                    "emitted_command_count": len(child_recs),
                    "emitted_command_pids": [r["pid"] for r in child_recs],
                    "fresh_before_import": all(r["fresh_before_import"] for r in child_recs),
                    "verified_root": initial_child_rec["verified_root"],
                    "modules": initial_child_rec["modules"],
                    "resolved_modules": initial_child_rec["resolved_modules"],
                    "schemas": initial_child_rec["schemas"],
                    "signers": initial_child_rec["signers"],
                },
            }

        write_record(pin_receipt_path, build_verified_tools_pin_doc())

        receiver_req_lock = threading.Lock()
        receiver_socket_requests = 0
        receiver_rpc_log = []

        def receiver_request_counts():
            with receiver_req_lock:
                return receiver_socket_requests, len(receiver_rpc_log)

        def assert_no_receiver_sends(fn):
            before = receiver_request_counts()
            result = fn()
            after = receiver_request_counts()
            self.assertEqual(
                after, before,
                f"unexpected Tools receiver request during provenance refusal/replay: {before} -> {after}",
            )
            return result

        with (self.tools.server() as tools_server,
              patch.object(preflight, "check_tools", self.check_tools),
              patch.object(preflight, "active_invocation", return_value=("a" * 32, 1))):
            orig_finish_request = tools_server.finish_request
            orig_service_execute = self.fx.service.execute

            def counting_finish_request(request_sock, client_address):
                nonlocal receiver_socket_requests
                with receiver_req_lock:
                    receiver_socket_requests += 1
                return orig_finish_request(request_sock, client_address)

            def counting_service_execute(method, body, peer, *args, **kwargs):
                with receiver_req_lock:
                    receiver_rpc_log.append((method, kwargs.get("transaction_id")))
                return orig_service_execute(method, body, peer, *args, **kwargs)

            self.enterContext(patch.object(tools_server, "finish_request", side_effect=counting_finish_request))
            self.enterContext(patch.object(self.fx.service, "execute", side_effect=counting_service_execute))
            self.publish_tools("READY")
            alternate.write_bytes(self.ledger.read_bytes())
            wrong_backend_ledger.write_bytes(self.ledger.read_bytes())
            tools_key, main_key, _ = driver.load_signers(cfg)
            real_request = driver.DeskCustody._request
            real_reserve = driver.DeskCustody.reserve

            # Part 0 (T02/T06): Composed real authority & custody refusals through BOTH CLI and MCP.
            # 0a. Remove launch fence -> TOOLS_DESK_AUTHORITY_UNAVAILABLE before reservation or spawn.
            res_0, att_0, sp_0 = receiver_counts()
            with patch.object(preflight, "LAUNCH_FENCE_REVISIONS", frozenset()):
                rc_nf_cli, body_nf_cli, err_nf_cli = call_cli("t02-real-nofence-cli", add_fields)
                err_nf_mcp, body_nf_mcp, meta_nf_mcp = call_mcp("t02-real-nofence-mcp", add_fields)
            self.assertEqual((rc_nf_cli, body_nf_cli["code"]), (3, "TOOLS_DESK_AUTHORITY_UNAVAILABLE"))
            self.assertEqual((err_nf_mcp, body_nf_mcp["code"]), (True, "TOOLS_DESK_AUTHORITY_UNAVAILABLE"))
            self.assertEqual(extract_refusal(body_nf_cli)["next_command"]["scope"], "after_required_evidence")
            self.assertEqual(extract_refusal(body_nf_mcp)["next_command"]["scope"], "after_required_evidence")
            control.validate_contract("vp.desk_refusal/v1", json.loads(err_nf_cli))
            control.validate_contract("vp.desk_refusal/v1", meta_nf_mcp["_meta"]["viewpoint/desk_refusal"])
            self.assertEqual(receiver_counts(), (res_0, att_0, sp_0))
            self.assertEqual(self.fx.total_charge(), 0)

            # 0b. Publish READY and flip to HOLD before grant -> DESK_ADMISSION_HELD without reservation or spawn.
            for flip_idx, (flip_lane, flip_req) in enumerate((("cli", "t02-real-flip-cli"), ("mcp", "t02-real-flip-mcp"))):
                if flip_idx > 0:
                    self.assertEqual(
                        tools_desk.transport.call(self.fx.endpoint, None, "desk-open",
                                                  {"reason": "re-arm ready"}, transaction_id=f"{flip_idx:032x}"),
                        {"outcome": "open", "changed": True},
                    )
                    self.publish_tools("READY")

                def flip_ready_to_hold_before_grant(custody_self, *args, _idx=flip_idx, **kwargs):
                    hold_rep = tools_desk.transport.call(
                        self.fx.endpoint, None, "desk-hold",
                        {"reason": "flip before grant"}, transaction_id=f"f{_idx:031x}",
                    )
                    self.assertEqual(hold_rep, {"outcome": "hold", "changed": True})
                    return real_reserve(custody_self, *args, **kwargs)

                with patch.object(driver.DeskCustody, "reserve", autospec=True,
                                  side_effect=flip_ready_to_hold_before_grant):
                    if flip_lane == "cli":
                        rc_fl, body_fl, err_fl = call_cli(flip_req, add_fields)
                        self.assertEqual((rc_fl, body_fl["code"]), (3, "DESK_ADMISSION_HELD"))
                        control.validate_contract("vp.desk_refusal/v1", json.loads(err_fl))
                    else:
                        err_fl_m, body_fl, meta_fl = call_mcp(flip_req, add_fields)
                        self.assertEqual((err_fl_m, body_fl["code"]), (True, "DESK_ADMISSION_HELD"))
                        control.validate_contract("vp.desk_refusal/v1", meta_fl["_meta"]["viewpoint/desk_refusal"])
                self.assertEqual(extract_refusal(body_fl)["reason"], "desk_admission_held")
                self.assertEqual(receiver_counts(), (res_0, att_0, sp_0))
                self.assertEqual(self.fx.total_charge(), 0)

            self.assertEqual(
                tools_desk.transport.call(self.fx.endpoint, None, "desk-open",
                                          {"reason": "restore ready"}, transaction_id="e" * 32),
                {"outcome": "open", "changed": True},
            )
            self.publish_tools("READY")

            # 0c. Inject expired grants at custody boundary -> GRANT_EXPIRED, reservations retired, 0 launch attempts.
            exp_cli_run = hashlib.sha256(b"qemu-desk-add:t02-real-expired-cli").hexdigest()[:32]
            exp_mcp_run = hashlib.sha256(b"qemu-desk-add:t02-real-expired-mcp").hexdigest()[:32]
            exp_grant_txs = {driver.transactions(exp_cli_run)["grant"], driver.transactions(exp_mcp_run)["grant"]}

            def expire_grant_at_custody_boundary(custody_self, op, body, transaction_id):
                reply = real_request(custody_self, op, body, transaction_id)
                if op == "grant" and transaction_id in exp_grant_txs:
                    self.fx.now = int(reply["expires_mono_ns"])
                    self.tools.headroom = replace(self.tools.headroom, sampled_mono_ns=self.fx.now)
                return reply

            with patch.object(driver.DeskCustody, "_request", autospec=True,
                              side_effect=expire_grant_at_custody_boundary):
                rc_ex_cli, body_ex_cli, _ = call_cli("t02-real-expired-cli", add_fields)
                err_ex_mcp, body_ex_mcp, _ = call_mcp("t02-real-expired-mcp", add_fields)
            self.assertEqual((rc_ex_cli, body_ex_cli["code"]), (3, "GRANT_EXPIRED"))
            self.assertEqual((err_ex_mcp, body_ex_mcp["code"]), (True, "GRANT_EXPIRED"))
            res_after_exp, att_after_exp, sp_after_exp = receiver_counts()
            self.assertEqual(res_after_exp, res_0 + 2)
            self.assertEqual((att_after_exp, sp_after_exp), (0, 0))
            self.assertEqual(self.fx.total_charge(), 0)
            for exp_ref in (extract_refusal(body_ex_cli), extract_refusal(body_ex_mcp)):
                retired_exp = self.run_emitted_argv(exp_ref["next_command"]["argv"], rc=0)
                self.assertEqual(retired_exp["release_basis"], "unclaimed_fenced")

            # 0d. Inject wrong-backend grants at custody boundary -> GRANT_INVALID, 0 new reservations, 0 launches.
            write_record(self.config, {**cfg, "live_lines": str(wrong_backend_ledger)}, replace=True)
            for wb_lane, wb_req in (("cli", "t02-real-wrong-backend-cli"), ("mcp", "t02-real-wrong-backend-mcp")):
                wrong_backend_ledger.write_bytes(alternate.read_bytes())
                wb_run = hashlib.sha256(f"qemu-desk-add:{wb_req}".encode("utf-8")).hexdigest()[:32]
                wb_tx = driver.transactions(wb_run)["grant"]
                signed_wb = wire.sign({
                    "schema": "vp.admission_grant/v1", "host_id": self.fx.config["host_id"], "boot_id": self.fx.boot,
                    "principal_id": driver.OWNER, "slot_id": f"slot-{wb_lane}", "lease_id": f"lease-{wb_lane}",
                    "epoch": 1, "attempt_id": f"attempt-{wb_lane}", "profile_sha256": self.tools.pin,
                    "backend": "firecracker", "admission_request_id": wb_tx,
                    "ram_reservation_bytes": self.tools.profile["resources"]["memory_max_bytes"],
                    "issued_mono_ns": str(self.fx.now), "expires_mono_ns": str(self.fx.now + 60_000_000_000),
                    "receipt_ref": {"id": f"same_user:wb-{wb_lane}", "sha256": "a" * 64},
                    "psi": {"mode": "enforce", "decision": "pass", "policy_sha256": "b" * 64,
                            "sampled_mono_ns": str(self.fx.now),
                            "metrics": {"memory_full_avg10_bps": 0, "cpu_some_avg10_bps": 0, "io_full_avg10_bps": 0}},
                    "priority_class": self.tools.profile["priority_class"],
                }, self.fx.keys["tools"], TOOLS_SIGNER)

                def inject_wrong_backend(custody_self, op, body, transaction_id, _tx=wb_tx, _g=signed_wb):
                    if op == "grant" and transaction_id == _tx:
                        return _g
                    return real_request(custody_self, op, body, transaction_id)

                with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=inject_wrong_backend):
                    if wb_lane == "cli":
                        rc_wb, body_wb, _ = call_cli(wb_req, add_fields)
                        self.assertEqual((rc_wb, body_wb["code"]), (3, "GRANT_INVALID"))
                    else:
                        err_wb, body_wb, _ = call_mcp(wb_req, add_fields)
                        self.assertEqual((err_wb, body_wb["code"]), (True, "GRANT_INVALID"))
                wb_ref = extract_refusal(body_wb)
                self.assertEqual((wb_ref["reason"], wb_ref["retry_after"], wb_ref["next_command"]["scope"]),
                                 ("grant_invalid", None, "current_lane"))
                self.assertEqual(receiver_counts(), (res_after_exp, 0, 0))
                self.assertEqual(self.fx.total_charge(), 0)
                (self.journal / "desk-tools.json").unlink(missing_ok=True)
            write_record(self.config, cfg, replace=True)

            # 0e. Wrong peer -> policy_denied before driver; changed payload -> REQUEST_ID_CONFLICT.
            adds_pre_peer = driver_counts["add"]
            rc_wp_cli, body_wp_cli, _ = call_cli("t02-real-wrong-peer-cli", add_fields, peer_component="ui")
            err_wp_mcp, body_wp_mcp, _ = call_mcp("t02-real-wrong-peer-mcp", add_fields, peer_component="ui")
            self.assertEqual((rc_wp_cli, body_wp_cli["code"]), (3, "policy_denied"))
            self.assertEqual((err_wp_mcp, body_wp_mcp["code"]), (True, "policy_denied"))
            self.assertEqual(driver_counts["add"], adds_pre_peer)
            self.assertEqual(receiver_counts(), (res_after_exp, 0, 0))

            rc_conf_cli, body_conf_cli, _ = call_cli(
                "t02-real-wrong-peer-cli", {"op": "stop", "capsule_id": "desk-" + ("0" * 32)}
            )
            err_conf_mcp, body_conf_mcp, _ = call_mcp(
                "t02-real-wrong-peer-mcp", {"op": "stop", "capsule_id": "desk-" + ("0" * 32)}
            )
            self.assertEqual((rc_conf_cli, body_conf_cli["code"]), (3, "REQUEST_ID_CONFLICT"))
            self.assertEqual((err_conf_mcp, body_conf_mcp["code"]), (True, "REQUEST_ID_CONFLICT"))

            # Part 1 (T15/T16): Receiver-witnessed alternate-ledger first replay, missing/ambiguous
            # provenance charge retention, and isolated charged attempts per refusal and entry point
            # proving unsettled -> settled transitions, grant/release receipt joins, and CLI/MCP convergence.
            probe_tx = "9" * 32
            child_send_probe = [
                sys.executable, "-B", "-c",
                "import json; from pathlib import Path; import b5_desk_driver as d; "
                f"cfg = d.read_record(Path({str(self.config)!r})); "
                "tk, mk, _ = d.load_signers(cfg); "
                "cust = d.DeskCustody(d.DeskContract(cfg['contract_root']), cfg['socket_path'], "
                "host_id=cfg['host_id'], tools_key=tk, main_key=mk, journal_root=Path(cfg['journal_root'])); "
                "code = None\n"
                "try:\n"
                f"    cust._request('desk-release', {{}}, {probe_tx!r})\n"
                "except d.DeskRefusal as err:\n"
                "    code = err.reply['code']\n"
                "print(json.dumps({'injected_child_send': True, 'code': code}))",
            ]
            probe_counts_before = receiver_request_counts()
            with patch.object(driver.DeskCustody, "_request", autospec=True, side_effect=real_request) as parent_send:
                with self.assertRaisesRegex(AssertionError, "unexpected Tools receiver request"):
                    assert_no_receiver_sends(lambda: self.run_emitted_argv(child_send_probe, rc=0))
                self.assertEqual(parent_send.call_count, 0)
            self.assertEqual(receiver_request_counts(), (probe_counts_before[0] + 1, probe_counts_before[1] + 1))
            self.assertEqual(receiver_rpc_log[-1], ("desk_release", probe_tx))

            def make_custody():
                return driver.DeskCustody(
                    driver.DeskContract(cfg["contract_root"]), cfg["socket_path"], host_id=cfg["host_id"],
                    tools_key=tools_key, main_key=main_key, journal_root=self.journal, clock=lambda: self.fx.now,
                )

            def verify_add_convergence(primary_lane, req_id, expected_run, expected_grant_tx):
                if primary_lane == "cli":
                    rc_add, settled_add, _ = call_cli(req_id, add_fields)
                    self.assertEqual(rc_add, 0, f"{settled_add}")
                    err_rep, replay_other, _ = call_mcp(req_id, add_fields)
                    self.assertFalse(err_rep)
                    rc_same, replay_same, _ = call_cli(req_id, add_fields)
                    self.assertEqual(rc_same, 0)
                else:
                    err_add, settled_add, _ = call_mcp(req_id, add_fields)
                    self.assertFalse(err_add, f"{settled_add}")
                    rc_rep, replay_other, _ = call_cli(req_id, add_fields)
                    self.assertEqual(rc_rep, 0)
                    err_same, replay_same, _ = call_mcp(req_id, add_fields)
                    self.assertFalse(err_same)
                self.assertEqual(settled_add, replay_other)
                self.assertEqual(settled_add, replay_same)
                self.assertEqual(settled_add["result"]["capsule_id"], f"desk-{expected_run}")
                self.assertEqual(extract_grant_tx(settled_add), expected_grant_tx)
                return settled_add

            def verify_stop_convergence(primary_lane, req_id, expected_run, expected_receipt_ref):
                stop_fields = {"op": "stop", "capsule_id": f"desk-{expected_run}"}
                if primary_lane == "cli":
                    rc_stop, settled_stop, _ = call_cli(req_id, stop_fields)
                    self.assertEqual(rc_stop, 0, f"{settled_stop}")
                    err_rep, replay_other, _ = call_mcp(req_id, stop_fields)
                    self.assertFalse(err_rep)
                    rc_same, replay_same, _ = call_cli(req_id, stop_fields)
                    self.assertEqual(rc_same, 0)
                else:
                    err_stop, settled_stop, _ = call_mcp(req_id, stop_fields)
                    self.assertFalse(err_stop, f"{settled_stop}")
                    rc_rep, replay_other, _ = call_cli(req_id, stop_fields)
                    self.assertEqual(rc_rep, 0)
                    err_same, replay_same, _ = call_mcp(req_id, stop_fields)
                    self.assertFalse(err_same)
                self.assertEqual(settled_stop, replay_other)
                self.assertEqual(settled_stop, replay_same)
                self.assertEqual(settled_stop["result"], {"removed_verified": True})
                self.assertEqual(extract_release_prior_ref(settled_stop), expected_receipt_ref)
                self.assertEqual(self.fx.total_charge(), 0)
                return settled_stop

            # Part 1a: Isolated charged attempts for each --replay refusal (CLI unmapped, MCP unmapped,
            # alternate-ledger first replay, wrong-run DESK_TRANSACTION_MISMATCH) plus CLI/MCP entry-point settlement.
            for replay_tag, prov_run, primary_lane, replay_source in (
                ("cli_unmapped", "40" * 16, "cli", "entry_unmapped"),
                ("mcp_unmapped", "41" * 16, "mcp", "entry_unmapped"),
                ("alt_ledger_replay", "42" * 16, "cli", "first_alt"),
                ("tx_mismatch_replay", "43" * 16, "mcp", "wrong_run"),
                ("cli_entry", "44" * 16, "cli", "entry_unmapped"),
                ("mcp_entry", "45" * 16, "mcp", "entry_unmapped"),
            ):
                prov_tx = driver.transactions(prov_run)
                custody = make_custody()
                prov_grant = custody.reserve(self.tools.profile, self.tools.pin, prov_tx["grant"])
                orig_charge = self.fx.total_charge()
                self.assertEqual(orig_charge, prov_grant["ram_reservation_bytes"] // 1024)
                self.assertGreater(orig_charge, 0)

                write_record(self.config, {k: v for k, v in cfg.items()
                                           if k not in ("live_lines", "legacy_live_lines")}, replace=True)
                driver_state["run_override"] = prov_run
                driver_state["live_lines_arg"] = alternate

                def trigger_unmapped(_lane=primary_lane, _tag=replay_tag):
                    if _lane == "cli":
                        rc_u, body_u, _ = call_cli(f"prov-{_tag}-unmapped", add_fields)
                        self.assertEqual((rc_u, body_u["code"]), (3, "LIVE_LINES_REQUIRED"))
                    else:
                        err_u, body_u, _ = call_mcp(f"prov-{_tag}-unmapped", add_fields)
                        self.assertEqual((err_u, body_u["code"]), (True, "LIVE_LINES_REQUIRED"))
                    return extract_refusal(body_u)

                unmapped_ref = assert_no_receiver_sends(trigger_unmapped)
                self.assertIn("--replay", unmapped_ref["next_command"]["argv"])
                self.assertEqual(self.fx.total_charge(), orig_charge)
                driver_state["live_lines_arg"] = None

                prov_attempt = driver.prepare_attempt(self.journal, prov_run)
                write_record(prov_attempt / "grant.json", prov_grant)

                # First alternate-ledger replay via complete emitted command: receiver counts 0 sends,
                # no live-lines.json pin is written, and original charge is retained.
                first_alt = assert_no_receiver_sends(
                    lambda _ref=unmapped_ref: self.run_emitted_argv(
                        [*_ref["next_command"]["argv"], "--live-lines", str(alternate)], rc=1,
                    )
                )
                self.assertEqual(first_alt["code"], "LIVE_LINES_REQUIRED")
                self.assertFalse((prov_attempt / "live-lines.json").exists())
                self.assertEqual(self.fx.total_charge(), orig_charge)

                if replay_source == "wrong_run":
                    ambig_run = "6" * 32
                    ambig_dup = driver.prepare_attempt(self.journal, "8" * 32)
                    write_record(ambig_dup / "attempt.json", {
                        "run": "8" * 32,
                        "transactions": {**driver.transactions("8" * 32), "grant": prov_tx["grant"]},
                    })
                    try:
                        ambig_ref = assert_no_receiver_sends(
                            lambda: self.invoke(
                                ["--inside-owner", "--config", str(self.config), "--run-id", ambig_run,
                                 "--replay", "--desk-transaction", prov_tx["grant"]], rc=1,
                            )
                        )
                        self.assertEqual((ambig_ref["code"], ambig_ref["next_command"]["scope"]),
                                         ("DESK_TRANSACTION_MISMATCH", "after_required_evidence"))
                        self.assertEqual(self.fx.total_charge(), orig_charge)
                    finally:
                        (ambig_dup / "attempt.json").unlink(missing_ok=True)
                        ambig_dup.rmdir()
                    chosen_replay_ref = assert_no_receiver_sends(
                        lambda: self.invoke(
                            ["--inside-owner", "--config", str(self.config), "--run-id", ambig_run,
                             "--replay", "--desk-transaction", prov_tx["grant"]], rc=1,
                        )
                    )
                    self.assertEqual(chosen_replay_ref["code"], "DESK_TRANSACTION_MISMATCH")
                    self.assertEqual(self.fx.total_charge(), orig_charge)
                elif replay_source == "first_alt":
                    chosen_replay_ref = first_alt
                else:
                    chosen_replay_ref = unmapped_ref

                driver.record_start(driver.Ledger(self.ledger, prov_run), prov_grant)
                write_record(self.config, {k: v for k, v in cfg.items() if k != "legacy_live_lines"}, replace=True)
                self.assertFalse((prov_attempt / "live-lines.json").exists())
                self.assertFalse((prov_attempt / "terminal-open.json").exists())
                replayed_grant = self.run_emitted_argv(chosen_replay_ref["next_command"]["argv"], rc=0)
                self.assertEqual(replayed_grant["admission_request_id"], prov_tx["grant"])
                self.assertEqual(replayed_grant["receipt_ref"], prov_grant["receipt_ref"])
                self.assertEqual(read_record(prov_attempt / "live-lines.json")["path"], str(self.ledger))
                self.assertFalse((prov_attempt / "terminal-open.json").exists())

                verify_add_convergence(primary_lane, f"prov-{replay_tag}-settle-add", prov_run, prov_tx["grant"])
                self.assertTrue((prov_attempt / "terminal-open.json").exists())
                self.assertFalse((prov_attempt / "release.json").exists())
                self.assertFalse((prov_attempt / "terminal-stop.json").exists())
                self.assertEqual(self.fx.total_charge(), orig_charge)

                verify_stop_convergence(
                    primary_lane, f"prov-{replay_tag}-settle-stop", prov_run, prov_grant["receipt_ref"],
                )
                self.assertTrue((prov_attempt / "release.json").exists())
                self.assertTrue((prov_attempt / "terminal-stop.json").exists())
                driver_state["run_override"] = None

            # Part 1b: Each refusal (LIVE_LINES_REQUIRED, DESK_TRANSACTION_MISMATCH, LIVE_LINES_MISMATCH)
            # and each entry point (CLI, MCP) gets its own independent charged attempt for the FIRST execution
            # of its emitted --open and --stop next_command.argv before any terminal cache exists.
            for case_idx, (entry_lane, refusal_code) in enumerate((
                ("cli", "LIVE_LINES_REQUIRED"),
                ("mcp", "LIVE_LINES_REQUIRED"),
                ("cli", "DESK_TRANSACTION_MISMATCH"),
                ("mcp", "DESK_TRANSACTION_MISMATCH"),
                ("cli", "LIVE_LINES_MISMATCH"),
                ("mcp", "LIVE_LINES_MISMATCH"),
            )):
                prov_run = f"5{case_idx}" + ("0" * 30)
                case_slug = f"{entry_lane}-{refusal_code.lower()}"
                prov_tx = driver.transactions(prov_run)
                custody = make_custody()
                prov_grant = custody.reserve(self.tools.profile, self.tools.pin, prov_tx["grant"])
                orig_charge = self.fx.total_charge()
                self.assertEqual(orig_charge, prov_grant["ram_reservation_bytes"] // 1024)
                self.assertGreater(orig_charge, 0)

                prov_attempt = driver.prepare_attempt(self.journal, prov_run)
                write_record(prov_attempt / "grant.json", prov_grant)
                driver_state["run_override"] = prov_run

                def stage_refusal_condition(_code=refusal_code, _run=prov_run, _tx=prov_tx, _grant=prov_grant,
                                            _attempt=prov_attempt, *, is_stop=False):
                    if _code == "LIVE_LINES_REQUIRED":
                        write_record(self.config, {k: v for k, v in cfg.items()
                                                   if k not in ("live_lines", "legacy_live_lines")}, replace=True)
                        driver_state["live_lines_arg"] = None
                    elif _code == "DESK_TRANSACTION_MISMATCH":
                        write_record(self.config, {k: v for k, v in cfg.items()
                                                   if k not in ("live_lines", "legacy_live_lines")}, replace=True)
                        driver_state["live_lines_arg"] = None
                        lstat_info = self.ledger.lstat()
                        write_record(_attempt / "attempt.json", {
                            "run": _run,
                            "transactions": _tx,
                            "owner_sha256": driver.owner_identity(cfg),
                            "ledger": {
                                "path": str(self.ledger),
                                "device": str(lstat_info.st_dev),
                                "inode": str(lstat_info.st_ino),
                            },
                        }, replace=True)
                    else:
                        if not is_stop:
                            driver.record_start(driver.Ledger(self.ledger, _run), _grant)
                        write_record(self.config, {k: v for k, v in cfg.items() if k != "legacy_live_lines"},
                                     replace=True)
                        driver_state["live_lines_arg"] = alternate

                def restore_authentic_provenance(_code=refusal_code, _run=prov_run, _grant=prov_grant,
                                                 _attempt=prov_attempt, *, is_stop=False):
                    (_attempt / "attempt.json").unlink(missing_ok=True)
                    if not is_stop and _code != "LIVE_LINES_MISMATCH":
                        driver.record_start(driver.Ledger(self.ledger, _run), _grant)
                    write_record(self.config, {k: v for k, v in cfg.items() if k != "legacy_live_lines"}, replace=True)
                    driver_state["live_lines_arg"] = None

                # 1b-open: Trigger unsettled add refusal on entry_lane, restore provenance, run emitted --open FIRST.
                stage_refusal_condition(is_stop=False)
                try:
                    def invoke_add_refusal(_lane=entry_lane, _slug=case_slug, _code=refusal_code):
                        if _lane == "cli":
                            rc_r, body_r, _ = call_cli(f"prov-{_slug}-add-refusal", add_fields)
                            self.assertEqual((rc_r, body_r["code"]), (3, _code))
                        else:
                            err_r, body_r, _ = call_mcp(f"prov-{_slug}-add-refusal", add_fields)
                            self.assertEqual((err_r, body_r["code"]), (True, _code))
                        return extract_refusal(body_r)

                    add_ref = assert_no_receiver_sends(invoke_add_refusal)
                    self.assertFalse((prov_attempt / "live-lines.json").exists())
                    self.assertFalse((prov_attempt / "terminal-open.json").exists())
                    self.assertFalse((prov_attempt / "claim.json").exists())
                    self.assertEqual(self.fx.total_charge(), orig_charge)
                finally:
                    restore_authentic_provenance(is_stop=False)

                self.assertFalse((prov_attempt / "terminal-open.json").exists())
                self.assertFalse((prov_attempt / "claim.json").exists())
                self.assertEqual(self.fx.total_charge(), orig_charge)
                emitted_open = self.run_emitted_argv(add_ref["next_command"]["argv"], rc=0)
                self.assertEqual(emitted_open["outcome"], "opened")
                self.assertTrue((prov_attempt / "terminal-open.json").exists())
                self.assertTrue((prov_attempt / "claim.json").exists())
                self.assertEqual(read_record(prov_attempt / "grant.json")["admission_request_id"], prov_tx["grant"])
                self.assertEqual(read_record(prov_attempt / "grant.json")["receipt_ref"], prov_grant["receipt_ref"])
                self.assertEqual(
                    read_record(prov_attempt / "create.json")["grant"]["admission_request_id"], prov_tx["grant"],
                )
                self.assertEqual(read_record(prov_attempt / "claim.json")["attempt_id"], prov_grant["attempt_id"])

                verify_add_convergence(entry_lane, f"prov-{case_slug}-settle-add", prov_run, prov_tx["grant"])

                # 1b-stop: Desk is live & charged without terminal-stop.json or release.json; trigger stop refusal
                # on entry_lane, restore provenance, and run emitted --stop FIRST.
                self.assertFalse((prov_attempt / "live-lines.json").exists())
                self.assertFalse((prov_attempt / "release.json").exists())
                self.assertFalse((prov_attempt / "terminal-stop.json").exists())
                self.assertEqual(self.fx.total_charge(), orig_charge)

                stage_refusal_condition(is_stop=True)
                try:
                    def invoke_stop_refusal(_lane=entry_lane, _slug=case_slug, _code=refusal_code, _run=prov_run):
                        stop_args = {"op": "stop", "capsule_id": f"desk-{_run}"}
                        if _lane == "cli":
                            rc_sr, body_sr, _ = call_cli(f"prov-{_slug}-stop-refusal", stop_args)
                            self.assertEqual((rc_sr, body_sr["code"]), (3, _code))
                        else:
                            err_sr, body_sr, _ = call_mcp(f"prov-{_slug}-stop-refusal", stop_args)
                            self.assertEqual((err_sr, body_sr["code"]), (True, _code))
                        return extract_refusal(body_sr)

                    stop_ref = assert_no_receiver_sends(invoke_stop_refusal)
                    self.assertFalse((prov_attempt / "release.json").exists())
                    self.assertFalse((prov_attempt / "terminal-stop.json").exists())
                    self.assertEqual(self.fx.total_charge(), orig_charge)
                finally:
                    restore_authentic_provenance(is_stop=True)

                self.assertFalse((prov_attempt / "release.json").exists())
                self.assertFalse((prov_attempt / "terminal-stop.json").exists())
                self.assertEqual(self.fx.total_charge(), orig_charge)
                emitted_stop = self.run_emitted_argv(stop_ref["next_command"]["argv"], rc=0)
                self.assertEqual((emitted_stop["outcome"], emitted_stop["release_basis"]), ("stopped", "reaped"))
                self.assertTrue((prov_attempt / "release.json").exists())
                self.assertTrue((prov_attempt / "terminal-stop.json").exists())
                self.assertEqual(read_record(prov_attempt / "grant.json")["admission_request_id"], prov_tx["grant"])
                self.assertEqual(
                    read_record(prov_attempt / "release.json")["prior_admission_receipt_ref"],
                    prov_grant["receipt_ref"],
                )
                self.assertEqual(self.fx.total_charge(), 0)

                verify_stop_convergence(
                    entry_lane, f"prov-{case_slug}-settle-stop", prov_run, prov_grant["receipt_ref"],
                )
                driver_state["run_override"] = None

            # Part 2 (T02/T06): Overlapping CLI and MCP requests for BOTH add and stop against real b5_desk_driver.
            adds_before, stops_before = driver_counts["add"], driver_counts["stop"]
            res_pre_conc, att_pre_conc, sp_pre_conc = receiver_counts()
            add_ent, add_rel = hold_gates["t18-real-conc-add"]
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_cli_add = pool.submit(call_cli, "t18-real-conc-add", add_fields)
                self.assertTrue(add_ent.wait(timeout=5))
                f_mcp_add = pool.submit(call_mcp, "t18-real-conc-add", add_fields)
                _, mcp_conc_add, _ = f_mcp_add.result(timeout=15)
                add_rel.set()
                _, cli_conc_add, _ = f_cli_add.result(timeout=15)

            self.assertEqual((driver_counts["add"] - adds_before, driver_counts["stop"] - stops_before), (1, 0))
            self.assertEqual(receiver_counts(), (res_pre_conc + 1, att_pre_conc + 1, sp_pre_conc + 1))
            conc_run = hashlib.sha256(b"qemu-desk-add:t18-real-conc-add").hexdigest()[:32]
            conc_expected_tx = driver.transactions(conc_run)["grant"]
            expected_add = cli_conc_add if cli_conc_add["ok"] else mcp_conc_add
            for body in (cli_conc_add, mcp_conc_add):
                if body["ok"]:
                    self.assertEqual(body, expected_add)
                    self.assertEqual(extract_grant_tx(body), conc_expected_tx)
                else:
                    self.assertEqual(body["code"], "UNCERTAIN_OUTCOME")
            self.assertEqual(call_cli("t18-real-conc-add", add_fields)[1], expected_add)
            self.assertEqual(call_mcp("t18-real-conc-add", add_fields)[1], expected_add)

            conc_stop_args = {"op": "stop", "capsule_id": expected_add["result"]["capsule_id"]}
            stop_ent, stop_rel = hold_gates["t18-real-conc-stop"]
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_mcp_stop = pool.submit(call_mcp, "t18-real-conc-stop", conc_stop_args)
                self.assertTrue(stop_ent.wait(timeout=5))
                f_cli_stop = pool.submit(call_cli, "t18-real-conc-stop", conc_stop_args)
                _, cli_conc_stop, _ = f_cli_stop.result(timeout=15)
                stop_rel.set()
                _, mcp_conc_stop, _ = f_mcp_stop.result(timeout=15)

            self.assertEqual((driver_counts["add"] - adds_before, driver_counts["stop"] - stops_before), (1, 1))
            conc_grant_doc = read_record(self.journal / f"desk-{conc_run}" / "grant.json")
            expected_stop = mcp_conc_stop if mcp_conc_stop["ok"] else cli_conc_stop
            for body in (cli_conc_stop, mcp_conc_stop):
                if body["ok"]:
                    self.assertEqual(body, expected_stop)
                    self.assertEqual(extract_release_prior_ref(body), conc_grant_doc["receipt_ref"])
                else:
                    self.assertEqual(body["code"], "UNCERTAIN_OUTCOME")
            self.assertEqual(call_cli("t18-real-conc-stop", conc_stop_args)[1], expected_stop)
            self.assertEqual(call_mcp("t18-real-conc-stop", conc_stop_args)[1], expected_stop)
            self.assertEqual((driver_counts["add"] - adds_before, driver_counts["stop"] - stops_before), (1, 1))
            self.assertEqual(self.fx.total_charge(), 0)

            final_pin_doc = build_verified_tools_pin_doc()
            write_record(pin_receipt_path, final_pin_doc, replace=True)
            if os.environ.get("VP_B5_DRIVER_PIN_RECEIPT_OUT"):
                write_record(Path(os.environ["VP_B5_DRIVER_PIN_RECEIPT_OUT"]), final_pin_doc, replace=True)


if __name__ == "__main__":
    unittest.main()
