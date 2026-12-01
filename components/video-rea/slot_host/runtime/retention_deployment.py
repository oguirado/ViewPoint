# SPDX-License-Identifier: AGPL-3.0-only
"""Trusted host composition for the Tools local-open deployment."""

import builtins
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, replace
from functools import partial
from hashlib import sha256
import importlib
from importlib.abc import Loader, MetaPathFinder
from importlib.util import resolve_name, spec_from_loader
import json
import os
from pathlib import Path
import re
import stat
import sys
from threading import RLock, local
from types import ModuleType

from ..retention_fixture.run import FixtureHold, _manifest, _MANIFEST_SHA256, _open_directory
from . import evidence_projection as projection
from .retention import RetentionClients, RetentionIdentity


_PACKAGE = "retention_service"
_FIXTURES = "tests.retention_store"
_SERVER = "retention_service.server.__main__"
_FIXTURE_WITNESS = "retention_service.server.test_e2e"
_MISSING = object()
_IMPORT_LOCK = RLock()
_importer = None


def _under(name, root):
    return name == root or name.startswith(root + ".")


def _tools_module(name):
    return _under(name, _PACKAGE) or _under(name, _FIXTURES)


def _fixture_only(name):
    return any(part == "tests" or part.startswith("test_") for part in name.split("."))


def tools_source():
    directory = os.environ.get("REA_RETENTION_SRC")
    if not directory:
        raise OSError("owner-pending: T01 (REA_RETENTION_SRC is unset)")
    path = Path(directory)
    if path.anchor != "/" or str(path) != directory or ".." in path.parts:
        raise ValueError("REA_RETENTION_SRC must be a canonical absolute directory")
    return path


@dataclass(frozen=True)
class _Source:
    root: Path
    binding: str
    files: dict
    directories: frozenset
    tools_revision: str


@dataclass(frozen=True)
class _Import:
    source: _Source
    fixture: bool
    modules: list


def _snapshot():
    """Capture the verified revision and file bytes from the same pinned manifest."""
    root = tools_source()
    files, directories = {}, set()
    identity = sha256(os.fsencode(root) + b"\0" + _MANIFEST_SHA256.encode("ascii"))
    uid = os.geteuid()

    def check(info, expected_type, mode, path):
        if (stat.S_IFMT(info.st_mode), stat.S_IMODE(info.st_mode), info.st_uid) != (expected_type, mode, uid):
            raise ValueError(f"Tools source member is not owner-controlled and read-only: {path}")
        identity.update(os.fsencode(path.relative_to(root)) + b"\0")
        identity.update(f"{info.st_dev}:{info.st_ino}\n".encode("ascii"))

    try:
        manifest = _manifest()
        with ExitStack() as opened:
            parent = None
            for path in (*reversed(root.parents), root):
                fd = opened.enter_context(_open_directory(path.name if parent is not None else path,
                                                          parent_fd=parent))
                info = os.fstat(fd)
                if path != root and (info.st_uid not in {0, uid}
                                     or info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX):
                    raise ValueError(f"Tools source has an unprotected ancestor: {path}")
                parent = fd
            check(info, stat.S_IFDIR, 0o500, root)
            handles = {Path("."): fd}
            expected = {Path("."): set()}
            for entry in manifest["entries"]:
                relative = Path(entry["path"])
                path = root / relative
                parent = handles[relative.parent]
                expected[relative.parent].add(relative.name)
                if entry["type"] == "directory":
                    fd = opened.enter_context(_open_directory(relative.name, parent_fd=parent))
                    check(os.fstat(fd), stat.S_IFDIR, 0o500, path)
                    handles[relative] = fd
                    expected[relative] = set()
                    directories.add(relative)
                    continue
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(relative.name, flags, dir_fd=parent), "rb") as stream:
                    info = os.fstat(stream.fileno())
                    check(info, stat.S_IFREG, 0o400, path)
                    if info.st_size != entry["bytes"]:
                        raise ValueError(f"Tools source member size differs: {path}")
                    data = stream.read(entry["bytes"] + 1)
                if sha256(data).hexdigest() != entry["sha256"]:
                    raise ValueError(f"Tools source member digest differs: {path}")
                files[relative] = data
            for relative, fd in handles.items():
                if set(os.listdir(fd)) != expected[relative]:
                    raise ValueError(f"Tools source member inventory differs: {root / relative}")
    except (OSError, FixtureHold) as error:
        raise ValueError(f"cannot authenticate Tools source {root}: {error}") from error
    return _Source(root, identity.hexdigest(), files, frozenset(directories), manifest["tools_revision"])


