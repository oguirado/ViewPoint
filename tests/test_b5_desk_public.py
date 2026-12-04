"""Public desk operations against a synthetic opened desk.

The driver is replaced by a stub module and the adapter by a fixture, so every
operation and every refusal in daemon-adapter/tools/b5_desk_public.py runs
without a VM. No test here touches the installed services.
"""

from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import types
import unittest


REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "daemon-adapter" / "tools"
RUN_ID = "a" * 32
CAPSULE = "desk-" + RUN_ID


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


@contextmanager
def materialise(module_name, path, driver=None):
    previous = sys.modules.get(module_name)
    if driver is not None:
        sys.modules["b5_desk_driver"] = driver
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop(module_name, None)
        if driver is not None:
            if previous is None:
                sys.modules.pop("b5_desk_driver", None)
            else:
                sys.modules["b5_desk_driver"] = previous


class FakeSocket:
    def __init__(self):
        self.timeouts = []

    def settimeout(self, value):
        self.timeouts.append(value)

    def close(self):
        pass


class FakeReader:
    def __init__(self, lines):
        self.lines = list(lines)
        self.closed = False

    def readline(self, limit):
        if not self.lines:
            return b""
        return self.lines.pop(0)

    def close(self):
        self.closed = True


class Frame:
    """A deterministic content-addressed guest frame."""

    def __init__(self, seed, width=4, height=3):
        self.width = width
        self.height = height
        self.pixels = hashlib.shake_256(seed.encode()).digest(width * height * 3)
        self.sha = hashlib.sha256(self.pixels).hexdigest()

    def ref(self, path):
        return {"surface_id": "surface-1", "sha256": self.sha, "format": "rgb24",
                "width": self.width, "height": self.height, "ramws_path": str(path),
                "generation": 1, "tick": 4, "ts_ns": 1, "capture_us": 10}


class Fixture:
    """One opened desk attempt on disk plus the adapter the tool drives."""

    def __init__(self, root, ram):
        self.root = Path(root)
        self.attempt = self.root / "journal" / f"desk-{RUN_ID}"
        self.attempt.mkdir(parents=True, mode=0o700)
        self.ram = Path(ram)
        self.frame = Frame("initial")
        self.frames = {}
        self.dispatches = []
        self.sequence = 7
        self.extra_observations = []
        self.on_observe = lambda: None
        self.before_dispatch = lambda: None
        self.filesystem = 0x01021994
        self.ledger_events = {"START"}
        self.invocation_id = "inv-1"
        self.admission_id = "tx-grant"
        self.ledger_identity = {"run": RUN_ID}
        self.document = None
        self.custody = self.build_custody()
        self.write_state()
        self.script = self.write_script()
        self.adapter = Adapter(self)
        self.driver = build_driver(self)

    # ---- on-disk state -------------------------------------------------
    def logical(self):
        return "logical-1"

    def slot_path(self):
        return self.attempt.parent / f"active-desk-incarnation-{self.logical()}.json"

    def inventory(self):
        return {"schema": "vp.qemu_desk_launch/v1", "incarnation": "inc-1",
                "claim": {"slot_id": "slot-1", "attempt_id": "attempt-1"}}

    def capsule(self):
        return {"surface_id": "surface-1", "core_socket_path": str(self.root / "core.sock"),
                "core_session_id": "session-1", "srf_state_dir": str(self.root / "srf-state"),
                "container_name": "container-1", "capsule_root": str(self.root / "capsule"),
                "store_root": str(self.root / "store"), "plan_path": str(self.root / "plan.json"),
                "srf_surface_path": str(self.root / "capsule" / "srf-bin" / "srf-identity-surface"),
                "initial_frame": self.frame.ref(self.ram / "initial.rgb"),
                "core_regs": {role: {"endpoint": {"component": role, "instance": f"{role}-1"},
                                     "hello": {"component": role}}
                              for role in ("agent", "core", "ui")}}

    def build_custody(self):
        shm = self.ram.lstat()
        return {"schema": "vp.qemu_desk_custody/v2", "boot_id": "boot-1", "tools_invocation_id": "inv-1",
                "active_incarnation_path": str(self.slot_path()),
                "attempt_id": self.inventory()["claim"]["attempt_id"],
                "claim": self.inventory()["claim"],
                "shm": {"path": str(self.ram), "device": str(shm.st_dev), "inode": str(shm.st_ino)},
                "vm_holders": {"srf_surface_binary": {"sha256": hashlib.sha256(b"#!/bin/sh\n").hexdigest()}},
                "capsule": self.capsule()}

    def write_state(self):
        launch = {"inventory": self.inventory(), "launch_receipt": {"schema": "vp.desk_launch_receipt/v1"}}
        self.write(self.attempt / "launch.json", launch)
        self.write(self.attempt / "desk-custody.json", self.custody)
        self.write(self.attempt / "attempt.json", {"owner_sha256": "owner-1", "tools_invocation_id": "inv-1"})
        self.write(self.attempt / "terminal-open.json",
                   {"outcome": "opened", "run": RUN_ID, "expires_mono_ns": str(self.expiry())})
        self.write(self.slot_path(), {
            "schema": "vp.active_desk_incarnation/v1",
            "slot_id": "slot-1", "logical_desk_id": self.logical(), "attempt_id": "attempt-1",
            "boot_id": "boot-1", "incarnation": "inc-1",
            "launch_receipt_sha256": hashlib.sha256(canonical(launch["launch_receipt"])).hexdigest(),
        })
        (self.ram / "initial.rgb").write_bytes(self.frame.pixels)
        (self.ram / "initial.rgb").chmod(0o600)
        binary = self.root / "capsule" / "srf-bin" / "srf-identity-surface"
        binary.parent.mkdir(parents=True, exist_ok=True)

    def expiry(self):
        import time
        return time.monotonic_ns() + 600 * 10**9

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(canonical(value) + b"\n")

    def write_script(self):
        """A real read-only downloader that exports note.txt on demand."""
        binary = self.root / "capsule" / "srf-bin" / "srf-identity-surface"
        body = '''#!/bin/sh
set -eu
[ "$1" = downloads ]
while [ "$#" -gt 0 ]; do
  if [ "$1" = --to ]; then
    cp "$HOME/note.txt" "$2/note.txt"
    exit
  fi
  shift
done
cat "$HOME/listing.json"
'''
        rows = [] if self.document is None else [{"name": "note.txt", "bytes": len(self.document.encode())}]
        self.write(binary.parents[1] / "listing.json", rows)
        (binary.parents[1] / "note.txt").write_text(self.document or "")
        binary.write_text(body)
        binary.chmod(0o700)
        self.custody["vm_holders"]["srf_surface_binary"]["sha256"] = hashlib.sha256(
            binary.read_bytes()).hexdigest()
        self.write(self.attempt / "desk-custody.json", self.custody)
        return binary

    def add_frame(self, token):
        frame = Frame(token)
        path = self.ram / f"frame-{token}.rgb"
        path.write_bytes(frame.pixels)
        path.chmod(0o600)
        self.frames[frame.sha] = (frame, path)
        return frame, path


