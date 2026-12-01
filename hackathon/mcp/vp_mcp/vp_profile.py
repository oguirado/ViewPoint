"""SDK Slice 1 profile metadata adapter for the ViewPoint MCP server.

The server registers these declarations and delegates every call here, so the
shared entry point keeps its legacy tool path and grows only registration and
delegation. Everything the profile surface owns lives in this module: the tool
declarations, the executor capture, the reply validation that decides what may
cross the boundary, and the discovery gate.

[TARGET, unit decision] Discovery follows dispatch, per operation. `tools/list`
advertises an operation only while a call through this server could be served:
the stdio pipes must belong to the caller's own Unix account, the executor must
be readable by this process, the operator snapshot the executor will verify must
verify here first -- the store's root-owned pin and the exact eligibility bytes
it records -- and `profile_select` additionally needs a qualified tuple for the
authenticated caller in that snapshot. `profile_list` needs the verified record,
not a tuple, because that is what the executor's listing requires. Everything
else is advertised by nobody, because a caller that finds an operation it cannot
invoke has been told something untrue.

[TARGET, unit decision] The gate is read-only and reuses the executor's own
modules (tools/mv_profile_store.py and tools/mv_profile_contract.py) through the
same loader the executor uses, so discovery and execution cannot disagree about
what "verified" means. A deployment without the SDK account, the operator
registry or the store pin simply does not see the profile surface, and a call it
still attempts is refused by the executor with a typed code.

[TARGET, unit decision] The transport is unverified until the serve loop samples
it: only `serve()` sets the flag, and a dispatcher built without it advertises
nothing. The executor then runs with the adapter's own locators and in its own
session, so the store the gate verified is the store the child reads and no
descendant of the child can hold the reply pipe past the call.

This module is loaded by path: the server runs under `python3 -I`, which keeps
the script directory off `sys.path`.
"""
import functools
import importlib.util
import json
import os
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time

TOOLS_DIR = os.path.abspath(os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "tools"))
# The three modules the executor interpreter opens: a file this process cannot
# read is a call no advertisement can keep.
EXECUTOR_MODULES = ("mv_profile.py", "mv_profile_contract.py", "mv_profile_store.py")
STORE_ROOT_ENV = "SRF_IDENTITY_STORE_ROOT"
MEMORYWEB_HOME_ENV = "MV_MW_HOME"

# The profile executor inherits the local SDK process UID. It gets store
# locators from the process environment and verifies operator authority before
# reading public metadata.
TIMEOUT_PROFILE = 120.0
# The transport bound the CLI and the server share: one page plus the envelope.
# It equals tools/mv_profile_contract.py MAX_REPLY_BYTES, so a page the producer
# accepts cannot be refused here for size alone (test asserts the equality).
MAX_PROFILE_REPLY_BYTES = 327680
MAX_PROFILE_STDERR_BYTES = 4096
# After the group signal: long enough for a killed child to become waitable,
# short enough that a child which never does cannot outlast the call.
CLOSE_GRACE = 5.0
# Poll interval while waiting for an executor that has closed its reply pipe to
# exit: fine enough to notice a normal exit, coarse enough to cost nothing.
EXIT_POLL = 0.01

PROFILE_TOOLS = {
    "profile_list": {
        "name": "profile_list",
        "description": "List admitted profiles as vp.profile/v1 records (profile_id, display_name, kind, availability). Public metadata only: never reads profile contents, credentials, keyrings, cookies or raw paths. Takes the Slice 1 Page {limit?, cursor?}: omit cursor for the first page, and next_cursor is null at the end. A typed refusal carries code, reason, retry_after and next_command.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cursor": {"type": "string", "minLength": 1, "maxLength": 128,
                           "pattern": r"^[A-Za-z0-9][A-Za-z0-9._:-]*$(?![\s\S])"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 256},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    "profile_select": {
        "name": "profile_select",
        "description": "Validate the actor/profile/kind tuple against the operator-provisioned eligibility record and return the same Selection. Read-only: it writes no global default, exposes no credential, keyring, cookie, token or raw profile path, and grants no authority; slot create repeats and revalidates the tuple at admission. Refused with a typed code when the actor holds no authority, the adapter is not qualified, the profile is not admitted, its custody is unproven or it is held.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "agent_id": {"type": "string", "minLength": 1, "maxLength": 128,
                             "pattern": r"^[A-Za-z0-9][A-Za-z0-9_-]*$(?![\s\S])"},
                "profile_id": {"type": "string", "minLength": 1, "maxLength": 128,
                               "pattern": r"^[A-Za-z0-9][A-Za-z0-9_-]*$(?![\s\S])"},
                "kind": {"type": "string", "enum": ["vm"]},
            },
            "required": ["agent_id", "profile_id", "kind"],
            "additionalProperties": False,
        },
    },
}
TOOL_NAMES = frozenset(PROFILE_TOOLS)