def verified_tools_source(expected=None):
    source = _snapshot()
    if ((expected is not None and source.binding != expected)
            or (_importer is not None and source.binding != _importer.binding)):
        raise ValueError("REA_RETENTION_SRC differs from the bound Tools source")
    if _importer is not None:
        _importer.check_cache()
    return source


class _PinnedLoader(Loader):
    def __init__(self, importer, source, path, body):
        self.importer = importer
        self.source = source
        self.path = path
        self.body = body

    def create_module(self, spec):
        # Publish provenance before importlib exposes the module in sys.modules.
        module = ModuleType(spec.name)
        self.importer.register(spec.name, module)
        return module

    def exec_module(self, module):
        name = module.__spec__.name
        source, self.source = self.source, None
        try:
            with self.importer.transaction(_fixture_only(name), source=source):
                if self.body is not None:
                    module.__builtins__ = dict(vars(builtins), __import__=partial(self.importer.statement, name))
                    exec(compile(self.body, str(self.path), "exec", dont_inherit=True), vars(module))
        except BaseException:
            if self.importer.loaded.get(name) is module:
                self.importer.loaded.pop(name)
            raise


class _ToolsImporter(MetaPathFinder):
    def __init__(self, source):
        self.binding = source.binding
        self.loaded = {}
        self.active = local()

    def check_cache(self):
        for name, module in sys.modules.copy().items():
            managed = _tools_module(name) or name == "tests" and name in self.loaded
            if managed and self.loaded.get(name, _MISSING) is not module:
                raise ValueError(f"foreign cached Tools module: {name}")

    def check_target(self, name, fixture):
        if not fixture and _fixture_only(name):
            raise ModuleNotFoundError(f"{name} is a fixture-only Tools module", name=name)
        parent_name, _, child = name.rpartition(".")
        if parent_name:
            self.check_target(parent_name, fixture)
        parent = sys.modules.get(parent_name)
        if parent is not None:
            value = vars(parent).get(child, _MISSING)
            if (value is not _MISSING and (name in self.loaded or isinstance(value, ModuleType))
                    and value is not self.loaded.get(name)):
                raise ValueError(f"foreign Tools package binding: {name}")

    def register(self, name, module):
        context = getattr(self.active, "context", None)
        if context is not None:
            parent, _, child = name.rpartition(".")
            namespace = vars(sys.modules[parent]) if parent in sys.modules else {}
            context.modules.append((name, module, self.loaded.get(name, _MISSING),
                                    sys.modules.get(name, _MISSING), namespace, child,
                                    namespace.get(child, _MISSING)))
        self.loaded[name] = module

    @contextmanager
    def transaction(self, fixture, *, source=None):
        previous = getattr(self.active, "context", None)
        # The finder already holds a Python module lock when it supplies a
        # snapshot to a direct load. Its initializer must avoid taking the host lock.
        lock = _IMPORT_LOCK if previous is None and source is None else nullcontext()
        with lock, self.import_state(fixture, previous, source):
            yield

    @contextmanager
    def import_state(self, fixture, previous, source):
        if previous is None:
            source = source if source is not None else verified_tools_source(self.binding)
            modules = []
        else:
            source, modules = previous.source, previous.modules
        checkpoint = len(modules)
        self.active.context = _Import(source, fixture, modules)
        try:
            yield
        except BaseException:
            for name, module, registered, cached, namespace, child, attribute in reversed(modules[checkpoint:]):
                if registered is _MISSING:
                    self.loaded.pop(name, None)
                else:
                    self.loaded[name] = registered
                if sys.modules.get(name) is module:
                    if cached is _MISSING:
                        sys.modules.pop(name)
                    else:
                        sys.modules[name] = cached
                if namespace.get(child) is module:
                    if attribute is _MISSING:
                        namespace.pop(child)
                    else:
                        namespace[child] = attribute
            del modules[checkpoint:]
            raise
        finally:
            if previous is None:
                del self.active.context
            else:
                self.active.context = previous

    def statement(self, caller, name, globals=None, locals=None, fromlist=(), level=0):
        fullname = resolve_name("." * level + name, globals["__package__"]) if level else name
        if not (_tools_module(fullname) or fullname == "tests"):
            module = builtins.__import__(name, globals, locals, fromlist, level)
            if module is importlib:
                module = ModuleType("importlib")
                module.__getattr__ = lambda attribute: getattr(importlib, attribute)
                module.import_module = partial(self.dynamic_import, caller)
            return module

        fixture = _fixture_only(caller)
        # A from-list can retrieve an already attached child without invoking the finder.
        # The shared tests parent is only an import root for the admitted fixture subtree.
        if fullname == "tests" and fromlist and not fixture:
            for child in fromlist:
                if child == "retention_store" or child == "*":
                    self.check_target(_FIXTURES, fixture)
        with self.transaction(fixture):
            self.check_cache()
            self.check_target(fullname, fixture)
            if fromlist:
                package = importlib.import_module(fullname)
                for child in fromlist:
                    if child == "*":
                        exports = getattr(package, "__all__", None)
                        if exports is None:
                            exports = (key for key, value in vars(package).items()
                                       if not key.startswith("_") and isinstance(value, ModuleType))
                    else:
                        exports = (child,)
                    for export in exports:
                        self.check_target(f"{fullname}.{export}", fixture)
            return builtins.__import__(name, globals, locals, fromlist, level)

    def dynamic_import(self, caller, name, package=None):
        fullname = resolve_name(name, package)
        if not (_tools_module(fullname) or fullname == "tests"):
            return importlib.import_module(name, package)
        fixture = _fixture_only(caller) or (
            caller == _SERVER and fullname == _FIXTURE_WITNESS and getattr(self.active, "fixture_witness", False)
        )
        return self.import_module(fullname, fixture)

    def import_module(self, name, fixture, *, source=None):
        with self.transaction(fixture, source=source):
            self.check_cache()
            self.check_target(name, fixture)
            # Refuse an absent target before importlib can initialize its parents.
            self.find_spec(name)
            return importlib.import_module(name)

    def find_spec(self, fullname, path=None, target=None):
        context = getattr(self.active, "context", None)
        fixture = context is not None and context.fixture
        if not (_tools_module(fullname) or (fixture and fullname == "tests")):
            return None
        if context is None and _importer is not self:
            raise ModuleNotFoundError(f"{fullname} has no bound Tools source", name=fullname)
        if target is not None:
            raise ImportError(f"cannot reload authenticated Tools module {fullname}")
        self.check_target(fullname, fixture)
        # Within one import transaction every initializer uses the same captured
        # bytes. A later import reopens the tree before executing any new code.
        source = context.source if context is not None else verified_tools_source(self.binding)
        relative = Path(*fullname.split("."))
        package = relative in source.directories
        file = relative / "__init__.py" if package else relative.with_suffix(".py")
        body = source.files.get(file)
        if body is None and not package:
            raise ModuleNotFoundError(f"{fullname} is absent from the pinned Tools source", name=fullname)
        location = source.root / (file if body is not None else relative)
        loader = _PinnedLoader(self, source if context is None else None, location, body)
        spec = spec_from_loader(fullname, loader, origin=str(location), is_package=package)
        spec.has_location = body is not None
        if package:
            spec.submodule_search_locations[:] = [str(source.root / relative)]
        return spec