class Adapter:
    """Fixture stand-in for the runtime adapter the tool drives."""

    def __init__(self, fixture):
        self.fixture = fixture
        self.sent = []

    # custody
    def _verify_custody_record(self, persisted, *, expected_attempt_id, expected_boot_id, expected_claim):
        return (persisted.get("attempt_id") == expected_attempt_id
                and persisted.get("boot_id") == expected_boot_id
                and persisted.get("claim") == expected_claim)

    def _resolve_logical_desk_id(self, attempt, claim):
        return "logical-1"

    def _desk_delivery_fence(self, slot_path):
        return Path(slot_path).parent / ".delivery-fence"

    def _fs_magic(self, path):
        return self.fixture.filesystem

    @contextmanager
    def _exclusive_file_lock(self, path):
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield fd
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def _open_verified_file(self, path, label, *_args, **_kwargs):
        fd = os.open(path, os.O_RDONLY)
        raw = Path(path).read_bytes()
        return Path(path), raw, hashlib.sha256(raw).hexdigest(), fd, None

    # Core
    def _core_connect_role(self, *_args, **_kwargs):
        fixture = self.fixture
        fixture.on_observe()
        frame = getattr(fixture, "current", None) or fixture.frame
        body = {"schema": "mv_tool_result/v0.2", "op": "observe", "status": "ok",
                "request_id": f"b5-{fixture.sequence}-abcdef123456",
                "observation": {"frame_ref": frame.ref(fixture.path_for(frame))}}
        lines = [canonical({"body": reply}) + b"\n" for reply in [*fixture.extra_observations, body]]
        return FakeSocket(), FakeReader(lines), fixture.sequence

    def _core_send_envelope(self, _sock, _session, source, target, sequence, body):
        self.sent.append((source, target, body))
        return sequence + 1

    def dispatch(self, inventory, attempt, incarnation, expires, *, action=None, action_timeout_s=55.0, **_):
        self.fixture.before_dispatch()
        self.fixture.dispatches.append((action, action_timeout_s))
        return self.fixture.receipt or {"dispatches": 1, "code": None, "proposal_id": "prop-1",
                                        "surface_id": "surface-1", "focus_verified": True}