EXECUTOR_FAILED_REASON = "The profile executor did not produce a validated Slice 1 reply."


class ProfileParamsError(Exception):
    """A profile tool request that does not match its published shape.

    Malformed arguments are a transport error, exactly as the specification
    says: the CLI exits 2 with no reply, so the MCP boundary answers -32602 and
    never fabricates a typed refusal for a request it never accepted.
    """

    def __init__(self, name):
        super().__init__(name)
        self.name = name


def executor_refusal(op):
    """The static executor refusal, usable even if the shared module is missing."""
    return {"schema": "viewpoint.sdk.slice1.reply/v1", "op": op, "request_id": None,
            "ok": False, "result": None,
            "error": {"code": "EXECUTOR_FAILED", "reason": EXECUTOR_FAILED_REASON,
                      "retry_after": None, "next_command": None},
            "evidence": []}


def load_module(path, name):
    """Load one stdlib-only module by path, without touching sys.path."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def capture(argv, timeout, environ=None):
    """Capture a bounded reply and discard bounded diagnostics from the executor.

    The executor runs with the locators this adapter verified, not with a second
    reading of the process environment, so the store `tools/list` checked is the
    store the child reads. It also leads its own session: a descendant that
    inherits the reply pipe dies with the executor instead of holding the call
    open until the deadline.
    """
    deadline = time.monotonic() + timeout
    source = os.environ if environ is None else environ
    environment = {key: source[key] for key in (STORE_ROOT_ENV, MEMORYWEB_HOME_ENV)
                   if key in source}
    out = bytearray()
    errors = 0
    reserved = True
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=environment,
                               start_new_session=True)
    try:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                selector.register(process.stderr, selectors.EVENT_READ)
                while selector.get_map():
                    events = selector.select(max(0, deadline - time.monotonic()))
                    if not events or time.monotonic() >= deadline:
                        raise TimeoutError()
                    for key, _ in events:
                        chunk = os.read(key.fd, 8192)
                        if not chunk:
                            selector.unregister(key.fileobj)
                        elif key.fileobj is process.stdout:
                            if len(out) + len(chunk) > MAX_PROFILE_REPLY_BYTES:
                                raise ValueError("profile reply too large")
                            out.extend(chunk)
                        else:
                            errors += len(chunk)
                            if errors > MAX_PROFILE_STDERR_BYTES:
                                raise ValueError("profile diagnostics too large")
            # EOF on both streams means the executor stopped writing; it may
            # still be finishing. Give it the rest of the deadline -- the budget
            # the call was given, not the shorter grace a killed child gets --
            # while it stays unreaped, so the group signal below cannot turn a
            # real exit status into the SIGKILL this call would otherwise record.
            state = wait_unreaped(process.pid, deadline)
            if state is not True:
                # True is an exit still reserved for this process. False is a
                # child that outlived its own output, and the group signal below
                # is what stops it. None is an exit another reaper took: there
                # is no status to publish and no group this pid still leads, so
                # the cleanup must not name it.
                reserved = state is False
                raise TimeoutError()
        finally:
            if reserved:
                # AC-11: the leader is still unreaped here, so its pid -- and
                # the process group identifier it leads -- cannot have been
                # recycled. Signalling the group after a wait would name a group
                # whose leader is gone and whose number may already belong to a
                # stranger. The bounded wait that follows can extend the call
                # beyond its deadline by at most the reap grace.
                kill_group(process.pid)
                if process.poll() is None:
                    process.kill()
                try:
                    process.wait(timeout=CLOSE_GRACE)
                except subprocess.TimeoutExpired:
                    pass
        return process.returncode, out.decode("utf-8"), ""
    finally:
        # The two pipes are closed here rather than by `Popen.__exit__`: that
        # exit path ends in an unbounded `wait()`, so a leader the grace above
        # could not reap would hold the call open past its own deadline. The
        # non-blocking poll then settles the status CPython would otherwise
        # report on deletion as a child that is still running, without waiting
        # for one that is.
        for stream in (process.stdout, process.stderr):
            try:
                stream.close()
            except OSError:
                pass
        process.poll()


def wait_unreaped(pid, bound):
    """Wait until the child has exited without reaping it, or the bound expires.

    `WNOWAIT` reports the exit and leaves the leader reserved, so its pid -- and
    the process group identifier it leads -- cannot be recycled before the group
    signal that follows. True is an exit the caller can still signal around,
    False is a child that outlived its own output -- the deadline's answer, and
    still a group this pid leads -- and None is an exit another reaper took,
    which leaves neither a status to publish nor a group to signal.
    """
    while True:
        try:
            if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is not None:
                return True
        except ChildProcessError:
            # Reaped elsewhere: the status left with the reservation.
            return None
        except OSError:
            return False
        remaining = bound - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(EXIT_POLL, remaining))


def kill_group(pid):
    """SIGKILL the executor's own process group; an absent group is not an error.

    AC-10: only a recorded integer pid above one and outside the caller's own
    group is signalled, so no argument can reach the server's group.
    """
    if type(pid) is not int or pid <= 1:
        return
    if pid == os.getpid() or pid == os.getpgid(0):
        return
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:
        pass


def stdio_authorized():
    """Accept the local SDK principal's anonymous pipes for this process."""
    uid, effective, saved = os.getresuid()
    if uid != effective or uid != saved:
        return False
    if sys.stdin is None or sys.stdout is None:
        # A standard descriptor closed before the interpreter started: the
        # server has no caller transport to authorize, so it declines the
        # surface instead of failing to start.
        return False
    try:
        for descriptor in (sys.stdin.fileno(), sys.stdout.fileno()):
            info = os.fstat(descriptor)
            if (info.st_uid != uid or not stat.S_ISFIFO(info.st_mode)
                    or not os.readlink("/proc/self/fd/%d" % descriptor).startswith("pipe:[")):
                return False
    except (OSError, ValueError):
        return False
    return True