def _import_tools(module_name, *, fixture=False, expected=None):
    global _importer
    if not _under(module_name, _PACKAGE) or not all(part.isidentifier() for part in module_name.split(".")):
        raise ValueError("expected a Tools retention module")
    with _IMPORT_LOCK:
        source = verified_tools_source(expected)
        importer = _importer
        if importer is None:
            importer = _ToolsImporter(source)
            sys.meta_path.insert(0, importer)
        try:
            module = importer.import_module(module_name, fixture, source=source)
        except BaseException:
            if _importer is None:
                sys.meta_path.remove(importer)
            raise
        _importer = importer
        return module


def import_tools(module_name):
    """Load runtime Tools code using the admitted staged source."""
    return _import_tools(module_name)


def import_tools_fixture(module_name):
    """Allow Tools test dependencies for explicit offline test callers."""
    return _import_tools(module_name, fixture=True)


@contextmanager
def tools_fixture_witness():
    """Allow the authenticated server to open the named offline witness."""
    _import_tools(_FIXTURE_WITNESS, fixture=True)
    active = _importer.active
    previous = getattr(active, "fixture_witness", False)
    active.fixture_witness = True
    try:
        yield
    finally:
        active.fixture_witness = previous


_SERVER_BOOTSTRAP = """
import site
import sys

root, binding, witness, *args = sys.argv[1:]
sys.path[:0] = [root, site.getusersitepackages(), *site.getsitepackages()]
from slot_host.runtime.retention_deployment import _import_tools, tools_fixture_witness
server = _import_tools('retention_service.server.__main__', expected=binding)
if witness:
    with tools_fixture_witness():
        raise SystemExit(server.main(args))
raise SystemExit(server.main(args))
"""