def build_driver(fixture):
    module = types.ModuleType("b5_desk_driver")

    class DriverRefusal(ValueError):
        pass

    class DeskRefusal(Exception):
        def __init__(self, reply):
            super().__init__(reply["code"])
            self.reply = reply

    def read_record(path):
        return json.loads(Path(path).read_text())

    def write_record(path, record, *, replace=False):
        path = Path(path)
        payload = canonical(record) + b"\n"
        temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
        with open(temporary, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if not replace and os.path.lexists(path):
            temporary.unlink(missing_ok=True)
            raise FileExistsError(path)
        temporary.replace(path)
        return {"id": path.name, "sha256": hashlib.sha256(payload).hexdigest()}

    module.DriverRefusal = DriverRefusal
    module.DeskRefusal = DeskRefusal
    module.MISSING_RUNTIME = None
    module.RUN_ID = __import__("re").compile(r"[0-9a-f]{32}")
    module.digest = lambda value: hashlib.sha256(canonical(value)).hexdigest()
    module.decode = lambda raw: json.loads(raw)
    module.private_read = lambda path, limit=1 << 20: Path(path).read_bytes()[:limit]
    module.sync_directory = lambda path: None
    module.read_record = read_record
    module.write_record = write_record
    module.owner_config = lambda path: ({"adapter": "fixture", "contract_root": "/contract",
                                         "socket_path": "/socket", "host_id": "host",
                                         "journal_root": str(Path(path).parent / "journal")},
                                        Path(path).parent / "journal")
    module.prepare_attempt = lambda root, run_id, create=False: fixture.attempt
    module.command = lambda config, run_id, *arguments: [str(config), run_id, *arguments]
    module.owned = lambda attempt: _null_context()
    module.owner_identity = lambda config: "owner-1"
    module.load_signers = lambda config: (b"tools", b"main", None)
    module.DeskContract = lambda root: object()
    module.DeskCustody = lambda *args, **kwargs: object()
    module.established_ledger = lambda attempt, config, run_id, custody: (
        str(fixture.root / "LIVE_LINES.jsonl"), fixture.ledger_identity)
    module.Ledger = lambda path, run_id, identity=None: types.SimpleNamespace(events=lambda: fixture.ledger_events)
    module.load_grant = lambda attempt, custody, recovery: (
        {"admission_request_id": fixture.admission_id, "boot_id": "boot-1"}, None)
    module.transactions = lambda run_id: {"grant": "tx-grant"}
    module._existing_grant_invocation = lambda *args: fixture.invocation_id
    module.load_desk_adapter = lambda pin: fixture.adapter
    module.verify_live_opened_desk = lambda *args, **kwargs: None
    return module


@contextmanager
def _null_context():
    yield None


class DeskPublicTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="b5-public-")
        self.addCleanup(self.temp.cleanup)
        ram = tempfile.TemporaryDirectory(prefix="g02-ram-", dir="/dev/shm")
        self.addCleanup(ram.cleanup)
        self.fixture = Fixture(self.temp.name, ram.name)
        self.fixture.receipt = None
        self.fixture.path_for = lambda frame: next(
            path for candidate, path in self.fixture.frames.values() if candidate.sha == frame.sha)
        self.fixture.frames[self.fixture.frame.sha] = (self.fixture.frame, self.fixture.ram / "initial.rgb")
        self.fixture.current = self.fixture.frame
        self.module = self.load()

    def load(self):
        with materialise("b5_desk_public", TOOLS / "b5_desk_public.py", self.fixture.driver) as module:
            # Keep the module alive after the helper restores sys.modules.
            return module

    def perform(self, args, invocation=None, budget=55.0):
        return self.module.perform(str(self.fixture.root / "owner.json"), RUN_ID, args, invocation, budget)

    # ---- operations ----------------------------------------------------
    def test_focus_delivers_one_native_action(self):
        result = self.perform({"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}, "req-focus")
        self.assertEqual(result["proposal_id"], "prop-1")
        self.assertEqual(result["capsule_id"], CAPSULE)
        self.assertEqual(result["incarnation"], "inc-1")
        self.assertEqual(self.fixture.dispatches[0][0], {"type": "focus"})
        self.assertLessEqual(self.fixture.dispatches[0][1], 43.0)

    def test_input_text_and_keys_use_their_native_units(self):
        text = self.perform({"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1",
                             "text": "Atalaya"}, "req-text")
        keys = self.perform({"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1",
                             "keys": ["ctrl", "s"]}, "req-keys")
        self.assertEqual(text["surface_id"], "surface-1")
        self.assertEqual(keys["focus_verified"], True)
        self.assertEqual(self.fixture.dispatches[0][0], {"type": "type", "text": "Atalaya"})
        self.assertEqual(self.fixture.dispatches[1][0], {"type": "key", "keys": ["ctrl", "s"]})

    def test_repeated_request_id_returns_the_recorded_delivery(self):
        args = {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "text": "Atalaya"}
        first = self.perform(args, "req-once")
        second = self.perform(args, "req-once")
        self.assertEqual(first, second)
        self.assertEqual(len(self.fixture.dispatches), 1, "a replay typed the text twice")

    def test_repeated_request_id_with_different_text_conflicts(self):
        self.perform({"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1",
                      "text": "Atalaya"}, "req-conflict")
        with self.assertRaises(self.module.Refusal) as error:
            self.perform({"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1",
                          "text": "different"}, "req-conflict")
        self.assertEqual(str(error.exception), "REQUEST_ID_CONFLICT")
        self.assertEqual(len(self.fixture.dispatches), 1)

    def test_intent_without_a_result_refuses_instead_of_retyping(self):
        args = {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "text": "Atalaya"}
        (self.fixture.attempt / "guest-input").mkdir(mode=0o700)
        self.fixture.driver.write_record(
            self.fixture.attempt / "guest-input" / f"{self.fixture.driver.digest('req-unknown')}.json",
            {"schema": "vp.desk_guest_input/v1", "action": {"type": "type", "text": "Atalaya"},
             "capsule_id": CAPSULE, "result": None})
        with self.assertRaises(self.module.Refusal) as error:
            self.perform(args, "req-unknown")
        self.assertEqual(str(error.exception), "DESK_DELIVERY_UNCERTAIN")
        self.assertEqual(self.fixture.dispatches, [])

    def test_gate_refusal_clears_the_intent_so_a_retry_may_refuse_again(self):
        args = {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "text": "Atalaya"}
        self.fixture.receipt = {"dispatches": 0, "undelivered": True, "code": "SURFACE_NOT_AGENT_CONTROLLED"}
        with self.assertRaises(self.module.Refusal) as error:
            self.perform(args, "req-revoked")
        self.assertEqual(str(error.exception), "CONTROL_REVOKED")
        self.fixture.receipt = None
        self.assertEqual(self.perform(args, "req-revoked")["focus_verified"], True)
        self.assertEqual(len(self.fixture.dispatches), 2)

    def test_uncertain_delivery_keeps_the_intent_even_with_an_old_refusal_code(self):
        args = {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "text": "Atalaya"}
        for code in ("CORE_FOCUS_UNVERIFIED", "CORE_RECEIPT_MISSING", "DESK_EXPIRED"):
            with self.subTest(code=code):
                invocation = "uncertain-" + code
                before = len(self.fixture.dispatches)
                self.fixture.receipt = {"dispatches": 0, "code": code, "undelivered": False}
                with self.assertRaisesRegex(self.module.Refusal, f"^{code}$"):
                    self.perform(args, invocation)
                self.fixture.receipt = None
                with self.assertRaisesRegex(self.module.Refusal, "^DESK_DELIVERY_UNCERTAIN$"):
                    self.perform(args, invocation)
                self.assertEqual(len(self.fixture.dispatches), before + 1)

    def test_dispatch_sees_the_private_intent_before_input(self):
        args = {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "text": "Atalaya"}
        record = self.module.input_record(self.fixture.attempt, "crash")

        def crash():
            saved = self.fixture.driver.read_record(record)
            self.assertIsNone(saved["result"])
            self.assertEqual(saved["action_sha256"],
                             self.fixture.driver.digest({"type": "type", "text": args["text"]}))
            self.assertNotIn(args["text"], record.read_text())
            self.assertEqual(stat.S_IMODE(record.parent.stat().st_mode), 0o700)
            raise OSError("receiver interrupted")

        self.fixture.before_dispatch = crash
        with self.assertRaises(OSError):
            self.perform(args, "crash")
        self.fixture.before_dispatch = lambda: self.fail("uncertain input was attempted again")
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_DELIVERY_UNCERTAIN$"):
            self.perform(args, "crash")

    def test_partial_dispatch_evidence_cannot_report_success(self):
        args = {"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}
        receipt = {"dispatches": 1, "proposal_id": "p", "surface_id": "surface-1", "focus_verified": True}
        for field, value in (("dispatches", 0), ("focus_verified", False)):
            with self.subTest(field=field):
                self.fixture.receipt = {**receipt, field: value}
                with self.assertRaisesRegex(self.module.Refusal, "^UNCERTAIN_OUTCOME$"):
                    self.perform(args, field)

    def test_guest_frame_returns_the_frame_and_the_document(self):
        self.fixture.document = "hola"
        self.fixture.write_script()
        target = self.fixture.ram / f"guest-frame-{self.fixture.frame.sha}.rgb"
        result = self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        self.assertEqual(result["frame"], {"path": str(target), "sha256": self.fixture.frame.sha,
                                           "format": "rgb24", "width": 4, "height": 3})
        self.assertEqual(result["document"], "hola")
        self.assertEqual((result["capsule_id"], result["incarnation"]), (CAPSULE, "inc-1"))
        self.assertEqual(target.read_bytes(), self.fixture.frame.pixels)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)

    def test_guest_frame_without_a_saved_note_omits_the_document(self):
        result = self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        self.assertNotIn("document", result)

    def test_capture_keeps_a_bounded_ring_instead_of_failing_at_the_limit(self):
        for index in range(self.module.MAX_CAPTURES + 1):
            frame, _ = self.fixture.add_frame(f"frame-{index}")
            self.fixture.current = frame
            self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        frames = [name for name in os.listdir(self.fixture.ram) if name.startswith("guest-frame-")]
        self.assertEqual(len(frames), self.module.MAX_CAPTURES)

    def test_recapture_of_the_oldest_frame_returns_it_without_eviction(self):
        frames = []
        for index in range(self.module.MAX_CAPTURES):
            frame, _ = self.fixture.add_frame(f"ring-{index}")
            frames.append(frame)
            self.fixture.current = frame
            result = self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
            path = Path(result["frame"]["path"])
            # Deterministic ring order: the first frame captured is the oldest.
            os.utime(path, (1_000 + index, 1_000 + index))
        ring = sorted(self.fixture.ram.glob("guest-frame-*.rgb"))
        self.assertEqual(len(ring), self.module.MAX_CAPTURES)
        self.fixture.current = frames[0]
        again = self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        self.assertEqual(again["frame"]["sha256"], frames[0].sha)
        self.assertTrue(Path(again["frame"]["path"]).is_file(), "the oldest frame was evicted")
        self.assertEqual(sorted(self.fixture.ram.glob("guest-frame-*.rgb")), ring)

    def test_stale_capture_temp_is_not_counted_and_is_swept(self):
        stale = self.fixture.ram / ".g02-frame-stale"
        stale.write_bytes(b"leftover")
        os.utime(stale, (0, 0))
        self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        self.assertFalse(os.path.lexists(stale))

    def test_role_switch_has_no_guest_tool_entry(self):
        for role in ("human", "agent"):
            with self.subTest(role=role):
                with self.assertRaisesRegex(self.module.Refusal, "^policy_denied$"):
                    self.perform({"op": "role_switch", "capsule_id": CAPSULE,
                                  "incarnation": "inc-1", "role": role}, "role")
        self.assertEqual(self.fixture.adapter.sent, [])

    def test_custody_binding_refusals_precede_guest_dispatch(self):
        fx = self.fixture
        args = {"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}
        for field, value, code in (
            ("ledger_identity", None, "LIVE_LINES_REQUIRED"),
            ("ledger_events", {"START", "END"}, "DESK_NOT_OPEN"),
            ("admission_id", "other-grant", "DESK_TRANSACTION_MISMATCH"),
            ("invocation_id", "other-invocation", "TOOLS_NEXT_INVOCATION_CHANGED"),
        ):
            with self.subTest(field=field):
                original = getattr(fx, field)
                setattr(fx, field, value)
                try:
                    with self.assertRaisesRegex(self.module.Refusal, f"^{code}$"):
                        self.perform(args, field)
                finally:
                    setattr(fx, field, original)
        header_path = fx.attempt / "attempt.json"
        header = fx.driver.read_record(header_path)
        fx.write(header_path, {**header, "owner_sha256": "other-owner"})
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_TRANSACTION_MISMATCH$"):
            self.perform(args, "owner")
        fx.write(header_path, header)
        for field, value in (
            ("attempt_id", "other-attempt"),
            ("active_incarnation_path", str(fx.root / "other-slot")),
            ("tools_invocation_id", "other-invocation"),
        ):
            with self.subTest(field=field):
                fx.write(fx.attempt / "desk-custody.json", {**fx.custody, field: value})
                with self.assertRaisesRegex(self.module.Refusal, "^DESK_CUSTODY_UNPROVED$"):
                    self.perform(args, field)
        self.assertEqual(fx.dispatches, [])

    def test_capture_requires_private_tmpfs_and_frame_bytes_matching_the_reference(self):
        fx = self.fixture
        args = {"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"}
        frame_path = fx.path_for(fx.frame)
        fx.ram.chmod(0o755)
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_CUSTODY_UNPROVED$"):
            self.perform(args)
        fx.ram.chmod(0o700)
        fx.filesystem = 0
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_CUSTODY_UNPROVED$"):
            self.perform(args)
        fx.filesystem = self.module.TMPFS_MAGIC
        frame_path.chmod(0o644)
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_CAPTURE_UNAVAILABLE$"):
            self.perform(args)
        frame_path.chmod(0o600)
        frame_path.write_bytes(bytes(len(fx.frame.pixels)))
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_CAPTURE_UNAVAILABLE$"):
            self.perform(args)

    def test_capture_correlates_observation_to_the_sent_sequence(self):
        fx = self.fixture
        fx.sequence = 43
        fx.extra_observations = [{"schema": "mv_tool_result/v0.2", "op": "observe",
                                 "request_id": "b5-7-abcdef123456", "status": "refused"}]
        result = self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        self.assertEqual(result["frame"]["sha256"], fx.frame.sha)
        self.assertEqual(fx.adapter.sent[-1][2]["request_id"], "b5-43-capture")

    def test_capture_rechecks_stop_before_publishing(self):
        fx = self.fixture
        fx.on_observe = lambda: fx.write(fx.attempt / "desk-stop-fenced.json", {})
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_STOPPED$"):
            self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        self.assertEqual(list(fx.ram.glob("guest-frame-*.rgb")), [])

    def test_capture_refuses_changed_exporter_digest(self):
        fx = self.fixture
        fx.script.write_bytes(fx.script.read_bytes() + b"\n")
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_CUSTODY_UNPROVED$"):
            self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})

    def test_capture_refuses_the_pinned_exporter_at_a_different_path(self):
        fx = self.fixture
        different = fx.script.with_name("other-exporter")
        os.link(fx.script, different)
        capsule = {**fx.custody["capsule"], "srf_surface_path": str(different)}
        fx.write(fx.attempt / "desk-custody.json", {**fx.custody, "capsule": capsule})
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_CUSTODY_UNPROVED$"):
            self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})

    # ---- refusals ------------------------------------------------------
    def test_stopped_desk_refuses_before_any_delivery(self):
        self.fixture.write(self.fixture.attempt / "stop-request.json", {"schema": "vp.desk_stop_request/v1"})
        with self.assertRaises(self.module.Refusal) as error:
            self.perform({"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}, "req-stopped")
        self.assertEqual(str(error.exception), "DESK_STOPPED")
        self.assertEqual(self.fixture.dispatches, [])

    def test_expired_desk_refuses(self):
        self.fixture.write(self.fixture.attempt / "terminal-open.json",
                           {"outcome": "opened", "run": RUN_ID, "expires_mono_ns": "1"})
        with self.assertRaises(self.module.Refusal) as error:
            self.perform({"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}, "req-expired")
        self.assertEqual(str(error.exception), "DESK_EXPIRED")

    def test_replaced_incarnation_refuses(self):
        self.fixture.write(self.fixture.slot_path(), {
            "schema": "vp.active_desk_incarnation/v1", "slot_id": "slot-1",
            "logical_desk_id": "logical-1", "attempt_id": "attempt-1", "boot_id": "boot-1",
            "incarnation": "inc-other", "launch_receipt_sha256": "0" * 64})
        with self.assertRaises(self.module.Refusal) as error:
            self.perform({"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}, "req-replaced")
        self.assertEqual(str(error.exception), "DESK_REPLACED")

    def test_wrong_incarnation_in_the_request_refuses(self):
        with self.assertRaises(self.module.Refusal) as error:
            self.perform({"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-2"}, "req-inc")
        self.assertEqual(str(error.exception), "DESK_REPLACED")

    def test_text_and_keys_are_policy_limited(self):
        for args in ({"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "text": "hola\n"},
                     {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "text": "x" * 2001},
                     {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "keys": []},
                     {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "keys": ["k"] * 9},
                     {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1",
                      "keys": ["a" * 16, "b" * 17]},
                     {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "keys": ["ctrl;rm"]}):
            with self.subTest(args=args):
                with self.assertRaises(self.module.Refusal) as error:
                    self.perform(args, "req-policy")
                self.assertEqual(str(error.exception), "policy_denied")
        self.assertEqual(self.fixture.dispatches, [])
        at_limit = {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "text": "x" * 2000}
        self.assertEqual(self.perform(at_limit, "req-limit")["surface_id"], "surface-1")
        eight = {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1",
                 "keys": ["a", "b", "c", "d", "e", "f", "g", "h"]}
        self.assertEqual(self.perform(eight, "req-eight")["surface_id"], "surface-1")

    def test_document_above_the_bound_refuses(self):
        self.fixture.document = "x" * 5000
        self.fixture.write_script()
        with self.assertRaises(self.module.Refusal) as error:
            self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        self.assertEqual(str(error.exception), "DESK_DOCUMENT_TOO_LARGE")

    def test_exported_document_that_changed_size_refuses(self):
        self.fixture.document = "hola"
        script = self.fixture.write_script()
        (script.parents[1] / "note.txt").write_text("hol")
        with self.assertRaises(self.module.Refusal) as error:
            self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        self.assertEqual(str(error.exception), "DESK_CAPTURE_UNAVAILABLE")

    def test_malformed_requests_are_refused_by_main(self):
        for request in ([], "input", {"op": "screenshot", "capsule_id": CAPSULE},
                        {"op": "role_switch", "capsule_id": CAPSULE},
                        {"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}):
            with self.subTest(request=request), redirect_stdout(io.StringIO()) as output:
                stdin = sys.stdin
                try:
                    sys.stdin = types.SimpleNamespace(buffer=io.BytesIO(canonical(request)))
                    self.assertEqual(self.module.main([str(self.fixture.root / "owner.json"), RUN_ID]), 3)
                finally:
                    sys.stdin = stdin
                self.assertEqual(json.loads(output.getvalue()), {"code": "policy_denied"})

    def run_main(self, request, argv=None):
        out, err = io.StringIO(), io.StringIO()
        stdin = sys.stdin
        try:
            with redirect_stdout(out), redirect_stderr(err):
                sys.stdin = types.SimpleNamespace(buffer=io.BytesIO(canonical(request)))
                rc = self.module.main(argv or [str(self.fixture.root / "owner.json"), RUN_ID])
        finally:
            sys.stdin = stdin
        text = out.getvalue()
        return rc, (json.loads(text) if text.strip() else None), err.getvalue()

    def test_main_reports_the_result_on_stdout_and_exits_zero(self):
        self.fixture.document = "hola"
        self.fixture.write_script()
        rc, doc, err = self.run_main({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(doc["result"]["document"], "hola")
        self.assertEqual(doc["result"]["frame"]["sha256"], self.fixture.frame.sha)
        self.assertEqual(doc["result"]["capsule_id"], CAPSULE)

    def test_main_reports_usage_refusals_on_the_json_channel(self):
        owner = str(self.fixture.root / "owner.json")
        for argv in (["only-one"], [owner, "short"], [owner, RUN_ID, "--unknown", "x"],
                     [owner, RUN_ID, "--budget-seconds", "0"]):
            with self.subTest(argv=argv):
                rc, doc, err = self.run_main({"op": "guest_frame", "capsule_id": CAPSULE,
                                              "incarnation": "inc-1"}, argv)
                self.assertEqual((rc, doc, err), (3, {"code": "policy_denied"}, ""))
        self.assertEqual(self.fixture.dispatches, [])

    def test_main_maps_boundary_failures_to_their_codes(self):
        request = {"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}
        argv = [str(self.fixture.root / "owner.json"), RUN_ID, "--invocation", "req-map"]
        for error, code in ((FileNotFoundError("gone"), "DESK_NOT_OPEN"),
                            (BlockingIOError("busy"), "OWNER_BUSY"),
                            (RuntimeError("broken"), "DESK_CUSTODY_UNPROVED")):
            with self.subTest(code=code):
                original = self.fixture.driver.read_record

                def explode(path, _error=error):
                    raise _error

                self.fixture.driver.read_record = explode
                try:
                    rc, doc, err = self.run_main(request, argv)
                finally:
                    self.fixture.driver.read_record = original
                self.assertEqual((rc, doc, err), (3, {"code": code}, ""))

    def test_request_shape_and_target_are_refused_before_custody(self):
        for args in ({"op": "focus", "capsule_id": "desk-" + "b" * 32, "incarnation": "inc-1"},
                     {"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1", "extra": 1},
                     {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1",
                      "text": "x", "keys": ["ctrl"]},
                     {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1"}):
            with self.subTest(args=args):
                with self.assertRaisesRegex(self.module.Refusal, "^policy_denied$"):
                    self.perform(args, "req-shape")
        self.assertEqual(self.fixture.dispatches, [])

    def test_terminal_stop_refuses_every_desk_operation(self):
        self.fixture.write(self.fixture.attempt / "terminal-stop.json", {"outcome": "stopped"})
        for args in ({"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"},
                     {"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"}):
            with self.subTest(op=args["op"]):
                with self.assertRaisesRegex(self.module.Refusal, "^DESK_STOPPED$"):
                    self.perform(args, "req-stopped")
        self.assertEqual(self.fixture.dispatches, [])

    def test_capture_refuses_a_frame_outside_the_job_ram_directory(self):
        other = tempfile.TemporaryDirectory(prefix="g02-other-", dir="/dev/shm")
        self.addCleanup(other.cleanup)
        path = Path(other.name) / "frame.rgb"
        path.write_bytes(self.fixture.frame.pixels)
        path.chmod(0o600)
        self.fixture.path_for = lambda frame: path
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_CAPTURE_UNAVAILABLE$"):
            self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})

    def test_capture_refuses_a_frame_above_the_profile_ceiling(self):
        frame = Frame("wide", width=1281, height=1)
        path = self.fixture.ram / "wide.rgb"
        path.write_bytes(frame.pixels)
        path.chmod(0o600)
        self.fixture.frames[frame.sha] = (frame, path)
        self.fixture.current = frame
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_CAPTURE_UNAVAILABLE$"):
            self.perform({"op": "guest_frame", "capsule_id": CAPSULE, "incarnation": "inc-1"})

    def test_unbounded_or_unparsable_listing_leaves_the_frame_capturable(self):
        self.fixture.document = "hola"
        listing = self.fixture.write_script().parents[1] / "listing.json"
        for payload in (b"[" + b'{"name":"other.txt","bytes":0},' * 1200 + b"]",
                        b'[{"name":"note.txt","bytes":4}'):
            with self.subTest(bytes=len(payload)):
                listing.write_bytes(payload)
                result = self.perform({"op": "guest_frame", "capsule_id": CAPSULE,
                                       "incarnation": "inc-1"})
                self.assertNotIn("document", result)
                self.assertEqual(result["frame"]["sha256"], self.fixture.frame.sha)

    def test_replay_for_another_incarnation_is_refused_after_replacement(self):
        args = {"op": "input", "capsule_id": CAPSULE, "incarnation": "inc-1", "text": "Atalaya"}
        first = self.perform(args, "req-move")
        self.assertEqual(first["incarnation"], "inc-1")
        launch = self.fixture.driver.read_record(self.fixture.attempt / "launch.json")
        launch["inventory"] = {**launch["inventory"], "incarnation": "inc-2"}
        launch["launch_receipt"] = {"schema": "vp.desk_launch_receipt/v1", "replacement": 1}
        self.fixture.write(self.fixture.attempt / "launch.json", launch)
        slot = self.fixture.driver.read_record(self.fixture.slot_path())
        slot["incarnation"] = "inc-2"
        slot["launch_receipt_sha256"] = hashlib.sha256(canonical(launch["launch_receipt"])).hexdigest()
        self.fixture.write(self.fixture.slot_path(), slot)
        with self.assertRaisesRegex(self.module.Refusal, "^DESK_REPLACED$"):
            self.perform({**args, "incarnation": "inc-2"}, "req-move")
        self.assertEqual(len(self.fixture.dispatches), 1)

    def test_budget_below_the_action_floor_is_refused(self):
        args = {"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}
        with self.assertRaisesRegex(self.module.Refusal, "^policy_denied$"):
            self.perform(args, "req-tight", budget=16.0)
        self.assertEqual(self.fixture.dispatches, [])
        self.perform(args, "req-room", budget=18.5)
        self.assertEqual(self.fixture.dispatches, [({"type": "focus"}, 6.5)])

    def test_contract_request_ids_beyond_the_token_rail_are_accepted(self):
        args = {"op": "focus", "capsule_id": CAPSULE, "incarnation": "inc-1"}
        for invocation in ("req 1", "r\u00e9q-1", ".req", "x" * 200):
            with self.subTest(invocation=invocation):
                self.assertEqual(self.perform(args, invocation)["proposal_id"], "prop-1")
        self.assertRegex(self.module.input_record(self.fixture.attempt, "req 1").name,
                         r"^[0-9a-f]{64}\.json$")

    def test_usage_refusals_are_reported_on_the_json_channel(self):
        for argv in (["only-one"], [str(self.fixture.root / "owner.json"), "short"],
                     [str(self.fixture.root / "owner.json"), RUN_ID, "--unknown", "x"],
                     [str(self.fixture.root / "owner.json"), RUN_ID, "--budget-seconds", "0"]):
            with self.subTest(argv=argv):
                with self.assertRaises(self.module.Refusal) as error:
                    self.module.options(argv)
                self.assertEqual(str(error.exception), "policy_denied")


if __name__ == "__main__":
    unittest.main()