def compact_json(obj):
    """One compact reply, rendered exactly as the server renders tool content."""
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def strict_object(raw):
    """Decode one JSON-RPC message without collapsing duplicate keys.

    `json.loads` keeps the last of two equal keys, so a profile request could
    carry one shape for a reader that validates text and another for the
    dispatcher. A duplicate key or a non-finite number is refused as malformed
    input instead. Legacy calls keep their own decoding: this one is applied
    only to the profile tools, which is what their request contract says.
    """
    def pairs(entries):
        result = {}
        for key, value in entries:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def constant(name):
        raise ValueError("invalid JSON constant")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


_UNREAD = object()


class _VerifiedView:
    """One reading of the deployment gate, the operator evidence and the caller.

    Discovery and the tuple answer for the same call both decide from operator
    evidence, and reading it twice lets the two decisions come from two records:
    a snapshot replaced between the reads can be told to a caller as one grant
    and then refused from another. They read this object instead, which samples
    the gate, the snapshot and the caller at most once and keeps that reading
    for the call. The gate is part of the reading, so a call cannot answer
    `EXECUTOR_FAILED` in discovery and a tuple code in dispatch.

    One view belongs to one call: it is created in `call` and travels as an
    argument, never through the adapter. Two calls -- on one thread or two --
    therefore cannot read each other's binding, and no binding outlives the
    call that made it.
    """

    def __init__(self, adapter):
        self._adapter = adapter
        self._deployment = _UNREAD
        self._value = None

    def gate(self):
        """The code that decides before any evidence is read, or None."""
        if self._deployment is _UNREAD:
            self._deployment = self._adapter._deployment_gate()
        return self._deployment[0]

    def value(self):
        """The (snapshot, caller uid) pair this call decides from."""
        if self._value is None:
            gate = self.gate()
            snapshot = self._adapter.verified_snapshot() if gate is None else None
            self._value = (snapshot, self._deployment[1])
        return self._value