def tools_server_command(*args, fixture_witness=False):
    """Require a fresh child to authenticate the source bound in its parent."""
    if _importer is None:
        raise ValueError("the parent has no bound Tools source")
    source = verified_tools_source()
    witness = "fixture-witness" if fixture_witness else ""
    return (sys.executable, "-I", "-B", "-S", "-c", _SERVER_BOOTSTRAP,
            str(Path(__file__).resolve().parents[2]), source.binding, witness, *args)


_COMPONENT = Path(__file__).resolve().parents[2]
_CONFIG = _COMPONENT / "slot_host" / "retention.local-open.v1.json"
_PROFILE = _COMPONENT / "contracts" / "evidence" / "rea.slot_evidence_profile_v1.schema.json"


def local_open_profile():
    """Read the REA-owned pins and verify the exact in-tree profile schema."""
    config = json.loads(_CONFIG.read_bytes())
    raw = _PROFILE.read_bytes()
    if (config["schema"] != "rea.retention.local-open/v1"
            or config["profile"] != {"id": projection.PROFILE_SCHEMA_V1, "sha256": sha256(raw).hexdigest()}
            or config["witness_module"] != "slot_host.runtime.retention_witness"):
        raise ValueError("local-open REA profile pins do not match the installed schema or witness")
    route = config["successor_route"]
    if set(route) != {"provider", "request", "result"} or not all(type(value) is str and value for value in route.values()):
        raise ValueError("local-open successor route pins are incomplete")
    return config, raw


@dataclass(frozen=True)
class LocalRetention:
    """Authenticated host ports and the separate denial-tenant read port."""

    clients: RetentionClients
    denial: RetentionIdentity
    denial_tenant: str

    def control_clients(self, association_path):
        return replace(self.clients, tenant=self.denial_tenant, inspector=self.denial,
                       association_path=association_path)

    def check_denial_endpoint(self):
        with self.denial.client.session(self.denial_tenant) as session:
            reply = session.ready(
                "inspect", principal=self.denial.principal,
                policy_revision=self.clients.policy_revision, acl_revision=self.clients.acl_revision,
            )
        challenge = reply.get("challenge") if isinstance(reply, dict) else None
        return type(challenge) is str and re.fullmatch(r"[0-9a-f]{64}", challenge) is not None and reply == {
            "challenge": challenge, "verb": "inspect", "tenant": self.denial_tenant,
            "principal": self.denial.principal, "policy_revision": self.clients.policy_revision,
            "acl_revision": self.clients.acl_revision, "record_pin": projection.V03_SHA,
            "index_pin": projection.INDEX_SHA,
        }


def load_local_retention(association_path=None, *, observe_terminal=None):
    """Resolve the roles and Unix endpoints from the Tools-generated deployment."""
    from .retention_witness import LocalWitness, pinned_profiles

    config, profile = local_open_profile()
    local = import_tools("retention_service.server.local")
    transport = import_tools("retention_service.transport.client")
    contracts = import_tools("retention_service.contracts.validation")
    wire = import_tools("retention_service.contracts.wire")
    deployment = local.load_local()
    defaults = deployment.defaults
    if association_path is None:
        association_path = deployment.store.parent / "rea-associations.sqlite3"
    custody = LocalWitness.current(create=True) if observe_terminal is None else None
    if defaults["profile"] != "local-open":
        raise ValueError("expected the Tools local-open deployment")
    validator = contracts.ContractValidator(local.FROZEN_DIR)

    def identity(role):
        endpoint = transport.Endpoint(unix=deployment.socket_path(role))
        return RetentionIdentity(transport.Client(None, endpoint, validator),
                                 defaults["endpoints"][role]["principal"])

    pins = config["profile"]
    route = config["successor_route"]
    return LocalRetention(
        RetentionClients(
            tenant=defaults["endpoints"]["writer"]["tenant"],
            authority=identity("writer"), runner=identity("writer"), inspector=identity("inspector"),
            policy_revision=defaults["policy_revision"], acl_revision=defaults["acl_revision"],
            profile_schema=pins["id"], profile_sha256=pins["sha256"], association_path=association_path,
            admission_bytes=wire.admission_bytes,
            validate_profile=pinned_profiles({(pins["id"], pins["sha256"]): profile}),
            observe_terminal=custody.observe_terminal if custody is not None else observe_terminal,
            local_open=True, custody=custody,
            successor_route=(route["provider"], route["request"], route["result"]),
        ),
        identity("denial"), defaults["endpoints"]["denial"]["tenant"],
    )