class Adapter:
    """The profile surface of one server: declarations, discovery and dispatch."""

    def __init__(self, session, runner=None, environ=None):
        self.session = session
        self.environ = dict(os.environ if environ is None else environ)
        # The default runner carries this adapter's own locators, so the store
        # the gate verifies is the store the executor reads.
        self.runner = (runner if runner is not None
                       else functools.partial(capture, environ=self.environ))
        # Unverified until a transport is sampled: `serve()` is the only writer,
        # so a bare dispatcher advertises nothing it has not been told it owns.
        self.transport_authorized = False
        self._contract = None
        self._reader = None

    # -- modules ------------------------------------------------------------

    def _contract_module(self):
        """The shared protocol module: one validator for the CLI and this server."""
        if self._contract is None:
            self._contract = load_module(
                os.path.join(TOOLS_DIR, "mv_profile_contract.py"), "mv_profile_contract")
        return self._contract

    def _reader_module(self):
        """The executor's own read-only store reader, so both agree on the snapshot."""
        if self._reader is None:
            self._reader = load_module(
                os.path.join(TOOLS_DIR, "mv_profile_store.py"), "mv_profile_store")
        return self._reader

    # -- discovery ----------------------------------------------------------

    def verified_snapshot(self):
        """The parsed operator snapshot the executor verifies, or None.

        It reads the same objects in the same order as the executor: the
        root-owned registry, the pin for this store's real path, device and
        inode, the eligibility bytes that pin names, and the eligibility shape.
        The parsed record is returned rather than a boolean, because the
        advertisement is per operation and follows the tuples that record grants
        the authenticated caller. Any failure, absent evidence included, is no
        evidence and no advertisement; nothing is reported.
        """
        root_value = self.environ.get(STORE_ROOT_ENV, "")
        home = self.environ.get(MEMORYWEB_HOME_ENV, "")
        if not os.path.isabs(root_value) or not os.path.isabs(home):
            return None
        try:
            contract = self._contract_module()
            reader = self._reader_module()
            pins = contract.registry_pins(reader.read_operator_registry())
            with reader.store_root(root_value, home) as root:
                digest = pins.get(root.key())
                if digest is None:
                    return None
                document = reader.read_eligibility(root, digest)
            return contract.eligibility_shape(document)
        except Exception:  # No evidence, no advertisement; nothing is reported.
            return None

    def snapshot_ok(self):
        """True only when the operator snapshot the executor verifies verifies here."""
        return self.verified_snapshot() is not None

    def verified_view(self):
        """A fresh view: one gate, one snapshot and one caller reading, on demand."""
        return _VerifiedView(self)

    def _deployment_gate(self):
        """Return the gate refusal and the authenticated UID, if available.

        An unauthorized transport and an unreadable executor answer every
        operation the same way, and they answer first: nothing about a snapshot
        can grant a call this deployment could not start.
        """
        if not self.transport_authorized:
            return "FORBIDDEN", None
        if not self.executor_readable():
            return "EXECUTOR_FAILED", None
        uid = self.caller_uid()
        if uid is None:
            return "FORBIDDEN", None
        return None, uid

    def executor_readable(self):
        """True only when this process can read every module the executor opens.

        The executor is a file the child interpreter has to open, not something
        this process may assume: a root-owned tool the SDK account cannot read
        fails every call, so it may advertise none. The check opens what the
        child opens -- no symlink, a regular file -- instead of asking about
        permission bits, which no test could tie to a working read.
        """
        for name in EXECUTOR_MODULES:
            try:
                descriptor = os.open(os.path.join(TOOLS_DIR, name),
                                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except OSError:
                return False
            try:
                if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                    return False
            except OSError:
                return False
            finally:
                os.close(descriptor)
        return True

    @staticmethod
    def caller_uid():
        """The kernel's authenticated caller, or None when the three ids disagree."""
        uid, effective, saved = os.getresuid()
        return uid if uid == effective == saved else None

    @staticmethod
    def _select_refusal(agents, adapters, profiles, uid):
        """None when the snapshot grants this UID a qualified tuple; else the code.

        A qualified tuple is an agent row for this caller with a profile bound to
        a qualified adapter; the eligibility validator guarantees the `vm` kind.
        `profile select` revalidates the same tuple at admission, so this decides
        only what may be offered, not what an admitted tuple is.
        """
        rows = [row for row in agents.values() if row["uid"] == uid]
        if not rows:
            return "FORBIDDEN"
        bindings = [profiles[profile_id] for row in rows for profile_id in row["profiles"]
                    if profile_id in profiles]
        if not bindings:
            return "FORBIDDEN"
        if any(adapters[binding["adapter"]]["qualified"] is True for binding in bindings):
            return None
        return "UNSUPPORTED_CAPABILITY"

    def surface(self, view=None):
        """The operations this server can serve, and the code that hides the rest.

        Discovery and dispatch both read this one answer, so an operation
        `tools/list` hides is refused with the code that hid it rather than with
        a generic failure. A caller that holds no qualified tuple is not
        advertised `profile_select`; a caller whose real, effective and saved
        uid disagree, or whose executor cannot be read, is advertised nothing,
        because no call could start. A call passes its own
        view, so the operation advertised and the tuple later decided are read
        from the same record; a listing outside a call gets a fresh one.
        """
        view = self.verified_view() if view is None else view
        gate = view.gate()
        if gate is not None:
            return frozenset(), {name: gate for name in PROFILE_TOOLS}
        snapshot, uid = view.value()
        if snapshot is None:
            return frozenset(), {name: "FORBIDDEN" for name in PROFILE_TOOLS}
        served = {"profile_list"}
        select = self._select_refusal(*snapshot, uid)
        if select is None:
            served.add("profile_select")
        hidden = {name: "FORBIDDEN" for name in PROFILE_TOOLS}
        hidden["profile_select"] = select or "FORBIDDEN"
        return frozenset(served), hidden

    def tools(self):
        """The declarations `tools/list` may show, empty when nothing can serve them."""
        served = self.surface()[0]
        return [PROFILE_TOOLS[name] for name in ("profile_list", "profile_select")
                if name in served and name in PROFILE_TOOLS]

    # -- dispatch -----------------------------------------------------------

    def argv(self, verb, path):
        return [sys.executable, "-I", "-B",
                os.path.join(TOOLS_DIR, "mv_profile.py"), verb, "--json-arg", path]

    @staticmethod
    def _single_reply(raw, contract):
        """Exactly one non-empty stdout line; a chatty child is not a reply.

        The line is decoded with the shared strict loader, so a duplicate key or
        a non-finite number in the child's output cannot change the record this
        boundary forwards.
        """
        if not isinstance(raw, str):
            raise ValueError("stdout is not text")
        if len(raw.encode("utf-8", "replace")) > MAX_PROFILE_REPLY_BYTES:
            raise ValueError("stdout exceeds the reply bound")
        lines = [line for line in raw.splitlines() if line.strip()]
        if len(lines) != 1:
            raise ValueError("stdout is not one reply line")
        return contract.strict_loads(lines[0], "reply")

    def _request_code(self, contract, request, view):
        """The code the shared tuple rule gives this request, when it decides.

        It answers only where the tuple and not the deployment hid the
        operation: an unauthorized transport, an unreadable executor or an
        unverified snapshot answer with their own code first. `select` is one
        tuple, so this is the code the CLI would return for the same request. It
        reads the call's view, gate included, so the decision that hid the
        declaration and the decision about this tuple cannot come from two
        different readings.
        """
        if view.gate() is not None:
            return None
        snapshot, uid = view.value()
        if snapshot is None:
            return None
        return contract.selection_code(*snapshot, request, uid)

    def call(self, verb, arguments):
        """Run one read-only verb; return the reply record and its error flag.

        The discovery answer and the tuple answer this call may give are bound
        to one view created here, so a snapshot replaced mid-call cannot be told
        to the caller as one grant and then refused from another.
        """
        op = "profile_" + verb
        try:
            contract = self._contract_module()
            failed = contract.refusal_reply(op, "EXECUTOR_FAILED")
        except (OSError, ImportError, AttributeError, SyntaxError):
            return executor_refusal(op), True
        try:
            request = contract.checked_call(op, arguments)
        except contract.Usage:
            raise ProfileParamsError(op) from None
        except (TypeError, ValueError, RecursionError):
            return failed, True
        view = self.verified_view()
        served, hidden = self.surface(view)
        if op not in served:
            # The same answer that hid the declaration refuses the call, so
            # the two cannot disagree about what this caller was granted. An
            # unauthorized transport and an unverified snapshot both land
            # here. The discovery answer is caller-wide, though, and a
            # direct `select` is one tuple: when the tuple is what hid it,
            # the shared rule names the code the CLI would return for the
            # same request -- read from this call's view, not a second one.
            code = hidden[op]
            if op == "profile_select":
                code = self._request_code(contract, request, view) or code
            return contract.refusal_reply(op, code), True
        try:
            payload = json.dumps(request, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            return failed, True
        path = None
        try:
            handle, path = tempfile.mkstemp(prefix="profile-request-", suffix=".json",
                                            dir=self.session["xdg_state"])
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(payload)
            try:
                rc, stdout, _ = self.runner(self.argv(verb, path), TIMEOUT_PROFILE)
            except (TimeoutError, subprocess.TimeoutExpired, OSError, ValueError):
                # A deadline or a launch failure is an executor failure: it grants
                # no repeat and never names the private request path.
                return failed, True
            try:
                reply = contract.checked_reply(op, self._single_reply(stdout, contract),
                                               rc, request)
            except (ValueError, TypeError, RecursionError, contract.ReplyInvalid):
                return failed, True
            return reply, reply["ok"] is not True
        except OSError:
            return failed, True
        finally:
            if path is not None:
                try:
                    os.unlink(path)
                except OSError:
                    pass
